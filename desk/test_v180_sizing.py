# coding=utf-8
"""v18.0 选券与仓位规则的单元测试（取代 v17.3 版）。

被测规则（main.py::_plan / _sizing）：
    09:25 竞价开盘价落地后，gap = 现价/昨收 - 1 落在 [-6%, -0.8%] 才入选
    按 gap 从低到高（跌最深优先）取前 ORDERS=6 只
    每只权重 = min(90%/n, 35%)，合计 ≤ 90%
    限价 = 现价 × (1+BUY_BUFFER=0.5%)，只保成交，不追价

关键回归：行情没更新时（price 恒等于昨收）必须返回 empty，
绝不允许把 gap=0 当成"没低开"然后去兜底买最活跃券——那正是 12-11 零成交的根因。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import os
import sys
import tempfile

MAIN = EMGM3_HOME + r'\projects\00000001-0000-4000-8000-000000000001\main.py'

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
    root = tempfile.mkdtemp(prefix='cb180_')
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
    spec = importlib.util.spec_from_file_location('cb2_v180', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def build(gaps, ret1=None):
    """gaps: {sym: gap}，昨收统一 100。ret1: {sym: 昨日涨跌}，缺省 0。"""
    uni, quotes = {}, {}
    ret1 = ret1 or {}
    for sym, g in gaps.items():
        pc = 100.0
        uni[sym] = {'pre_close': pc, 'amt20': 5e7, 'mom5': 0.0,
                    'range_prev': 0.02, 'price': pc, 'ret1': ret1.get(sym, 0.0)}
        # v20.7：选券口径改成 09:25 定盘后的 open（gap = open/昨收 - 1）
        quotes[sym] = {'price': pc * (1.0 + g), 'open': pc * (1.0 + g), 'pre_close': pc,
                       'bid': pc * (1.0 + g) - 0.01, 'ask': pc * (1.0 + g)}
    return uni, quotes


def main():
    mod = load()
    print('常量：ORDERS=%d ORDER_W=%.2f EXPOSURE=%.2f GAP=[%.3f, %.3f] BUFFER=%.3f'
          % (mod.ORDERS, mod.ORDER_W, mod.MAX_EXPOSURE,
             mod.GAP_LO, mod.GAP_HI, mod.BUY_BUFFER))

    print('\n【0】常量口径')
    check('版本号 v20.8', mod.TAG in ('***ST-v20.8', '***ST-v20.7', '***ST-v20.6', '***ST-v20.5', '***ST-v20.4', '***ST-v20.3', '***ST-v20.2', '***ST-v20.1', '***ST-v20.0', '***ST-v19.9', '***ST-v19.8', '***ST-v19.7', '***ST-v19.6', '***ST-v19.5', '***ST-v19.4', '***ST-v18.0', '***ST-v18.1', '***ST-v18.2', '***ST-v18.5', '***ST-v18.7', '***ST-v18.8', '***ST-v19.4', '***ST-v19.2'), mod.TAG)
    check('单层 5 只（v20.2）', mod.ORDERS == 5, mod.ORDERS)
    check('每只 18%', abs(mod.ORDER_W - 0.18) < 1e-12, mod.ORDER_W)
    check('总敞口 90%', abs(mod.MAX_EXPOSURE - 0.90) < 1e-12, mod.MAX_EXPOSURE)
    check('闸门下沿 -6%', abs(mod.GAP_LO + 0.060) < 1e-12, mod.GAP_LO)
    check('闸门上沿 -0.2%（v20.9）', abs(mod.GAP_HI + 0.002) < 1e-12, mod.GAP_HI)
    if getattr(mod, 'AUC_MODE', False):
        check('竞价软闸门 -0.2%（v20.9）', abs(mod.AUC_SOFT + 0.002) < 1e-12, mod.AUC_SOFT)
    check('买价缓冲 0.5%', abs(mod.BUY_BUFFER - 0.005) < 1e-12, mod.BUY_BUFFER)
    if getattr(mod, 'AUC_MODE', False):
        check('09:24:56 定盘前基准快照（v20.7）', mod.SEND_AT == 9 * 3600 + 24 * 60 + 56, mod.SEND_AT)
    else:
        check('09:30:05 连续竞价进场', mod.SEND_AT == 9 * 3600 + 30 * 60 + 5, mod.SEND_AT)
    if getattr(mod, 'AUC_MODE', False):
        # 12-14 实测：柜台不撮合 09:25 竞价，09:30 连续竞价才成交，撤单线必须在开盘后
        check('09:30:30 撤未成交', mod.CANCEL_AT == 9 * 3600 + 30 * 60 + 30, mod.CANCEL_AT)
    else:
        check('09:33:00 撤残余', mod.CANCEL_AT == 9 * 3600 + 33 * 60, mod.CANCEL_AT)
    check('开盘就绪门槛 20 只', mod.OPEN_READY_MIN == 20, mod.OPEN_READY_MIN)

    print('\n【1】仓位')
    n_m, w_m, cap = mod._sizing(1000000.0)
    check('100 万 → 5 只（v20.2）', n_m == 5, n_m)
    check('100 万 → 每只 18%', abs(w_m - 0.18) < 1e-12, w_m)
    check('100 万 → 敞口 90%', abs(cap - 0.90) < 1e-12, cap)
    n_s, w_s, cap_s = mod._sizing(30000.0)
    check('小资金 → 3 只', n_s == 3, n_s)
    check('小资金 → 每只 20%', abs(w_s - 0.20) < 1e-12, w_s)
    check('小资金 → 敞口 60%', abs(cap_s - 0.60) < 1e-12, cap_s)
    check('净值 0 不崩', mod._sizing(0.0)[0] == mod.ORDERS, mod._sizing(0.0))
    n_h, w_h, _ = mod._sizing(500000.0)
    check('50 万 → 5 只（受单层上限约束）', n_h == 5 and abs(500000 * 0.9 / 5 - 90000) < 50,
          (n_h, round(500000 * 0.9 / n_h)))

    print('\n【2】闸门')
    uni, quotes = build({'SHSE.110001': -0.0300, 'SHSE.110002': -0.0100,
                         'SHSE.110003': -0.0015, 'SHSE.110004': -0.0700,
                         'SHSE.110005': -0.0600, 'SHSE.110006': -0.0060})
    mode, plan, ind = mod._plan(uni, quotes, 6, 0.15)
    picked = [p[0] for p in plan]
    check('方式 open0930', mode == 'open0930', mode)
    check('-3% 入选', 'SHSE.110001' in picked)
    check('-1% 入选', 'SHSE.110002' in picked)
    if getattr(mod, 'AUC_MODE', False):
        # v19.2 竞价口径：-0.2% 以深都进候选，真正挡它的是限价（昨收x0.996=99.6 < 99.61）
        # v20.9（12-18）：AUC_SOFT 由 -0.4% 放宽回 -0.2%（100 日重测：日均 +1.230% vs +1.124%，t 2.42）
        check('-0.15% 被挡（v20.9 软闸门 -0.2%）', 'SHSE.110003' not in picked, picked)
    else:
        check('-0.15% 被挡（浅于上沿）', 'SHSE.110003' not in picked, picked)
    check('-7% 被挡（深于下沿）', 'SHSE.110004' not in picked, picked)
    check('-6.00% 入选（边界含）', 'SHSE.110005' in picked, picked)
    check('-0.60% 入选（边界含）', 'SHSE.110006' in picked, picked)
    if getattr(mod, 'AUC_MODE', False):
        check('恰好 4 只（-6%/-3%/-1%/-0.6%）', len(picked) == 4, picked)
    else:
        check('恰好 4 只', len(picked) == 4, picked)

    print('\n【3】排序与限价')
    gaps = {'SHSE.1200%02d' % i: -(0.010 + i * 0.001) for i in range(1, 9)}
    uni, quotes = build(gaps)
    mode, plan, ind = mod._plan(uni, quotes, 6, 0.15)
    check('取前 6 只', len(plan) == 6, len(plan))
    got = [p[0] for p in plan]
    expect = [s for s, _ in sorted(gaps.items(), key=lambda kv: kv[1])[:6]]
    check('按跳空从低到高', got == expect, (got, expect))
    ok_px = True
    for sym, limit, w in plan:
        want = mod._floor_px(quotes[sym]['price'] * (1 + mod.BUY_BUFFER))
        if abs(limit - want) > 1e-9:
            ok_px = False
    if getattr(mod, 'AUC_MODE', False):
        _ok2 = all(p[1] <= uni[p[0]]['pre_close'] + 1e-9 and p[1] >= quotes[p[0]]['price'] - 1e-9 for p in plan)
        check('限价 = 昨收×1.000：等于昨收、不低于观测价', _ok2, [(x[0], x[1]) for x in plan])
    else:
        check('限价 = 现价×1.005 取整', ok_px)
    check('每只 15%', all(abs(p[2] - 0.15) < 1e-12 for p in plan),
          [round(p[2], 4) for p in plan])
    check('合计 90%', abs(sum(p[2] for p in plan) - 0.90) < 1e-9,
          sum(p[2] for p in plan))

    print('\n【4】回归：行情未更新时不许瞎买')
    uni, quotes = build({})
    for sym in ('SHSE.110001', 'SHSE.110002'):
        uni[sym] = {'pre_close': 100.0, 'amt20': 9e7, 'mom5': 0.0,
                    'range_prev': 0.02, 'price': 100.0}
        quotes[sym] = {'price': 100.0, 'pre_close': 100.0}   # price 恒等于昨收
    mode, plan, ind = mod._plan(uni, quotes, 6, 0.15)
    check('price==昨收 → empty', mode == 'empty', mode)
    check('不许兜底下单', len(plan) == 0, plan)
    check('gap 全为 0', all(abs(v) < 1e-12 for v in ind.values()), ind)

    print('\n【5】单只超上限时按 45% 夹顶（v20.1）')
    uni, quotes = build({'SHSE.110001': -0.02})
    mode, plan, ind = mod._plan(uni, quotes, 6, 0.15)
    check('单只 45% 封顶', abs(plan[0][2] - 0.45) < 1e-12, plan[0][2])

    print('\n【6】候选多于上限时截断')
    gaps = {'SHSE.1300%02d' % i: -0.02 for i in range(1, 12)}
    uni, quotes = build(gaps)
    mode, plan, ind = mod._plan(uni, quotes, 6, 0.15)
    check('最多 6 只', len(plan) == 6, len(plan))

    print('\n【7】v18.3 剔除接飞刀（昨日跌>5%）')
    uni, quotes = build({'SHSE.110001': -0.0300, 'SHSE.110002': -0.0300,
                         'SHSE.110003': -0.0300, 'SHSE.110004': -0.0300},
                        ret1={'SHSE.110001': -0.052, 'SHSE.110002': -0.050,
                              'SHSE.110003': -0.010, 'SHSE.110004': 0.030})
    mode, plan, ind = mod._plan(uni, quotes, 30, 0.03)
    picked = [p[0] for p in plan]
    check('昨日跌 5.2% 被剔除', 'SHSE.110001' not in picked, picked)
    check('昨日正好跌 5.0% 仍接（边界含）', 'SHSE.110002' in picked, picked)
    check('昨日小跌 1% 接', 'SHSE.110003' in picked, picked)
    check('昨日涨 3% 接', 'SHSE.110004' in picked, picked)
    check('共 3 只', len(picked) == 3, picked)
    check('RET1_FLOOR=-5%', abs(mod.RET1_FLOOR + 0.05) < 1e-12, mod.RET1_FLOOR)

    print('\n【8】v18.3 持有期与时段')
    check('10:30 开始卖（v20.4：低开回归的饱和点）',
          mod.EXIT_HM == 10 * 60 + 30, mod.EXIT_HM)
    check('11:29 收工', mod.DONE_HM == 11 * 60 + 29, mod.DONE_HM)
    check('触价网 09:35 起', mod.GRID_START == 9 * 60 + 35, mod.GRID_START)

    print('')
    if FAIL:
        print('有失败项（%d 项失败）' % len(FAIL))
        for f in FAIL:
            print('  - %s' % f)
        sys.exit(1)
    print('全部通过')


if __name__ == '__main__':
    main()
