"""Hợp đồng connector Omicall: đọc tổng đài thật, mặc định Chỉ đọc.

    python tests/run.py omicall_mcp
"""
from __future__ import annotations

import json
import sys

from _paths import ROOT, SERVER  # noqa: E402,F401
import mcp_catalog  # noqa: E402

_fails: list[str] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    print(("ok   " if cond else "FAIL ") + name + (("  [" + extra + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


catalog = json.loads((ROOT / "system" / "mcp-catalog.json").read_text(encoding="utf-8"))
ids = [c.get("id") for c in catalog.get("connectors", [])]
check("catalog có connector omicall", "omicall" in ids, str(ids))

omi = next((c for c in catalog.get("connectors", []) if c.get("id") == "omicall"), None)
check("đọc được khuôn omicall", omi is not None)
if omi is None:
    print("FAILED:", ", ".join(_fails))
    sys.exit(1)

check("chạy stdio bằng npx", omi.get("transport") == "stdio" and omi.get("command") == "npx")
check(
    "ghim bản omicall-mcp@1.6.0",
    omi.get("args") == ["-y", "omicall-mcp@1.6.0"],
    str(omi.get("args")),
)
check("cần Node 18+", (omi.get("requires") or {}).get("node") == ">=18")
check("cô lập HOME để nhiều tài khoản không đè phiên", omi.get("isolate_home") is True)
check("mặc định Chỉ đọc", omi.get("default_perm") == "readonly")
check("không nhét credential vào url", not (omi.get("url") or ""))

fields = {f.get("key"): f for f in ((omi.get("auth") or {}).get("fields") or [])}
check("có ô domain", "domain" in fields and fields["domain"].get("env") == "OMICALL_DOMAIN")
check("có ô username", "username" in fields and fields["username"].get("env") == "OMICALL_USERNAME")
check("có ô password", "password" in fields and fields["password"].get("env") == "OMICALL_PASSWORD")
check("có ô api_key", "api_key" in fields and fields["api_key"].get("env") == "OMICALL_API_KEY")
check("username/password/api_key là tuỳ chọn để chọn một đường đăng nhập",
      fields.get("username", {}).get("optional") is True
      and fields.get("password", {}).get("optional") is True
      and fields.get("api_key", {}).get("optional") is True)

env_user = mcp_catalog.build_env(omi, {
    "domain": "cty-a",
    "username": "admin@cty.vn",
    "password": "secret",
})
check("build_env map username/password/domain",
      env_user.get("OMICALL_DOMAIN") == "cty-a"
      and env_user.get("OMICALL_USERNAME") == "admin@cty.vn"
      and env_user.get("OMICALL_PASSWORD") == "secret")
env_key = mcp_catalog.build_env(omi, {"domain": "cty-a", "api_key": "k-1"})
check("build_env map API key, không đẻ password rỗng",
      env_key.get("OMICALL_API_KEY") == "k-1" and "OMICALL_PASSWORD" not in env_key)
check("nạp sẵn nhóm tool đọc trạng thái",
      "callcenter" in str((omi.get("env") or {}).get("OMICALL_TOOLSETS", ""))
      and "ticket" in str((omi.get("env") or {}).get("OMICALL_TOOLSETS", ""))
      and "multichannel" in str((omi.get("env") or {}).get("OMICALL_TOOLSETS", "")))

check("search_calls là đọc", mcp_catalog.classify(omi, "search_calls") == "read")
check("get_call_detail là đọc", mcp_catalog.classify(omi, "get_call_detail") == "read")
check("search_tickets là đọc", mcp_catalog.classify(omi, "search_tickets") == "read")
check("search_conversations là đọc", mcp_catalog.classify(omi, "search_conversations") == "read")
check("get_current_account là đọc", mcp_catalog.classify(omi, "get_current_account") == "read")
check("create_ticket là ghi", mcp_catalog.classify(omi, "create_ticket") == "write")
check("click_to_call là nguy hiểm", mcp_catalog.classify(omi, "click_to_call") == "danger")
check("send_zalo_message là nguy hiểm", mcp_catalog.classify(omi, "send_zalo_message") == "danger")
check("invite_agent là nguy hiểm", mcp_catalog.classify(omi, "invite_agent") == "danger")
check("delete_ticket là nguy hiểm", mcp_catalog.classify(omi, "delete_ticket") == "danger")
check("resume_flow là nguy hiểm", mcp_catalog.classify(omi, "resume_flow") == "danger")
check("update_extension là nguy hiểm", mcp_catalog.classify(omi, "update_extension") == "danger")

check("có cảnh báo rủi ro", bool(omi.get("risk")))
check("validate bằng get_current_account",
      (omi.get("validate") or {}).get("tool") == "get_current_account")

guide = ((omi.get("auth") or {}).get("guide") or "")
check("guide nói Node.js", "Node" in guide)
check("guide nói email hoặc API key", "API key" in guide or "api key" in guide.lower())

doc = (ROOT / "docs" / "09-mcp-va-so-lieu.md").read_text(encoding="utf-8")
doc_en = (ROOT / "docs" / "en" / "09-connections-and-business-data.md").read_text(encoding="utf-8")
check("docs VI hướng dẫn Omicall", "Omicall" in doc or "OmiCall" in doc)
check("docs EN hướng dẫn Omicall", "Omicall" in doc_en or "OmiCall" in doc_en)

# isolate_home trỏ HOME vào thư mục riêng. Nếu thư mục chưa có, MCP stdio dễ chết lúc ghi phiên.
import os
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    os.environ["JAVIS_STATE_DIR"] = tmp
    (Path(tmp) / "mcp_servers.json").write_text('{"version": 2, "connections": []}', encoding="utf-8")
    for mod in ("mcp_store", "secrets_store", "config"):
        sys.modules.pop(mod, None)
    import mcp_store  # noqa: E402
    mcp_catalog.invalidate()
    cid, err = mcp_store.add_connection("omicall", {
        "fields": {"domain": "demo", "username": "a@b.c", "password": "x"},
        "label": "Omi thu",
    })
    check("thêm được kết nối omicall trên kho tạm", bool(cid) and not err, err)
    rows = [x for x in mcp_store.resolved(enabled_only=False) if x.get("connector_id") == "omicall"]
    home = ((rows[0].get("env") or {}).get("HOME") if rows else "") or ""
    check("resolved cô lập HOME", bool(home) and "omicall-" in home, home)
    check("HOME cô lập được tạo sẵn trên đĩa", bool(home) and Path(home).is_dir(), home)

if _fails:
    print("FAILED:", ", ".join(_fails))
    sys.exit(1)
print("ALL PASS")
