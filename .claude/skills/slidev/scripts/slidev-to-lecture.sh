#!/usr/bin/env bash
# Biến một deck Slidev thành bài giảng cho skill video-bai-giang:
#   PNG từng slide  -> <dự án>/nguon/slides/
#   ghi chú người trình bày (<!-- ... --> cuối slide) -> lời đọc
#   -> <dự án>/nguon/lecture.json (layout fullimage)
#
#   slidev-to-lecture.sh <slides.md> <thư mục dự án>
#
# Sau đó: video-bai-giang/scripts/voice.py <dự án>  rồi  render.sh mp4 <dự án>.
# Chạy lại sau khi sửa deck: slide nào lời đọc không đổi thì giữ audio cũ.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
md="${1:-}"; proj="${2:-}"
[ -f "$md" ] && [ -n "$proj" ] || { sed -n '2,10p' "$0"; exit 2; }
md="$(cd "$(dirname "$md")" && pwd)/$(basename "$md")"
mkdir -p "$proj/nguon"
proj="$(cd "$proj" && pwd)"
slug="$(basename "$proj")"

LIB="$(bash "$HERE/ensure-slidev.sh" | tail -1)"
# Chép deck vào trong LIB để Slidev tìm thấy theme/addon đã cài sẵn trong node_modules của LIB.
W="$LIB/work/$slug"
rm -rf "$W"; mkdir -p "$W"
if command -v rsync >/dev/null; then
  rsync -a --exclude node_modules --exclude '*.mp4' --exclude '*.mov' "$(dirname "$md")/" "$W/"
else
  cp -R "$(dirname "$md")/." "$W/"; rm -rf "$W/node_modules"
fi
trap 'rm -rf "$W"' EXIT

(cd "$LIB" && node "$HERE/notes.mjs" "$W/$(basename "$md")") > "$W/notes.json"
# Phóng sao cho bề ngang ảnh đúng 1920px (mặc định Slidev 980px x2 = 1960x1104, lệch khung video).
scale=$(python3 -c "import json,sys; print(round(1920 / json.load(open(sys.argv[1]))['canvasWidth'], 6))" "$W/notes.json")
out="$proj/nguon/slides"
rm -rf "$out"
(cd "$LIB" && npx slidev export "work/$slug/$(basename "$md")" --format png --output "$out" \
  --scale "$scale" --timeout 60000 >&2)
python3 "$HERE/build_lecture.py" "$W/notes.json" "$proj/nguon"
