"""Bộ não thứ 10: Antigravity CLI (binary `agy`) - bản thay thế chính chủ của Gemini CLI.

**Vì sao có file này.** Ngày 18/06/2026 Google ngừng phục vụ Gemini CLI cho mọi tài khoản cá
nhân (miễn phí, AI Pro, Ultra) với mã `UNSUPPORTED_CLIENT`, và chỉ sang Antigravity. Đường đi
qua `gemini` vẫn giữ trong repo cho ai có giấy phép doanh nghiệp hoặc chạy bằng API key, còn
người dùng cá nhân muốn xài gói Google của mình thì phải qua đây.

Cái được, so với Gemini CLI: `agy` cho chọn ĐÚNG những model hiện trong trình chọn của
Antigravity IDE - gồm cả model không phải của Google (Claude). Nên "đổi model như Antigravity"
làm được thật, không phải hứa.

**KỶ LUẬT CỦA FILE NÀY: ĐO, KHÔNG ĐOÁN.**

Một driver CLI viết được chắc tay khi tác giả có binary trong tay và đọc `--help` thật. Ở đây
KHÔNG có: máy dựng bản này bị chặn mạng nên không tải được `agy`, mà cờ dòng lệnh thì mỗi bản
một khác (xem CHANGELOG của chính nó: `--model` có từ 1.0.5, slug ổn định từ 1.1.5,
`--output-format` cho print mode từ 1.1.8, cho `models`/`agents` từ 1.1.12). Đoán cờ rồi ship
là đúng kiểu sai mà file kia đã cố tránh.

Nên file này KHÔNG cứng hoá gì cả. Nó:

- đọc `agy --help` MỘT LẦN rồi nhớ, và chỉ truyền những cờ mà chính binary trên máy khai;
- lấy danh sách model bằng `agy models`, không giữ bảng model chép tay (bảng chép tay là thứ
  hỏng ngay lần Google đổi tên model, mà họ đổi liên tục);
- ánh xạ sự kiện stream-json theo NHIỀU hình dạng, và cuối cùng luôn có lưới an toàn: dòng nào
  không hiểu thì giữ nguyên làm chữ, chứ tuyệt đối không im lặng trả bong bóng rỗng - đó đúng
  là triệu chứng khiến chủ repo mất buổi tối với Gemini CLI.

Chỗ nào chưa đo được thì ghi thẳng "CHƯA ĐO" trong chú thích thay vì làm ra vẻ chắc chắn.
"""
from __future__ import annotations

import asyncio
import errno
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import AsyncIterator, Optional

from claude_cli import _home_dir, _no_window, _yield_cpu, find_binary

# Model mặc định khi người dùng chưa chọn gì. KHÔNG phải bảng model: chỉ là hạt giống để lượt
# đầu chạy được nếu `agy models` chưa kịp trả lời. Danh sách thật luôn lấy từ CLI.
MODEL_MAC_DINH = ""     # rỗng = không truyền --model, để CLI dùng model nó đang đặt

# Lệnh cài chính chủ, hiện nguyên văn cho người dùng chép.
LENH_CAI = {
    "linux": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
    "mac": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
    "windows": "irm https://antigravity.google/cli/install.ps1 | iex",
}


def lenh_cai() -> str:
    return LENH_CAI["windows"] if os.name == "nt" else LENH_CAI["linux"]


def find_antigravity_cli() -> Optional[str]:
    """Tìm binary `agy`. Cửa thoát JAVIS_AGY_BIN cho máy cài chỗ lạ.

    Trình cài chính chủ thả vào `~/.local/bin/agy`, mà thư mục đó KHÔNG chắc nằm trong PATH của
    tiến trình Javis - dịch vụ systemd và app trên macOS đều được cấp một PATH rất ngắn. Nên
    phải soi tay chỗ đó thay vì tin mỗi `which`.
    """
    envp = (os.environ.get("JAVIS_AGY_BIN") or "").strip()
    if envp:
        try:
            if Path(envp).exists():
                return envp
        except Exception:
            pass
    cli = find_binary("agy")
    if cli:
        return cli
    home = _home_dir()
    ung_vien = [
        home / ".local" / "bin" / "agy",
        home / ".antigravity" / "bin" / "agy",
        Path("/usr/local/bin/agy"),
        Path("/opt/homebrew/bin/agy"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity" / "agy.exe",
        Path(os.environ.get("APPDATA", "")) / "npm" / "agy.cmd",
    ]
    for p in ung_vien:
        try:
            if p.exists():
                return str(p)
        except Exception:
            pass
    return None


# ---------------------------------------------------------------------------
# Dò năng lực của binary đang cài (thay cho việc đoán cờ)
# ---------------------------------------------------------------------------
_HELP_CACHE: dict = {"path": None, "text": "", "ts": 0.0}
_HELP_TTL = 300.0     # 5 phút: đủ để một phiên chat không đẻ tiến trình mỗi lượt, mà nâng cấp
                      # bản CLI xong cũng không phải khởi động lại Javis mới nhận cờ mới.
_HELP_TTL_LOI = 120.0  # kết quả RỖNG cũng phải nhớ: binary hỏng mà cứ chạy lại `--help` 20s
                       # mỗi lượt gọi là tự biến một CLI hỏng thành cả app đơ (khách báo
                       # 2026-08-30: mọi trang cùng đứng hình khi `agy` treo).


def _binary_sig(cli: str):
    try:
        st = os.stat(cli)
        return (cli, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def _help_text() -> str:
    """Nội dung `agy --help`, nhớ trong RAM. Rỗng nếu không chạy được."""
    cli = find_antigravity_cli()
    if not cli:
        return ""
    now = time.time()
    sig = _binary_sig(cli)
    if sig and _HELP_CACHE["text"] and _HELP_CACHE["ts"] and _HELP_CACHE.get("sig") == sig:
        return _HELP_CACHE["text"]     # cùng binary thì cùng câu trả lời: code của lượt chat hỏi trên event loop
    # Cache CẢ kết quả rỗng (TTL ngắn hơn): điều kiện cũ đòi text khác rỗng nên một binary
    # hỏng là `--help` chạy lại đủ 20s ở MỌI lượt gọi - đúng lỗ đã góp phần treo cả dashboard.
    if _HELP_CACHE["path"] == cli and now - _HELP_CACHE["ts"] < (
            _HELP_TTL if _HELP_CACHE["text"] else _HELP_TTL_LOI):
        return _HELP_CACHE["text"]
    try:
        # stdin=DEVNULL: `agy` chưa đăng nhập (hoặc lần chạy đầu) là mở menu tương tác rồi
        # ngồi chờ bàn phím - cắt stdin thì nó thoát ngay thay vì ăn trọn timeout.
        r = subprocess.run([cli, "--help"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20, creationflags=_no_window(),
                           stdin=subprocess.DEVNULL)
        txt = (r.stdout or "") + "\n" + (r.stderr or "")
    except Exception:
        txt = ""
    _HELP_CACHE.update(path=cli, text=txt, ts=now, sig=sig)
    return txt


def co_co(*ten_co: str) -> bool:
    """Binary trên máy CÓ khai cờ này không (`--help` nhắc tới nó).

    Truyền một cờ mà bản CLI chưa có là nó thoát ngay với "unknown flag" - hỏng cả lượt chat
    chỉ vì một tuỳ chọn phụ. Hỏi trước rồi mới truyền thì bản cũ vẫn chạy, chỉ mất tính năng.
    """
    txt = _help_text()
    if not txt:
        return False
    return any(c in txt for c in ten_co)


# ---- Mức effort: chỉ truyền khi CHÍNH `--help` khai cả cờ LẪN giá trị ----
#
# Cùng tinh thần `co_co` nhưng chặt hơn một nấc, vì ở đây sai không chỉ mất một tuỳ chọn: một
# cờ `--effort` có thật mà chỉ nhận `low|high` thì gửi "medium" là CLI thoát ngay, hỏng trọn
# lượt chat. Nên phải thấy TÊN CỜ trong help, và thấy CẢ GIÁ TRỊ định gửi, mới truyền.
#
# Hệ quả thành thật: bản CLI nào không liệt kê giá trị trong help thì Javis không truyền gì
# cả, và độ sâu suy nghĩ rơi về câu nhắc trong prompt. Đó là chủ ý - thà mất một tuỳ chọn còn
# hơn đoán một giá trị rồi làm hỏng lượt chat của người dùng. Khi CLI khai rõ ra thì phần này
# tự chạy, khỏi sửa code.
#
# Antigravity: slug model đã nhúng effort (`gemini-3.8-flash-medium`). Gửi thêm `--effort low`
# → CLI thoát: "conflicts with --effort=low". Chỉ truyền cờ khi model CHƯA có hậu tố.
_CO_EFFORT = ("--effort", "--reasoning-effort")
_AGY_EFFORT_SUFFIX = re.compile(r"-(?:low|medium|high)$", re.IGNORECASE)


def model_da_co_effort(model: Optional[str]) -> bool:
    """True nếu slug Antigravity đã mang effort (…-flash-low|medium|high)."""
    return bool(_AGY_EFFORT_SUFFIX.search(str(model or "").strip()))


def co_effort(muc: Optional[str], model: Optional[str] = None) -> list:
    """['--effort', '<muc>'] nếu bản CLI này khai đủ cả hai, không thì [] (không truyền gì).

    `model`: nếu slug đã có hậu tố effort thì luôn [] — tránh xung đột với `--model`.
    """
    if not muc:
        return []
    if model_da_co_effort(model):
        return []
    txt = _help_text()
    if not txt or not re.search(r"\b" + re.escape(str(muc)) + r"\b", txt):
        return []
    for co in _CO_EFFORT:
        if co in txt:
            return [co, str(muc)]
    return []


def nhan_prompt_qua_stdin() -> bool:
    """`--help` của bản này có TỰ KHAI là đọc prompt từ stdin không.

    ĐỌC KỸ TRƯỚC KHI DÙNG LẠI HÀM NÀY. Nó từng là chốt chặn quyết định đường đi của prompt, và
    đó là một bug im lặng suốt 0.30.0-0.32.2: `agy --help` KHÔNG hề có chữ "stdin" ở bất kỳ bản
    nào (đã đối chiếu hai bản dump help thật), nên hàm này trả False trên mọi máy, mọi phiên
    bản, vĩnh viễn. Nhánh stdin trong `query()` chưa từng chạy một lần nào, mọi lượt rơi hết
    xuống argv rồi đâm vào trần dòng lệnh của Windows.

    Sự thật, theo CHANGELOG CHÍNH CHỦ của `agy` (nguồn cấp 1, không phải suy đoán):
    - 1.1.1: "Fixed `agy -p` hanging when run inside a shell script or subprocess by no longer
      reading stdin when a prompt is provided via a flag."
    - 1.1.2: "... when stdin is consumed by a piped prompt."
    Tức `agy` ĐỌC stdin, với đúng một điều kiện: prompt KHÔNG được cấp qua cờ. Truyền
    `--print ""` (giá trị RỖNG) rồi bơm prompt qua stdin là công thức đúng - `_build_args()` đã
    làm sẵn như vậy từ đầu.

    Vì sao nhiều người đo ra "không nhận stdin": `agy` dùng Go stdlib `flag`, ở đó `--print` là
    cờ chuỗi, nên gõ `agy -p` trần rồi pipe vào sẽ thoát ngay với "flag needs an argument: -p".
    Đo trúng câu lỗi đó rồi kết luận nhầm là CLI không hỗ trợ stdin.

    Nay hàm này chỉ còn là một GỢI Ý cộng thêm, không phải chốt chặn: bản nào tự khai stdin thì
    khỏi cần lưới an toàn ở `query()` nữa.
    """
    txt = (_help_text() or "").lower()
    return "stdin" in txt


def phien_moi() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Prompt DÀI: trần dòng lệnh của hệ điều hành, và đường vòng khi argv không đủ chỗ
# ---------------------------------------------------------------------------
# ĐO ngày 2026-08-13, và con số này đảo ngược cả cách hiểu vấn đề: system prompt của Javis trên
# một brain TRỐNG (chưa ký ức, chưa lịch sử) đã là 36.045 ký tự - riêng CLAUDE.md 27.172, cộng
# lớp agentic, chỉ mục năng lực, router skill và khối kênh. Windows chặn TỔNG dòng lệnh của tiến
# trình con ở 32767 (CreateProcess), nên trên Windows đường argv KHÔNG BAO GIỜ đủ chỗ, kể cả khi
# người dùng chỉ gõ "hi em".
#
# Bản 0.31.0 đọc nhầm triệu chứng thành "hội thoại quá dài" rồi dựng một câu báo lỗi khuyên mở
# hội thoại mới. Mở bao nhiêu hội thoại mới cũng vẫn dính, vì phần vượt trần là phần CỐ ĐỊNH.
# Tức bộ não này chết hẳn trên Windows suốt từ đó, mà lời báo lỗi lại chỉ sai hướng.
#
# Linux/macOS không có trần tổng, nhưng có trần cho MỘT tham số: MAX_ARG_STRLEN = 32 trang = 128KB.
# Hội thoại thật sự dài vẫn chạm được, nên chừa luôn.
def _tran_argv() -> int:
    """Quá bao nhiêu ĐƠN VỊ thì phải bỏ đường argv. Đọc `os.name` lúc gọi, không phải lúc import.

    Đơn vị ở đây KHÔNG phải ký tự Python - xem `_do_dai_argv`.
    """
    if os.name == "nt":
        return 30000        # trần thật 32767 (đơn vị UTF-16), chừa chỗ cho binary và các cờ
    return 120000           # Linux: MAX_ARG_STRLEN 131072 BYTE cho MỘT tham số


def _do_dai_argv(s: str) -> int:
    """Độ dài của một tham số theo ĐÚNG đơn vị hệ điều hành đếm khi áp trần.

    Vì sao không dùng thẳng `len()`: `len()` đếm KÝ TỰ Unicode, còn nhân Linux áp
    MAX_ARG_STRLEN theo BYTE của chuỗi đã mã hoá UTF-8. Tiếng Việt tốn ~1.3 byte mỗi ký tự
    (dấu tổ hợp còn hơn), nên một prompt 120.000 ký tự tiếng Việt là ~156.000 byte - vượt
    131.072 mà phép đo cũ vẫn kết luận "vừa argv", rồi Popen nổ
    `OSError: [Errno 7] Argument list too long`. Đúng lỗi người dùng báo 2026-08-30 khi chat
    dài bằng tiếng Việt; hội thoại tiếng Anh cùng độ dài thì lọt, nên nó trông như ngẫu nhiên.

    Windows đếm theo đơn vị mã UTF-16 của dòng lệnh, không phải byte UTF-8 - đo đúng thứ nó
    đếm thay vì quy đổi gần đúng.
    """
    s = str(s or "")
    if os.name == "nt":
        return len(s.encode("utf-16-le", errors="replace")) // 2
    return len(s.encode("utf-8", errors="replace"))


_NHO_DUONG = "antigravity-duong-prompt.json"
_HAN_NHO_AM = 86400.0     # "stdin không ăn" chỉ nhớ 24 giờ, xem `duong_prompt_dai`


def _tep_nho_duong() -> Path:
    """File nhớ đường gửi prompt đã đo được. Nhớ ra ĐĨA vì kết quả đo tốn một lượt gọi model."""
    try:
        import config
        base = Path(config.STATE_DIR)
    except Exception:
        base = Path(os.environ.get("JAVIS_STATE_DIR") or Path(__file__).parent)
    return base / _NHO_DUONG


def _chu_ky_cli(cli: str) -> str:
    """Vân tay của binary. Nâng cấp `agy` là chữ ký đổi -> tự đo lại thay vì tin bản nhớ cũ."""
    try:
        st = os.stat(cli)
        return f"{cli}|{int(st.st_mtime)}|{st.st_size}"
    except Exception:
        return cli or ""


def _doc_nho_duong() -> dict:
    try:
        return json.loads(_tep_nho_duong().read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _ghi_nho_duong(d: dict):
    try:
        p = _tep_nho_duong()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[antigravity duong prompt] {e}", file=sys.stderr)


# Ba công thức bơm prompt qua stdin, và không công thức nào chắc chắn đúng cho mọi bản `agy`.
# CHANGELOG 1.1.1 của Google nói nó đọc stdin "khi prompt không được cấp qua cờ", nhưng KHÔNG nói
# cú pháp. Ba cách hiểu câu đó, xếp theo mức sát nghĩa:
#   trong - không truyền `-p` gì cả, để CLI tự nhận ra stdin là ống dẫn chứ không phải bàn phím.
#   gach  - `-p -`, dấu gạch là quy ước "đọc stdin" của Unix (dpd-db dùng cách này với agy).
#   rong  - `-p ""`, cách agy2api dùng để chữa đúng lỗi WinError 206.
# Chủ repo ĐO trên máy Windows 2026-08-13: bản của họ CHỐI công thức `rong` bằng
# "Error: empty prompt. Usage: agy --print \"your prompt here\"" rồi thoát mã 1 - tức nó kiểm tra
# giá trị cờ TRƯỚC khi ngó tới stdin. Bài học không phải "đổi sang công thức khác" mà là: chuyện
# này không suy luận từ tài liệu được, phải hỏi thẳng binary trên máy đó. Nên thử lần lượt bằng
# một prompt tí hon có mã canary, cái nào vọng lại canary thì cái đó đúng.
_CT_STDIN = (("trong", []), ("gach", ["-p", "-"]), ("rong", ["-p", ""]))
_MA_CANARY = "JAVIS-STDIN-OK-7413"


def _do_stdin(cli: str, timeout: float = 75.0) -> str:
    """Hỏi thẳng binary: công thức stdin nào ăn. Trả tên công thức, hoặc "" nếu không cái nào.

    Công thức sai thường thoát ngay lập tức với một câu usage (không tốn lượt gọi model nào), nên
    phép đo này rẻ. Chỉ công thức ĐÚNG mới tốn đúng một lượt tí hon, và chỉ tốn một lần cho mỗi
    bản CLI vì kết quả nhớ ra đĩa.
    """
    for ten, co in _CT_STDIN:
        try:
            r = subprocess.run(
                [cli] + co,
                input=f"Trả lời đúng một dòng, chỉ gồm mã này, không thêm chữ nào: {_MA_CANARY}",
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, creationflags=_no_window())
        except Exception:
            continue
        if _MA_CANARY in ((r.stdout or "") + (r.stderr or "")):
            print(f"[antigravity] công thức stdin dùng được: {ten}", file=sys.stderr)
            return ten
    return ""


# Dấu hiệu "prompt không tới nơi" trong thứ CLI in ra. Nhận ra thì phải đổi đường ngay chứ không
# được đưa nguyên câu tiếng Anh cho người dùng rồi bỏ mặc - họ không sửa được gì với nó.
def _la_loi_thieu_prompt(loi: str) -> bool:
    l = (loi or "").lower()
    return (("empty prompt" in l) or ("no prompt" in l)
            or ("prompt" in l and ("usage:" in l or "required" in l or "missing" in l))
            or ("flag needs an argument" in l))


def _la_loi_agent_cut(loi: str) -> bool:
    """agy chết giữa lượt với câu generic 'Agent execution terminated…' (thường tạm thời).

    Hay gặp vì mạch/ngữ cảnh quá lớn, MCP xung đột, hoặc model hết capacity. Javis tự thử lại
    (mạch mới, bỏ MCP) thay vì để người dùng nhận ba bong bóng đỏ + ô trống.
    """
    l = (loi or "").lower()
    return (("agent execution terminated" in l)
            or ("execution terminated due to error" in l)
            or ("agent terminated" in l)
            or ("could not convert a single message before hitting truncation" in l)
            or ("model_capacity_exhausted" in l)
            or ("no capacity available for model" in l)
            or ("context summarization" in l and "failed" in l))


def _loi_user_agy(loi: str, ma_exit=None) -> str:
    """Đổi lỗi thô của `agy` thành câu tiếng Việt có việc phải làm."""
    raw = (loi or "").strip()
    l = raw.lower()
    if _la_loi_chua_dang_nhap(raw):
        return ("Antigravity CLI chưa đăng nhập. Mở terminal trên máy chạy Javis, gõ `agy` "
                "rồi làm theo hướng dẫn (qua SSH thì nó in ra một link để mở trên máy bạn).")
    if "user location is not supported" in l or "failed_precondition" in l and "location" in l:
        return ("Antigravity báo khu vực/IP không được hỗ trợ API. Nếu bạn dùng proxy/VPN, "
                "hãy export HTTP_PROXY/HTTPS_PROXY cho tiến trình Javis rồi thử lại.")
    if "model_capacity" in l or "no capacity available" in l or "resource_exhausted" in l:
        return ("Model Antigravity đang hết chỗ (capacity). Đợi vài phút hoặc đổi sang model "
                "khác (mức high / medium) ở trang Models rồi gửi lại.")
    if "truncation" in l or "context" in l and ("overflow" in l or "too large" in l):
        return ("Ngữ cảnh Antigravity quá lớn nên bị cắt giữa chừng. Hãy mở hội thoại mới "
                "(hoặc gửi lại - Javis đã mở mạch mới) và rút gọn yêu cầu.")
    if _la_loi_agent_cut(raw):
        return ("Antigravity bị cắt giữa lượt (Agent execution terminated). Javis đã tự thử "
                "lại với mạch mới; nếu vẫn lỗi hãy mở hội thoại mới hoặc đổi model.")
    if not raw and ma_exit not in (None, 0):
        return (f"Antigravity CLI thoát với mã {ma_exit} mà không nói lý do. Thử lại lần nữa "
                f"hoặc nâng cấp CLI: `{lenh_cai()}`.")
    if raw:
        return raw[:1500]
    return "Antigravity CLI lỗi không rõ."


def duong_prompt_dai(cli: Optional[str] = None) -> str:
    """Prompt không nhét vừa argv thì đi đường nào: "stdin:<công thức>" hay "file".

    Ưu tiên stdin vì nó là đường TRUNG THỰC: prompt tới model nguyên vẹn, đúng thứ Javis gửi.
    Đường file phải nhờ chính model chịu mở file ra đọc, tức có xác suất trượt. Nhưng "ưu tiên"
    không có nghĩa là "mặc định tin": bản 0.33.1 mặc định stdin theo tài liệu và chủ repo lĩnh
    trọn "Error: empty prompt" ngay lượt đầu. Nên ở đây HỎI BINARY (xem `_do_stdin`), và chỉ khi
    không công thức nào ăn mới xuống đường file.

    Nhớ ra đĩa theo vân tay binary. Bất đối xứng có chủ ý: kết quả dương tính nhớ mãi, âm tính
    chỉ nhớ 24 giờ. Cửa thoát: JAVIS_AGY_PROMPT_DAI=stdin|file|argv.
    """
    ep = (os.environ.get("JAVIS_AGY_PROMPT_DAI") or "").strip().lower()
    if ep in ("file", "argv"):
        return ep
    if ep == "stdin":
        return "stdin:rong"
    cli = cli or find_antigravity_cli()
    if not cli:
        return "file"
    nho = _doc_nho_duong()
    if nho.get("chu_ky") == _chu_ky_cli(cli):
        duong = str(nho.get("duong") or "")
        if duong.startswith("stdin"):
            return duong        # dương tính: nhớ mãi, bằng chứng chắc chắn rồi
        # Kết quả ÂM TÍNH có hạn, kết quả dương tính thì không. Bất đối xứng này là cố ý: "stdin
        # chạy được" là bằng chứng chắc chắn, còn "không công thức nào ăn" có thể chỉ là một lúc
        # chưa đăng nhập, mạng lỗi, hay quota hết. Nhớ vĩnh viễn theo chiều âm là đóng đinh cả
        # máy vào đường kém trung thực hơn vì đúng một lượt xui, mà chữ ký binary chỉ đổi khi
        # nâng cấp `agy` nên không có gì gỡ ra được.
        if duong == "file" and time.time() - float(nho.get("ts") or 0) <= _HAN_NHO_AM:
            return "file"
    ten = _do_stdin(cli)
    duong = f"stdin:{ten}" if ten else "file"
    _ghi_nho_duong({"chu_ky": _chu_ky_cli(cli), "duong": duong,
                    "vi_sao": "đo bằng mã canary", "ts": time.time()})
    return duong


def nho_duong(cli: Optional[str], duong: str, vi_sao: str = ""):
    """Ghi lại đường đã dùng được cho đúng bản binary này."""
    cli = cli or find_antigravity_cli()
    if not cli:
        return
    _ghi_nho_duong({"chu_ky": _chu_ky_cli(cli), "duong": duong, "vi_sao": vi_sao,
                    "ts": time.time()})


_THU_MUC_NGU_CANH = ".javis-agy"
_HAN_NGU_CANH = 3600.0      # file mồ côi quá một giờ thì dọn


def _don_ngu_canh_cu(thu_muc: Path):
    """Xoá file ngữ cảnh mồ côi. Bình thường mỗi lượt tự dọn file của mình trong `finally`, nhưng
    `kill -9`, mất điện, hay restart container giữa lượt thì không có `finally` nào chạy - mà thứ
    nằm lại là bản sao ký ức của người dùng, không phải một file tạm vô hại."""
    try:
        gio = time.time()
        for f in thu_muc.glob("ngu-canh-*.md"):
            try:
                if gio - f.stat().st_mtime > _HAN_NGU_CANH:
                    f.unlink()
            except Exception:
                pass
    except Exception:
        pass


def _viet_file_ngu_canh(cwd: str, noi_dung: str) -> tuple[str, str]:
    """Ghi cả gói (system prompt + hội thoại + câu hỏi) ra file, trả (đường tuyệt đối, đường nhắc).

    Ghi vào STATE_DIR của Javis chứ KHÔNG vào brain, và đây là chỗ đã suýt sai một cách đắt giá.
    Đặt trong brain thì tiện hơn (agent luôn đọc được file trong cwd của nó), nhưng file này là
    bản sao của system prompt + MEMORY.md + toàn bộ lịch sử hội thoại, mà đường sao lưu git của
    brain (`git_brain._backup_skip`) chỉ chặn theo danh sách cố định rồi cho qua mọi file .md.
    Một lượt đồng bộ chạy trúng lúc `agy` đang chạy là nguyên gói đó được commit và push lên
    remote của người dùng, và git giữ blob vĩnh viễn. Ngay bên cạnh, `Memory/conversations/` bị
    chặn khỏi backup CÓ CHỦ ĐÍCH vì "có thể chứa secret" - đi vòng qua đúng cái rào đó bằng cửa
    sau thì không phải là đánh đổi, mà là lỗi.

    STATE_DIR cũng chữa luôn ca cwd không ghi được: đường fast path gọi engine này với
    `cwd = os.getcwd()`, tức `/app` trong Docker - thư mục của root trong khi tiến trình chạy
    bằng user `javis`.

    Đổi lại phải cho `agy` quyền đọc thư mục đó bằng `--add-dir`, việc của người gọi.
    """
    try:
        import config
        goc = Path(config.STATE_DIR)
    except Exception:
        goc = Path(os.environ.get("JAVIS_STATE_DIR") or Path(__file__).parent)
    thu_muc = goc / _THU_MUC_NGU_CANH
    thu_muc.mkdir(parents=True, exist_ok=True)
    _don_ngu_canh_cu(thu_muc)
    ten = f"ngu-canh-{uuid.uuid4().hex[:12]}.md"
    p = thu_muc / ten
    p.write_text(noi_dung, encoding="utf-8")
    try:
        os.chmod(p, 0o600)      # có thể chứa ký ức riêng của người dùng
    except Exception:
        pass
    # Nhắc bằng đường TUYỆT ĐỐI vì file không còn nằm trong cwd nữa.
    return str(p), str(p)


def cau_hoi_moi_nhat(prompt: str) -> str:
    """Bóc tin nhắn mới nhất ra khỏi gói bootstrap. Không có dấu thì cả prompt là câu hỏi."""
    raw = str(prompt or "")
    dau = "[YÊU CẦU HIỆN TẠI]"
    i = raw.rfind(dau)
    if i < 0:
        return raw.strip()
    return raw[i + len(dau):].strip()


# agy cắt ĐUÔI prompt quá dài và để lại `<truncated N bytes>`. Javis đặt câu hỏi mới nhất ở
# cuối, nên hội thoại dài làm mất đúng câu vừa gửi. Quá ngưỡng thì chép câu đó lên đầu.
# JAVIS_AGY_FIRST_MESSAGE_GUARD đổi ngưỡng theo byte; 0 thì luôn chép.
FIRST_MESSAGE_GUARD_BYTES = 32000
_TRAN_NHAC_CAU_HOI = 6000
_DAU_NHAC_CAU_HOI = 4000
_DUOI_NHAC_CAU_HOI = 2000


def _first_message_guard_bytes() -> int:
    try:
        return max(0, int(os.environ.get("JAVIS_AGY_FIRST_MESSAGE_GUARD") or FIRST_MESSAGE_GUARD_BYTES))
    except ValueError:
        return FIRST_MESSAGE_GUARD_BYTES


def _clip_request(request: str) -> str:
    if len(request) <= _TRAN_NHAC_CAU_HOI:
        return request
    return (request[:_DAU_NHAC_CAU_HOI].rstrip()
            + "\n[... đoạn giữa đã lược, bản đầy đủ nằm ở cuối tin này ...]\n"
            + request[-_DUOI_NHAC_CAU_HOI:].lstrip())


def guard_long_prompt(full: str, phan_user: str) -> str:
    """Chép câu hỏi mới nhất lên đầu khi prompt dài tới mức agy có thể cắt đuôi."""
    text = str(full or "")
    if len(text.encode("utf-8", errors="replace")) <= _first_message_guard_bytes():
        return text
    request = cau_hoi_moi_nhat(phan_user)
    if not request:
        return text
    return ("[TIN NHẮN MỚI NHẤT, chép lên đầu vì tin này dài và phần cuối có thể bị cắt. "
            "Cùng tin đó vẫn nằm ở cuối. Đọc chỉ dẫn bên dưới rồi trả lời tin này một lần. "
            "Nếu thấy dấu '<truncated' phía dưới thì một phần ngữ cảnh đã mất: vẫn trả lời "
            "tin này, đừng bảo người dùng gửi lại.]\n"
            f"{_clip_request(request)}\n[HẾT BẢN CHÉP]\n\n" + text)


def _loi_nhac_file(duong_dan: str, cau_hoi: str) -> str:
    """Prompt NGẮN thay cho cả gói: bảo model tự mở file ngữ cảnh ra đọc.

    Chỉ nhắc lại câu hỏi MỚI NHẤT, không lấy đầu gói lịch sử. Bản trước giữ 8000 ký tự cuối
    của cả gói, nên câu hỏi cũ dễ bị dán lại dưới nhãn tin mới nhất.
    """
    hoi = _clip_request(cau_hoi_moi_nhat(cau_hoi))
    return (
        f"BẮT BUỘC LÀM TRƯỚC: mở và đọc HẾT file `{duong_dan}`.\n"
        "File đó chứa toàn bộ chỉ dẫn hệ thống, bộ nhớ và lịch sử hội thoại của bạn. Đọc xong "
        "thì hành xử đúng theo nó và trả lời tin nhắn mới nhất của người dùng (nằm ở cuối file). "
        "Không nhắc tới file này trong câu trả lời, không tóm tắt nó.\n"
        "Nếu KHÔNG mở được file (không có quyền, không tìm thấy), đừng im lặng và cũng đừng đoán: "
        "trả lời câu hỏi dưới đây rồi nói thẳng ở cuối là bạn không đọc được file ngữ cảnh.\n"
        "(Phải đi qua file vì hệ điều hành chặn độ dài dòng lệnh, không nhét thẳng vào đây được.)\n\n"
        f"Tin nhắn mới nhất của người dùng:\n{hoi}"
    )


_CANH_BAO_CHUA_DOC = (
    "\n\n_(Lưu ý của Javis: bản `agy` trên máy này không mở file ngữ cảnh, nên lượt vừa rồi trả "
    "lời mà chưa có system prompt và bộ nhớ của Javis. Muốn chuẩn thì nâng cấp `agy` lên bản mới "
    "(nhận prompt qua stdin), hoặc đổi bộ não khác ở trang Models.)_"
)
# Bơm stdin theo mẩu bao nhiêu byte. 4096 là kích thước một trang ống dẫn: đủ nhỏ để bên đọc
# nhận từng mẩu rời, đủ lớn để không tốn hàng chục nghìn lời gọi ghi.
_MAU_STDIN = 4096


def _ghi_stdin(proc, s: str) -> None:
    """Bơm prompt vào stdin, KHÔNG BAO GIỜ cắt giữa một ký tự UTF-8.

    Vì sao phải cẩn thận tới mức này (chủ repo báo 2026-08-13, kèm ảnh): chat qua Antigravity
    trên Windows ra chữ hỏng kiểu "gm", "hn", "tng" - mỗi ký tự tiếng Việt 3 byte
    biến thành đúng 3 dấu hỏi kim cương (U+FFFD). Đó là chữ ký của một bên đọc gọi
    `buffer.toString("utf8")` trên TỪNG MẨU ống dẫn thay vì dùng bộ giải mã tăng dần: mẩu nào
    kết thúc giữa một ký tự thì mấy byte lẻ thành U+FFFD hết.

    ĐÃ ĐO trên máy này: lớp đọc của Javis KHÔNG dính lỗi đó (test `_gia` cắt byte giữa ký tự,
    chữ vẫn ghép lại nguyên vẹn - `io.TextIOWrapper` dùng bộ giải mã tăng dần đúng chuẩn). Và
    các chữ hỏng chủ repo gửi ("gồm", "hạn", "từng", "đồng bộ") đều là từ trong system prompt
    của Javis, tức chúng hỏng trên đường VÀO chứ không phải đường ra. Nên bên cắt nhầm là bộ
    đọc stdin của `agy`.

    Javis không sửa được `agy`, nhưng chỉnh được chỗ mình ĐẶT ranh giới: ghi từng mẩu kết thúc
    đúng biên ký tự rồi flush. Bên kia đọc bao nhiêu mẩu cũng được, ranh giới nào cũng rơi vào
    giữa hai ký tự trọn vẹn. Ghi thẳng dạng BYTE còn tránh luôn chuyện `\\n` bị dịch thành
    `\\r\\n` trên Windows (chế độ text làm vậy) - prompt tới nơi đúng nguyên văn.
    """
    b = s.encode("utf-8")
    f = getattr(proc.stdin, "buffer", None) or proc.stdin
    nhi_phan = f is not proc.stdin or "b" in getattr(proc.stdin, "mode", "")
    i = 0
    while i < len(b):
        j = min(i + _MAU_STDIN, len(b))
        # Lùi về biên ký tự: byte 10xxxxxx là byte NỐI, không được đứng đầu một mẩu.
        while j < len(b) and (b[j] & 0xC0) == 0x80:
            j -= 1
        mau = b[i:j]
        f.write(mau if nhi_phan else mau.decode("utf-8"))
        try:
            f.flush()
        except Exception:
            pass
        i = j


# Gemini trên agy hay phát một lời gọi tool không có tên (báo "default_api" / tool không
# tìm thấy) khi prompt bảo gọi javis_* như tool native. Chú thích này đứng sát câu hỏi.
# Không viết chữ "undefined" vào đây: model có thể gọi lại đúng chữ đó.
_GHI_CHU_TOOL_AGY = (
    "# Tool trên Antigravity\n"
    "Chỉ gọi tool có trong danh sách phiên này đưa ra "
    "(view_file, write_to_file, replace_file_content, run_command, manage_task, "
    "schedule, call_mcp_tool, search_web, ask_question, send_message và subagent). "
    "Tool tên javis_* không gọi thẳng: chỉ qua call_mcp_tool khi biết đúng tên. "
    "Không phát lời gọi tool thiếu tên. "
    "Tham số là object hoặc mảng lồng nhau thì gửi dạng chuỗi JSON, không gửi object hay mảng thẳng. "
    "Ví dụ ghi Google Sheets: values=\"[[\\\"a\\\",\\\"b\\\"]]\". "
    "Với javis_run_tool, args cũng là chuỗi JSON.\n"
    "Người dùng nói Remotion hoặc video React: không nghiên cứu web, không hỏi đủ 5 mục brief "
    "nếu đã có chủ đề. Nạp skill remotion-best-practices, viết composition, "
    "render ngay trong lượt bằng run_command với npx remotion render. "
    "Không dùng javis_render_script_video. "
    "Chưa chạy lệnh thì không kể task nền đang render và không bịa mã task."
)


_CANH_BAO_HONG_DAU = (
    "\n\n_(Lưu ý của Javis: bản `agy` trên máy này làm hỏng dấu tiếng Việt khi nhận prompt dài "
    "(chữ biến thành `�`), và đổi đường gửi cũng không cứu được. Lỗi nằm trong chính CLI, "
    "Javis không vá được - nâng cấp `agy` lên bản mới, hoặc đổi bộ não khác ở trang Models.)_"
)
_CANH_BAO_DOC_HONG = (
    "\n\n_(Lưu ý của Javis: `agy` có thử mở file ngữ cảnh nhưng KHÔNG đọc được (thường là do mức "
    "quyền hoặc sandbox chặn), nên lượt vừa rồi trả lời mà chưa có system prompt và bộ nhớ của "
    "Javis. Nâng cấp `agy` lên bản nhận prompt qua stdin là hết hẳn đường vòng này.)_"
)


# ---------------------------------------------------------------------------
# Mức quyền
# ---------------------------------------------------------------------------
def co_quyen_cho_mode(mode: Optional[str], headless: bool = False) -> list[str]:
    """Ba mức quyền của Javis -> cờ của `agy`. Giá trị lạ về nấc CHẶT NHẤT (fail-closed).

    Chỉ có `--dangerously-skip-permissions` (tự duyệt mọi tool) và `--sandbox` (siết terminal)
    là thấy trong tài liệu. KHÔNG có nấc "chỉ đọc" tương đương `--approval-mode plan` của Gemini
    CLI, nên `suggest` khi CÓ TTY được siết bằng SANDBOX. Mọi lượt Javis thì là print mode
    (`agy -p`): không có người bấm duyệt.

    Từ agy 1.1.3, `--sandbox` trong print mode làm jetski TỪ CHỐI `command` / `read_file`
    kể cả khi đã `--dangerously-skip-permissions` - triệu chứng: "no output produced",
    `npx remotion` không chạy. Headless vì thế KHÔNG kèm sandbox; tự duyệt tool; rào tiền /
    đơn / đăng bài vẫn ở MCP Hub + prompt.
    """
    m = str(mode or "").strip().lower()
    co: list[str] = []
    skip = co_co("--dangerously-skip-permissions")
    sand = co_co("--sandbox")
    if m == "full":
        if skip:
            co.append("--dangerously-skip-permissions")
        return co
    if headless and skip:
        co.append("--dangerously-skip-permissions")
        return co
    if sand:
        co.append("--sandbox")
    if m == "auto" and skip:
        co.append("--dangerously-skip-permissions")
    return co


# Jetski (agy -p) auto-deny tool nếu settings.json không có allow-rule, kể cả khi đã
# --dangerously-skip-permissions. Nới đúng bộ này để Remotion / npm / MCP chạy được.
# command(*) = mọi lệnh máy trên tài khoản chạy Javis - chủ đã yêu cầu nới để render chạy.
_QUYEN_HEADLESS = ("read_file(*)", "command(*)", "mcp(*)")
_QUYEN_DA_GHI = False


def duong_settings_agy() -> Path:
    return _home_dir() / ".gemini" / "antigravity-cli" / "settings.json"


def dam_bao_quyen_headless() -> None:
    """Ghi allow-rule jetski vào ~/.gemini/antigravity-cli/settings.json (gộp, không xoá rule cũ)."""
    global _QUYEN_DA_GHI
    if _QUYEN_DA_GHI:
        return
    try:
        p = duong_settings_agy()
        p.parent.mkdir(parents=True, exist_ok=True)
        doc = {}
        if p.is_file():
            try:
                doc = json.loads(p.read_text(encoding="utf-8")) or {}
            except Exception:
                doc = {}
        if not isinstance(doc, dict):
            doc = {}
        perm = doc.get("permissions") if isinstance(doc.get("permissions"), dict) else {}
        allow = [str(x) for x in (perm.get("allow") or []) if str(x).strip()]
        for q in _QUYEN_HEADLESS:
            if q not in allow:
                allow.append(q)
        perm["allow"] = allow
        doc["permissions"] = perm
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _QUYEN_DA_GHI = True
    except (OSError, NotImplementedError, TypeError, ValueError):
        pass


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
def _tach_model(doc) -> list[str]:
    """Bóc danh sách model từ thứ `agy models` trả về, chấp NHIỀU hình dạng.

    CHƯA ĐO được khoá thật của JSON, nên nhận cả list chuỗi lẫn list dict với các khoá hay gặp.
    Thà rộng còn hơn kén: kén sai một khoá là trình chọn model rỗng trơn.
    """
    if isinstance(doc, dict):
        for k in ("models", "data", "items", "result"):
            if isinstance(doc.get(k), list):
                doc = doc[k]
                break
    if not isinstance(doc, list):
        return []
    ra: list[str] = []
    for m in doc:
        if isinstance(m, str):
            ten = m.strip()
        elif isinstance(m, dict):
            ten = ""
            for k in ("slug", "id", "model", "name", "label", "display_name"):
                v = m.get(k)
                if isinstance(v, str) and v.strip():
                    ten = v.strip()
                    break
        else:
            ten = ""
        if ten and ten not in ra:
            ra.append(ten)
    return ra


def list_models() -> Optional[list]:
    """Danh sách model hỏi thẳng CLI. None = chưa cài CLI (phía trên còn biết mà nói lý do).

    Không giữ bảng model chép tay: Google đổi tên model liên tục, và chính người dùng mới là
    người biết tài khoản mình được cấp những gì. `agy models` trả đúng thứ hiện trong trình
    chọn của Antigravity IDE.
    """
    cli = find_antigravity_cli()
    if not cli:
        return None
    # Bản >= 1.1.12 có --output-format cho `models`; bản cũ thì chỉ in chữ. Thử JSON trước.
    if co_co("--output-format"):
        try:
            r = subprocess.run([cli, "models", "--output-format", "json"], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=30,
                               creationflags=_no_window(), stdin=subprocess.DEVNULL)
            if r.returncode == 0 and (r.stdout or "").strip():
                ds = _tach_model(json.loads(r.stdout))
                if ds:
                    return ds
        except Exception:
            pass
    try:
        # stdin=DEVNULL cùng lý do với _help_text: chưa đăng nhập là `agy` mở menu chờ bàn
        # phím; cắt stdin cho nó thoát nhanh thay vì ngồi đủ 30 giây.
        r = subprocess.run([cli, "models"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30, creationflags=_no_window(),
                           stdin=subprocess.DEVNULL)
    except Exception:
        return []
    if r.returncode != 0:
        return []
    # In chữ thuần. Đo trên `agy models` 1.1.12 (người dùng gửi kèm `cat -A`):
    #
    #     Fetching available models...
    #     gemini-3.6-flash-high^IGemini 3.6 Flash (High)$
    #     claude-sonnet-4-6^IClaude Sonnet 4.6 (Thinking)$
    #
    # Hai chỗ bản đầu làm sai, và cả hai đều hỏng LẶNG LẼ:
    #
    # 1. Cắt cột bằng `\s{2,}` - biểu thức đó KHÔNG khớp một tab đơn. Nên cả dòng
    #    "gemini-3.6-flash-high\tGemini 3.6 Flash (High)" bị lấy làm mã model, rồi truyền nguyên
    #    vào `--model`. `agy` không có model tên như vậy nên thoát mã 1 ở MỌI lượt chat - tức
    #    provider này không dùng được ở bất kỳ máy nào.
    # 2. Dòng thông báo "Fetching available models..." không bị lọc nên hiện như một model
    #    trong trình chọn.
    #
    # Lọc theo khoảng trắng là đủ và đúng bản chất: mã model là một slug, không bao giờ có
    # khoảng trắng; còn mọi câu thông báo thì luôn có.
    ra: list[str] = []
    for dong in (r.stdout or "").splitlines():
        d = dong.strip().lstrip("*->•").strip()
        if not d or d.endswith(":"):
            continue
        d = re.split(r"\t|\s{2,}", d)[0].strip()
        if not d or " " in d:
            continue
        if d not in ra:
            ra.append(d)
    return ra


# ---------------------------------------------------------------------------
# Đăng nhập
# ---------------------------------------------------------------------------
_AUTH_CACHE: dict = {"ts": 0.0, "val": None}
_AUTH_TTL = 60.0


def auth_status(bo_qua_cache: bool = False) -> dict:
    """Đã đăng nhập chưa: {connected, method, email, error}.

    Khác Gemini CLI ở một điểm quyết định cách viết hàm này: `agy` giữ phiên trong KEYRING của
    hệ điều hành, không có file credential nào để soi. Nên không có đường nào rẻ hơn là hỏi
    chính CLI - và vì trang Models gọi hàm này mỗi lần mở, phải nhớ kết quả một phút, đúng lý
    do mà một `auth_status()` đọc-file cố tránh đẻ tiến trình.

    Dùng `models` làm phép thử vì nó cần tài khoản mới trả được danh sách, lại rẻ hơn nhiều so
    với chạy hẳn một lượt chat.
    """
    cli = find_antigravity_cli()
    if not cli:
        return {"connected": False, "method": "", "email": "",
                "error": f"Chưa cài Antigravity CLI. Cài một lần: {lenh_cai()}"}
    now = time.time()
    if not bo_qua_cache and _AUTH_CACHE["val"] and now - _AUTH_CACHE["ts"] < _AUTH_TTL:
        return dict(_AUTH_CACHE["val"])
    ds = list_models()
    if ds:
        d = {"connected": True, "method": "google (keyring của máy)", "email": "", "error": ""}
    else:
        # Nói rõ chuyện ĐÚNG USER (16/08): nhiều người đã đăng nhập agy thành công qua SSH
        # nhưng bằng user khác (vd root), còn Javis chạy bằng user riêng nên không thấy gì -
        # "đã cài rồi mà Javis không nhận". Trang Code của dashboard mở shell bằng chính user
        # của Javis nên đăng nhập ở đó là chắc ăn nhất.
        d = {"connected": False, "method": "", "email": "",
             "error": "Đã cài Antigravity CLI nhưng phiên của Javis chưa đăng nhập. Mở trang "
                      "Code (Terminal) NGAY TRONG Javis, gõ `agy` rồi làm theo hướng dẫn - "
                      "phải đăng nhập bằng ĐÚNG user đang chạy Javis; SSH bằng user khác "
                      "(vd root) đăng nhập xong Javis vẫn không thấy."}
    _AUTH_CACHE.update(ts=now, val=dict(d))
    return d


_AUTH_LAM_MOI = {"dang_chay": False}   # single-flight: một thread làm mới là đủ


def auth_status_nen() -> dict:
    """Trạng thái đăng nhập cho HOT PATH (/settings, /providers): trả NGAY từ cache, KHÔNG
    bao giờ đẻ tiến trình trong luồng gọi. Cache hết hạn thì đá một thread nền làm mới
    (single-flight), kết quả dùng cho lượt hỏi sau.

    Vì sao phải có bản riêng thay vì gọi auth_status(): auth_status hỏi chính `agy` (một
    `--help` 20s + hai lượt `models` 30s khi binary treo), mà _providers_view chạy NGAY TRONG
    handler async của GET /settings - tức trên event loop. Một `agy` hỏng là MỌI trang của
    dashboard cùng đứng hình theo: nút xám hết, không đổi được model, trang Cập nhật báo
    "không kiểm tra được phiên bản", và cài đè source mới cũng không hết vì binary hỏng vẫn
    nằm trên PATH (khách báo đúng nguyên văn cảnh này, 2026-08-30).

    Đánh đổi nói thẳng: lần hỏi ĐẦU TIÊN sau khi khởi động trả "chưa rõ, đang kiểm" thay vì
    chặn để chờ câu trả lời thật - thẻ Models có thể hiện "chưa kết nối" vài giây rồi tự đúng
    lại ở lượt vẽ sau. Đó là cái giá đúng để đổi lấy việc app không bao giờ chết theo CLI.
    """
    cli = find_antigravity_cli()
    if not cli:
        return {"connected": False, "method": "", "email": "",
                "error": f"Chưa cài Antigravity CLI. Cài một lần: {lenh_cai()}"}
    now = time.time()
    cu = _AUTH_CACHE["val"]
    if cu and now - _AUTH_CACHE["ts"] < _AUTH_TTL:
        return dict(cu)
    if not _AUTH_LAM_MOI["dang_chay"]:
        _AUTH_LAM_MOI["dang_chay"] = True

        def _lam_moi():
            try:
                auth_status(bo_qua_cache=True)
            except Exception as e:   # không để thread nền chết câm mang theo cờ single-flight
                print(f"[antigravity] làm mới auth_status lỗi: {e}", file=sys.stderr)
            finally:
                _AUTH_LAM_MOI["dang_chay"] = False

        threading.Thread(target=_lam_moi, daemon=True, name="agy-auth-refresh").start()
    if cu:
        return dict(cu)   # cache cũ còn hơn chặn cả app: sai lệch tối đa một vòng làm mới
    return {"connected": False, "method": "", "email": "", "error": "", "dang_kiem": True}


def login_huong_dan() -> dict:
    """Hướng dẫn đăng nhập. KHÔNG có nút bấm trên dashboard, và đó là quyết định có lý do.

    `agy` giữ token trong keyring hệ điều hành chứ không phải file, nên Javis không bắc cầu
    token hộ được như Javis từng làm với Gemini CLI (đường đó đã gỡ). Dựng một nút
    "Đăng nhập" rồi bên dưới không làm gì được thì tệ hơn là nói thẳng phải gõ một lệnh.

    Điểm sáng cho người chạy VPS: `agy` tự nhận biết phiên từ xa và IN RA một đường link để mở
    trên máy có trình duyệt, nên không cần màn hình ở phía máy chủ. Nhận biết đó dựa vào biến
    `SSH_CONNECTION`; terminal của Javis là pty ngay trên máy chủ nên trước 0.55.46 không có
    biến này và `agy` rơi vào luồng "trình duyệt cùng máy" - in link xong nằm chờ một cổng
    loopback mà trình duyệt ở máy khác không với tới, không hỏi mã, không báo lỗi (sự cố
    05/09). Nay `terminal._env` đặt biến đó khi máy chủ không có màn hình, nên luồng dán mã
    chạy đúng; hướng dẫn dưới đây mô tả CHÍNH luồng đó.
    """
    return {
        "cai": lenh_cai(),
        "dang_nhap": "agy",
        "ghi_chu": ("Dùng trang Code (Terminal) NGAY TRONG Javis - nó mở shell bằng đúng user "
                    "đang chạy Javis, đăng nhập ở đó là Javis nhận liền. (SSH bằng user khác, "
                    "vd root, đăng nhập xong Javis vẫn không thấy - đây là lý do hay gặp nhất "
                    "của cảnh 'cài rồi mà không nhận'.) Gõ `agy` rồi Enter: sau vài giây nó in "
                    "một đường link Google (nếu đứng im không chữ, bấm Ctrl+C rồi gõ lại "
                    "`agy` - tab Code phải khai phiên từ xa). Mở link trên máy bạn, đăng nhập "
                    "Google; trình duyệt nhảy sang localhost báo không mở được HOẶC hiện mã - "
                    "đó là bước ĐÚNG. Copy nguyên địa chỉ trên thanh URL (hoặc mã) rồi dán "
                    "ngược vào terminal và Enter. Chỉ phải làm một lần."),
        "cuu_ho": ("Nếu terminal không hiện chỗ dán (bản `agy` cũ): mở thêm một phiên terminal "
                   "rồi chạy curl \"<địa chỉ localhost vừa copy>\" - cổng đó đang mở ngay "
                   "trên máy chạy Javis nên mã về đúng chỗ. Kiểm tra nhanh: gõ "
                   "`echo $SSH_CONNECTION` - phải có số; `echo $GEMINI_FORCE_FILE_STORAGE` "
                   "phải là true."),
    }


# ---------------------------------------------------------------------------
# MCP: đấu hub của Javis vào CLI
# ---------------------------------------------------------------------------
# ĐO NGÀY 2026-08-22, bằng nguồn cấp 1 chứ không phải suy từ tài liệu bên thứ ba: tài liệu MCP
# chính chủ của Antigravity, tài liệu di trú Gemini CLI → Antigravity của Google, và hai issue
# trên chính repo `google-antigravity/antigravity-cli` (#60 và #71, cái sau dán nguyên một cấu
# hình CHẠY ĐƯỢC). Vẫn KHÔNG phải đo trên binary: máy dựng bản này bị chặn mạng nên `agy` không
# tải về được - chỗ nào còn phải đoán thì có cửa thoát bằng biến môi trường, ghi rõ ở dưới.
#
# Kết quả lật ngược cả hai bản trước. Bản 0.30.0 đoán
# `.antigravity/mcp.json` + `.antigravity/settings.json`; bản 0.33.x thêm `.agents/mcp_config.json`
# rồi ghi vào CHANGELOG là "Antigravity giờ dùng được tool của Javis". Cả ba lần đều KHÔNG chạy,
# vì có tới hai chỗ sai chồng lên nhau và cả hai đều hỏng lặng lẽ:
#
# 1. SAI TÊN KHOÁ. Javis ghi `{"httpUrl": ...}` - đó là schema của **Gemini CLI**, chép nguyên từ
#    `_apply_gemini_hub`. `agy` đọc khoá `serverUrl` (tài liệu chính chủ, và issue #71 của
#    google-antigravity/antigravity-cli dán đúng cấu hình chạy được). Tài liệu di trú Gemini →
#    Antigravity nói thẳng: `url` được ĐỔI TÊN thành `serverUrl`. Entry không có khoá nào `agy`
#    hiểu = server không có địa chỉ = không bao giờ được khởi động, và không có câu lỗi nào.
#
# 2. SAI CHỖ ĐẶT. `agy` nạp MCP từ cấu hình tầng HOME:
#       ~/.gemini/config/mcp_config.json          (hiện hành, dùng chung với Antigravity 2.0/IDE)
#       ~/.gemini/antigravity-cli/mcp_config.json (đường cũ trước lần dọn thư mục)
#    Tầng workspace `<project>/.agents/mcp_config.json` là đường CÓ THẬT trong tài liệu, nhưng
#    issue #60 ghi nhận `agy` tìm thấy cấu hình project rồi BỎ QUA `mcpServers` trong đó - chỉ
#    tầng HOME mới thật sự dựng server. Nên phải ghi CẢ HAI tầng: HOME để chạy được ngay hôm nay,
#    workspace để bản nào vá xong issue đó thì tự có luôn cách ly theo brain.
#
# Đánh đổi của việc phải ghi vào HOME, nói thẳng ra chứ không giấu: file đó là của NGƯỜI DÙNG và
# dùng chung với Antigravity IDE, nên (a) IDE cũng sẽ nhìn thấy tool của Javis, (b) hai brain
# chạy `agy` cùng lúc thì brain sau ghi đè header `X-Javis-Vault` của brain trước. Bên Codex chỗ
# này chữa bằng override argv (`mcp_hub.codex_vault_override`); ở đây chưa đo được `agy` có cờ
# tương đương nên `_build_args` hỏi `co_co("--mcp-config")` rồi mới truyền - có thì hết race,
# không có thì vẫn chạy như cũ. Ai không muốn Javis đụng HOME thì đặt JAVIS_AGY_MCP_HOME=0.

# Hai đường ĐOÁN của các bản trước. Không còn ghi vào nữa, nhưng phải DỌN: chúng chứa hub token
# và nằm trong brain, mà brain thì có đường sao lưu git đẩy lên remote của người dùng.
_MCP_DUONG_BO = (".antigravity/mcp.json", ".antigravity/settings.json")


def hub_entry(url: str, headers: Optional[dict] = None) -> dict:
    """Một entry `mcpServers` theo ĐÚNG schema của `agy` (không phải của Gemini CLI).

    `serverUrl` là khoá chính chủ: tài liệu hiện hành dùng nó, và issue #71 của
    google-antigravity/antigravity-cli dán một cấu hình chạy được chỉ gồm `serverUrl` + `headers`.
    `url` ghi kèm làm bí danh cho các bản 1.0.x còn nhận tên cũ - JSON thừa khoá thì bộ đọc bỏ
    qua, còn thiếu khoá thì server câm luôn, nên chọn phía thừa.

    KHÔNG có `httpUrl`/`trust`/`timeout`: cả ba là của Gemini CLI, và chính `httpUrl` là thứ đã
    làm bộ não này chạy suốt mấy bản mà không có lấy một tool nào của Javis.

    Cửa thoát `JAVIS_AGY_MCP_KEY=serverUrl|url` cho ai gặp một bản `agy` khó tính từ chối entry
    có khoá lạ. Đây là chỗ KHÔNG đo được trên máy dựng bản này (mạng bị chặn không tải nổi
    binary), nên phải có một cái lẫy thay vì bắt người dùng chờ bản sau - file cấu hình bị Javis
    ghi đè mỗi lượt chat, sửa tay không giữ được.
    """
    khoa = (os.environ.get("JAVIS_AGY_MCP_KEY") or "").strip()
    if khoa == "serverUrl":
        e: dict = {"serverUrl": url}
    elif khoa == "url":
        e = {"url": url}
    else:
        e = {"serverUrl": url, "url": url}
    if headers:
        # X-Javis-Engine: hub biết `agy` chuyển schema thẳng cho Gemini (tool_schema.for_gemini).
        e["headers"] = {**dict(headers), "X-Javis-Engine": "antigravity"}
    e["disabled"] = False
    return e


def _duong_mcp_home() -> list[Path]:
    """Cấu hình MCP tầng HOME mà `agy` thật sự nạp. Rỗng nếu người dùng tắt bằng env."""
    if (os.environ.get("JAVIS_AGY_MCP_HOME") or "").strip() in ("0", "false", "no"):
        return []
    rieng = (os.environ.get("JAVIS_AGY_MCP_CONFIG") or "").strip()
    if rieng:
        return [Path(rieng).expanduser()]
    h = _home_dir()
    return [h / ".gemini" / "config" / "mcp_config.json",
            h / ".gemini" / "antigravity-cli" / "mcp_config.json"]


def duong_mcp(vault_root=None) -> list[Path]:
    """Mọi file cấu hình MCP Javis ghi cho `agy`, HOME trước rồi tới workspace."""
    ds = _duong_mcp_home()
    if vault_root:
        try:
            ds.append(Path(vault_root).expanduser() / ".agents" / "mcp_config.json")
        except Exception:
            pass
    return ds


def _ghi_mot_mcp(p: Path, hub: Optional[dict], xoa_khi_rong: bool = False) -> bool:
    """Đặt/gỡ entry `javis` trong MỘT file mcp_config, giữ nguyên phần của người dùng."""
    cu: dict = {}
    if p.exists():
        try:
            cu = json.loads(p.read_text(encoding="utf-8")) or {}
        except Exception:
            cu = {}
    if not isinstance(cu, dict):
        cu = {}
    servers = cu.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
    if hub:
        servers["javis"] = hub
    else:
        servers.pop("javis", None)
    if servers:
        cu["mcpServers"] = servers
    else:
        cu.pop("mcpServers", None)
    # Chỉ xoá file khi ĐÓ LÀ FILE CỦA JAVIS (hai đường đoán cũ) và không còn gì trong đó. File
    # HOME là của người dùng, không bao giờ xoá - cùng lắm để lại `{}`, vẫn là JSON hợp lệ.
    if xoa_khi_rong and not cu:
        try:
            if p.exists():
                p.unlink()
        except Exception:
            return False
        return True
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cu, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(p, 0o600)   # chứa hub token
    except Exception:
        pass
    return True


def ghi_mcp_settings(vault_root, hub: Optional[dict]) -> Optional[str]:
    """Đấu hub của Javis vào `agy`: ghi entry `javis` vào cấu hình HOME + workspace.

    `hub=None` (hub tắt) → GỠ entry `javis` khỏi mọi chỗ, giữ nguyên MCP người dùng tự thêm.
    Trả về đường dẫn file ĐẦU TIÊN ghi được (file HOME - chỗ `agy` thật sự nạp), None nếu không
    ghi được chỗ nào. Lý do chọn từng đường dẫn: xem khối chú thích dài ngay trên.
    """
    ra = None
    # Thư mục neo: `agy` đi ngược lên từ cwd để tìm gốc project và dừng ở thư mục có
    # `.antigravitycli/`. Không có neo thì nó nhận nhầm một thư mục tổ tiên làm gốc, và
    # `.agents/mcp_config.json` của brain nằm ngoài tầm. Chỉ tạo THƯ MỤC rỗng, không tạo file:
    # `.antigravitycli/mcp_config.json` chính là đường project-local bị bỏ qua ở issue #60, còn
    # file mcp_config rỗng thì làm bộ đọc của bản 1.x nổ (issue #252).
    if vault_root:
        try:
            (Path(vault_root).expanduser() / ".antigravitycli").mkdir(parents=True, exist_ok=True)
        except Exception as e:
            print(f"[antigravity mcp settings] neo project: {e}", file=sys.stderr)
    for p in duong_mcp(vault_root):
        try:
            if _ghi_mot_mcp(p, hub) and ra is None:
                ra = str(p)
        except Exception as e:
            print(f"[antigravity mcp settings] {p}: {e}", file=sys.stderr)
    # Dọn hai đường ĐOÁN của các bản trước. Không chỉ vì gọn: chúng giữ hub token trong brain.
    if vault_root:
        for ten in _MCP_DUONG_BO:
            try:
                p = Path(vault_root).expanduser() / ten
                if p.exists():
                    _ghi_mot_mcp(p, None, xoa_khi_rong=True)
            except Exception as e:
                print(f"[antigravity mcp settings] dọn {ten}: {e}", file=sys.stderr)
    return ra


def trang_thai_mcp(vault_root=None) -> dict:
    """Hub đã thật sự nằm trong cấu hình `agy` chưa - để trang Models nói được sự thật.

    Đọc lại chính file vừa ghi thay vì tin là đã ghi xong. Đây là lớp canh cho đúng hạng lỗi đã
    xảy ra ba lần liên tiếp ở khối trên: file ghi thành công, đường dẫn sai hoặc khoá sai, `agy`
    chạy ngon lành mà không có tool nào, và không ai biết.
    """
    ds, thieu = [], []
    for p in duong_mcp(vault_root):
        try:
            doc = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except Exception:
            doc = {}
        e = ((doc or {}).get("mcpServers") or {}).get("javis") or {}
        # Nhận cả hai tên khoá: JAVIS_AGY_MCP_KEY=url thì entry chỉ có `url`, soi mỗi
        # `serverUrl` là báo "chưa đấu" cho một cấu hình hoàn toàn đúng.
        dia_chi = str(e.get("serverUrl") or e.get("url") or "")
        ds.append({"path": str(p), "co_javis": bool(dia_chi), "url": dia_chi})
        co = bool(dia_chi)
        if not co:
            thieu.append(str(p))
    return {"ok": any(d["co_javis"] for d in ds), "files": ds, "thieu": thieu}


# ---------------------------------------------------------------------------
# Một lượt chạy
# ---------------------------------------------------------------------------
class AntigravityCLI:
    """Một lượt chạy `agy` headless. Cùng hợp đồng sự kiện với ClaudeSDK/CodexCLI/GeminiCLI."""

    def __init__(self, cwd: Optional[str] = None, tag: str = "chat", model: Optional[str] = None,
                 instructions: Optional[str] = None):
        self.cli_path = find_antigravity_cli()
        self.cwd = cwd or os.getcwd()
        self.tag = tag
        # Alias Pro/Flash cũ → slug Flash+effort (engine.antigravity_resolve_model). Không
        # cứng hoá catalog ở đây; `agy models` vẫn là nguồn picker.
        try:
            from engine import antigravity_resolve_model
            model = antigravity_resolve_model(model)
        except Exception:
            pass
        self.model = model
        self.instructions = instructions
        self.session_id = None          # có giá trị -> nối lại mạch cũ
        self._session_moi = None
        # True khi lượt này phải bỏ --conversation vì agy trả về rỗng / cắt mạch.
        # Dashboard xoá id đã lưu để lượt sau mồi lại transcript, không nối mạch hỏng.
        self.mach_khoi_phuc = False
        # Transcript SQLite đã gói (compaction.bootstrap_prompt). BẮT BUỘC khi không nối
        # được --conversation: đường file tắt mạch, và lượt trống tự mở mạch mới. Thiếu cái
        # này thì agy chỉ thấy câu vừa gõ - quên sạch đoạn chat cùng phiên.
        self.prompt_khoi_phuc = None
        self.mode = "suggest"
        # File mcp_config riêng cho ĐÚNG lượt này. Chỉ dùng được nếu bản `agy` trên máy có cờ
        # nhận file cấu hình (hỏi `co_co` trước khi truyền). Có thì hết cảnh hai brain chạy cùng
        # lúc ghi đè header X-Javis-Vault của nhau trong file HOME dùng chung.
        self.mcp_config: Optional[str] = None
        self.extra_args: list[str] = []
        # Độ sâu suy nghĩ (`main._cli_do_sau_khac` đặt). None = không truyền cờ nào.
        # Chỉ tới được dòng lệnh khi `co_effort` thấy bản CLI này khai đủ cờ lẫn giá trị.
        self.effort = None
        self.include_dirs: list[str] = []
        # Trần thời gian một lượt. Gemini CLI không cần vì `--approval-mode` chặn mọi câu hỏi;
        # ở đây mức suggest/auto CHƯA ĐO được là CLI có dừng hỏi không, mà headless dừng hỏi là
        # treo vĩnh viễn. Thà cắt và báo còn hơn để một việc nền ngậm tiến trình cả đêm.
        self.timeout = float(os.environ.get("JAVIS_AGY_TIMEOUT") or 900)

    def is_available(self) -> bool:
        return self.cli_path is not None

    def _build_args(self, prompt_argv: Optional[str], noi_mach: bool = True,
                    them: Optional[list] = None, ct_stdin: str = "") -> list[str]:
        dam_bao_quyen_headless()
        args = [self.cli_path]
        if self.model and co_co("--model"):
            args += ["--model", self.model]
        args += co_quyen_cho_mode(self.mode, headless=True)
        args += co_effort(self.effort, self.model)
        if self.mcp_config and co_co("--mcp-config", "--mcp-config-file"):
            args += ["--mcp-config", self.mcp_config]
        if co_co("--output-format"):
            args += ["--output-format", "stream-json"]
        if noi_mach and self.session_id and co_co("--conversation"):
            args += ["--conversation", self.session_id]
        if co_co("--add-dir"):
            for d in self.include_dirs:
                args += ["--add-dir", str(d)]
        args += list(them or [])
        # Trần thời gian của CHÍNH `agy` trong print mode, mặc định 5 phút. Không đặt thì việc
        # nền dài bị chính CLI cắt ở phút thứ 5 trong khi Javis còn ngồi đợi tới 15 - và cắt kiểu
        # đó trả về câu trả lời dở dang chứ không báo lỗi, nên rất khó đoán ra.
        if co_co("--print-timeout"):
            args += ["--print-timeout", f"{int(self.timeout)}s"]
        args += list(self.extra_args)
        # Cờ prompt PHẢI nằm CUỐI CÙNG. `agy` bỏ qua mọi cờ đứng sau `-p`, nên chèn thêm cờ ở
        # dưới là `--output-format stream-json` bị rơi, CLI in chữ thuần, bộ đọc stream không
        # hiểu và người dùng nhận một bong bóng rỗng - hỏng lặng lẽ, không có lấy một câu lỗi.
        if prompt_argv is not None:
            args += ["-p", prompt_argv]
        else:
            # Đi stdin: cú pháp lấy từ công thức đã ĐO được trên chính máy này, không phải công
            # thức đoán. Xem `_CT_STDIN` và `_do_stdin`.
            args += list(dict(_CT_STDIN).get(ct_stdin or "rong", ["-p", ""]))
        return args

    def _chon_duong(self, full: str) -> str:
        """Prompt này đi đường nào: argv, stdin hay file ngữ cảnh.

        Tách hàm riêng vì nó ĐỒNG BỘ và có thể chậm (lần đầu phải chạy `agy --help`, trần 20
        giây), nên `query()` đẩy nó sang worker thay vì gọi thẳng trong event loop.
        """
        ep = (os.environ.get("JAVIS_AGY_PROMPT_DAI") or "").strip().lower()
        if ep in ("stdin", "file", "argv"):
            return duong_prompt_dai(self.cli_path) if ep == "stdin" else ep
        # Đo bằng _do_dai_argv chứ KHÔNG bằng len(): trần của hệ điều hành tính theo byte
        # (Linux) hoặc đơn vị UTF-16 (Windows), mà tiếng Việt tốn ~1.3 byte mỗi ký tự.
        do_dai = _do_dai_argv(full) + sum(_do_dai_argv(a) + 3 for a in self._build_args(""))
        if do_dai <= _tran_argv():
            return "argv"     # vừa dòng lệnh thì cứ đường cũ, đã chạy tốt trên Linux/macOS
        return duong_prompt_dai(self.cli_path)

    def _gop_prompt(self, phan_user: str) -> str:
        dau = (self.instructions.strip() + "\n\n") if self.instructions else ""
        return guard_long_prompt(dau + _GHI_CHU_TOOL_AGY + "\n\n" + phan_user, phan_user)

    def phan_user_gui(self, prompt: str, duong: str) -> str:
        """Phần user đưa vào agy.

        Có mạch native và không đi file → CLI tự nhớ, chỉ gửi câu hiện tại.
        Đường file tắt `--conversation`; lượt trống cũng bỏ mạch. Hai ca đó phải gửi
        transcript đã mồi (`prompt_khoi_phuc`), không thì model quên đoạn chat cùng phiên.
        """
        if duong != "file" and self.session_id:
            return prompt
        return (self.prompt_khoi_phuc or prompt)

    async def query(self, prompt: str) -> AsyncIterator[dict]:
        """Một lượt chat. Tự chọn đường đưa prompt, và tự thử lại nếu đường đó không tới nơi."""
        if not self.cli_path:
            yield {"type": "error",
                   "content": f"Không tìm thấy Antigravity CLI (`agy`). Cài một lần trên máy "
                              f"chạy Javis:\n\n`{lenh_cai()}`\n\nRồi gõ `agy` một lần để đăng "
                              f"nhập Google."}
            return
        cau = prompt
        # Đo đường đi theo câu hiện tại (có mạch thì payload ngắn). Nếu ra file thì
        # `phan_user_gui` đổi sang transcript mồi trước khi chạy.
        duong = await asyncio.to_thread(self._chon_duong, self._gop_prompt(cau))
        full = self._gop_prompt(self.phan_user_gui(cau, duong))
        ket: dict = {}
        # Lượt đi stdin là lượt CÓ THỂ HỎNG rồi thử lại, nên giữ lỗi của nó lại thay vì bắn ngay
        # ra màn hình. Chủ repo đã thấy đúng cảnh ngược lại: hai bong bóng đỏ "Error: empty
        # prompt" và "thoát với mã 1" hiện lên, rồi mới tới câu trả lời - người dùng không có
        # cách nào biết cái đỏ đó Javis đã tự xử xong.
        # Giữ lỗi tới cuối: còn có thể thử lại (stdin→file, mạch mới, bỏ MCP). Bắn lỗi sớm
        # làm người dùng thấy 2-3 bong bóng đỏ rồi mới có câu trả lời / hoặc ô trống.
        async for ev in self._mot_luot(full, cau, duong, ket, giu_loi=True):
            yield ev
        # Vượt trần dòng lệnh: chạy lại NGAY bằng đường không có trần. Không có nhánh này thì
        # người dùng nhận nguyên "OSError: [Errno 7] Argument list too long" - một câu họ không
        # sửa được gì, và lượt chat coi như mất trắng (báo 2026-08-30, chat dài tiếng Việt).
        if ket.get("qua_tran_argv"):
            _duong_lui = await asyncio.to_thread(duong_prompt_dai, self.cli_path)
            if _duong_lui == "argv":      # cửa thoát env đang ép argv, mà argv vừa nổ
                _duong_lui = "file"
            print(f"[antigravity] prompt vượt trần dòng lệnh, chuyển sang {_duong_lui}",
                  file=sys.stderr)
            ket = {}
            full = self._gop_prompt(self.phan_user_gui(cau, _duong_lui))
            async for ev in self._mot_luot(full, cau, _duong_lui, ket, giu_loi=True):
                yield ev
            duong = _duong_lui
        # Prompt KHÔNG TỚI NƠI có hai hình dạng, và bản trước chỉ bắt được một:
        #   - chạy xong, không lỗi, không lấy một chữ (bản CLI nuốt stdin);
        #   - thoát mã 1 kèm "Error: empty prompt. Usage: agy --print ..." (bản CLI kiểm giá trị
        #     cờ TRƯỚC khi ngó tới stdin - chính là bản của chủ repo, đo 2026-08-13).
        # Ca thứ hai rơi vào nhánh "có lỗi" nên bản trước bỏ mặc, và người dùng lĩnh trọn câu
        # tiếng Anh mà họ không sửa được gì với nó. Cả hai nay đều đổi sang đường file NGAY trong
        # lượt này.
        _loi_thieu_prompt = any(_la_loi_thieu_prompt(x) for x in ket.get("cac_loi") or [])
        # Hình dạng thứ BA của "prompt không tới nơi", tinh vi hơn hai cái trên vì nó vẫn trả lời
        # trôi chảy: prompt tới nơi nhưng HỎNG DẤU. Chủ repo báo 2026-08-13 kèm ảnh - chữ trong
        # câu trả lời thành "gm", "hn", mỗi ký tự tiếng Việt 3 byte hoá 3 dấu U+FFFD.
        # Đó là bên đọc cắt mẩu ống dẫn giữa một ký tự rồi giải mã từng mẩu rời. Javis không sửa
        # được `agy`, nhưng phát hiện được: U+FFFD gần như không bao giờ xuất hiện trong câu trả
        # lời lành lặn.
        _hong_dau = "�" in (ket.get("text") or "")
        _thu_lai = duong.startswith("stdin") and (
            _hong_dau or (not ket.get("text") and (_loi_thieu_prompt or not ket.get("loi"))))
        if _thu_lai:
            _vi_sao = ("stdin làm hỏng dấu tiếng Việt" if _hong_dau
                       else "công thức stdin bị CLI từ chối" if _loi_thieu_prompt
                       else "stdin trả về rỗng")
            print(f"[antigravity] {_vi_sao}, chuyển sang file ngữ cảnh", file=sys.stderr)
            await asyncio.to_thread(nho_duong, self.cli_path, "file", _vi_sao)
            _ket_cu = ket
            ket = {}
            full = self._gop_prompt(self.phan_user_gui(cau, "file"))
            async for ev in self._mot_luot(full, cau, "file", ket, giu_loi=True):
                yield ev
            # Đường file cũng hỏng dấu, mà lượt stdin thì có chữ: giữ lượt nào cũng vậy thôi,
            # lấy lượt sau cho nhất quán rồi nói thẳng là lỗi nằm trong CLI.
            if _hong_dau and not ket.get("text"):
                ket = _ket_cu
        elif duong.startswith("stdin") and ket.get("text"):
            await asyncio.to_thread(nho_duong, self.cli_path, duong, "đã chạy được")

        # Lượt TRỐNG (thoát 0, không chữ) hay gặp khi chat dài / nối `--conversation`:
        # agy xìu mạch nhưng không báo lỗi, Javis trước đây cứ bảo "CLI quá cũ mất stdout".
        # Agent bị cắt ("Agent execution terminated" / thoát mã 1) cùng một đường chữa:
        # mở mạch mới trong CÙNG lượt, rồi (nếu cần) bỏ MCP hub một lần.
        _rong = not (ket.get("text") or "").strip()
        _mcp_cu = self.mcp_config
        if _rong and self.session_id:
            print("[antigravity] lượt trống hoặc agent bị cắt - thử lại mạch hội thoại mới",
                  file=sys.stderr)
            self.session_id = None
            self.mach_khoi_phuc = True
            ket = {}
            full = self._gop_prompt(self.phan_user_gui(cau, duong))
            duong = await asyncio.to_thread(self._chon_duong, full)
            async for ev in self._mot_luot(full, cau, duong, ket, giu_loi=True):
                yield ev
        if (not (ket.get("text") or "").strip() and ket.get("loi")
                and _mcp_cu and _la_loi_agent_cut("\n".join(ket.get("cac_loi") or []))):
            print("[antigravity] vẫn cắt - thử lại không MCP hub (một lần)", file=sys.stderr)
            self.mcp_config = None
            self.session_id = None
            self.mach_khoi_phuc = True
            ket = {}
            try:
                full = self._gop_prompt(self.phan_user_gui(cau, duong))
                duong = await asyncio.to_thread(self._chon_duong, full)
                async for ev in self._mot_luot(full, cau, duong, ket, giu_loi=True):
                    yield ev
            finally:
                self.mcp_config = _mcp_cu

        # Không có chữ trả lời: lỗi auth vẫn là `error` (dashboard + test đòi type đó). Các lỗi
        # còn lại (agent cut đã thử lại xong, thoát mã lạ...) thành `final` để dashboard không
        # hiện "(không có nội dung trả về)" bên cạnh bong bóng đỏ.
        text = (ket.get("text") or "").strip()
        if text:
            # Không nuốt chuyện này: trả lời mà thiếu system prompt thì vẫn trôi chảy, người dùng
            # không tài nào nhận ra Javis vừa quên hết luật và bộ nhớ của mình. Đó đúng là kiểu
            # sai âm thầm mà file này viết ra để tránh. Nhưng chỉ nói khi BIẾT CHẮC - dán một câu
            # cảnh báo vào mọi lượt vì không đo được cũng là một kiểu nói sai.
            if ket.get("biet_doc_hay_khong", True) and not ket.get("doc_duoc", True):
                print(f"[antigravity] model không đọc được file ngữ cảnh "
                      f"{ket.get('ten_ngu_canh')} (đã thử: {ket.get('da_thu_doc')})",
                      file=sys.stderr)
                text += (_CANH_BAO_DOC_HONG if ket.get("da_thu_doc") else _CANH_BAO_CHUA_DOC)
            # Đổi đường rồi mà chữ vẫn hỏng dấu: hết cách trong tầm Javis. Nói thẳng, đừng để
            # người dùng ngồi đoán xem mình gõ sai hay máy hỏng.
            elif "�" in text:
                print("[antigravity] câu trả lời vẫn còn ký tự hỏng sau khi đổi đường",
                      file=sys.stderr)
                text += _CANH_BAO_HONG_DAU
            yield {"type": "final", "content": text}
        elif ket.get("loi") or (ket.get("cac_loi") or []):
            loi_gop = "\n".join(x for x in (ket.get("cac_loi") or []) if x).strip()
            noi_dung = (loi_gop or (
                "Antigravity vừa lỗi và không kịp trả lời. Hãy gửi lại câu hỏi "
                "(Javis đã bỏ mạch hỏng nếu có), hoặc đổi model / mở hội thoại mới."))
            # "chưa đăng nhập" là bản dịch Việt của auth fail - _la_loi_chua_dang_nhap chỉ nhận
            # bản tiếng Anh thô nên phải soi cả hai.
            if _la_loi_chua_dang_nhap(noi_dung) or "chưa đăng nhập" in noi_dung.lower():
                yield {"type": "error", "content": noi_dung}
            else:
                yield {"type": "final", "content": noi_dung}
        else:
            # Lưới an toàn cuối. Hay gặp khi nối mạch chat dài (agy thoát 0, stdout trống) -
            # không phải lúc nào cũng "CLI quá cũ" (issue #76). Im lặng thì bong bóng rỗng.
            yield {"type": "error",
                   "content": "Antigravity chạy xong nhưng không trả lời. Hay gặp khi chat "
                              "dài (mạch hội thoại bị đứt). Javis đã thử lại với mạch mới "
                              "nếu có. Gửi lại câu hỏi hoặc mở hội thoại mới. Nếu mọi lượt "
                              "đều trống, nâng cấp CLI: "
                              f"`{lenh_cai()}`"}

    async def _mot_luot(self, full: str, prompt: str, duong: str, ket: dict,
                        giu_loi: bool = False) -> AsyncIterator[dict]:
        """Chạy ĐÚNG một tiến trình `agy` theo đường đã chọn.

        Chỉ phát ra sự kiện dọc đường (tool_call, usage, error). Kết quả tổng của lượt đổ vào
        `ket` để `query()` quyết có phải thử lại đường khác không - phát `final` ở đây thì lượt
        thử lại sẽ đẩy ra hai câu trả lời.

        `giu_loi=True` thì lỗi được gom vào `ket["cac_loi"]` thay vì bắn ra ngay: lượt này còn có
        thể được thử lại bằng đường khác, mà một câu lỗi tiếng Anh hiện lên rồi câu trả lời hiện
        sau chỉ làm người dùng hoang mang.
        """
        tep_ngu_canh = ten_ngu_canh = ""
        prompt_argv = full
        them_args: list[str] = []
        if duong == "file":
            try:
                tep_ngu_canh, ten_ngu_canh = _viet_file_ngu_canh(self.cwd, full)
            except Exception as e:
                ket.update(text="", loi=True, doc_duoc=True, ten_ngu_canh="",
                           cac_loi=[])
                yield {"type": "error",
                       "content": f"Không ghi được file ngữ cảnh cho Antigravity CLI "
                                  f"({type(e).__name__}: {e}). Prompt của Javis dài hơn trần "
                                  f"dòng lệnh của hệ điều hành nên phải đi qua file. Kiểm tra "
                                  f"quyền ghi của thư mục state, hoặc đổi bộ não khác ở trang "
                                  f"Models."}
                return
            prompt_argv = _loi_nhac_file(ten_ngu_canh, self.prompt_khoi_phuc or prompt)
            # File nằm ngoài cwd (xem `_viet_file_ngu_canh`) nên phải mở quyền đọc cho đúng thư
            # mục đó, không thì model nhìn thấy đường dẫn mà mở không được.
            if co_co("--add-dir"):
                them_args = ["--add-dir", str(Path(tep_ngu_canh).parent)]
        # Không nối --conversation khi đi đường file: mạch CLI còn trỏ file ngữ cảnh lượt
        # trước (đã xoá). Phần lịch sử lúc đó phải nằm TRONG `full` (prompt_khoi_phuc), không
        # phải ở mạch native - query() chọn transcript mồi trước khi gọi hàm này.
        qua_stdin = duong.startswith("stdin")
        args = self._build_args(None if qua_stdin else prompt_argv,
                                noi_mach=(duong != "file"), them=them_args,
                                ct_stdin=duong.partition(":")[2])
        loop = asyncio.get_running_loop()
        hang: asyncio.Queue = asyncio.Queue()
        HET = object()

        def doc_luong():
            proc = None
            try:
                import child_env
                proc = subprocess.Popen(
                    args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    cwd=self.cwd, text=True, encoding="utf-8", errors="replace", bufsize=1,
                    creationflags=_no_window(), start_new_session=(os.name != "nt"),
                    env=child_env.for_engine(),   # không lộ khoá riêng của Javis cho `env` agent chạy
                )
                _yield_cpu(proc)
                try:
                    if qua_stdin:
                        _ghi_stdin(proc, full)
                    proc.stdin.close()
                except Exception:
                    pass
                for line in iter(proc.stdout.readline, ""):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        loop.call_soon_threadsafe(hang.put_nowait, json.loads(line))
                    except json.JSONDecodeError:
                        loop.call_soon_threadsafe(hang.put_nowait, {"_raw": line})
                err = ""
                try:
                    err = (proc.stderr.read() or "").strip()
                except Exception:
                    pass
                ma = proc.wait(timeout=self.timeout)
                if ma != 0 or err:
                    loop.call_soon_threadsafe(hang.put_nowait, {"_exit": ma, "_err": err})
            except subprocess.TimeoutExpired:
                loop.call_soon_threadsafe(
                    hang.put_nowait,
                    {"_exit": -1, "_err": f"Antigravity CLI chạy quá {int(self.timeout)}s nên bị "
                                          f"cắt. Nếu việc thật sự dài thì nâng biến môi trường "
                                          f"JAVIS_AGY_TIMEOUT."})
            except OSError as e:
                # E2BIG = prompt vượt trần dòng lệnh của hệ điều hành. Phép đo ở `_chon_duong`
                # có thể vẫn hụt (biến môi trường to chiếm chỗ trong ARG_MAX chung, hoặc bản
                # `agy` nào đó tự nối thêm), nên đây là lưới an toàn CUỐI: đánh dấu để `query()`
                # chạy lại bằng stdin/file thay vì ném "OSError: [Errno 7] Argument list too
                # long" thẳng vào mặt người dùng - câu đó họ không sửa được gì (báo 2026-08-30).
                qua_tran = getattr(e, "errno", None) in (errno.E2BIG, errno.ENAMETOOLONG)
                loop.call_soon_threadsafe(
                    hang.put_nowait,
                    {"_exit": -1, "_err": f"{type(e).__name__}: {e}", "_qua_tran": qua_tran})
            except Exception as e:
                loop.call_soon_threadsafe(hang.put_nowait,
                                          {"_exit": -1, "_err": f"{type(e).__name__}: {e}"})
            finally:
                try:
                    if proc and proc.poll() is None:
                        proc.terminate()
                except Exception:
                    pass
                # Dọn file ngữ cảnh ở ĐÂY chứ không ở vòng đọc sự kiện: luồng này luôn chạy hết,
                # kể cả khi người dùng đóng tab giữa chừng và không ai đọc nốt hàng đợi nữa.
                # Để sót là rác tích dần trong brain của người dùng.
                if tep_ngu_canh and not os.environ.get("JAVIS_AGY_GIU_NGU_CANH"):
                    try:
                        os.unlink(tep_ngu_canh)
                    except Exception:
                        pass
                loop.call_soon_threadsafe(hang.put_nowait, HET)

        threading.Thread(target=doc_luong, name=f"javis-agy-{self.tag}", daemon=True).start()

        cac_manh: list[str] = []
        cac_loi: list[str] = []
        chan: dict = {}   # trạng thái phụ của vòng đọc; hiện giữ "toan_van" (xem _chot_van)
        da_loi = False
        # Đi đường file thì phải biết model có ĐỌC ĐƯỢC file không, và phải phân biệt cho đúng ba
        # trạng thái chứ không phải hai. Bản đầu chỉ dò tên file trong bất kỳ sự kiện nào, và nó
        # sai theo cả hai chiều:
        #   - Sự kiện `tool_call` phát ra TRƯỚC khi biết đọc được hay không. Sandbox chặn, quyền
        #     bị từ chối, file mất - vẫn có tên file trong đó, vẫn bị tính là "đã đọc". Tức lưới
        #     an toàn mù đúng lúc cần nhất.
        #   - Bản CLI cũ không có `--output-format` thì stdout là chữ thuần, không có sự kiện có
        #     cấu trúc nào cả. Lúc đó cờ luôn tắt và MỌI lượt bị dán cảnh báo oan.
        # Nên: chỉ tính "đọc được" khi thấy KẾT QUẢ tool không lỗi có nhắc tên file, và khi không
        # có sự kiện cấu trúc nào thì thành thật ghi nhận là KHÔNG BIẾT, không dán gì.
        ten_ngan = ten_ngu_canh.replace("\\", "/").rsplit("/", 1)[-1]
        doc_duoc = (duong != "file")
        da_thu_doc = False
        # Đo được hay không = có xin `--output-format stream-json` VÀ CLI có trả về JSON thật.
        # Bản cũ không có cờ đó, hoặc bản 1.0.0 dính lỗi nuốt stdout, đều cho ra toàn dòng `_raw`
        # - lúc đó vắng sự kiện tool KHÔNG chứng minh được gì.
        co_stream = co_co("--output-format")
        co_json = False
        qua_tran_argv = False
        while True:
            ev = await hang.get()
            if ev is HET:
                break
            if ev.get("_qua_tran"):
                qua_tran_argv = True      # query() sẽ chạy lại bằng stdin/file
            if duong == "file" and not doc_duoc:
                t = str(ev.get("type") or ev.get("event") or "").lower()
                if "_raw" not in ev and "_exit" not in ev:
                    co_json = True
                if ten_ngan and ten_ngan in str(ev):
                    if t in ("tool_result", "tool_output"):
                        tt = (str(ev.get("status") or "") + " "
                              + str(ev.get("output") or ev.get("content") or "")[:300]).lower()
                        if not any(k in tt for k in ("error", "fail", "denied", "not found",
                                                     "no such", "permission")):
                            doc_duoc = True
                    else:
                        da_thu_doc = True
            for ra in self._doi_su_kien(ev, cac_manh, chan):
                if ra.get("type") == "error":
                    da_loi = True
                    cac_loi.append(str(ra.get("content") or ""))
                    if giu_loi:
                        continue      # lượt này còn có thể thử lại bằng đường khác
                yield ra
        ket.update(text=_chot_van("".join(cac_manh).strip(), chan.get("toan_van", "")),
                   loi=da_loi, cac_loi=cac_loi,
                   ten_ngu_canh=ten_ngu_canh, qua_tran_argv=qua_tran_argv,
                   doc_duoc=doc_duoc, da_thu_doc=da_thu_doc,
                   biet_doc_hay_khong=(duong != "file") or (co_stream and co_json))

    def _doi_su_kien(self, ev: dict, cac_manh: list, chan: Optional[dict] = None) -> list:
        """Một dòng NDJSON của `agy` -> 0..n sự kiện theo hợp đồng của Javis.

        CHƯA ĐO được tên trường thật, nên nhận rộng: gom mọi hình dạng "có chữ để hiện" mà một
        stream sự kiện hay dùng. Dòng lạ hoàn toàn thì giữ nguyên làm chữ ở cuối hàm - mất công
        đẹp còn hơn mất câu trả lời.
        """
        if "_raw" in ev:
            sach = _loc_thong_bao_he_thong(str(ev["_raw"]))
            if sach:
                cac_manh.append(sach)
            return []
        if "_exit" in ev:
            loi = str(ev.get("_err") or "").strip()
            if ev.get("_exit") == 0 and not loi:
                return []
            if _la_loi_chua_dang_nhap(loi):
                return [{"type": "error",
                         "content": "Antigravity CLI chưa đăng nhập. Mở terminal trên máy chạy "
                                    "Javis, gõ `agy` rồi làm theo hướng dẫn (qua SSH thì nó in "
                                    "ra một link để mở trên máy bạn)."}]
            # Exit ≠ 0 nhưng stderr trống: vẫn có thể đã có chữ từ stream. Không bịa thêm
            # "thoát với mã 1" nếu không có gì để nói - query() sẽ tự thử lại / gom lỗi.
            if not loi:
                if ev.get("_exit") in (None, 0):
                    return []
                loi = f"Antigravity CLI thoát với mã {ev.get('_exit')}."
            return [{"type": "error",
                     "content": _loi_user_agy(loi, ma_exit=ev.get("_exit"))}]

        t = str(ev.get("type") or ev.get("event") or "").lower()

        # `agy` gói payload LỒNG dưới đúng tên sự kiện, đo trên 1.1.12:
        #
        #   {"event":"init","conversation_id":"...","init":{"model":"...","cwd":"/app"}}
        #   {"event":"step_update","step_update":{"step_type":"agent_response",
        #                                        "text_delta":"Xin chào!","usage":{...}}}
        #   {"event":"result","result":{"status":"SUCCESS","response":"Xin chào!","usage":{...}}}
        #
        # Bản đầu chỉ đọc tầng NGOÀI CÙNG nên không thấy gì - `agy` chạy thành công mà bong bóng
        # trả lời rỗng. Trải phẳng một tầng để phần dưới đọc như mọi stream phẳng khác. Giữ khoá
        # tầng ngoài khi trùng tên là cố ý: `conversation_id` nằm ở ngoài chứ không ở trong.
        _sub = ev.get(t)
        if isinstance(_sub, dict):
            _gop = dict(_sub)
            _gop.update({k: v for k, v in ev.items() if k != t})
            ev = _gop

        # Mở mạch: nhặt id hội thoại để lượt sau nối lại được.
        if t in ("init", "session", "conversation", "start", "system"):
            for k in ("conversation_id", "session_id", "conversationId", "sessionId", "id"):
                v = ev.get(k)
                if isinstance(v, str) and v.strip():
                    self.session_id = v.strip()
                    break
            return []

        if t in ("tool_use", "tool_call", "tool"):
            return [{"type": "tool_call",
                     "name": str(ev.get("tool_name") or ev.get("name") or ""),
                     "id": str(ev.get("tool_id") or ev.get("id") or ""),
                     "input": ev.get("parameters") or ev.get("input") or {}}]
        if t in ("tool_result", "tool_output"):
            return [{"type": "tool_result", "id": str(ev.get("tool_id") or ev.get("id") or ""),
                     "status": str(ev.get("status") or ""),
                     "content": str(ev.get("output") or ev.get("content") or "")[:2000]}]
        # Thông báo nội bộ khi task nền xong (pip list, số trang PDF…). Không phải câu người dùng.
        if t in ("message", "inbox", "task", "task_update", "task_complete", "notification"):
            return []
        if t == "error":
            tin = str(ev.get("message") or ev.get("error") or "Antigravity CLI lỗi.")
            if _la_loi_chua_dang_nhap(tin):
                return [{"type": "error",
                         "content": "Antigravity CLI chưa đăng nhập. Gõ `agy` một lần trên máy "
                                    "chạy Javis."}]
            if str(ev.get("severity") or "error") == "warning":
                return []
            return [{"type": "error", "content": _loi_user_agy(tin)}]

        ra = []
        if t in ("result", "final", "done", "complete"):
            st = ev.get("stats") or ev.get("usage") or {}
            if isinstance(st, dict) and st:
                ra.append({"type": "usage",
                           "input_tokens": int(st.get("input_tokens")
                                               or st.get("prompt_tokens") or 0),
                           "output_tokens": int(st.get("output_tokens")
                                                or st.get("completion_tokens") or 0),
                           "total_tokens": int(st.get("total_tokens") or 0),
                           "cached": int(st.get("cached") or 0)})
            if str(ev.get("status") or "").lower() == "error":
                e = ev.get("error") or {}
                tin = str(e.get("message") if isinstance(e, dict) else e) or ""
                ra.append({"type": "error",
                           "content": tin[:1500] or "Antigravity CLI kết thúc với lỗi."})
                return ra
            # Sự kiện kết thúc mang LẠI TOÀN VĂN câu trả lời trong `response`, trong khi các
            # `text_delta` trước đó đã gom đủ rồi -> gom tiếp là câu trả lời hiện HAI LẦN.
            #
            # Nhưng cũng KHÔNG được bỏ hẳn: lượt trả lời ngắn có bản chỉ phát mỗi `result`,
            # không có delta nào. Nên chỉ lấy khi tay trắng - đúng một lần, và không bao giờ
            # rỗng vì lý do "đã bỏ qua chỗ duy nhất có chữ".
            if any((x or "").strip() for x in cac_manh):
                # Vẫn GIỮ LẠI toàn văn để `_chot_van` gọt phần chữ thừa đứng trước nó.
                if chan is not None:
                    for k in ("response", "content", "text", "output"):
                        v = ev.get(k)
                        if isinstance(v, str) and v.strip():
                            chan["toan_van"] = _loc_thong_bao_he_thong(v.strip())
                            break
                return ra

        # Bước không phải câu trả lời (docs headless: user_input / checkpoint / tool) -
        # đừng gom `output` của tool thành chữ trợ lý rồi bỏ qua `result.response`.
        _step = str(ev.get("step_type") or "").lower()
        if _step in ("user_input", "checkpoint", "tool", "system_message", "system",
                     "task", "task_update", "notification", "message"):
            if _step == "tool":
                info = ev.get("tool_info") if isinstance(ev.get("tool_info"), dict) else {}
                ten = str(ev.get("tool_name") or info.get("name") or "")
                if ten:
                    return [{"type": "tool_call",
                             "name": ten,
                             "id": str(ev.get("tool_id") or ev.get("id") or ""),
                             "input": info.get("parameters") or ev.get("parameters") or {}}]
            return []

        # Còn lại: mọi thứ trông như chữ của trợ lý đều gom vào câu trả lời. Đây là chỗ hứng
        # những hình dạng chưa đo được, nên viết rộng có chủ đích.
        if str(ev.get("role") or "assistant").lower() in ("assistant", "model", "agent", ""):
            for k in ("text_delta", "content", "text", "delta", "message", "response", "output"):
                v = ev.get(k)
                if isinstance(v, str) and v:
                    sach = _loc_thong_bao_he_thong(v)
                    if sach:
                        cac_manh.append(sach)
                    break
                if isinstance(v, dict):
                    vv = v.get("text") or v.get("content")
                    if isinstance(vv, str) and vv:
                        sach = _loc_thong_bao_he_thong(vv)
                        if sach:
                            cac_manh.append(sach)
                        break
        return ra


_MO_DAU_HE_THONG = (
    "The following is a <SYSTEM_MESSAGE> not actually sent by the user. "
    "It is provided by the system as important information to pay attention to."
)
# Khối đầy đủ, hoặc bị cắt giữa chừng (chat người dùng dán tới "task-49 fin").
_KHOI_HE_THONG_RE = re.compile(
    r"(?:" + re.escape(_MO_DAU_HE_THONG) + r"\s*)?"
    r"<SYSTEM_MESSAGE>\s*"
    r"[\s\S]*?"
    r"(?:</SYSTEM_MESSAGE>|$)",
    re.IGNORECASE,
)
_DONG_TASK_NEN_RE = re.compile(
    r"^The task has been started in the background\. Waiting for results\.\s*",
    re.IGNORECASE | re.MULTILINE,
)


def _loc_thong_bao_he_thong(text: str) -> str:
    """Gỡ thông báo nội bộ Antigravity (task nền xong) khỏi chữ gửi ra chat.

    Ca 15/09: lượt `run-command` chạy nền xong thì `agy` nhét khối
    `<SYSTEM_MESSAGE> Task id ... finished ... pip list / số trang PDF` vào stream.
    Vòng đọc gom rộng nên nguyên dump hiện như câu trả lời. Không phải lỗi API hay não kém.
    """
    s = str(text or "")
    if not s:
        return ""
    doi = False
    if "<SYSTEM_MESSAGE>" in s or _MO_DAU_HE_THONG[:40] in s:
        moi = _KHOI_HE_THONG_RE.sub("", s)
        moi = moi.replace(_MO_DAU_HE_THONG, "")
        doi = moi != s
        s = moi
    moi = _DONG_TASK_NEN_RE.sub("", s)
    if moi != s:
        doi = True
        s = moi
    if not s.strip():
        return ""
    return s.strip() if doi else s


def _chot_van(gom: str, toan_van: str) -> str:
    """Bỏ phần chữ TRUNG GIAN lọt vào TRƯỚC câu trả lời cuối.

    Sự cố 13/09/2026: bản tin giá vàng gửi ra Telegram mở đầu bằng "The task has been started
    in the background. Waiting for results." Không phải lỗi dữ liệu - đó là câu model tự nói
    ở bước chờ tác vụ nền, và vòng đọc sự kiện dưới kia cố ý gom RỘNG ("mọi thứ trông như chữ
    của trợ lý"), nên câu trạng thái đó bị nối thẳng vào đầu câu trả lời thật.

    Trọng tài là `response` của sự kiện `result`: `agy` mang TOÀN VĂN câu trả lời cuối ở đó.
    Chỗ gom mà KẾT THÚC bằng đúng toàn văn ấy nhưng dài hơn thì phần dôi ra nằm ở ĐẦU, và
    theo định nghĩa nó không thuộc câu trả lời -> cắt.

    Cố ý chỉ xét `endswith`, KHÔNG xét "toàn văn nằm đâu đó trong chỗ gom": bản `agy` nào cắt
    ngắn `response` cho câu trả lời dài thì bản cắt ngắn ấy vẫn là chuỗi con, và tin theo nó
    là tự tay xén mất phần đuôi. Không khớp thì giữ nguyên chỗ gom - thà thừa một dòng lạ
    người đọc nhận ra ngay, còn hơn thiếu một đoạn không ai biết là đã mất.
    """
    gom = _loc_thong_bao_he_thong(gom)
    toan_van = _loc_thong_bao_he_thong(toan_van)
    if not toan_van or not gom or gom == toan_van:
        ket = gom
    elif gom.endswith(toan_van):
        ket = toan_van
    else:
        ket = gom
    try:
        from channel_context import gon_nhat_ky_lam_viec
        return gon_nhat_ky_lam_viec(ket)
    except Exception:
        return ket


def _la_loi_chua_dang_nhap(loi: str) -> bool:
    """Câu này có phải chuyện chưa đăng nhập không.

    "select login method" nằm trong danh sách vì bản `agy` chưa có phiên KHÔNG báo lỗi - nó mở
    thẳng menu chọn cách đăng nhập rồi ngồi chờ bàn phím (ảnh chủ repo 2026-08-13). Với một
    lượt chạy nền thì đó chính là "chưa đăng nhập", chỉ khác cách nói.
    """
    l = (loi or "").lower()
    return any(k in l for k in ("not signed in", "not logged in", "sign in", "login required",
                                "unauthenticated", "no active session", "authentication",
                                "select login method"))


def kiem_tra_nhanh(timeout: float = 60.0) -> dict:
    """Chạy thử một lượt cực ngắn cho nút "Kiểm tra lại" ở trang Models.

    Chỉ đọc trạng thái từ `models` thì mới biết tài khoản còn sống, chưa biết luồng chat có
    chạy không - mà đúng chỗ đó là chỗ Gemini CLI gãy. Nên ở đây chạy thật một lượt.
    """
    cli = find_antigravity_cli()
    if not cli:
        return {"ok": False, "error": f"Chưa cài Antigravity CLI. {lenh_cai()}"}
    args = [cli]
    if co_co("--output-format"):
        args += ["--output-format", "json"]
    args += ["-p", "Trả lời đúng một chữ: ok"]
    try:
        # stdin=DEVNULL: chưa đăng nhập thì `agy` mở menu "Select login method" chờ bàn phím
        # (xem chú thích dưới) - cắt stdin để nó thoát ngay với mã lỗi thay vì treo đủ timeout.
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=_no_window(),
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        # Hết giờ ở đây gần như LUÔN là "chưa đăng nhập" chứ không phải máy chậm: chưa có phiên
        # thì `agy` mở menu "Select login method" rồi ngồi chờ bàn phím, mà ở đây không có ai
        # gõ. Câu "không trả lời kịp" đúng về mặt kỹ thuật nhưng chỉ sai đường - chủ repo bấm
        # Kiểm tra lại và ngồi nhìn "Đang thử..." mà không biết việc phải làm là đăng nhập
        # (ảnh 2026-08-13). Soi thứ nó kịp in ra để nói cho đúng.
        _ra = ""
        for _t in (getattr(e, "stdout", None), getattr(e, "stderr", None), getattr(e, "output", None)):
            if isinstance(_t, bytes):
                _t = _t.decode("utf-8", "replace")
            if _t:
                _ra += _t
        if _la_loi_chua_dang_nhap(_ra) or "select login method" in _ra.lower():
            return {"ok": False,
                    "error": "Chưa đăng nhập - CLI đang đứng ở màn chọn cách đăng nhập. Mở "
                             "terminal trên máy chạy Javis, gõ `agy` rồi làm theo hướng dẫn."}
        return {"ok": False, "error": "Antigravity CLI không trả lời kịp."}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    out = (r.stdout or "").strip()
    if r.returncode != 0:
        loi = (r.stderr or out or "").strip()
        if _la_loi_chua_dang_nhap(loi):
            return {"ok": False, "error": "Chưa đăng nhập. Gõ `agy` một lần trên máy chạy Javis."}
        return {"ok": False, "error": loi[:400] or f"Thoát mã {r.returncode}"}
    if not out:
        return {"ok": False,
                "error": "CLI chạy xong nhưng không in ra gì. Hay gặp khi chạy nền / mạch "
                         f"chat dài. Thử `agy` trong terminal; nếu vẫn trống thì nâng cấp: "
                         f"{lenh_cai()}"}
    try:
        d = json.loads(out)
    except json.JSONDecodeError:
        return {"ok": True, "reply": out[:200]}
    if isinstance(d, dict) and d.get("error"):
        e = d["error"]
        return {"ok": False,
                "error": str(e.get("message") if isinstance(e, dict) else e)[:400]}
    tra = ""
    if isinstance(d, dict):
        for k in ("response", "result", "content", "text", "output"):
            if isinstance(d.get(k), str):
                tra = d[k]
                break
    return {"ok": True, "reply": (tra or out)[:200]}
