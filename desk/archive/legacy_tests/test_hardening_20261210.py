# coding=utf-8
"""2026-12-10 加固改动的单元测试。

覆盖四件事：
1. 集合竞价计划：指示价可用时取前 4 只、限价 = 昨收×99.5%；读不到时退化为 8 只×5%。
2. 成交回报按标的聚合成一笔：两笔分笔成交不能记成两笔收益。
3. 空持仓不清本地记录：没有卖单时，"持仓消失"只标注不删除。
4. 状态落盘遇到文件占用会重试，不丢写。
"""
import importlib.util
import json
import os
import sys
import tempfile
import time

import _testenv  # noqa: F401  必须早于 main.py 加载，否则日志写进生产目录

BASE = r'C:\Users\user\掘金'
P01 = r'C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py'
P02 = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
sys.path.insert(0, BASE)

PASS = []
FAIL = []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('{} {}{}'.format('PASS' if cond else 'FAIL', name, '' if not detail else ' | ' + str(detail)))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_plan(m):
    # v17.0 闸门是"去当日横截面中位数"的，且上沿从 -0.3% 收到 -0.8%（深跳空才有 alpha）。
    # 结构上最多只能放行池子的一半（中位数以上的标的去均值后一律 >=0）。
    # 夹具：8 只、间隔 0.6%、从 -4.2% 到 0，中位数 -2.1%，
    # 去均值后为 [-2.1,-1.5,-0.9,-0.3,+0.3,+0.9,+1.5,+2.1]%，
    # 落在 [-6%,-0.8%] 的是前 3 只。
    gaps8 = [0.975, 0.98, 0.985, 0.99, 0.995, 1.0, 1.005, 1.01]   # 对应 -2.5% .. +1.0%
    gaps8 = [-0.042, -0.036, -0.030, -0.024, -0.018, -0.012, -0.006, 0.0]
    uni = {}
    quotes = {}
    for i, g in enumerate(gaps8):
        s = 'SHSE.11%04d' % (i + 1)
        uni[s] = {'pre_close': 100.0, 'amt20': 3e7}
        quotes[s] = {'price': 100.0 * (1 + g)}
    mode, plan, ind = m._plan(uni, quotes)
    med = m._PLAN_MED[0]
    check('竞价：指示价可用', mode == 'indicative', mode)
    check('竞价：中位数 = -2.10%%（实得 %+.4f%%）' % (med * 100), abs(med + 0.021) < 1e-9, med)
    check('竞价：去均值后放行 3 只', len(plan) == 3, len(plan))
    check('竞价：按低开深度排序',
          [p[0] for p in plan] == ['SHSE.110001', 'SHSE.110002', 'SHSE.110003'],
          [p[0] for p in plan])
    check('竞价：限价=昨收×(1-0.8%%+中位跳空)=97.1',
          abs(plan[0][1] - 97.1) < 1e-9, plan[0][1])
    tws = m._sized_weights(len(plan))
    check('竞价：按排名倾斜分配',
          all(abs(p[2] - w) < 1e-9 for p, w in zip(plan, tws)), (plan[0][2], tws[0]))
    # 去均值口径下"中位数附近的标的"必须被挡在门外——这是这个闸门的定义性质
    check('竞价：与中位数持平的标的被排除',
          'SHSE.110005' not in [p[0] for p in plan], [p[0] for p in plan])
    # v17.0 新增：-0.3% 这种浅跳空必须被挡在门外（它扣成本后是负期望）
    check('竞价：浅跳空 -0.30% 被新闸门排除',
          'SHSE.110004' not in [p[0] for p in plan], [p[0] for p in plan])

    # v14.3 合成分：四只票，动量大的一只可以越过低开更深的一只
    u3 = {}
    q3 = {}
    for i, g in enumerate(gaps8):
        s = 'SHSE.11%04d' % (i + 1)
        u3[s] = {'pre_close': 100.0, 'amt20': 3e7, 'mom5': 0.02}
        q3[s] = {'price': 100.0 * (1 + g)}
    u3['SHSE.110001']['mom5'] = -0.02   # 跌最深但没动量
    u3['SHSE.110002']['mom5'] = 0.50    # 跌第二深但动量极强
    mode3, plan3, _ = m._plan(u3, q3, 2, 0.15)
    check('合成分：强动量能越过更深低开', plan3[0][0] == 'SHSE.110002', [p[0] for p in plan3])

    u4 = {}
    q4 = {}
    for i, g in enumerate(gaps8):
        s = 'SHSE.11%04d' % (i + 1)
        u4[s] = {'pre_close': 100.0, 'amt20': 3e7, 'mom5': 0.10}
        q4[s] = {'price': 100.0 * (1 + g)}
    q4['SHSE.110008'] = {'price': 99.95}   # +0.05%，高于中位数，动量再高也不该进
    u4['SHSE.110008']['mom5'] = 0.90
    mode4, plan4, _ = m._plan(u4, q4, 3, 0.15)
    check('合成分：动量再高也不能突破闸门',
          'SHSE.110008' not in [p[0] for p in plan4], [p[0] for p in plan4])

    mode2, plan2, _ = m._plan(uni, {k: {'price': v['pre_close']} for k, v in uni.items()})
    check('竞价：读不到指示价走 fallback', mode2 == 'fallback', mode2)
    check('fallback：8 只以内', len(plan2) <= 8, len(plan2))
    check('fallback：每只 5%', all(abs(p[2] - 0.05) < 1e-9 for p in plan2), plan2[0][2])


def test_poll_aggregate(m):
    m._positions = lambda: {}
    m._API_POS_FAIL = False
    m._POS_EMPTY = {'n': 2, 'since': time.time()}
    m._save = lambda *a, **k: None
    state = {'date': m._today(), 'positions': {'SHSE.110001': {'entry': 100.0, 'kind': 'auction'}},
             'pending_sell': {'SHSE.110001': {'reason': '10:30到点卖出', 'submitted': True}}}
    rows = [
        {'exec_type': 'Trade', 'side': 2, 'symbol': 'SHSE.110001', 'volume': 100,
         'price': 101.0, 'created_at': m._today() + ' 10:30:01',
         'account_id': getattr(m, 'ACCOUNT_ID', '')},
        {'exec_type': 'Trade', 'side': 2, 'symbol': 'SHSE.110001', 'volume': 100,
         'price': 103.0, 'created_at': m._today() + ' 10:30:02',
         'account_id': getattr(m, 'ACCOUNT_ID', '')},
    ]
    m.get_execution_reports = lambda: rows
    m._poll_fills(state)
    trades = state.get('trades') or []
    check('成交回报：两笔合成一笔', len(trades) == 1, len(trades))
    if trades:
        check('成交回报：按成交量加权', abs(trades[0]['exit'] - 102.0) < 1e-6, trades[0]['exit'])
        check('成交回报：收益按均价算', abs(trades[0]['ret'] - 0.02) < 1e-9, trades[0]['ret'])
    check('成交回报：持仓已清', 'SHSE.110001' not in state['positions'], state['positions'])


def test_empty_position_keeps(m):
    m._API_POS_FAIL = False
    m._POS_EMPTY = {'n': 1, 'since': time.time()}
    m._positions = lambda: {}
    m._save = lambda st: None
    m.get_execution_reports = lambda: []
    state = {'positions': {'SHSE.110002': {'entry': 100.0, 'ts': time.time() - 3600,
                                           'kind': 'auction'}}, 'pending_sell': {}}
    m._sync(state)
    check('空持仓：无卖单时保留本地记录', 'SHSE.110002' in state['positions'], state['positions'])

    state3 = {'positions': {'SHSE.110003': {'entry': 100.0, 'ts': time.time() - 3600}},
              'pending_sell': {'SHSE.110003': {'submitted': True, 'px': 99.0,
                                               'ts': time.time() - 30, 'reason': '止损'}}}
    m._POS_EMPTY = {'n': 1, 'since': time.time()}
    m._sync(state3)
    check('空持仓：单次空读不记账', 'SHSE.110003' in state3['positions']
          and not state3.get('trades'), (list(state3['positions']), state3.get('trades')))

    state2 = {'positions': {'SHSE.110002': {'entry': 100.0, 'ts': time.time() - 3600,
                                            'kind': 'auction'}},
              'pending_sell': {'SHSE.110002': {'submitted': True, 'px': 99.0,
                                               'ts': time.time() - 30, 'reason': '止损'}}}
    m._POS_EMPTY = {'n': 2, 'since': time.time()}
    m._sync(state2)
    check('空持仓：有卖单时清记录并记账', 'SHSE.110002' not in state2['positions']
          and len(state2.get('trades') or []) == 1, state2.get('trades'))


def test_save_retry(m):
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, 'state.json')
    m.STATE_PATH = path
    real_replace = os.replace
    calls = {'n': 0}

    def flaky(src, dst):
        calls['n'] += 1
        if calls['n'] <= 2:
            raise PermissionError('locked')
        return real_replace(src, dst)

    os.replace = flaky
    try:
        m._save({'date': '2026-12-10', 'positions': {}})
    finally:
        os.replace = real_replace
    ok = os.path.exists(path)
    check('落盘：被占用会重试后写入', ok and calls['n'] >= 3, calls['n'])
    if ok:
        with open(path, encoding='utf-8') as fh:
            check('落盘：内容完整', json.load(fh).get('date') == '2026-12-10')


def main():
    m02 = load(P02, 'main_02_v141')
    m01 = load(P01, 'main_01_v75')
    test_plan(m02)
    test_poll_aggregate(m02)
    test_empty_position_keeps(m02)
    # 前一个用例把 _save 换成了空函数，落盘用例要用干净的模块
    test_save_retry(load(P02, 'main_02_v141_save'))
    print('\n01：')
    test_poll_aggregate(m01)
    print('\n合计 通过 {} 失败 {}'.format(len(PASS), len(FAIL)))
    if FAIL:
        print('失败项：', FAIL)
        sys.exit(1)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
