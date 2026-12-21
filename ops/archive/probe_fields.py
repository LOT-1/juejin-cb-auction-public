# -*- coding: utf-8 -*-
"""逐个试字段名，靠 unknown field 报错反推 proto 字段。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'

KEYS = ['service_orgcode', 'serviceOrgcode', 'orgcode', 'org_code',
        'channel_id', 'channelId', 'channel',
        'account_name', 'accountName', 'name',
        'init_cash', 'initCash', 'initial_cash', 'cash',
        'engine_id', 'engineId', 'engine',
        'account_type', 'accountType', 'type',
        'password', 'credential', 'ext_properties', 'extProperties']


def post(body):
    req = urllib.request.Request(
        G + '/v5/term/account/create-account',
        data=json.dumps(body).encode(), method='POST',
        headers={'Authorization': 'Bearer ' + T, 'Content-Type': 'application/json'})
    try:
        r = urllib.request.urlopen(req, timeout=15)
        return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


for k in KEYS:
    st, txt = post({k: ''})
    try:
        msg = json.loads(txt).get('message', txt)
    except Exception:
        msg = txt
    print('%-18s %s  %s' % (k, st, msg[:110]))
