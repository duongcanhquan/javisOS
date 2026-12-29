"""Tool schemas in the shape Gemini accepts.

Gemini answers 400 for the WHOLE turn ("...items: missing field") when any array of any tool says nothing about its
items, and every tool goes out with every request, so one connector is enough to break every answer. Many MCP servers
leave `items` out. Found and first fixed in PR #2311 by Linh Nguyen.

Only a Gemini model gets the filled copy: there `items` becomes a string, the one shape it always takes. Every other
model keeps the schema as the connector wrote it, because "a list of anything" says more than "a list of strings".
"""
from __future__ import annotations

import json
from typing import Any

# Where a JSON schema holds other schemas. Anything else (`default`, `enum`, `examples`) is data, never touched.
_ONE = ("items", "additionalProperties", "not", "if", "then", "else", "contains", "propertyNames")
_LIST = ("anyOf", "oneOf", "allOf", "prefixItems")
_MAP = ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas")


def for_gemini(schema: Any) -> Any:
    """A copy of one JSON schema in which every array names its items."""
    if not isinstance(schema, dict):
        return schema
    out = dict(schema)
    for key in _ONE:
        if isinstance(out.get(key), dict):
            out[key] = for_gemini(out[key])
    for key in _LIST:
        if isinstance(out.get(key), list):
            out[key] = [for_gemini(x) for x in out[key]]
    for key in _MAP:
        if isinstance(out.get(key), dict):
            out[key] = {name: for_gemini(x) for name, x in out[key].items()}
    kinds = out.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    if any(isinstance(k, str) and k.lower() == "array" for k in kinds) and not (isinstance(out.get("items"), dict) and out["items"]):
        out["items"] = {"type": "string"}
    return out


_JSON_HINT = " Chuỗi JSON. Antigravity làm hỏng mảng và object lồng nhau nếu gửi thẳng."


def _kind(schema: Any) -> str:
    if not isinstance(schema, dict):
        return ""
    kinds = schema.get("type")
    if isinstance(kinds, list):
        kinds = next((k for k in kinds if k and k != "null"), "")
    return str(kinds or "").lower()


def _nested_array(schema: dict) -> bool:
    items = schema.get("items")
    if not isinstance(items, dict) or not items:
        return True
    kind = _kind(items)
    return kind in ("", "array", "object")


def needs_json_text(schema: Any) -> bool:
    """True khi tham số là object, hoặc mảng chứa mảng/object.

    Antigravity gọi tool MCP qua `call_mcp_tool`, và `Arguments` ở đó không có schema.
    Mảng lồng và object lồng bị đổi thành `[true]`, `[null]` hoặc `null`. Chuỗi thì đi qua nguyên.
    Mảng chữ hoặc số giữ nguyên: các lời gọi đó vốn đã tới nơi đủ.
    """
    if not isinstance(schema, dict):
        return False
    kind = _kind(schema)
    if kind == "object":
        return True
    return kind == "array" and _nested_array(schema)


def for_antigravity(schema: Any) -> Any:
    """Bản schema gửi cho Antigravity: object và mảng lồng thành chuỗi JSON."""
    if not isinstance(schema, dict):
        return schema
    out = dict(schema)
    props = out.get("properties")
    if isinstance(props, dict):
        wired = {}
        for name, sub in props.items():
            if needs_json_text(sub):
                desc = ""
                if isinstance(sub, dict):
                    desc = str(sub.get("description") or "")
                wired[name] = {"type": "string", "description": (desc + _JSON_HINT).strip()}
            else:
                wired[name] = sub
        out["properties"] = wired
    return out


def _shape_ok(schema: dict, value: Any) -> bool:
    kind = _kind(schema)
    if kind == "object":
        return isinstance(value, dict)
    if kind == "array":
        if not isinstance(value, list):
            return False
        items = schema.get("items") if isinstance(schema.get("items"), dict) else {}
        item_kind = _kind(items)
        if item_kind == "array":
            return all(isinstance(x, list) for x in value)
        if item_kind == "object":
            return all(isinstance(x, dict) for x in value)
        if not item_kind:
            return all(isinstance(x, (list, dict)) for x in value) if value else True
        return True
    return True


def restore_antigravity_args(schema: Any, args: Any) -> tuple[Any, str]:
    """Đổi lại chuỗi JSON Antigravity gửi, theo schema gốc. Trả (args, lỗi).

    Lỗi khác rỗng thì không được gọi tool: dữ liệu đã hỏng, gọi tiếp có thể ghi sai.
    """
    if not isinstance(args, dict) or not isinstance(schema, dict):
        return args, ""
    props = schema.get("properties")
    if not isinstance(props, dict):
        return args, ""
    out = dict(args)
    for name, sub in props.items():
        if name not in out or not needs_json_text(sub):
            continue
        val = out[name]
        if isinstance(val, str):
            text = val.strip()
            if not text:
                return args, f"ERROR: '{name}' đang rỗng. Gửi '{name}' dạng chuỗi JSON."
            try:
                parsed = json.loads(text)
            except (ValueError, TypeError):
                return args, f"ERROR: '{name}' không phải chuỗi JSON hợp lệ."
            if not _shape_ok(sub, parsed):
                return args, f"ERROR: '{name}' JSON không đúng kiểu tool cần."
            out[name] = parsed
        elif not _shape_ok(sub, val):
            return args, (f"ERROR: Antigravity làm hỏng tham số '{name}'. "
                          f"Gọi lại và gửi '{name}' dạng chuỗi JSON, ví dụ \"[[\\\"a\\\"]]\".")
    return out, ""


def is_gemini(label: Any, model: Any) -> bool:
    """Does this request end at Google's Gemini: its own API, or a Gemini model behind another provider (OpenRouter,
    Ollama Cloud, a custom endpoint), which passes the schema through?"""
    return str(label or "") == "Gemini" or "gemini" in str(model or "").lower()
