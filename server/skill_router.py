"""
skill_router.py - Nguồn chân lý DUY NHẤT cho việc khám phá skill, dùng chung bởi main.py và
mcp_hub.py để hai nơi KHÔNG bao giờ lệch nhau (tránh cảnh "API thấy skill mới, CLI thấy skill cũ").

Bố trí thư mục skill trong 1 brain:
  - CANONICAL (nơi ghi chuẩn) = <brain>/skills/<slug>/SKILL.md   (phẳng, cùng hướng agents/workflows/memory)
  - FALLBACK đọc (tương thích ngược, KHÔNG ghi vào đây):
        <brain>/.claude/skills/<slug>   - legacy + là bản MIRROR cho Claude Code native (cwd=brain)
        <brain>/.agents/<slug>          - vị trí rất cũ
  - Skill TẮT: <base>/.disabled/<slug>

Nguyên tắc độc lập engine: đây là router do Javis SỞ HỮU. Mọi engine (Claude/Codex/OpenRouter/
OpenAI/Anthropic API) dùng skill qua router này (list bơm vào system prompt + tool javis_use_skill),
KHÔNG phụ thuộc cơ chế native của Claude. `.claude/skills` chỉ là bản mirror phái sinh (bonus).

Mọi hàm ở đây CHỈ ĐỌC, an toàn OSError. Việc GHI/DI CHUYỂN (migration legacy → canonical, mirror
canonical → .claude) nằm ở system_sync.py.

Module này cũng sở hữu TRẦN HIỂN THỊ (SKILL_DESC_MAX / SKILL_LIST_MAX) - trước đây mỗi nơi
tự cắt một kiểu (60 ở hub, 100 ở system prompt, 140 ở fallback) nên người viết skill không
biết mình bị chấm theo thước nào.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional
import hashlib

import fastyaml

# slug 1 đoạn an toàn (không '/', không '..') → chống path traversal khi join base/slug
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Khoá frontmatter theo ngôn ngữ: `description_en`, `name_en`, ... Chỉ 2 ký tự mã ngôn ngữ,
# cùng dạng chuẩn hoá với lang_registry.chuan_hoa (vi/en/th...).
_KHOA_NGON_NGU_RE = re.compile(r"^(name|description)_([a-z]{2})$")

# Thứ tự ưu tiên đọc: canonical trước, rồi các fallback (canonical "thắng" khi trùng slug).
_READ_BASES = ("skills", ".claude/skills", ".agents")

# Trần độ dài description khi bơm vào router (system prompt + mô tả tool javis_use_skill).
# Dài hơn là BỊ CẮT IM LẶNG → phần đuôi không tới engine, skill không route được. Vì vậy
# trần này được ÉP ở mọi chỗ GHI (POST /skills, learn.py), không chỉ cắt lúc hiển thị.
# Ví dụ trigger đầy đủ thuộc về mục '## Khi nào dùng' trong thân file, nơi không bị cắt.
SKILL_DESC_MAX = 150

# Số skill tối đa liệt kê trong router. Nhiều hơn → trỏ sang Javis/index.md.
SKILL_LIST_MAX = 20

# Cửa vào nhóm: luôn được ghim vào router khi không có hint, để việc chung
# ("làm video", "thiết kế", "nghiên cứu đề án") không rơi vào skill chuyên môn đoán mò.
# Mỗi slug phải là skill điều phối CÓ luật chọn thật, không phải file chỉ trỏ tên.
HUB_SKILLS: tuple[str, ...] = (
    "lam-video",
    "marketing-hub",
    "thiet-ke",
    "nghien-cuu",
    "phap-che",
    "tai-chinh",
    "tao-bai-giang",
    "noi-dung",
    "van-hanh",
    "van-phong",
    "nang-suat",
    "javis-builder",
    "query-wiki",
)

# Cụm mở đầu sáo rỗng: mọi skill đều mở y hệt nhau nên nó đốt ngân sách ký tự mà không
# phân biệt được skill nào với skill nào. Cấm ở chỗ ghi.
_DESC_BOILERPLATE_RE = re.compile(
    r"^\s*(kích\s+hoạt\s+khi"
    r"|sử\s+dụng\s+skill\s+này\s+khi"
    r"|dùng\s+skill\s+này\s+khi"
    r"|skill\s+này\s+(dùng|được\s+dùng)"
    r"|use\s+this\s+skill\s+when"
    r"|activate\s+when)",
    re.I,
)


def validate_description(desc) -> Optional[str]:
    """None = hợp lệ. Chuỗi = lý do từ chối (tiếng Việt, hiện thẳng cho user).
    Hàm THUẦN (không I/O) nên vẫn đúng hợp đồng read-only của module."""
    d = (desc or "").strip()
    if not d:
        return None    # rỗng là hợp lệ: POST /skills có body-fallback lo
    if len(d) > SKILL_DESC_MAX:
        return (f"description dài {len(d)} ký tự, vượt trần {SKILL_DESC_MAX}. Router cắt "
                f"đúng ở {SKILL_DESC_MAX} nên phần dư MẤT IM LẶNG và skill không route "
                "được. Đưa ví dụ trigger xuống mục '## Khi nào dùng' trong thân file.")
    if _DESC_BOILERPLATE_RE.match(d):
        return ("description mở đầu bằng cụm sáo rỗng (vd 'Kích hoạt khi ...'). Mọi skill "
                "đều mở như vậy nên nó đốt ngân sách mà không phân biệt gì. Nêu thẳng "
                "năng lực, vd 'Tóm tắt biên bản họp thành danh sách việc cần làm.'")
    return None


def theo_ngon_ngu(meta: dict, khoa: str, lang: str = "") -> str:
    """Giá trị của `khoa` trong frontmatter, ưu tiên bản đúng ngôn ngữ.

    `description_en` khi đang trả lời tiếng Anh, ngược lại `description` gốc. Thiếu bản dịch
    thì RƠI VỀ bản gốc chứ không rơi về rỗng: mô tả tiếng Việt vẫn định tuyến được (model đọc
    được cả hai), còn mô tả rỗng thì skill BIẾN MẤT khỏi router - hỏng nặng hơn hẳn.

    Đây cũng là lý do bản dịch mô tả skill là bước TUỲ CHỌN khi thêm một ngôn ngữ mới: thiếu
    nó Javis vẫn chạy đúng, chỉ là danh sách skill hiện chữ Việt.
    """
    if not isinstance(meta, dict):
        return ""
    lang = str(lang or "").strip().lower()[:2]
    if lang:
        v = meta.get(f"{khoa}_{lang}")
        if isinstance(v, str) and v.strip():
            return v.strip()
    v = meta.get(khoa)
    return v.strip() if isinstance(v, str) else ""


def la_khoa_ngon_ngu(khoa) -> bool:
    """True nếu đây là khoá bản dịch (`description_en`, `name_th`...). Dùng ở chỗ GHI để giữ
    lại key mà form không gửi lên."""
    return bool(_KHOA_NGON_NGU_RE.match(str(khoa or "")))


def ban_dich(meta: dict, khoa: str = "description") -> dict:
    """{mã ngôn ngữ: giá trị} của mọi bản dịch có trong frontmatter. Dùng cho test canary và
    cho chỗ GHI (giữ lại key phụ thay vì xoá trắng)."""
    out = {}
    if not isinstance(meta, dict):
        return out
    for k, v in meta.items():
        m = _KHOA_NGON_NGU_RE.match(str(k))
        if m and m.group(1) == khoa and isinstance(v, str) and v.strip():
            out[m.group(2)] = v.strip()
    return out


def skills_base(root, canonical: bool = True) -> Path:
    """Thư mục skill trong brain. canonical=True → <root>/skills (nơi ghi chuẩn);
    canonical=False → <root>/.claude/skills (bản mirror cho Claude native + legacy)."""
    root = Path(root)
    return root / "skills" if canonical else root / ".claude" / "skills"


def mirror_base(root) -> Path:
    """Nơi đặt bản mirror để Claude Code nạp native ở ngữ cảnh cwd=brain."""
    return Path(root) / ".claude" / "skills"


def valid_slug(slug: str) -> bool:
    slug = str(slug or "").strip()
    return bool(slug) and ".." not in slug and bool(_SLUG_RE.match(slug))


def resolve_skill_file(root, slug: str) -> Optional[Path]:
    """Path SKILL.md của 1 skill ĐANG BẬT, tìm theo thứ tự canonical → .claude → .agents.
    None nếu slug không hợp lệ hoặc không tồn tại. slug đã validate (1 đoạn, không '..') nên
    join base/slug không thoát ra ngoài base."""
    if not valid_slug(slug):
        return None
    slug = str(slug).strip()
    root = Path(root)
    for base in _READ_BASES:
        f = root / base / slug / "SKILL.md"
        try:
            if f.is_file():
                return f
        except OSError:
            continue
    return None


def split_frontmatter(text: str):
    """(meta dict, body). Không có frontmatter → ({}, text). Tha lỗi YAML."""
    if (text or "").startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                meta = fastyaml.safe_load(parts[1]) or {}
            except Exception:
                meta = {}
            return (meta if isinstance(meta, dict) else {}), parts[2]
    return {}, (text or "")


def read_frontmatter_only(smd: Path, max_bytes: int = 16384) -> tuple[dict, str]:
    """Read only the bounded YAML header. Phase 8 discovery must never ingest body text."""
    try:
        with smd.open("rb") as fh:
            raw = fh.read(max(512, int(max_bytes)))
    except OSError:
        return {}, ""
    if not raw.startswith(b"---"):
        return {}, ""
    end = raw.find(b"\n---", 3)
    if end < 0:
        return {}, ""
    header = raw[3:end].decode("utf-8", errors="replace")
    try:
        meta = fastyaml.safe_load(header) or {}
    except Exception:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), hashlib.sha256(
        header.encode("utf-8", errors="replace")
    ).hexdigest()


def _meta_of(smd: Path, lang: str = "") -> dict:
    """Bóc {name, description, group} từ 1 file SKILL.md (description rỗng → lấy dòng đầu body).
    lang: chọn bản `description_<lang>` / `name_<lang>` nếu skill có, rơi về bản gốc nếu không."""
    try:
        text = smd.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {"name": smd.parent.name, "description": "", "group": "Chung"}
    meta, body = split_frontmatter(text)
    body = (body or "").strip()
    desc = theo_ngon_ngu(meta, "description", lang) or (
        body.split("\n")[0][:SKILL_DESC_MAX] if body else "")
    return {"name": theo_ngon_ngu(meta, "name", lang) or smd.parent.name,
            "description": desc,
            "group": meta.get("group") or "Chung"}


def _iter_skill_dirs(base: Path):
    """Yield các thư mục skill (có SKILL.md) trong base, bỏ .disabled."""
    try:
        for d in sorted(base.iterdir()):
            if d.is_dir() and d.name != ".disabled" and (d / "SKILL.md").is_file():
                yield d
    except OSError:
        return


def list_skills(root, lang: str = "") -> list:
    """Mọi skill trong brain (bật + tắt), de-dup theo slug (canonical thắng - kể cả trạng thái
    bật/tắt). Mỗi item: {slug, name, description, group, enabled, source, path}.
    lang: ngôn ngữ hiển thị/định tuyến (xem theo_ngon_ngu). Rỗng = bản gốc trong file."""
    root = Path(root)
    out, seen = [], set()

    def add(d: Path, source: str, enabled: bool):
        slug = d.name
        if slug in seen:
            return
        seen.add(slug)
        m = _meta_of(d / "SKILL.md", lang)
        out.append({"slug": slug, "name": m["name"], "description": m["description"],
                    "group": m["group"], "enabled": enabled, "source": source,
                    "path": str(d / "SKILL.md")})

    def scan_base(base_rel: str):
        base = root / base_rel
        for d in _iter_skill_dirs(base):        # BẬT
            add(d, base_rel, True)
        dis = base / ".disabled"                # TẮT
        try:
            if dis.is_dir():
                for d in sorted(p for p in dis.iterdir()
                                if p.is_dir() and (p / "SKILL.md").is_file()):
                    add(d, base_rel, False)
        except OSError:
            pass

    scan_base("skills")           # canonical: quyết định trạng thái, thắng mọi fallback
    scan_base(".claude/skills")   # legacy / mirror
    for d in _iter_skill_dirs(root / ".agents"):   # rất cũ (chỉ bật)
        add(d, ".agents", True)
    return out


def list_enabled_meta(root, lang: str = "") -> list:
    """Chỉ các skill đang BẬT (dùng để bơm router vào system prompt + mô tả tool javis_use_skill)."""
    return [s for s in list_skills(root, lang) if s.get("enabled")]


# Từ khoá → skill cần nổi lên khi câu user khớp (router chỉ liệt kê SKILL_LIST_MAX skill
# theo alphabet nên skill muộn chữ cái như slide-wright/proposal dễ biến mất khỏi prompt).
# Mỗi bộ: (từ khoá thường, slug). Khớp không dấu + có dấu.
_INTENT_BOOSTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        (
            "slide", "slides", "pitch", "deck", "powerpoint", "pptx", "ppt",
            "trình chiếu", "trinh chieu", "thuyết trình", "thuyet trinh",
            "bài thuyết trình", "pdf trình chiếu", "pdf chieu", "deck html",
            "làm slide", "lam slide", "tạo slide", "tao slide", "pitch deck",
        ),
        "slide-wright",
    ),
    (
        (
            "proposal", "chiến lược", "chien luoc", "go-to-market", "gtm",
            "pitch strategy", "đề xuất chiến lược", "de xuat chien luoc",
        ),
        "proposal-chien-luoc",
    ),
    (
        (
            "xuất pdf", "xuat pdf", "xuất pptx", "xuat pptx", "gói nghiên cứu",
            "goi nghien cuu", "pack research", "export research",
        ),
        "xuat-goi-nghien-cuu",
    ),
    (
        (
            "nghiên cứu thị trường", "nghien cuu thi truong", "tam/sam/som",
            "jtbd", "đối thủ", "doi thu", "market research",
        ),
        "nghien-cuu-thi-truong",
    ),
    (
        (
            "kế hoạch marketing", "ke hoach marketing", "marketing plan",
            "lịch content", "lich content",
        ),
        "ke-hoach-marketing",
    ),
    (
        (
            "humanize", "humaniser", "humanizer", "check ai", "check AI",
            "dấu AI", "dau AI", "dấu viết AI", "dau viet AI", "giọng AI", "giong AI",
            "bớt AI", "bot AI", "bớt giọng AI", "viết lại tự nhiên", "viet lai tu nhien",
            "giống ChatGPT", "giong chatgpt", "AI-tell", "ai tell", "remove AI tells",
            "make this sound human", "does this read like AI",
        ),
        "humanizer",
    ),
    (
        (
            "làm video", "lam video", "tạo video", "tao video", "làm phim", "lam phim",
            "video giải thích", "video giai thich", "render video", "mp4",
            "paperdesign", "remotion", "motion graphic",
        ),
        "lam-video",
    ),
    (
        (
            "marketing", "chiến dịch", "chien dich", "quảng cáo", "quang cao",
            "seo", "copy marketing", "email marketing", "facebook ads",
        ),
        "marketing-hub",
    ),
    (
        (
            "thiết kế", "thiet ke", "landing", "landing page", "giao diện", "giao dien",
            "ui ", "ux ", "mockup", "infographic", "sơ đồ", "so do", "design file",
            "file thiết kế", "file thiet ke",
        ),
        "thiet-ke",
    ),
    (
        (
            "nghiên cứu", "nghien cuu", "đề án", "de an", "research",
            "khảo sát thị trường", "khao sat thi truong", "đào sâu chủ đề",
        ),
        "nghien-cuu",
    ),
    (
        (
            "pháp chế", "phap che", "pháp lý", "phap ly", "hợp đồng", "hop dong",
            "nghị định", "nghi dinh", "thông tư", "thong tu", "điều khoản", "dieu khoan",
        ),
        "phap-che",
    ),
    (
        (
            "tài chính", "tai chinh", "kế toán", "ke toan", "hóa đơn", "hoa don",
            "báo cáo tài chính", "bao cao tai chinh", "sổ sách", "so sach",
            "dòng tiền", "dong tien",
        ),
        "tai-chinh",
    ),
    (
        (
            "bài giảng", "bai giang", "giáo án", "giao an", "bài dạy", "bai day",
            "khóa học", "khoa hoc",
        ),
        "tao-bai-giang",
    ),
    (
        (
            "nội dung", "noi dung", "viết bài", "viet bai", "tóm tắt video",
            "tom tat video", "bài phát biểu", "bai phat bieu",
        ),
        "noi-dung",
    ),
    (
        (
            "vận hành", "van hanh", "quy trình", "quy trinh", "sop",
            "đề xuất hợp tác", "de xuat hop tac",
        ),
        "van-hanh",
    ),
    (
        (
            "file word", "file pdf", "file excel", "docx", "xlsx",
            "xuất word", "xuat word", "xuất pdf", "xuất excel",
            "powerpoint file", "file văn phòng", "file van phong",
        ),
        "van-phong",
    ),
    (
        (
            "tổng kết sáng", "tong ket sang", "năng suất", "nang suat",
            "việc hôm nay", "viec hom nay", "weekly review", "tổng kết tuần",
        ),
        "nang-suat",
    ),
    (
        (
            "tình hình shop", "tinh hinh shop", "trạng thái cửa hàng", "trang thai cua hang",
            "doanh thu hôm nay", "doanh thu hom nay", "đơn hàng hôm nay", "don hang hom nay",
            "cuộc gọi nhỡ", "cuoc goi nho", "tin chưa trả lời", "tin chua tra loi",
            "hội thoại pancake", "hoi thoai pancake", "omicall", "pancake chat",
            "tồn kho", "ton kho", "ticket omicall",
        ),
        "doc-trang-thai",
    ),
    (
        (
            "tạo skill", "tao skill", "tạo agent", "tao agent", "tạo workflow",
            "javis-builder", "thêm năng lực", "them nang luc",
        ),
        "javis-builder",
    ),
    (
        (
            "wiki có gì", "trong wiki", "second brain", "query wiki",
            "tri thức trong", "tri thuc trong",
        ),
        "query-wiki",
    ),
)

_WORD_RE = re.compile(r"[^\W_]{2,}", re.UNICODE)


def _hub_metas(enabled: list, by_slug: dict) -> list:
    """Cửa vào đang BẬT, đúng thứ tự HUB_SKILLS."""
    out = []
    for slug in HUB_SKILLS:
        s = by_slug.get(slug)
        if s is not None:
            out.append(s)
    return out


def pick_for_router(metas: list, hint: str = "", cap: int | None = None) -> list:
    """Chọn tối đa `cap` skill BẬT để bơm router: ưu tiên khớp `hint`, rồi cửa vào, rồi alphabet.

    Không có hint → ghim cửa vào nhóm trước, rồi mới điền skill còn lại.
    Có hint → cộng điểm từ khoá + INTENT_BOOSTS để skill muộn chữ cái vẫn vào top.
    """
    if cap is None:
        cap = SKILL_LIST_MAX
    enabled = [s for s in (metas or []) if s.get("enabled", True)]
    if not enabled:
        return []
    by_slug = {str(s.get("slug") or ""): s for s in enabled}
    q = (hint or "").strip().lower()
    if not q:
        out: list = []
        seen: set[str] = set()
        for s in _hub_metas(enabled, by_slug):
            slug = str(s.get("slug") or "")
            if slug in seen:
                continue
            out.append(s)
            seen.add(slug)
            if len(out) >= cap:
                return out
        for s in enabled:
            slug = str(s.get("slug") or "")
            if slug in seen:
                continue
            out.append(s)
            seen.add(slug)
            if len(out) >= cap:
                break
        return out

    terms = set(_WORD_RE.findall(q))
    scores: dict[str, int] = {}

    for s in enabled:
        slug = str(s.get("slug") or "")
        hay = " ".join([
            slug,
            str(s.get("name") or ""),
            str(s.get("description") or ""),
            str(s.get("group") or ""),
        ]).lower()
        score = 8 if q in hay else 0
        score += sum(1 for w in terms if w in hay)
        if score:
            scores[slug] = scores.get(slug, 0) + score

    for keys, slug in _INTENT_BOOSTS:
        if slug not in by_slug:
            continue
        if any(k in q for k in keys):
            scores[slug] = scores.get(slug, 0) + 40

    ranked = sorted(
        ((sc, slug) for slug, sc in scores.items() if sc > 0),
        key=lambda x: (-x[0], x[1]),
    )
    out: list = []
    seen: set[str] = set()
    for _sc, slug in ranked:
        if slug in seen:
            continue
        out.append(by_slug[slug])
        seen.add(slug)
        if len(out) >= cap:
            return out
    # Còn chỗ: ưu tiên cửa vào chưa vào danh sách, rồi mới skill alphabet.
    for s in _hub_metas(enabled, by_slug) + enabled:
        slug = str(s.get("slug") or "")
        if slug in seen:
            continue
        out.append(s)
        seen.add(slug)
        if len(out) >= cap:
            break
    return out


def intent_router_footer() -> str:
    """Dòng ưu tiên ý định luôn gắn sau danh sách skill (dù skill không nằm trong top N)."""
    return (
        "CHỌN LỌC SKILL (luôn đúng, mọi lĩnh vực):\n"
        "- Việc trả lời ngay được thì không nạp skill.\n"
        "- Việc thuộc nhóm đông skill thì NẠP cửa vào của nhóm trước, làm theo luật chọn "
        "trong skill đó, rồi mới nạp skill chuyên môn.\n"
        "- Kết hợp: 1 skill chính làm ra sản phẩm + tối đa 2 skill phụ. Không nạp cả nhóm.\n"
        "- Mơ hồ về đầu ra (video kiểu gì, landing hay UI, nghiên cứu nhanh hay đề án) thì "
        "hỏi đúng 1 câu. Thiếu key/máy thì đổi đường còn chạy được, nói rõ thiếu gì.\n"
        "- Soát sản phẩm với brief trước khi giao.\n"
        "CỬA VÀO THEO NHÓM:\n"
        "- video / làm phim / mp4 → `lam-video`.\n"
        "- marketing / SEO / ads / copy / email MKT → `marketing-hub`.\n"
        "- thiết kế / landing / UI / sơ đồ / file thiết kế → `thiet-ke`.\n"
        "- nghiên cứu / đề án / research → `nghien-cuu`.\n"
        "- pháp chế / hợp đồng / luật / nghị định → `phap-che`.\n"
        "- tài chính / kế toán / hóa đơn / báo cáo tài chính → `tai-chinh`.\n"
        "- bài giảng / giáo án → `tao-bai-giang`.\n"
        "- viết nội dung / tóm tắt / phát biểu → `noi-dung`.\n"
        "- vận hành / quy trình / SOP → `van-hanh`.\n"
        "- file Word / PDF / Excel / PowerPoint → `van-phong`.\n"
        "- tổng kết sáng / việc hôm nay / review tuần → `nang-suat`.\n"
        "- tình hình shop / doanh thu / POS / Zalo / Pancake / Omicall → `doc-trang-thai`.\n"
        "- tạo skill / agent / workflow → `javis-builder`.\n"
        "- hỏi tri thức trong wiki / Second Brain → `query-wiki`.\n"
        "ƯU TIÊN THEO Ý ĐỊNH (luôn đúng, kể cả khi skill không nằm trong danh sách rút gọn trên):\n"
        "- slide / pitch deck / trình chiếu / PDF chiếu / deck HTML / PowerPoint đẹp → "
        "NẠP `slide-wright` rồi làm theo (HTML `exports/slides/<slug>/index.html`; "
        "không dừng ở Markdown hay PPTX tóm tắt).\n"
        "- proposal / chiến lược KD-MKT (nội dung) → `proposal-chien-luoc` "
        "(và `slide-wright` nếu user muốn chiếu / pitch).\n"
        "- xuất gói PDF/PPTX từ research 01-09 → `xuat-goi-nghien-cuu` "
        "(+ `slide-wright` khi cần deck đẹp).\n"
        "- nghiên cứu thị trường sâu → `nghien-cuu` rồi `nghien-cuu-thi-truong` / `deep-research`.\n"
        "- check AI / dấu viết AI / humanize / bớt giọng ChatGPT → NẠP `humanizer` "
        "(detect điểm 0-100 hoặc rewrite; không gọi detector ngoài)."
    )


def list_skill_manifests(root, lang: str = "") -> list:
    """Enabled SkillSource manifests. Only frontmatter and relative path are exposed."""
    root = Path(root)
    out, seen = [], set()
    for base_rel in _READ_BASES:
        base = root / base_rel
        disabled = base / ".disabled"
        try:
            # A disabled canonical skill must also shadow an enabled legacy mirror.
            seen.update(d.name for d in disabled.iterdir()
                        if d.is_dir() and (d / "SKILL.md").is_file())
        except OSError:
            pass
        for directory in _iter_skill_dirs(base):
            slug = directory.name
            if slug in seen:
                continue
            seen.add(slug)
            path = directory / "SKILL.md"
            meta, fm_hash = read_frontmatter_only(path)
            try:
                relative = path.resolve().relative_to(root.resolve()).as_posix()
            except (OSError, ValueError):
                continue
            out.append({
                "slug": slug,
                "name": theo_ngon_ngu(meta, "name", lang) or slug,
                "description": theo_ngon_ngu(meta, "description", lang)[:SKILL_DESC_MAX],
                "group": str(meta.get("group") or "Chung"),
                "relative_path": relative,
                "frontmatter_hash": fm_hash,
            })
    return sorted(out, key=lambda x: x["slug"])


def skill_manifest_signature(root) -> tuple:
    """Cheap stat-only signature so Phase 8 does not parse every YAML header each turn."""
    root = Path(root)
    rows = []
    for base_rel in _READ_BASES:
        base = root / base_rel
        candidates = list(_iter_skill_dirs(base))
        try:
            disabled = base / ".disabled"
            candidates.extend(d for d in disabled.iterdir()
                              if d.is_dir() and (d / "SKILL.md").is_file())
        except OSError:
            pass
        for directory in candidates:
            path = directory / "SKILL.md"
            try:
                stat = path.stat()
                relative = path.resolve().relative_to(root.resolve()).as_posix()
                rows.append((relative, stat.st_mtime_ns, stat.st_size))
            except (OSError, ValueError):
                continue
    return tuple(sorted(rows))


def enabled_slugs(root) -> list:
    return [s["slug"] for s in list_enabled_meta(root)]
