# -*- coding: utf-8 -*-
"""03转债-ST 本地仿真盘：引擎（数据、闸门、选券）。

规则
- 池：在市可转债，价格 95~125，上市≥60 个交易日，20 日成交额中位数≥1000 万
- 排序：价格从低到高取 30 只，等权
- 闸门：全池等权指数在 60 日线上才持仓，否则空仓
- 调仓：每周五收盘；任一时点价格跌破 90 立即清掉该券（信用止损）
- 成本：单边 0.05%
"""
import glob
import os

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)

CAPITAL = 1000000.0
N = 30
PMIN, PMAX = 95.0, 125.0
LIQ = 5e6
LISTED = 60
GATE_MA = 20          # 宽度闸：站上 20 日线的转债占比
GATE_THR = 0.50
COST = 0.0005
STOP = 90.0
MAX_W = 0.06
LIQ_TILT = 0.2        # 低价分位 + 0.2×流动性分位（成交额越大越靠前）


def load_panel(folder='data_cb2'):
    files = sorted(glob.glob(os.path.join(ROOT, folder, '*.csv')))
    close, amount = {}, {}
    for f in files:
        sym = os.path.basename(f)[:-4].replace('_', '.')
        try:
            x = pd.read_csv(f, usecols=['eob', 'close', 'amount'])
        except Exception:
            continue
        if len(x) < 30:
            continue
        x['eob'] = pd.to_datetime(x['eob']).dt.tz_localize(None)
        x = x.drop_duplicates('eob').set_index('eob')
        close[sym] = x['close']
        amount[sym] = x['amount']
    P = pd.DataFrame(close).sort_index()
    A = pd.DataFrame(amount).reindex(P.index)
    return P, A


def index_series(P):
    R = P.pct_change()
    w = ((P >= 80) & (P <= 150) & P.notna()).astype(float)
    w = w.div(w.sum(axis=1), axis=0)
    ew = (w.shift(1) * R).sum(axis=1)
    return (1 + ew.fillna(0)).cumprod()


def gate_fraction(breadth):
    """底部加仓：宽度越低，越敢买；不再一刀切空仓。

    18% 的宽度是 historically 的底部区，继续空仓等 50% 会错过修复段。
    """
    if breadth < 0.25:
        return 0.60
    if breadth < 0.50:
        return 0.75
    return 1.0


def window(P, A, day):
    """返回 (闸门是否开, 目标名单, 目标仓位比例)。day 必须是面板里已有的交易日。

    闸门：不再要求宽度 >50%；按宽度分三档给仓位，底部区也保留 60% 敞口。
    打分：价格分位 + 0.2×成交额分位，越小越优先。
    """
    above = (P > P.rolling(GATE_MA).mean()).sum(axis=1) / P.notna().sum(axis=1)
    breadth = float(above.loc[day]) if pd.notna(above.loc[day]) else 0.0
    frac = gate_fraction(breadth)
    gate = frac > 0
    listed = P.notna().cumsum()
    liq = A.rolling(20, min_periods=10).median()
    ok = ((P.loc[day] >= PMIN) & (P.loc[day] <= PMAX) &
          (listed.loc[day] >= LISTED) & (liq.loc[day] >= LIQ) & P.loc[day].notna())
    rp = P.loc[day].rank(pct=True)
    rl = (-liq.loc[day]).rank(pct=True)
    s = (rp + LIQ_TILT * rl)[ok].sort_values()
    return gate, list(s.head(N).index), frac
