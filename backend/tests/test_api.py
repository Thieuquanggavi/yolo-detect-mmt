import subprocess
from pathlib import Path

import imageio_ffmpeg
import pytest
import ultralytics
from fastapi.testclient import TestClient

from app.config import MB
from app.main import app, settings

BUS = Path(ultralytics.__file__).parent / "assets" / "bus.jpg"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def make_video(path: Path, seconds: int) -> bytes:
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-loop", "1", "-i", str(BUS),
         "-t", str(seconds), "-r", "5", "-vf", "scale=320:-2", "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )
    return path.read_bytes()


def post(client, kind, data, name, **form):
    return client.post(f"/api/detect/{kind}", files={"file": (name, data)}, data=form)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_valid_image(client):
    r = post(client, "image", BUS.read_bytes(), "bus.jpg", conf=0.25)
    assert r.status_code == 200
    body = r.json()
    assert body["counts_by_class"]["bus"] == 1
    assert body["counts_by_class"]["person"] >= 3
    assert body["count"] == len(body["detections"])
    assert 0 < body["inference_ms"] <= body["server_ms"]
    assert body["annotated_image"].startswith("data:image/jpeg;base64,")


def test_confidence_threshold_filters(client):
    low = post(client, "image", BUS.read_bytes(), "bus.jpg", conf=0.1).json()["count"]
    high = post(client, "image", BUS.read_bytes(), "bus.jpg", conf=0.87).json()["count"]
    assert high < low


def test_text_renamed_to_jpg_is_415(client):
    r = post(client, "image", b"day la file van ban", "fake.jpg")
    assert r.status_code == 415
    assert "JPG" in r.json()["detail"]


def test_corrupt_jpeg_is_400(client):
    assert post(client, "image", b"\xff\xd8\xff" + b"0" * 100, "hong.jpg").status_code == 400


def test_empty_file_is_400(client):
    assert post(client, "image", b"", "rong.jpg").status_code == 400


def test_image_too_large_is_413(client):
    data = b"\xff\xd8\xff" + b"0" * (settings.max_image_mb * MB)
    assert post(client, "image", data, "to.jpg").status_code == 413


def test_body_over_global_limit_is_413_with_cors(client):
    origin = settings.cors_origins[0]
    r = client.post("/api/detect/video", files={"file": ("to.mp4", b"0" * (settings.max_body_bytes + 1))},
                    headers={"Origin": origin})
    assert r.status_code == 413
    assert r.headers["access-control-allow-origin"] == origin


def test_chunked_body_over_limit_is_413(client):
    head = b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n\r\n'

    def chunks():
        yield head
        for _ in range(settings.max_body_bytes // MB + 2):
            yield b"0" * MB

    r = client.post("/api/detect/video", content=chunks(),
                    headers={"Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413


def test_invalid_confidence_is_422(client):
    assert post(client, "image", BUS.read_bytes(), "bus.jpg", conf=5).status_code == 422


def test_short_video(client, tmp_path):
    r = post(client, "video", make_video(tmp_path / "a.mp4", 1), "a.mp4")
    assert r.status_code == 200
    body = r.json()
    assert body["frames"] == 5
    assert body["max_per_frame"]["bus"] >= 1
    video = client.get(body["video_url"])
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
    assert b"avc1" in video.content  # H.264, trình duyệt phát được
    assert not list(app.state.results.glob("*.upload"))


def test_video_too_long_is_422(client, tmp_path):
    data = make_video(tmp_path / "dai.mp4", int(settings.max_video_seconds) + 2)
    assert post(client, "video", data, "dai.mp4").status_code == 422
    assert not list(app.state.results.glob("*.upload"))


def test_not_a_video_is_415(client):
    assert post(client, "video", BUS.read_bytes(), "bus.mp4").status_code == 415


def test_unknown_result_is_404(client):
    assert client.get("/api/results/khong-co.mp4").status_code == 404


def test_cors_only_for_frontend_origin(client):
    ok = client.get("/health", headers={"Origin": settings.cors_origins[0]})
    bad = client.get("/health", headers={"Origin": "http://evil.example"})
    assert ok.headers["access-control-allow-origin"] == settings.cors_origins[0]
    assert "access-control-allow-origin" not in bad.headers
