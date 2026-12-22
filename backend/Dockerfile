FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 YOLO_CONFIG_DIR=/tmp/ultralytics \
    OMP_NUM_THREADS=2 MALLOC_ARENA_MAX=2

# Bản PyTorch chỉ có CPU nhỏ hơn bản mặc định (kèm CUDA) nhiều GB.
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu

# Copy requirements.txt trước mã nguồn: sửa code thì layer cài thư viện vẫn lấy từ cache.
# Bản OpenCV headless không cần thư viện đồ hoạ (libGL) mà image slim không có.
COPY requirements.txt .
RUN pip install --no-cache-dir --index-url "$TORCH_INDEX_URL" torch==2.16.0 torchvision==0.29.2 \
    && pip install --no-cache-dir -r requirements.txt \
    && pip uninstall -y opencv-python \
    && pip install --no-cache-dir --no-deps opencv-python-headless==5.1.0.95

# Tải sẵn trọng số vào image để container khởi động không cần mạng.
ARG MODEL_NAME=yolo26n.pt
ENV MODEL_NAME=$MODEL_NAME
RUN python -c "import os; from ultralytics import YOLO; YOLO(os.environ['MODEL_NAME'])"

COPY app ./app

# Chạy bằng user thường, không phải root.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.getenv('PORT','8000'), timeout=4)"

# Nghe ở 0.0.0.0 để container khác và nền tảng cloud kết nối được; cloud cấp cổng qua PORT.
CMD ["sh", "-c", "exec uvicorn app.main:app --host ${HOST:-0.0.0.0} --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
