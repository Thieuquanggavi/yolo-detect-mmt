# Phân tích mạng

Sinh viên: Bùi Quang Thiều, MSSV 20233659

Số liệu Tuần 1 và Tuần 2 đo ngày 22/12/2026 trên máy cá nhân: macOS 26.2 (chip Intel), Docker Desktop 4.103.0. Để đo lại, chạy các script sau (địa chỉ IP và thời gian có thể khác giữa các lần chạy):

```bash
scripts/evidence_week1.sh 20233659      # backend chạy ở cổng 8000
scripts/evidence_week2.sh 20233659      # sau docker compose up -d, tạo network/week2.pcapng
scripts/evidence_week3.sh 20233659 https://<frontend> https://<backend>   # tạo network/week3.pcapng
```

Output đầy đủ nằm trong [network/evidence/](network/evidence/).

## Tuần 1: HTTP, socket, CORS

### 1. Một request upload trông như thế nào?

Bằng chứng: [week1-q1-curl.txt](network/evidence/week1-q1-curl.txt)

```
> POST /api/detect/image HTTP/1.1
> Host: localhost:8000
> Content-Length: 137626
> Content-Type: multipart/form-data; boundary=------------------------orgLJIWWSGgKo3J9G6Fh0T
< HTTP/1.1 200 OK
< content-type: application/json
```

- **Dòng request:** phương thức `POST`, đường dẫn `/api/detect/image`, phiên bản HTTP/1.1.
- **`multipart/form-data`:** một body phải chở nhiều phần (nội dung file nhị phân, tên file, trường `conf`). Kiểu này cho mỗi phần có header riêng và gửi byte nguyên gốc, không phải mã hoá lại như `application/x-www-form-urlencoded`.
- **`boundary`:** chuỗi ngẫu nhiên do client chọn để đánh dấu ranh giới giữa các phần. Server cắt body theo chuỗi này, nên nó không được trùng với nội dung file.
- **`Content-Length`:** 137626 byte. File ảnh là 137419 byte, 207 byte còn lại là boundary và header của từng phần. TCP chỉ là dòng byte liên tục, không có điểm kết thúc thông điệp, nên HTTP cần số này để biết body dừng ở đâu.
- **Mã trạng thái:** `200 OK`.
- **Địa chỉ lắng nghe:** macOS không có `ss` nên script dùng `lsof -nP -iTCP:8000 -sTCP:LISTEN`, kết quả là `TCP 127.0.0.1:8000 (LISTEN)`. Đây là loopback nên chỉ chính máy này kết nối được. Tiến trình giữ cổng là `com.docke` (tên bị `lsof` cắt ngắn, tiến trình `com.docker.backend` của Docker Desktop), không phải uvicorn: backend chạy trong container, được publish bằng `-p 127.0.0.1:8000:8000`, và Docker Desktop nhận kết nối trên máy Mac rồi chuyển vào container. Bên trong container, backend phải nghe ở `0.0.0.0` (xem câu 4 của Tuần 2).

### 2. Vì sao 5173 và 8000 là hai origin?

Origin gồm **giao thức, tên máy và cổng**. `http://localhost:5173` và `http://localhost:8000` khác cổng nên là hai origin khác nhau, dù cùng một máy.

Bằng chứng: [week1-q2-cors.txt](network/evidence/week1-q2-cors.txt). Gửi cùng một request với hai header `Origin` khác nhau:

```
$ curl -si -H "Origin: http://localhost:5173" http://localhost:8000/health
HTTP/1.1 200 OK
access-control-allow-origin: http://localhost:5173
vary: Origin

$ curl -si -H "Origin: http://localhost:9999" http://localhost:8000/health
HTTP/1.1 200 OK
vary: Origin                                  (không có access-control-allow-origin)
```

Trên trình duyệt, khi backend tạm chạy với danh sách cho phép không có origin của frontend ([week1-q2-cors-browser.txt](network/evidence/week1-q2-cors-browser.txt)):

```
[console] Access to fetch at 'http://localhost:8000/health' from origin 'http://localhost:5173' has been
          blocked by CORS policy: No 'Access-Control-Allow-Origin' header is present on the requested resource.
[backend] "GET /health HTTP/1.1" 200 OK
```

![Tab Console của DevTools báo lỗi CORS](docs/devtools-week1-cors.png)

Ảnh chụp cửa sổ DevTools của Chromium (Chrome for Testing 153) chạy ở chế độ headless trên máy cá nhân. Dòng `net::ERR_FAILED 200 (OK)` cho thấy server đã trả 200 nhưng trình duyệt không giao response cho mã JavaScript.

Với origin lạ, server vẫn trả 200 vì CORS **không phải tường lửa của server**. Request đã tới nơi, được xử lý và response đã về tới máy. Chính trình duyệt kiểm tra header `Access-Control-Allow-Origin`, thấy thiếu, và không cho mã JavaScript đọc response. `curl` không áp dụng quy tắc này nên vẫn đọc được bình thường.

Khi upload ảnh thì khác một chút: frontend theo dõi tiến độ gửi (`xhr.upload.onprogress`), nên trình duyệt phải hỏi trước bằng request **preflight** `OPTIONS`. Preflight bị từ chối (400) và request `POST` thật không hề được gửi.

### 3. File giả và file quá lớn

Bằng chứng: [week1-q3-errors.txt](network/evidence/week1-q3-errors.txt)

| Thử nghiệm | Mã | Lý do |
|---|---|---|
| File văn bản đổi đuôi thành `.jpg` | **415** Unsupported Media Type | Request đúng cú pháp, nhưng định dạng nội dung không được hỗ trợ. Server xem các byte đầu của file (JPEG là `FF D8 FF`), không tin đuôi file hay `Content-Type` do client khai |
| Ảnh 11 MB, video 30 MB | **413** Content Too Large (server in tên cũ `Request Entity Too Large`) | Lỗi nằm ở kích thước, không phải định dạng. Client biết cần giảm dung lượng |
| Ảnh JPEG bị hỏng (có trong test) | **400** Bad Request | Đúng loại file nhưng dữ liệu không giải mã được |

Dùng 400 cho mọi trường hợp cũng không sai, nhưng mã cụ thể giúp client biết phải sửa gì. Cả ba đều là 4xx vì lỗi thuộc về phía gửi; server vẫn chạy bình thường.

### 4. Upload hay YOLO chậm hơn?

Thời gian truyền (bỏ qua trễ lan truyền) = kích thước / băng thông. Với 20 MB = 160 Mb:

| Đường lên | Thời gian gửi 20 MB |
|---|---|
| 10 Mb/s | 160 / 10 = **16 giây** |
| 100 Mb/s | 160 / 100 = **1,6 giây** |

Đo được ([week1-q4-timing.txt](network/evidence/week1-q4-timing.txt)): video 60 khung hình xử lý hết 6,29 giây (`processing_ms` = 6289,7), tức khoảng 105 ms mỗi khung. Nếu file 20 MB là video 10 giây ở 25 khung/giây (250 khung) thì xử lý mất khoảng 26 giây.

- Ở 10 Mb/s, YOLO đã chậm hơn upload (26 giây so với 16 giây), nhưng thời gian gửi vẫn đáng kể.
- Ở 100 Mb/s, YOLO chiếm gần hết thời gian (1,6 giây so với 26 giây). Tăng băng thông thêm không giúp được nhiều; phải giảm khối lượng tính toán.

Giao diện web hiển thị sẵn ba phần này cho từng request (Gửi lên, Server xử lý, Nhận về).

## Tuần 2: mạng Docker

### 1. Subnet, gateway, địa chỉ container

Bằng chứng: [week2-q1-network.txt](network/evidence/week2-q1-network.txt)

```
subnet=172.19.0.0/16 gateway=172.19.0.1
yolo-web-backend-1  172.19.0.2/16
yolo-web-frontend-1 172.19.0.3/16
```

Subnet này thuộc dải private **172.16.0.0/12** (172.16.0.0 đến 172.31.255.255) theo RFC 1918.

Hai máy khác nhau có thể có container trùng địa chỉ vì địa chỉ private chỉ có ý nghĩa bên trong mạng bridge của từng máy. Router trên Internet không định tuyến các dải này. Khi container ra ngoài, luật `MASQUERADE` thay IP nguồn bằng IP của máy chủ, nên bên ngoài không bao giờ thấy 172.19.0.2.

### 2. Tên `backend` được phân giải ra sao?

Bằng chứng: [week2-q2-dns.txt](network/evidence/week2-q2-dns.txt)

```
$ getent hosts backend      ->  172.19.0.2  backend
/etc/resolv.conf            ->  nameserver 127.0.0.11
wget http://localhost:8000  ->  can't connect to remote host: Connection refused
```

DNS server là **127.0.0.11**, bộ phân giải Docker đặt sẵn trong mỗi container thuộc mạng do người dùng tạo. Nó biết tên các service của Compose; tên khác thì chuyển tiếp ra DNS bên ngoài.

Gọi `http://localhost:8000` từ container frontend thất bại vì mỗi container có **network namespace riêng**, gồm cả card loopback riêng. `localhost` ở đó là chính container frontend, nơi không có tiến trình nào nghe cổng 8000, nên kernel trả về RST.

### 3. Code React chạy ở đâu?

Trong **trình duyệt của người dùng**. Container frontend chỉ chứa nginx và các file tĩnh; nó gửi file JavaScript đi rồi hết việc.

- Trình duyệt nằm ngoài mạng Docker, không hỏi được DNS 127.0.0.11, nên không phân giải được tên `backend`. Cổng 8000 cũng không mở ra máy host. Vì vậy cần nginx, thành phần đứng ở cả hai phía, chuyển tiếp `/api/` tới `http://backend:8000`.
- Lỗi CORS biến mất vì trang web và API giờ cùng origin `http://localhost:8080`. Chặng nginx tới backend là giữa hai server, không có trình duyệt tham gia nên không có CORS.

### 4. NAT và địa chỉ lắng nghe

Bằng chứng: [week2-q4-nat.txt](network/evidence/week2-q4-nat.txt)

```
frontend  0.0.0.0:8080->80/tcp
backend   8000/tcp                       (không publish)

DNAT        tcp  0.0.0.0/0      0.0.0.0/0   tcp dpt:8080 to:172.19.0.3:80
MASQUERADE  all  172.19.0.0/16  0.0.0.0/0
```

(Trên macOS, Docker Desktop chạy container trong một máy ảo Linux, nên các luật trên là iptables bên trong máy ảo đó, không phải của macOS.)

| | Luật Docker | Bảng NAT/PAT trong bài giảng |
|---|---|---|
| Chiều vào | `DNAT`: đích `<máy host>:8080` đổi thành `172.19.0.3:80` | Port forwarding: một dòng tĩnh do người quản trị đặt trước |
| Chiều ra | `MASQUERADE`: đổi IP nguồn (và cổng khi cần) thành của máy host | PAT: dòng động, tạo ra khi có kết nối đi ra |

Giống nhau ở chỗ router ghi nhớ từng kết nối để dịch ngược gói trả lời. Lưu ý: chặng nginx tới backend nằm trong cùng một mạng bridge nên không đi qua NAT. Khi truy cập `localhost:8080` từ máy Mac, Docker Desktop nhận kết nối trên macOS rồi chuyển vào máy ảo. Vì vậy nginx không thấy địa chỉ 127.0.0.1 mà thấy client là `192.168.65.1` (header `X-Real-IP` trong khung 20 của `week2.pcapng`).

**Đổi backend sang nghe `127.0.0.1`** ([week2-q4-loopback.txt](network/evidence/week2-q4-loopback.txt)):

```
backend   Up (healthy)
LISTEN    127.0.0.1:8000
curl http://localhost:8080/health  ->  502 Bad Gateway
```

Health check **vẫn qua**, nhưng ứng dụng **hỏng**. Lệnh health check chạy bên trong container backend nên đi qua loopback và kết nối được. nginx ở container khác gửi gói tới `172.19.0.2:8000`, nơi không có socket nào lắng nghe, nên bị từ chối và nginx trả 502. Với `0.0.0.0`, socket nhận kết nối trên mọi card mạng. Bài học: health check chạy bên trong container không chứng minh được rằng dịch vụ truy cập được từ bên ngoài.

### 5. Phân tích `week2.pcapng`

Bằng chứng: [week2-q5-pcap.txt](network/evidence/week2-q5-pcap.txt). File bắt gói: [week2.pcapng](network/week2.pcapng).

| Khung | Nội dung |
|---|---|
| 1, 2 | DNS: `127.0.0.1 → 127.0.0.11` hỏi bản ghi A của `backend`, trả lời `172.19.0.2` |
| 3, 4, 5 | Bắt tay TCP: `SYN`, `SYN-ACK`, `ACK` giữa nginx `172.19.0.3:41610` và backend `172.19.0.2:8000` |
| 6 đến 20 | `POST /api/detect/image`: khung 6 chứa header, khung 20 là đoạn cuối. Wireshark ghép 9 đoạn TCP (137912 byte) và hiển thị request ở khung 20, có ảnh với `filename="20233659_test.jpg"` |
| 21, 22 | nginx gửi lại 1138 byte cuối (*TCP Retransmission*). ACK ở khung 22 kèm SACK cho đúng đoạn đó, tức backend đã nhận từ trước, không mất dữ liệu |
| 23 đến 47 | `HTTP/1.1 200 OK`, body JSON. Khung 23 là đoạn đầu, đến sau khung 20 khoảng 137 ms (phần lớn là thời gian YOLO: `inference_ms` = 115,0); Wireshark hiển thị response ở khung cuối, khung 47 |
| 49, 50, 51 | `FIN` từ nginx, `FIN` từ backend, `ACK` cuối, đóng kết nối |

Truy vấn DNS **không đi qua bridge**, vì 127.0.0.11 nằm ngay trong namespace của container frontend. Script bắt thêm trên card `lo` của container đó rồi ghép hai file lại. Docker chuyển cổng 53 sang một cổng ngẫu nhiên, nên trong Wireshark cần chọn *Decode As… > DNS* cho cổng UDP này.

Bộ lọc hữu ích: `tcp.flags.syn==1`, `http.request.method=="POST"`, `mime_multipart`. Do HTTP không mã hoá, nội dung ảnh và tên file đọc được nguyên vẹn.

## Tuần 3: Internet công cộng

Đo ngày 22/12/2026 từ máy cá nhân tới hai dịch vụ trên Render: frontend `https://yolo-detect-web.onrender.com`, backend `https://yolo-detect-api.onrender.com`.

### 1. DNS của hai tên miền

Bằng chứng: [week3-q1-dig.txt](network/evidence/week3-q1-dig.txt)

| Tên miền | Loại bản ghi | TTL (giây) | IP |
|---|---|---|---|
| `yolo-detect-web.onrender.com` | CNAME → CNAME → A | 377 → 67 → 240 | 216.24.57.16, 216.24.57.18 |
| `yolo-detect-api.onrender.com` | CNAME → CNAME → A | 377 → 67 → 240 | 216.24.57.16, 216.24.57.18 |

Cả hai tên đi qua `gcp-us-west1-1.origin.onrender.com` rồi `gcp-us-west1-1.origin.onrender.com.cdn.cloudflare.net`, và ra cùng hai IP. TTL là thời gian còn lại trong bộ nhớ đệm của DNS server lúc hỏi.

IP trả về là của **proxy nền tảng**, không phải của container. Cách nhận biết: container có IP private và nghe ở cổng `PORT`, trong khi IP này là công khai và trả lời ở cổng 443; chứng chỉ TLS do proxy trình ra dù mã FastAPI không hề cấu hình TLS; các header response (`server`, `cf-ray` hoặc tương tự) do proxy thêm vào. Header quan sát được: `server: cloudflare`, `cf-ray: ...-HKG`, `rndr-id`, còn `x-render-origin-server: uvicorn` cho biết server thật đứng sau proxy.

### 2. TLS và số vòng RTT

Bằng chứng: [week3-q2-tls.txt](network/evidence/week3-q2-tls.txt)

| | |
|---|---|
| Phiên bản TLS | TLS 1.3 |
| Bộ mã | `TLS_AES_256_GCM_SHA384`, trao đổi khoá `X25519MLKEM768` |
| Tổ chức cấp chứng chỉ | Google Trust Services, CN=WE1 (chứng chỉ cho `*.onrender.com`) |
| Hiệu lực | 19/11/2026 đến 17/02/2027 (GMT) |
| Giao thức qua ALPN | `h2` (HTTP/2) |

Với TLS 1.3, byte HTTP đầu tiên được gửi sau **2 RTT**: 1 RTT cho bắt tay TCP, 1 RTT cho bắt tay TLS (ClientHello, ServerHello). Nếu DNS chưa có trong bộ nhớ đệm thì thêm thời gian hỏi DNS, ít nhất 1 RTT tới DNS server. TLS 1.2 cần 2 RTT cho phần TLS, tổng cộng 3 RTT.

### 3. Vì sao trên cloud lại cần CORS?

Ở Tuần 2, trang và API cùng origin nhờ nginx. Trên Render, static site và backend có hai tên miền khác nhau nên là hai origin, và trình duyệt gọi thẳng backend. Backend phải cho phép đúng tên miền HTTPS của frontend qua `CORS_ORIGINS`.

Bằng chứng: [week3-q3-preflight.txt](network/evidence/week3-q3-preflight.txt)

| `Origin` của preflight | Mã | `access-control-allow-origin` |
|---|---|---|
| `https://yolo-detect-web.onrender.com` | 200 | `https://yolo-detect-web.onrender.com` |
| `https://example.com` | 400 (`Disallowed CORS origin`) | không có |

![Tab Network của DevTools với request OPTIONS](docs/devtools-week3-preflight.png)

Ảnh chụp cửa sổ DevTools của Chromium (Chrome for Testing 153) chạy ở chế độ headless trên máy cá nhân, khi gửi `20233659_test.jpg` từ trang trên Render. Request `OPTIONS` có `Origin` và `Access-Control-Request-Method: POST`; response trả `Access-Control-Allow-Origin` đúng tên miền của frontend.

Trình duyệt gửi preflight vì frontend theo dõi tiến độ upload. Một form multipart gửi bằng `fetch` thông thường sẽ không có preflight. Backend trả `access-control-max-age: 600`, nên trong 10 phút sau đó trình duyệt có thể không hỏi lại. Muốn chụp lại preflight, tick *Disable cache* trong DevTools.

### 4. Thời gian từng giai đoạn

Bằng chứng: [week3-q4-timing.txt](network/evidence/week3-q4-timing.txt)

Các mốc của curl là cộng dồn, nên lấy hiệu của hai mốc liền nhau.

| | DNS | TCP | TLS | Chờ server | Tổng |
|---|---|---|---|---|---|
| Cách tính | `namelookup` | `connect − namelookup` | `appconnect − connect` | `starttransfer − appconnect` | `total` |
| Sau khi nghỉ 17 phút | 143 ms | 33 ms | 38 ms | **42,4 giây** | 42,7 giây |
| Ngay sau đó | 9 ms | 42 ms | 110 ms | 135 ms | 296 ms |

Khởi động nguội làm chậm giai đoạn **chờ server**. DNS, TCP và TLS do proxy của nền tảng trả lời, mà proxy luôn thức; chỉ container backend phải khởi động và nạp mô hình. Ngay sau lần đầu, `/health` báo `uptime_s` = 3,3, tức tiến trình backend vừa mới chạy.

Ở một lần đo trước đó, cũng sau 17 phút nghỉ, proxy không giữ request để chờ mà trả ngay **502** với header `x-render-routing: no-deploy` cho ba lần gọi đầu ([week3-q4-timing-502.txt](network/evidence/week3-q4-timing-502.txt)). Vì vậy client nên thử lại khi gặp 502.

### 5. File quá lớn và video quá dài

Bằng chứng: [week3-q5-limits.txt](network/evidence/week3-q5-limits.txt)

| Thử nghiệm | Mã | Do ai trả |
|---|---|---|
| File 60 MB | không nhận được mã | Hết 20 phút mới gửi được 49,8 MB (khoảng 41 KB/s), curl tự dừng. Không kết luận được ai sẽ từ chối |
| File 12 MB | **413** | FastAPI: JSON `Dữ liệu gửi lên vượt giới hạn 11 MB`, có `vary: Origin` |
| Video 16 giây | **422** | FastAPI: JSON `Video dài hơn giới hạn 5 giây`, có `vary: Origin` |

Cách phân biệt: lỗi của FastAPI là JSON có dạng `{"detail": "..."}` bằng tiếng Việt, kèm `vary: Origin`, và có dòng tương ứng trong log backend. Lỗi của proxy thường là trang HTML hoặc văn bản ngắn, và **không** có dòng nào trong log backend vì request chưa tới container.

### 6. So sánh `week3.pcapng` với `week2.pcapng`

Bằng chứng: [week3-q6-pcap.txt](network/evidence/week3-q6-pcap.txt). File bắt gói: [week3.pcapng](network/week3.pcapng).

| Khung | Nội dung |
|---|---|
| 1 đến 4 | DNS: hỏi AAAA và A của `yolo-detect-api.onrender.com`; khung 4 trả lời CNAME và A `216.24.57.18`, `216.24.57.16` |
| 5, 6, 7 | Bắt tay TCP `SYN`, `SYN-ACK`, `ACK` tới `216.24.57.18:443`; SYN tới SYN-ACK là 38 ms |
| 8 | ClientHello, SNI `yolo-detect-api.onrender.com` đọc được dù chưa có khoá |
| 10 | ServerHello, chọn TLS 1.3; sau ClientHello 39 ms |
| 14, 16 | Chứng chỉ và `Finished` của server, rồi `Finished` của client |
| 18 | `POST /api/detect/image` qua HTTP/2, chỉ thấy khi có khoá phiên |
| 41 | Đoạn cuối của ảnh, `filename="20233659_test.jpg"`, chỉ thấy khi có khoá phiên |

| Người nghe lén thấy | Tuần 2 (HTTP) | Tuần 3 (HTTPS) |
|---|---|---|
| IP, cổng hai đầu | có | có (IP của proxy) |
| Tên miền | có | có, qua DNS và SNI |
| Kích thước, thời điểm gói tin | có | có |
| Đường dẫn, header, mã trạng thái | có | không |
| Tên file, nội dung ảnh, kết quả JSON | có | không |

Tên file chứa MSSV nằm trong phần đã mã hoá. Để giảng viên kiểm tra được, script nhúng khoá phiên của riêng lần gửi đó vào `week3.pcapng`, nên Wireshark tự giải mã và hiện `filename="20233659_test.jpg"`. Người nghe lén trên đường truyền không có khoá này.
