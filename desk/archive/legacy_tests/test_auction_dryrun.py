# coding=utf-8
"""02 竞价阶段端到端演练（不连柜台、不碰生产日志）。

背景：logs/cb_auction_audit.jsonl 至今不存在，说明 09:22 这条路径从来没真实执行过。
上实盘前必须先在模拟柜台里把它跑通，覆盖五种情形：

  1. indicative  读得到指示价 → 按合成分挑 MAX_ORDERS 只、限价=昨收×(1-0.8%+中位跳空)、整手
  2. fallback    读不到指示价 → 最活跃 8 只 × 5%（合计 40%）
  3. killswitch  放 cb_auction.off → 一张不挂
  4. restart     昨天已 sending/sent 未收尾 → 只撤单核对，不重复挂单
  5. nav0        净值读不到 → 一张不挂

用法：python test_auction_dryrun.py
每个场景在独立子进程里跑，日志写临时目录，生产文件一个字节都不动。
"""
from __future__ import print_function

import json
import os
import shutil
import subprocess
import sys
import tempfile

MAIN = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'

API_SRC = '''
OrderSide_Buy = 1
OrderSide_Sell = 2
OrderType_Limit = 1
OrderType_Market = 2
PositionEffect_Open = 1
PositionEffect_Close = 2
PositionSide_Long = 1
PositionSide_Short = 2
ExecType_Trade = 15
OrderStatus_Filled = 3


def _unpatched(name):
    raise RuntimeError('fake gm: %s 未被桩替换' % name)


def get_position(**kw):
    _unpatched('get_position')


def get_cash(**kw):
    _unpatched('get_cash')


def history_n(**kw):
    _unpatched('history_n')


def get_unfinished_orders_mm(**kw):
    return []


def get_unfinished_orders(**kw):
    return []


def get_execution_reports(**kw):
    return []


def order_volume(**kw):
    _unpatched('order_volume')


def order_cancel(**kw):
    _unpatched('order_cancel')


def order_target_percent(**kw):
    _unpatched('order_target_percent')


def stop():
    pass
'''


def write_fake_gm(root):
    pkg = os.path.join(root, 'gm')
    os.makedirs(pkg)
    with open(os.path.join(pkg, '__init__.py'), 'w') as fh:
        fh.write('from . import api\n')
    with open(os.path.join(pkg, 'api.py'), 'w') as fh:
        fh.write(API_SRC)


# 13 只标的，价格都在 90-160。
#
# v17.0 的闸门是 [-6%, -0.8%]（相对当日横截面中位数），要恰好喂满 MAX_ORDERS=6 个仓位，
# 夹具必须"6 只明显跑输同伴 + 7 只与中位数持平"——这样中位数恰好等于 -2.00%，
# 前 6 只去均值后落在 [-3.5%, -1.0%]，全部在闸内；后 7 只去均值后为 0，全部被排除。
# 另有一条硬约束：限价 = 昨收×(1-0.8%-2.0%) = 昨收×97.2%，
# 必须不低于入选标的的指示价，即要求 gap ≤ -2.8%——所以 6 只深的一律 ≤ -3.0%。
UNIV = {
    'SHSE.110001': {'pre_close': 120.0, 'amt20': 9e7, 'range_prev': 0.02, 'mom5': 0.06, 'gap': -0.035},
    'SHSE.110002': {'pre_close': 110.0, 'amt20': 8e7, 'range_prev': 0.03, 'mom5': 0.01, 'gap': -0.030},
    'SHSE.110003': {'pre_close': 100.0, 'amt20': 7e7, 'range_prev': 0.01, 'mom5': -0.04, 'gap': -0.045},
    'SHSE.110004': {'pre_close': 130.0, 'amt20': 6e7, 'range_prev': 0.02, 'mom5': 0.03, 'gap': -0.055},
    'SHSE.110005': {'pre_close': 105.0, 'amt20': 5e7, 'range_prev': 0.04, 'mom5': 0.12, 'gap': -0.040},
    'SHSE.110006': {'pre_close': 115.0, 'amt20': 4e7, 'range_prev': 0.02, 'mom5': -0.02, 'gap': -0.032},
    'SHSE.110007': {'pre_close': 125.0, 'amt20': 3e7, 'range_prev': 0.05, 'mom5': 0.08, 'gap': -0.020},
    'SHSE.110008': {'pre_close': 95.0, 'amt20': 2.5e7, 'range_prev': 0.02, 'mom5': 0.00, 'gap': -0.020},
    'SHSE.110009': {'pre_close': 140.0, 'amt20': 2.2e7, 'range_prev': 0.03, 'mom5': 0.05, 'gap': -0.020},
    'SHSE.110010': {'pre_close': 108.0, 'amt20': 2.1e7, 'range_prev': 0.02, 'mom5': 0.02, 'gap': -0.020},
    'SHSE.110011': {'pre_close': 118.0, 'amt20': 2.05e7, 'range_prev': 0.02, 'mom5': 0.04, 'gap': -0.020},
    'SHSE.110012': {'pre_close': 102.0, 'amt20': 2.02e7, 'range_prev': 0.02, 'mom5': 0.07, 'gap': -0.020},
    'SHSE.110013': {'pre_close': 106.0, 'amt20': 2.01e7, 'range_prev': 0.02, 'mom5': 0.03, 'gap': -0.020},
}


def scenario(kind):
    root = tempfile.mkdtemp(prefix='cb2dry_')
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    write_fake_gm(root)
    os.environ['CB2_LOG_DIR'] = logs
    sys.path.insert(0, root)

    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_main', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod.LOG_DIR == logs, '日志目录未被隔离开：%s' % mod.LOG_DIR

    daily = {s: {k: v for k, v in r.items() if k != 'gap'} for s, r in UNIV.items()}
    zero_px = (kind == 'fallback')
    quotes = {}
    for s, r in UNIV.items():
        px = 0.0 if zero_px else r['pre_close'] * (1 + r['gap'])
        quotes[s] = {'price': px, 'open': px, 'quotes': [{'bid_p': px - 0.01, 'ask_p': px + 0.01}]}
    # 竞价指示价按 low 开给；最终开盘价另给：两只低于限价能成交，其余冲到限价上方不成交。
    # 这样才测得到"部分成交 + 撤掉另外两笔"的路径。
    for s in ('SHSE.110001', 'SHSE.110005'):
        quotes[s]['open'] = UNIV[s]['pre_close'] - 2.0
    for s in ('SHSE.110002', 'SHSE.110003', 'SHSE.110004', 'SHSE.110006',
              'SHSE.110007', 'SHSE.110012'):
        quotes[s]['open'] = UNIV[s]['pre_close'] * 1.01

    pos = {}
    sent = []
    unf = []
    cancelled = []

    mod._daily_cache = lambda force=False: daily
    mod._snapshot = lambda syms: {s: quotes[s] for s in syms if s in quotes}
    mod._nav = (lambda: 0.0) if kind == 'nav0' else (lambda: 1000000.0)
    mod._positions = lambda: dict(pos)

    def fake_order_volume(**kw):
        sent.append(kw)
        sym = kw['symbol']
        o = quotes[sym]['open']
        filled_now = bool(o > 0 and o <= kw['price'])
        if not filled_now:
            # 只有没成交的才留在未结委托里；成交的柜台会自己从队列里摘掉
            unf.append({'cl_ord_id': 'C%d' % len(sent), 'symbol': sym,
                        'account_id': mod.ACCOUNT_ID, 'side': 1,
                        'volume': kw['volume'], 'price': kw['price']})
        else:
            pos[sym] = {'symbol': sym, 'volume': kw['volume'], 'vwap': o, 'price': o}
        return {'cl_ord_id': 'C%d' % len(sent), 'symbol': sym}

    def fake_cancel(targets):
        ids = set(t['cl_ord_id'] for t in targets)
        cancelled.extend(ids)
        unf[:] = [u for u in unf if u['cl_ord_id'] not in ids]

    mod.order_volume = fake_order_volume
    mod.order_cancel = fake_cancel
    mod.order_target_percent = lambda **kw: {'cl_ord_id': 'T'}
    mod._unfinished = lambda: [dict(u) for u in unf]

    if kind == 'killswitch':
        open(os.path.join(logs, 'cb_auction.off'), 'w').close()
    if kind == 'restart':
        old = {'date': mod._today(), 'positions': {}, 'pending_sell': {}, 'halt': False,
               'day_start_nav': 1000000.0, 'trades': [], 'entry_meta': {},
               'auction': {'date': mod._today(), 'sending': True, 'done': False,
                           'mode': 'indicative',
                           'orders': {'SHSE.110001': {'limit': 100.0, 'weight': 0.15, 'volume': 100,
                                                      'pre_close': 110.0}}}}
        with open(mod.STATE_PATH, 'w', encoding='utf-8') as fh:
            json.dump(old, fh)

    now = mod._sec()
    mod.SEND_AT = now + 1
    mod.SEND_LAST = now + 6
    mod.CANCEL_AT = now + 8
    mod.CANCEL_LAST = now + 25

    import time as _t
    _orig_sleep = _t.sleep
    _t.sleep = lambda s: _orig_sleep(min(float(s), 0.05))

    try:
        mod._auction_phase()
    finally:
        _t.sleep = _orig_sleep

    with open(mod.STATE_PATH, encoding='utf-8') as fh:
        st = json.load(fh)
    audit = []
    ap = mod.AUDIT_PATH
    if os.path.exists(ap):
        with open(ap, encoding='utf-8') as fh:
            audit = [json.loads(x) for x in fh if x.strip()]
    q_lines = [a for a in audit if a.get('kind') == 'quote']
    f_lines = [a for a in audit if a.get('kind') == 'fill']

    fails = []

    def chk(cond, msg):
        if not cond:
            fails.append(msg)

    au = st.get('auction') or {}
    if kind == 'killswitch':
        chk(len(sent) == 0, 'killswitch 仍然发了 %d 单' % len(sent))
        chk(au.get('skipped') == 'off', 'killswitch 未记录 skipped=off：%s' % au)
    elif kind == 'nav0':
        chk(len(sent) == 0, 'nav0 仍然发了 %d 单' % len(sent))
        chk(au.get('skipped') == 'nav0', 'nav0 未记录 skipped：%s' % au)
    elif kind == 'restart':
        chk(len(sent) == 0, 'restart 又挂了 %d 单（会重复建仓）' % len(sent))
        chk(au.get('done') is True, 'restart 未收尾：%s' % au)
        chk(len(au.get('orders') or {}) == 1, 'restart 把原有委托记录丢了')
    elif kind == 'fallback':
        chk(au.get('mode') == 'fallback', '应为 fallback，实际 %s' % au.get('mode'))
        chk(len(sent) == 8, 'fallback 应挂 8 只，实际 %d' % len(sent))
        chk(all(abs(o['price'] / UNIV[o['symbol']]['pre_close'] - 0.995) < 0.001
                for o in sent), 'fallback 限价不等于昨收×99.5%')
        chk(abs(sum(o['volume'] * o['price'] for o in sent) / 1000000.0 - 0.40) < 0.02,
            'fallback 总敞口不是 40%%：%.3f' % (sum(o['volume'] * o['price'] for o in sent) / 1000000.0))
    else:
        # v17.2：夹具里恰好 6 只过闸门（6 只深 + 7 只与中位数持平被排除），
        # 所以挂单数 = min(MAX_NAMES, 6)，不再是 MAX_ORDERS（=4 是核心只数）
        n = min(int(mod.MAX_NAMES), 6)
        chk(au.get('mode') == 'indicative', '应为 indicative，实际 %s' % au.get('mode'))
        chk(len(sent) == n, '应挂 %d 只，实际 %d' % (n, len(sent)))
        # v16.0 起按排名倾斜，单笔上限不再是 WEIGHT，而是倾斜后的最大一份
        wmax = max(mod._sized_weights(n) or [mod.WEIGHT])
        # v16.1 限价随当日中位跳空平移：昨收×(1+GAP_HI+med)
        med = mod._PLAN_MED[0]
        for o in sent:
            pc = UNIV[o['symbol']]['pre_close']
            want = mod._floor_px(pc * (1 + mod.GAP_HI + med))
            chk(abs(o['price'] - want) < 1e-9, '%s 限价 %.4f 应为 %.4f' % (o['symbol'], o['price'], want))
            # 限价必须不低于该标的的指示价，否则等于自己把单挡在门外
            ind_px = quotes[o['symbol']]['price']
            chk(o['price'] >= ind_px - 1e-9,
                '%s 限价 %.4f 低于指示价 %.4f' % (o['symbol'], o['price'], ind_px))
            chk(o['volume'] % 10 == 0 and o['volume'] >= 10, '%s 张数 %d 不是整手' % (o['symbol'], o['volume']))
            chk(o['volume'] * o['price'] <= 1000000 * wmax + o['price'] * 10,
                '%s 单笔金额超 %.2f%%' % (o['symbol'], wmax * 100))
            chk(o['side'] == 1 and o['order_type'] == 1 and o['position_effect'] == 1,
                '%s 报单参数不对' % o['symbol'])
        # 敞口目标跟着常量走：v17.2 满仓口径就是 MAX_EXPOSURE（核心补满 + 卫星 2% 归一）
        want_cap = mod.MAX_EXPOSURE
        got_cap = sum(o['volume'] * o['price'] for o in sent) / 1000000.0
        chk(got_cap <= want_cap + 0.02, '总敞口 %.3f 超上限 %.3f' % (got_cap, want_cap))
        chk(got_cap >= want_cap - 0.10, '总敞口 %.3f 远低于目标 %.3f' % (got_cap, want_cap))
        # 成交预期与假柜台同一条判据：开盘价 >0 且 <= 限价
        exp = [o for o in sent
               if quotes.get(o['symbol'], {}).get('open', 0) > 0
               and quotes[o['symbol']]['open'] <= o['price']]
        chk(len(f_lines) == len(sent), '成交审计应有 %d 行，实际 %d' % (len(sent), len(f_lines)))
        chk(au.get('filled') == len(exp), '成交只数应为 %d，实际 %s' % (len(exp), au.get('filled')))
        chk(au.get('done') is True, '未收尾')
        chk(len(cancelled) == len(sent) - len(exp),
            '应撤 %d 笔未成交，实际撤了 %d 笔' % (len(sent) - len(exp), len(cancelled)))
        chk(len(unf) == 0, '撤单后不该再有未结委托，实际 %d' % len(unf))
        chk(set(au.get('orders') or {}) == set(o['symbol'] for o in sent), '状态里的委托与实发不一致')
        chk(len(st.get('positions') or {}) == len(exp),
            '补登记持仓应为 %d 只，实际 %d' % (len(exp), len(st.get('positions') or {})))
        chk(len(q_lines) == len(UNIV), '行情审计应 %d 行，实际 %d' % (len(UNIV), len(q_lines)))

    out = {'kind': kind, 'sent': len(sent), 'mode': au.get('mode'), 'filled': au.get('filled'),
           'audit_quote': len(q_lines), 'audit_fill': len(f_lines), 'fails': fails}
    print(json.dumps(out, ensure_ascii=False))
    shutil.rmtree(root, ignore_errors=True)
    return 0 if not fails else 1


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--child':
        rc = scenario(sys.argv[2])
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(rc)
    bad = []
    for k in ('indicative', 'fallback', 'killswitch', 'restart', 'nav0'):
        p = subprocess.run([sys.executable, os.path.abspath(__file__), '--child', k],
                           capture_output=True, text=True)
        line = (p.stdout or p.stderr).strip().splitlines()[-1] if (p.stdout or p.stderr) else ''
        print('%-12s exit=%d %s' % (k, p.returncode, line))
        if p.returncode != 0:
            bad.append(k)
    print('失败场景', bad or '无')
    sys.exit(1 if bad else 0)
