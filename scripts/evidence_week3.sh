#!/usr/bin/env bash
# Bằng chứng Tuần 3 và file network/week3.pcapng, chạy sau khi đã deploy.
#   scripts/evidence_week3.sh <MSSV> https://<frontend> https://<backend>
# Mẹo: muốn đo khởi động nguội thì để backend nghỉ hơn 15 phút rồi mới chạy script.
source "$(dirname "$0")/common.sh"
need_mssv "${1:-}" "https://frontend https://backend"
FE=${2:?thiếu URL frontend}; BE=${3:?thiếu URL backend}
FE=${FE%/}; BE=${BE%/}
FH=${FE#https://}; BH=${BE#https://}
OPTS=(${CURL_OPTS:-})          # chỉ dùng khi thử nghiệm
NETARG=(${DOCKER_NET:+--net $DOCKER_NET})
t() { docker run --rm ${NETARG[@]+"${NETARG[@]}"} -v "$PWD/$EV:/ev:ro" "$TOOLS" "$@"; }
FMT='dns=%{time_namelookup} tcp=%{time_connect} tls=%{time_appconnect} ttfb=%{time_starttransfer} total=%{time_total} http=%{http_code} x-render-routing=%header{x-render-routing}\n'

# Đo thời gian đầu tiên, trước khi lệnh nào khác đánh thức dịch vụ.
# Gọi lặp lại đến lần 200 đầu tiên: khi backend đang thức dậy, proxy có thể trả 502.
fresh week3-q4-timing.txt
q4() { run week3-q4-timing.txt t curl ${OPTS[@]+"${OPTS[@]}"} -m 180 -o /dev/null -s -w "$FMT" "$BE/health"; }
T0=$(date +%s)
for i in $(seq 1 100); do
  echo "# lần $i sau khi nghỉ, $(date +%H:%M:%S)" | tee -a "$EV/week3-q4-timing.txt"
  q4
  tail -3 "$EV/week3-q4-timing.txt" | grep -q 'http=200' && break
  sleep 2
done
echo "# $(date +%H:%M:%S): dừng sau $(( $(date +%s) - T0 )) giây kể từ request đầu tiên" | tee -a "$EV/week3-q4-timing.txt"
run week3-q4-timing.txt t curl ${OPTS[@]+"${OPTS[@]}"} -s "$BE/health"
echo "# ngay sau đó" | tee -a "$EV/week3-q4-timing.txt"
q4

fresh week3-q1-dig.txt
run week3-q1-dig.txt t dig "$FH"
run week3-q1-dig.txt t dig "$BH"

fresh week3-q2-tls.txt
run week3-q2-tls.txt t curl ${OPTS[@]+"${OPTS[@]}"} -sv "$BE/health"

fresh week3-q3-preflight.txt
run week3-q3-preflight.txt t curl ${OPTS[@]+"${OPTS[@]}"} -si -X OPTIONS -H "Origin: $FE" -H "Access-Control-Request-Method: POST" "$BE/api/detect/image"
run week3-q3-preflight.txt t curl ${OPTS[@]+"${OPTS[@]}"} -si -X OPTIONS -H "Origin: https://example.com" -H "Access-Control-Request-Method: POST" "$BE/api/detect/image"

fresh week3-q5-limits.txt
head -c $((60 * 1024 * 1024)) /dev/zero > "$EV/tmp-big.mp4"
run week3-q5-limits.txt t curl ${OPTS[@]+"${OPTS[@]}"} -si -m 1200 -w "\nsent=%{size_upload} total_s=%{time_total}\n" -F "file=@/ev/tmp-big.mp4" "$BE/api/detect/video"
echo "# File 12 MB, vừa vượt giới hạn 11 MB của backend" >> "$EV/week3-q5-limits.txt"
head -c $((12 * 1024 * 1024)) /dev/zero > "$EV/tmp-12mb.mp4"
run week3-q5-limits.txt t curl ${OPTS[@]+"${OPTS[@]}"} -si -m 600 -w "\nsent=%{size_upload} total_s=%{time_total}\n" -F "file=@/ev/tmp-12mb.mp4" "$BE/api/detect/video"
cp samples/test-long.mp4 "$EV/tmp-long.mp4"
run week3-q5-limits.txt t curl ${OPTS[@]+"${OPTS[@]}"} -si -m 300 -F "file=@/ev/tmp-long.mp4" "$BE/api/detect/video"
rm -f "$EV"/tmp-big.mp4 "$EV"/tmp-12mb.mp4 "$EV"/tmp-long.mp4

echo "== Bắt gói khi upload ${MSSV}_test.jpg"
# tcpdump và curl chạy trong cùng một container. Khoá phiên TLS của riêng lần gửi này được
# nhúng vào pcapng, để giảng viên giải mã và thấy tên file; người nghe lén không có khoá đó.
docker run --rm ${NETARG[@]+"${NETARG[@]}"} --cap-add NET_ADMIN --cap-add NET_RAW \
  -v "$PWD/$EV:/ev:ro" -v "$PWD/network:/out" -e SSLKEYLOGFILE=/tmp/keys.log "$TOOLS" sh -ec '
    host=$1; url=$2; photo=$3; shift 3
    tcpdump -i any -s 0 -U -w /tmp/raw.pcap "port 53 or tcp port 443" 2>/dev/null &
    sleep 2
    curl "$@" -s -F "file=@$photo" "$url/api/detect/image" | cut -c1-200; echo
    sleep 1; kill -INT %1 2>/dev/null || kill -INT $! ; wait || true
    editcap -F pcapng --inject-secrets tls,/tmp/keys.log /tmp/raw.pcap /out/week3.pcapng
  ' sh "$BH" "$BE" "/ev/${MSSV}_test.jpg" ${OPTS[@]+"${OPTS[@]}"}
shark() { t2 tshark -r /out/week3.pcapng "$@"; }
t2() { docker run --rm -v "$PWD/network:/out:ro" "$TOOLS" "$@"; }
fresh week3-q6-pcap.txt
run week3-q6-pcap.txt shark -Y "dns or tcp.flags.syn==1 or tls.handshake"
run week3-q6-pcap.txt shark -Y "tls.handshake.type==1" -T fields -e ip.src -e ip.dst -e tls.handshake.extensions_server_name
run week3-q6-pcap.txt shark -Y "mime_multipart.header.content-disposition" -T fields -e frame.number -e mime_multipart.header.content-disposition
echo "Xong. Kết quả nằm trong $EV/ và network/week3.pcapng"
