"""gemini_resolve_model: Google ngừng 2.5-flash với user mới → đổi sang 3.6-flash.

Chạy: .venv/bin/python tests/python/test_gemini_resolve_model.py
"""
import tempfile
import os

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-gemini-map-"))

from _paths import SERVER  # noqa: E402,F401
import engine  # noqa: E402

fails = []


def check(name, cond):
    print(("PASS: " if cond else "FAIL: ") + name)
    if not cond:
        fails.append(name)


check("mặc định trống", engine.gemini_resolve_model(None) == "gemini-3.6-flash")
check("mặc định ''", engine.gemini_resolve_model("") == "gemini-3.6-flash")
check("2.5-flash → 3.6", engine.gemini_resolve_model("gemini-2.5-flash") == "gemini-3.6-flash")
check("models/ prefix",
      engine.gemini_resolve_model("models/gemini-2.5-flash") == "gemini-3.6-flash")
check("2.5-pro → 3.1-pro-preview",
      engine.gemini_resolve_model("gemini-2.5-pro") == "gemini-3.1-pro-preview")
check("giữ 3.6-flash", engine.gemini_resolve_model("gemini-3.6-flash") == "gemini-3.6-flash")
check("4-argon → 4-carbon (Google API)",
      engine.gemini_resolve_model("gemini-4-argon") == "gemini-4-carbon")

# OpenRouter đã gỡ google/gemini-2.5-* và 2.0-flash-001 → lượt hỏng nếu gửi nguyên
orm = engine.openrouter_resolve_model
check("OR trống → mặc định", orm(None) == "openai/gpt-4o-mini" and orm("") == "openai/gpt-4o-mini")
check("OR 2.5-flash → 3.6", orm("google/gemini-2.5-flash") == "google/gemini-3.6-flash")
check("OR 2.5-pro → 3.1-pro-preview", orm("google/gemini-2.5-pro") == "google/gemini-3.1-pro-preview")
check("OR 2.0-flash-001 → 3.6", orm("google/gemini-2.0-flash-001") == "google/gemini-3.6-flash")
check("OR giữ đuôi :nitro", orm("google/gemini-2.5-flash:nitro") == "google/gemini-3.6-flash:nitro")
check("OR giữ :free", orm("google/gemini-2.5-flash:free") == "google/gemini-2.5-flash:free")
check("OR giữ 4-argon (Vertex còn chạy)", orm("google/gemini-4-argon") == "google/gemini-4-argon")
check("OR giữ 2.5-flash-lite (còn trên OR)", orm("google/gemini-2.5-flash-lite") == "google/gemini-2.5-flash-lite")
check("OR hãng khác đi thẳng", orm("anthropic/claude-3.5-sonnet") == "anthropic/claude-3.5-sonnet")


async def _meta_model():
    gen = engine.openrouter_chat_with_mcp("k", "google/gemini-2.5-flash", [], "off", [], None)
    ev = await gen.__anext__()
    await gen.aclose()
    return ev.get("model")


import asyncio  # noqa: E402

check("OR chat_with_mcp gửi model đã đổi", asyncio.run(_meta_model()) == "google/gemini-3.6-flash")

# Antigravity: Pro / Flash không effort → slug Flash+High|Medium|Low
check("agy trống giữ rỗng", engine.antigravity_resolve_model("") == "")
check("agy None giữ rỗng", engine.antigravity_resolve_model(None) == "")
check("agy pro-preview → 3.8-flash-high",
      engine.antigravity_resolve_model("gemini-3.1-pro-preview") == "gemini-3.8-flash-high")
check("agy bare 3.6-flash → medium",
      engine.antigravity_resolve_model("gemini-3.6-flash") == "gemini-3.6-flash-medium")
check("agy giữ 3.8-flash-high",
      engine.antigravity_resolve_model("gemini-3.8-flash-high") == "gemini-3.8-flash-high")

# Antigravity: slug đã có effort → không truyền --effort (tránh conflicts với --model)
import antigravity_cli as agy  # noqa: E402

check("agy model_da_co_effort medium", agy.model_da_co_effort("gemini-3.8-flash-medium"))
check("agy model_da_co_effort high", agy.model_da_co_effort("gemini-3.8-flash-high"))
check("agy bare flash chưa có effort", not agy.model_da_co_effort("gemini-3.8-flash"))
check("agy co_effort bỏ qua khi model đã có suffix",
      agy.co_effort("low", "gemini-3.8-flash-medium") == [])

if fails:
    raise SystemExit(f"{len(fails)} FAIL: {fails}")
print("ALL PASS")
