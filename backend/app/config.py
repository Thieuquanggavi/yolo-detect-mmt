"""Cấu hình đọc từ biến môi trường, để cùng một image chạy được ở mọi nơi."""
import os
from dataclasses import dataclass, field

MB = 1024 * 1024


def _origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173")
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    if "*" in origins:
        raise ValueError("CORS_ORIGINS không được dùng '*'; hãy ghi đúng origin của frontend")
    return origins


@dataclass(frozen=True)
class Settings:
    model_name: str = field(default_factory=lambda: os.getenv("MODEL_NAME", "yolo26n.pt"))
    imgsz: int = field(default_factory=lambda: int(os.getenv("IMGSZ", "640")))
    default_conf: float = field(default_factory=lambda: float(os.getenv("DEFAULT_CONF", "0.25")))
    max_image_mb: int = field(default_factory=lambda: int(os.getenv("MAX_IMAGE_MB", "10")))
    max_video_mb: int = field(default_factory=lambda: int(os.getenv("MAX_VIDEO_MB", "25")))
    max_video_seconds: float = field(default_factory=lambda: float(os.getenv("MAX_VIDEO_SECONDS", "10")))
    max_video_side: int = field(default_factory=lambda: int(os.getenv("MAX_VIDEO_SIDE", "1280")))
    video_stride: int = field(default_factory=lambda: max(1, int(os.getenv("VIDEO_STRIDE", "1"))))
    result_ttl: int = field(default_factory=lambda: int(os.getenv("RESULT_TTL_SECONDS", "600")))
    cors_origins: list[str] = field(default_factory=_origins)

    @property
    def max_body_bytes(self) -> int:
        """Trần cho cả body HTTP: file lớn nhất + 1 MB cho phần khung multipart."""
        return (max(self.max_image_mb, self.max_video_mb) + 1) * MB
