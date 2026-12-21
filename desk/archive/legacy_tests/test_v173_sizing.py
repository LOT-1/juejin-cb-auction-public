# coding=utf-8
"""v17.3 仓位规则的单元测试（取代 v17.2 版）。

被测规则（main.py::_sized_weights）：
    核心 min(n, MAX_ORDERS=4) 只，每只名义 MAX_W_SINGLE=35%
    卫星 (n-4) 只，每只名义 W_SAT=2%
    合计超过 MAX_EXPOSURE=90% 时按比例缩到 90%（乘 (1-1e-9) 给下游累加留容差）
    小资金分支（base≠WEIGHT）仍走 TILT，与 v16.1 逐位一致

要点：
1. n≤4：等价于 min(90%/n, 35%)，与 v17.1 同构，n=4 恰好 22.5%×4=90%。
2. n>4：前 4 只拿大头，第 5 名起压到 2% 名义，归一后约 1.2%——这是"加笔数不加风险"。
3. 任何 n 下总敞口 ≤ 90%、单票 ≤ 35%，权重单调不增。
4. 小资金 3 只×0.20 不得被核心/卫星逻辑污染。
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import test_v161_median as harness  # noqa: E402  复用它的 gm 打桩与 load()

FAIL = []
EPS = 1e-6


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        FAIL.append(name)
        print('  FAIL %s  %s' % (name, extra))


def main():
    mod = harness.load()
    print('常量：MAX_ORDERS=%d MAX_SAT=%d MAX_NAMES=%d W_SAT=%.2f MAX_W_SINGLE=%.2f'
          % (mod.MAX_ORDERS, mod.MAX_SAT, mod.MAX_NAMES, mod.W_SAT, mod.MAX_W_SINGLE))

    print('\n【0】常量口径')
    check('核心 4 只', mod.MAX_ORDERS == 4, mod.MAX_ORDERS)
    check('卫星 10 只', mod.MAX_SAT == 10, mod.MAX_SAT)
    check('最大挂单 14 只', mod.MAX_NAMES == 14, mod.MAX_NAMES)
    check('卫星 2%', abs(mod.W_SAT - 0.02) < 1e-12, mod.W_SAT)
    check('单票硬顶 35%', abs(mod.MAX_W_SINGLE - 0.35) < 1e-12, mod.MAX_W_SINGLE)
    check('版本号已推进', mod.TAG == '***ST-v17.3', mod.TAG)

    print('\n【1】n≤4：与 v17.1 同构')
    for n, each in ((1, 0.35), (2, 0.35), (3, 0.30), (4, 0.225)):
        ws = mod._sized_weights(n)
        check('n=%d 每只 %.4f（实得 %.4f）' % (n, each, ws[0]), abs(ws[0] - each) < EPS, ws)
        check('n=%d 等权（极差 %.2e）' % (n, max(ws) - min(ws)),
              max(ws) - min(ws) < EPS, ws)

    print('\n【2】n>4：核心 + 卫星')
    ws = mod._sized_weights(6)
    core, sat = ws[:4], ws[4:]
    check('n=6 核心 4 只 %.5f（期望 0.35×0.625）' % core[0], abs(core[0] - 0.21875) < EPS, core)
    check('n=6 卫星 2 只 %.5f（期望 0.02×0.625）' % sat[0], abs(sat[0] - 0.0125) < EPS, sat)
    check('n=6 卫星只占核心的 %.1f%%' % (sat[0] / core[0] * 100),
          sat[0] / core[0] < 0.08, sat[0] / core[0])
    ws10 = mod._sized_weights(10)
    check('n=10 共 10 只', len(ws10) == 10, len(ws10))
    check('n=10 核心占比 %.1f%%' % (sum(ws10[:4]) / sum(ws10) * 100),
          abs(sum(ws10[:4]) / sum(ws10) - 4 * 0.35 / 1.52) < 1e-4, sum(ws10[:4]) / sum(ws10))

    print('\n【3】不变量：总敞口、单票上限、单调性')
    for n in range(1, mod.MAX_NAMES + 1):
        w = mod._sized_weights(n)
        check('n=%d 总敞口 ≤90%%（%.6f）' % (n, sum(w)), sum(w) <= mod.MAX_EXPOSURE + 1e-12, sum(w))
        check('n=%d 单票 ≤35%%（%.4f）' % (n, max(w)), max(w) <= mod.MAX_W_SINGLE + 1e-12, max(w))
        check('n=%d 单调不增' % n, all(w[i] >= w[i + 1] - 1e-12 for i in range(len(w) - 1)), w)
    check('满仓日（n≥4）都吃满 90%',
          all(abs(sum(mod._sized_weights(n)) - 0.90) < EPS for n in (4, 5, 6, 14)),
          [round(sum(mod._sized_weights(n)), 6) for n in (4, 5, 6, 14)])

    print('\n【4】小资金分支不得被污染')
    w20 = mod._sized_weights(3, 0.20)
    check('3 只合计 60%%（实得 %.4f）' % sum(w20), abs(sum(w20) - 0.60) < 1e-9, sum(w20))
    check('仍按 TILT 倾斜（第1名 = 0.6×1.25/3.45 = %.4f）' % w20[0],
          abs(w20[0] - 0.60 * 1.25 / 3.45) < 1e-9, w20)
    check('奇数只数也不会冒出卫星仓',
          len(mod._sized_weights(5, 0.20)) == 5 and
          min(mod._sized_weights(5, 0.20)) > 0.10, mod._sized_weights(5, 0.20))

    print('\n【5】_sizing 口径')
    n, w, cap = mod._sizing(1000000)
    check('100 万 → %d 只（核心4+卫星10）' % mod.MAX_NAMES, n == mod.MAX_NAMES, n)
    check('100 万 → 单只基准 0.15', abs(w - 0.15) < 1e-12, w)
    check('100 万 → 敞口 90%', abs(cap - 0.90) < 1e-12, cap)
    n2, w2, c2 = mod._sizing(50000)
    check('5 万 → 3 只×0.20×60%', (n2, round(w2, 2), round(c2, 2)) == (3, 0.20, 0.60),
          (n2, w2, c2))

    print('\n【6】_plan 端到端：6 只候选 → 4 核心 + 2 卫星')
    uni, quotes = {}, {}
    # 夹具同 e2e：6 只深跳空 + 6 只与中位持平。-7.0%~-3.8% 与 -2.0% 的中位数是 -2.9%，
    # 深档去均值后落在 [-4.1,-0.9] 全部在闸内，平档去均值后 +0.9% 全部出局。
    gaps = [-0.070, -0.062, -0.055, -0.048, -0.043, -0.038] + [-0.020] * 6
    for i, gp in enumerate(gaps):
        s = 'SHSE.11%04d' % (i + 1)
        uni[s] = {'pre_close': 100.0, 'amt20': 3e7, 'mom5': 0.01}
        quotes[s] = {'price': 100.0 * (1 + gp), 'open': 100.0 * (1 + gp)}
    mode, plan, _ind = mod._plan(uni, quotes, mod.MAX_NAMES, mod.WEIGHT)
    check('方式 indicative', mode == 'indicative', mode)
    check('闸门内 6 只', len(plan) == 6, len(plan))
    exp = mod._sized_weights(len(plan))
    check('逐只等于 _sized_weights(%d)' % len(plan),
          all(abs(p[2] - w) < 1e-9 for p, w in zip(plan, exp)),
          ([round(p[2], 4) for p in plan], [round(w, 4) for w in exp]))
    check('合计在 90%% 以内（%.6f）' % sum(p[2] for p in plan),
          sum(p[2] for p in plan) <= 0.90 + 1e-12, sum(p[2] for p in plan))

    print('\n%s（%d 项失败）' % ('全部通过' if not FAIL else '有失败项', len(FAIL)))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
