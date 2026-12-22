# YOLO Detect: từ code đến cloud

Mini project học phần **Mạng máy tính (ET4230)**, giảng viên TS. Phùng Kiều Hà.

Ứng dụng web cho phép tải lên một ảnh hoặc video ngắn, dùng mô hình YOLO đã huấn luyện sẵn để phát hiện đối tượng, rồi hiển thị kết quả có vẽ khung. Ứng dụng chạy bằng một lệnh Docker Compose và triển khai được lên Render.

| | |
|---|---|
| Frontend trên cloud | https://yolo-detect-web.onrender.com |
| Health check của backend | https://yolo-detect-api.onrender.com/health |
| Phân tích mạng | [NETWORK.md](NETWORK.md) |

**Sinh viên thực hiện:** Bùi Quang Thiều, MSSV 20233659 (làm cá nhân)

![Kết quả với ảnh](docs/screenshot-image.png)

<details><summary>Ảnh chụp với video và khi có lỗi</summary>

![Kết quả với video](docs/screenshot-video.png)
![Thông báo lỗi 415](docs/screenshot-error.png)
</details>

## Kiến trúc

**Trên cloud (Render).** Trình duyệt nói chuyện với hai origin khác nhau nên backend phải bật CORS.

```mermaid
flowchart LR
  B[Trình duyệt<br/>chạy code React]
  D[(DNS công khai)]
  G[GitHub<br/>nhánh main]
  subgraph R[Render]
    P{{Proxy của Render<br/>kết thúc TLS}}
    S[Static site<br/>React đã build]
    A[Container backend<br/>FastAPI + Uvicorn, 0.0.0.0:PORT]
    Y[[YOLO nano<br/>cùng tiến trình, không qua mạng]]
  end
  B -- "DNS, UDP 53" --> D
  B -- "HTTPS, TCP 443: tải trang" --> P
  B -- "HTTPS, TCP 443: POST /api/detect/*" --> P
  P --> S
  P -- "HTTP, TCP PORT" --> A
  A -- "gọi hàm Python" --> Y
  G -- "HTTPS 443: push lên main thì build lại" --> R
```

**Trên máy cục bộ (Docker Compose).** Trình duyệt chỉ thấy một origin là `http://localhost:8080`.

```mermaid
flowchart LR
  B[Trình duyệt]
  subgraph H[Máy chạy Docker]
    subgraph N[Mạng bridge của project, ví dụ 172.19.0.0/16]
      F[frontend<br/>nginx :80]
      A[backend<br/>FastAPI :8000]
      Q[(DNS của Docker<br/>127.0.0.11)]
    end
  end
  B -- "HTTP, TCP 8080 chuyển tới 80" --> F
  F -- "DNS: backend?" --> Q
  F -- "HTTP, TCP 8000: /api/*" --> A
```

Luồng xử lý: trình duyệt → frontend → API backend → mô hình YOLO → JSON → frontend hiển thị.

## Chạy bằng Docker (cách nên dùng)

Chỉ cần [Docker Desktop](https://docs.docker.com/get-started/get-docker/) hoặc Docker Engine có plugin Compose. Không cần cài Python hay Node.

```bash
git clone <URL repo> yolo-web && cd yolo-web
cp .env.example .env            # tuỳ chọn, chỉ khi muốn đổi cấu hình
docker compose up --build       # lần đầu tải vài trăm MB
```

Mở <http://localhost:8080> khi cả hai container báo `healthy`.

| Việc | Lệnh |
|---|---|
| Build lại | `docker compose build` |
| Chạy nền | `docker compose up -d` |
| Xem trạng thái | `docker compose ps` |
| Xem log | `docker compose logs -f backend` |
| Dừng | `docker compose stop` |
| Dọn container và mạng | `docker compose down` |
| Dọn cả image | `docker compose down --rmi local` |

Nếu cổng 8080 đã bị chiếm, đặt `WEB_PORT=8081` trong `.env`.

## Chạy trực tiếp để phát triển

Cần Python 3.11 hoặc 3.12 và Node 22.

```bash
# Cửa sổ 1: backend ở http://localhost:8000, tài liệu API ở /docs
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8000

# Cửa sổ 2: frontend ở http://localhost:5173
cd frontend
npm ci && npm run dev
```

Chạy test: `cd backend && pytest`.

> **Mac chip Intel:** PyTorch không còn phát hành bản mới cho loại máy này, nên `requirements.txt` tự chọn bản cũ 2.2.2 (Python tối đa 3.12). Cách này chưa được kiểm tra; nên dùng Docker.

## API

Tài liệu OpenAPI tương tác nằm ở `/docs` của backend.

| Phương thức | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/health` | Trạng thái dịch vụ, tên mô hình, thời gian đã chạy |
| GET | `/api/config` | Các giới hạn để frontend hiển thị |
| POST | `/api/detect/image` | `multipart/form-data`: `file` (JPG, JPEG, PNG), `conf` (0.01 đến 1, tuỳ chọn). Trả lớp, độ tin cậy, toạ độ khung, số lượng, thời gian xử lý, ảnh đã vẽ khung |
| POST | `/api/detect/video` | `file` (MP4), `conf`. Trả bảng đếm tổng hợp và `video_url` |
| GET | `/api/results/{tên}.mp4` | Tải video kết quả, tự xoá sau 10 phút |

| Mã lỗi | Khi nào |
|---|---|
| 400 | File rỗng hoặc hỏng, không giải mã được |
| 404 | Video kết quả không có hoặc đã hết hạn |
| 413 | File vượt giới hạn kích thước |
| 415 | Nội dung không phải JPG/PNG/MP4 (kiểm tra bằng các byte đầu, không tin đuôi file) |
| 422 | Video quá dài, hoặc `conf` ngoài khoảng cho phép |
| 500 | Lỗi ngoài dự kiến; server vẫn tiếp tục chạy |

## Cấu hình

Mọi cấu hình đi qua biến môi trường, xem [.env.example](.env.example). File `.env` không được commit. Dự án hiện không cần secret nào.

## Triển khai lên Render

1. Đẩy repo lên GitHub, nhánh `main`.
2. Trên [Render](https://dashboard.render.com): **New > Blueprint**, chọn repo. Render đọc [render.yaml](render.yaml) và tạo hai dịch vụ: backend dựng từ `backend/Dockerfile` và frontend dạng static site.
3. Khi được hỏi, điền hai biến (không có dấu `/` ở cuối):
   - `CORS_ORIGINS`: URL của frontend, ví dụ `https://yolo-detect-web.onrender.com`
   - `VITE_API_URL`: URL của backend, ví dụ `https://yolo-detect-api.onrender.com`
4. Nếu tên đã có người dùng, Render cấp URL khác. Khi đó sửa hai biến theo URL thật trong mục **Environment**, rồi deploy lại cả hai. `VITE_API_URL` được ghi cứng vào file JavaScript lúc build, nên frontend phải build lại mới nhận giá trị mới.
5. Mở `https://<backend>/health`, sau đó mở frontend và thử một ảnh.

**Health check.** Render gọi `/health` và chỉ chuyển người dùng sang bản mới khi nhận được mã 2xx hoặc 3xx trong 5 giây ([tài liệu](https://render.com/docs/health-checks)). Bản mới hỏng thì bản cũ vẫn phục vụ.

**Secret.** Nếu sau này cần khoá, khai báo trong Dashboard, không ghi vào mã nguồn. Biến bắt đầu bằng `VITE_` luôn lộ ra trình duyệt nên không bao giờ chứa secret.

**Quay lại phiên bản cũ.** Trong Dashboard, mở lịch sử deploy của dịch vụ và chọn Rollback ở bản chạy tốt ([tài liệu](https://render.com/docs/rollbacks)). Hoặc dùng Git: `git revert <commit lỗi> && git push`, Render sẽ tự build lại.

## Giới hạn

| | Cục bộ (mặc định) | Render miễn phí (`render.yaml`) |
|---|---|---|
| Ảnh tối đa | 10 MB | 8 MB |
| Video tối đa | 25 MB, 10 giây | 10 MB, 5 giây |
| Khung hình được chạy YOLO | tất cả | 1 trong 5, khung giữa giữ kết quả gần nhất |
| Cạnh ảnh đưa vào YOLO | 640 px | 320 px, vật nhỏ dễ bị sót |

- Gói miễn phí của Render có 0.1 CPU và 512 MB RAM, ngủ sau 15 phút không có truy cập và cần khoảng một phút để thức dậy ([nguồn](https://render.com/articles/do-render-apps-sleep-or-have-cold-starts)). Hãy mở trước vài phút khi demo.
- Đo thử trong container bị giới hạn đúng 0.1 CPU và 512 MB, với cấu hình trong `render.yaml`: khởi động khoảng 67 giây, một ảnh 0,9 giây, video 3 giây mất 11,3 giây, RAM khoảng 234 MB. Đây là mô phỏng. Đo thật trên Render ngày 22/12/2026: sau 17 phút nghỉ, `/health` trả lời sau 42,7 giây.
- Mỗi lúc chỉ chạy một lượt suy luận; các request khác xếp hàng.
- Video kết quả nằm trên ổ đĩa tạm, mất khi container khởi động lại. Âm thanh của video bị bỏ.
- Kết quả của mô hình không chắc chắn: có thể nhận sai hoặc sót, và chỉ biết 80 lớp của bộ dữ liệu COCO.

**Hướng cải tiến:** xuất mô hình sang ONNX để khởi động nhanh hơn và tốn ít RAM hơn; trả ảnh kết quả bằng URL thay cho base64 để giảm khoảng một phần tư dung lượng response; xử lý video ở chế độ nền và báo tiến độ.

## Cấu trúc repo

```
backend/        FastAPI, YOLO, test, Dockerfile
frontend/       React + Vite, nginx.conf, Dockerfile nhiều giai đoạn
network/        file bắt gói và bằng chứng dạng văn bản
scripts/        thu bằng chứng mạng tự động
compose.yaml    chạy cả hệ thống cục bộ
render.yaml     triển khai lên Render
NETWORK.md      trả lời 15 câu hỏi mạng
```

## Sử dụng công cụ AI

Tôi dùng Claude (Anthropic) để viết phần lớn mã nguồn, cấu hình Docker, script thu bằng chứng, và bản nháp của README, NETWORK.md. Tôi chịu trách nhiệm đọc hiểu, chạy lại, kiểm tra và giải thích toàn bộ nội dung.

Ảnh mẫu `samples/test.jpg` là `bus.jpg` đi kèm thư viện Ultralytics; video mẫu được tạo từ ảnh đó.

## Tự đánh giá cá nhân

### Bùi Quang Thiều, 20233659
**Phần tôi làm.** Tôi làm bài một mình. Tôi chọn đề tài YOLO, chuẩn bị máy, tài khoản GitHub và Render, và quyết định để repo công khai. Phần lớn mã nguồn, cấu hình và bản nháp tài liệu do Claude viết theo yêu cầu của tôi, như đã ghi ở mục "Sử dụng công cụ AI". Các phép đo mạng được chạy trên máy của tôi và trên dịch vụ Render của tôi.

**Điều tôi học được.** Tôi hiểu rõ hơn đường đi của một request: phân giải tên miền, bắt tay TCP, bắt tay TLS, rồi mới tới HTTP. Tôi hiểu vì sao cổng 5173 và 8000 là hai origin, và vì sao nginx làm lỗi CORS biến mất khi chạy Docker. Khi so sánh hai file bắt gói, tôi thấy HTTP để lộ cả tên ảnh, còn HTTPS chỉ để lộ địa chỉ và tên miền.

**Phần khó nhất.** Khó nhất là phân biệt chậm do mạng với chậm do server. Số liệu khởi động nguội cho thấy DNS, TCP và TLS chỉ mất khoảng 0,2 giây, còn chờ server mất 42,4 giây.

**Điều còn hạn chế.** Tôi còn dựa nhiều vào công cụ AI khi viết mã. Nếu làm tiếp, tôi muốn tự viết phần xử lý video ở chế độ nền và thử xuất mô hình sang ONNX.
