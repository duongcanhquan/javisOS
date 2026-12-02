"""Anthropic thinking-binding helpers (port upstream 2026-12-02).

    python tests/run.py thinking_binding
"""
from _paths import SERVER  # noqa: E402,F401
import engine

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        _fails.append(name)


def main_test():
    check("beta constant", engine.THINKING_BINDING_BETA.startswith("thinking-binding-controls-"))

    payload = {"thinking": {"type": "adaptive", "display": "summarized"}}
    beta = engine._anthropic_thinking_binding(payload, "claude-opus-5-5")
    check("adaptive gets drop_block + beta", beta == engine.THINKING_BINDING_BETA)
    check("payload has drop_block",
          (payload.get("thinking") or {}).get("block_binding", {}).get("prefix_mismatch_behavior") == "drop_block")

    budget = {"thinking": {"type": "enabled", "budget_tokens": 2000}}
    check("extended thinking gets no beta", engine._anthropic_thinking_binding(budget, "claude-sonnet-4-5") == "")

    always = {}
    beta2 = engine._anthropic_thinking_binding(always, "claude-sonnet-5-5")
    check("always-on model without thinking field still gets adaptive+beta", beta2 == engine.THINKING_BINDING_BETA)

    hdr = engine._with_beta({"x-api-key": "k"}, engine.THINKING_BINDING_BETA)
    check("with_beta sets header", hdr.get("anthropic-beta") == engine.THINKING_BINDING_BETA)
    hdr2 = engine._with_beta({"anthropic-beta": "fast-mode"}, "other")
    check("with_beta appends", hdr2.get("anthropic-beta") == "fast-mode,other")

    check("bound elsewhere detects phrase",
          engine._thinking_bound_elsewhere(
              400, "thinking block is bound to a different conversation"))
    check("bound elsewhere ignores other 400", not engine._thinking_bound_elsewhere(400, "invalid max_tokens"))
    check("binding refused detects beta name",
          engine._binding_refused(400, f"unknown beta {engine.THINKING_BINDING_BETA}"))
    check("binding refused ignores history mismatch",
          not engine._binding_refused(400, "bound to a different conversation and block_binding"))

    conv = [
        {"role": "assistant", "content": [
            {"type": "thinking", "thinking": "x", "signature": "s"},
            {"type": "text", "text": "hi"},
            {"type": "tool_use", "id": "1", "name": "t", "input": {}},
        ]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "ok"}]},
    ]
    n = engine._strip_thinking(conv)
    check("strip removes one thinking block", n == 1)
    types = [b["type"] for b in conv[0]["content"]]
    check("text and tool_use remain", types == ["text", "tool_use"], str(types))

    only_think = [{"role": "assistant", "content": [{"type": "thinking", "thinking": "x"}]}]
    check("strip leaves all-thinking turn alone", engine._strip_thinking(only_think) == 0)


def test_thinking_binding():
    main_test()
    assert not _fails, _fails


if __name__ == "__main__":
    main_test()
    print(("\nFAILED: " + ", ".join(_fails)) if _fails else "\nAll passed")
    raise SystemExit(1 if _fails else 0)
