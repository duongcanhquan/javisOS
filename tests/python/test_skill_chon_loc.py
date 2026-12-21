"""Router chọn lọc: cửa vào nhóm luôn nổi, ý định mọi lĩnh vực boost đúng hub.

    python tests/run.py skill_chon_loc
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))

import skill_router  # noqa: E402
import system_sync  # noqa: E402

_fails: list[str] = []


def check(name: str, cond: bool) -> None:
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


def _metas_day() -> list:
    metas = [
        {
            "slug": f"aaa-{i:02d}",
            "name": f"A{i}",
            "description": "skill alphabet sớm",
            "enabled": True,
        }
        for i in range(25)
    ]
    for slug, name, desc in (
        ("lam-video", "Làm video", "Điều phối làm video chọn pipeline"),
        ("marketing-hub", "Marketing", "Điều phối Marketing SEO ads copy"),
        ("thiet-ke", "Thiết kế", "Điều phối thiết kế landing UI sơ đồ slide"),
        ("nghien-cuu", "Nghiên cứu", "Điều phối nghiên cứu đề án thị trường"),
        ("phap-che", "Pháp chế", "Tư vấn pháp lý từ kho văn bản"),
        ("tai-chinh", "Tài chính", "Điều phối kế toán hóa đơn báo cáo tài chính"),
        ("tao-bai-giang", "Bài giảng", "Điều phối tạo bài giảng"),
        ("noi-dung", "Nội dung", "Điều phối viết nội dung slide tóm tắt"),
        ("van-hanh", "Vận hành", "Điều phối quy trình họp đề xuất"),
        ("van-phong", "Văn phòng", "Điều phối file Word PDF Excel PowerPoint"),
        ("nang-suat", "Năng suất", "Điều phối tổng kết sáng họp việc"),
        ("javis-builder", "Javis Builder", "Tạo hoặc sửa năng lực Javis"),
        ("query-wiki", "Query Wiki", "Khai thác tri thức Second Brain"),
        ("slide-wright", "Slide Wright", "Slide pitch HTML đẹp"),
        ("landing-page", "Landing", "Landing page HTML"),
        ("deep-research", "Deep Research", "Nghiên cứu sâu có nguồn"),
        ("zzz-cuoi", "Cuối", "skill alphabet muộn"),
    ):
        metas.append({
            "slug": slug,
            "name": name,
            "description": desc,
            "enabled": True,
        })
    return metas


metas = _metas_day()

# ---- pin cửa vào khi không có hint ----
no_hint = skill_router.pick_for_router(metas, hint="")
no_slugs = [s["slug"] for s in no_hint]
check("không hint: vẫn ≤ cap", len(no_hint) <= skill_router.SKILL_LIST_MAX)
for hub in skill_router.HUB_SKILLS:
    check(f"không hint: pin cửa vào {hub}", hub in no_slugs)
check(
    "không hint: cửa vào đứng trước skill alphabet",
    no_slugs.index("lam-video") < no_slugs.index("aaa-00"),
)

# ---- boost ý định mọi nhóm ----
CASES = (
    ("Làm giúp mình một video giải thích 60 giây", "lam-video"),
    ("Chạy chiến dịch marketing và viết ads", "marketing-hub"),
    ("Thiết kế landing page cho khóa học", "thiet-ke"),
    ("Nghiên cứu đề án mở ngành mới", "nghien-cuu"),
    ("Rà pháp chế giúp mình hợp đồng này", "phap-che"),
    ("Đọc hóa đơn và lập báo cáo tài chính", "tai-chinh"),
    ("Làm bài giảng về quang hợp", "tao-bai-giang"),
    ("Viết nội dung và tóm tắt video giúp mình", "noi-dung"),
    ("Xây quy trình vận hành phòng kinh doanh", "van-hanh"),
    ("Xuất file Word và PDF báo cáo", "van-phong"),
    ("Tổng kết sáng nay và lịch họp", "nang-suat"),
    ("Tạo skill mới cho Javis", "javis-builder"),
    ("Wiki có gì về quy trình nhập hàng", "query-wiki"),
)
for hint, slug in CASES:
    picked = skill_router.pick_for_router(metas, hint=hint)
    slugs = [s["slug"] for s in picked]
    check(f"hint «{hint[:28]}» → {slug}", slug in slugs)
    if slug in slugs:
        check(f"hint «{hint[:28]}» → {slug} gần đầu", slugs.index(slug) < 5)

# giữ boost cũ
picked_slide = skill_router.pick_for_router(metas, hint="Làm pitch deck trình chiếu")
check("giữ boost slide-wright", "slide-wright" in [s["slug"] for s in picked_slide])

# ---- footer chọn lọc ----
foot = skill_router.intent_router_footer()
check("footer có luật chọn lọc", "CHỌN LỌC" in foot or "chọn lọc" in foot.lower())
check("footer: 1 skill chính", "1 skill chính" in foot or "một skill chính" in foot.lower())
check("footer: tối đa 2 phụ", "2 skill phụ" in foot or "hai skill phụ" in foot.lower())
for hub in (
    "lam-video", "thiet-ke", "nghien-cuu", "phap-che", "tai-chinh",
    "marketing-hub", "tao-bai-giang",
):
    check(f"footer nhắc {hub}", hub in foot)
check("footer không em dash", "\u2014" not in foot)
check("HUB_SKILLS không rỗng", len(skill_router.HUB_SKILLS) >= 10)

# ---- cửa vào hệ thống: có catalog chọn thật, không chỉ trỏ tên ----
HUB_FILES = {
    "lam-video": ("pipeline", "brief"),
    "marketing-hub": ("Menu chọn", "SEO"),
    "thiet-ke": ("landing-page", "diagram-design"),
    "nghien-cuu": ("deep-research", "nghien-cuu-thi-truong"),
    "phap-che": ("soan-va-tham-dinh-hop-dong", "so-sanh-van-ban-phap-ly"),
    "tai-chinh": ("doc-hoa-don", "so-ke-toan-kep"),
    "tao-bai-giang": ("Slide", "Video"),
    "noi-dung": ("slide-wright", "humanizer"),
    "van-hanh": ("quy-trinh-van-hanh", "họp"),
    "van-phong": ("docx", "xlsx"),
    "nang-suat": ("tong-ket-sang", "weekly-review"),
}
sys_dir = system_sync.SYSTEM_SKILLS_DIR
for slug, needles in HUB_FILES.items():
    path = sys_dir / slug / "SKILL.md"
    check(f"cửa vào {slug} tồn tại", path.is_file())
    if not path.is_file():
        continue
    text = path.read_text(encoding="utf-8")
    check(f"{slug} không em dash", "\u2014" not in text)
    for needle in needles:
        check(f"{slug} catalog có {needle}", needle.lower() in text.lower())
    check(
        f"{slug} có luật kết hợp hoặc chọn",
        "kết hợp" in text.lower() or "chọn" in text.lower() or "menu" in text.lower(),
    )

if _fails:
    print("FAILED:", ", ".join(_fails))
    raise SystemExit(1)
print("ALL PASS")
