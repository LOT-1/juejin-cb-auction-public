# coding=utf-8
"""清掉两个占着配额、净值恒为 0 的东财仿真账号。

删号接口要求账户处于"断开"状态，否则报
    "交易账号不是断开状态 当前状态值:3"
东财这两个是本地 broker 建的，重启终端后没有凭证、显示未连接，
但平台侧状态仍是 3，所以要多试几轮：
    断开 -> 立刻删（同一次请求里连发）
"""
import json
import time
import urllib.request

TOKEN = 'REDACTED_EMGM_TOKEN'
GW = 'http://127.0.0.1:7002'
TARGETS = [
    ('REDACTED_ACCOUNT', '0000000c-0000-4000-8000-00000000000c', 'eastmoney-bus-simu'),
    ('REDACTED_ACCOUNT', '0000000d-0000-4000-8000-00000000000d', 'eastmoney-bus-simu'),
]


def post(path, body=None):
    data = json.dumps(body if body is not None else {}).encode('utf-8')
    req = urllib.request.Request(
        GW + path, data=data, method='POST',
        headers={'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode('utf-8', 'replace')
    except Exception as e:
        return 0, str(e)


for no, aid, org in TARGETS:
    for attempt in range(4):
        post('/v3/account-trade/logout/{}'.format(aid))
        st, txt = post('/v5/term/account/delete-account',
                       {'serviceOrgcode': org, 'accountId': aid})
        print(no, 'try', attempt + 1, st, (txt or '')[:180])
        if st == 200 and '"code":0' in txt.replace(' ', ''):
            break
        time.sleep(1)

req = urllib.request.Request(GW + '/v5/term/account/accounts',
                             headers={'Authorization': 'Bearer ' + TOKEN})
with urllib.request.urlopen(req, timeout=20) as r:
    data = json.loads(r.read().decode('utf-8', 'replace'))
rows = data.get('data') or data
print('\n剩余账户：')
for a in (rows if isinstance(rows, list) else rows.get('list', [])):
    print('  ', a.get('title') or a.get('name'), a.get('accountId') or a.get('id'))
