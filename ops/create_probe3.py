# -*- coding: utf-8 -*-
"""试 engineId 变体：看是否走另一个引擎配额。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'


def post(body):
    req = urllib.request.Request(
        G + '/v5/term/account/create-account',
        data=json.dumps(body).encode(), method='POST',
        headers={'Authorization': 'Bearer ' + T, 'Content-Type': 'application/json'})
    try:
        r = urllib.request.urlopen(req, timeout=25)
        return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


for eng in ['paper', 'sim', 'simulation', 'live-sim']:
    body = {'service_orgcode': 'eastmoney', 'channel_id': 'gm-broker-1',
            'ext_properties': {'engineId': eng, 'initCash': '1000000'},
            'account': {'title': '03转债-ST'}}
    st, txt = post(body)
    print(eng, st, txt[:200])
    if st == 200 and '"code":0' in txt.replace(' ', ''):
        break
