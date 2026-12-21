# -*- coding: utf-8 -*-
"""探测 create-account 接口的必填字段（只发空体，不建号）。"""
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
        r = urllib.request.urlopen(req, timeout=20)
        return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


for body in ({}, {'title': 'probe-only'}):
    st, txt = post(body)
    print(st, txt[:500])
