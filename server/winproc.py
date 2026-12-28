"""Chạy lệnh con trên Windows mà KHÔNG bật cửa sổ console đen.

Vì sao cần một module riêng cho đúng một cái cờ
-----------------------------------------------
Javis trên Windows khởi động qua `start-javis.vbs`, tức tiến trình server chạy **không có
console**. Trong Windows, một tiến trình không console mà sinh ra chương trình dạng console
(git, curl, node, python...) thì hệ điều hành TỰ CẤP cho đứa con một cửa sổ console mới. Người
dùng thấy đúng một cái nháy đen giữa màn hình rồi tắt - chủ repo báo 2026-08-13: "thi thoảng
chuyển tab nó lại nháy đen màn hình terminal xong tắt luôn".

Nó không làm hỏng gì, nhưng nó cướp tiêu điểm bàn phím và trông như phần mềm bị lỗi. Chữa bằng
đúng một cờ: `CREATE_NO_WINDOW`.

Cờ này CHỈ có trên Windows, nên mọi nơi đều phải viết `getattr(subprocess, ...)` hoặc `if
os.name == "nt"`. Trước khi có file này, mỗi module tự viết lại một kiểu và đã sai theo hai
cách khác nhau:

- quên hẳn (curl của Substack, git của luồng cập nhật, script của nhắc hẹn);
- viết đúng hình thức nhưng lấy nhầm chỗ: `getattr(asyncio.subprocess, "CREATE_NO_WINDOW", 0)`
  trong plugin `zalo-image`. Module `asyncio.subprocess` KHÔNG hề export cờ đó, nên biểu thức
  luôn trả 0 và lời gọi trông như đã được bảo vệ trong khi không có gì cả. Đây đúng kiểu lỗi
  chỉ lộ ra trên máy người dùng.

Nên gom về một chỗ, và có canary (`tests/python/test_windows_no_console.py`) canh rằng KHÔNG
lời gọi subprocess nào trong repo quên cờ này.
"""
from __future__ import annotations

import os
import subprocess

# 0 trên mọi hệ khác Windows, nên truyền vô điều kiện là an toàn.
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Cửa sổ console MỚI, tách hẳn khỏi tiến trình cha. Dùng cho việc CỐ Ý mở terminal cho người
# dùng nhìn (đăng nhập MCP) hoặc cho tiến trình sống lâu hơn server (trình cập nhật).
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def no_window() -> int:
    """Cờ `creationflags` để lệnh con chạy câm trên Windows, 0 ở nơi khác."""
    return CREATE_NO_WINDOW if os.name == "nt" else 0


def kwargs_no_window() -> dict:
    """Dạng `**kwargs` cho `asyncio.create_subprocess_exec` (nó chuyển tiếp xuống subprocess).

    Trả dict RỖNG ngoài Windows: truyền `creationflags=0` vào asyncio trên POSIX là hợp lệ,
    nhưng để rỗng thì đọc log lỗi đỡ phải hỏi "cờ này ở đâu ra".
    """
    return {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}


def kill_tree(pid: int) -> bool:
    """Giết CẢ CÂY tiến trình mang gốc `pid`, không riêng cái launcher.

    Vì sao là hàm dùng chung chứ không phải method: có ít nhất hai chỗ spawn tiến trình con
    sống lâu và cả hai đều phải quét cây, nhưng chúng cầm hai LOẠI đối tượng khác nhau -
    `mcp_client.McpStdioSession` giữ một asyncio subprocess, còn `zalo_login` giữ một
    `subprocess.Popen`. Điểm chung duy nhất là con số pid, nên hàm nhận đúng con số đó.

    Vụ đã cắn (2026-08-15): npx trên Windows chạy qua `cmd.exe /c`, giết launcher thì tiến
    trình node cháu vẫn sống và vẫn giữ khoá trên thư mục home cô lập. Trên POSIX cũng vậy
    khi launcher chết trước mà nhóm vẫn còn thành viên.

    Trả True khi đã quét được cả nhóm; False thì người gọi tự `kill()` cái launcher như cũ.
    Hai chốt an toàn: không bao giờ đụng nhóm của chính server, và pid không phải leader
    (bản cũ chưa đặt session riêng) thì nhóm mang số đó không tồn tại nên rơi về False.
    """
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           capture_output=True, timeout=10, creationflags=no_window())
            return True
        except Exception:
            return False
    try:
        import signal
        if pid != os.getpgid(0):
            os.killpg(pid, signal.SIGKILL)
            return True
    except ProcessLookupError:
        pass   # cả nhóm đã chết sạch, hoặc child không phải leader
    except Exception:
        pass
    return False


_WHICH_CACHE: dict = {}
_WHICH_HIT_TTL = 300.0
_WHICH_MISS_TTL = 30.0


def which_cached(name: str):
    """`shutil.which(name)`, nhớ 5 phút (không thấy thì nhớ 30 giây).

    Cho code async cần đường dẫn một công cụ (curl, ffmpeg, trình chạy script): một lần `which`
    stat mọi thư mục PATH nhân mọi đuôi PATHEXT, và trên máy đang nghẽn bộ nhớ nó từng chẹn event
    loop hơn một phút (2026-12-06). File mất thì đường đã nhớ bị bỏ."""
    import shutil
    import time
    now = time.monotonic()
    key = (name, os.environ.get("PATH", ""))
    hit = _WHICH_CACHE.get(key)
    if hit is not None:
        ts, path = hit
        if path is None and now - ts < _WHICH_MISS_TTL:
            return None
        if path is not None and now - ts < _WHICH_HIT_TTL and os.path.isfile(path):
            return path
    path = shutil.which(name)
    _WHICH_CACHE[key] = (now, path)
    return path


def run_capture(args, timeout: float, grace: float = 5.0):
    """Chạy một lệnh dò ngắn (`cli --help`, `cli --version`), trả (returncode, stdout + stderr).

    `subprocess.run` có timeout vẫn không chặn được thời gian chờ trên Windows: hết giờ nó chỉ giết
    launcher rồi chờ luồng đọc pipe, mà tiến trình cháu thừa kế pipe (`claude.cmd` của npm chạy node
    dưới cmd.exe) vẫn giữ chúng mở - 2026-12-06 biến timeout 20s thành 61s đứng hình. Ở đây hết giờ
    là giết CẢ CÂY (`kill_tree`), rồi chờ pipe tối đa `grace` giây. Hết giờ thì returncode là None.
    Ném OSError khi binary không chạy được, như `subprocess.run`."""
    kw = {} if os.name == "nt" else {"start_new_session": True}   # nhóm riêng để kill_tree với tới
    p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", creationflags=no_window(), **kw)
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, (out or "") + (err or "")
    except subprocess.TimeoutExpired:
        if not kill_tree(p.pid):
            try:
                p.kill()
            except Exception:
                pass
        try:
            out, err = p.communicate(timeout=grace)
        except Exception:
            out, err = "", ""   # vẫn có kẻ giữ pipe: bỏ, không chờ thêm
        return None, (out or "") + (err or "")
