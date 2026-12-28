#!/usr/bin/env python3
"""Sinh giọng đọc cho từng slide của lecture.json rồi ghi lại đường dẫn audio + durationSec.

    python3 voice.py <thư mục bài giảng (chứa nguon/lecture.json)> [--engine edge|f5|openvoice] [--voice vi-VN-HoaiMyNeural]
                     [--rate +0%] [--ref mau.wav --ref-text "lời trong file mẫu"] [--only s03,s05] [--force]

edge      : Edge-TTS (có sẵn trong Javis), giọng chuẩn, không nhân bản.
f5        : F5-TTS-Vietnamese, nhân bản giọng từ --ref + --ref-text. Cần cài skill nhan-ban-giong-viet.
openvoice : Edge-TTS đọc trước cho đúng chữ, OpenVoice áp màu giọng của --ref. Cần cài như trên.

Slide nào lời đọc + engine + giọng không đổi thì bỏ qua (so qua audioKey), nên sửa một slide chỉ đọc lại slide đó.
"""
import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

STATE = Path(os.environ.get("JAVIS_STATE_DIR") or Path.home() / ".javis")
VC = STATE / "vendor" / "voice-clone"
TEMPLATE_LIB = STATE / "vendor" / "bai-giang-remotion"
F5_PY = VC / "f5" / ".venv" / "bin" / "python"
OV_PY = VC / "openvoice" / ".venv" / "bin" / "python"
CLONE_SCRIPTS = Path(__file__).resolve().parents[2] / "nhan-ban-giong-viet" / "scripts"


def loi(msg):
    sys.exit(f"LỖI: {msg}")


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        loi(f"{Path(cmd[0]).name} thất bại:\n{(r.stderr or r.stdout)[-1500:]}")
    return r


def ffprobe_cmd():
    if shutil.which("ffprobe"):
        return ["ffprobe"]
    if (TEMPLATE_LIB / "node_modules" / ".bin" / "remotion").exists():
        return [str(TEMPLATE_LIB / "node_modules" / ".bin" / "remotion"), "ffprobe"]
    loi("không có ffprobe. Chạy scripts/ensure-template.sh trước (Remotion mang sẵn ffprobe).")


def ffmpeg_cmd():
    if shutil.which("ffmpeg"):
        return ["ffmpeg"]
    if (TEMPLATE_LIB / "node_modules" / ".bin" / "remotion").exists():
        return [str(TEMPLATE_LIB / "node_modules" / ".bin" / "remotion"), "ffmpeg"]
    loi("không có ffmpeg. Chạy scripts/ensure-template.sh trước.")


def duration(path):
    r = run(ffprobe_cmd() + ["-v", "error", "-show_entries", "format=duration",
                             "-of", "default=nw=1:nk=1", str(path)])
    return round(float(r.stdout.strip().splitlines()[-1]), 3)


def to_wav(src, dst):
    run(ffmpeg_cmd() + ["-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "24000", str(dst)])


async def edge_say(text, out, voice, rate):
    import edge_tts
    # Dịch vụ Edge không chính thức, hay cắt kết nối khi gọi dồn; thử lại có giãn cách.
    for lan in range(4):
        try:
            await edge_tts.Communicate(text, voice=voice, rate=rate).save(str(out))
            return
        except Exception as e:
            if lan == 3:
                loi(f"Edge-TTS không trả audio sau 4 lần ({type(e).__name__}). Thử lại sau ít phút.")
            await asyncio.sleep(3 * (lan + 1))


def f5_batch(jobs, ref, ref_text, speed):
    """jobs: [(text, out_path)]. Một lần nạp model cho cả bài."""
    if not F5_PY.exists():
        loi("chưa cài F5-TTS. Chạy skill nhan-ban-giong-viet: scripts/setup-f5.sh")
    with tempfile.TemporaryDirectory() as td:
        jf = Path(td) / "jobs.json"
        jf.write_text(json.dumps([{"text": t, "out": str(o)} for t, o in jobs], ensure_ascii=False),
                      encoding="utf-8")
        run([str(F5_PY), str(CLONE_SCRIPTS / "f5_batch.py"), "--jobs", str(jf),
             "--ref", str(ref), "--ref-text", ref_text, "--speed", str(speed)])


def openvoice_say(text, out, ref, voice, rate):
    if not OV_PY.exists():
        loi("chưa cài OpenVoice. Chạy skill nhan-ban-giong-viet: scripts/setup-openvoice.sh")
    with tempfile.TemporaryDirectory() as td:
        base_mp3 = Path(td) / "base.mp3"
        base = Path(td) / "base.wav"
        asyncio.run(edge_say(text, base_mp3, voice, rate))
        to_wav(base_mp3, base)
        run([str(OV_PY), str(CLONE_SCRIPTS / "openvoice_convert.py"), "--src", str(base),
             "--ref", str(ref), "--base-voice", voice, "--out", str(out)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--engine", choices=["edge", "f5", "openvoice"], default=None)
    ap.add_argument("--voice", default=None)
    ap.add_argument("--rate", default=None)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--ref")
    ap.add_argument("--ref-text", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    root = Path(a.dir).resolve()
    if (root / "nguon" / "lecture.json").exists():
        root = root / "nguon"
    jf = root / "lecture.json"
    if not jf.exists():
        loi(f"không thấy {jf}")
    lec = json.loads(jf.read_text(encoding="utf-8"))
    cfg = lec.setdefault("voice", {})
    engine = a.engine or cfg.get("engine") or "edge"
    voice = a.voice or cfg.get("voice") or "vi-VN-HoaiMyNeural"
    rate = a.rate or cfg.get("rate") or "+0%"
    ref = a.ref or cfg.get("ref")
    ref_text = a.ref_text or cfg.get("refText", "")
    if engine != "edge":
        if not ref:
            loi(f"engine {engine} cần --ref (file giọng mẫu 10-15 giây)")
        ref_path = (root / ref) if not os.path.isabs(ref) else Path(ref)
        if not ref_path.exists():
            loi(f"không thấy file giọng mẫu {ref_path}")
        if engine == "f5" and not ref_text.strip():
            loi("engine f5 cần --ref-text: đúng nguyên văn lời nói trong file mẫu")
    cfg.update({"engine": engine, "voice": voice, "rate": rate})
    if ref:
        cfg.update({"ref": ref, "refText": ref_text})

    only = {x.strip() for x in a.only.split(",") if x.strip()}
    (root / "audio").mkdir(exist_ok=True)
    lam = bo = 0
    pending = []
    for s in lec.get("slides", []):
        text = (s.get("narration") or "").strip()
        if only and s.get("id") not in only:
            continue
        if not text:
            s.pop("audio", None)
            s.pop("audioKey", None)
            continue
        key = hashlib.sha1(f"{engine}|{voice}|{rate}|{a.speed}|{ref}|{text}".encode()).hexdigest()[:16]
        ext = "mp3" if engine == "edge" else "wav"
        rel = f"audio/{s['id']}.{ext}"
        if not a.force and s.get("audioKey") == key and (root / rel).exists():
            bo += 1
            continue
        pending.append((s, text, key, rel))

    if engine == "f5" and pending:
        f5_batch([(t, root / r) for _, t, _, r in pending], ref_path, ref_text, a.speed)
    for s, text, key, rel in pending:
        out = root / rel
        if engine == "edge":
            asyncio.run(edge_say(text, out, voice, rate))
        elif engine == "openvoice":
            openvoice_say(text, out, ref_path, voice, rate)
        s["audio"] = rel
        s["audioKey"] = key
        s["durationSec"] = duration(out)
        lam += 1
        print(f"{s['id']}: {s['durationSec']}s")
        jf.write_text(json.dumps(lec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    jf.write_text(json.dumps(lec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tong = sum(float(s.get("durationSec") or 0) for s in lec.get("slides", []))
    print(f"Xong: đọc {lam} slide, giữ nguyên {bo}. Tổng lời đọc khoảng {tong:.0f} giây ({engine}).")


if __name__ == "__main__":
    main()
