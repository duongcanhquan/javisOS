"""Hồi quy: vòng tool của engine anthropic-api (anthropic_chat_with_mcp) và rào tên brain.

    python tests/run.py anthropic_tool_loop     (KHÔNG mạng, không API key)

Lỗi đã gặp: trong anthropic_chat_with_mcp có dòng gán `_u = data.get("usage")`. Gán một tên
trong thân hàm làm nó thành biến CỤC BỘ của cả hàm, nên lời gọi `_u("anthropic-api", URL)` (hàm
module dựng URL) ở đầu vòng ném UnboundLocalError và provider anthropic-api có tool luôn báo
"Anthropic lỗi". Test này chạy cả vòng bằng client giả để chứng minh nó chạy được.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path
import asyncio
import ast
import sys

import engine  # noqa: E402
import manager_template_sync as mts  # noqa: E402
import mcp_client  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


# ---------- 1. vòng tool chạy hết với client giả ----------
class _Resp:
    def __init__(self, data):
        self.status_code = 200
        self._data = data
        self.text = "{}"
        self.headers = {}

    def json(self):
        return self._data


class _FakeClient:
    posts = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None):
        _FakeClient.posts.append(url)
        if len(_FakeClient.posts) == 1:   # vòng 1: model xin gọi tool
            return _Resp({
                "usage": {"input_tokens": 10, "output_tokens": 3},
                "stop_reason": "tool_use",
                "content": [{"type": "tool_use", "id": "t1", "name": "tra_cuu", "input": {"q": "x"}}],
            })
        return _Resp({                    # vòng 2: model trả lời
            "usage": {"input_tokens": 20, "output_tokens": 5, "cache_read_input_tokens": 4},
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "xong"}],
        })


async def _fake_call_route(route, name, args):
    return "kết quả tool"


_goc_client = engine.httpx.AsyncClient
_goc_route = mcp_client.call_route
engine.httpx.AsyncClient = _FakeClient
mcp_client.call_route = _fake_call_route


async def chay():
    out = []
    async for ev in engine.anthropic_chat_with_mcp(
            "khoa-gia", "claude-sonnet-4-6", [{"role": "user", "content": "hỏi"}], "off",
            [{"fn": "tra_cuu", "description": "d", "schema": {"type": "object", "properties": {}}}],
            {"tra_cuu": object()}):
        out.append(ev)
    return out


try:
    evs = asyncio.run(chay())
finally:
    engine.httpx.AsyncClient = _goc_client
    mcp_client.call_route = _goc_route

loai = [e.get("type") for e in evs]
check("không có event error (trước đây: UnboundLocalError → 'Anthropic lỗi')", "error" not in loai)
check("gọi tool đúng một lần", loai.count("tool_call") == 1)
check("trả về văn bản cuối", any(e.get("type") == "text" and e.get("content") == "xong" for e in evs))
usage = [e for e in evs if e.get("type") == "usage"]
check("cộng dồn token qua các vòng (10+20+4 vào, 3+5 ra)",
      bool(usage) and usage[-1]["input"] == 34 and usage[-1]["output"] == 8)
check("gọi đúng 2 request, cùng URL Anthropic",
      len(_FakeClient.posts) == 2 and all("anthropic" in u for u in _FakeClient.posts))

# ---------- 2. tên hàm module `_u` không bị gán lại trong hàm dùng nó ----------
src = (SERVER / "engine.py").read_text(encoding="utf-8")
tree = ast.parse(src)
loi = []
for fn in ast.walk(tree):
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or fn.name == "_u":
        continue
    gan = any(isinstance(n, ast.Name) and n.id == "_u" and isinstance(n.ctx, ast.Store)
              for n in ast.walk(fn))
    goi = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_u"
              for n in ast.walk(fn))
    if gan and goi:
        loi.append(fn.name)
check(f"không hàm nào vừa gán `_u` vừa gọi `_u(...)` {loi}", not loi)

# ---------- 3. rào tên brain của manager_template_sync ----------
check("tên brain mặc định hợp lệ", mts._loi_ten_brain("Brain Default") == "")
check("tên brain có dấu tiếng Việt hợp lệ", mts._loi_ten_brain("Bộ não Quản lý") == "")
for xau in ('x"; rm -rf /; "', "a$(id)", "a`id`", "a'b", "../etc", "a/b", "a\nb", "a;b", "a|b", "a&b", ""):
    check(f"từ chối tên brain nguy hiểm {xau!r}", bool(mts._loi_ten_brain(xau)))
kq = mts.sync_via_docker(brain='x"; id; "')
check("sync_via_docker từ chối tên xấu trước khi chạm docker", kq.get("ok") is False and "không hợp lệ" in kq.get("error", ""))
kq = mts.promote_via_docker(brain="a$(id)")
check("promote_via_docker từ chối tên xấu trước khi chạm docker", kq.get("ok") is False and "không hợp lệ" in kq.get("error", ""))

# ---------- 4. extractall có filter an toàn khi Python hỗ trợ ----------
ms = (SERVER / "manager_template_sync.py").read_text(encoding="utf-8")
check("extractall luôn dùng filter='data'",
      'extractall(src_unpacked, filter="data")' in ms and "data_filter" not in ms)

if _fails:
    print(f"\nFAIL - {len(_fails)} test: {_fails}")
    sys.exit(1)
print("\nOK - test_anthropic_tool_loop: tất cả pass")
