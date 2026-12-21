# -*- coding: utf-8 -*-
"""换通道试建：掘金仿真可能有多个通道，配额可能分开。"""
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


for ch in ['gm-broker-2', 'gm-broker-3', 'gm-broker-4', 'gm-broker-5']:
    body = {
        'service_orgcode': 'eastmoney',
        'channel_id': ch,
        'ext_properties': {'engineId': 'simulate', 'initCash': '1000000'},
        'account': {'title': '03转债-ST'},
    }
    st, txt = post(body)
    print(ch, st, txt[:220])
    if st == 200 and '"code":0' in txt.replace(' ', ''):
        print('CREATED with', ch)
        break
