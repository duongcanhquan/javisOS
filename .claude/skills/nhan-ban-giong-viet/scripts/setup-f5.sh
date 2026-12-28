#!/usr/bin/env bash
# Cài F5-TTS-Vietnamese (mã MIT, MODEL CC-BY-NC-SA 4.0: chỉ dùng phi thương mại).
# Vào $JAVIS_STATE_DIR/vendor/voice-clone/f5. Cần uv, git, ~4GB đĩa. Chạy tốt nhất trên máy có GPU NVIDIA.
set -euo pipefail

F5="${JAVIS_STATE_DIR:-$HOME/.javis}/vendor/voice-clone/f5"
HF="https://huggingface.co/hynt/F5-TTS-Vietnamese-ViVoice/resolve/main"

command -v uv >/dev/null || { echo "LỖI: cần uv (https://docs.astral.sh/uv/)" >&2; exit 1; }
command -v git >/dev/null || { echo "LỖI: cần git" >&2; exit 1; }
mkdir -p "$F5/F5-TTS-Vietnamese-ViVoice"

[ -d "$F5/src/.git" ] || git clone --depth 1 https://github.com/nguyenthienhy/F5-TTS-Vietnamese "$F5/src"
[ -x "$F5/.venv/bin/python" ] || uv venv --python 3.11 "$F5/.venv"
# Bản fork ghim numpy 1.26; pyarrow từ 20 trở lên đòi numpy 2 và làm f5-tts_infer-cli chết lúc import.
# torchaudio từ 2.9 bắt buộc TorchCodec (cần FFmpeg dạng thư viện hệ thống); 2.8 đọc WAV qua soundfile.
printf 'pyarrow<20\ntorch<2.9\ntorchaudio<2.9\n' > "$F5/overrides.txt"
uv pip install --python "$F5/.venv/bin/python" --override "$F5/overrides.txt" -e "$F5/src"

# config.json của repo model thực chất là bảng chữ (vocab), đặt đúng tên như model card hướng dẫn.
curl -fL -C - -o "$F5/F5-TTS-Vietnamese-ViVoice/vocab.txt" "$HF/config.json"
curl -fL -C - -o "$F5/F5-TTS-Vietnamese-ViVoice/model_last.pt" "$HF/model_last.pt"

"$F5/.venv/bin/python" - <<'PY'
import torch
gpu = "CUDA" if torch.cuda.is_available() else ("Apple MPS" if torch.backends.mps.is_available() else "KHÔNG (chạy CPU, rất chậm)")
print(f"torch {torch.__version__} | GPU: {gpu}")
PY
echo "F5-TTS sẵn sàng: $F5"
