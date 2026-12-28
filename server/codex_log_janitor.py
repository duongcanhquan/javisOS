"""Dọn nhật ký phiên Codex cũ (upstream 0.736.0 + trần 1 GB của 0.760.0).

Vì sao
------
Codex CLI ghi một file `rollout-*.jsonl` cho mỗi phiên dưới `<CODEX_HOME>/sessions/YYYY/MM/DD/` (và
`archived_sessions/`) và không bao giờ xoá. Mỗi file chứa mọi tin nhắn, mọi lệnh model chạy kèm output
đầy đủ, reasoning và token của từng lượt. Javis làm chúng lớn nhanh: `codex exec` không nhận system
prompt nên Javis đặt cả prompt ở đầu mỗi lượt, và mỗi việc nền trên Codex (loop, nhắc lịch, Kanban)
là một file riêng. VPS có thể lên hàng chục GB theo cách này.

Luật
----
Mỗi ngày một lần, cho thư mục Codex của mọi tài khoản ChatGPT (tài khoản 1 và các tài khoản thêm):

- **Tuổi:** log không được ghi thêm `JAVIS_CODEX_LOG_DAYS` ngày (mặc định 7) thì xoá. Chat resume phiên
  Codex ghi tiếp vào cùng file nên chat đang dùng giữ log; chat bỏ lâu hơn thì lượt sau Javis mở phiên
  mới và nạp lại từ lịch sử của mình (main.py: nhánh `resume_failed`).
- **Dung lượng:** mỗi tài khoản giữ dưới `JAVIS_CODEX_LOG_MAX_GB` (mặc định 1), xoá cái cũ nhất trước.
- **Không bao giờ:** log ghi trong giờ qua (phiên có thể đang chạy), thứ không phải file `rollout-*`
  thường trong `sessions/` hoặc `archived_sessions/` (config, đăng nhập, database của Codex), symlink.

main làm mới thống kê token (usage_index) ngay trước mỗi lượt vì nó đọc từ các file này; dòng đã index
vẫn còn khi file đi.

`JAVIS_CODEX_LOG_CLEANUP=0` tắt hẳn; `JAVIS_CODEX_LOG_DAYS=0` hoặc `JAVIS_CODEX_LOG_MAX_GB=0` tắt một luật.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from config import STATE_DIR

REPORT_PATH = STATE_DIR / "codex_log_janitor.json"

DEFAULT_DAYS = 7.0
DEFAULT_MAX_GB = 1.0
MIN_AGE_SECONDS = 3600
INTERVAL_SECONDS = 24 * 3600
LOG_DIRS = ("sessions", "archived_sessions")
LOG_PREFIX = "rollout-"


def enabled() -> bool:
    return str(os.environ.get("JAVIS_CODEX_LOG_CLEANUP", "")).strip().lower() not in ("0", "false", "off", "no")


def _env_float(name: str, default: float) -> float:
    try:
        v = float(str(os.environ.get(name, "")).strip() or default)
    except ValueError:
        return default
    return v if v >= 0 else default


def keep_days() -> float:
    return _env_float("JAVIS_CODEX_LOG_DAYS", DEFAULT_DAYS)


def max_bytes() -> int:
    return int(_env_float("JAVIS_CODEX_LOG_MAX_GB", DEFAULT_MAX_GB) * 1e9)


def codex_homes() -> List[Path]:
    """Thư mục Codex của mọi tài khoản ChatGPT trên máy: tài khoản 1, rồi từng tài khoản thêm."""
    homes: List[Path] = []
    try:
        import plan_accounts
        homes.append(Path(plan_accounts.default_home("openai-oauth")))
        root = plan_accounts.root()
        if root.is_dir():
            homes += sorted(p / "codex" for p in root.iterdir() if (p / "codex").is_dir())
    except Exception as e:  # noqa: BLE001 - lùi về mặc định của CLI
        print(f"[codex logs] accounts: {type(e).__name__}: {e}", file=sys.stderr)
        env = (os.environ.get("CODEX_HOME") or "").strip()
        homes.append(Path(env).expanduser() if env else Path.home() / ".codex")
    out, seen = [], set()
    for h in homes:
        key = _real(h)
        if key not in seen:
            seen.add(key)
            out.append(h)
    return out


def _real(path: Any) -> str:
    try:
        return str(Path(path).resolve())
    except OSError:
        return str(path)


def _logs(home: Path) -> List[Dict[str, Any]]:
    """Mọi log phiên Codex dưới `home`, ghi cũ nhất trước: {path, bytes, mtime, identity}."""
    out = []
    for sub in LOG_DIRS:
        base = home / sub
        if not base.is_dir() or base.is_symlink():
            continue
        for root, _dirs, files in os.walk(str(base), followlinks=False):
            for name in files:
                if not name.startswith(LOG_PREFIX):
                    continue
                p = os.path.join(root, name)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                out.append({"path": p, "bytes": int(st.st_size), "mtime": float(st.st_mtime),
                            "identity": (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)})
    out.sort(key=lambda r: r["mtime"])
    return out


def _prune_empty_dirs(home: Path) -> None:
    """Xoá thư mục ngày/tháng/năm đã rỗng sau khi dọn (không bao giờ xoá chính `sessions/`)."""
    for sub in LOG_DIRS:
        base = home / sub
        if not base.is_dir() or base.is_symlink():
            continue
        for root, _dirs, _files in os.walk(str(base), topdown=False, followlinks=False):
            if Path(root) == base:
                continue
            try:
                os.rmdir(root)       # chỉ thành công khi rỗng
            except OSError:
                pass


def plan(home: Path, *, now: float, days: float, cap: int) -> Dict[str, Any]:
    """Một thư mục sẽ mất gì: log quá tuổi, rồi log cũ nhất cho tới khi phần còn lại vừa trần."""
    logs = _logs(home)
    total = sum(r["bytes"] for r in logs)
    doomed: List[Dict[str, Any]] = []
    left = total
    for r in logs:
        age = now - r["mtime"]
        if age < MIN_AGE_SECONDS:
            break             # đã sắp theo tuổi: phía sau còn trẻ hơn
        old = days > 0 and age >= days * 86400
        over = cap > 0 and left > cap
        if not (old or over):
            break
        doomed.append({**r, "why": "age" if old else "size"})
        left -= r["bytes"]
    return {"home": str(home), "files": len(logs), "bytes": total, "doomed": doomed, "bytes_after": left}


def sweep(*, now: Optional[float] = None, dry_run: bool = False, homes: Optional[Iterable[Path]] = None,
          days: Optional[float] = None, cap: Optional[int] = None) -> Dict[str, Any]:
    """Một lượt qua mọi thư mục Codex. Trả (và lưu, khi có xoá) báo cáo."""
    now = time.time() if now is None else now
    days = keep_days() if days is None else days
    cap = max_bytes() if cap is None else cap
    folders = []
    freed = removed = 0
    for home in (list(homes) if homes is not None else codex_homes()):
        p = plan(Path(home), now=now, days=days, cap=cap)
        gone = 0
        counts = {"age": 0, "size": 0}
        for r in p["doomed"]:
            if dry_run:
                gone += r["bytes"]
                counts[r["why"]] += 1
                continue
            try:
                st = os.lstat(r["path"])
                # File đổi giữa lúc lập kế hoạch và lúc xoá (Codex vừa ghi tiếp) thì để yên.
                if (not stat.S_ISREG(st.st_mode)
                        or (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size) != r["identity"]):
                    continue
                os.remove(r["path"])
                gone += r["bytes"]
                removed += 1
                counts[r["why"]] += 1
            except OSError as e:
                print(f"[codex logs] {r['path']}: {e}", file=sys.stderr)
        if p["doomed"] and not dry_run:
            _prune_empty_dirs(Path(home))
        freed += gone
        folders.append({"home": p["home"], "files": p["files"], "bytes": p["bytes"],
                        "removed": sum(counts.values()), "freed": gone,
                        "by_age": counts["age"], "by_size": counts["size"]})
    report = {"at": now, "dry_run": dry_run, "keep_days": days, "max_bytes": cap, "freed": freed,
              "removed": removed if not dry_run else sum(f["removed"] for f in folders), "folders": folders}
    if removed and not dry_run:
        _save(report)
        print(f"[codex logs] removed {removed} session log(s), freed {human(freed)}", file=sys.stderr)
    return report


def _save(report: Dict[str, Any]) -> None:
    try:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = REPORT_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(REPORT_PATH)
    except OSError as e:
        print(f"[codex logs] report not saved: {e}", file=sys.stderr)


def human(n: int) -> str:
    n = float(max(0, int(n or 0)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
