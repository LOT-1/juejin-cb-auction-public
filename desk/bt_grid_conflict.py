# coding=utf-8
"""Z14：A 段持仓时长 vs 网格可用资金——两个模块抢同一笔钱的真实代价

前面所有结论都只算 A 段自己。但 02 的钱是同一个账户的：
A 段占住 90% 到 10:30，网格（跌破昨收 -6.5% 接一手、持 10 分钟、单笔 20%、
日内最多 3 笔）在 09:35-10:30 就只能分到约 9.8% 的额度。

网格自己的口径是 09:35 起 +62.2bp/笔（沪）、日均约 1.8 笔——那是**有钱**的前提。
这里把两段放进同一份现金里先到先得：

  A 段：5 只、每只 18%，开盘买入，到 EXIT_HM 卖出（成本单边 10bp）
  网格：剩余现金，每笔 min(20%, 可用×0.98)，持 10 分钟，日内最多 3 笔
  网格只在 A 段腾出资金后开仓（模拟真实资金顺序）
"""
from __future__ import print_function

import numpy as np
import pandas as pd

import bt_exit_band as Z

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
COST = 10.0
CAP, W_MAX = 0.90, 0.45
GRID_X, GRID_W, GRID_MAX, GRID_HOLD = 0.065, 0.20, 3, 10
GRID_GAP_FLOOR, GRID_START, GRID_END = -0.004, 935, 1440


def load():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        hh = g['hhmm'].values.astype(int)
        if len(hh) < 40:
            continue
        recs.append({'sym': sym, 'date': day,
                     'hh': hh, 'c': g['c'].values.astype(float),
                     'op': float(g['o'].values[0]),
                     'close': float(g['c'].values[-1]),
                     'amt': float(g['amt'].sum())})
    t = pd.DataFrame(recs).sort_values(['sym', 'date']).reset_index(drop=True)
    g = t.groupby('sym')
    t['prev'] = g['close'].shift(1)
    t['ret1'] = g['close'].pct_change() * 100.0
    t['mom5'] = g['close'].pct_change(5) * 100.0
    t['amt20'] = g['amt'].transform(lambda s: s.rolling(20, min_periods=10).mean())
    t = t.dropna(subset=['prev', 'mom5', 'amt20']).copy()
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 100.0
    t = t[(t['amt20'] >= 2e7) & (t['prev'] >= 90) & (t['prev'] <= 250)]
    return t.reset_index(drop=True)


def px_at(hh, cc, hm):
    i = np.searchsorted(hh, hm, side='right') - 1
    return float(cc[i]) if i >= 0 else 0.0


def prep(t):
    days = {}
    for r in t.itertuples(index=False):
        days.setdefault(r.date, []).append(
            {'sym': r.sym, 'hh': r.hh, 'c': r.c, 'op': r.op,
             'prev': r.prev, 'gap': r.gap, 'ret1': r.ret1,
             'mom5': r.mom5, 'amt20': r.amt20})
    return days


def sim(days, exit_hm):
    daily, grid_n = [], 0
    for day in sorted(days):
        rows = days[day]
        cash = 1.0

        # A 段
        c = [r for r in rows if -6.0 <= r['gap'] <= -0.4 and r['ret1'] >= -5.0]
        if c:
            gap = pd.Series([r['gap'] for r in c])
            mom = pd.Series([r['mom5'] for r in c])
            amt = pd.Series([r['amt20'] for r in c])
            sc = (0.4 * Z.zs(-gap) + 0.4 * Z.zs(mom) + 0.2 * Z.zs(amt)).values
            picks = [c[i] for i in np.argsort(-sc)[:5]]
            w = min(CAP / len(picks), W_MAX)
            ret = 0.0
            for r in picks:
                px = px_at(r['hh'], r['c'], exit_hm)
                if px > 0 and r['op'] > 0:
                    ret += w * (px * (1 - COST / 1e4)) / (r['op'] * (1 + COST / 1e4))
            cash = 1.0 - w * len(picks) + ret    # 卖出后现金回来

        # 网格
        allhm = sorted(set(h for r in rows for h in r['hh']
                           if GRID_START <= h <= GRID_END))
        held, used, n = {}, {}, 0
        for hm in allhm:
            for sym in list(held):
                ep, ehm, size = held[sym]
                if hm - ehm >= GRID_HOLD:
                    r = next(x for x in rows if x['sym'] == sym)
                    px = px_at(r['hh'], r['c'], hm)
                    if px > 0:
                        cash += size * (px * (1 - COST / 1e4)) / ep
                    del held[sym]
            if hm < exit_hm or n >= GRID_MAX or len(held) >= 3 or cash <= 0.02:
                continue
            cands = []
            for r in rows:
                if r['sym'] in used or r['sym'] in held:
                    continue
                if r['op'] <= r['prev'] * (1.0 + GRID_GAP_FLOOR):
                    continue
                px = px_at(r['hh'], r['c'], hm)
                if px > 0 and px <= r['prev'] * (1.0 - GRID_X):
                    cands.append((px / r['prev'], r, px))
            if not cands:
                continue
            cands.sort(key=lambda x: x[0])
            for _, r, px in cands[:min(3 - len(held), GRID_MAX - n)]:
                size = min(GRID_W, cash * 0.98)
                if size < 0.05:
                    break
                cash -= size
                held[r['sym']] = (px * (1 + COST / 1e4), hm, size)
                used[r['sym']] = 1
                n += 1
                grid_n += 1
        for sym in list(held):
            ep, ehm, size = held[sym]
            r = next(x for x in rows if x['sym'] == sym)
            px = px_at(r['hh'], r['c'], 1455)
            if px > 0:
                cash += size * (px * (1 - COST / 1e4)) / ep
            del held[sym]
        daily.append(cash - 1.0)
    return np.array(daily), grid_n


def main():
    t = load()
    print('券日 %d，%d 只，%d 日\n' % (len(t), t['sym'].nunique(), t['date'].nunique()))
    days = prep(t)
    print('%-10s %10s %9s %7s %7s %8s %8s %10s' %
          ('方案', '合计日均', '年化', 't', '胜率', '回撤', '网格笔', 'A段单独'))
    out = {}
    for hm, lab, aonly in ((931, '09:31 卖', 0.5065), (1000, '10:00 卖', 0.9299),
                           (1030, '10:30 卖', 1.1243), (1130, '11:30 卖', 1.1757)):
        v, gn = sim(days, hm)
        mu = v.mean() * 100
        tv = v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))
        cum = np.cumprod(1 + v)
        dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
        out[hm] = v
        print('%-10s %+9.4f%% %+8.1f%% %+7.2f %6.1f%% %7.2f%% %8d %+9.4f%%'
              % (lab, mu, mu * 244, tv, (v > 0).mean() * 100, dd, gn, aonly))

    base = out[931]
    print('\n相对 09:31（含网格）的增量：')
    for hm in (1000, 1030, 1130):
        d = out[hm] - base
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('  %-6s %+.4f%%/日  t=%+.2f' %
              ({1000: '10:00', 1030: '10:30', 1130: '11:30'}[hm], d.mean() * 100, tv))


if __name__ == '__main__':
    main()