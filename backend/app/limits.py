"""Chặn body quá lớn TRƯỚC khi FastAPI phân tích multipart.

Nếu chỉ kiểm tra trong endpoint thì toàn bộ file đã được ghi xuống đĩa tạm rồi.
"""
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse


class BodySizeLimit:
    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        message = f"Dữ liệu gửi lên vượt giới hạn {self.max_bytes // (1024 * 1024)} MB"
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > self.max_bytes:
            # Đọc bỏ phần body (có giới hạn) để client gửi xong và đọc được mã 413,
            # thay vì bị ngắt kết nối giữa chừng.
            if int(length) <= 4 * self.max_bytes:
                more = True
                while more:
                    msg = await receive()
                    more = msg["type"] == "http.request" and msg.get("more_body", False)
            return await JSONResponse({"detail": message}, status_code=413)(scope, receive, send)

        # Body gửi kiểu chunked không có Content-Length nên phải đếm khi nhận.
        received = 0

        async def counted():
            nonlocal received
            msg = await receive()
            received += len(msg.get("body", b""))
            if received > self.max_bytes:
                raise HTTPException(413, message)
            return msg

        await self.app(scope, counted, send)
