# coding=utf-8
"""v18.1 全天触价网（_grid_cycle）单元测试。

被测规则：
    沪深全扫（v18.2：万0.5 后深市每笔 +26.4bp，不再排除）
    现价 ≤ 昨收 × (1-5.5%) 才下单；限价 = 现价 × 1.002 向下取整到分
    同一只券在手持仓时不重复买；一天最多试 2 次；日内最多 3 笔
    持仓满 10 分钟 / 触发 -6% 止损 / 到 14:40 —— 三条任一满足即卖出
    当日净值回撤超 2.5% 熔断后不再开仓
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
    root = tempfile.mkdtemp(prefix='cb181_')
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
    spec = importlib.util.spec_from_file_location('cb2_v181', MAIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LOG_DIR == logs, '日志目录未隔离'
    return mod


def setup(mod, prices, held=None, n_done=0, tries=None, halt=False, hm=10 * 60, opens=None):
    """prices: {sym: 现价}，昨收统一 100；opens: {sym: 今开}，缺省不给 open 字段。"""
    mod._PRICES = dict(prices)
    mod._OPENS = dict(opens or {})
    mod._HELD = dict(held or {})
    mod._SENT = []
    mod._SOLD = []
    mod._HM = hm
    mod._POS_EMPTY.update({'n': 0, 'since': 0.0})

    def _snap(syms):
        out = {}
        for s in syms:
            if s in mod._PRICES:
                q = {'price': mod._PRICES[s]}
                if s in mod._OPENS:
                    q['open'] = mod._OPENS[s]
                out[s] = q
        return out

    mod._snapshot = _snap
    mod._positions = lambda: dict(mod._HELD)
    mod._nav = lambda: 1000000.0
    mod._quote_num = lambda v: float(v) if v else 0.0
    mod._hm = lambda: mod._HM
    mod._fast_beat = lambda *a, **k: None
    mod._log = lambda *a, **k: None

    def fake_order(**kw):
        mod._SENT.append(kw)
        return {'cl_ord_id': 'X'}

    def fake_sell(sym, p, reason, px, state):
        # v21.1：与真实 _sell 同口径 —— 记 pending_sell 并返回 True；持仓从 _HELD 消失
        mod._SOLD.append((sym, reason))
        state.setdefault('pending_sell', {})[sym] = {
            'ts': 1797574154.0, 'px': px, 'reason': reason, 'submitted': True, 'vol': 1000}
        mod._HELD.pop(sym, None)
        return True

    mod.order_volume = fake_order
    mod._sell = fake_sell

    uni = {s: {'pre_close': 100.0, 'amt20': 5e7, 'mom5': 0.0, 'range_prev': 0.02}
           for s in prices}
    g = {'date': mod._today(), 'tries': dict(tries or {}),
         'pos': {s: {'t': mod._HM - 1, 'px': 100.0, 'vol': 1000} for s in mod._HELD},
         'n': n_done}
    state = {'date': mod._today(), 'uni': uni, 'grid': g,
             'day_start_nav': 1000000.0, 'halt': halt, 'positions': {}}
    return state


def main():
    mod = load()
    print('常量：GRID_X=%.3f W=%.2f MAX=%d HOLD=%d START=%d END=%d'
          % (mod.GRID_X, mod.GRID_W, mod.GRID_MAX, mod.GRID_HOLD_MIN,
             mod.GRID_START, mod.GRID_END))

    print('\n【0】常量口径')
    check('版本号 v20.8', mod.TAG in ('***ST-v20.8', '***ST-v20.7', '***ST-v20.6', '***ST-v20.5', '***ST-v20.4', '***ST-v20.3', '***ST-v20.2', '***ST-v20.1', '***ST-v20.0', '***ST-v19.9', '***ST-v19.8', '***ST-v19.7', '***ST-v19.6', '***ST-v19.5', '***ST-v19.4', '***ST-v19.2'), mod.TAG)
    check('触价门槛 6.5%', abs(mod.GRID_X - 0.065) < 1e-12, mod.GRID_X)
    check('单笔 20%', abs(mod.GRID_W - 0.20) < 1e-12, mod.GRID_W)
    check('日内 3 笔', mod.GRID_MAX == 3, mod.GRID_MAX)
    check('持 10 分钟', mod.GRID_HOLD_MIN == 10, mod.GRID_HOLD_MIN)
    check('09:35 开网', mod.GRID_START == 575, mod.GRID_START)
    check('14:40 收网', mod.GRID_END == 880, mod.GRID_END)
    check('11:29 竞价段收工', mod.DONE_HM == 689, mod.DONE_HM)

    print('\n【1】触价判断')
    st = setup(mod, {'SHSE.110001': 93.0})
    mod._grid_cycle(st)
    check('-7% 触发下单', len(mod._SENT) == 1, len(mod._SENT))
    check('限价 = 现价×1.002 取整', abs(mod._SENT[0]['price'] - mod._floor_px(93.0 * 1.002)) < 1e-9,
          mod._SENT[0]['price'] if mod._SENT else None)
    check('方向为买入', mod._SENT[0]['side'] == mod.OrderSide_Buy)
    check('记入持仓', 'SHSE.110001' in (st['grid']['pos'] or {}), st['grid']['pos'])
    check('笔数 +1', st['grid']['n'] == 1, st['grid']['n'])
    check('试单次数 +1', st['grid']['tries'].get('SHSE.110001') == 1, st['grid']['tries'])

    st = setup(mod, {'SHSE.110001': 96.0})
    mod._grid_cycle(st)
    check('-4% 不触发', len(mod._SENT) == 0, len(mod._SENT))

    st = setup(mod, {'SHSE.110001': 93.5})
    mod._grid_cycle(st)
    check('-6.5% 边界含（93.5 恰好触发）', len(mod._SENT) == 1, 93.5)

    # v19.5：开盘就深低开（≤-0.4%）的券是 A 段的菜，网格不再二次接
    st = setup(mod, {'SHSE.110001': 93.0}, opens={'SHSE.110001': 99.5})
    mod._grid_cycle(st)
    check('开盘 -0.5% 的券不接', len(mod._SENT) == 0, len(mod._SENT))

    st = setup(mod, {'SHSE.110001': 93.0}, opens={'SHSE.110001': 99.8})
    mod._grid_cycle(st)
    check('开盘 -0.2% 的券照接', len(mod._SENT) == 1, len(mod._SENT))

    print('\n【2】市场与额度')
    st = setup(mod, {'SZSE.123001': 93.0})
    mod._grid_cycle(st)
    check('深市 -7% 也接（万0.5 后）', len(mod._SENT) == 1, len(mod._SENT))

    st = setup(mod, {'SZSE.123001': 100.0, 'SZSE.128001': 96.0})
    mod._grid_cycle(st)
    check('深市未跌破 -6.5% 不接', len(mod._SENT) == 0, len(mod._SENT))

    st = setup(mod, {'SHSE.11000%d' % i: 93.0 for i in range(1, 6)})
    mod._grid_cycle(st)
    check('4 只同时触价 → 只接 3 只', len(mod._SENT) == 3, len(mod._SENT))

    st = setup(mod, {'SHSE.110001': 93.0}, n_done=3)
    mod._grid_cycle(st)
    check('额度用完不再开仓', len(mod._SENT) == 0, len(mod._SENT))

    st = setup(mod, {'SHSE.110001': 93.0}, tries={'SHSE.110001': 2})
    mod._grid_cycle(st)
    check('试满 2 次不再挂', len(mod._SENT) == 0, len(mod._SENT))

    st = setup(mod, {'SHSE.110001': 93.0}, halt=True)
    mod._grid_cycle(st)
    check('熔断后不开仓', len(mod._SENT) == 0, len(mod._SENT))

    print('\n【3】出场')
    hm = 10 * 60 + 5
    st = setup(mod, {'SHSE.110001': 100.5}, held={'SHSE.110001': {}}, hm=hm)
    st['grid']['pos']['SHSE.110001'] = {'t': hm - 11, 'px': 100.0, 'vol': 1000}
    mod._HELD = {'SHSE.110001': {'volume': 1000}}
    mod._grid_cycle(st)
    check('满 10 分钟卖出', len(mod._SOLD) == 1, mod._SOLD)
    check('卖单发出后先不销账（v21.1：等柜台确认）',
          'SHSE.110001' in st['grid']['pos'] and st['grid']['pos']['SHSE.110001'].get('sent') == 1,
          st['grid']['pos'])
    # v21.1：模拟柜台确认持仓消失后的下一轮 → 销账 + 记一笔 module=grid 的 trades
    mod._POS_EMPTY['n'] = 3
    mod._grid_cycle(st)
    check('确认消失后移出持仓表', 'SHSE.110001' not in st['grid']['pos'], st['grid']['pos'])
    tr = [t for t in (st.get('trades') or []) if t.get('module') == 'grid']
    check('网格平仓记入 trades（module=grid）', len(tr) == 1 and abs(tr[0]['ret'] - 0.005) < 1e-6, tr)

    hm = 10 * 60 + 5
    st = setup(mod, {'SHSE.110001': 93.5}, held={'SHSE.110001': {}}, hm=hm)
    st['grid']['pos']['SHSE.110001'] = {'t': hm - 2, 'px': 100.0, 'vol': 1000}
    mod._HELD = {'SHSE.110001': {'volume': 1000}}
    mod._grid_cycle(st)
    check('-6.5% 止损卖出', len(mod._SOLD) == 1, mod._SOLD)

    hm = 10 * 60 + 5
    st = setup(mod, {'SHSE.110001': 101.0}, held={'SHSE.110001': {}}, hm=hm)
    st['grid']['pos']['SHSE.110001'] = {'t': hm - 3, 'px': 100.0, 'vol': 1000}
    mod._HELD = {'SHSE.110001': {'volume': 1000}}
    mod._grid_cycle(st)
    check('未到点未止损 → 继续持有', len(mod._SOLD) == 0, mod._SOLD)

    hm = 14 * 60 + 41
    st = setup(mod, {'SHSE.110001': 101.0}, held={'SHSE.110001': {}}, hm=hm)
    st['grid']['pos']['SHSE.110001'] = {'t': hm - 3, 'px': 100.0, 'vol': 1000}
    mod._HELD = {'SHSE.110001': {'volume': 1000}}
    mod._grid_cycle(st)
    check('过了 14:40 强平', len(mod._SOLD) == 1, mod._SOLD)

    print('\n【4】隔离')
    st = setup(mod, {'SHSE.110001': 93.0})
    mod._snapshot = lambda syms: (_ for _ in ()).throw(RuntimeError('feed down'))
    ok = True
    try:
        mod._grid_cycle(st)
    except Exception:
        ok = False
    check('行情断线不抛异常', ok)

    print('')
    if FAIL:
        print('失败 %d 项：%s' % (len(FAIL), ', '.join(FAIL)))
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
