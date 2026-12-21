# -*- coding: utf-8 -*-
"""打印账户的完整结构，便于定位可删的空号。"""
import json
import urllib.request

T = 'REDACTED_EMGM_TOKEN'
G = 'http://127.0.0.1:7002'

d = json.loads(urllib.request.urlopen(
    urllib.request.Request(G + '/v5/term/account/accounts',
                          headers={'Authorization': 'Bearer ' + T}), timeout=20
).read().decode('utf-8', 'replace'))
rows = d.get('data') or []
print('count', len(rows))
for it in rows:
    a = it.get('account', {})
    c = it.get('channel', {})
    print(json.dumps({
        'title': a.get('title'), 'id': a.get('account_id'),
        'org': it.get('service_orgcode'), 'channel': c.get('channel_id'),
        'channel_title': c.get('title'), 'ext': it.get('ext_properties'),
        'created': a.get('created_at'),
    }, ensure_ascii=False))
