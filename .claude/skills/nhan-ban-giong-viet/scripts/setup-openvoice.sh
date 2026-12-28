#!/usr/bin/env bash
# Cài OpenVoice V2 (MIT) chỉ để ÁP MÀU GIỌNG: Edge-TTS đọc đúng chữ Việt, OpenVoice đổi sang giọng mẫu.
# Không cài MeloTTS (không có tiếng Việt). Vào $JAVIS_STATE_DIR/vendor/voice-clone/openvoice. Cần uv, git.
set -euo pipefail

OV="${JAVIS_STATE_DIR:-$HOME/.javis}/vendor/voice-clone/openvoice"
# Link S3 trong tài liệu gốc (checkpoints_v2_0417.zip) đã trả 404; Hugging Face còn đủ file converter.
HF="https://huggingface.co/myshell-ai/OpenVoiceV2/resolve/main"

command -v uv >/dev/null || { echo "LỖI: cần uv (https://docs.astral.sh/uv/)" >&2; exit 1; }
command -v git >/dev/null || { echo "LỖI: cần git" >&2; exit 1; }
mkdir -p "$OV"

[ -d "$OV/src/.git" ] || git clone --depth 1 https://github.com/myshell-ai/OpenVoice "$OV/src"
# setup.py ghim numpy 1.22 nên phải dùng Python 3.10.
[ -x "$OV/.venv/bin/python" ] || uv venv --python 3.10 "$OV/.venv"
# faster-whisper 0.9 ghim av<11, bản không có wheel dựng sẵn cho Apple Silicon / Python mới nên build hỏng.
# av mới giữ nguyên API giải mã mà faster-whisper dùng.
printf 'av>=12,<14\n' > "$OV/overrides.txt"
uv pip install --python "$OV/.venv/bin/python" --override "$OV/overrides.txt" -e "$OV/src"
# librosa 0.9.1 còn import pkg_resources, thứ setuptools 81 đã bỏ.
uv pip install --python "$OV/.venv/bin/python" "setuptools<81"

mkdir -p "$OV/checkpoints_v2/converter"
for f in config.json checkpoint.pth; do
  [ -s "$OV/checkpoints_v2/converter/$f" ] || curl -fL -o "$OV/checkpoints_v2/converter/$f" "$HF/converter/$f"
done
[ -f "$OV/checkpoints_v2/converter/checkpoint.pth" ] || { echo "LỖI: thiếu checkpoint converter" >&2; exit 1; }

"$OV/.venv/bin/python" -c "import openvoice, torch; print('openvoice ok | torch', torch.__version__, '| CUDA', torch.cuda.is_available())"
echo "OpenVoice sẵn sàng: $OV"
