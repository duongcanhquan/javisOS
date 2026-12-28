#!/usr/bin/env python3
"""Áp màu giọng của file mẫu (--ref) lên một file đọc nền (--src, thường là Edge-TTS).

    <openvoice venv>/bin/python openvoice_convert.py --src base.wav --ref mau.wav --out ra.wav
                                                   [--base-voice vi-VN-HoaiMyNeural]

Đặc trưng giọng (speaker embedding) của file mẫu và của giọng nền được lưu đệm trong
$JAVIS_STATE_DIR/vendor/voice-clone/openvoice/cache để bài giảng nhiều slide không tính lại.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

OV = Path(os.environ.get("JAVIS_STATE_DIR") or Path.home() / ".javis") / "vendor" / "voice-clone" / "openvoice"
CACHE = OV / "cache"
# Giọng nền cần đủ dài mới rút được đặc trưng ổn định; ngắn hơn thì tính tạm, không lưu.
MIN_BASE_SEC = 8.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-voice", default="edge")
    a = ap.parse_args()

    import soundfile
    import torch
    from openvoice.api import ToneColorConverter

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    if device == "cpu" and torch.backends.mps.is_available():
        torch.backends.mps.is_available = lambda: False

    conv_dir = OV / "checkpoints_v2" / "converter"
    if not (conv_dir / "checkpoint.pth").exists():
        sys.exit("LỖI: chưa có checkpoint OpenVoice, chạy setup-openvoice.sh")
    conv = ToneColorConverter(str(conv_dir / "config.json"), device=device)
    conv.load_ckpt(str(conv_dir / "checkpoint.pth"))
    CACHE.mkdir(parents=True, exist_ok=True)

    ref_key = hashlib.sha1(Path(a.ref).read_bytes()).hexdigest()[:16]
    tgt_file = CACHE / f"ref-{ref_key}.pth"
    # Rút đặc trưng thẳng từ cả file. se_extractor của OpenVoice cắt đoạn bằng Silero VAD tải qua
    # torch.hub (hay hỏng phiên bản) hoặc Whisper medium 1.5GB; giọng mẫu 10-15 giây sạch thì không cần.
    if tgt_file.exists():
        tgt_se = torch.load(tgt_file, map_location=device)
    else:
        tgt_se = conv.extract_se([a.ref])
        torch.save(tgt_se, tgt_file)

    base_file = CACHE / f"base-{a.base_voice}.pth"
    if base_file.exists():
        src_se = torch.load(base_file, map_location=device)
    else:
        src_se = conv.extract_se([a.src])
        if soundfile.info(a.src).duration >= MIN_BASE_SEC:
            torch.save(src_se, base_file)

    conv.convert(audio_src_path=a.src, src_se=src_se, tgt_se=tgt_se, output_path=a.out, message="@Javis")
    print(a.out)


if __name__ == "__main__":
    main()
