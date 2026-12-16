# coding=utf-8
"""v20.0 盘口失衡闸的单元测试。

被测规则（main.py::_mm_obi + _mm_cycle 买腿）：
    五档买卖量失衡 (bid-ask)/(bid+ask) < MM_OBI_MIN(0.25) 一律不挂买单
    取不到五档量（total=0）时返回 None，放行，不能把整个盘面堵死
    MM_OBI_MIN 走 MM_ 前缀，可以被 cb2_params.json 热改
依据：I/M 段 5 日 133 万条 tick，OBI 分档单轮 -6.17 / -5.45 / -5.09bp 单调，
是全套做市研究里唯一没有被证伪的信号。
"""
from __future__ import print_function

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
T184 = os.path.join(HERE, 'test_v184_mm.py')

FAIL = []


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


def load_harness():
    spec = importlib.util.spec_from_file_location('t184h', T184)
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    return h


def main():
    h = load_harness()
    mod = h.load()
    mod.MM_ON = True   # v20.7：生产已关停做市（MM_ON=False），本文件只测 _mm_cycle 的 OBI 闸，手工打开
    print('常量：MM_OBI_MIN=%.2f  MM_MAX=%d  MM_W=%.3f'
          % (mod.MM_OBI_MIN, mod.MM_MAX, mod.MM_W))

    print('\n【1】失衡计算')
    q_bid = {'quotes': [{'bid_p': 100.00, 'ask_p': 100.10, 'bid_v': 900, 'ask_v': 100}]}
    q_ask = {'quotes': [{'bid_p': 100.00, 'ask_p': 100.10, 'bid_v': 100, 'ask_v': 900}]}
    q_mid = {'quotes': [{'bid_p': 100.00, 'ask_p': 100.10, 'bid_v': 500, 'ask_v': 500}]}
    q_nov = {'quotes': [{'bid_p': 100.00, 'ask_p': 100.10}]}
    check('买盘厚 OBI=+0.80', abs(mod._mm_obi(q_bid) - 0.8) < 1e-9, mod._mm_obi(q_bid))
    check('卖盘厚 OBI=-0.80', abs(mod._mm_obi(q_ask) + 0.8) < 1e-9, mod._mm_obi(q_ask))
    check('均衡 OBI=0', abs(mod._mm_obi(q_mid)) < 1e-9, mod._mm_obi(q_mid))
    check('无量数据返回 None', mod._mm_obi(q_nov) is None, mod._mm_obi(q_nov))
    check('空行情返回 None', mod._mm_obi({}) is None and mod._mm_obi(None) is None)

    print('\n【2】买腿闸门')
    books = {'SHSE.110001': (100.00, 100.11)}

    def run_with_vol(bv, av, obi_min=None):
        st = h.setup(mod, books)
        if obi_min is not None:
            mod.MM_OBI_MIN = obi_min
        mod._snapshot = lambda syms: {
            s: {'price': 100.00,
                'quotes': [{'bid_p': 100.00, 'ask_p': 100.11,
                            'bid_v': bv, 'ask_v': av}]}
            for s in syms if s in books}
        mod._mm_cycle(st)
        return len([o for o in mod._SENT if o['side'] == 1])

    old = mod.MM_OBI_MIN
    n = run_with_vol(900, 100, obi_min=0.25)
    check('买盘厚 → 挂买单', n == 1, n)
    n = run_with_vol(100, 900, obi_min=0.25)
    check('卖盘厚 → 不挂', n == 0, n)
    n = run_with_vol(500, 500, obi_min=0.25)      # OBI=0，低于 0.25
    check('均衡盘 → 不挂', n == 0, n)

    print('\n【3】取不到量时不能误杀')
    st = h.setup(mod, books)
    mod.MM_OBI_MIN = 0.25
    mod._snapshot = lambda syms: {
        s: {'price': 100.00, 'quotes': [{'bid_p': 100.00, 'ask_p': 100.11}]}
        for s in syms if s in books}
    mod._mm_cycle(st)
    n = len([o for o in mod._SENT if o['side'] == 1])
    check('无五档量 → 照常挂单', n == 1, n)

    print('\n【4】热改阈值生效')
    n = run_with_vol(100, 900, obi_min=-0.9)
    check('阈值放到 -0.9 → 卖压券也挂', n == 1, n)
    mod.MM_OBI_MIN = old

    print()
    if FAIL:
        print('有失败项（%d 项失败）' % len(FAIL))
        for f in FAIL:
            print('  -', f)
        sys.exit(1)
    print('全部通过')


if __name__ == '__main__':
    main()