"""child_env: tiến trình con (engine CLI, MCP stdio) không nhận khoá riêng của Javis.

Chạy: .venv/bin/python tests/python/test_child_env.py
"""
import asyncio
import json
import os
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-child-env-"))

from _paths import SERVER  # noqa: E402,F401
import child_env  # noqa: E402

fails = []


def check(name, cond):
    print(("PASS: " if cond else "FAIL: ") + name)
    if not cond:
        fails.append(name)


BI_MAT = {"JAVIS_ADMIN_PASSWORD": "pw-admin", "JAVIS_ORG_POOL_TOKEN": "pool-tok",
          "WATCHTOWER_HTTP_API_TOKEN": "wt-tok"}
GIU = {"OPENAI_API_KEY": "sk-user", "JAVIS_STATE_DIR": os.environ["JAVIS_STATE_DIR"], "JAVIS_ROLE": "tenant"}
os.environ.update(BI_MAT)
os.environ.update({k: v for k, v in GIU.items() if k != "JAVIS_STATE_DIR"})

check("ADMIN_PASSWORD là khoá riêng", child_env.is_own_secret("JAVIS_ADMIN_PASSWORD"))
check("ORG_POOL_TOKEN là khoá riêng", child_env.is_own_secret("JAVIS_ORG_POOL_TOKEN"))
check("JAVIS_ROLE không phải khoá", not child_env.is_own_secret("JAVIS_ROLE"))
check("OPENAI_API_KEY không phải khoá RIÊNG", not child_env.is_own_secret("OPENAI_API_KEY"))

env = child_env.for_engine()
check("for_engine bỏ khoá riêng", not any(k in env for k in BI_MAT))
check("for_engine giữ khoá người dùng + PATH",
      env.get("OPENAI_API_KEY") == "sk-user" and env.get("JAVIS_ROLE") == "tenant" and "PATH" in env)
check("blanked → rỗng đúng 3 tên", child_env.blanked() == {k: "" for k in BI_MAT})

import grok_cli  # noqa: E402
g = grok_cli._moi_truong()
check("grok: không khoá riêng, vẫn tắt autoupdate",
      not any(k in g for k in BI_MAT) and g.get("GROK_DISABLE_AUTOUPDATER") == "1")

import copilot_cli  # noqa: E402
check("copilot: không khoá riêng", not any(k in copilot_cli._moi_truong_cli({}) for k in BI_MAT))

import claude_sdk_engine  # noqa: E402
try:
    opts = claude_sdk_engine.ClaudeSDK(tag="env-test")._options()
    oe = getattr(opts, "env", None) or {}
    check("claude SDK: khoá riêng thành rỗng", all(oe.get(k) == "" for k in BI_MAT))
    check("claude SDK: không đè khoá người dùng thành rỗng", oe.get("OPENAI_API_KEY", "x") != "")
except ImportError as e:
    print(f"SKIP claude SDK: {e}")


async def _mcp_env():
    import mcp_client
    out = os.path.join(os.environ["JAVIS_STATE_DIR"], "mcp-env.json")
    code = f"import os,json;open({out!r},'w').write(json.dumps(dict(os.environ)))"
    s = mcp_client.McpStdioSession(sys.executable, ["-c", code], env={"MY_MCP_KEY": "abc"}, label="t")
    await asyncio.wait_for(s.start(), 15)
    await asyncio.wait_for(s.proc.wait(), 15)
    with open(out, encoding="utf-8") as f:
        return json.load(f)


me = asyncio.run(_mcp_env())
check("MCP stdio (spawn thật): không khoá riêng", not any(k in me for k in BI_MAT))
check("MCP stdio: vẫn nhận env riêng của kết nối + khoá người dùng",
      me.get("MY_MCP_KEY") == "abc" and me.get("OPENAI_API_KEY") == "sk-user")

# Codex / Antigravity: Popen lượt chạy thật phải truyền env đã lọc
for f in ("claude_cli.py", "antigravity_cli.py"):
    src = open(os.path.join(SERVER, f), encoding="utf-8").read()
    check(f"{f}: Popen lượt chạy dùng child_env", "env=child_env.for_engine()" in src)

if fails:
    raise SystemExit(f"{len(fails)} FAIL: {fails}")
print("ALL PASS")
