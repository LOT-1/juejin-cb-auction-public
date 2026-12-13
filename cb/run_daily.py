# -*- coding: utf-8 -*-
"""03转债-ST 本地仿真盘：每日跑一次（收盘后）。

用法：python run_daily.py [--no-fetch]
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, 'state.json')
LEDGER = os.path.join(BASE, 'ledger.csv')
LOG = os.path.join(BASE, 'signal_log.csv')
HTML = os.path.join(BASE, '转债账户.html')
TOKEN = 'REDACTED_EMGM_TOKEN'


def fetch_today(P, A):
    """把最近 15 天的行情补进面板（含今天）。"""
    from gm.api import history, set_token
    set_token(TOKEN)
    syms = list(P.columns)
    today = pd.Timestamp.now().normalize()
    start = (today - pd.Timedelta(days=20)).strftime('%Y-%m-%d')
    end = (today + pd.Timedelta(days=1)).strftime('%Y-%m-%d')

    def job(s):
        try:
            h = history(s, frequency='1d', start_time=start, end_time=end, df=True)
            if h is None or len(h) == 0:
                return None
            return h[['eob', 'close', 'amount']]
        except Exception:
            return None

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=8) as ex:
        rows = list(ex.map(job, syms))
    for s, h in zip(syms, rows):
        if h is None:
            continue
        h = h.copy()
        h['eob'] = pd.to_datetime(h['eob']).dt.tz_localize(None)
        h = h.drop_duplicates('eob').set_index('eob')
        P[s] = P[s].combine_first(h['close'])
        for dt, v in h['close'].items():
            P.loc[dt, s] = v
        for dt, v in h['amount'].items():
            A.loc[dt, s] = v
    print('行情补到 %s，用时 %.0fs' % (P.index.max().date(), time.time() - t0))
    P = P.sort_index()
    return P, A.reindex(P.index)


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE, encoding='utf-8'))
    return dict(name='03转债-ST', capital=E.CAPITAL, cash=E.CAPITAL, nav=E.CAPITAL,
                positions={}, nav_history=[], last_run='', gate=False, target=[])


def save_state(st):
    with open(STATE, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def log_signal(day, breadth, gate, st, target):
    new = not os.path.exists(LOG)
    with open(LOG, 'a', encoding='utf-8') as f:
        if new:
            f.write('date,breadth,gate,nav,cash,positions,target\n')
        f.write('%s,%.4f,%d,%.2f,%.2f,%d,%s\n' % (
            day.date(), breadth, int(gate), st['nav'], st['cash'],
            len(st['positions']), '|'.join(target or [])))


def trade(st, side, sym, vol, px, day, note=''):
    amt = vol * px
    fee = amt * E.COST
    if side == 'buy':
        st['cash'] -= amt + fee
        st['positions'][sym] = dict(vol=int(st['positions'].get(sym, {}).get('vol', 0) + vol),
                                    cost=float(px))
    else:
        left = st['positions'][sym]['vol'] - vol
        st['cash'] += amt - fee
        if left <= 0:
            st['positions'].pop(sym, None)
        else:
            st['positions'][sym]['vol'] = int(left)
    with open(LEDGER, 'a', encoding='utf-8') as f:
        f.write('%s,%s,%s,%d,%.3f,%.2f,%.2f,%s\n' % (day, side, sym, vol, px, amt, fee, note))


def run(fetch=True):
    P, A = E.load_panel()
    if fetch:
        P, A = fetch_today(P, A)
    day = P.index.max()
    px = P.loc[day]
    st = load_state()

    gate, target, frac = E.window(P, A, day)
    st['gate'] = gate
    st['target_frac'] = round(frac, 2)
    breadth = float(((P > P.rolling(E.GATE_MA).mean()).sum(axis=1) /
                     P.notna().sum(axis=1)).loc[day])

    # 1) 信用止损：跌破 90 清掉
    for s in list(st['positions']):
        p = px.get(s)
        if pd.isna(p) or p < E.STOP:
            vol = st['positions'][s]['vol']
            if pd.notna(p):
                trade(st, 'sell', s, vol, float(p), str(day.date()), 'stop')
            else:
                st['positions'].pop(s, None)

    # 2) 周五调仓；或空仓且闸门打开时立即建仓；或手动强制重建
    do_reb = ((day.weekday() == 4 and st.get('last_rebalance') != str(day.date())) or
              (not st['positions'] and gate and st.get('last_rebalance') != str(day.date())) or
              bool(st.get('force_rebalance')))
    if do_reb:
        keep = set(target) if gate else set()
        for s in list(st['positions']):
            if s not in keep:
                p = px.get(s)
                if pd.notna(p):
                    trade(st, 'sell', s, st['positions'][s]['vol'], float(p), str(day.date()), 'rebalance')
        if gate:
            nav = st['cash'] + sum(v['vol'] * float(px.get(k, 0) or 0)
                                   for k, v in st['positions'].items())
            budget = nav * frac
            per = min(budget / max(len(keep), 1), nav * E.MAX_W)
            for s in keep:
                if s in st['positions']:
                    continue
                p = float(px.get(s, 0) or 0)
                if p <= 0:
                    continue
                vol = int((per / p) // 10 * 10)
                if vol >= 10 and st['cash'] > vol * p * (1 + E.COST):
                    trade(st, 'buy', s, vol, p, str(day.date()), 'rebalance')
        st['target'] = target if gate else []
        st['last_rebalance'] = str(day.date())
        st.pop('force_rebalance', None)

    # 3) 估值
    val = sum(v['vol'] * float(px.get(k, 0) or 0) for k, v in st['positions'].items())
    st['nav'] = round(st['cash'] + val, 2)
    st['last_run'] = str(day.date())
    st['breadth'] = round(breadth, 4)
    for k, v in st['positions'].items():
        v['px'] = round(float(px.get(k, 0) or 0), 3)
    hist = [h for h in st['nav_history'] if h[0] != str(day.date())]
    hist.append([str(day.date()), st['nav']])
    st['nav_history'] = sorted(hist)[-260:]
    save_state(st)
    log_signal(day, breadth, gate, st, target)

    report(st, day, px, breadth)
    print('%s 净值 %.2f 现金 %.2f 持仓 %d 闸 %s' % (day.date(), st['nav'], st['cash'],
                                                len(st['positions']), '开' if gate else '关'))


def report(st, day, px, breadth=0.0):
    rows = ''
    for s, v in sorted(st['positions'].items()):
        p = float(px.get(s, 0) or 0)
        mv = v['vol'] * p
        rows += '<tr><td>%s</td><td class="n">%d</td><td class="n">%.2f</td><td class="n">%.0f</td><td class="n">%.2f%%</td></tr>' % (
            s, v['vol'], p, mv, mv / max(st['nav'], 1) * 100)
    navs = st['nav_history']
    first = st['capital']
    ret = (st['nav'] / first - 1) * 100
    gate_txt = ('开' if st['gate'] else '关') + '（宽度 %.0f%%，目标仓位 %.0f%%）' % (
        breadth * 100, st.get('target_frac', 1.0) * 100)
    html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>03转债-ST 仿真盘</title><style>
body{margin:0;background:#f7f5ef;color:#191b1d;font-family:"Noto Sans SC",-apple-system,"Microsoft YaHei",sans-serif;line-height:1.8}
.page{max-width:900px;margin:0 auto;padding:56px 36px}
h1{font-family:"Songti SC",Georgia,serif;font-size:32px;margin:0 0 6px}
.meta{font-size:12.5px;color:#6f6a60;border-bottom:1px solid #191b1d;padding-bottom:16px}
.cards{display:flex;gap:18px;margin:24px 0}
.card{flex:1;background:#fff;border:1px solid #dbd5c6;padding:16px 18px}
.card .t{font-size:11px;letter-spacing:.12em;color:#6f6a60}
.card .v{font-family:"Songti SC",serif;font-size:28px;color:#0e5a47}
table{width:100%%;border-collapse:collapse;font-size:13px;margin-top:14px}
th{text-align:left;font-size:11px;letter-spacing:.08em;color:#6f6a60;border-bottom:1px solid #191b1d;padding:0 8px 6px}
td{padding:7px 8px;border-bottom:1px solid #dbd5c6}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.note{margin-top:18px;padding:12px 14px;background:#efece3;border-left:2px solid #0e5a47;font-size:12.5px;color:#3b3d3f}
</style></head><body><div class="page">
<h1>03转债-ST</h1>
<div class="meta">独立纸面盘（不占掘金账户名额） · 只做可转债 · 初始资金 100 万 · 更新 %s</div>
<div class="cards">
<div class="card"><div class="t">净值</div><div class="v">%.0f</div></div>
<div class="card"><div class="t">累计收益</div><div class="v">%+.2f%%</div></div>
<div class="card"><div class="t">现金</div><div class="v">%.0f</div></div>
<div class="card"><div class="t">闸门</div><div class="v" style="font-size:18px">%s</div></div>
</div>
<h3>持仓</h3>
<table><thead><tr><th>代码</th><th class="n">张数</th><th class="n">价格</th><th class="n">市值</th><th class="n">占比</th></tr></thead>
<tbody>%s</tbody></table>
<div class="note">规则：价格 95~125、20 日成交额中位数≥500 万、上市≥60 个交易日的转债，按「价格分位 + 0.2×成交额分位」排序取前 30 只等权；宽度 &lt;25%% 建 60%%、25~50%% 建 75%%、&gt;50%% 满仓；每周五收盘调仓；跌破 90 止损。单边成本 0.05%%。回测 2019-2026：年化 6.4%%，最大回撤 −15.2%%，Calmar 0.42；2024 起样本外年化 18.2%%。</div>
</div></body></html>""" % (day.date(), st['nav'], ret, st['cash'], gate_txt, rows)
    open(HTML, 'w', encoding='utf-8').write(html)


if __name__ == '__main__':
    run(fetch='--no-fetch' not in sys.argv)
