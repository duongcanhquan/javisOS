#!/usr/bin/env python3
"""Ghép PNG Slidev + ghi chú thành nguon/lecture.json (layout fullimage) cho video-bai-giang.

    python3 build_lecture.py <notes.json> <thư mục nguon>

Giữ audio/audioKey/durationSec của slide cũ nếu lời đọc không đổi, để voice.py không đọc lại.
"""
import json
import re
import sys
from pathlib import Path


def plain(note):
    # Ghi chú Slidev là Markdown/HTML; giọng đọc chỉ cần chữ trơn.
    t = re.sub(r"<[^>]+>", " ", note)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[*_`#>]+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def main():
    notes = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["slides"]
    src = Path(sys.argv[2])
    pngs = sorted((src / "slides").glob("*.png"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    if not pngs:
        sys.exit("LỖI: Slidev không xuất ra PNG nào")
    if len(pngs) != len(notes):
        print(f"CẢNH BÁO: {len(pngs)} ảnh nhưng {len(notes)} ghi chú; ghép theo thứ tự, thiếu thì để trống.",
              file=sys.stderr)

    jf = src / "lecture.json"
    old = json.loads(jf.read_text(encoding="utf-8")) if jf.exists() else {}
    cu = {s.get("id"): s for s in old.get("slides", [])}

    slides = []
    for i, png in enumerate(pngs):
        sid = f"s{i + 1:02d}"
        n = notes[i] if i < len(notes) else {}
        s = {"id": sid, "layout": "fullimage", "title": n.get("title", ""),
             "image": f"slides/{png.name}", "narration": plain(n.get("note", ""))}
        o = cu.get(sid, {})
        if o.get("narration") == s["narration"]:
            for k in ("audio", "audioKey", "durationSec"):
                if k in o:
                    s[k] = o[k]
        slides.append(s)

    title = next((s["title"] for s in slides if s["title"]), src.parent.name)
    lec = {**old, "title": old.get("title") or title, "slides": slides}
    jf.write_text(json.dumps(lec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    co_loi = sum(1 for s in slides if s["narration"])
    print(f"{len(slides)} slide, {co_loi} slide có lời đọc -> {jf}")


if __name__ == "__main__":
    main()
