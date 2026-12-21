# -*- coding: utf-8 -*-
"""试不同 service_orgcode，找有独立配额、能交易的通道。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'

COMBOS = [
    ('gm', 'gm-broker-1'),
    ('juejin', 'gm-broker-1'),
    ('goldminer', 'gm-broker-1'),
    ('emgm', 'gm-broker-1'),
    ('eastmoney-bus-simu', '00000021-0000-4000-8000-000000000021'),
]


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


for org, ch in COMBOS:
    body = {
        'service_orgcode': org,
        'channel_id': ch,
        'ext_properties': {'engineId': 'simulate', 'initCash': '1000000'},
        'account': {'title': '03转债-ST'},
    }
    st, txt = post(body)
    print(org, ch, st, txt[:220])
    if st == 200 and '"code":0' in txt.replace(' ', ''):
        print('CREATED', org, ch)
        break
