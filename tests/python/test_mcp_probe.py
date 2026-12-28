"""Probe an MCP link before it is saved: open, wants a sign-in, or wants an API key (server/mcp_probe.py).

    python tests/run.py mcp_probe      (no network: httpx answers from a fake transport)
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import sys

import httpx

import mcp_probe
import oauth_mcp

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


def handler(req: httpx.Request) -> httpx.Response:
    host = req.url.host
    if host == "open.example":
        body = {"jsonrpc": "2.0", "id": 1, "result": {"serverInfo": {"name": "context7", "title": "Context7 Docs"}}}
        return httpx.Response(200, text="event: message\ndata: " + json.dumps(body) + "\n\n",
                              headers={"content-type": "text/event-stream"})
    if host in ("oauth.example", "key.example"):
        if req.headers.get("authorization") == "Bearer good":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {}})
        return httpx.Response(401)
    return httpx.Response(404)


_real = httpx.AsyncClient
mcp_probe.httpx.AsyncClient = lambda **kw: _real(transport=httpx.MockTransport(handler), **kw)


async def _offers(url):
    return "oauth.example" in url


oauth_mcp.offers_sign_in = _offers

run = lambda url, key="": asyncio.run(mcp_probe.probe_mcp(url, key))  # noqa: E731

r = run("https://open.example/mcp")
check("a server that answers initialize is open, named from its serverInfo",
      r["kind"] == "open" and r["name"] == "Context7 Docs" and r["status"] == 200, r)
r = run("https://oauth.example/mcp")
check("401 with OAuth metadata wants a sign-in", r["kind"] == "oauth" and r["status"] == 401, r)
r = run("https://key.example/mcp")
check("401 without OAuth wants an API key", r["kind"] == "key", r)
r = run("https://key.example/mcp", "bad")
check("a refused key says the key was refused, never sends to a sign-in", r["kind"] == "key" and r["error"], r)
r = run("https://key.example/mcp", "Bearer good")
check("a good key (pasted with its Bearer prefix) opens it", r["kind"] == "open", r)
r = run("https://mcp.nothere.example/mcp")
check("anything else is unknown and keeps the name from the host",
      r["kind"] == "unknown" and r["name"] == "nothere.example" and "404" in r["error"], r)
check("a link that is not http(s) is refused", run("javascript:alert(1)")["ok"] is False)
check("looks_unauthorized reads a 401 error", oauth_mcp.looks_unauthorized("HTTP 401 Unauthorized")
      and not oauth_mcp.looks_unauthorized("HTTP 404"))

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nOK - test_mcp_probe: all passed")
