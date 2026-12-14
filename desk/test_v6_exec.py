# coding=utf-8
"""在不发单的前提下，把 v6 的选标、权重、拆单计划完整走一遍。

BF_DRY=1 时 _place() 只打印不委托，所以这个脚本可以在休市时段安全运行。
"""
import importlib.util
import os
import sys

os.environ['BF_DRY'] = '1'

from gm.api import set_token

set_token('REDACTED_EMGM_TOKEN')

PATH = r'C:\Users\user\.emgm3\projects\d146b370-eebe-11f1-88b4-522e91f599ba\main.py'
spec = importlib.util.spec_from_file_location('strat6', PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class Ctx(object):
    hold_num = 2


def main():
    print('== 1. 风控状态 ==')
    e, close_hs, ma_hs, crash = mod._risk_state()
    print('沪深300 周线 %.3f / %d周线 %.3f  偏离 %.2f%%  权益仓位 %.0f%%  急跌=%s' % (
        close_hs, mod.REGIME_WEEKS, ma_hs, (close_hs / ma_hs - 1) * 100, e * 100, crash))

    print('\n== 2. 目标权重 ==')
    targets, e = mod._targets(Ctx())
    for s, w in targets:
        print('  %s  %.1f%%' % (s, w * 100))

    print('\n== 3. 当前持仓 ==')
    held, nav = mod._current_weights()
    print('  nav=%.2f  持仓=%s' % (nav, {k: round(v, 4) for k, v in held.items()}))
    drift = 0.0
    for s in set(list(held) + [x for x, _ in targets]):
        drift = max(drift, abs(held.get(s, 0.0) - dict(targets).get(s, 0.0)))
    print('  与目标最大偏差 %.1f%%' % (drift * 100))

    print('\n== 4. 拆单计划（演练，不委托）==')
    n, before = mod._sync(targets)
    print('  合计 %d 笔' % n)

    print('\n== 5. 每只标的的缓冲 ==')
    for s, _ in targets:
        print('  %s 缓冲 %.2f%%' % (s, mod._cushion(s) * 100))

    print('\nOK')


if __name__ == '__main__':
    main()
