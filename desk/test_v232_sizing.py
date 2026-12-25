# coding=utf-8
"""v23.2 回归：01 卫星逆波动/协方差/目标波动缩放必须使用最近 60 个交易日。

旧代码把 _close_df(symbol, 320) 的全部收盘塞进 _weights，波动与协方差实际
用了一年多窗口；回测 backtest_v10.run2 只取最近 60 个交易日（pos-60:pos）。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import importlib.util
import os

import numpy as np
import pandas as pd

os.environ['BF_DRY'] = '1'

MAIN = EMGM3_HOME + r'\projects\etf_core_sat_20261223\main.py'
spec = importlib.util.spec_from_file_location('etf01_v232', MAIN)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s  %s  %s' % ('PASS' if cond else 'FAIL', name, extra))


def series(early, late, n=320):
    idx = pd.bdate_range('2024-01-01', periods=n)
    r = np.r_[np.tile([early, -early], (n - 60) // 2),
              np.tile([late, -late], 30)]
    px = 100.0 * np.cumprod(1.0 + r[:n])
    return pd.Series(px, index=idx)


def main():
    print('\n[1] 版本与常量')
    check('TAG=**ST-v23.2', m.TAG == '**ST-v23.2', m.TAG)
    check('VOL_WIN=60', m.VOL_WIN == 60, m.VOL_WIN)
    check('ENTRY_UP=4', m.ENTRY_UP == 4, m.ENTRY_UP)
    check('WEIGHT_CAP=0.85', abs(m.WEIGHT_CAP - 0.85) < 1e-12, m.WEIGHT_CAP)
    check('UNIVERSE 10 只', len(m.UNIVERSE) == 10, len(m.UNIVERSE))

    print('\n[2] 逆波动权重看近 60 日，不被一年前旧波动主导')
    # A 早期高波、近期低波；B 早期低波、近期高波。旧 320 日窗口会重仓 B，
    # 正确的 60 日窗口应重仓 A。
    closes = {'A': series(0.030, 0.001), 'B': series(0.001, 0.030)}
    w, vols = m._weights(['A', 'B'], closes)
    check('新窗口重仓近期低波 A（单只上限 0.85）',
          abs(w['A'] - 0.85) < 1e-9 and abs(w['B'] - 0.15) < 1e-9, w)
    check('波动读数反映近期 A 低 B 高', vols['A'] < vols['B'], vols)

    print('\n[3] 目标波动缩放使用 60 日协方差')
    # 两只完全同向、近期日波动 3%：组合年化波动约 47%，应被压到 30% 以下。
    hi = series(0.001, 0.030)
    w2, _ = m._weights(['A', 'B'], {'A': hi, 'B': hi.copy()})
    check('高波组合缩放后权重和<1', sum(w2.values()) < 0.80, sum(w2.values()))
    check('缩放后仍等权', abs(w2['A'] - w2['B']) < 1e-9, w2)
    lo = series(0.001, 0.002)
    w3, _ = m._weights(['A', 'B'], {'A': lo, 'B': lo.copy()})
    check('低波组合不缩仓', abs(sum(w3.values()) - 1.0) < 1e-9, sum(w3.values()))

    print('\n[4] 静态口径已锁定')
    src = open(MAIN, encoding='utf-8').read()
    check('波动切片在位', 'r = r.iloc[-VOL_WIN:]' in src)
    check('协方差切片在位', 'rets = rets.iloc[-VOL_WIN:]' in src)
    check('入场确认 r20>0 在位', 'and r60 > 0 and r20 > 0' in src)
    check('单只权重上限在位', 'w[s] = min(w[s], WEIGHT_CAP)' in src)
    check('_weights 仍接收 _close_df(320) 的长序列', '_close_df(symbol, 320)' in src)

    print('\n共 %d 项，通过 %d，失败 %d' % (len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == '__main__':
    main()