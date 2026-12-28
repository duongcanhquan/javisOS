#!/usr/bin/env bash
# Cài Slidev (MIT) MỘT LẦN vào $JAVIS_STATE_DIR/vendor/slidev, kèm Chromium để xuất PDF/PPTX/PNG.
# In ra đường dẫn thư mục ở dòng cuối.
set -euo pipefail

LIB="${JAVIS_STATE_DIR:-$HOME/.javis}/vendor/slidev"
VER="53.5.2"

command -v node >/dev/null || { echo "LỖI: cần Node.js 20+" >&2; exit 1; }
mkdir -p "$LIB"
if [ ! -f "$LIB/.installed-$VER" ] || [ ! -d "$LIB/node_modules/@slidev/cli" ]; then
  echo "Đang cài Slidev $VER (lần đầu mất vài phút)..." >&2
  cat > "$LIB/package.json" <<JSON
{
  "name": "javis-slidev",
  "private": true,
  "type": "module",
  "dependencies": {
    "@slidev/cli": "$VER",
    "@slidev/parser": "$VER",
    "@slidev/theme-default": "latest",
    "@slidev/theme-seriph": "latest",
    "playwright-chromium": "1.66.1"
  }
}
JSON
  (cd "$LIB" && npm install --no-audit --no-fund --loglevel=error >&2)
  (cd "$LIB" && node node_modules/playwright-chromium/cli.js install chromium >&2)
  rm -f "$LIB"/.installed-*
  touch "$LIB/.installed-$VER"
fi
echo "$LIB"
