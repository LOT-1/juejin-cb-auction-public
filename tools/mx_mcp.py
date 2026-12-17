#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal Streamable-HTTP MCP client for 妙想 MCP (mx-ds-mcp).

Usage:
  set EM_API_KEY=...   (PowerShell: $env:EM_API_KEY="...")
  python mx_mcp.py tools
  python mx_mcp.py call <tool_name> '<json_args>'
  python mx_mcp.py list-tools-json

The API key is read from the environment and never written to disk.
"""
import json
import os
import sys
import requests

# 2026-12-17 09:21：本机开启 Clash 系统代理（127.0.0.1:7890）后 requests 会默认走它，
# mxapi.eastmoney.com 报 TLS EOF（ProxyError），preopen 连续失败；东财接口直连可通，
# 固定用 trust_env=False 的 Session，不吃系统代理 / 环境变量代理。
_SESS = requests.Session()
_SESS.trust_env = False

URL = "https://mxapi.eastmoney.com/mxds/mcp"
KEY = os.environ.get("EM_API_KEY", "").strip()
if not KEY:
    raise SystemExit("EM_API_KEY is not set")

HEADERS = {
    "em_api_key": KEY,
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


def _parse(resp):
    ctype = resp.headers.get("content-type", "")
    text = resp.text
    if "text/event-stream" in ctype:
        datas = []
        buf = []
        for line in text.splitlines():
            if line.startswith("data:"):
                buf.append(line[5:].strip())
            elif line.strip() == "" and buf:
                datas.append("\n".join(buf))
                buf = []
        if buf:
            datas.append("\n".join(buf))
        for d in datas:
            try:
                return json.loads(d)
            except Exception:
                continue
        raise RuntimeError("no JSON in SSE response: " + text[:400])
    try:
        return resp.json()
    except Exception:
        raise RuntimeError("bad JSON response: " + text[:400])


def rpc(method, params=None, req_id=1, notify=False):
    body = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        body["params"] = params
    if not notify:
        body["id"] = req_id
    r = _SESS.post(URL, headers=HEADERS, json=body, timeout=90)
    sid = r.headers.get("mcp-session-id")
    if sid:
        HEADERS["Mcp-Session-Id"] = sid
    if r.status_code >= 400:
        raise RuntimeError("HTTP %s: %s" % (r.status_code, r.text[:500]))
    if r.status_code == 202 or not r.text.strip():
        return {}
    return _parse(r)


def init():
    res = rpc(
        "initialize",
        {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "doubao-work", "version": "1.0"},
        },
    )
    rpc("notifications/initialized", {}, notify=True)
    return res


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tools"
    init()
    if cmd == "tools":
        res = rpc("tools/list", {}, req_id=2)
        tools = res.get("result", {}).get("tools", [])
        for t in tools:
            print(t.get("name"), "-", (t.get("description") or "")[:80])
            schema = t.get("inputSchema") or {}
            props = schema.get("properties") or {}
            print("  args:", ", ".join(props.keys()))
    elif cmd == "list-tools-json":
        res = rpc("tools/list", {}, req_id=2)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif cmd == "call":
        name = sys.argv[2]
        args = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
        res = rpc("tools/call", {"name": name, "arguments": args}, req_id=3)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        raise SystemExit("unknown command: " + cmd)


if __name__ == "__main__":
    main()
