# -*- coding: utf-8 -*-
"""试删 2024 年遗留的东财空仿真号（两个），摸索参数命名。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'
ACC = ('0000000c-0000-4000-8000-00000000000c', 'eastmoney-bus-simu')


def post(path, body):
    req = urllib.request.Request(
        G + path, data=json.dumps(body).encode(), method='POST',
        headers={'Authorization': 'Bearer ' + T, 'Content-Type': 'application/json'})
    try:
        r = urllib.request.urlopen(req, timeout=20)
        return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


VARIANTS = [
    {'serviceOrgcode': ACC[1], 'accountId': ACC[0]},
    {'service_orgcode': ACC[1], 'account_id': ACC[0]},
    {'service_orgcode': ACC[1], 'accountId': ACC[0]},
    {'serviceOrgcode': ACC[1], 'account_id': ACC[0]},
    {'org_code': ACC[1], 'account_id': ACC[0]},
]

for body in VARIANTS:
    st, txt = post('/v5/term/account/delete-account', body)
    try:
        msg = json.loads(txt).get('message', txt)
    except Exception:
        msg = txt
    print(list(body.keys()), st, msg[:120])
