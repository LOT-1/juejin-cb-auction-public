# -*- coding: utf-8 -*-
"""03转债-ST 盘中执行器：14:50 取最新价，按宽度闸与低价打分调仓。

与 15:12 的 run_daily 分工：本脚本负责「周五调仓 + 盘中止损」，
run_daily 负责收盘估值与兜底。两者用 state.json 的 last_rebalance 防重复。
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E  # noqa: E402
import run_daily as rd  # noqa: E402
from gm.api import history, set_token  # noqa: E402

TOKEN = 'REDACTED_EMGM_TOKEN'


def live_prices(P):
    """抓当前时点最近一根 1 分钟线的收盘价。"""
    set_token(TOKEN)
    now = pd.Timestamp.now()
    start = (now - pd.Timedelta(minutes=25)).strftime('%Y-%m-%d %H:%M:%S')
    end = now.strftime('%Y-%m-%d %H:%M:%S')
    # 只抓最近 10 个交易日还有价格的券
    syms = [s for s in P.columns if P[s].last_valid_index() is not None
            and P[s].last_valid_index() >= P.index[-1] - pd.Timedelta(days=10)]
    def job(s):
        try:
            h = history(s, frequency='60s', start_time=start, end_time=end, df=True)
            if h is None or len(h) == 0:
                return s, np.nan
            return s, float(h['close'].iloc[-1])
        except Exception:
            return s, np.nan
    with ThreadPoolExecutor(max_workers=8) as ex:
        out = list(ex.map(job, syms))
    return pd.Series(dict(out))


def main():
    P, A = E.load_panel()
    px = live_prices(P)
    if px.notna().sum() < 50:
        print('盘中行情不足（%d 只），放弃本次执行' % int(px.notna().sum()))
        return
    day = pd.Timestamp(pd.Timestamp.now().date())
    P.loc[day] = px.reindex(P.columns)
    A.loc[day] = np.nan
    st = rd.load_state()
    gate, target, frac = E.window(P, A, day)
    breadth = float(((P > P.rolling(E.GATE_MA).mean()).sum(axis=1) /
                     P.notna().sum(axis=1)).loc[day])
    st['target_frac'] = round(frac, 2)

    # 盘中止损
    for s in list(st['positions']):
        p = px.get(s, np.nan)
        if pd.notna(p) and p < E.STOP:
            rd.trade(st, 'sell', s, st['positions'][s]['vol'], float(p), str(day.date()), 'intraday-stop')

    do_reb = ((day.weekday() == 4 and st.get('last_rebalance') != str(day.date())) or
              (not st['positions'] and gate and st.get('last_rebalance') != str(day.date())) or
              bool(st.get('force_rebalance')))
    if do_reb:
        keep = set(target) if gate else set()
        for s in list(st['positions']):
            if s not in keep:
                p = px.get(s, np.nan)
                if pd.notna(p):
                    rd.trade(st, 'sell', s, st['positions'][s]['vol'], float(p), str(day.date()), 'intraday')
        if gate:
            nav = st['cash'] + sum(v['vol'] * float(px.get(k, 0) or 0) for k, v in st['positions'].items())
            budget = nav * frac
            per = min(budget / max(len(keep), 1), nav * E.MAX_W)
            for s in keep:
                if s in st['positions']:
                    continue
                p = float(px.get(s, np.nan) or 0)
                if p <= 0:
                    continue
                vol = int((per / p) // 10 * 10)
                if vol >= 10 and st['cash'] > vol * p * (1 + E.COST):
                    rd.trade(st, 'buy', s, vol, p, str(day.date()), 'intraday')
        st['last_rebalance'] = str(day.date())
        st['target'] = target if gate else []
        st.pop('force_rebalance', None)
    elif gate and st['positions']:
        # 非调仓日只做“仓位对齐”：宽度从 18% 回到 41%，目标从 60% 升到 75%，
        # 不把 30 只全部换一遍，只按缺口等额补，避免无谓换手。
        nav = st['cash'] + sum(v['vol'] * float(px.get(k, 0) or 0)
                               for k, v in st['positions'].items())
        mv = nav - st['cash']
        exp = mv / nav if nav else 0.0
        if exp < frac - 0.08:
            budget = nav * frac - mv
            per = min(budget / max(len(target), 1), nav * E.MAX_W)
            for s in target:
                p = float(px.get(s, np.nan) or 0)
                if p <= 0:
                    continue
                vol = int((per / p) // 10 * 10)
                if vol >= 10 and st['cash'] > vol * p * (1 + E.COST):
                    rd.trade(st, 'buy', s, vol, p, str(day.date()), 'topup')
            st['target'] = target

    val = sum(v['vol'] * float(px.get(k, 0) or 0) for k, v in st['positions'].items())
    st['nav'] = round(st['cash'] + val, 2)
    st['gate'] = gate
    st['breadth'] = round(breadth, 4)
    for k, v in st['positions'].items():
        v['px'] = round(float(px.get(k, 0) or 0), 3)
    st['last_run'] = str(day.date())
    hist = [h for h in st['nav_history'] if h[0] != str(day.date())]
    hist.append([str(day.date()), st['nav']])
    st['nav_history'] = sorted(hist)[-260:]
    rd.save_state(st)
    rd.log_signal(day, breadth, gate, st, target)
    rd.report(st, day, px, breadth)
    print('%s 盘中 宽度 %.1f%% 目标仓位 %.0f%% 净值 %.2f 持仓 %d' % (
        day.date(), breadth * 100, frac * 100, st['nav'], len(st['positions'])))


if __name__ == '__main__':
    main()
