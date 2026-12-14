# coding=utf-8
"""转债日内回撤买入（N 段）：给"开市就一直在交易"找一个正期望的引擎

tick 级做市已被证伪（A~M 十三段，单轮恒在 -4.5bp 上下，任何过滤器都翻不动）。
但账上还有两个确认过的正期望，都是**回撤买入**这一类：
  09:30-09:31 低开反转 +34.4bp/笔 t=7.77
  09:35 起 -6.5% 触价网 +62~73bp/笔 t≈2.3
它们的共同点不是"做市赚价差"，而是"跌下来接货、弹回去卖"。区别只是阈值 6.5% 太深，一天碰不到几次。

这一段把阈值做成菜单，用分钟线全样本扫，回答三个问题：
  1) 阈值放浅到 -0.5%~-3%，还算不算正期望？
  2) 每天能成交几笔（这决定能不能撑起"持续交易"）？
  3) 卖掉之后还能不能再买（能不能日内反复做）？
口径：以当日已出现最高价为基准算回撤；买入价用该分钟最低价（保守：假设限价单在跌到阈值时才成交），
卖出价用后续分钟最高价（保守：反弹到目标才成交），未达目标则 14:50 收盘价平。
"""
from __future__ import print_function

import numpy as np
import pandas as pd

P = r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade\hf\cb_min_all.parquet'
FEE_BP = 2.0


def load():
    df = pd.read_parquet(P)
    need = {'sym', 'date', 'hhmm', 'o', 'h', 'l', 'c'}
    if not need.issubset(set(df.columns)):
        print('列不全：', list(df.columns))
        return None
    df = df[(df['l'] > 0) & (df['c'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm'])
    return df


def run_all(df, drop_bp, take_bp, **kw):
    recs = []
    days = df['date'].nunique()
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        if len(g) < 20:
            continue
        g = g.reset_index(drop=True)
        o = g['o'].values; h = g['h'].values; l = g['l'].values; c = g['c'].values
        n = len(c)
        peak = o[0]
        i = 0
        trades = 0
        mt = kw.get('max_trades', 6)
        stop_bp = kw.get('stop_bp', 1e9)
        while i < n and trades < mt:
            if h[i] > peak:
                peak = h[i]
            trigger = peak * (1.0 - drop_bp * 1e-4)
            if l[i] <= trigger:
                buy = trigger
                done, exit_px = -1, 0.0
                for k in range(i, n):
                    if h[k] >= buy * (1.0 + take_bp * 1e-4):
                        done, exit_px = k, buy * (1.0 + take_bp * 1e-4); break
                    if l[k] <= buy * (1.0 - stop_bp * 1e-4):
                        done, exit_px = k, buy * (1.0 - stop_bp * 1e-4); break
                if done < 0:
                    done, exit_px = n - 1, c[n - 1]
                recs.append(((exit_px / buy - 1.0) * 1e4 - FEE_BP, done - i))
                trades += 1
                peak = max(c[done], trigger)
                i = done + 1
            else:
                i += 1
    if not recs:
        print('%-34s 无成交' % ('D%.1f→T%.1f' % (drop_bp / 100.0, take_bp / 100.0)))
        return
    arr = np.array([r[0] for r in recs])
    n = len(arr); mu = arr.mean()
    t = mu / (arr.std(ddof=1) / np.sqrt(n)) if n > 1 else float('nan')
    print('%-26s 笔数 %6d 日均 %6.1f 单笔 %+7.2fbp t=%+6.1f 中位 %+6.1f 胜率 %5.1f%% '
          '均持 %5.0f 分' %
          ('回撤 %.1f%% → 反弹 %.1f%%' % (drop_bp / 100.0, take_bp / 100.0),
           n, n / float(days), mu, t, np.median(arr), (arr > 0).mean() * 100,
           np.mean([r[1] for r in recs])))


if __name__ == '__main__':
    df = load()
    if df is not None:
        print('分钟线 %d 条，%d 只，%d 交易日（%s ~ %s）'
              % (len(df), df['sym'].nunique(), df['date'].nunique(),
                 df['date'].min(), df['date'].max()))
        print('\n=== 浅阈值 + 小目标（高频档）===')
        for d in (30, 50, 80, 120):
            for tk in (30, 50, 80):
                run_all(df, d, tk, max_trades=8, stop_bp=200)
        print('\n=== 中阈值 ===')
        for d in (150, 200, 300):
            for tk in (50, 80, 150):
                run_all(df, d, tk, max_trades=6, stop_bp=300)
        print('\n=== 深阈值（现行 6.5%）===')
        for d in (450, 650):
            for tk in (100, 200, 300):
                run_all(df, d, tk, max_trades=3, stop_bp=500)