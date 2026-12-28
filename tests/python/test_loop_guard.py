"""loop_guard: uvicorn chạy loop asyncio, không bao giờ uvloop (fork của uvloop treo server).

Chạy: .venv/bin/python tests/python/test_loop_guard.py
"""
import os
import subprocess
import sys
import tempfile

from _paths import SERVER  # noqa: F401

fails = []


def check(name, cond, them=""):
    print(("PASS: " if cond else "FAIL: ") + name + (f"  [{them}]" if them and not cond else ""))
    if not cond:
        fails.append(name)


try:
    import uvloop  # noqa: F401
    co_uvloop = True
except ImportError:
    co_uvloop = False


def chay_uvicorn(loop_arg: str) -> str:
    """Khởi động uvicorn thật với app nạp loop_guard như main.py; app in loại loop rồi thoát."""
    d = tempfile.mkdtemp(prefix="javis-loopguard-")
    with open(os.path.join(d, "app_lg.py"), "w", encoding="utf-8") as f:
        f.write(
            "import sys, os, asyncio\n"
            f"sys.path.insert(0, {str(SERVER)!r})\n"
            "import loop_guard\n"
            "loop_guard.keep_asyncio()\n"
            "async def app(scope, receive, send):\n"
            "    if scope['type'] == 'lifespan':\n"
            "        await receive()\n"
            "        print('LOOP=' + type(asyncio.get_running_loop()).__module__, flush=True)\n"
            "        os._exit(0)\n"
        )
    r = subprocess.run([sys.executable, "-m", "uvicorn", "app_lg:app", "--port", "0", "--loop", loop_arg,
                        "--app-dir", d, "--lifespan", "on"], capture_output=True, text=True, timeout=60)
    return r.stdout + r.stderr


for arg in ("auto", "uvloop"):
    out = chay_uvicorn(arg)
    check(f"uvicorn --loop {arg}: chạy loop asyncio", "LOOP=asyncio" in out, out[-300:])

if not co_uvloop:
    print("(máy này không cài uvloop: test vẫn chứng minh --loop uvloop không dùng uvloop)")
if fails:
    raise SystemExit(f"{len(fails)} FAIL: {fails}")
print("ALL PASS")
