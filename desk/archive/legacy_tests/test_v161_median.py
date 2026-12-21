# coding=utf-8
"""02 v16.1 单元测试：去均值闸门 + 条件出场。

覆盖：
  1. 中位数闸门：同一批报价，绝对闸与去均值闸选出不同标的；去均值结果与手算一致
  2. 限价平移：limit == 昨收×(1+GAP_HI+med)，不会高于被选标的的指示价
  3. 兜底路径：读不到指示价时仍按 FALLBACK_HI(-0.5%)，不跟着放宽
  4. 条件出场：篮子 ≥ +0.6% → 10:15；否则 09:45
  5. 判定缓存：一旦定下，盘中价格反复穿越也不改判（防抖动）
  6. 跨日失效：昨天缓存的判定今天必须重算
  7. 读不到价 → 退回 EXIT_HM

用法：python test_v161_median.py
"""
from __future__ import print_function

import os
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


def get_position(**kw):
    return []


def get_cash(**kw):
    return None


def order_volume(**kw):
    return {'cl_ord_id': 'X'}


def order_cancel(targets):
    return None


def order_target_percent(**kw):
    return {'cl_ord_id': 'T'}


def history(*a, **kw):
    return None


def current(*a, **kw):
    return None


def subscribe(*a, **kw):
    return None


def schedule(*a, **kw):
    return None


def set_token(*a, **kw):
    return None


class _Ctx(object):
    pass


def context():
    return _Ctx()
'''

FAIL = []


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


def load():
    root = tempfile.mkdtemp(prefix='cb161_')
    logs = os.path.join(root, 'logs')
    os.makedirs(logs)
    with open(os.path.join(root, 'gm.py'), 'w', encoding='utf-8') as fh:
        fh.write(API_SRC)
    os.makedirs(os.path.join(root, 'gm'), exist_ok=True)
    with open(os.path.join(root, 'gm', '__init__.py'), 'w', encoding='utf-8') as fh:
        fh.write('')
    with open(os.path.join(root, 'gm', 'api.py'), 'w', encoding='utf-8') as fh:
        fh.write(API_SRC)
    os.environ['CB2_LOG_DIR'] = logs
    sys.path.insert(0, root)
    import importlib.util
    spec = importlib.util.spec_from_file_location('cb2_v161', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


# 13 只债：中位跳空设为 -1.00%（多数标的都是 -1% 附近），
# 另有几只明显跑输同伴（-2.0% / -2.4% / -3.5%），绝对闸下它们和 -1% 的都在闸内，
# 去均值后 -1% 的那批变成 0，被挤出闸门。
# 110025 的 gap=-1.7%，去均值后 -0.7%：v16.1 的 -0.3% 上沿会放它进来，
# v17.0 收到 -0.8% 之后必须被挡在门外——这是本轮收紧闸门的定义性边界。
UNIV = {}
for i in range(1, 9):
    UNIV['SHSE.11%04d' % i] = {'gap': -0.0100, 'amt20': 3e7 + i * 1e6, 'mom5': 0.01 * i}
UNIV['SHSE.110021'] = {'gap': -0.020, 'amt20': 9e7, 'mom5': 0.30}
UNIV['SHSE.110022'] = {'gap': -0.024, 'amt20': 8e7, 'mom5': 0.25}
UNIV['SHSE.110023'] = {'gap': -0.035, 'amt20': 7e7, 'mom5': 0.20}
UNIV['SHSE.110024'] = {'gap': -0.0004, 'amt20': 6e7, 'mom5': 0.15}
UNIV['SHSE.110025'] = {'gap': -0.017, 'amt20': 5e7, 'mom5': 0.18}


def main():
    mod = load()
    print('常量：GAP_LO=%.3f GAP_HI=%.3f FALLBACK_HI=%.3f HOLD_THR=%.3f HOLD_HM=%d EXIT_HM=%d'
          % (mod.GAP_LO, mod.GAP_HI, mod.FALLBACK_HI, mod.HOLD_THR, mod.HOLD_HM, mod.EXIT_HM))

    uni = {}
    quotes = {}
    for s, r in UNIV.items():
        pc = 120.0
        uni[s] = {'pre_close': pc, 'amt20': r['amt20'], 'mom5': r['mom5']}
        px = pc * (1 + r['gap'])
        quotes[s] = {'price': px, 'open': px,
                     'quotes': [{'bid_p': px - 0.01, 'ask_p': px + 0.01}]}

    print('\n【1】去均值闸门')
    mode, plan, ind = mod._plan(uni, quotes)
    med = mod._PLAN_MED[0]
    check('方式为 indicative', mode == 'indicative', mode)
    check('中位数 = -1.00%%（实得 %+.4f%%）' % (med * 100), abs(med - (-0.01)) < 5e-4, med)
    sel = dict((s, lim) for s, lim, _w in plan)
    check('绝对跳空 -1.0%% 的 8 只被挤出（去均值后为 0）',
          all(('SHSE.11%04d' % i) not in sel for i in range(1, 9)), sorted(sel))
    check('真正跑输同伴的 3 只入池',
          all(s in sel for s in ('SHSE.110021', 'SHSE.110022', 'SHSE.110023')), sorted(sel))
    check('v17.0 新上沿：去均值 -0.7% 的 110025 被挡在门外',
          'SHSE.110025' not in sel, sorted(sel))
    check('贴近中位数的 -0.04%% 那只是否被排除',
          'SHSE.110024' not in sel, sorted(sel))
    if sel:
        worst = max(sel.values())
        bad = [(s, lim, uni[s]['pre_close'] * (1 + UNIV[s]['gap']))
               for s, lim in sel.items() if lim < uni[s]['pre_close'] * (1 + UNIV[s]['gap']) - 1e-9]
        check('限价不低于被选标的的指示价', not bad, bad)
        exp = max(uni[s]['pre_close'] for s in sel) * (1 + mod.GAP_HI + med)
        check('限价 = 昨收×(1+GAP_HI+med)', abs(worst - exp) < 1e-6, (worst, exp))

    print('\n【2】闸门区间')
    for s in sel:
        cs = UNIV[s]['gap'] - med
        check('%s 去均值 %+.3f%% 落在 [%.3f, %.3f]' % (s, cs * 100, mod.GAP_LO, mod.GAP_HI),
              mod.GAP_LO <= cs <= mod.GAP_HI)

    print('\n【3】兜底路径不放宽限价')
    zero = dict((s, {'price': 0.0, 'open': 0.0}) for s in uni)
    mode2, plan2, _ = mod._plan(uni, zero)
    check('方式为 fallback', mode2 == 'fallback', mode2)
    check('兜底限价按 FALLBACK_HI',
          all(abs(lim - uni[s]['pre_close'] * (1 + mod.FALLBACK_HI)) < 1e-6 for s, lim, _w in plan2),
          [(s, lim) for s, lim, _w in plan2][:2])

    print('\n【4】条件出场已在 v17.0 关闭（HOLD_THR=1.00，永不可达）')
    mod._PLAN_HOLD[0] = None
    ent = {'A': {'entry': 100.0, 'w': 0.9}}
    up = {'A': {'price': 101.0}}      # +1.00%，v16.1 时代会延到 10:15
    dn = {'A': {'price': 100.2}}      # +0.20%
    check('v17.0 阈值 = 1.00（实得 %.2f）' % mod.HOLD_THR, abs(mod.HOLD_THR - 1.0) < 1e-9,
          mod.HOLD_THR)
    check('篮子 +1.00%% 也不再延后 → 仍是 EXIT_HM',
          mod._exit_deadline(ent, up) == mod.EXIT_HM, mod._exit_deadline(ent, up))
    mod._PLAN_HOLD[0] = None
    check('篮子 +0.20%% → EXIT_HM', mod._exit_deadline(ent, dn) == mod.EXIT_HM,
          mod._exit_deadline(ent, dn))

    print('\n【5】出场时点常量（v17.0：09:31）')
    check('EXIT_HM = 09:31（实得 %02d:%02d）' % (mod.EXIT_HM // 60, mod.EXIT_HM % 60),
          mod.EXIT_HM == 9 * 60 + 31, mod.EXIT_HM)
    mod._PLAN_HOLD[0] = None
    first = mod._exit_deadline(ent, up)
    second = mod._exit_deadline(ent, dn)
    check('价格来回穿也不改判', first == second == mod.EXIT_HM, (first, second))

    print('\n【6】跨日失效')
    mod._PLAN_HOLD[0] = {'v': True, 'r': 0.02, 'date': '1999-01-01'}
    check('昨日缓存不生效，按今日重算',
          mod._exit_deadline(ent, dn) == mod.EXIT_HM, mod._PLAN_HOLD[0])

    print('\n【7】读不到价')
    mod._PLAN_HOLD[0] = None
    check('无有效价 → EXIT_HM', mod._exit_deadline(ent, {'A': {'price': 0.0}}) == mod.EXIT_HM)

    print('\n【8】加权口径')
    mod._PLAN_HOLD[0] = None
    two = {'A': {'entry': 100.0, 'w': 1.25}, 'B': {'entry': 100.0, 'w': 0.75}}
    q2 = {'A': {'price': 102.0}, 'B': {'price': 98.0}}   # 加权 = (1.25*2% + 0.75*-2%)/2 = +0.5%
    r = mod._basket_ret(two, q2)
    check('加权收益 = +0.500%%（实得 %+.3f%%）' % (r * 100), abs(r - 0.005) < 1e-9, r)
    check('加权口径下也恒为 EXIT_HM', mod._exit_deadline(two, q2) == mod.EXIT_HM)
    q2['A']['price'] = 202.0 / 2 * 1.02   # 抬高 A，v16.1 时代会过线
    mod._PLAN_HOLD[0] = None
    r2 = mod._basket_ret(two, q2)
    check('抬高到 %+.3f%% 也不延后' % (r2 * 100), mod._exit_deadline(two, q2) == mod.EXIT_HM)

    print('\n%s（%d 项失败）' % ('全部通过' if not FAIL else '有失败项', len(FAIL)))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
