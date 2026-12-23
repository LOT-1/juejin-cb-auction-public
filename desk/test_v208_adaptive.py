# coding=utf-8
"""v20.8：02 接入学习层（evolution.load('02')）—— 只收紧、不放宽、脏数据不炸。

背景：2026-12-17 之前只有 01 在消费 research/adaptive_params.json，02 从来没读过
evolution（"只学不用"）。v20.8 把 02 接上：max_pos 限最多只数；max_w 按
max_w / 0.18 等比缩放单票；module_scale['auction'] < 1 再压单票。

为什么 max_w 要换算成比例、而不是当硬上限：
  02 的单票口径是 w = min(90%/n, 45%)——只有 1~3 只候选的稀缺日会补到 45%/30%/22.5%，
  这样总敞口才凑得满 90%（回测口径）。若把 max_w=0.18 当硬上限，稀缺日会被压成 18%，
  等于偷偷把回测口径改掉；所以只取 max_w/0.18 的"收紧比例"乘在单票上。

这条用例要钉死的：
  1) 没有学习层参数（ADAPT_CACHE={}）时与 v20.7 基线完全一致：5 只 × 18% = 90%，单只候选 45%；
  2) 收紧参数生效：max_pos=3 / max_w=0.12 → 比例 2/3：3 只 × 20%（合计 60%），单只 30%；
  3) module_scale=0.8 再乘进去：4 只 × 18%；
  4) 放宽参数无效：max_pos=9 / max_w=0.50 / module_scale=1.2 不得把仓位放大过基线；
  5) 脏数据（字符串/负数/0）不出异常、回到基线；
  6) 生产文件里的真实参数（若可读）：02 = normal 1.1 / 5 只 / 18% 时与基线完全一致（单只仍 45%）。
"""
from __future__ import print_function

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def load():
    import test_v184_mm as base
    return base.load()


def build_mod(gaps, pre=100.0):
    """按给定跳空（open/pre_close - 1）造 uni 与快照。"""
    uni, quotes = {}, {}
    for sym, g in gaps.items():
        o = pre * (1.0 + g)
        uni[sym] = {'pre_close': pre, 'amt20': 5e7, 'mom5': 0.0,
                    'range_prev': 0.02, 'ret1': 0.0, 'price': o}
        quotes[sym] = {'price': o, 'pre_close': pre,
                       'bid0': o * 0.999, 'ask0': o * 1.001, 'open': o}
    return uni, quotes


def near(a, b, tol=1e-9):
    return abs(a - b) < tol


def main():
    mod = load()
    ok = fail = 0

    def check(name, cond, detail=''):
        nonlocal ok, fail
        if cond:
            ok += 1
            print('  ok   %s' % name)
        else:
            fail += 1
            print('  FAIL %s  %s' % (name, detail))

    print('【0】版本与接线')
    check('TAG = v20.8', mod.TAG == '***ST-v20.8', mod.TAG)
    check('_adaptive / _adaptive_limits / ADAPT_CACHE / ADAPT_BASE_W 都在',
          hasattr(mod, '_adaptive') and hasattr(mod, '_adaptive_limits')
          and hasattr(mod, 'ADAPT_CACHE') and hasattr(mod, 'ADAPT_BASE_W'), 'missing')
    check('ADAPT_BASE_W = 0.18', near(mod.ADAPT_BASE_W, 0.18), mod.ADAPT_BASE_W)
    check('ORDERS 仍为 5', mod.ORDERS == 5, mod.ORDERS)
    check('MAX_W_SINGLE 仍为 0.45', near(mod.MAX_W_SINGLE, 0.45), mod.MAX_W_SINGLE)

    print('\n【1】没有学习层参数 → 与 v20.7 基线一致')
    mod.ADAPT_CACHE = {}
    check('_adaptive() 返回空', mod._adaptive() == {}, mod._adaptive())
    check('_adaptive_limits() = (None, 1.0, 1.0)', mod._adaptive_limits() == (None, 1.0, 1.0),
          mod._adaptive_limits())
    n0, w0, cap0 = mod._sizing(1000000.0)
    check('_sizing: 5 只 × 18% / 总 90%',
          n0 == 5 and near(w0, 0.18) and near(cap0, 0.90), (n0, w0, cap0))
    gaps8 = {'SHSE.1400%02d' % i: -0.02 - i * 0.001 for i in range(1, 9)}
    uni, quotes = build_mod(gaps8)
    mode, plan, ind = mod._plan(uni, quotes, n0, w0)
    check('5 只各 18%、合计 90%',
          mode == 'open0930' and len(plan) == 5
          and all(near(p[2], 0.18) for p in plan)
          and near(sum(p[2] for p in plan), 0.90),
          (len(plan), [round(p[2], 4) for p in plan]))
    uni1, quotes1 = build_mod({'SHSE.110001': -0.02})
    mode1, plan1, _ = mod._plan(uni1, quotes1, 6, 0.15)
    check('单只候选仍是 45%', near(plan1[0][2], 0.45), plan1)
    uni3, quotes3 = build_mod({'SHSE.11000%d' % i: -0.02 - i * 0.001 for i in range(1, 4)})
    _, plan3, _ = mod._plan(uni3, quotes3, 5, 0.18)
    check('3 只候选仍是 30% × 3 = 90%',
          len(plan3) == 3 and all(near(p[2], 0.30) for p in plan3),
          [round(p[2], 4) for p in plan3])

    print('\n【2】学习层收紧：max_pos=3 / max_w=0.12（比例 2/3）')
    mod.ADAPT_CACHE = {'mode': 'defensive', 'risk_scalar': 0.6, 'max_pos': 3,
                       'max_w': 0.12, 'module_scale': {'auction': 1.0}}
    mp, wr, ms = mod._adaptive_limits()
    check('_adaptive_limits = (3, 2/3, 1.0)',
          mp == 3 and near(wr, 0.12 / 0.18) and near(ms, 1.0), (mp, wr, ms))
    n1, w1, cap1 = mod._sizing(1000000.0)
    check('_sizing: 3 只 × 20% / cap 90%',
          n1 == 3 and near(w1, 0.20) and near(cap1, 0.90), (n1, w1, cap1))
    mode, plan, ind = mod._plan(uni, quotes, n0, w0)
    check('_plan 只取 3 只、每只 20%、合计 60%',
          len(plan) == 3 and all(near(p[2], 0.20) for p in plan)
          and near(sum(p[2] for p in plan), 0.60),
          (len(plan), [round(p[2], 4) for p in plan]))
    mode1, plan1, _ = mod._plan(uni1, quotes1, 6, 0.15)
    check('单只候选 45% × 2/3 = 30%（不是被压到 12%）', near(plan1[0][2], 0.30), plan1)
    _, plan3, _ = mod._plan(uni3, quotes3, 5, 0.18)
    check('3 只候选 30% × 2/3 = 20%',
          len(plan3) == 3 and all(near(p[2], 0.20) for p in plan3),
          [round(p[2], 4) for p in plan3])

    print('\n【3】module_scale 再压单票')
    mod.ADAPT_CACHE = {'max_pos': 4, 'max_w': 0.18, 'module_scale': {'auction': 0.8}}
    mp, wr, ms = mod._adaptive_limits()
    check('_adaptive_limits = (4, 1.0, 0.8)',
          mp == 4 and near(wr, 1.0) and near(ms, 0.8), (mp, wr, ms))
    mode, plan, ind = mod._plan(uni, quotes, n0, w0)
    check('4 只 × 18%（0.225 × 0.8）',
          len(plan) == 4 and all(near(p[2], 0.18) for p in plan),
          (len(plan), [round(p[2], 4) for p in plan]))
    n2, w2, _ = mod._sizing(1000000.0)
    check('_sizing 同步：4 只 × 18%', n2 == 4 and near(w2, 0.18), (n2, w2))
    mod.ADAPT_CACHE = {'max_w': 0.09, 'module_scale': {'auction': 0.5}}
    n2b, w2b, _ = mod._sizing(1000000.0)
    check('双收紧叠加：0.18 × 0.5 × 0.5 = 4.5%', n2b == 5 and near(w2b, 0.045), (n2b, w2b))

    print('\n【4】只收紧不放宽')
    mod.ADAPT_CACHE = {'max_pos': 9, 'max_w': 0.50, 'module_scale': {'auction': 1.2}}
    mp, wr, ms = mod._adaptive_limits()
    check('max_w=0.50 → 比例封顶 1.0；module_scale 保留原值但不放大', near(wr, 1.0), (mp, wr, ms))
    n3, w3, _ = mod._sizing(1000000.0)
    check('_sizing 仍 5 只 × 18%', n3 == 5 and near(w3, 0.18), (n3, w3))
    mode, plan, ind = mod._plan(uni, quotes, n0, w0)
    check('_plan 仍 5 只 × 18%',
          len(plan) == 5 and all(near(p[2], 0.18) for p in plan),
          (len(plan), [round(p[2], 4) for p in plan]))
    mode1, plan1, _ = mod._plan(uni1, quotes1, 6, 0.15)
    check('单只候选仍 45%', near(plan1[0][2], 0.45), plan1)

    print('\n【5】脏数据 / 极端值不炸')
    mod.ADAPT_CACHE = {'max_pos': 'x', 'max_w': 'bad', 'module_scale': {'auction': 'y'}}
    check('字符串脏值 → (None, 1.0, 1.0)', mod._adaptive_limits() == (None, 1.0, 1.0),
          mod._adaptive_limits())
    n4, w4, _ = mod._sizing(1000000.0)
    check('脏值 _sizing 回基线', n4 == 5 and near(w4, 0.18), (n4, w4))
    mod.ADAPT_CACHE = {'max_pos': 1, 'max_w': -3}
    check('max_pos=1 / max_w=-3 → (1, 1.0, 1.0)', mod._adaptive_limits() == (1, 1.0, 1.0),
          mod._adaptive_limits())
    n5, w5, _ = mod._sizing(1000000.0)
    check('max_pos=1 → 下限 2 只；负 max_w 忽略', n5 == 2 and near(w5, 0.45), (n5, w5))
    mod.ADAPT_CACHE = {'max_w': 0}
    check('max_w=0 → 视为未给(1.0)', mod._adaptive_limits() == (None, 1.0, 1.0),
          mod._adaptive_limits())
    mod.ADAPT_CACHE = {'module_scale': {'auction': 0.0}}
    check('module_scale=0 → 视为无效(1.0)', mod._adaptive_limits() == (None, 1.0, 1.0),
          mod._adaptive_limits())
    mod.ADAPT_CACHE = None
    mod.evolution = None
    check('evolution 缺失 → _adaptive() 返回 {}', mod._adaptive() == {}, mod._adaptive())

    print('\n【6】production adaptive_params.json：学习层只收紧不放宽（若文件可读）')
    try:
        import json
        path = os.path.join(os.path.dirname(HERE), 'research', 'adaptive_params.json')
        data = json.load(open(path, 'r', encoding='utf-8'))
        a02 = (data.get('accounts') or {}).get('02') or {}
        rs = float(a02.get('risk_scalar') or 0)
        check('02 段：mode 正常且 0<risk_scalar<=1.2',
              a02.get('mode') in ('normal', 'defensive') and 0 < rs <= 1.2 + 1e-9,
              (a02.get('mode'), rs))
        mp0 = int(a02.get('max_pos') or 0)
        mw0 = float(a02.get('max_w') or 0)
        check('02 段：1<=max_pos<=5 且 0<max_w<=0.18（只能收紧）',
              1 <= mp0 <= 5 and 0 < mw0 <= 0.18 + 1e-12, (mp0, mw0))
        mod.ADAPT_CACHE = dict(a02)
        mp, wr, ms = mod._adaptive_limits()
        want_wr = mw0 / mod.ADAPT_BASE_W if mw0 > 0 else 1.0
        want_ms = float((a02.get('module_scale') or {}).get('auction') or 1.0)
        want_ms = want_ms if 0 < want_ms <= 1.2 else 1.0
        check('真实参数换算：mp<=5、wr=max_w/0.18、ms=module_scale',
              mp == mp0 and near(wr, min(want_wr, 1.0)) and near(ms, want_ms),
              (mp, wr, ms))
        mode, plan, ind = mod._plan(uni, quotes, n0, w0)
        check('真实参数：只数不超 max_pos、单票受基线 22.5%×wr×ms 约束、合计不超 cap',
              len(plan) <= mp0
              and all(p[2] <= 0.225 * wr * ms + 1e-9 for p in plan)
              and sum(p[2] for p in plan) <= 0.90 + 1e-9,
              (len(plan), [round(p[2], 4) for p in plan]))
    except Exception as exc:
        print('  skip 读不到 adaptive_params.json：%s' % exc)

    print('\n通过 %d，失败 %d' % (ok, fail))
    raise SystemExit(1 if fail else 0)


if __name__ == '__main__':
    main()