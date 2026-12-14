# coding=utf-8
"""***ST v4（核心+卫星）的拆单演练：只算权重与拆单计划，不委托。

BF_DRY=1 时 _place() 只打印不委托，休市时段也能安全跑。
"""
import importlib.util
import os

os.environ['BF_DRY'] = '1'

from gm.api import set_token

set_token('REDACTED_EMGM_TOKEN')

PATH = r'C:\Users\user\.emgm3\projects\7d547636-ef31-11f1-88e6-522e91f599ba\main.py'
spec = importlib.util.spec_from_file_location('steady4', PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class Ctx(object):
    pass


def main():
    held, nav = mod._current_weights()
    print('nav = %.2f' % nav)
    print('当前持仓:')
    for s, w in sorted(held.items(), key=lambda x: -x[1]):
        print('  %-14s %.1f%%' % (s, w * 100))

    e, px, ma, crash = mod._risk_state()
    print('\n风控: 沪深300 %.3f / %d周线 %.3f 偏离 %+.2f%% 急跌=%s 卫星仓位 %.0f%%' % (
        px, mod.REGIME_WEEKS, ma, (px / ma - 1) * 100 if ma else 0, crash, e * 100))

    targets, off = mod._targets(Ctx())
    print('\n目标（合计 %.4f）:' % sum(w for _, w in targets))
    for s, w in sorted(targets, key=lambda kv: -kv[1]):
        print('  %-14s %.1f%%' % (s, w * 100))

    drift = max(abs(held.get(s, 0.0) - dict(targets).get(s, 0.0))
                for s in set(list(held) + [t[0] for t in targets]))
    print('\n最大偏差 %.1f%%' % (drift * 100))

    print('\n拆单计划（演练）:')
    n, before = mod._sync(targets)
    print('\n合计 %d 笔' % n)

    print('\n缓冲:')
    for s, _ in targets:
        print('  %-14s %.2f%%' % (s, mod._cushion(s) * 100))


if __name__ == '__main__':
    main()
