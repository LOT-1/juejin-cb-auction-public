# coding=utf-8
"""转债日内突破动量（O 段）：均值回归是负的，镜像就该是正的

N 段把"跌了买"钉死了：109 日、317 只、十几种阈值，单笔全部为负，
形态都是"胜率 75~80%、中位 +28bp、均值 -15bp"——负偏，小赚大亏。
如果日内确实是"跌了继续跌"，那反过来"涨了继续涨"就该是正的。
这一段就用同一份分钟线、同一套费用口径测突破。

关键设计：不能只看"突破日高就买"，必须配跟踪止损，否则一次假突破能把一天利润抹平。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0


def load():
    df = pd.read_parquet(P)
    df = df[(df['l'] > 0) & (df['c'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    return df.sort_values(['sym', 'date', 'hhmm'])


def breakout(o, h, l, c, buff_bp, trail_bp, stop_bp, take_bp, max_trades, eod_bar):
    n = len(c)
    recs = []
    hi_run = o[0]
    i = 0
    trades = 0
    while i < n and trades < max_trades and i < eod_bar:
        if h[i] > hi_run:
            hi_run = h[i]
        trig = hi_run * (1.0 + buff_bp * 1e-4)
        if c[i] >= trig and (i + 1) < n:
            buy = c[i + 1] if c[i + 1] > 0 else c[i]      # 下一分钟开盘追进
            peak = buy
            done, exit_px = -1, 0.0
            for k in range(i + 1, eod_bar + 1):
                if h[k] > peak:
                    peak = h[k]
                if l[k] <= peak * (1.0 - trail_bp * 1e-4):
                    done, exit_px = k, peak * (1.0 - trail_bp * 1e-4); break
                if l[k] <= buy * (1.0 - stop_bp * 1e-4):
                    done, exit_px = k, buy * (1.0 - stop_bp * 1e-4); break
                if h[k] >= buy * (1.0 + take_bp * 1e-4):
                    done, exit_px = k, buy * (1.0 + take_bp * 1e-4); break
            if done < 0:
                done, exit_px = eod_bar, c[eod_bar]
            recs.append(((exit_px / buy - 1.0) * 1e4 - FEE_BP, done - i))
            trades += 1
            hi_run = max(exit_px, c[done])
            i = done + 1
        else:
            i += 1
    return recs


def dip(o, h, l, c, drop_bp, take_bp, stop_bp, max_trades, eod_bar):
    n = len(c)
    recs = []
    peak = o[0]
    i = 0
    trades = 0
    while i < n and trades < max_trades and i < eod_bar:
        if h[i] > peak:
            peak = h[i]
        trig = peak * (1.0 - drop_bp * 1e-4)
        if l[i] <= trig:
            buy = trig
            done, exit_px = -1, 0.0
            for k in range(i, eod_bar + 1):
                if h[k] >= buy * (1.0 + take_bp * 1e-4):
                    done, exit_px = k, buy * (1.0 + take_bp * 1e-4); break
                if l[k] <= buy * (1.0 - stop_bp * 1e-4):
                    done, exit_px = k, buy * (1.0 - stop_bp * 1e-4); break
            if done < 0:
                done, exit_px = eod_bar, c[eod_bar]
            recs.append(((exit_px / buy - 1.0) * 1e4 - FEE_BP, done - i))
            trades += 1
            peak = max(c[done], trig)
            i = done + 1
        else:
            i += 1
    return recs


def main():
    df = load()
    days = df['date'].nunique()
    print('分钟线 %d 条，%d 只，%d 交易日' % (len(df), df['sym'].nunique(), days))
    groups = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 30:
            continue
        g = g.reset_index(drop=True)
        hh = g['hhmm'].values
        idx = np.searchsorted(hh, 145000, side='right') - 1
        eod = int(max(0, min(len(g) - 1, idx)))
        groups.append((g['o'].values, g['h'].values, g['l'].values, g['c'].values, eod))
    print('可用券日 %d 个' % len(groups))

    def sweep(fn, cfgs, title):
        print('\n=== %s ===' % title)
        for nm, kw in cfgs:
            recs = []
            for o, h, l, c, eod in groups:
                recs.extend(fn(o, h, l, c, eod_bar=eod, **kw))
            if not recs:
                print('%-36s 无成交' % nm); continue
            arr = np.array([r[0] for r in recs])
            n = len(arr); mu = arr.mean()
            t = mu / (arr.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
            print('%-36s 笔 %6d 日均 %5.1f 单笔 %+7.2fbp t=%+6.1f 中位 %+6.1f 胜率 %5.1f%% 持 %4.0f 分'
                  % (nm, n, n / float(days), mu, t, np.median(arr),
                     (arr > 0).mean() * 100, np.mean([r[1] for r in recs])))

    bc = []
    for buff in (0, 20, 50):
        for trail in (50, 100, 200):
            bc.append(('突破%dbp 跟踪%dbp 止损300 止盈1%%' % (buff, trail),
                       dict(buff_bp=buff, trail_bp=trail, stop_bp=300.0,
                            take_bp=100.0, max_trades=4)))
    sweep(breakout, bc, 'O1 突破动量（跟踪止损）')
    sweep(breakout, [
        ('突破0 跟踪100 无止盈', dict(buff_bp=0, trail_bp=100.0, stop_bp=1e9,
                                 take_bp=1e9, max_trades=4)),
        ('突破0 跟踪150 无止盈', dict(buff_bp=0, trail_bp=150.0, stop_bp=1e9,
                                 take_bp=1e9, max_trades=4)),
        ('突破0 跟踪200 无止盈', dict(buff_bp=0, trail_bp=200.0, stop_bp=1e9,
                                 take_bp=1e9, max_trades=4)),
        ('突破0 跟踪100 止盈50', dict(buff_bp=0, trail_bp=100.0, stop_bp=1e9,
                                 take_bp=50.0, max_trades=4)),
    ], 'O2 无限持盈 + 跟踪')
    sweep(dip, [
        ('回撤1.2% 反弹0.3% 止损2%（复算）', dict(drop_bp=120, take_bp=30,
                                            stop_bp=200, max_trades=8)),
        ('回撤6.5% 反弹2% 止损5%（现行B段）', dict(drop_bp=650, take_bp=200,
                                            stop_bp=500, max_trades=2)),
    ], 'O3 对照组：回撤买入')


if __name__ == '__main__':
    main()