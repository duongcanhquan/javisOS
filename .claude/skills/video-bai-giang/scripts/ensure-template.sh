#!/usr/bin/env bash
# Cài khung Remotion bài giảng MỘT LẦN vào $JAVIS_STATE_DIR/vendor/bai-giang-remotion.
# Mọi bài giảng dùng chung bộ node_modules này; brain chỉ giữ lecture.json + audio + ảnh.
# In ra đường dẫn thư mục khung ở dòng cuối.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
LIB="${JAVIS_STATE_DIR:-$HOME/.javis}/vendor/bai-giang-remotion"

command -v node >/dev/null || { echo "LỖI: cần Node.js 18+" >&2; exit 1; }

mkdir -p "$LIB"
# Luôn chép mã khung mới nhất từ skill (nhẹ); chỉ npm install lại khi package.json đổi.
cp -R "$HERE/assets/template/." "$LIB/"
STAMP="$LIB/.installed-$(shasum -a 256 "$LIB/package.json" 2>/dev/null | cut -c1-12 || sha256sum "$LIB/package.json" | cut -c1-12)"
if [ ! -f "$STAMP" ] || [ ! -d "$LIB/node_modules/remotion" ]; then
  echo "Đang cài khung Remotion (lần đầu mất vài phút)..." >&2
  (cd "$LIB" && npm install --no-audit --no-fund --loglevel=error >&2)
  rm -f "$LIB"/.installed-*
  touch "$STAMP"
fi
echo "$LIB"
