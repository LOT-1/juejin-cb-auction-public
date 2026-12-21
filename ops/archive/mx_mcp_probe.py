# coding=utf-8
"""妙想 MCP (mx-ds-mcp) 最小客户端：初始化、列工具、调用工具。"""
import json
import os
import sys
import uuid

import requests

URL = 'https://mxapi.eastmoney.com/mxds/mcp'
KEY = os.environ.get('EM_API_KEY', '').strip()
if not KEY:
    print('NO_KEY')
    sys.exit(2)


def _headers(session_id=None):
    h = {
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/event-stream',
        'em_api_key': KEY,
    }
    if session_id:
        h['Mcp-Session-Id'] = session_id
        h['MCP-Protocol-Version'] = '2025-06-18'
    return h


def _read(resp):
    ctype = (resp.headers.get('content-type') or '').lower()
    if 'text/event-stream' in ctype:
        data = []
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw:
                if data:
                    break
                continue
            line = raw.decode('utf-8') if isinstance(raw, bytes) else raw
            if line.startswith('data:'):
                data.append(line[5:].lstrip())
        text = '\n'.join(data).strip()
        if not text:
            return None
        return json.loads(text)
    text = resp.text.strip()
    if not text:
        return None
    return json.loads(text)


def post(payload, session_id=None, timeout=120):
    r = requests.post(URL, headers=_headers(session_id), json=payload,
                      timeout=timeout, stream=True)
    if r.status_code >= 400:
        return {'http_status': r.status_code, 'body': r.text[:500]}
    msg = _read(r)
    return {'msg': msg, 'session_id': r.headers.get('Mcp-Session-Id')}


def main():
    init = {
        'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
        'params': {
            'protocolVersion': '2025-06-18',
            'capabilities': {},
            'clientInfo': {'name': 'doubao-quant-research', 'version': '1.0'},
        },
    }
    r = post(init)
    print('INIT', json.dumps(r, ensure_ascii=False)[:500])
    session = r.get('session_id') or ''
    msg = r.get('msg') or {}
    if not session:
        print('NO_SESSION_HEADER_CONTINUE')
    # initialized notification
    try:
        requests.post(URL, headers=_headers(session),
                      json={'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                      timeout=30, stream=True)
    except Exception as exc:
        print('INIT_NOTE_ERR', exc)
    lst = post({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}}, session)
    tools = (((lst.get('msg') or {}).get('result') or {}).get('tools') or [])
    print('TOOL_NAMES', [t.get('name') for t in tools])
    print('TOOLS', json.dumps(lst, ensure_ascii=False)[:5000])


if __name__ == '__main__':
    main()
