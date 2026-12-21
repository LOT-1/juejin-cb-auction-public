# coding=utf-8
"""把两个仿真账户"接上"——用掘金终端自己的本地接口，不需要点界面。

背景：终端重启后，账户是否自动登录取决于它有没有存下凭证（credential）。
**ST 存了（has_credential:true），***ST 没有（返回 {}），所以它在终端每次重启后
都停在"未连接"：get_cash 返回 0，策略发的单全被拒（1020 账户未登录）。

界面上的"连接"按钮实际调的就是
    POST http://127.0.0.1:7002/v3/account-trade/login/<account_id>
模拟账户不需要密码，空 body 就能登进去。这里把它做成幂等调用：
已连上再调一次也只返回 state=3，不会重复做什么。

用法：python account_link.py            # 检查并连接
     from account_link import ensure    # 守护进程每次唤醒时调一次
"""
import json
import os
import sys
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)
try:
    from gm_atexit_guard import install_exit_code_guard as _install_exit_guard
    _install_exit_guard()
except Exception:
    pass

TOKEN = 'REDACTED_EMGM_TOKEN'
GATEWAY = 'http://127.0.0.1:7002'

try:
    from live_accounts import ids as _ids
    ACCOUNTS = _ids()
except Exception:                        # 兜底：清单坏了也不至于连不上账户
    ACCOUNTS = {
        '**ST': '00000012-0000-4000-8000-000000000012',
        '***ST': '00000011-0000-4000-8000-000000000011',
    }


def _request(path, method='POST', body=None):
    data = json.dumps(body or {}).encode('utf-8')
    req = urllib.request.Request(
        GATEWAY + path, data=data if method == 'POST' else None,
        headers={'Authorization': 'Bearer ' + TOKEN, 'Content-Type': 'application/json'},
        method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status, resp.read().decode('utf-8', 'replace')


def has_credential(account_id):
    """有没有存过登录凭证。没有的话模拟账户也能直接登，实盘账户必须人工。"""
    try:
        _, text = _request('/v3/account-connections/{}/credential'.format(account_id), 'GET')
        return bool(json.loads(text or '{}').get('has_credential'))
    except Exception:
        return None


def login(account_id):
    try:
        status, text = _request('/v3/account-trade/login/{}'.format(account_id))
        state = json.loads(text or '{}').get('status', {}).get('status', {}).get('state')
        return status == 200 and state == 3
    except Exception as exc:
        print('登录 {} 失败: {}'.format(account_id, exc))
        return False


def verify_nav(account_id):
    """真正的验收：读得到净值才算连上。get_cash 在未连接时不报错、返回全 0，
    所以这里必须区分"没连上"和"真的没钱"——委托后者的前提是凭证存在。"""
    try:
        from gm.api import set_token, get_cash
        set_token(TOKEN)
        nav = float(get_cash(account_id=account_id).get('nav') or 0)
        return nav
    except Exception as exc:
        print('读净值失败 {}: {}'.format(account_id, exc))
        return 0.0


def ensure(verbose=True):
    """确保两个账户都连着。返回 {名字: 净值}。"""
    out = {}
    for name, aid in ACCOUNTS.items():
        nav = verify_nav(aid)
        if nav <= 0:
            ok = login(aid)
            if verbose:
                print('{} 未连接 → 调登录 {}'.format(name, '成功' if ok else '失败'))
            nav = verify_nav(aid)
        out[name] = nav
        if verbose:
            print('{} 净值 {:,.2f}{}'.format(name, nav, '' if nav > 0 else '（仍读不到）'))
    return out


if __name__ == '__main__':
    result = ensure()
    if any(v <= 0 for v in result.values()):
        sys.exit(1)
