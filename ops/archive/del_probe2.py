# -*- coding: utf-8 -*-
"""再试：用主服务组织删遗留号；以及解绑/登出接口。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'
LEGACY = [('0000000c-0000-4000-8000-00000000000c', '00000021-0000-4000-8000-000000000021'),
          ('0000000d-0000-4000-8000-00000000000d', '00000022-0000-4000-8000-000000000022')]


def post(path, body):
    req = urllib.request.Request(
        G + path, data=json.dumps(body).encode(), method='POST',
        headers={'Authorization': 'Bearer ' + T, 'Content-Type': 'application/json'})
    try:
        r = urllib.request.urlopen(req, timeout=25)
        return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


CASES = []
for aid, ch in LEGACY:
    CASES.append(('/v5/term/account/delete-account',
                  {'service_orgcode': 'eastmoney', 'account_id': aid}))
    CASES.append(('/v5/term/account/delete-account',
                  {'channel_id': ch, 'account_id': aid}))
    CASES.append(('/v5/term/account/unbind-account',
                  {'account_id': aid}))

for path, body in CASES:
    st, txt = post(path, body)
    try:
        msg = json.loads(txt).get('message', txt)
    except Exception:
        msg = txt
    print(path.rsplit('/', 1)[-1], list(body.keys()), st, msg[:110])
