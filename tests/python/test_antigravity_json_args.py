"""Antigravity làm hỏng mảng lồng trong tham số MCP. Hub phải nhận lại chuỗi JSON.

    python tests/python/test_antigravity_json_args.py
"""
from _paths import SERVER  # noqa: F401
import asyncio
import json
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-agy-json-")

import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import tool_schema  # noqa: E402

SHEET = {
    "type": "object",
    "properties": {
        "spreadsheet_id": {"type": "string"},
        "values": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
}
RUN = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "args": {"type": "object", "description": "Tham số tool (object)"},
    },
}


def test_schema_turns_nested_fields_into_json_text():
    got = tool_schema.for_antigravity(SHEET)
    assert got["properties"]["spreadsheet_id"]["type"] == "string"
    assert got["properties"]["tags"]["type"] == "array"
    assert got["properties"]["values"]["type"] == "string"
    run = tool_schema.for_antigravity(RUN)
    assert run["properties"]["args"]["type"] == "string"
    assert run["properties"]["name"]["type"] == "string"
    assert SHEET["properties"]["values"]["type"] == "array"


def test_restore_reads_json_text_and_rejects_corruption():
    args, err = tool_schema.restore_antigravity_args(SHEET, {
        "spreadsheet_id": "abc",
        "values": "[[\"a\",\"b\"],[\"c\",\"d\"]]",
        "tags": ["x"],
    })
    assert err == ""
    assert args["values"] == [["a", "b"], ["c", "d"]]
    assert args["tags"] == ["x"]

    kept, err = tool_schema.restore_antigravity_args(SHEET, {"values": [["a"]]})
    assert err == "" and kept["values"] == [["a"]]

    bad, err = tool_schema.restore_antigravity_args(SHEET, {"values": [True]})
    assert err.startswith("ERROR:") and "values" in err

    parsed, err = tool_schema.restore_antigravity_args(RUN, {
        "name": "sheets__update",
        "args": "{\"values\":[[\"a\"]]}",
    })
    assert err == "" and parsed["args"] == {"values": [["a"]]}


def test_hub_restores_before_calling_the_tool(monkeypatch):
    seen = {}

    async def discover(*a, **kw):
        async def call(arguments):
            seen["args"] = arguments
            return "OK"
        return ([{"fn": "sheets__update", "description": "ghi", "schema": SHEET}],
                {"sheets__update": {"call": call}})

    monkeypatch.setattr(mcp_hub, "discover_all", discover)
    monkeypatch.setattr(mcp_client, "call_route",
                        lambda route, name, arguments: route[name]["call"](arguments))

    listed = asyncio.run(mcp_hub._handle_one(
        {"id": 1, "method": "tools/list"}, "full", gemini_schema=True))
    props = listed["result"]["tools"][0]["inputSchema"]["properties"]
    assert props["values"]["type"] == "string" and props["tags"]["type"] == "array"

    plain = asyncio.run(mcp_hub._handle_one(
        {"id": 2, "method": "tools/list"}, "full", gemini_schema=False))
    assert plain["result"]["tools"][0]["inputSchema"]["properties"]["values"]["type"] == "array"

    ok = asyncio.run(mcp_hub._handle_one({
        "id": 3, "method": "tools/call",
        "params": {"name": "sheets__update", "arguments": {
            "spreadsheet_id": "abc", "values": "[[\"a\",\"b\"]]"}},
    }, "full", gemini_schema=True))
    assert ok["result"]["isError"] is False
    assert seen["args"]["values"] == [["a", "b"]]

    bad = asyncio.run(mcp_hub._handle_one({
        "id": 4, "method": "tools/call",
        "params": {"name": "sheets__update", "arguments": {"values": [True]}},
    }, "full", gemini_schema=True))
    assert bad["result"]["isError"] is True
    assert seen["args"]["values"] == [["a", "b"]]


def test_search_result_tells_antigravity_to_send_json_text():
    raw = json.dumps({"tools": [{"name": "sheets__update", "schema": SHEET}],
                      "goi_the_nao": "cũ"}, ensure_ascii=False)
    out = json.loads(mcp_hub._antigravity_search_result(raw))
    assert out["tools"][0]["schema"]["properties"]["values"]["type"] == "string"
    assert "chuỗi JSON" in out["goi_the_nao"]


if __name__ == "__main__":
    import sys
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
