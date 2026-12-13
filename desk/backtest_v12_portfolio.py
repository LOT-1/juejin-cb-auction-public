# -*- coding: utf-8 -*-
"""02 可转债低开策略：日线 OHLC 组合回测（v12 评分 vs 旧评分）。

不是逐笔实盘回测：没有可转债分钟线，只能在日线上做保守代理。
规则：
- 09:30 开盘价买入（实际策略 09:35 买入，这里用开盘价近似）；
- 同日 14:55 前必须平掉，T+0；
- 盘中先触 -3% 止损，再触 +4% 止盈；两者都触时按止损先成交（保守）；
- 单票 10% 仓位，最多 3 只，扣 0.08% 双边成本。
"""
import glob
import os
import pandas as pd
import numpy as np

BASE = r'C:\Users\user\掘金'
DATA = os.path.join(BASE, 'data_cb2')
COST = 0.0008
STOP = -0.03
TAKE = 0.04
WEIGHT = 0.10
MAX_POS = 3


def load():
    rows = []
    for fp in glob.glob(os.path.join(DATA, '*.csv')):
        try:
            d = pd.read_csv(fp, usecols=['symbol', 'open', 'high', 'low', 'close', 'volume', 'amount', 'pre_close', 'eob'])
            if len(d) < 100:
                continue
            d['date'] = pd.to_datetime(d['eob']).dt.tz_localize(None).dt.normalize()
            d = d.sort_values('date').reset_index(drop=True)
            rows.append(d)
        except Exception:
            continue
    p = pd.concat(rows, ignore_index=True)
    p['year'] = p['date'].dt.year
    return p


def prepare(p):
    p = p.copy()
    p['gap'] = p['open'] / p['pre_close'] - 1.0
    p['range_prev'] = p['high'] / p['low'] - 1.0
    p['close_pos'] = (p['close'] - p['low']) / (p['high'] - p['low']).replace(0, np.nan)
    p['lower_shadow'] = (p[['open', 'close']].min(axis=1) - p['low']) / p['pre_close']
    g = p.groupby('symbol', sort=False)
    p['vol20'] = g['volume'].transform(lambda s: s.rolling(20, min_periods=10).mean())
    p['amt20'] = g['amount'].transform(lambda s: s.rolling(20, min_periods=10).mean())
    p['ma20'] = g['close'].transform(lambda s: s.rolling(20, min_periods=10).mean())
    p['vol_ratio'] = p['volume'] / p['vol20'].replace(0, np.nan)
    p['ma_disc'] = p['ma20'] / p['close'] - 1.0
    # 09:35 只能看到“昨天收盘”为止的日线特征，今天的高/低/收/量都不可知。
    # 所有质量特征必须按 symbol 滞后一天，否则回测就是未来函数。
    for col in ['vol_ratio', 'ma_disc', 'range_prev', 'close_pos', 'lower_shadow', 'amt20']:
        p[col + '_prev'] = g[col].shift(1)
    p = p[(p['pre_close'].between(80, 180)) & (p['amt20_prev'] >= 2e7)]
    p = p.dropna(subset=['gap', 'range_prev_prev', 'close_pos_prev', 'lower_shadow_prev',
                         'vol_ratio_prev', 'ma_disc_prev'])
    p = p[p['pre_close'] > 0]
    p['gap_rank'] = p.groupby('date')['gap'].rank(pct=True)
    p = p[p['gap_rank'] <= 0.20].copy()
    p['cp'] = p['close_pos_prev']
    p['ls'] = p['lower_shadow_prev']
    return p


def score(df, kind):
    if kind == 'old':
        return (-df['gap'] + 0.10 * df['vol_ratio_prev'].clip(-2, 2)
                + 0.10 * df['ma_disc_prev'].clip(-0.1, 0.1)
                + 0.05 * df['range_prev_prev'].clip(0, 0.2))
    if kind == 'v12':
        return (-df['gap'] - 0.10 * df['vol_ratio_prev'].clip(-2, 2)
                + 0.10 * df['ma_disc_prev'].clip(-0.1, 0.1)
                - 0.05 * df['range_prev_prev'].clip(0, 0.2))
    raise ValueError(kind)


def simulate_one(row):
    entry = float(row['open'])
    low = float(row['low'])
    high = float(row['high'])
    close = float(row['close'])
    stop_price = entry * (1 + STOP)
    take_price = entry * (1 + TAKE)
    if low <= stop_price:
        exit_px = stop_price
    elif high >= take_price:
        exit_px = take_price
    else:
        exit_px = close
    return exit_px / entry - 1.0 - COST


def backtest(p, kind, quality=False, topn=MAX_POS):
    d = p.copy()
    d['score'] = score(d, kind)
    if quality == 'cp':
        d = d[d['cp'] <= 0.85]
    elif quality == 'ls':
        d = d[d['ls'] <= 0.025]
    elif quality:
        d = d[(d['cp'] <= 0.85) & (d['ls'] <= 0.025)]
    trades = []
    for dt, g in d.groupby('date'):
        if len(g) < topn:
            continue
        picks = g.nlargest(topn, 'score')
        for _, r in picks.iterrows():
            trades.append({
                'date': dt, 'symbol': r['symbol'], 'score': r['score'],
                'gap': r['gap'], 'ret': simulate_one(r),
                'cp': r['cp'], 'ls': r['ls'],
            })
    t = pd.DataFrame(trades).sort_values('date').reset_index(drop=True)
    if t.empty:
        return None, None
    t['pnl'] = t['ret'] * WEIGHT
    daily = t.groupby('date')['pnl'].sum().sort_index()
    nav = (1 + daily).cumprod()
    years = len(nav) / 244.0
    cagr = nav.iloc[-1] ** (1 / years) - 1 if years > 0 else np.nan
    mdd = (nav / nav.cummax() - 1).min()
    yearly = daily.groupby(daily.index.year).apply(lambda x: (1 + x).prod() - 1)
    stats = {
        'trades': len(t), 'win': float((t['ret'] > 0).mean()),
        'mean': float(t['ret'].mean()), 'median': float(t['ret'].median()),
        'cagr': float(cagr * 100), 'mdd': float(mdd * 100),
        'sharpe': float(daily.mean() / daily.std() * np.sqrt(244)) if daily.std() > 0 else np.nan,
        'yearly': {int(k): round(float(v * 100), 2) for k, v in yearly.items()},
        'avg_win': float(t.loc[t['ret'] > 0, 'ret'].mean()) if (t['ret'] > 0).any() else 0,
        'avg_loss': float(t.loc[t['ret'] <= 0, 'ret'].mean()) if (t['ret'] <= 0).any() else 0,
    }
    return stats, t


def main():
    p = load()
    print('原始行', len(p), '日期', p['date'].min().date(), '->', p['date'].max().date())
    low = prepare(p)
    print('低开候选', len(low), '交易日', low['date'].nunique(), '债', low['symbol'].nunique())
    out = []
    for label, kind, quality in [
        ('旧评分 top3（无量质过滤）', 'old', False),
        ('旧评分 top3 + cp过滤', 'old', 'cp'),
        ('旧评分 top3 + ls过滤', 'old', 'ls'),
        ('旧评分 top3 + cp+ls过滤', 'old', True),
        ('v12 评分 top3（无量质过滤）', 'v12', False),
        ('v12 评分 top3 + cp过滤', 'v12', 'cp'),
        ('v12 评分 top3 + ls过滤', 'v12', 'ls'),
        ('v12 + 质量过滤 top3', 'v12', True),
        ('v12 + 质量过滤 top2', 'v12', True),
    ]:
        topn = 2 if 'top2' in label else 3
        stats, t = backtest(low, kind, quality, topn)
        if stats:
            print('\n' + label)
            print('  笔数 %d 胜率 %.2f%% 单笔均值 %+.5f 中位 %+.5f' %
                  (stats['trades'], stats['win'] * 100, stats['mean'], stats['median']))
            print('  年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 逐年 %s' %
                  (stats['cagr'], stats['mdd'], stats['sharpe'], stats['yearly']))
            out.append((label, stats))
    if out:
        print('\n===== 汇总 =====')
        for label, s in out:
            print('%-28s 笔数 %4d 单笔 %+.5f 胜率 %.1f%% 年化 %6.2f%% 回撤 %6.2f%%' %
                  (label, s['trades'], s['mean'], s['win'] * 100, s['cagr'], s['mdd']))


if __name__ == '__main__':
    main()
