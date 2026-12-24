"""Tạo/bật/tắt container Javis con qua Docker socket. Không đụng volume javis_javis-*."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import org_coord as oc
import org_policy as op
import org_tenants as ot

_MEM = 1024 * 1024 * 1024
_NANO_CPUS = 750_000_000
_PIDS = 256
_LOCK = threading.Lock()
_WAKE_TS: dict[str, float] = {}
# Cache trạng thái container ngắn hạn: list tenants + tick_coord trước đây mỗi tên = 1 inspect
# (N Docker round-trip trên event loop). TTL 2.5s gom các lần gọi sát nhau thành 1 list.
_STATUS_TTL = 2.5
_STATUS_CACHE: dict[str, Any] = {"at": 0.0, "by_name": {}}
_MEM_TTL = 12.0
_MEM_CACHE: dict[str, Any] = {"at": 0.0, "by_name": {}}
# Đọc org-last-active bằng docker exec ~0.25s/máy; cache ngắn để GET /org/tenants
# (sau Lưu/bật-tắt) không đợi N lần exec nối tiếp.
_LAST_ACTIVE_TTL = 20.0
_LAST_ACTIVE_CACHE: dict[str, tuple[float, int]] = {}


def _docker_api(method: str, path: str, json_body: Any = None, timeout: float = 60.0):
    import httpx

    sock = "/var/run/docker.sock"
    if not Path(sock).exists():
        alt = "/run/docker.sock"
        if Path(alt).exists():
            sock = alt
        else:
            raise RuntimeError("Máy này không gắn Docker socket.")
    transport = httpx.HTTPTransport(uds=sock)
    with httpx.Client(transport=transport, base_url="http://localhost", timeout=timeout) as client:
        return client.request(method, path, json=json_body)


def docker_status() -> tuple[bool, str]:
    sock = Path("/var/run/docker.sock")
    if not sock.exists() and not Path("/run/docker.sock").exists():
        return False, "Javis gốc chưa gắn Docker socket, không tạo được bản mới."
    try:
        r = _docker_api("GET", "/_ping", timeout=5.0)
        if r.status_code == 200:
            return True, ""
        return False, f"Docker không trả lời (HTTP {r.status_code})."
    except PermissionError:
        return False, "Javis gốc chưa có quyền Docker. Cần DOCKER_GID đúng trên máy chủ."
    except Exception as e:
        msg = str(e).lower()
        if "permission" in msg or "13" in msg or "denied" in msg:
            return False, "Javis gốc chưa có quyền Docker. Cần DOCKER_GID đúng trên máy chủ."
        return False, "Javis gốc chưa gọi được Docker, không tạo được bản mới."


def docker_available() -> bool:
    ok, _ = docker_status()
    return ok


def memory_should_raise(current: int, target: int = _MEM) -> bool:
    """Trần đang thấp hơn sàn máy người (hoặc chưa đặt) thì cần nâng.

    Trần đã nới (cao hơn sàn) thì giữ. Nhịp nới/hạ xử lý riêng, không kéo về 1024 ở đây.
    """
    try:
        cur = int(current or 0)
    except (TypeError, ValueError):
        cur = 0
    return cur < int(target)


_MEM_DONE: set[str] = set()
_MEM_BAO: set[str] = set()


def ensure_people_memory() -> int:
    """Nâng trần RAM mọi máy người lên sàn 1024 MB. Không đụng manager, quan, proxy, park.

    Máy đang được nới trên 1024 MB thì bỏ qua. balance_people_memory hạ khi hết việc.
    """
    if not docker_available():
        return 0
    raised = 0
    try:
        r = _docker_api("GET", "/containers/json?all=true", timeout=15.0)
    except Exception as e:
        print(f"[org ram] list: {e}", flush=True)
        return 0
    if r.status_code != 200:
        return 0
    for item in (r.json() or []):
        if not isinstance(item, dict):
            continue
        name = ""
        for raw in item.get("Names") or []:
            n = str(raw or "").strip().lstrip("/")
            if n.startswith("javis-"):
                name = n
                break
        if not name or name in _MEM_DONE:
            continue
        slug = name[len("javis-"):].strip().lower()
        if (not slug or slug in ("manager", "proxy", "park")
                or slug in ot.PROTECTED_SLUGS or ot.validate_slug(slug)):
            _MEM_DONE.add(name)
            continue
        cid = str(item.get("Id") or name)
        try:
            ins = _docker_api("GET", f"/containers/{quote(cid)}/json", timeout=15.0)
        except Exception as e:
            print(f"[org ram] {name}: {e}", flush=True)
            continue
        if ins.status_code != 200:
            continue
        try:
            body = ins.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            body = {}
        hc = body.get("HostConfig") if isinstance(body.get("HostConfig"), dict) else {}
        mem = int(hc.get("Memory") or 0)
        if not memory_should_raise(mem):
            _MEM_DONE.add(name)
            continue
        try:
            upd = _docker_api(
                "POST", f"/containers/{quote(cid)}/update",
                json_body={"Memory": _MEM, "MemorySwap": _MEM}, timeout=30.0,
            )
        except Exception as e:
            if name not in _MEM_BAO:
                print(f"[org ram] {name}: {e}", flush=True)
                _MEM_BAO.add(name)
            continue
        if upd.status_code in (200, 204):
            _MEM_DONE.add(name)
            raised += 1
            print(f"[org ram] {name} trần {mem // (1024 * 1024)} -> 1024 MB", flush=True)
        elif name not in _MEM_BAO:
            print(f"[org ram] {name} HTTP {upd.status_code} {(upd.text or '')[:180]}", flush=True)
            _MEM_BAO.add(name)
    return raised


def heal_ledger() -> int:
    """Người còn container hoặc volume mà mất khỏi sổ thì thêm lại. Không xóa ai."""
    if not docker_available():
        return 0
    names: list[str] = []
    vols: list[str] = []
    try:
        r = _docker_api("GET", "/containers/json?all=true", timeout=15.0)
        if r.status_code == 200:
            for item in (r.json() or []):
                if not isinstance(item, dict):
                    continue
                for n in item.get("Names") or []:
                    names.append(str(n or ""))
    except Exception as e:
        print(f"[org heal] containers: {e}", flush=True)
    try:
        r = _docker_api("GET", "/volumes", timeout=20.0)
        if r.status_code == 200:
            body = r.json() or {}
            for v in body.get("Volumes") or []:
                if isinstance(v, dict):
                    vols.append(str(v.get("Name") or ""))
    except Exception as e:
        print(f"[org heal] volumes: {e}", flush=True)
    try:
        return ot.adopt_missing(ot.slugs_from_infra(names, vols))
    except Exception as e:
        print(f"[org heal] sổ: {e}", flush=True)
        return 0


def invalidate_status_cache(*names: str) -> None:
    """Gọi sau start/stop/remove để lần list kế không ăn trạng thái cũ."""
    if not names:
        _STATUS_CACHE["at"] = 0.0
        _STATUS_CACHE["by_name"] = {}
        return
    by = _STATUS_CACHE.get("by_name") or {}
    for n in names:
        by.pop(str(n or ""), None)


def _status_from_inspect(data: dict) -> str:
    if not data:
        return "missing"
    st = ((data.get("State") or {}) if isinstance(data.get("State"), dict) else {})
    if st.get("Running"):
        return "running"
    if st.get("Paused"):
        return "paused"
    return "stopped"


def containers_status_map(names: list[str] | None = None, force: bool = False) -> dict[str, str]:
    """Map tên container → running|paused|stopped|missing bằng MỘT lần list Docker.

    `names=None` trả toàn bộ đang biết trong cache/list. Tên không thấy trong list = missing.
    """
    now = time.time()
    cached = _STATUS_CACHE.get("by_name") or {}
    if (not force and now - float(_STATUS_CACHE.get("at") or 0) < _STATUS_TTL
            and cached):
        if names is None:
            return dict(cached)
        return {n: cached.get(n, "missing") for n in names}

    by: dict[str, str] = {}
    try:
        r = _docker_api("GET", "/containers/json?all=true", timeout=15.0)
        if r.status_code == 200:
            for item in (r.json() or []):
                if not isinstance(item, dict):
                    continue
                state = str(item.get("State") or "").lower()
                if state == "running":
                    status = "running"
                elif state == "paused":
                    status = "paused"
                else:
                    status = "stopped"
                for nm in item.get("Names") or []:
                    nm = str(nm or "").lstrip("/")
                    if nm:
                        by[nm] = status
    except Exception:
        # List hỏng: giữ cache cũ nếu còn, không xoá trắng (tránh báo missing hàng loạt).
        if cached:
            by = dict(cached)
    _STATUS_CACHE["at"] = now
    _STATUS_CACHE["by_name"] = by
    if names is None:
        return dict(by)
    return {n: by.get(n, "missing") for n in names}


def inspect_name(name: str) -> dict[str, Any]:
    try:
        r = _docker_api("GET", f"/containers/{quote(name)}/json", timeout=20.0)
        if r.status_code != 200:
            return {}
        data = r.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def container_status(name: str) -> str:
    nm = str(name or "")
    if not nm:
        return "missing"
    now = time.time()
    cached = _STATUS_CACHE.get("by_name") or {}
    if now - float(_STATUS_CACHE.get("at") or 0) < _STATUS_TTL and nm in cached:
        return cached[nm]
    data = inspect_name(nm)
    st = _status_from_inspect(data)
    cached[nm] = st
    _STATUS_CACHE["by_name"] = cached
    if not _STATUS_CACHE.get("at"):
        _STATUS_CACHE["at"] = now
    return st


def _self_inspect() -> dict[str, Any]:
    me = (os.getenv("JAVIS_NAME") or "").strip() or "javis-manager"
    return inspect_name(me)


def _self_image() -> str:
    data = _self_inspect()
    img = ((data.get("Config") or {}) if isinstance(data.get("Config"), dict) else {}).get("Image")
    if isinstance(img, str) and img.strip():
        return img.strip()
    env = (os.getenv("JAVIS_IMAGE") or "").strip()
    return env or "ghcr.io/duongcanhquan/javisos:latest"


def _ensure_volume(name: str) -> None:
    if name in ot.PROTECTED_VOLUMES:
        raise RuntimeError(f"Cấm tạo/xóa volume {name}")
    r = _docker_api("POST", "/volumes/create", json_body={"Name": name}, timeout=30.0)
    if r.status_code not in (201, 200, 409):
        raise RuntimeError(f"volume {name}: HTTP {r.status_code} {(r.text or '')[:200]}")


def _exec(cname: str, cmd: list[str], extra_env: list[str] | None = None, timeout: float = 45.0,
         user: str | None = None, exit_box: list | None = None) -> str:
    body = {
        "AttachStdout": True,
        "AttachStderr": True,
        "Tty": True,
        "Cmd": cmd,
    }
    if user:
        body["User"] = user
    if extra_env:
        body["Env"] = list(extra_env)
    cr = _docker_api("POST", f"/containers/{quote(cname)}/exec", json_body=body, timeout=20.0)
    if cr.status_code not in (200, 201):
        raise RuntimeError(f"exec create HTTP {cr.status_code}: {(cr.text or '')[:200]}")
    eid = ((cr.json() or {}).get("Id") or "").strip()
    if not eid:
        raise RuntimeError("exec không có id")
    st = _docker_api(
        "POST",
        f"/exec/{quote(eid)}/start",
        json_body={"Detach": False, "Tty": True},
        timeout=timeout,
    )
    if st.status_code not in (200, 201, 204):
        raise RuntimeError(f"exec start HTTP {st.status_code}: {(st.text or '')[:200]}")
    if exit_box is not None:
        code = 0
        try:
            info = _docker_api("GET", f"/exec/{quote(eid)}/json", timeout=10.0)
            if info.status_code == 200:
                code = int((info.json() or {}).get("ExitCode") or 0)
        except Exception:
            code = 1
        exit_box[:] = [code]
    return (st.text or "")[-2000:]


def _health_inside(cname: str) -> bool:
    """Gọi /health từ bên trong máy con (127.0.0.1), không cần DNS giữa các container."""
    code = (
        "import os,sys,urllib.request\n"
        "u='http://127.0.0.1:'+os.getenv('JAVIS_PORT','7777')+'/health'\n"
        "sys.exit(0 if urllib.request.urlopen(u,timeout=4).status==200 else 1)\n"
    )
    body = {
        "AttachStdout": True,
        "AttachStderr": True,
        "Tty": False,
        "Cmd": ["python", "-c", code],
    }
    try:
        cr = _docker_api("POST", f"/containers/{quote(cname)}/exec", json_body=body, timeout=20.0)
        if cr.status_code not in (200, 201):
            return False
        eid = ((cr.json() or {}).get("Id") or "").strip()
        if not eid:
            return False
        _docker_api(
            "POST",
            f"/exec/{quote(eid)}/start",
            json_body={"Detach": False, "Tty": False},
            timeout=15.0,
        )
        inf = _docker_api("GET", f"/exec/{quote(eid)}/json", timeout=10.0)
        return int(((inf.json() or {}).get("ExitCode")) or 1) == 0
    except Exception:
        return False


def wait_health(cname: str, tries: int = 40) -> None:
    import time

    last = ""
    for _ in range(max(3, tries)):
        data = inspect_name(cname)
        if not data:
            last = "không thấy máy"
        else:
            st = data.get("State") if isinstance(data.get("State"), dict) else {}
            if not st.get("Running"):
                last = "máy chưa chạy"
            elif _health_inside(cname):
                return
            else:
                health = st.get("Health") if isinstance(st.get("Health"), dict) else {}
                last = str(health.get("Status") or "chưa trả lời /health")
        time.sleep(2)
    raise RuntimeError(f"Javis con chưa sẵn sàng ({last}).")


def ensure_running_for_exec(cname: str, slug: str | None = None) -> None:
    """docker exec chỉ chạy khi container đang up. Máy nghỉ (reclaim RAM) → bật tạm rồi mới exec."""
    nm = str(cname or "").strip()
    if not nm:
        raise RuntimeError("Thiếu tên máy Docker.")
    st = container_status(nm)
    if st == "running":
        return
    if st == "missing":
        raise RuntimeError("Chưa có máy Docker của người này.")
    # stopped / paused / …
    if slug:
        start(str(slug), wait_ready=False)
    else:
        r = _docker_api("POST", f"/containers/{quote(nm)}/start", timeout=60.0)
        if r.status_code not in (204, 200, 304):
            raise RuntimeError(
                f"Không bật được máy để ghi mật khẩu (HTTP {r.status_code})."
            )
        invalidate_status_cache(nm)
    for _ in range(20):
        if container_status(nm) == "running":
            time.sleep(0.4)
            return
        time.sleep(0.35)
    raise RuntimeError("Máy chưa bật xong. Bấm Bật máy rồi thử đổi mật khẩu lại.")


def set_admin(cname: str, username: str, password: str, *, slug: str | None = None) -> None:
    ensure_running_for_exec(cname, slug=slug)
    code = (
        "import os,sys\n"
        "sys.path.insert(0,'/app/server')\n"
        "import config as c\n"
        "user=(os.environ.get('ORG_USER') or 'admin').strip() or 'admin'\n"
        "pw=os.environ.get('ORG_PW') or ''\n"
        "if len(pw)<10: raise SystemExit('pw')\n"
        "cfg=c.read_settings()\n"
        "h,s=c.hash_password(pw)\n"
        "a=dict(cfg.get('auth') or {})\n"
        "a['username']=user; a['password_hash']=h; a['salt']=s\n"
        "cfg['auth']=a; c.write_settings(cfg)\n"
        # Đổi MK từ Tổ chức = hạ mọi phiên cũ (tránh cookie còn sống với MK đã đổi).
        "c.clear_sessions()\n"
        "print('OK')\n"
    )
    try:
        out = _exec(
            cname,
            ["python", "-c", code],
            extra_env=[f"ORG_USER={username}", f"ORG_PW={password}"],
        )
    except Exception as e:
        msg = str(e)
        low = msg.lower()
        if "not running" in low or "is not running" in low or "409" in low:
            raise RuntimeError(
                "Máy đang tắt hoặc chưa sẵn sàng. Bấm Bật máy rồi thử lại."
            ) from e
        raise RuntimeError(f"Không ghi được mật khẩu lên máy: {msg[:200]}") from e
    if "OK" not in out:
        raise RuntimeError("Không đặt được mật khẩu trên Javis con.")


def tat_2fa(cname: str) -> None:
    """Tắt mã Authenticator trên một máy người. Mật khẩu đăng nhập giữ nguyên."""
    code = (
        "import sys\n"
        "sys.path.insert(0,'/app/server')\n"
        "import config as c\n"
        "c.totp_tat()\n"
        "print('OK')\n"
    )
    out = _exec(cname, ["python", "-c", code])
    if "OK" not in out:
        raise RuntimeError("Không tắt được mã 2 lớp trên máy này.")


def disk_usage_bytes(cname: str) -> int:
    out = _exec(cname, ["python", "-c",
                        "import os\n"
                        "n=0\n"
                        "for root in ('/data','/brains'):\n"
                        "  for dp, dns, fns in os.walk(root):\n"
                        "    dns[:]=[d for d in dns if d not in ('.git','__pycache__')]\n"
                        "    for fn in fns:\n"
                        "      try: n+=os.path.getsize(os.path.join(dp,fn))\n"
                        "      except OSError: pass\n"
                        "print(n)\n"])
    for line in reversed((out or "").splitlines()):
        line = line.strip()
        if line.isdigit():
            return int(line)
    return 0


# Phần chạy trên máy chủ, không nằm trong image. Trước đây deploy chỉ chép vào máy cá nhân
# (javis-quan). Máy người bị gắn lại từ image nên mất file. Javis gốc gắn cùng bộ, chỉ đọc,
# để mọi tenant chạy họp, sơ đồ và font như bản quan.
MOONSHINE_HOST = (os.getenv("JAVIS_MOONSHINE_DIR") or "/root/javis-data/moonshine-models").strip() or "/root/javis-data/moonshine-models"
MOONSHINE_DEST = "/app/dashboard/vendor/moonshine-models"
MOONSHINE_MARK = MOONSHINE_DEST + "/vi/decoder_model_merged.ort"
_SHARE_OK: set[str] = set()
_SHARE_NEXT = 0
_SHARE_COPYING = False
_SHARE_LOCK = threading.Lock()
_SHARE_COOL: dict[str, float] = {}


def dashboard_vendor_host() -> str:
    raw = (os.getenv("JAVIS_DASHBOARD_VENDOR_DIR") or "/root/javis-data/dashboard-vendor").strip()
    return raw or "/root/javis-data/dashboard-vendor"


def shared_runtime_specs() -> list[dict[str, str]]:
    """Những thư mục máy quan đang có để trang chạy tốt. Tenant phải có đúng các đường này."""
    vendor = dashboard_vendor_host()
    return [
        {
            "id": "moonshine",
            "host": MOONSHINE_HOST,
            "dest": MOONSHINE_DEST,
            "mark": MOONSHINE_MARK,
        },
        {
            "id": "mermaid",
            "host": vendor + "/mermaid",
            "dest": "/app/dashboard/vendor/mermaid",
            "mark": "/app/dashboard/vendor/mermaid/mermaid.min.js",
        },
        {
            "id": "turndown",
            "host": vendor + "/turndown",
            "dest": "/app/dashboard/vendor/turndown",
            "mark": "/app/dashboard/vendor/turndown/turndown.js",
        },
        {
            "id": "fonts",
            "host": vendor + "/fonts",
            "dest": "/app/dashboard/vendor/fonts",
            "mark": "/app/dashboard/vendor/fonts/montserrat.css",
        },
    ]


def moonshine_bind() -> str:
    """Thư mục model trên máy chủ, chỉ đọc, mọi tenant dùng chung."""
    return f"{MOONSHINE_HOST}:{MOONSHINE_DEST}:ro"


def _bind_dest(bind: str) -> str:
    parts = str(bind or "").split(":")
    if len(parts) >= 3:
        return parts[-2]
    if len(parts) == 2:
        return parts[-1]
    return ""


def attach_moonshine_bind(binds: list) -> list:
    out = [b for b in binds if _bind_dest(str(b)) != MOONSHINE_DEST]
    out.append(moonshine_bind())
    return out


def attach_shared_runtime_binds(binds: list) -> list:
    dests = {s["dest"] for s in shared_runtime_specs()}
    out = [b for b in binds if _bind_dest(str(b)) not in dests]
    for spec in shared_runtime_specs():
        out.append(f"{spec['host']}:{spec['dest']}:ro")
    return out


def _person_slug(name: str) -> str:
    if not str(name or "").startswith("javis-"):
        return ""
    slug = str(name)[len("javis-"):].strip().lower()
    if (not slug or slug in ("manager", "proxy", "park")
            or slug in ot.PROTECTED_SLUGS or ot.validate_slug(slug)):
        return ""
    return slug


def _dest_mounted(cname: str, dest: str) -> bool:
    data = inspect_name(cname)
    for m in data.get("Mounts") or []:
        if isinstance(m, dict) and str(m.get("Destination") or "") == dest:
            return True
    return False


def moonshine_mounted(cname: str) -> bool:
    return _dest_mounted(cname, MOONSHINE_DEST)


def _mark_present(cname: str, mark: str) -> bool:
    box: list = []
    try:
        _exec(cname, ["test", "-s", mark], user="0", exit_box=box, timeout=20.0)
    except Exception:
        return False
    return bool(box) and int(box[0]) == 0


def moonshine_present(cname: str) -> bool:
    return _mark_present(cname, MOONSHINE_MARK)


def _running_person_names() -> list[str]:
    try:
        r = _docker_api("GET", "/containers/json", timeout=15.0)
    except Exception:
        return []
    if r.status_code != 200:
        return []
    out: list[str] = []
    for item in (r.json() or []):
        if not isinstance(item, dict):
            continue
        name = ""
        for raw in item.get("Names") or []:
            n = str(raw or "").strip().lstrip("/")
            if _person_slug(n):
                name = n
                break
        if name:
            out.append(name)
    return out


def _runtime_donor(dst: str, mark: str, asset_id: str) -> str:
    for name in ("javis-quan", "javis"):
        if name == dst:
            continue
        if _mark_present(name, mark):
            return name
    prefix = "|" + asset_id
    for key in _SHARE_OK:
        if not key.endswith(prefix):
            continue
        name = key.split("|", 1)[0]
        if name != dst and _mark_present(name, mark):
            return name
    return ""


def _stream_tree(src: str, src_path: str, dst: str, parent: str) -> bool:
    """Chép một thư mục từ container nguồn sang máy thiếu, qua Docker archive."""
    import tempfile

    import httpx

    sock = "/var/run/docker.sock"
    if not Path(sock).exists():
        sock = "/run/docker.sock"
    transport = httpx.HTTPTransport(uds=sock)
    tmp = ""
    try:
        with httpx.Client(transport=transport, base_url="http://localhost", timeout=600.0) as client:
            with client.stream(
                "GET",
                f"/containers/{quote(src)}/archive",
                params={"path": src_path},
            ) as resp:
                if resp.status_code != 200:
                    return False
                fd, tmp = tempfile.mkstemp(prefix="javis-share-", suffix=".tar")
                with os.fdopen(fd, "wb") as out:
                    for chunk in resp.iter_bytes(1024 * 1024):
                        if chunk:
                            out.write(chunk)

            def _chunks():
                with open(tmp, "rb") as inp:
                    while True:
                        blob = inp.read(1024 * 1024)
                        if not blob:
                            break
                        yield blob

            put = client.put(
                f"/containers/{quote(dst)}/archive",
                params={"path": parent},
                content=_chunks(),
            )
            if put.status_code not in (200, 201):
                return False
        _exec(dst, ["chmod", "-R", "a+rX", src_path], user="0", timeout=60.0)
        return True
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _copy_runtime_worker(dst: str, spec: dict[str, str]) -> None:
    global _SHARE_COPYING
    key = dst + "|" + spec["id"]
    try:
        if _dest_mounted(dst, spec["dest"]):
            print(
                f"[org share] {dst} đã gắn {spec['host']} nhưng thiếu file. "
                "Thư mục trên máy chủ đang trống.",
                flush=True,
            )
            _SHARE_COOL[key] = time.time() + 3600
            return
        src = _runtime_donor(dst, spec["mark"], spec["id"])
        if not src:
            print(f"[org share] không có máy nào đang giữ {spec['id']} để chép cho {dst}", flush=True)
            _SHARE_COOL[key] = time.time() + 600
            return
        parent = str(Path(spec["dest"]).parent)
        if _stream_tree(src, spec["dest"], dst, parent) and _mark_present(dst, spec["mark"]):
            _SHARE_OK.add(key)
            print(f"[org share] đã chép {spec['id']} vào {dst}", flush=True)
        else:
            print(f"[org share] chép {spec['id']} vào {dst} thất bại", flush=True)
            _SHARE_COOL[key] = time.time() + 600
    except Exception as e:
        print(f"[org share] {dst} {spec['id']}: {e}", flush=True)
        _SHARE_COOL[key] = time.time() + 600
    finally:
        with _SHARE_LOCK:
            _SHARE_COPYING = False


def ensure_shared_runtime() -> None:
    """Mỗi nhịp kiểm một phần (model họp, sơ đồ, font) trên một máy người.

    Thiếu thì chép nền từ máy đang có, ưu tiên javis-quan. Máy đã gắn thư mục máy chủ
    thì không ghi đè.
    """
    global _SHARE_NEXT, _SHARE_COPYING
    specs = shared_runtime_specs()
    pending: list[tuple[str, dict[str, str]]] = []
    for name in _running_person_names():
        for spec in specs:
            if (name + "|" + spec["id"]) not in _SHARE_OK:
                pending.append((name, spec))
    if not pending:
        return
    _SHARE_NEXT = _SHARE_NEXT % len(pending)
    name, spec = pending[_SHARE_NEXT]
    _SHARE_NEXT += 1
    key = name + "|" + spec["id"]
    if time.time() < float(_SHARE_COOL.get(key) or 0):
        return
    if _mark_present(name, spec["mark"]):
        _SHARE_OK.add(key)
        return
    with _SHARE_LOCK:
        if _SHARE_COPYING:
            return
        _SHARE_COPYING = True
    threading.Thread(target=_copy_runtime_worker, args=(name, spec), daemon=True).start()


def ensure_moonshine_models() -> None:
    """Tên cũ. Javis gốc nay rà cả bộ phần chạy chung, không chỉ model họp."""
    ensure_shared_runtime()


def create_and_start(
    slug: str,
    quota_gb: int = 2,
    name: str = "",
    login_user: str = "admin",
    password: str = "",
    shared_api: bool = False,
    token_quota: int = 0,
    pool_token: str = "",
    brain_mode: str = "",
    providers: list | None = None,
) -> dict:
    err = ot.validate_slug(slug)
    if err:
        raise ValueError(err)
    slug = slug.strip().lower()
    vols = ot.volume_names(slug)
    cname = f"javis-{slug}"
    domain = ot.tenant_domain(slug)
    existing = inspect_name(cname)
    if existing and ot.get(slug):
        raise RuntimeError(f"Container {cname} đã tồn tại.")
    tz = (os.getenv("TZ") or "Asia/Ho_Chi_Minh").strip() or "Asia/Ho_Chi_Minh"
    import secrets as _secrets
    bootstrap = _secrets.token_urlsafe(24)
    mgr = (os.getenv("JAVIS_NAME") or "").strip() or "javis-manager"
    login = (login_user or "admin").strip() or "admin"
    cid = ""
    if not existing:
        ensure_web_network()
        for v in vols:
            _ensure_volume(v)
        img = _self_image()
        env = [
            f"DOMAIN_NAME={domain}",
            "JAVIS_HOST=0.0.0.0",
            "JAVIS_PORT=7777",
            f"JAVIS_NAME={cname}",
            f"TZ={tz}",
            f"JAVIS_ADMIN_USER={login}",
            f"JAVIS_ADMIN_PASSWORD={bootstrap}",
            "GEMINI_FORCE_FILE_STORAGE=true",
            "JAVIS_TERMINAL_REMOTE=1",
            "JAVIS_ENABLE_USER_PLUGINS=false",
            "JAVIS_KANBAN_MAX_WORKERS=1",
            "JAVIS_ENABLE_PIXELLE=false",
            "JAVIS_ORG_MANAGER=false",
            "JAVIS_ORG_TENANT=true",
            "WORKSPACE_NAME=VietMy OS",
            f"JAVIS_QUOTA_GB={int(quota_gb)}",
            f"JAVIS_ORG_POOL_URL=http://{mgr}:7777/org/pool",
            f"JAVIS_ORG_POOL_TOKEN={pool_token}",
            "WATCHTOWER_TOKEN=",
        ]
        body = {
            "Image": img,
            "Hostname": cname,
            "Env": env,
            "Labels": {
                "caddy": domain,
                "caddy.reverse_proxy": "{{upstreams 7777}}",
                "javis.org.tenant": slug,
            },
            "HostConfig": {
                "Memory": _MEM,
                "MemorySwap": _MEM,
                "NanoCpus": _NANO_CPUS,
                "PidsLimit": _PIDS,
                "RestartPolicy": {"Name": "unless-stopped"},
                "LogConfig": {
                    "Type": "json-file",
                    "Config": {"max-size": "20m", "max-file": "3"},
                },
                "Binds": attach_shared_runtime_binds([
                    f"{vols[0]}:/data",
                    f"{vols[1]}:/brains",
                    f"{vols[2]}:/home/javis/.claude",
                    f"{vols[3]}:/home/javis/.codex",
                ]),
                "NetworkMode": "javis-web",
            },
        }
        me = _self_inspect()
        cfg = me.get("Config") if isinstance(me.get("Config"), dict) else {}
        user = cfg.get("User")
        if isinstance(user, str) and user.strip():
            body["User"] = user.strip()
        cr = _docker_api("POST", f"/containers/create?name={quote(cname)}", json_body=body, timeout=120.0)
        if cr.status_code not in (200, 201):
            raise RuntimeError(f"create HTTP {cr.status_code}: {(cr.text or '')[:400]}")
        cid = (cr.json() or {}).get("Id") or ""
        st = _docker_api("POST", f"/containers/{quote(cid or cname)}/start", timeout=60.0)
        if st.status_code not in (204, 200):
            raise RuntimeError(f"start HTTP {st.status_code}: {(st.text or '')[:400]}")
        attach_web_network(cname)
    else:
        cid = str(existing.get("Id") or "")
        if container_status(cname) != "running":
            st = _docker_api("POST", f"/containers/{quote(cname)}/start", timeout=60.0)
            if st.status_code not in (204, 200, 304):
                raise RuntimeError(f"start HTTP {st.status_code}: {(st.text or '')[:400]}")
        attach_web_network(cname)
    rec = {
        "id": cid[:12] if cid else slug,
        "slug": slug,
        "name": (name or slug).strip() or slug,
        "domain": domain,
        "container": cname,
        "volumes": vols,
        "quota_gb": int(quota_gb),
        "protected": False,
        "status": container_status(cname),
        "login_user": login,
        "token_quota": int(token_quota or 0),
        "tokens_used": 0,
        "tokens_month": "",
        "pool_token_hash": op.hash_token(pool_token) if pool_token else "",
    }
    mode = brain_mode or ("both" if shared_api else "byo")
    op.apply_policy(rec, brain_mode=mode, providers=providers if providers is not None else [],
                    shared_api=shared_api if not brain_mode else None)
    ot.upsert(rec)
    boot_warn = ""
    try:
        wait_health(cname)
        if password:
            set_admin(cname, login, password)
        write_quota(cname, int(quota_gb))
        rec["status"] = "running"
        rec["last_active"] = int(time.time())
        rec = ot.upsert(rec)
        try:
            _park_new_if_over_cap(slug)
        except Exception:
            pass
        try:
            sync_park()
        except Exception:
            pass
        rec = ot.get(slug) or rec
        rec["status"] = container_status(cname)
        return ot.upsert(rec)
    except Exception as e:
        # Máy đã ghi sổ + container thường đã tạo. Health/mật khẩu chậm không được
        # trả 400 làm UI báo "tạo hỏng" trong khi tenant vẫn nằm trong sổ.
        rec["status"] = container_status(cname)
        ot.upsert(rec)
        if not inspect_name(cname):
            raise
        boot_warn = str(e)[:240].strip() or "khởi động chậm"
        if password:
            try:
                set_admin(cname, login, password)
                write_quota(cname, int(quota_gb))
            except Exception as e2:
                boot_warn = str(e2)[:240].strip() or boot_warn
        rec = ot.get(slug) or rec
        rec["status"] = container_status(cname)
        rec["boot_warn"] = boot_warn
        try:
            _park_new_if_over_cap(slug)
        except Exception:
            pass
        try:
            sync_park()
        except Exception:
            pass
        rec = ot.get(slug) or rec
        rec["status"] = container_status(cname)
        rec["boot_warn"] = boot_warn
        return ot.upsert(rec)


def _tenant_core_binds(slug: str, data: dict | None = None, rec: dict | None = None) -> list[str]:
    """4 ổ não/đăng nhập của máy người. Ưu tiên ổ ĐANG GẮN → sổ → tên chuẩn.

    Không được nhảy sang volume tên mới rỗng khi recreate (mất settings/mật khẩu/session).
    """
    need = ("/data", "/brains", "/home/javis/.claude", "/home/javis/.codex")
    if isinstance(data, dict):
        by_dest: dict[str, str] = {}
        for m in data.get("Mounts") or []:
            if not isinstance(m, dict):
                continue
            dest = str(m.get("Destination") or "").strip()
            name = str(m.get("Name") or "").strip()
            if str(m.get("Type") or "") == "volume" and dest in need and name:
                by_dest[dest] = name
        if all(d in by_dest for d in need):
            return [f"{by_dest[d]}:{d}" for d in need]
        # Fallback: Binds cũ (volume:path hoặc volume:path:ro)
        hc = data.get("HostConfig") if isinstance(data.get("HostConfig"), dict) else {}
        from_binds: dict[str, str] = {}
        for raw in hc.get("Binds") or []:
            parts = str(raw or "").split(":")
            if len(parts) < 2:
                continue
            src, dest = parts[0].strip(), parts[1].strip()
            if dest in need and src and not src.startswith("/"):
                from_binds[dest] = src
        if all(d in from_binds for d in need):
            return [f"{from_binds[d]}:{d}" for d in need]
    vols = list((rec or {}).get("volumes") or [])
    if len(vols) >= 4:
        return [f"{vols[0]}:/data", f"{vols[1]}:/brains",
                f"{vols[2]}:/home/javis/.claude", f"{vols[3]}:/home/javis/.codex"]
    names = ot.volume_names(str((rec or {}).get("slug") or slug))
    return [f"{names[0]}:/data", f"{names[1]}:/brains",
            f"{names[2]}:/home/javis/.claude", f"{names[3]}:/home/javis/.codex"]


_WEB_NET = "javis-web"


def ensure_web_network() -> None:
    """Mạng javis-web phải có trước khi tạo tenant. Thiếu mạng thì Caddy và Javis gốc không thấy máy con."""
    r = _docker_api("GET", f"/networks/{quote(_WEB_NET)}", timeout=15.0)
    if r.status_code == 200:
        return
    if r.status_code != 404:
        raise RuntimeError(f"không đọc được mạng {_WEB_NET} HTTP {r.status_code}: {(r.text or '')[:200]}")
    cr = _docker_api(
        "POST",
        "/networks/create",
        json_body={"Name": _WEB_NET, "Driver": "bridge", "CheckDuplicate": True},
        timeout=30.0,
    )
    if cr.status_code in (200, 201, 409):
        return
    body = (cr.text or "").lower()
    if cr.status_code in (403, 500) and "already" in body:
        return
    raise RuntimeError(f"không tạo được mạng {_WEB_NET} HTTP {cr.status_code}: {(cr.text or '')[:200]}")


def attach_web_network(cname: str) -> bool:
    """Gắn container vào mạng proxy nếu chưa có.

    Caddy chỉ thấy container trên javis-web. Javis gốc proxy theo tên container, nên
    máy con cũng phải chung mạng đó. Tenant tạo bằng compose đôi khi chỉ nằm trên mạng
    riêng (vd javis-troly_default). Lần tạo lại giữ NetworkMode cũ nên proxy trả 503
    dù máy vẫn healthy. Gắn thêm mạng, không đổi mạng đang dùng.
    """
    name = str(cname or "").strip()
    if not name:
        return False
    data = inspect_name(name)
    if not data:
        return False
    nets = ((data.get("NetworkSettings") or {}).get("Networks") or {})
    if isinstance(nets, dict) and _WEB_NET in nets:
        return True
    ensure_web_network()
    r = _docker_api(
        "POST",
        f"/networks/{quote(_WEB_NET)}/connect",
        json_body={"Container": name},
        timeout=30.0,
    )
    if r.status_code in (200, 201):
        return True
    body = (r.text or "").lower()
    if r.status_code == 403 and "already" in body:
        return True
    raise RuntimeError(f"gắn {_WEB_NET} cho {name} HTTP {r.status_code}: {(r.text or '')[:200]}")


def apply_public_hosts(slug: str) -> None:
    """Cập nhật nhãn Caddy sang prefix mới (vd vmos-), không đụng volume. Không đụng bản quan."""
    rec = ot.get(slug)
    if not rec or rec.get("protected"):
        return
    cname = str(rec.get("container") or f"javis-{slug}")
    wanted = ot.tenant_domain(slug).strip()
    if not wanted:
        return
    data = inspect_name(cname)
    if not data:
        return
    ensure_web_network()
    attach_web_network(cname)
    was_running = container_status(cname) == "running"
    cfg = data.get("Config") if isinstance(data.get("Config"), dict) else {}
    labels = dict(cfg.get("Labels") or {})
    old = (labels.get("caddy") or "").strip()
    have_id = str(data.get("Image") or "")
    want_id = str(_self_inspect().get("Image") or "")
    img = _self_image()
    env_now = list(cfg.get("Env") or [])
    need_force_file = not any(str(e).startswith("GEMINI_FORCE_FILE_STORAGE=") for e in env_now)
    need_term_remote = not any(str(e).startswith("JAVIS_TERMINAL_REMOTE=") for e in env_now)
    if (old == wanted and have_id and want_id and have_id == want_id
            and not need_force_file and not need_term_remote):
        return
    hc = data.get("HostConfig") if isinstance(data.get("HostConfig"), dict) else {}
    # Bỏ JAVIS_ADMIN_PASSWORD bootstrap: auth nằm trong volume. Giữ MK ngẫu nhiên trong env
    # khi ổ rỗng/lệch → provision_admin tạo MK mà chủ không biết → «quên mật khẩu».
    env = [e for e in env_now
           if not str(e).startswith("DOMAIN_NAME=") and not str(e).startswith("WORKSPACE_NAME=")
           and not str(e).startswith("GEMINI_FORCE_FILE_STORAGE=")
           and not str(e).startswith("JAVIS_TERMINAL_REMOTE=")
           and not str(e).startswith("JAVIS_ADMIN_PASSWORD=")]
    env.append("DOMAIN_NAME=" + wanted)
    env.append("WORKSPACE_NAME=VietMy OS")
    # Đăng nhập agy trên VPS: lưu token ra file + terminal khai phiên từ xa (SSH_CONNECTION).
    env.append("GEMINI_FORCE_FILE_STORAGE=true")
    env.append("JAVIS_TERMINAL_REMOTE=1")
    labels["caddy"] = wanted
    labels["caddy.reverse_proxy"] = "{{upstreams 7777}}"
    binds = _tenant_core_binds(str(rec.get("slug") or slug), data=data, rec=rec)
    if not binds:
        raise RuntimeError("Từ chối gắn lại máy không có ổ não.")
    binds = attach_shared_runtime_binds(binds)
    body = {
        "Image": img,
        "Hostname": cfg.get("Hostname") or cname,
        "Env": env,
        "Labels": labels,
        "HostConfig": {
            # Giữ trần RAM/CPU đã nâng tay cho tenant nặng (docker update) qua mỗi lần recreate,
            # trước đây RAM bị đặt lại 1GiB mỗi lần deploy nên tenant nâng 2GiB lại bị hạ xuống.
            "Memory": hc.get("Memory") or _MEM,
            "MemorySwap": hc.get("MemorySwap") or hc.get("Memory") or _MEM,
            "NanoCpus": hc.get("NanoCpus") or _NANO_CPUS,
            "PidsLimit": hc.get("PidsLimit") or _PIDS,
            "RestartPolicy": hc.get("RestartPolicy") or {"Name": "unless-stopped"},
            "Binds": binds,
            "NetworkMode": hc.get("NetworkMode") or "javis-web",
        },
    }
    user = cfg.get("User")
    if isinstance(user, str) and user.strip():
        body["User"] = user.strip()
    # Xóa container, GIỮ volume (không gắn cờ xóa volume).
    _docker_api("POST", f"/containers/{quote(cname)}/stop", timeout=60.0)
    # v=true: xóa volume ẨN gắn container (không đụng named javis-*). Chặn leak dangling.
    rm = _docker_api("DELETE", f"/containers/{quote(cname)}?force=true&v=true", timeout=30.0)
    if rm.status_code not in (204, 200, 404):
        raise RuntimeError(f"gỡ máy cũ HTTP {rm.status_code}: {(rm.text or '')[:200]}")
    cr = _docker_api("POST", f"/containers/create?name={quote(cname)}", json_body=body, timeout=120.0)
    if cr.status_code not in (200, 201):
        raise RuntimeError(f"gắn tên miền mới HTTP {cr.status_code}: {(cr.text or '')[:400]}")
    cid = (cr.json() or {}).get("Id") or cname
    if was_running:
        st = _docker_api("POST", f"/containers/{quote(cid)}/start", timeout=60.0)
        if st.status_code not in (204, 200):
            raise RuntimeError(f"bật lại HTTP {st.status_code}: {(st.text or '')[:300]}")
    attach_web_network(cname)


def write_quota(cname: str, quota_gb: int) -> None:
    gb = int(quota_gb)
    _exec(cname, ["python", "-c",
                  "from pathlib import Path; Path('/data/state').mkdir(parents=True, exist_ok=True); "
                  f"Path('/data/state/org-quota').write_text('{gb}')"])


def restore_tenant_container(slug: str, *, start_after: bool = False) -> dict:
    """Tạo lại container từ volume/não còn giữ - không đụng mật khẩu trong ổ.

    Dùng khi container bị gỡ nhầm (vd `docker container prune`) nhưng volume vẫn còn.
    Không ghi đè quota/token/policy trên sổ.
    """
    rec = ot.get(slug)
    if not rec:
        raise RuntimeError("Không có bản này.")
    if rec.get("protected") or str(slug) in ot.PROTECTED_SLUGS:
        raise RuntimeError("Không dựng lại bản hệ thống bằng restore.")
    slug = str(rec.get("slug") or slug).strip().lower()
    cname = str(rec.get("container") or f"javis-{slug}")
    if inspect_name(cname):
        if start_after and container_status(cname) != "running":
            start(slug)
        rec["status"] = container_status(cname)
        return ot.upsert(rec)
    vols = list(rec.get("volumes") or []) or ot.volume_names(slug)
    if len(vols) < 4:
        vols = ot.volume_names(slug)
    for v in vols[:4]:
        _ensure_volume(v)
    ensure_web_network()
    domain = ot.tenant_domain(slug)
    tz = (os.getenv("TZ") or "Asia/Ho_Chi_Minh").strip() or "Asia/Ho_Chi_Minh"
    mgr = (os.getenv("JAVIS_NAME") or "").strip() or "javis-manager"
    login = str(rec.get("login_user") or "admin").strip() or "admin"
    # Không nhét mật khẩu bootstrap ngẫu nhiên: ổ còn auth thì bỏ qua; ổ trống thì hiện
    # màn tạo tài khoản (cần mã thiết lập) thay vì MK bí mật chủ không bao giờ biết.
    env = [
        f"DOMAIN_NAME={domain}",
        "JAVIS_HOST=0.0.0.0",
        "JAVIS_PORT=7777",
        f"JAVIS_NAME={cname}",
        f"TZ={tz}",
        f"JAVIS_ADMIN_USER={login}",
        "GEMINI_FORCE_FILE_STORAGE=true",
        "JAVIS_TERMINAL_REMOTE=1",
        "JAVIS_ENABLE_USER_PLUGINS=false",
        "JAVIS_KANBAN_MAX_WORKERS=1",
        "JAVIS_ENABLE_PIXELLE=false",
        "JAVIS_ORG_MANAGER=false",
        "JAVIS_ORG_TENANT=true",
        "WORKSPACE_NAME=VietMy OS",
        f"JAVIS_QUOTA_GB={int(rec.get('quota_gb') or 0)}",
        f"JAVIS_ORG_POOL_URL=http://{mgr}:7777/org/pool",
        "JAVIS_ORG_POOL_TOKEN=",
        "WATCHTOWER_TOKEN=",
    ]
    body = {
        "Image": _self_image(),
        "Hostname": cname,
        "Env": env,
        "Labels": {
            "caddy": domain,
            "caddy.reverse_proxy": "{{upstreams 7777}}",
            "javis.org.tenant": slug,
        },
        "HostConfig": {
            "Memory": _MEM,
            "MemorySwap": _MEM,
            "NanoCpus": _NANO_CPUS,
            "PidsLimit": _PIDS,
            "RestartPolicy": {"Name": "unless-stopped"},
            "LogConfig": {
                "Type": "json-file",
                "Config": {"max-size": "20m", "max-file": "3"},
            },
            "Binds": attach_shared_runtime_binds([
                f"{vols[0]}:/data",
                f"{vols[1]}:/brains",
                f"{vols[2]}:/home/javis/.claude",
                f"{vols[3]}:/home/javis/.codex",
            ]),
            "NetworkMode": "javis-web",
        },
    }
    me = _self_inspect()
    cfg = me.get("Config") if isinstance(me.get("Config"), dict) else {}
    user = cfg.get("User")
    if isinstance(user, str) and user.strip():
        body["User"] = user.strip()
    cr = _docker_api("POST", f"/containers/create?name={quote(cname)}", json_body=body, timeout=120.0)
    if cr.status_code not in (200, 201):
        raise RuntimeError(f"restore create HTTP {cr.status_code}: {(cr.text or '')[:400]}")
    cid = (cr.json() or {}).get("Id") or ""
    invalidate_status_cache(cname)
    rec["container"] = cname
    rec["volumes"] = vols[:4]
    if cid:
        rec["id"] = cid[:12]
    rec["status"] = "stopped"
    rec = ot.upsert(rec)
    if start_after:
        start(slug)
        rec = ot.get(slug) or rec
        rec["status"] = container_status(cname)
        rec = ot.upsert(rec)
    try:
        sync_park()
    except Exception:
        pass
    return rec


def start(slug: str, *, wait_ready: bool = False) -> None:
    """Bật container. Mặc định KHÔNG chờ /health (tránh treo manager ~1 phút).

    Admin bấm Bật máy / wake link: trả lời ngay khi Docker start xong; máy còn
    khởi động vài giây. create_and_start vẫn wait_ready=True.
    """
    rec = ot.get(slug)
    if not rec:
        raise RuntimeError("Không có bản này.")
    cname = str(rec.get("container") or f"javis-{slug}")
    if not inspect_name(cname):
        # Container bị prune/gỡ nhưng não/volume còn - dựng lại rồi mới start (hết 404).
        restore_tenant_container(slug, start_after=False)
    r = _docker_api("POST", f"/containers/{quote(cname)}/start", timeout=60.0)
    if r.status_code == 404:
        restore_tenant_container(slug, start_after=False)
        r = _docker_api("POST", f"/containers/{quote(cname)}/start", timeout=60.0)
    if r.status_code not in (204, 200, 304):
        raise RuntimeError(f"start HTTP {r.status_code}: {(r.text or '')[:300]}")
    attach_web_network(cname)
    invalidate_status_cache(cname)
    # Docker đôi khi trả 204 rồi process thoát ngay (Created hỏng / OOM) - bắt sớm.
    st = container_status(cname)
    if st != "running":
        data = inspect_name(cname)
        state = data.get("State") if isinstance(data.get("State"), dict) else {}
        err = str(state.get("Error") or "").strip()
        exit_code = state.get("ExitCode")
        oom = state.get("OOMKilled")
        detail = f"exit={exit_code}"
        if oom:
            detail += " OOM"
        if err:
            detail += f" {err[:160]}"
        raise RuntimeError(f"start xong nhưng máy {st} ({detail}). Thử mở lại hoặc báo quản trị.")
    # File org-last-active trong ổ có thể cũ (trước khi tắt). Tick idle đọc file đó
    # sẽ tắt máy vừa bật (SIGTERM 143) trước khi user kịp vào - ghi lại giờ mở máy.
    now_i = int(time.time())
    _LAST_ACTIVE_CACHE[cname] = (time.time(), now_i)
    for _try in range(3):
        try:
            _exec(
                cname,
                ["sh", "-c",
                 f"mkdir -p /data/state && echo {now_i} > /data/state/org-last-active"],
                timeout=10.0,
            )
            break
        except Exception:
            time.sleep(0.8)
    if wait_ready:
        try:
            wait_health(cname, tries=20)
        except Exception:
            pass
    try:
        write_quota(cname, int(rec.get("quota_gb") or 0))
    except Exception:
        pass


def stop(slug: str, park: bool = True) -> None:
    rec = ot.get(slug)
    if not rec:
        raise RuntimeError("Không có bản này.")
    cname = str(rec.get("container") or f"javis-{slug}")
    try:
        rec["last_active"] = read_last_active(cname, rec)
        ot.upsert(rec)
    except Exception:
        pass
    r = _docker_api("POST", f"/containers/{quote(cname)}/stop", timeout=60.0)
    if r.status_code not in (204, 200, 304):
        raise RuntimeError(f"stop HTTP {r.status_code}: {(r.text or '')[:300]}")
    invalidate_status_cache(cname)
    rec["status"] = "stopped"
    ot.upsert(rec)
    if park:
        try:
            sync_park()
        except Exception:
            pass


def pause_account(slug: str) -> None:
    """Tắt máy và khóa tự bật. Não còn. Chỉ vào lại khi quản trị bấm Chạy lại."""
    rec = ot.get(slug)
    if not rec:
        raise RuntimeError("Không có bản này.")
    slug = str(rec.get("slug") or "").strip().lower()
    if rec.get("protected") or slug in ot.PROTECTED_SLUGS:
        raise RuntimeError("Không tạm dừng bản hệ thống.")
    if ot.is_soft_deleted(rec):
        raise RuntimeError("Máy đang chờ xóa. Bấm Khôi phục trước, hoặc đợi hết 72 giờ.")
    rec["paused"] = True
    rec["status"] = "stopped"
    ot.upsert(rec)
    cname = str(rec.get("container") or f"javis-{slug}")
    if docker_available() and inspect_name(cname) and container_status(cname) == "running":
        stop(slug)
        rec = ot.get(slug) or rec
        rec["paused"] = True
        ot.upsert(rec)
        return
    try:
        sync_park()
    except Exception:
        pass


def soft_delete(slug: str) -> dict:
    """Tắt máy, đánh dấu chờ xóa 72h. Giữ volume / não. Không tự bật khi mở link."""
    rec = ot.get(slug)
    if not rec:
        raise RuntimeError("Không có bản này.")
    slug = str(rec.get("slug") or "").strip().lower()
    if rec.get("protected") or slug in ot.PROTECTED_SLUGS:
        raise RuntimeError("Không xóa bản hệ thống.")
    err = ot.validate_slug(slug)
    if err:
        raise RuntimeError(err)
    if ot.is_soft_deleted(rec):
        return rec
    cname = str(rec.get("container") or f"javis-{slug}")
    if docker_available() and inspect_name(cname) and container_status(cname) == "running":
        try:
            stop(slug, park=False)
        except Exception:
            pass
    rec = ot.soft_delete_mark(slug)
    oc.clear_wait(slug)
    try:
        sync_park()
    except Exception:
        pass
    return rec


def restore_account(slug: str) -> dict:
    """Gỡ chờ xóa. Não còn. Vẫn tạm dừng đến khi bấm Chạy lại."""
    rec = ot.restore_mark(slug)
    try:
        sync_park()
    except Exception:
        pass
    return rec


def destroy(slug: str) -> None:
    """Xóa máy người: container + 4 volume tenant. Không đụng volume quan / manager."""
    rec = ot.get(slug)
    if not rec:
        raise RuntimeError("Không có bản này.")
    slug = str(rec.get("slug") or "").strip().lower()
    if rec.get("protected") or slug in ot.PROTECTED_SLUGS:
        raise RuntimeError("Không xóa bản hệ thống.")
    err = ot.validate_slug(slug)
    if err:
        raise RuntimeError(err)
    vols = ot.volume_names(slug)
    for v in vols:
        if v in ot.PROTECTED_VOLUMES:
            raise RuntimeError(f"Từ chối xóa volume hệ thống: {v}")
    cname = str(rec.get("container") or f"javis-{slug}")
    if cname in ("javis-quan", "javis-manager", "javis-proxy", "javis-park"):
        raise RuntimeError("Không xóa máy hệ thống.")
    if docker_available() and inspect_name(cname):
        _docker_api("POST", f"/containers/{quote(cname)}/stop", timeout=60.0)
        # v=true: xóa volume ẨN gắn container (không đụng named javis-*). Chặn leak dangling.
        rm = _docker_api("DELETE", f"/containers/{quote(cname)}?force=true&v=true", timeout=30.0)
        if rm.status_code not in (204, 200, 404):
            raise RuntimeError(f"gỡ máy HTTP {rm.status_code}: {(rm.text or '')[:200]}")
    if docker_available():
        for v in vols:
            vr = _docker_api("DELETE", f"/volumes/{quote(v)}", timeout=30.0)
            if vr.status_code not in (204, 200, 404):
                raise RuntimeError(f"xóa ổ {v}: HTTP {vr.status_code} {(vr.text or '')[:200]}")
    oc.clear_wait(slug)
    ot.remove(slug)
    try:
        sync_park()
    except Exception:
        pass


def purge_soft_deleted() -> list[str]:
    """Hủy hẳn các máy đã hết hạn 72h. Gọi từ tick_coord."""
    done = []
    for slug in ot.purge_due_slugs():
        try:
            destroy(slug)
            ot.audit("purge", slug, "soft-delete 72h")
            done.append(slug)
        except Exception as e:
            print(f"[org purge] {slug}: {e}", flush=True)
    return done


def people_running() -> list[dict]:
    out = []
    if not docker_available():
        return out
    tenants = [t for t in (ot.load().get("tenants") or [])
               if not t.get("protected") and not ot.is_soft_deleted(t)]
    names = [str(t.get("container") or "") for t in tenants if t.get("container")]
    st_map = containers_status_map(names) if names else {}
    for t in tenants:
        cname = str(t.get("container") or "")
        if cname and st_map.get(cname) == "running":
            out.append(t)
    return out


def container_mem_mb(cname: str) -> tuple[int, int]:
    """(usage_mb, limit_mb) từ Docker stats. (0,0) nếu lỗi.

    Dùng one-shot=true (API ≥1.41): một mẫu ngay, không đợi ~1s/máy như stream=false.
    """
    name = (cname or "").strip()
    if not name or not docker_available():
        return 0, 0
    now = time.time()
    by = _MEM_CACHE.get("by_name") or {}
    if now - float(_MEM_CACHE.get("at") or 0) < _MEM_TTL and name in by:
        u, lim = by[name]
        return int(u), int(lim)
    try:
        path = f"/containers/{quote(name)}/stats?stream=false&one-shot=true"
        r = _docker_api("GET", path, timeout=4.0)
        if r.status_code != 200:
            # Docker cũ không biết one-shot → thử lại không one-shot (chậm hơn).
            r = _docker_api("GET", f"/containers/{quote(name)}/stats?stream=false", timeout=8.0)
        if r.status_code != 200:
            return 0, 0
        data = r.json() or {}
        ms = data.get("memory_stats") if isinstance(data.get("memory_stats"), dict) else {}
        usage = int(ms.get("usage") or 0)
        stats = ms.get("stats") if isinstance(ms.get("stats"), dict) else {}
        cache = int(stats.get("total_inactive_file") or stats.get("inactive_file") or 0)
        if cache and cache < usage:
            usage = usage - cache
        limit = int(ms.get("limit") or 0)
        if limit <= 0 or limit > 256 * 1024 * 1024 * 1024:
            limit = _MEM
        u_mb = max(0, usage // (1024 * 1024))
        lim_mb = max(0, limit // (1024 * 1024))
    except Exception:
        return 0, 0
    if now - float(_MEM_CACHE.get("at") or 0) >= _MEM_TTL:
        _MEM_CACHE["at"] = now
        _MEM_CACHE["by_name"] = {}
        by = _MEM_CACHE["by_name"]
    by[name] = (u_mb, lim_mb)
    return u_mb, lim_mb


def ram_live_report(running: list[dict] | None = None) -> dict:
    """RAM thật các máy người đang mở; tách máy đang dùng / đang nghỉ.

    `running`: danh sách đã lọc (tránh gọi lại people_running). Đo mem + last-active
    song song để GET sổ tổ chức không xếp hàng N Docker round-trip.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    now = int(time.time())
    idle_m = int(oc.coord().get("idle_minutes") or 0)
    grace = oc.idle_sec(idle_m) if idle_m > 0 else oc.HANDOFF_CAP_SEC
    tenants = list(running) if running is not None else people_running()
    machines = []
    used = 0
    idle_used = 0
    active_n = idle_n = 0

    def _row(t: dict) -> dict:
        slug = str(t.get("slug") or "")
        cname = str(t.get("container") or "")
        u, lim = container_mem_mb(cname) if cname else (0, 0)
        ts = read_last_active(cname, t, assume_running=True) if cname else 0
        age = (now - ts) if ts > 0 else 10**9
        is_idle = age >= grace
        return {
            "slug": slug,
            "mem_mb": u,
            "limit_mb": lim or oc.RAM_MB,
            "idle": is_idle,
            "idle_sec": int(age) if age < 10**9 else None,
            "_u": u,
            "_idle": is_idle,
        }

    rows: list[dict] = []
    if tenants:
        workers = min(8, len(tenants))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(_row, t): t for t in tenants}
            for fut in as_completed(futs):
                try:
                    rows.append(fut.result())
                except Exception:
                    t = futs[fut]
                    rows.append({
                        "slug": str(t.get("slug") or ""),
                        "mem_mb": 0,
                        "limit_mb": oc.RAM_MB,
                        "idle": True,
                        "idle_sec": None,
                        "_u": 0,
                        "_idle": True,
                    })
        rows.sort(key=lambda m: str(m.get("slug") or ""))
    for m in rows:
        u = int(m.pop("_u", 0) or 0)
        is_idle = bool(m.pop("_idle", False))
        if is_idle:
            idle_n += 1
            idle_used += u
        else:
            active_n += 1
        used += u
        machines.append(m)
    _tot, avail = oc.host_mem_mb()
    budget = max(0, int(avail or 0) + idle_used - oc.KEEP_FREE_MB)
    fit_more = budget // max(1, oc.RAM_MB)
    return {
        "machines": machines,
        "people_used_mb": used,
        "people_idle_mb": idle_used,
        "people_active_n": active_n,
        "people_idle_n": idle_n,
        "ram_limit_mb": oc.RAM_MB,
        "fit_more_est": int(fit_more),
        "note": (
            "Sàn 1024 MB. Một máy gần đầy được nới tới 2048 MB khi host còn trống. "
            "Máy khác cũng gần đầy, hoặc việc đã xong, thì kéo về sàn. "
            "Nghỉ từ 15 phút thì tự nhả cache file."
        ),
    }


def image_short(cname: str) -> str:
    """Digest/ID ngắn của image container (hiển thị trên card)."""
    data = inspect_name(cname)
    if not data:
        return ""
    iid = str(data.get("Image") or "").strip()
    if iid.startswith("sha256:"):
        return iid[7:19]
    if len(iid) > 12 and ":" not in iid[:20]:
        return iid[:12]
    # Config.Image thường là tag; ImageID mới là digest
    iid2 = str(data.get("ImageID") or (data.get("Config") or {}).get("Image") or "").strip()
    if isinstance(data.get("ImageID"), str) and data["ImageID"].startswith("sha256:"):
        return data["ImageID"][7:19]
    cfg = data.get("Config") if isinstance(data.get("Config"), dict) else {}
    tag = str(cfg.get("Image") or iid or "").strip()
    if "@sha256:" in tag:
        return tag.split("@sha256:", 1)[1][:12]
    if tag:
        # rút gọn tag dài: lấy phần sau dấu : cuối hoặc 20 ký tự đầu
        if ":" in tag and "/" in tag:
            return tag.rsplit(":", 1)[-1][:20]
        return tag[-20:] if len(tag) > 20 else tag
    return (iid2[:12] if iid2 else "")


def cache_disk_usage(slug: str, force: bool = False) -> int:
    """Đọc ổ và ghi cache trên ledger (TTL ~120s)."""
    rec = ot.get(slug)
    if not rec:
        return 0
    now = int(time.time())
    try:
        checked = int(rec.get("disk_checked_at") or 0)
        cached = int(rec.get("disk_bytes") or 0)
    except (TypeError, ValueError):
        checked, cached = 0, 0
    if not force and checked and now - checked < oc.DISK_CACHE_SEC:
        return cached
    cname = str(rec.get("container") or "")
    disk = cached
    if cname and docker_available() and container_status(cname) != "missing":
        try:
            disk = disk_usage_bytes(cname)
        except Exception:
            disk = cached
    rec["disk_bytes"] = int(disk or 0)
    rec["disk_checked_at"] = now
    dig = ""
    if cname and docker_available() and container_status(cname) != "missing":
        try:
            dig = image_short(cname)
        except Exception:
            dig = ""
    if dig:
        rec["image_digest"] = dig
    ot.upsert(rec)
    return int(disk or 0)


def read_last_active(cname: str, rec: dict | None = None, *,
                     force: bool = False, assume_running: bool = False) -> int:
    """Thời điểm hoạt động gần nhất của người (để tắt máy nghỉ / nhả chỗ).

    Chỉ tin file org-last-active trong máy (mỗi request có người ghi) hoặc last_active
    trên sổ. KHÔNG dùng StartedAt của Docker: giờ bật container ≠ người đang dùng -
    sau deploy cả đám máy «vừa bật» sẽ không ai bị tắt → xếp hàng oan.

    `assume_running`: bỏ inspect lại khi caller đã biết máy đang chạy (ram_live_report).
    """
    name = (cname or "").strip()
    now = time.time()
    if name and not force:
        hit = _LAST_ACTIVE_CACHE.get(name)
        if hit and now - float(hit[0]) < _LAST_ACTIVE_TTL:
            return int(hit[1])
    ts = 0
    if name and docker_available() and (
        assume_running or container_status(name) == "running"
    ):
        try:
            # cat nhanh hơn python -c; file thiếu → stdout rỗng.
            out = _exec(
                name,
                ["sh", "-c", "cat /data/state/org-last-active 2>/dev/null || true"],
                timeout=8.0,
            )
            for line in reversed((out or "").splitlines()):
                line = line.strip()
                if line.isdigit():
                    ts = int(line)
                    break
        except Exception:
            ts = 0
    if ts <= 0:
        try:
            ts = int((rec or {}).get("last_active") or 0)
        except (TypeError, ValueError):
            ts = 0
    if name:
        _LAST_ACTIVE_CACHE[name] = (now, int(ts or 0))
    return int(ts or 0)


def _started_unix(raw: str) -> int:
    s = (raw or "").strip()
    if not s or s.startswith("0001"):
        return 0
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        from datetime import datetime
        if "." in s:
            i = s.find(".")
            j = i + 1
            while j < len(s) and s[j].isdigit():
                j += 1
            digits = s[i + 1:j][:6].ljust(6, "0")
            s = s[:i] + "." + digits + s[j:]
        return int(datetime.fromisoformat(s).timestamp())
    except Exception:
        return 0


def _evict_grace_sec(pressure: bool = False) -> int:
    return oc.evict_grace_sec(pressure=pressure)


def _handoff_grace_sec() -> int:
    return oc.handoff_grace_sec()


def _pick_evict(except_slug: str, grace_sec: int | None = None) -> str:
    now = int(time.time())
    grace = int(grace_sec) if grace_sec is not None else _evict_grace_sec()
    best_slug = ""
    best_ts = now + 1
    for t in people_running():
        slug = str(t.get("slug") or "")
        if not slug or slug == except_slug or t.get("protected") or t.get("paused"):
            continue
        cname = str(t.get("container") or "")
        ts = read_last_active(cname, t)
        if ts <= 0:
            ts = 1
        if now - ts < grace:
            continue
        if ts < best_ts:
            best_ts = ts
            best_slug = slug
    return best_slug


def _acquire_slot(slug: str) -> None:
    """Lấy 1 chỗ chạy: còn trống thì thôi; hết chỗ / RAM chật thì nhường máy nghỉ.

    Máy Docker đang bật luôn tốn RAM thật (kể cả không ai chat) - máy nghỉ phải tắt
    mới nhả RAM. Ưu tiên người đang/vừa dùng.
    """
    cap = int(oc.effective_max())
    running = people_running()
    if any(str(t.get("slug") or "") == slug for t in running):
        return
    _tot, avail = oc.host_mem_mb()
    ram_tight = bool(avail and avail < oc.KEEP_FREE_MB + oc.RAM_MB)
    need_slot = len(running) >= cap
    if not need_slot and not ram_tight:
        return
    victim = _pick_evict(slug)
    if not victim:
        victim = _pick_evict(slug, grace_sec=_handoff_grace_sec())
    if not victim:
        if not need_slot:
            raise RuntimeError(
                f"RAM máy chủ còn ~{avail} MB - chưa đủ mở thêm một máy (~{oc.RAM_MB} MB). "
                "Đợi máy nghỉ tự tắt, hoặc tắt tay máy không dùng trên Tổ chức. "
                "Não và file giữ nguyên."
            )
        names = [str(t.get("slug") or "?") for t in running[:8]]
        more = f" (+{len(running) - 8})" if len(running) > 8 else ""
        idle_m = int(oc.coord().get("idle_minutes") or 0)
        tip = (
            f"Máy nghỉ ≥{idle_m} phút sẽ tự nhả RAM."
            if idle_m > 0
            else "Bật «Tự tắt sau (phút)» hoặc tắt tay máy không dùng trên Tổ chức."
        )
        raise RuntimeError(
            f"Hết chỗ máy người: đang mở {len(running)}/{cap}. "
            f"Đang chạy: {', '.join(names)}{more}. "
            f"Máy bật dù không chat vẫn tốn RAM. Ưu tiên người đang dùng; {tip} "
            "Não và file giữ nguyên - trang tự mở khi có chỗ."
        )
    stop(victim, park=False)


def _park_new_if_over_cap(slug: str) -> None:
    """Máy vừa tạo mà vượt trần chỗ → tắt lại (não giữ). Không đụng máy protected."""
    rec = ot.get(slug)
    if not rec or rec.get("protected"):
        return
    cap = int(oc.effective_max())
    n = len(people_running())
    if n <= cap:
        return
    stop(slug, park=False)


def start_with_capacity(slug: str, handoff: bool = False) -> dict:
    """Bật một tenant. Hết chỗ / RAM chật thì nhường máy nghỉ (não giữ nguyên).

    `handoff` giữ tương thích trang Tổ chức (không đổi hành vi).
    """
    del handoff
    rec = ot.get(slug)
    if not rec:
        raise RuntimeError("Không có bản này.")
    if ot.is_soft_deleted(rec):
        raise RuntimeError("Máy đang chờ xóa. Bấm Khôi phục trên Tổ chức trước.")
    if rec.get("paused"):
        raise RuntimeError("Tài khoản đang tạm dừng. Bấm Chạy lại trên Tổ chức.")
    cname = str(rec.get("container") or f"javis-{slug}")
    if rec.get("protected"):
        start(slug)
        rec["status"] = container_status(cname)
        return ot.upsert(rec)
    with _LOCK:
        if container_status(cname) == "running":
            attach_web_network(cname)
            rec["last_active"] = int(time.time())
            rec["status"] = "running"
            rec = ot.upsert(rec)
            oc.clear_wait(slug)
            return rec
        _acquire_slot(slug)
        start(slug)
    rec = ot.get(slug) or rec
    rec["last_active"] = int(time.time())
    rec["status"] = container_status(cname)
    rec = ot.upsert(rec)
    oc.clear_wait(slug)
    try:
        sync_park()
    except Exception:
        pass
    return rec


# Nhả cache file (cgroup memory.reclaim) - KHÔNG tắt tenant, không đụng RSS tiến trình.
_CACHE_IDLE_SEC = 15 * 60
_CACHE_MIN_BYTES = 64 * 1024 * 1024
_CACHE_EVERY_SEC = 30 * 60
_CACHE_PRESSURE_IDLE_SEC = 3 * 60
_CACHE_PRESSURE_MIN_BYTES = 32 * 1024 * 1024
_CACHE_PRESSURE_EVERY_SEC = 5 * 60
_CACHE_BATCH_IDLE = 2
_CACHE_BATCH_PRESSURE = 8
_CACHE_LAST: dict[str, float] = {}
_CACHE_CURSOR = 0
_CACHE_BAO: set[str] = set()
_HOST_DROP_LAST = 0.0
_HOST_DROP_EVERY_SEC = 30 * 60


def parse_cgroup_memory_stat(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for raw in (text or "").replace("\r", "\n").splitlines():
        parts = raw.split()
        if len(parts) != 2 or not parts[1].isdigit():
            continue
        out[parts[0]] = int(parts[1])
    return out


def file_cache_reclaim_bytes(stat: dict | None, *, min_bytes: int = _CACHE_MIN_BYTES) -> int:
    """Byte cache file nên nhả. 0 nếu dưới ngưỡng (khỏi quét máy gần như trống)."""
    try:
        file_b = int((stat or {}).get("file") or 0)
    except (TypeError, ValueError):
        return 0
    if file_b < int(min_bytes):
        return 0
    return file_b


def cache_reclaim_due(idle_age_sec: int, last_reclaim: float, now: float,
                      *, idle_need: int = _CACHE_IDLE_SEC,
                      every: int = _CACHE_EVERY_SEC) -> bool:
    """Chỉ nhả khi người đã vắng đủ lâu và lần nhả trước đã qua."""
    try:
        age = int(idle_age_sec)
    except (TypeError, ValueError):
        return False
    if age < int(idle_need):
        return False
    try:
        last = float(last_reclaim or 0)
    except (TypeError, ValueError):
        last = 0.0
    return (float(now) - last) >= int(every)


def _reclaim_one_file_cache(t: dict, *, now: float, idle_need: int, every: int,
                            min_bytes: int) -> int:
    """Nhả cache file 1 máy. 1 = đã nhả; 0 = bỏ qua / lỗi."""
    slug = str(t.get("slug") or "")
    cname = str(t.get("container") or "")
    if not cname or not slug:
        return 0
    ts = read_last_active(cname, t, assume_running=True)
    age = int(now - ts) if ts > 0 else 10**9
    if not cache_reclaim_due(age, _CACHE_LAST.get(cname, 0.0), now,
                             idle_need=idle_need, every=every):
        return 0
    try:
        raw = _exec(cname, ["cat", "/sys/fs/cgroup/memory.stat"], timeout=12.0)
    except Exception as e:
        if cname not in _CACHE_BAO:
            print(f"[org cache] {slug}: {e}", flush=True)
            _CACHE_BAO.add(cname)
        _CACHE_LAST[cname] = now
        return 0
    nbytes = file_cache_reclaim_bytes(parse_cgroup_memory_stat(raw), min_bytes=min_bytes)
    if nbytes <= 0:
        return 0
    box: list[int] = []
    try:
        _exec(
            cname,
            ["sh", "-c", f"echo {int(nbytes)} > /sys/fs/cgroup/memory.reclaim"],
            timeout=20.0,
            user="0",
            exit_box=box,
        )
    except Exception as e:
        if cname not in _CACHE_BAO:
            print(f"[org cache] {slug}: {e}", flush=True)
            _CACHE_BAO.add(cname)
        _CACHE_LAST[cname] = now
        return 0
    if box and box[0] != 0:
        if cname not in _CACHE_BAO:
            print(f"[org cache] {slug}: nhả cache lỗi {box[0]}", flush=True)
            _CACHE_BAO.add(cname)
        _CACHE_LAST[cname] = now
        return 0
    _CACHE_LAST[cname] = now
    _CACHE_BAO.discard(cname)
    _MEM_CACHE["at"] = 0.0
    _MEM_CACHE["by_name"] = {}
    mb = nbytes // (1024 * 1024)
    print(f"[org cache] {slug} nhả {mb} MB cache file", flush=True)
    return 1


def reclaim_idle_file_cache(*, pressure: bool = False) -> int:
    """Nhả cache file trên máy đang bật. Không restart, không tắt.

    - Bình thường: mỗi nhịp tối đa 2 máy nghỉ ≥15 phút, cache ≥64 MB.
    - pressure=True (RAM host thấp): tối đa 8 máy nghỉ ≥3 phút, cache ≥32 MB.
    """
    global _CACHE_CURSOR
    tenants = people_running()
    if not tenants:
        return 0
    now = time.time()
    if pressure:
        idle_need, every, min_b, batch = (
            _CACHE_PRESSURE_IDLE_SEC, _CACHE_PRESSURE_EVERY_SEC,
            _CACHE_PRESSURE_MIN_BYTES, _CACHE_BATCH_PRESSURE,
        )
    else:
        idle_need, every, min_b, batch = (
            _CACHE_IDLE_SEC, _CACHE_EVERY_SEC, _CACHE_MIN_BYTES, _CACHE_BATCH_IDLE,
        )
    n = len(tenants)
    done = 0
    for _ in range(min(batch, n)):
        t = tenants[_CACHE_CURSOR % n]
        _CACHE_CURSOR += 1
        done += _reclaim_one_file_cache(
            t, now=now, idle_need=idle_need, every=every, min_bytes=min_b,
        )
    return done


def maybe_drop_host_page_cache(*, avail_mb: int | None = None) -> bool:
    """Khi RAM host thấp: thả page cache kernel (echo 1). Không tắt container.

    Tối đa 1 lần / 30 phút. Cần `docker` CLI + socket trên manager.
    """
    global _HOST_DROP_LAST
    import shutil
    import subprocess
    if avail_mb is None:
        _, avail_mb = oc.host_mem_mb()
    try:
        avail = int(avail_mb or 0)
    except (TypeError, ValueError):
        return False
    if avail <= 0 or avail >= oc.KEEP_FREE_MB + oc.RAM_MB:
        return False
    now = time.time()
    if now - float(_HOST_DROP_LAST or 0) < _HOST_DROP_EVERY_SEC:
        return False
    if not docker_available() or not shutil.which("docker"):
        return False
    img = _self_image() or "alpine:3.20"
    try:
        proc = subprocess.run(
            [
                "docker", "run", "--rm", "--privileged", "--pid=host",
                "--entrypoint", "sh", img,
                "-c", "echo 1 > /proc/1/root/proc/sys/vm/drop_caches",
            ],
            capture_output=True, text=True, timeout=90,
        )
    except Exception as e:
        print(f"[org ram] drop_caches: {e}", flush=True)
        _HOST_DROP_LAST = now
        return False
    _HOST_DROP_LAST = now
    if proc.returncode != 0:
        err = ((proc.stderr or proc.stdout or "")[:200]).strip()
        print(f"[org ram] drop_caches exit={proc.returncode} {err}", flush=True)
        return False
    print(f"[org ram] đã thả page cache host (avail trước ~{avail} MB)", flush=True)
    return True


def _prune_bytes(resp_json: Any) -> int:
    if not isinstance(resp_json, dict):
        return 0
    for key in ("SpaceReclaimed", "space_reclaimed", "SpaceReclaimedBytes"):
        try:
            n = int(resp_json.get(key) or 0)
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            return n
    return 0


def _is_safe_anon_volume(name: str) -> bool:
    """Volume ẩn hex 64 ký tự, không mang tên javis/caddy/proxy/... (não / hệ thống)."""
    n = (name or "").strip()
    if not n or len(n) != 64:
        return False
    if not re.fullmatch(r"[a-f0-9]{64}", n):
        return False
    # Phòng hờ: không bao giờ khớp từ khóa hệ thống (tên hex thuần thì luôn False)
    if re.search(r"javis|caddy|proxy|quan|manager|moonshine|ollama", n, re.I):
        return False
    return True


def prune_safe_dangling_volumes() -> tuple[int, int, str]:
    """Xóa volume dangling chỉ khi là anon hex. Trả (đã_xóa, bỏ_qua_chặn, lỗi)."""
    deleted = blocked = 0
    err = ""
    try:
        # filters dangling=true — không gắn container nào (kể cả đã tắt)
        filt = quote('{"dangling":{"true":true}}')
        r = _docker_api("GET", f"/volumes?filters={filt}", timeout=60.0)
    except Exception as e:
        return 0, 0, f"list volumes: {e}"
    if r.status_code != 200:
        return 0, 0, f"list volumes HTTP {r.status_code}"
    try:
        body = r.json() or {}
    except Exception as e:
        return 0, 0, f"volumes json: {e}"
    names = []
    for v in body.get("Volumes") or []:
        if isinstance(v, dict) and v.get("Name"):
            names.append(str(v["Name"]))
    for name in names:
        if not _is_safe_anon_volume(name):
            blocked += 1
            continue
        try:
            dr = _docker_api("DELETE", f"/volumes/{quote(name)}", timeout=60.0)
            if dr.status_code in (200, 204):
                deleted += 1
            else:
                err = (err + f"; rm {name[:12]} HTTP {dr.status_code}").strip("; ")
        except Exception as e:
            err = (err + f"; rm {name[:12]}: {e}").strip("; ")
    return deleted, blocked, err


def free_host_disk(*, reason: str = "manual") -> dict:
    """Dọn ổ máy chủ an toàn: image không dùng + build cache + volume ẩn dangling.

    Không đụng container, không đụng volume tên javis/caddy/não. Cần Docker socket.
    """
    before_tot, before_free, path = oc.host_disk_bytes()
    out: dict[str, Any] = {
        "ok": False,
        "reason": str(reason or "manual"),
        "path": path,
        "before_free_bytes": int(before_free),
        "before_total_bytes": int(before_tot),
        "after_free_bytes": int(before_free),
        "after_total_bytes": int(before_tot),
        "reclaimed_bytes": 0,
        "images_bytes": 0,
        "builder_bytes": 0,
        "volumes_deleted": 0,
        "volumes_blocked": 0,
        "error": "",
        "at": int(time.time()),
    }
    ok_sock, sock_err = docker_status()
    if not ok_sock:
        out["error"] = sock_err or "Không gọi được Docker."
        return out
    images_b = builder_b = 0
    vol_del = vol_block = 0
    errs: list[str] = []
    try:
        # dangling=false ≈ `docker image prune -af` — image không gắn container nào.
        # Image còn gắn máy Exited vẫn giữ (start lại không 404 thiếu layer).
        filt = quote('{"dangling":{"false":true}}')
        r = _docker_api("POST", f"/images/prune?filters={filt}", timeout=300.0)
        if r.status_code in (200, 201):
            try:
                images_b = _prune_bytes(r.json())
            except Exception:
                images_b = 0
        else:
            errs.append(f"image prune HTTP {r.status_code}")
    except Exception as e:
        errs.append(f"image prune: {e}")
    try:
        # docker builder prune -af
        r = _docker_api("POST", "/build/prune?all=true&keep-storage=0", timeout=300.0)
        if r.status_code in (200, 201):
            try:
                builder_b = _prune_bytes(r.json())
            except Exception:
                builder_b = 0
        else:
            errs.append(f"builder prune HTTP {r.status_code}")
    except Exception as e:
        errs.append(f"builder prune: {e}")
    try:
        vol_del, vol_block, vol_err = prune_safe_dangling_volumes()
        if vol_err:
            errs.append(vol_err)
    except Exception as e:
        errs.append(f"volume prune: {e}")
    oc.invalidate_disk_cache()
    after_tot, after_free, path2 = oc.host_disk_bytes()
    reclaimed = max(0, int(after_free) - int(before_free))
    if reclaimed <= 0 and (images_b + builder_b) > 0:
        # df chưa kịp nhảy / cùng filesystem khác - vẫn báo số Docker reclaim
        reclaimed = images_b + builder_b
    out.update({
        "ok": not errs or (images_b + builder_b + vol_del + reclaimed) > 0,
        "path": path2 or path,
        "after_free_bytes": int(after_free),
        "after_total_bytes": int(after_tot),
        "reclaimed_bytes": int(reclaimed),
        "images_bytes": int(images_b),
        "builder_bytes": int(builder_b),
        "volumes_deleted": int(vol_del),
        "volumes_blocked": int(vol_block),
        "error": "; ".join(errs),
        "at": int(time.time()),
    })
    try:
        oc.put_disk_cleanup(last_run_at=int(out["at"]), last_report={
            "reason": out["reason"],
            "reclaimed_bytes": out["reclaimed_bytes"],
            "images_bytes": out["images_bytes"],
            "builder_bytes": out["builder_bytes"],
            "volumes_deleted": out["volumes_deleted"],
            "volumes_blocked": out["volumes_blocked"],
            "before_free_bytes": out["before_free_bytes"],
            "after_free_bytes": out["after_free_bytes"],
            "error": out["error"],
            "at": out["at"],
        })
    except Exception as e:
        print(f"[org disk] ghi báo cáo: {e}", flush=True)
    mb = int(out["reclaimed_bytes"]) // (1024 * 1024)
    print(
        f"[org disk] dọn ({out['reason']}): nhả ~{mb} MB · image={images_b} builder={builder_b}"
        f" vol_del={vol_del} vol_block={vol_block}"
        + (f" · {out['error']}" if out["error"] else ""),
        flush=True,
    )
    return out


# Dưới ngưỡng này (bytes trống) → dọn khẩn (tối đa 1 lần / 6 giờ).
_DISK_EMERGENCY_FREE = 8 * 1024 * 1024 * 1024
_DISK_EMERGENCY_COOLDOWN = 6 * 3600


def ensure_disk_schedule_on() -> None:
    """Một lần: bật lịch dọn mỗi ngày 03:00 nếu sổ chưa có / đang tắt sau sự cố đầy ổ."""
    try:
        data = ot.load()
        raw = data.get("disk_cleanup") if isinstance(data.get("disk_cleanup"), dict) else {}
        # Chỉ ép bật khi chưa từng cấu hình (tránh ghi đè admin đã tắt cố ý).
        if raw and ("weekly" in raw):
            # Đảm bảo mode daily nếu thiếu (nâng từ bản cũ chỉ có weekly).
            if not raw.get("mode"):
                oc.put_disk_cleanup(mode="daily")
            return
        oc.put_disk_cleanup(weekly=True, mode="daily", weekday=6, hour=3)
        print("[org disk] đã bật lịch dọn mỗi ngày 03:00 (mặc định)", flush=True)
    except Exception as e:
        print(f"[org disk] ensure schedule: {e}", flush=True)


def maybe_weekly_disk_cleanup() -> dict | None:
    """Nếu lịch tới giờ (mặc định mỗi ngày 03:00) thì free_host_disk. Trả None nếu chưa đến."""
    if not oc.disk_cleanup_due_now():
        return None
    reason = "daily" if str((oc.disk_cleanup_settings() or {}).get("mode") or "daily") == "daily" else "weekly"
    return free_host_disk(reason=reason)


def maybe_light_dangling_prune() -> int:
    """Mỗi ~6h: chỉ xóa volume ẩn dangling (rẻ) — chặn rác tích tụ giữa hai lần dọn đầy."""
    if not oc.light_prune_due_now():
        return 0
    try:
        deleted, _blocked, err = prune_safe_dangling_volumes()
    except Exception as e:
        print(f"[org disk] light prune: {e}", flush=True)
        return 0
    try:
        oc.put_disk_cleanup(light_prune_at=int(time.time()))
    except Exception:
        pass
    if deleted:
        print(f"[org disk] light prune: xóa {deleted} volume ẩn dangling", flush=True)
    elif err:
        print(f"[org disk] light prune: {err}", flush=True)
    return int(deleted or 0)


def maybe_emergency_disk_cleanup() -> dict | None:
    """Ổ sắp đầy (<8GiB trống): dọn ngay, cooldown 6h — tránh 100% lại."""
    try:
        _tot, free, _path = oc.host_disk_bytes()
    except Exception:
        return None
    try:
        free_i = int(free or 0)
    except (TypeError, ValueError):
        return None
    if free_i <= 0 or free_i >= _DISK_EMERGENCY_FREE:
        return None
    try:
        last = int((oc.disk_cleanup_settings() or {}).get("last_run_at") or 0)
    except (TypeError, ValueError):
        last = 0
    now = int(time.time())
    if last and (now - last) < _DISK_EMERGENCY_COOLDOWN:
        return None
    print(f"[org disk] emergency: free={free_i // (1024**2)}MB < 8GiB → dọn", flush=True)
    return free_host_disk(reason="emergency_low_disk")
_BURST_BAO: set[str] = set()


def _apply_memory_mb(cname: str, mb: int) -> bool:
    """Đặt trần RAM (và swap bằng đúng trần, không mượn thêm đĩa)."""
    name = (cname or "").strip()
    if not name:
        return False
    try:
        nbytes = int(mb) * 1024 * 1024
    except (TypeError, ValueError):
        return False
    if nbytes < _MEM:
        return False
    try:
        upd = _docker_api(
            "POST", f"/containers/{quote(name)}/update",
            json_body={"Memory": nbytes, "MemorySwap": nbytes}, timeout=30.0,
        )
    except Exception as e:
        print(f"[org ram] {name}: {e}", flush=True)
        return False
    if upd.status_code in (200, 204):
        return True
    key = f"{name}:{mb}:{upd.status_code}"
    if key not in _BURST_BAO:
        print(f"[org ram] {name} HTTP {upd.status_code} {(upd.text or '')[:180]}", flush=True)
        _BURST_BAO.add(key)
    return False


def balance_people_memory() -> int:
    """Nới một máy gần đầy lên 2048 MB khi host còn trống, rồi kéo về 1024 MB khi xong.

    Không tắt máy khác. Không nới khi không đọc được RAM trống.
    """
    if not docker_available():
        return 0
    _tot, avail = oc.host_mem_mb()
    if avail <= 0:
        return 0
    tenants = people_running()
    if not tenants:
        return 0
    rows = []
    by_slug: dict[str, str] = {}
    for t in tenants:
        if t.get("paused"):
            continue
        slug = str(t.get("slug") or "").strip().lower()
        cname = str(t.get("container") or "").strip()
        if not slug or not cname:
            continue
        used, lim = container_mem_mb(cname)
        if lim <= 0:
            continue
        rows.append({"slug": slug, "mem_mb": used, "limit_mb": lim})
        by_slug[slug] = cname
    plan = oc.memory_limit_plan(avail, rows)
    changed = 0
    for slug, mb in plan.items():
        cname = by_slug.get(slug) or ""
        before = 0
        for row in rows:
            if row["slug"] == slug:
                before = int(row["limit_mb"])
                break
        if not _apply_memory_mb(cname, mb):
            continue
        changed += 1
        _BURST_BAO.discard(f"{cname}:{mb}:")
        print(f"[org ram] {slug} trần {before} -> {mb} MB", flush=True)
    if changed:
        _MEM_CACHE["at"] = 0.0
        _MEM_CACHE["by_name"] = {}
    return changed


def tick_coord() -> None:
    if not ot.manager_enabled() or not docker_available():
        return
    try:
        n = heal_ledger()
        if n:
            print(f"[org heal] gắn lại {n} người còn máy hoặc ổ não", flush=True)
    except Exception as e:
        print(f"[org heal] {e}", flush=True)
    try:
        ensure_people_memory()
    except Exception as e:
        print(f"[org ram] {e}", flush=True)
    try:
        balance_people_memory()
    except Exception as e:
        print(f"[org ram] {e}", flush=True)
    try:
        ensure_shared_runtime()
    except Exception as e:
        print(f"[org moon] {e}", flush=True)
    _, avail = oc.host_mem_mb()
    pressure = bool(avail and 0 < avail < oc.KEEP_FREE_MB + oc.RAM_MB)
    try:
        reclaim_idle_file_cache(pressure=pressure)
    except Exception as e:
        print(f"[org cache] {e}", flush=True)
    try:
        if pressure:
            maybe_drop_host_page_cache(avail_mb=avail)
    except Exception as e:
        print(f"[org ram] {e}", flush=True)
    try:
        ensure_disk_schedule_on()
    except Exception as e:
        print(f"[org disk schedule] {e}", flush=True)
    try:
        maybe_light_dangling_prune()
    except Exception as e:
        print(f"[org disk light] {e}", flush=True)
    try:
        maybe_emergency_disk_cleanup()
    except Exception as e:
        print(f"[org disk emergency] {e}", flush=True)
    try:
        maybe_weekly_disk_cleanup()
    except Exception as e:
        print(f"[org disk] {e}", flush=True)
    try:
        purge_soft_deleted()
    except Exception as e:
        print(f"[org purge] {e}", flush=True)
    # Tắt máy chỉ khi admin còn bật «Tự tắt sau» (idle>0). idle=0 = chỉ nhả cache, không tắt.
    now = int(time.time())
    idle = int(oc.coord().get("idle_minutes") or 0)
    if avail and avail < oc.KEEP_FREE_MB + oc.RAM_MB and idle:
        idle = min(idle, 10)
    if idle > 0 and avail and 0 < avail < oc.KEEP_FREE_MB:
        victim = _pick_evict("", grace_sec=oc.PRESSURE_IDLE_SEC)
        if victim:
            try:
                stop(victim, park=False)
            except Exception as e:
                print(f"[org coord] RAM thấp, tắt {victim}: {e}", flush=True)
    cap = int(oc.effective_max())
    running = people_running()
    # Vượt trần tay admin: vẫn hạ máy nghỉ để tôn trọng ô «Trần máy mở».
    while len(running) > cap:
        victim = _pick_evict("", grace_sec=oc.PRESSURE_IDLE_SEC)
        if not victim:
            break
        try:
            stop(victim, park=False)
            running = [t for t in running if str(t.get("slug") or "") != victim]
        except Exception as e:
            print(f"[org coord] hạ trần tắt {victim}: {e}", flush=True)
            break
    if idle > 0:
        limit = idle * 60
        for t in list(running):
            slug = str(t.get("slug") or "")
            if not slug:
                continue
            cname = str(t.get("container") or "")
            # Máy vừa bật < 3 phút: đừng idle-stop (file last-active trong ổ có thể còn cũ).
            try:
                data = inspect_name(cname)
                started = _started_unix(
                    str(((data.get("State") or {}) if isinstance(data.get("State"), dict) else {}).get("StartedAt") or "")
                )
                if started and now - started < 180:
                    continue
            except Exception:
                pass
            ts = read_last_active(cname, t)
            # Ưu tiên mốc mới hơn giữa file trong máy và sổ (start vừa ghi sổ).
            try:
                reg_ts = int((t.get("last_active") or 0))
            except (TypeError, ValueError):
                reg_ts = 0
            if reg_ts > ts:
                ts = reg_ts
            if ts and now - ts >= limit:
                try:
                    rec = ot.get(slug) or t
                    rec["last_active"] = ts
                    ot.upsert(rec)
                    stop(slug, park=False)
                    running = [x for x in running if str(x.get("slug") or "") != slug]
                except Exception as e:
                    print(f"[org coord] tắt {slug}: {e}", flush=True)
    if oc.wait_len() > 0 and len(running) >= cap:
        victim = _pick_evict("", grace_sec=_handoff_grace_sec())
        if victim:
            try:
                stop(victim, park=False)
                running = [t for t in running if str(t.get("slug") or "") != victim]
            except Exception as e:
                print(f"[org coord] nhường chỗ {victim}: {e}", flush=True)
    if len(running) < cap:
        w = oc.peek_waiter()
        if w:
            rec = ot.get(w)
            if rec and not rec.get("paused") and not rec.get("protected") and not ot.is_soft_deleted(rec):
                try:
                    start_with_capacity(w)
                except Exception:
                    pass
            else:
                oc.clear_wait(w)
    try:
        sync_park()
    except Exception as e:
        print(f"[org park] {e}", flush=True)


def sync_park() -> None:
    """Nhãn Caddy cho máy ĐÃ TẮT: mở link vẫn vào Javis gốc để tự bật. Không volume."""
    if not docker_available():
        return
    hosts = []
    tenants = ot.load().get("tenants") or []
    names = [str(t.get("container") or "") for t in tenants
             if t.get("container") and not t.get("protected")]
    st_map = containers_status_map(names) if names else {}
    for t in tenants:
        if t.get("protected"):
            continue
        slug = str(t.get("slug") or "")
        cname = str(t.get("container") or "")
        if not slug or not cname:
            continue
        if st_map.get(cname) == "running":
            continue
        hosts.append(ot.tenant_domain(slug))
    wanted = "|".join(hosts)
    data = inspect_name(oc.PARK_NAME)
    labels = {}
    if data:
        cfg = data.get("Config") if isinstance(data.get("Config"), dict) else {}
        labels = dict(cfg.get("Labels") or {})
    old = (labels.get("javis.org.park.hosts") or "").strip()
    # Park chỉ sleep - tắt healthcheck image (NONE). Nếu còn unhealthy thì recreate.
    park_running = bool(
        data and isinstance(data.get("State"), dict) and (data.get("State") or {}).get("Running")
    )
    park_health = ""
    if data and isinstance(data.get("State"), dict):
        h = (data.get("State") or {}).get("Health")
        if isinstance(h, dict):
            park_health = str(h.get("Status") or "")
    park_ok = park_running and park_health not in ("unhealthy", "starting")
    if old == wanted and park_ok:
        return
    if data:
        _docker_api("POST", f"/containers/{quote(oc.PARK_NAME)}/stop", timeout=30.0)
        rm = _docker_api("DELETE", f"/containers/{quote(oc.PARK_NAME)}?force=true&v=true", timeout=30.0)
        if rm.status_code not in (204, 200, 404):
            raise RuntimeError(f"gỡ park HTTP {rm.status_code}")
    if not hosts:
        return
    mgr = (os.getenv("JAVIS_NAME") or "").strip() or "javis-manager"
    plabels = {
        "javis.org.park": "1",
        "javis.org.park.hosts": wanted,
    }
    for i, h in enumerate(hosts):
        plabels[f"caddy_{i}"] = h
        plabels[f"caddy_{i}.reverse_proxy"] = f"{mgr}:7777"
    body = {
        "Image": _self_image(),
        "Hostname": oc.PARK_NAME,
        "Cmd": ["python", "-c", "import time; time.sleep(10**9)"],
        "Labels": plabels,
        # Tắt HEALTHCHECK của image Javis - park không lắng nghe :7777.
        # Caddy-docker-proxy bỏ container unhealthy → mất route → user mở link không vào được.
        "Healthcheck": {"Test": ["NONE"]},
        "HostConfig": {
            "Memory": 32 * 1024 * 1024,
            "MemorySwap": 32 * 1024 * 1024,
            "PidsLimit": 32,
            "RestartPolicy": {"Name": "unless-stopped"},
            "NetworkMode": "javis-web",
        },
        "User": "javis",
    }
    cr = _docker_api("POST", f"/containers/create?name={quote(oc.PARK_NAME)}", json_body=body, timeout=60.0)
    if cr.status_code not in (200, 201):
        raise RuntimeError(f"tạo park HTTP {cr.status_code}: {(cr.text or '')[:300]}")
    cid = (cr.json() or {}).get("Id") or oc.PARK_NAME
    st = _docker_api("POST", f"/containers/{quote(cid)}/start", timeout=30.0)
    if st.status_code not in (204, 200):
        raise RuntimeError(f"bật park HTTP {st.status_code}: {(st.text or '')[:200]}")


_ENSURE_LOCKS: dict[str, threading.Lock] = {}
_ENSURE_META = threading.Lock()


def _ensure_lock(slug: str) -> threading.Lock:
    """Khóa theo slug: hai request cùng máy không start song song."""
    key = (slug or "").strip().lower() or "_"
    with _ENSURE_META:
        lock = _ENSURE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _ENSURE_LOCKS[key] = lock
        return lock


def _health_status(cname: str) -> str:
    """Chuỗi trạng thái health Docker (hoặc starting) - chỉ để báo lỗi chờ."""
    data = inspect_name(cname)
    if not data:
        return "không thấy máy"
    st = data.get("State") if isinstance(data.get("State"), dict) else {}
    if not st.get("Running"):
        return "máy chưa chạy"
    health = st.get("Health") if isinstance(st.get("Health"), dict) else {}
    hs = str(health.get("Status") or "").strip()
    if hs:
        return hs
    return "starting"


def container_serving_ready(cname: str) -> bool:
    """Máy đang chạy và /health sẵn sàng - đủ để proxy.

    Thứ tự: Docker Health=healthy (healthcheck image) → gọi trong máy → gọi qua
    mạng Docker. Chỉ tin _health_inside sẽ false-negative khi exec python lỗi
    dù app đã trả 200 (đã thấy trên VPS).
    """
    if container_status(cname) != "running":
        return False
    data = inspect_name(cname)
    st = data.get("State") if isinstance(data.get("State"), dict) else {}
    health = st.get("Health") if isinstance(st.get("Health"), dict) else {}
    if str(health.get("Status") or "").lower() == "healthy":
        return True
    if _health_inside(cname):
        return True
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://{cname}:7777/health", timeout=4) as resp:
            return int(resp.status) == 200
    except Exception:
        return False


def publish_tenant_route(slug: str, enabled: bool = True) -> None:
    """Gắn nhãn Caddy cho máy đang tắt (không recreate máy đang chạy).

    Khi bật lại, Caddy lấy hostname từ chính container tenant; park nhả host đó.
    Chỉ recreate khi thiếu/sai nhãn caddy - không kéo image lại mỗi lần mở link.
    """
    if not enabled:
        return
    s = (slug or "").strip().lower()
    if not s:
        return
    rec = ot.get(s)
    if not rec or rec.get("protected"):
        return
    cname = str(rec.get("container") or f"javis-{s}")
    if container_status(cname) == "running":
        return
    wanted = ot.tenant_domain(s).strip()
    if not wanted:
        return
    data = inspect_name(cname)
    if not data:
        return
    cfg = data.get("Config") if isinstance(data.get("Config"), dict) else {}
    labels = dict(cfg.get("Labels") or {})
    if (labels.get("caddy") or "").strip() == wanted:
        return
    apply_public_hosts(s)


def ensure_tenant_ready(slug: str, wait_sec: int = 150) -> dict:
    """Bật máy (nếu cần) và chờ /health - không trả HTML chờ interstitial.

    Trả {"ok": True} khi sẵn sàng để proxy; hoặc {"ok": False, "status", "html"} khi
    lỗi cố định (không có máy / tạm dừng / hết chỗ).
    """
    s = (slug or "").strip().lower()
    rec = ot.get(s)
    if not rec or rec.get("protected"):
        return {
            "ok": False,
            "status": 404,
            "html": oc.wake_html(
                ot.tenant_domain(s),
                "Không có Javis này",
                "Tên máy không có trên tổ chức. Hỏi quản trị tạo lại trên Javis gốc.",
                0,
            ),
        }
    if ot.is_soft_deleted(rec):
        try:
            left = max(0, int(rec.get("deleted_at") or 0) + ot.SOFT_DELETE_SEC - int(time.time()))
            hrs = max(1, (left + 3599) // 3600)
        except Exception:
            hrs = 72
        return {
            "ok": False,
            "status": 403,
            "html": oc.wake_html(
                ot.tenant_domain(s),
                "Máy đang chờ xóa",
                f"Quản trị đã đánh dấu xóa. Não còn khoảng {hrs} giờ nữa rồi mới xóa hẳn. "
                "Bấm Khôi phục trên Tổ chức nếu cần giữ lại.",
                0,
            ),
        }
    if rec.get("paused"):
        return {
            "ok": False,
            "status": 403,
            "html": oc.wake_html(
                ot.tenant_domain(s),
                "Tài khoản tạm dừng",
                "Quản trị đã tạm dừng máy này. Não và file còn, không xóa. "
                "Bấm Chạy lại trên Tổ chức mới vào được.",
                0,
            ),
        }
    cname = str(rec.get("container") or f"javis-{s}")
    host = ot.tenant_domain(s)
    with _ensure_lock(s):
        if not docker_available():
            return {
                "ok": False,
                "status": 503,
                "html": oc.wake_html(
                    host, "Chưa kết nối Docker",
                    "Javis gốc chưa nói chuyện được với Docker. Báo quản trị.",
                    0,
                ),
            }
        if inspect_name(cname):
            try:
                attach_web_network(cname)
            except Exception as e:
                return {
                    "ok": False,
                    "status": 503,
                    "html": oc.wake_html(
                        host, "Chưa gắn mạng",
                        f"Máy chưa vào mạng proxy ({str(e)[:160]}). Báo quản trị.",
                        0,
                    ),
                }
        if container_serving_ready(cname):
            try:
                sync_park()
            except Exception:
                pass
            return {"ok": True, "slug": s, "container": cname}
        # Gắn nhãn Caddy khi đang tắt (không recreate máy đang chạy).
        if container_status(cname) != "running":
            try:
                publish_tenant_route(s, enabled=True)
            except Exception:
                pass
            try:
                start_with_capacity(s)
            except Exception as e:
                pos = oc.enqueue_wait(s)
                detail = str(e).strip()
                if len(detail) > 280:
                    detail = detail[:277] + "…"
                return {
                    "ok": False,
                    "status": 503,
                    "html": oc.wake_html(
                        host,
                        "Đang xếp lượt mở máy",
                        f"{detail} Bạn đứng hàng thứ {pos}. Não và file không mất.",
                        8,
                    ),
                }
        # Chờ healthy - trình duyệt chỉ thấy loading, không trang chờ giả.
        deadline = time.time() + max(15, int(wait_sec))
        last = "chưa sẵn sàng"
        while time.time() < deadline:
            if container_serving_ready(cname):
                try:
                    attach_web_network(cname)
                except Exception as e:
                    last = str(e)[:120]
                    time.sleep(1.2)
                    continue
                try:
                    sync_park()
                except Exception:
                    pass
                return {"ok": True, "slug": s, "container": cname}
            st = container_status(cname)
            if st != "running":
                last = f"máy {st}"
                try:
                    start_with_capacity(s)
                except Exception as e:
                    last = str(e)[:120]
            else:
                last = _health_status(cname) or "starting"
            time.sleep(1.2)
        return {
            "ok": False,
            "status": 503,
            "html": oc.wake_html(
                host,
                "Máy mở chậm",
                f"Đã chờ nhưng Javis con chưa trả lời ({last}). Thử mở lại sau vài giây - não không mất.",
                5,
            ),
        }


async def proxy_tenant_request(request, slug: str):
    """Proxy HTTP sang máy tenant — user thấy dashboard thật (không HTML chờ)."""
    import httpx
    from fastapi.responses import StreamingResponse, Response
    from starlette.background import BackgroundTask

    s = (slug or "").strip().lower()
    cname = f"javis-{s}"
    host = ot.tenant_domain(s)
    # Dùng scope["path"] — cùng lý do duong_dan_router (Host méo không được bẻ path proxy).
    path = (request.scope.get("path") if getattr(request, "scope", None) else None) or request.url.path or "/"
    q = request.url.query
    url = f"http://{cname}:7777{path}"
    if q:
        url = url + "?" + q
    skip = {
        "host", "content-length", "transfer-encoding", "connection",
        "keep-alive", "proxy-authenticate", "proxy-authorization",
        "te", "trailers", "upgrade",
    }
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in skip
    }
    headers["host"] = host
    # Giữ scheme công khai để tenant sinh link https đúng.
    if request.headers.get("x-forwarded-proto"):
        headers["x-forwarded-proto"] = request.headers.get("x-forwarded-proto")
    else:
        headers["x-forwarded-proto"] = "https"
    headers["x-forwarded-host"] = host
    body = await request.body()
    timeout = httpx.Timeout(180.0, connect=15.0)
    # cookies=None: không nuốt Set-Cookie của tenant vào jar httpx (mất cookie đăng nhập
    # khi máy vừa wake, request còn đi qua proxy manager).
    client = httpx.AsyncClient(timeout=timeout, cookies=None)
    try:
        req = client.build_request(request.method, url, headers=headers, content=body or None)
        r = await client.send(req, stream=True)
    except Exception as e:
        await client.aclose()
        return Response(
            content=(
                f"Không nối được máy «{s}» ({type(e).__name__}). "
                "Thử mở lại — não và file vẫn còn."
            ),
            status_code=502,
            media_type="text/plain; charset=utf-8",
        )
    out_headers = {
        k: v for k, v in r.headers.items()
        if k.lower() not in skip and k.lower() not in ("content-encoding", "set-cookie")
    }

    async def _close():
        await r.aclose()
        await client.aclose()

    resp = StreamingResponse(
        r.aiter_raw(),
        status_code=r.status_code,
        headers=out_headers,
        background=BackgroundTask(_close),
    )
    # Set-Cookie phải append từng cái (dict gộp sẽ mất / gãy cookie đăng nhập).
    try:
        sc_list = r.headers.get_list("set-cookie") if hasattr(r.headers, "get_list") else []
    except Exception:
        sc_list = []
    if not sc_list:
        one = r.headers.get("set-cookie")
        if one:
            sc_list = [one]
    for sc in sc_list:
        if sc:
            resp.headers.append("set-cookie", sc)
    return resp


def wake_or_wait(slug: str, host: str) -> tuple[str, int]:
    rec = ot.get(slug)
    if not rec or rec.get("protected"):
        title = "Không có Javis này"
        body = "Tên máy không có trên tổ chức. Hỏi quản trị tạo lại trên Javis gốc."
        return oc.wake_html(host, title, body, 8), 404
    if ot.is_soft_deleted(rec):
        try:
            left = max(0, int(rec.get("deleted_at") or 0) + ot.SOFT_DELETE_SEC - int(time.time()))
            hrs = max(1, (left + 3599) // 3600)
        except Exception:
            hrs = 72
        return oc.wake_html(
            host, "Máy đang chờ xóa",
            f"Quản trị đã đánh dấu xóa. Não còn khoảng {hrs} giờ nữa rồi mới xóa hẳn. "
            "Bấm Khôi phục trên Tổ chức nếu cần giữ lại.",
            0,
        ), 403
    if rec.get("paused"):
        return oc.wake_html(
            host, "Tài khoản tạm dừng",
            "Quản trị đã tạm dừng máy này. Não và file còn, không xóa. Bấm Chạy lại trên Tổ chức mới vào được.",
            0,
        ), 403
    cname = str(rec.get("container") or f"javis-{slug}")
    if docker_available() and container_status(cname) == "running":
        return oc.wake_html(
            host, "Đang nối vào máy của bạn",
            "Máy đã bật. Não và API ở đây, không chung người khác.",
            3,
        ), 200
    now = time.time()
    last = float(_WAKE_TS.get(slug) or 0)
    if now - last < 20 and docker_available() and container_status(cname) != "running":
        return oc.wake_html(
            host, "Đang bật máy",
            "Javis đang mở máy của bạn. Não và ổ giữ nguyên, không xóa.",
            4,
        ), 200
    _WAKE_TS[slug] = now
    try:
        start_with_capacity(slug)
    except Exception as e:
        pos = oc.enqueue_wait(slug)
        detail = str(e).strip()
        if len(detail) > 280:
            detail = detail[:277] + "…"
        return oc.wake_html(
            host, "Đang xếp lượt mở máy",
            f"{detail} Bạn đứng hàng thứ {pos}. Não và file không mất - không phải lỗi.",
            8,
        ), 503
    return oc.wake_html(
        host, "Đang bật máy",
        "Javis đang mở máy của bạn. Não, mật khẩu và API riêng giữ nguyên.",
        4,
    ), 200
