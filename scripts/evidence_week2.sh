#!/usr/bin/env bash
# Bằng chứng Tuần 2 và file network/week2.pcapng. Cần `docker compose up -d` trước.
source "$(dirname "$0")/common.sh"
need_mssv "${1:-}"
PORT=${WEB_PORT:-8080}
FE=$(docker compose ps -q frontend); BE=$(docker compose ps -q backend)
[ -n "$FE" ] && [ -n "$BE" ] || { echo "Hãy chạy: docker compose up -d --build" >&2; exit 1; }
NET=$(docker inspect "$BE" --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}')
BR=br-$(docker network inspect "$NET" --format '{{.Id}}' | cut -c1-12)
BE_IP=$(docker inspect "$BE" --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}')
host() { docker run --rm --net host --privileged "$TOOLS" "$@"; }          # nhìn từ máy chạy Docker
inside() { local c=$1; shift; docker run --rm --net "container:$c" "$TOOLS" "$@"; }

fresh week2-q1-network.txt
run week2-q1-network.txt docker network inspect "$NET" --format \
  '{{range .IPAM.Config}}subnet={{.Subnet}} gateway={{.Gateway}}{{"\n"}}{{end}}{{range .Containers}}{{.Name}} {{.IPv4Address}} {{.MacAddress}}{{"\n"}}{{end}}'

fresh week2-q2-dns.txt
run week2-q2-dns.txt docker compose exec -T frontend getent hosts backend
run week2-q2-dns.txt docker compose exec -T frontend cat /etc/resolv.conf
run week2-q2-dns.txt docker compose exec -T frontend wget -qO- -T 5 http://backend:8000/health
run week2-q2-dns.txt docker compose exec -T frontend wget -qO- -T 5 http://localhost:8000/health

fresh week2-q4-nat.txt
run week2-q4-nat.txt docker compose ps
run week2-q4-nat.txt host iptables -t nat -L -n
run week2-q4-nat.txt inside "$BE" ss -ltnp

echo "== Bắt gói: $BR (cầu nối) và lo của container frontend (DNS nội bộ)"
CAP="$PWD/$EV/tmp-cap"; rm -rf "$CAP"; mkdir -p "$CAP"; chmod 777 "$CAP"
C1=$(docker run -d --net host --privileged -v "$CAP:/cap" "$TOOLS" \
  tcpdump -i "$BR" -s 0 -U -w /cap/br.pcap "host $BE_IP and tcp port 8000")
C2=$(docker run -d --net "container:$FE" --cap-add NET_ADMIN --cap-add NET_RAW -v "$CAP:/cap" "$TOOLS" \
  tcpdump -i lo -s 0 -U -w /cap/dns.pcap udp)
sleep 12   # đợi tcpdump sẵn sàng và bộ nhớ đệm DNS 10 giây của nginx hết hạn
curl -s -F "file=@$PHOTO" "http://localhost:$PORT/api/detect/image" | cut -c1-200; echo
sleep 2
docker stop -t 3 "$C1" "$C2" >/dev/null; docker rm "$C1" "$C2" >/dev/null
docker run --rm -v "$CAP:/cap" -v "$PWD/network:/out" "$TOOLS" mergecap -w /out/week2.pcapng /cap/br.pcap /cap/dns.pcap
rm -rf "$CAP" 2>/dev/null || true

fresh week2-q5-pcap.txt
shark() { docker run --rm -v "$PWD/network:/out:ro" "$TOOLS" tshark -r /out/week2.pcapng "$@"; }
# Docker đổi cổng 53 sang cổng ngẫu nhiên trên lo nên phải bảo tshark giải mã UDP là DNS.
run week2-q5-pcap.txt shark -d "udp.port==1-65535,dns" -Y "dns or tcp.flags.syn==1 or http or tcp.flags.fin==1"
run week2-q5-pcap.txt shark -Y "http.request.method==POST" -T fields -e ip.src -e ip.dst -e http.request.uri -e http.content_type -e mime_multipart.header.content-disposition
grep -q "${MSSV}_test.jpg" network/week2.pcapng && echo "OK: network/week2.pcapng có tên file ${MSSV}_test.jpg"

echo "== Thử backend chỉ nghe 127.0.0.1"
fresh week2-q4-loopback.txt
BACKEND_HOST=127.0.0.1 docker compose up -d --no-build --wait backend
BE=$(docker compose ps -q backend)
run week2-q4-loopback.txt docker compose ps backend
run week2-q4-loopback.txt inside "$BE" ss -ltnp
sleep 11
run week2-q4-loopback.txt curl -si "http://localhost:$PORT/health"
docker compose up -d --no-build --wait backend
echo "Xong. Đã trả backend về 0.0.0.0."
