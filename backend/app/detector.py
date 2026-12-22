"""Bọc mô hình YOLO: nạp một lần, dùng lại cho mọi request."""
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from ultralytics import YOLO

from .config import Settings


class InvalidMedia(Exception):
    """File đúng loại nhưng hỏng, không giải mã được -> 400."""


class MediaTooLong(Exception):
    """Video hợp lệ nhưng vượt giới hạn thời lượng -> 422."""


class Detector:
    def __init__(self, settings: Settings):
        self.s = settings
        self.model = YOLO(settings.model_name)
        # Mô hình không an toàn khi nhiều luồng gọi cùng lúc nên xếp hàng bằng khoá.
        self.lock = threading.Lock()
        # Lần suy luận đầu chậm hơn hẳn; chạy trước để người dùng đầu tiên không phải chờ.
        self._predict(np.zeros((64, 64, 3), np.uint8), settings.default_conf)

    def _predict(self, frame, conf: float):
        with self.lock:
            return self.model.predict(frame, conf=conf, imgsz=self.s.imgsz, device="cpu", verbose=False)[0]

    def _boxes(self, result) -> list[dict]:
        out = []
        for box in result.boxes:
            x1, y1, x2, y2 = (round(float(v), 1) for v in box.xyxy[0])
            out.append({
                "class_id": int(box.cls),
                "class_name": self.model.names[int(box.cls)],
                "confidence": round(float(box.conf), 4),
                "box": {"x1": x1, "y1": y1, "x2": x2, "y2": y2},
            })
        return out

    def detect_image(self, data: bytes, conf: float) -> dict:
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise InvalidMedia("Ảnh bị hỏng, không giải mã được")
        start = time.perf_counter()
        result = self._predict(image, conf)
        ms = (time.perf_counter() - start) * 1000
        ok, jpg = cv2.imencode(".jpg", result.plot(), [cv2.IMWRITE_JPEG_QUALITY, 88])
        if not ok:
            raise RuntimeError("Không mã hoá được ảnh kết quả")
        detections = self._boxes(result)
        return {
            "width": image.shape[1],
            "height": image.shape[0],
            "count": len(detections),
            "counts_by_class": dict(Counter(d["class_name"] for d in detections)),
            "inference_ms": round(ms, 1),
            "detections": detections,
            "annotated_jpeg": jpg.tobytes(),
        }

    def detect_video(self, src: Path, dst: Path, conf: float) -> dict:
        cap = cv2.VideoCapture(str(src))
        try:
            if not cap.isOpened():
                raise InvalidMedia("Video bị hỏng, không giải mã được")
            fps = cap.get(cv2.CAP_PROP_FPS)
            if not 1 <= fps <= 240:
                fps = 25.0
            max_frames = int(self.s.max_video_seconds * fps) + 1
            too_long = MediaTooLong(f"Video dài hơn giới hạn {self.s.max_video_seconds:g} giây")
            if cap.get(cv2.CAP_PROP_FRAME_COUNT) > max_frames:
                raise too_long
            return self._process(cap, dst, conf, fps, max_frames, too_long)
        finally:
            cap.release()

    def _process(self, cap, dst, conf, fps, max_frames, too_long) -> dict:
        start = time.perf_counter()
        infer = 0.0
        frames = inferred = 0
        per_class: Counter = Counter()   # tổng số lượt phát hiện trên các khung đã chạy YOLO
        peak: Counter = Counter()        # nhiều nhất bao nhiêu đối tượng trong một khung
        last = None
        encoder = None
        size = None
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                # Số khung trong header có thể sai nên vẫn phải đếm khi đọc.
                if frames >= max_frames:
                    raise too_long
                if size is None:
                    size = self._target_size(frame)
                    encoder = self._open_encoder(dst, size, fps)
                if (frame.shape[1], frame.shape[0]) != size:
                    frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
                if frames % self.s.video_stride == 0:
                    t = time.perf_counter()
                    last = self._predict(frame, conf)
                    infer += time.perf_counter() - t
                    inferred += 1
                    found = Counter(self.model.names[int(c)] for c in last.boxes.cls)
                    per_class += found
                    peak |= found
                encoder.stdin.write(last.plot(img=frame).tobytes())
                frames += 1
            if frames == 0:
                raise InvalidMedia("Video không có khung hình nào đọc được")
            encoder.stdin.close()
            if encoder.wait(timeout=120) != 0:
                raise RuntimeError("ffmpeg không mã hoá được video kết quả")
        finally:
            if encoder and encoder.poll() is None:
                encoder.kill()
                encoder.wait()
        return {
            "width": size[0],
            "height": size[1],
            "fps": round(fps, 2),
            "frames": frames,
            "frames_inferred": inferred,
            "duration_s": round(frames / fps, 2),
            "inference_ms": round(infer * 1000, 1),
            "processing_ms": round((time.perf_counter() - start) * 1000, 1),
            "total_detections": sum(per_class.values()),
            "detections_by_class": dict(per_class.most_common()),
            "max_per_frame": dict(peak.most_common()),
        }

    def _target_size(self, frame) -> tuple[int, int]:
        h, w = frame.shape[:2]
        scale = min(1.0, self.s.max_video_side / max(h, w))
        # H.264 (yuv420p) đòi chiều rộng và cao là số chẵn.
        return max(2, int(w * scale) // 2 * 2), max(2, int(h * scale) // 2 * 2)

    @staticmethod
    def _open_encoder(dst: Path, size: tuple[int, int], fps: float) -> subprocess.Popen:
        """OpenCV thường ghi codec mp4v mà trình duyệt không phát được, nên dùng ffmpeg xuất H.264."""
        return subprocess.Popen(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
             "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{size[0]}x{size[1]}", "-r", f"{fps}", "-i", "-",
             "-an", "-c:v", "libx264", "-preset", "veryfast", "-threads", "2", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", str(dst)],
            stdin=subprocess.PIPE,
        )
