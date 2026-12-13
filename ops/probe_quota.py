# -*- coding: utf-8 -*-
"""查配额/权限类接口是否存在。"""
import json
import urllib.error
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'
PATHS = ['/v5/term/account/quota', '/v5/term/account/limit', '/v5/term/account/privilege',
         '/v5/term/account/info', '/v5/term/account/config', '/v5/term/account/service-orgs',
         '/v5/term/account/brokers', '/v5/term/account/account-limit']

for p in PATHS:
    try:
        r = urllib.request.urlopen(urllib.request.Request(
            G + p, headers={'Authorization': 'Bearer ' + T}), timeout=10)
        print(p, r.status, r.read().decode('utf-8', 'replace')[:250])
    except urllib.error.HTTPError as e:
        print(p, 'HTTP', e.code)
    except Exception as e:
        print(p, 'ERR', str(e)[:60])
