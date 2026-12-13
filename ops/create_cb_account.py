# -*- coding: utf-8 -*-
"""尝试按现有账户的结构建一个掘金仿真账户。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'

BODY = {
    'service_orgcode': 'eastmoney',
    'channel_id': 'gm-broker-1',
    'ext_properties': {'engineId': 'simulate', 'initCash': '1000000'},
    'account': {'title': '03转债-ST', 'account_name': '03转债-ST'},
}


def post(path, body):
    req = urllib.request.Request(
        G + path, data=json.dumps(body).encode(), method='POST',
        headers={'Authorization': 'Bearer ' + T, 'Content-Type': 'application/json'})
    try:
        r = urllib.request.urlopen(req, timeout=30)
        return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


st, txt = post('/v5/term/account/create-account', BODY)
print(st, txt[:600])
