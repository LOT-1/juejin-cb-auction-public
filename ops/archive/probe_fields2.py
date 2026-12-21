# -*- coding: utf-8 -*-
"""继续反推：账户名与初始资金的字段名。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'

KEYS = ['account_title', 'accountTitle', 'nickname', 'alias', 'remark', 'display_name',
        'label', 'account_label', 'acc_name', 'account', 'account_alias',
        'init_capital', 'init_amount', 'initial_asset', 'init_balance', 'capital',
        'init_money', 'money', 'balance', 'init_nav', 'asset',
        'pwd', 'passwd', 'account_password', 'sec_types', 'exchanges', 'trade_password']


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
