# -*- coding: utf-8 -*-
"""可转债 T+0 第二轮：只测“回踩/低吸”形态，确认 3/5/8 只的差异。"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'strategies'))
from research_cb_intraday import load, backtest  # noqa: E402


def main():
    close, op, hi, lo, amt = load()
    print('panel', close.shape, close.index.min(), close.index.max(), flush=True)
    out = []
    for maxpos in (3, 5, 8):
        s, _, _ = backtest(close, op, hi, lo, amt, mode='rev', maxpos=maxpos, gate=True)
        s.update(mode='rev', maxpos=maxpos, gate=True)
        s['oos'] = backtest(close, op, hi, lo, amt, mode='rev', maxpos=maxpos, gate=True,
                            start='2024-01-01')[0]
        out.append(s)
        print('rev maxpos=%d gate=True CAGR %.1f%% MDD %.1f%% 胜率 %.1f%% 均 %.2f%% 交易 %d | OOS CAGR %.1f%% MDD %.1f%%' % (
            maxpos, s['cagr'], s['mdd'], s['win'], s['avg'], s['trades'],
            s['oos']['cagr'], s['oos']['mdd']), flush=True)
    path = os.path.join(BASE, 'strategies', 'cb_intraday_research_v2.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
    print('written', path, flush=True)


if __name__ == '__main__':
    main()
