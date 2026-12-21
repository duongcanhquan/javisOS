"""Skill đọc trạng thái thật: POS, Pancake, Zalo, Omicall. Không bịa số.

    python tests/run.py doc_trang_thai
"""
from __future__ import annotations

import sys
from pathlib import Path

from _paths import ROOT, SERVER  # noqa: E402,F401
import skill_router  # noqa: E402
import system_sync  # noqa: E402

_fails: list[str] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    print(("ok   " if cond else "FAIL ") + name + (("  [" + extra + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


sys_dir = Path(system_sync.SYSTEM_SKILLS_DIR)
skill_path = sys_dir / "doc-trang-thai" / "SKILL.md"
check("skill hệ thống doc-trang-thai tồn tại", skill_path.is_file(), str(skill_path))

if skill_path.is_file():
    raw = skill_path.read_text(encoding="utf-8")
    meta, body = skill_router.split_frontmatter(raw)
    desc = meta.get("description") or ""
    desc_en = meta.get("description_en") or ""
    check("description là chuỗi", isinstance(desc, str) and bool(desc.strip()))
    check("description ≤150", isinstance(desc, str) and len(desc) <= skill_router.SKILL_DESC_MAX,
          str(len(desc) if isinstance(desc, str) else desc))
    check("description_en ≤150", isinstance(desc_en, str) and 0 < len(desc_en) <= skill_router.SKILL_DESC_MAX,
          str(len(desc_en) if isinstance(desc_en, str) else desc_en))
    check("group Năng suất hoặc Vận hành", meta.get("group") in ("Năng suất", "Vận hành"))
    check("không em dash", "\u2014" not in raw and "\u2013" not in raw)
    low = raw.lower()
    for needle in (
        "javis_connections",
        "pancake-pos",
        "pancake-chat",
        "zalo",
        "omicall",
        "không bịa",
        "pos_statistics",
        "pancake_conversations_list",
        "zalo_list_threads",
        "search_calls",
    ):
        check(f"skill nhắc {needle}", needle.lower() in low)
    check("skill nói thiếu nguồn thì báo thiếu", "chưa" in low or "thiếu" in low)
    check("skill cấm gửi tin / tạo đơn khi chỉ đọc trạng thái",
          "không gửi" in low or "chỉ đọc" in low)

sang = (sys_dir / "tong-ket-sang" / "SKILL.md").read_text(encoding="utf-8")
check("tổng kết sáng đọc thêm POS/Zalo/Pancake/Omicall",
      "POS" in sang and "Zalo" in sang and "Pancake" in sang and "Omicall" in sang)
check("tổng kết sáng không em dash", "\u2014" not in sang)

hub = (sys_dir / "nang-suat" / "SKILL.md").read_text(encoding="utf-8")
check("cửa năng suất chọn doc-trang-thai", "doc-trang-thai" in hub)

van = (sys_dir / "van-hanh" / "SKILL.md").read_text(encoding="utf-8")
check("cửa vận hành chọn doc-trang-thai", "doc-trang-thai" in van)

metas = [
    {"slug": f"aaa-{i:02d}", "name": f"A{i}", "description": "skill alphabet sớm", "enabled": True}
    for i in range(25)
]
for slug, name, desc in (
    ("nang-suat", "Năng suất", "Điều phối tổng kết sáng họp việc"),
    ("van-hanh", "Vận hành", "Điều phối quy trình họp đề xuất"),
    ("doc-trang-thai", "Đọc trạng thái", "Đọc trạng thái thật từ POS Pancake Zalo Omicall"),
    ("tong-ket-sang", "Tổng kết sáng", "Tổng kết sáng email lịch"),
    ("zzz-cuoi", "Cuối", "skill alphabet muộn"),
):
    metas.append({"slug": slug, "name": name, "description": desc, "enabled": True})

picked = skill_router.pick_for_router(metas, hint="Doanh thu hôm nay và cuộc gọi nhỡ Omicall")
slugs = [s["slug"] for s in picked]
check("hint trạng thái KD nổi doc-trang-thai", "doc-trang-thai" in slugs, str(slugs[:8]))
if "doc-trang-thai" in slugs:
    check("hint trạng thái KD đưa doc-trang-thai gần đầu", slugs.index("doc-trang-thai") < 5)

if _fails:
    print("FAILED:", ", ".join(_fails))
    sys.exit(1)
print("ALL PASS")
