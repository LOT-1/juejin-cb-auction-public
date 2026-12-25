# coding=utf-8
"""v20.1：复合打分接线测试

这条用例存在的唯一理由：_rank_cands 从 v14.5 起就有定义，却整整没被 _plan 调用。
只测"函数能算对分"是抓不到这个 bug 的——必须测"选出来的券是不是按分数排的"。

核心用例：给一个"深低开但5日动量极差"的券和一个"浅低开但动量很好"的券，
复合分必须让后者进、前者出。若退回纯低开深度，这条必然失败。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = EMGM3_HOME + r'\projects\00000001-0000-4000-8000-000000000001\main.py'


def load():
    """复用 test_v184_mm 的桩环境（策略文件依赖掘金 SDK，不能裸 import）。"""
    import test_v184_mm as base
    return base.load()


def build_mod(m, gaps, mom=None, amt=None, pre=100.0):
    uni, quotes = {}, {}
    for sym, g in gaps.items():
        uni[sym] = {'pre_close': pre, 'amt20': (amt or {}).get(sym, 5e7),
                    'mom5': (mom or {}).get(sym, 0.0), 'range_prev': 0.02,
                    'price': pre * (1 + g)}
        quotes[sym] = {'price': pre * (1 + g), 'pre_close': pre,
                       'bid0': pre * (1 + g) * 0.999, 'ask0': pre * (1 + g) * 1.001,
                       'open': pre * (1 + g)}
    return uni, quotes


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

    print('【0】版本')
    check('TAG = v20.8', mod.TAG == '***ST-v20.8', mod.TAG)
    check('ORDERS = 5', mod.ORDERS == 5, mod.ORDERS)
    check('死代码 _sized_weights 已删除', not hasattr(mod, '_sized_weights'), 'still there')
    check('死代码 _unit_weight 已删除', not hasattr(mod, '_unit_weight'), 'still there')
    check('死常量 MAX_ORDERS 已删除', not hasattr(mod, 'MAX_ORDERS'), 'still there')
    check('MAX_W_SINGLE = 0.45', abs(mod.MAX_W_SINGLE - 0.45) < 1e-12, mod.MAX_W_SINGLE)

    print('\n【1】复合分必须压过纯深度')
    # 三只（两只时 z 恒为 ±1，正负会精确抵消，测不出差异）：
    #   A 跌 2.5% 动量 -8%（阴跌）  B 跌 0.9% 动量 +3%（洗盘）  C 跌 1.2% 动量 0
    # z(-gap) = +1.392 / -0.912 / -0.480
    # z(mom5) = -1.363 / +1.005 / +0.359
    # score  = +0.012 / +0.037 / -0.048 → B 第一，而纯深度会把 A 排第一
    gaps = {'SHSE.110001': -0.025, 'SHSE.110002': -0.009, 'SHSE.110003': -0.012}
    mom = {'SHSE.110001': -0.08, 'SHSE.110002': 0.03, 'SHSE.110003': 0.0}
    uni, quotes = build_mod(mod, gaps, mom=mom)
    mode, plan, ind = mod._plan(uni, quotes, 1, 0.15)
    picked = [p[0] for p in plan]
    check('纯深度选 A，复合分应选 B', picked == ['SHSE.110002'], picked)
    mode, plan3, ind = mod._plan(uni, quotes, 3, 0.15)
    order = [p[0] for p in plan3]
    check('三只全序为 B>A>C', order == ['SHSE.110002', 'SHSE.110001', 'SHSE.110003'], order)

    print('\n【2】动量相同时退回深度（不出错）')
    uni, quotes = build_mod(mod, {'SHSE.110001': -0.025, 'SHSE.110002': -0.009})
    mode, plan, ind = mod._plan(uni, quotes, 1, 0.15)
    picked = [p[0] for p in plan]
    check('选中更深的那只', picked == ['SHSE.110001'], picked)

    print('\n【3】流动性倾斜生效')
    gaps = {'SHSE.110001': -0.010, 'SHSE.110002': -0.010, 'SHSE.110003': -0.010}
    amt = {'SHSE.110001': 2.2e7, 'SHSE.110002': 3e7, 'SHSE.110003': 3e9}
    uni, quotes = build_mod(mod, gaps, amt=amt)
    mode, plan, ind = mod._plan(uni, quotes, 1, 0.15)
    picked = [p[0] for p in plan]
    check('同跳空时选成交额最大的', picked == ['SHSE.110003'], picked)

    print('\n【4】仓位：线上只数由 _sizing 决定，等权 18%')
    n_real, w_real, cap_real = mod._sizing(1000000.0)
    check('100 万 → 5 只', n_real == 5, n_real)
    gaps = {'SHSE.1400%02d' % i: -0.02 - i * 0.001 for i in range(1, 9)}
    uni, quotes = build_mod(mod, gaps)
    mode, plan, ind = mod._plan(uni, quotes, n_real, w_real)
    ws = [round(p[2], 6) for p in plan]
    check('5 只各 18%', len(plan) == 5 and all(abs(w - 0.18) < 1e-9 for w in ws), ws)
    check('合计 90%', abs(sum(p[2] for p in plan) - 0.90) < 1e-6, sum(p[2] for p in plan))

    print('\n【5】稀缺日补满：1 只候选投 45%')
    uni, quotes = build_mod(mod, {'SHSE.110001': -0.02})
    mode, plan, ind = mod._plan(uni, quotes, 6, 0.15)
    check('单只 45%（旧版 35%）', abs(plan[0][2] - 0.45) < 1e-12, plan[0][2])

    print('\n【6】_rank_cands 本身：并列与异常不炸')
    rows = [('A', -0.01), ('B', -0.01)]
    uni = {'A': {'mom5': 0.0, 'amt20': 5e7}, 'B': {'mom5': 0.0, 'amt20': 5e7}}
    out = mod._rank_cands(rows, uni)
    check('完全并列时返回两只', len(out) == 2, out)
    check('异常输入不抛', mod._rank_cands([], {}) == [], 'empty')
    check('单只输入原样返回', mod._rank_cands([('C', -0.02)], {}) == [('C', -0.02)])

    print('\n通过 %d，失败 %d' % (ok, fail))
    raise SystemExit(1 if fail else 0)


if __name__ == '__main__':
    main()