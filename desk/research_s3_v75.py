# -*- coding: utf-8 -*-
"""01 S3 首板回调：日线代理事件研究。

没有 A 股分钟线，所以只能近似：
- 用日线 close 近似 14:25 买入价；
- 次日 open 近似 09:35 兑现价；
- 首板用“收盘涨幅达到板幅”近似，不含封单额、市值、板块数。

目的不是复刻 S3，而是检验一个具体问题：隔日高开 1.5%~3% 的 S3 票，
继续拿到收盘是否比开盘直接卖更好。
"""
import os
import numpy as np
import pandas as pd

BASE = r'C:\Users\user\掘金\data_all'
COST = 0.0008


def load():
    close = pd.read_parquet(os.path.join(BASE, 'mx_close.parquet'))
    open_ = pd.read_parquet(os.path.join(BASE, 'mx_open.parquet'))
    high = pd.read_parquet(os.path.join(BASE, 'mx_high.parquet'))
    low = pd.read_parquet(os.path.join(BASE, 'mx_low.parquet'))
    amount = pd.read_parquet(os.path.join(BASE, 'mx_amount.parquet'))
    cols = close.columns.intersection(open_.columns).intersection(high.columns).intersection(low.columns).intersection(amount.columns)
    close, open_, high, low, amount = [x[cols] for x in (close, open_, high, low, amount)]
    uni = pd.read_csv(os.path.join(BASE, 'universe.csv'))
    uni = uni.set_index('symbol')
    return close, open_, high, low, amount, uni


def limit_threshold(sym, name):
    n = str(name or '')
    if 'ST' in n.upper() or '退' in n:
        return 0.05
    if sym.startswith('SHSE.688') or sym.startswith('SZSE.300') or sym.startswith('SZSE.301'):
        return 0.20
    if sym.startswith('BJSE') or sym.startswith('SZSE.8') or sym.startswith('SZSE.4'):
        return 0.30
    return 0.10


def main():
    close, open_, high, low, amount, uni = load()
    pre = close.shift(1)
    ret = close / pre - 1.0
    thr = pd.Series({s: limit_threshold(s, uni.loc[s, 'name'] if s in uni.index else '') for s in close.columns})
    limit_up = ret.ge(thr - 0.002, axis=1)
    first = limit_up & ~limit_up.shift(1).fillna(False)
    entry_flag = first.shift(1).fillna(False)
    entry_pct = close / pre - 1.0
    entry_low = low
    entry_amt = amount
    ok = entry_flag & (entry_pct >= -0.03) & (entry_pct <= 0.03) & entry_low.ge(pre * 0.97) & entry_amt.ge(5e7)
    # ST/退市剔除
    bad = []
    for s in close.columns:
        nm = str(uni.loc[s, 'name']) if s in uni.index else ''
        if 'ST' in nm.upper() or '退' in nm:
            bad.append(s)
    if bad:
        ok[bad] = False
    rows = []
    idx = close.index
    for i in range(1, len(idx) - 1):
        syms = ok.iloc[i]
        if not syms.any():
            continue
        nxt = i + 1
        for s in syms[syms].index:
            e = float(close.iloc[i][s])
            op = float(open_.iloc[nxt][s])
            cl = float(close.iloc[nxt][s])
            hi = float(high.iloc[nxt][s])
            lo = float(low.iloc[nxt][s])
            if not all(np.isfinite([e, op, cl, hi, lo])) or e <= 0 or op <= 0:
                continue
            gap = op / e - 1.0
            rows.append({'date': idx[i], 'symbol': s, 'entry': e,
                         'gap': gap, 'oc': cl / op - 1.0,
                         'low_after_open': lo / op - 1.0,
                         'high_after_open': hi / op - 1.0,
                         'nxt_open_ret': gap - COST})
    e = pd.DataFrame(rows)
    print('S3 代理事件', len(e), '日期', e['date'].min().date(), '->', e['date'].max().date())
    if e.empty:
        return
    e['bucket'] = pd.cut(e['gap'], [-1, 0, 0.015, 0.03, 0.05, 1],
                         labels=['<0', '0~1.5%', '1.5~3%', '3~5%', '>5%'])
    print('\n隔日开盘 gap 分组：')
    print(e.groupby('bucket', observed=True).agg(n=('gap', 'size'), mean_gap=('gap', 'mean'),
                                                  mean_oc=('oc', 'mean'), win=('oc', lambda x: (x > 0).mean())).to_string())
    # v75 近似：gap>=1.5% 且不破开盘 -> 2% trail；gap<1.5% 开盘卖
    def v75_ret(r):
        if r['gap'] < 0.015:
            return r['nxt_open_ret']
        # 持有后，若盘中从开盘回撤2%则按开盘-2%走，否则收盘走
        if r['low_after_open'] <= -0.02:
            return 0.98 * (1 + r['gap']) / 1.0 - 1.0 - COST
        return (1 + r['gap']) * (1 + r['oc']) - 1.0 - COST
    e['ret_v74'] = e['nxt_open_ret']
    e['ret_v75'] = e.apply(v75_ret, axis=1)
    # v74 对 gap>=3% 也持有；这里只比较 v75 的 1.5~3 分支，所以 v74 统一开盘卖
    print('\nv74 开盘卖：n=%d mean=%+.5f win=%.2f%%' % (len(e), e['ret_v74'].mean(), (e['ret_v74'] > 0).mean() * 100))
    print('v75 高开持有：n=%d mean=%+.5f win=%.2f%%' % (len(e), e['ret_v75'].mean(), (e['ret_v75'] > 0).mean() * 100))
    sub = e[e['gap'].between(0.015, 0.03)]
    print('\n只对 1.5~3%% 组：n=%d v74 mean=%+.5f v75 mean=%+.5f delta=%+.5f'
          % (len(sub), sub['ret_v74'].mean(), sub['ret_v75'].mean(), sub['ret_v75'].mean() - sub['ret_v74'].mean()))
    print('  该组次日 open->close 均值 %+.5f，胜率 %.2f%%' % (sub['oc'].mean(), (sub['oc'] > 0).mean() * 100))


if __name__ == '__main__':
    main()
