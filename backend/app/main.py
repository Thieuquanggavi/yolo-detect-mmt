"""API phát hiện đối tượng: trình duyệt -> (nginx) -> FastAPI -> YOLO -> JSON."""
import asyncio
import base64
import logging
import re
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .config import MB, Settings
from .detector import Detector, InvalidMedia, MediaTooLong
from .limits import BodySizeLimit

log = logging.getLogger("uvicorn.error")
settings = Settings()
RESULT_NAME = re.compile(r"[0-9a-f]{32}\.mp4")


async def _purge_results(folder: Path):
    """Xoá video kết quả đã quá hạn, vì ổ đĩa của container nhỏ và chỉ là tạm."""
    while True:
        await asyncio.sleep(30)
        for f in folder.glob("*.mp4"):
            if time.time() - f.stat().st_mtime > settings.result_ttl:
                f.unlink(missing_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Nạp mô hình đúng một lần khi server khởi động, không nạp lại theo từng request.
    started = time.perf_counter()
    app.state.detector = Detector(settings)
    log.info("Đã nạp %s trong %.1f giây", settings.model_name, time.perf_counter() - started)
    app.state.started_at = time.time()
    with tempfile.TemporaryDirectory(prefix="yolo-") as tmp:
        app.state.results = Path(tmp)
        task = asyncio.create_task(_purge_results(app.state.results))
        yield
        task.cancel()


app = FastAPI(
    title="YOLO Detect API",
    version="1.0.0",
    description="Phát hiện đối tượng trong ảnh và video ngắn. Mini project học phần Mạng máy tính.",
    lifespan=lifespan,
)
# Middleware thêm sau nằm ngoài cùng: CORS phải bọc ngoài để cả lỗi 413 cũng có header CORS.
app.add_middleware(BodySizeLimit, max_bytes=settings.max_body_bytes)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
api = APIRouter(prefix="/api")


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    log.exception("Lỗi khi xử lý %s", request.url.path)
    return JSONResponse({"detail": "Lỗi phía server khi xử lý file"}, status_code=500)


@app.get("/health", tags=["system"])
def health(request: Request):
    return {
        "status": "ok",
        "model": settings.model_name,
        "uptime_s": round(time.time() - request.app.state.started_at, 1),
    }


@api.get("/config", tags=["system"], summary="Các giới hạn để frontend hiển thị")
def limits():
    return {
        "model": settings.model_name,
        "default_conf": settings.default_conf,
        "max_image_mb": settings.max_image_mb,
        "max_video_mb": settings.max_video_mb,
        "max_video_seconds": settings.max_video_seconds,
    }


def _read(file: UploadFile, max_mb: int) -> bytes:
    data = file.file.read(max_mb * MB + 1)
    if not data:
        raise HTTPException(400, "File rỗng")
    if len(data) > max_mb * MB:
        raise HTTPException(413, f"File vượt giới hạn {max_mb} MB")
    return data


# Kiểm tra loại file bằng các byte đầu, vì đuôi file và Content-Type do client tự khai.
def _is_image(data: bytes) -> bool:
    return data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n")


def _is_mp4(data: bytes) -> bool:
    return data[4:8] == b"ftyp"


def _conf(value: float | None) -> float:
    return settings.default_conf if value is None else value


def _elapsed_ms(start: float) -> float:
    """Thời gian server xử lý, tính từ khi đã nhận đủ body; client dùng để tách phần thời gian mạng."""
    return round((time.perf_counter() - start) * 1000, 1)


# Hai endpoint dưới là hàm `def` thường: FastAPI chạy chúng trong thread pool,
# nhờ vậy /health vẫn trả lời khi YOLO đang tính.
@api.post("/detect/image", tags=["detect"], summary="Phát hiện đối tượng trong ảnh JPG/PNG")
def detect_image(
    request: Request,
    file: UploadFile = File(description="Ảnh JPG, JPEG hoặc PNG"),
    conf: float | None = Form(None, ge=0.01, le=1, description="Ngưỡng độ tin cậy"),
):
    start = time.perf_counter()
    data = _read(file, settings.max_image_mb)
    if not _is_image(data):
        raise HTTPException(415, "Nội dung file không phải ảnh JPG hoặc PNG")
    try:
        result = request.app.state.detector.detect_image(data, _conf(conf))
    except InvalidMedia as e:
        raise HTTPException(400, str(e)) from e
    jpeg = base64.b64encode(result.pop("annotated_jpeg")).decode()
    return {
        "filename": file.filename,
        "conf": _conf(conf),
        **result,
        "annotated_image": "data:image/jpeg;base64," + jpeg,
        "server_ms": _elapsed_ms(start),
    }


@api.post("/detect/video", tags=["detect"], summary="Phát hiện đối tượng trong video MP4 ngắn")
def detect_video(
    request: Request,
    file: UploadFile = File(description="Video MP4 ngắn"),
    conf: float | None = Form(None, ge=0.01, le=1, description="Ngưỡng độ tin cậy"),
):
    start = time.perf_counter()
    data = _read(file, settings.max_video_mb)
    if not _is_mp4(data):
        raise HTTPException(415, "Nội dung file không phải video MP4")
    folder: Path = request.app.state.results
    name = uuid.uuid4().hex
    src, dst = folder / f"{name}.upload", folder / f"{name}.mp4"
    try:
        src.write_bytes(data)
        del data
        result = request.app.state.detector.detect_video(src, dst, _conf(conf))
    except InvalidMedia as e:
        dst.unlink(missing_ok=True)
        raise HTTPException(400, str(e)) from e
    except MediaTooLong as e:
        dst.unlink(missing_ok=True)
        raise HTTPException(422, str(e)) from e
    except Exception:
        dst.unlink(missing_ok=True)
        raise
    finally:
        src.unlink(missing_ok=True)  # file gốc xoá ngay sau khi xử lý
    return {
        "filename": file.filename,
        "conf": _conf(conf),
        **result,
        "video_url": f"/api/results/{dst.name}",
        "expires_in_s": settings.result_ttl,
        "server_ms": _elapsed_ms(start),
    }


@api.get("/results/{name}", tags=["detect"], summary="Tải video kết quả")
def get_result(request: Request, name: str):
    path = request.app.state.results / name
    if not RESULT_NAME.fullmatch(name) or not path.is_file():
        raise HTTPException(404, "Kết quả không tồn tại hoặc đã hết hạn")
    return FileResponse(path, media_type="video/mp4", filename="ket-qua.mp4", content_disposition_type="inline")


app.include_router(api)
