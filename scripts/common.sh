# Dùng chung cho các script thu bằng chứng. Chạy được trên Linux, WSL2 và macOS:
# mọi công cụ mạng (ss, dig, iptables, tcpdump, tshark) lấy từ image netshoot.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
TOOLS=${TOOLS:-nicolaka/netshoot}
EV=network/evidence
mkdir -p "$EV"

need_mssv() {
  if [[ ! "${1:-}" =~ ^[0-9]{6,10}$ ]]; then
    echo "Cách dùng: $0 <MSSV> ${2:-}   (ví dụ: $0 20230000 ${2:-})" >&2
    exit 1
  fi
  MSSV=$1
  PHOTO="$EV/${MSSV}_test.jpg"
  cp samples/test.jpg "$PHOTO"
}

# Ghi cả câu lệnh lẫn kết quả vào file: run <file> <lệnh...>
run() {
  local out="$EV/$1"; shift
  # Bỏ phần ảnh base64 rất dài để file bằng chứng dễ đọc.
  { echo "\$ $*"; "$@" 2>&1 || echo "(mã thoát $?)"; echo; } \
    | LC_ALL=C sed -E 's/"annotated_image":"[^"]*"/"annotated_image":"..."/' | tee -a "$out"
}

fresh() { : > "$EV/$1"; echo "== $1"; }
