#!/usr/bin/env python3
"""Canh endpoint Bộ Video / Bộ Proposal tồn tại và ghi đúng file vào brain tạm."""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

_tmp = Path(tempfile.mkdtemp(prefix="javis-seed-video-"))
(_tmp / "brain").mkdir()
os.environ["BRAINS_DIR"] = str(_tmp)

import main  # noqa: E402

if hasattr(main, "BRAINS_DIR"):
    main.BRAINS_DIR = _tmp


def check(msg, cond):
    print(("ok  " if cond else "FAIL") + " " + msg)
    if not cond:
        raise SystemExit(1)


body = asyncio.run(main.studio_seed_video(brain="brain"))
check("seed-video ok", body.get("ok") is True)
check("workflow slug đúng", body.get("workflow") == "bo-video-da-pipeline")

agents_dir = main._agents_dir("brain")
wf_dir = main._workflows_dir("brain")
for slug in ("nghien-cuu-chu-de-video", "bien-kich-video", "dao-dien-video", "kiem-chung-video"):
    check(f"có agent {slug}", (agents_dir / f"{slug}.md").is_file())
check("có workflow bo-video-da-pipeline", (wf_dir / "bo-video-da-pipeline.md").is_file())

sk = ROOT / ".claude" / "skills" / "lam-video" / "SKILL.md"
check("skill lam-video tồn tại", sk.is_file())
text = sk.read_text(encoding="utf-8")
check("lam-video có group Video", "Video" in text and "group:" in text)
check("lam-video có cổng brief", "Cổng brief" in text or "cổng brief" in text.lower())
check("lam-video có đường Remotion bỏ nghiên cứu", "Không chạy `deep-research`" in text)
check("lam-video render bằng npx remotion", "npx remotion render" in text)
check("catalog pipeline đi kèm",
      (ROOT / ".claude/skills/lam-video/references/catalog.md").is_file())
check("brief-checklist đi kèm",
      (ROOT / ".claude/skills/lam-video/references/brief-checklist.md").is_file())

body2 = asyncio.run(main.studio_seed_strategy(brain="brain"))
check("seed-strategy ok", body2.get("ok") is True)


# deep-research phải gắn vào agent nghiên cứu video
ag = (agents_dir / "nghien-cuu-chu-de-video.md").read_text(encoding="utf-8")
check("agent nghiên cứu video gắn deep-research", "deep-research" in ag)
check("agent nghiên cứu bắt buộc cổng brief", "CỔNG BRIEF" in ag or "cổng brief" in ag.lower())
check("agent nghiên cứu CẤM giả định brief", "CẤM giả định" in ag)
check("agent nghiên cứu có ngoại lệ Remotion", "NGOẠI LỆ REMOTION" in ag)
check("skill deep-research tồn tại", (ROOT / ".claude/skills/deep-research/SKILL.md").is_file())
check("agy nhắc render Remotion", "npx remotion render" in main.antigravity_cli._GHI_CHU_TOOL_AGY)
check("agy nhắc gửi mảng lồng dạng chuỗi JSON",
      "chuỗi JSON" in main.antigravity_cli._GHI_CHU_TOOL_AGY)
_agy = main.antigravity_cli.AntigravityCLI(cwd=str(_tmp), instructions="luat")
check("prompt agy có chú thích tool", "run_command" in _agy._gop_prompt("lam video"))

print("OK - test_seed_video")
