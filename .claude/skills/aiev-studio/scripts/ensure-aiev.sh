#!/usr/bin/env bash
# Clone hoặc cập nhật AIEVv2 dưới Javis state (không nằm trong image hay vault).
set -euo pipefail

STATE_ROOT="${JAVIS_STATE_DIR:-${HOME}/.javis}"
AIEV_HOME="${AIEV_HOME:-${STATE_ROOT}/vendor/AIEVv2}"
AIEV_REPO="${AIEV_REPO:-https://github.com/notivn/AIEVv2.git}"

if [[ -d "$AIEV_HOME/.git" ]]; then
  git -C "$AIEV_HOME" pull --ff-only --quiet
else
  mkdir -p "$(dirname "$AIEV_HOME")"
  git clone --depth 1 --quiet "$AIEV_REPO" "$AIEV_HOME"
fi

echo "AIEV_HOME=$AIEV_HOME"
echo "commit=$(git -C "$AIEV_HOME" rev-parse --short HEAD)"
for bin in node ffmpeg; do
  if command -v "$bin" >/dev/null 2>&1; then
    echo "ok   $bin $("$bin" -version 2>/dev/null | head -1 || "$bin" --version)"
  else
    echo "MISS $bin"
  fi
done
if command -v google-chrome >/dev/null 2>&1 || command -v chromium >/dev/null 2>&1 \
   || [[ -d "/Applications/Google Chrome.app" ]]; then
  echo "ok   chrome"
else
  echo "MISS chrome (HyperFrames/Remotion render qua headless Chromium)"
fi
