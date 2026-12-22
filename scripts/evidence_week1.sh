#!/usr/bin/env bash
# Bằng chứng Tuần 1. Cần backend đang chạy ở http://localhost:8000 (xem README).
source "$(dirname "$0")/common.sh"
need_mssv "${1:-}"
API=http://localhost:8000/api/detect/image

fresh week1-q1-curl.txt
run week1-q1-curl.txt curl -sv -o /dev/null -F "file=@$PHOTO" "$API"
if command -v ss >/dev/null; then run week1-q1-curl.txt ss -ltnp "sport = :8000"
else run week1-q1-curl.txt lsof -nP -iTCP:8000 -sTCP:LISTEN; fi

fresh week1-q2-cors.txt
echo "# Origin được phép: có Access-Control-Allow-Origin" >> "$EV/week1-q2-cors.txt"
run week1-q2-cors.txt curl -si -H "Origin: http://localhost:5173" http://localhost:8000/health
echo "# Origin lạ: server vẫn trả 200 nhưng không có header đó" >> "$EV/week1-q2-cors.txt"
run week1-q2-cors.txt curl -si -H "Origin: http://localhost:9999" http://localhost:8000/health

fresh week1-q3-errors.txt
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
echo "day la file van ban" > "$T/vanban.jpg"
{ printf '\xff\xd8\xff'; head -c $((11 * 1024 * 1024)) /dev/zero; } > "$T/qua_lon.jpg"
head -c $((30 * 1024 * 1024)) /dev/zero > "$T/vuot_tran.mp4"
run week1-q3-errors.txt curl -si -F "file=@$T/vanban.jpg" "$API"
run week1-q3-errors.txt curl -si -F "file=@$T/qua_lon.jpg" "$API"
run week1-q3-errors.txt curl -si -F "file=@$T/vuot_tran.mp4" http://localhost:8000/api/detect/video

fresh week1-q4-timing.txt
run week1-q4-timing.txt curl -s -w "\nupload_bytes=%{size_upload} total_s=%{time_total}\n" -F "file=@samples/test.mp4" http://localhost:8000/api/detect/video
echo "Xong. Kết quả nằm trong $EV/"
