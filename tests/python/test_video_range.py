"""A video in the brain plays in the file viewer: /files/raw answers a byte range with 206.

    python tests/run.py video_range      (no network)

Starlette 0.38 (pinned with fastapi 0.115) answers every request with the whole file, and Safari on an iPhone plays a
<video> only when the server answers ranges. Seeking needs them too. Other files keep the plain answer.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-video-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-video-brains-")
os.environ["JAVIS_FILES_ROOT"] = "brain"      # the VPS ceiling; localhost without login may browse the whole drive

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


from pathlib import Path  # noqa: E402
root = Path(main._brain_root("brain"))
root.mkdir(parents=True, exist_ok=True)
data = bytes(range(256)) * 40          # 10,240 bytes
(root / "clip.mp4").write_bytes(data)
(root / "note.txt").write_bytes(b"hello")

client = TestClient(main.app, base_url="http://127.0.0.1:8080")
H = {"origin": "http://127.0.0.1:8080"}


def get(path, rng=None):
    h = dict(H)
    if rng:
        h["range"] = rng
    return client.get(f"/files/raw?brain=brain&path={path}", headers=h)


r = get("clip.mp4")
check("a whole video says it takes ranges", r.status_code == 200 and r.headers.get("accept-ranges") == "bytes"
      and r.content == data, (r.status_code, dict(r.headers)))
check("as a video, inline", r.headers.get("content-type") == "video/mp4" and r.headers.get("content-disposition") == "inline")

r = get("clip.mp4", "bytes=0-1")
check("Safari's first probe (bytes=0-1) gets 206 and two bytes", r.status_code == 206 and r.content == data[:2]
      and r.headers.get("content-range") == f"bytes 0-1/{len(data)}", (r.status_code, dict(r.headers)))
r = get("clip.mp4", "bytes=1000-")
check("an open range runs to the end", r.status_code == 206 and r.content == data[1000:]
      and r.headers.get("content-length") == str(len(data) - 1000))
r = get("clip.mp4", "bytes=-100")
check("a suffix range gives the last bytes", r.status_code == 206 and r.content == data[-100:])
r = get("clip.mp4", "bytes=10000-99999")
check("an end past the file is cut to the file", r.status_code == 206 and r.content == data[10000:])
r = get("clip.mp4", f"bytes={len(data)}-")
check("a start past the end is refused with 416", r.status_code == 416
      and r.headers.get("content-range") == f"bytes */{len(data)}")
r = get("clip.mp4", "bytes=abc")
check("a range it cannot read gets the whole file", r.status_code == 200 and r.content == data)

r = get("note.txt", "bytes=0-1")
check("a file that is not a video keeps the plain answer", r.status_code == 200 and r.content == b"hello"
      and "accept-ranges" not in r.headers)
r = get("../etc/passwd", "bytes=0-1")
check("CANARY: the range path keeps the traversal guard", r.status_code in (400, 404), r.status_code)

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nOK - test_video_range: all passed")
