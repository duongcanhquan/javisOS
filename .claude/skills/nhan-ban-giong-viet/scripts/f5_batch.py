#!/usr/bin/env python3
"""Đọc nhiều đoạn bằng F5-TTS-Vietnamese với MỘT lần nạp model (nạp mất ~20 giây).

    <f5 venv>/bin/python f5_batch.py --jobs jobs.json --ref mau.wav --ref-text "lời trong file mẫu" [--speed 1.0]

jobs.json: [{"text": "...", "out": "/đường/dẫn/ra.wav"}, ...]
"""
import argparse
import json
import os
from pathlib import Path

F5 = Path(os.environ.get("JAVIS_STATE_DIR") or Path.home() / ".javis") / "vendor" / "voice-clone" / "f5"
MODEL = F5 / "F5-TTS-Vietnamese-ViVoice"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--ref-text", required=True)
    ap.add_argument("--speed", type=float, default=1.0)
    a = ap.parse_args()

    from f5_tts.api import F5TTS

    tts = F5TTS(model="F5TTS_Base", ckpt_file=str(MODEL / "model_last.pt"),
                vocab_file=str(MODEL / "vocab.txt"))
    jobs = json.loads(Path(a.jobs).read_text(encoding="utf-8"))
    for j in jobs:
        # Model học trên chữ thường; viết hoa làm nó đọc vấp.
        tts.infer(ref_file=a.ref, ref_text=a.ref_text.lower(), gen_text=j["text"].lower(),
                  speed=a.speed, file_wave=j["out"])
        print(j["out"], flush=True)


if __name__ == "__main__":
    main()
