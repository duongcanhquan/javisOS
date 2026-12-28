#!/usr/bin/env bash
# Dựng video bài giảng từ một thư mục có lecture.json (+ audio/, images/).
#
#   render.sh mp4    <thư mục> [file ra.mp4]   video 1920x1080 đầy đủ
#   render.sh draft  <thư mục>                 bản nháp 960x540, nhanh, để duyệt nhịp
#   render.sh still  <thư mục> <giây>          ảnh PNG một khung để soát bố cục
#   render.sh studio <thư mục>                 mở Remotion Studio xem trước, sửa trực tiếp
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
mode="${1:-}"; dir="${2:-}"
[ -n "$mode" ] && [ -n "$dir" ] || { sed -n '2,8p' "$0"; exit 2; }
dir="$(cd "$dir" && pwd)"
# Dữ liệu (lecture.json, audio/, images/) nằm ở nguon/; video, ảnh soát ra thư mục cha.
# Tách vậy vì Remotion chép nguyên public dir vào bản dựng mỗi lần render.
src="$dir/nguon"
[ -f "$src/lecture.json" ] || { echo "LỖI: không thấy $src/lecture.json" >&2; exit 1; }

LIB="$(bash "$HERE/ensure-template.sh" | tail -1)"
slug="$(basename "$dir")"
common=(--public-dir="$src" --props="$src/lecture.json")

cd "$LIB"
case "$mode" in
  mp4)
    out="${3:-$dir/$slug.mp4}"
    npx remotion render src/index.ts BaiGiang "$out" "${common[@]}" --log=error
    echo "Đã xuất: $out"
    ;;
  draft)
    out="$dir/$slug-nhap.mp4"
    npx remotion render src/index.ts BaiGiang "$out" "${common[@]}" --scale=0.5 --crf=30 --log=error
    echo "Bản nháp: $out"
    ;;
  still)
    giay="${3:-1}"
    mkdir -p "$dir/stills"
    out="$dir/stills/$(printf '%06.1f' "$giay")s.png"
    frame=$(awk -v g="$giay" 'BEGIN {printf "%d", g * 30}')
    npx remotion still src/index.ts BaiGiang "$out" "${common[@]}" --frame="$frame" --log=error
    echo "Ảnh: $out"
    ;;
  studio)
    npx remotion studio src/index.ts "${common[@]}"
    ;;
  *) sed -n '2,8p' "$0"; exit 2 ;;
esac
