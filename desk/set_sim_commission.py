# coding=utf-8
"""把掘金仿真账户的佣金改成券商官方表（2026-12-14 客户佣金调整表）。

为什么要这个脚本：
    掘金终端界面里"账户-佣金"对话框背后是 broker-rpcgw 的
        GET  /v3/default-commissions
        GET  /v3/accounts/{accountId}/commissions
        PUT  /v3/accounts/{accountId}/commissions
    默认给仿真账户按 万3/边（0.0003）计费，比券商表贵 3 倍；改完之后
    柜台 filled_commission 才是真实成本，回测/实盘/仿真三套口径才能对齐。

费率口径（与 live_accounts.py、main.py 文件头一致）：
    可转债 sec_type=8 : 开 0.0001 / 平 0.0001      （沪 1bp 最低1元、深 1bp 无最低）
    A股    sec_type=1 : 开 0.0001 / 平 0.0011      （佣金 1bp + 卖出印花税 1‰）
    A股基金 sec_type=2 : 开 0.0001 / 平 0.0001      （最低 5 元由柜台默认值管）

用法：
    python set_sim_commission.py            # 写入并回读核对
    python set_sim_commission.py --dry-run  # 只看现状，不写
    python set_sim_commission.py --verify   # 只回读，判断是否已合规
"""
import argparse
import json
import os
import re
import sys
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from live_accounts import ACCOUNTS  # noqa: E402

BROKER_GW = 'http://61.129.248.86:7102'

# 券商《客户证券交易佣金调整表》，比例口径（不是万分之几）
TARGET = [
    ('SHSE', 8, '可转债', 0.0001, 0.0001),
    ('SZSE', 8, '可转债', 0.0001, 0.0001),
    ('SHSE', 1, '全部代码', 0.0001, 0.0011),
    ('SZSE', 1, '全部代码', 0.0001, 0.0011),
    ('SHSE', 2, '全部代码', 0.0001, 0.0001),
    ('SZSE', 2, '全部代码', 0.0001, 0.0001),
]


def token():
    """柜台 token 只在 worker.py 里维护一份，避免多处分叉。"""
    p = os.path.join(BASE, 'worker.py')
    m = re.search(r'^TOKEN\s*=\s*["\']([0-9a-f]+)["\']', open(p, encoding='utf-8').read(), re.M)
    if not m:
        raise SystemExit('worker.py 里找不到 TOKEN')
    return m.group(1)


def call(path, method='GET', body=None, tok=None):
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    req = urllib.request.Request(
        BROKER_GW + path, data=data, method=method,
        headers={'Authorization': 'Bearer ' + (tok or token()),
                 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode('utf-8', 'ignore')
    except Exception as e:  # noqa: BLE001
        return getattr(e, 'code', 'ERR'), str(e)[:300]


def show(acc, label):
    s, b = call('/v3/accounts/%s/commissions' % acc['id'])
    print('  [%s] %s HTTP %s' % (acc['key'], label, s))
    if s != 200:
        print('    ' + str(b))
        return {}
    d = json.loads(b).get('data') or []
    if not d:
        print('    （无自定义，走柜台默认 万3/边）')
        return {}
    got = {}
    for it in d:
        k = (it['exchange'], it['sec_type'])
        got[k] = (it.get('open_fee_ratio'), it.get('close_fee_ratio'))
        print('    %-4s sec_type=%-2s %-6s 开 %-8s 平 %-8s'
              % (it['exchange'], it['sec_type'], it.get('sec_name', ''),
                 it.get('open_fee_ratio'), it.get('close_fee_ratio')))
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--verify', action='store_true')
    args = ap.parse_args()

    tok = token()
    s, b = call('/v3/default-commissions', tok=tok)
    print('柜台默认费率 HTTP %s' % s)
    if s == 200:
        for it in json.loads(b).get('data', []):
            if it.get('sec_type') in (1, 2, 8):
                print('    %-4s sec_type=%-2s %-6s 开 %-8s 平 %-8s 最低 %s'
                      % (it['exchange'], it['sec_type'], it.get('sec_name', ''),
                         it.get('open_fee_ratio', '-'), it.get('close_fee_ratio', '-'),
                         it.get('min_fee', 0)))

    ok = True
    for acc in ACCOUNTS:
        print('\n%s %s  %s' % (acc['key'], acc['name'], acc['id']))
        before = show(acc, '写入前')
        if args.verify or args.dry_run:
            got = before
        else:
            body = {'accountId': acc['id'], 'commissions': [
                {'exchange': ex, 'secType': st, 'secName': nm,
                 'openFeeRatio': of, 'closeFeeRatio': cf}
                for ex, st, nm, of, cf in TARGET]}
            s, b = call('/v3/accounts/%s/commissions' % acc['id'], 'PUT', body, tok=tok)
            print('  [%s] PUT HTTP %s %s' % (acc['key'], s, b.strip()[:120]))
            got = show(acc, '写入后')

        for ex, st, nm, of, cf in TARGET:
            cur = got.get((ex, st))
            if cur is None:
                continue
            if abs(cur[0] - of) > 1e-9 or abs(cur[1] - cf) > 1e-9:
                ok = False
                print('    !! %s sec_type=%s 期望 %s/%s 实际 %s' % (ex, st, of, cf, cur))

    print('\n结论：%s' % ('全部账户费率与券商表一致' if ok else '仍有偏差，检查上面的 !! 行'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
