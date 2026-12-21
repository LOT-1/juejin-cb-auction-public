# coding=utf-8
"""执行限价锚 A/B 研究（v22.6，2026-12-22）。

问题：仿真柜台不撮合 09:25 集合竞价单，09:25 报出的限价买单在 09:30 连续竞价成交。
当前生产（02）限价 = 昨收；本脚本比较不同限价锚在两类数据上的成交与收益：
  1) 99 日 1 分钟面板（2026-07-15~2026-12-08，RRST top5，97 个有效交易日）；
  2) 5 日 3 秒 tick（60 只，含 12-04/12-07/12-08 三天与分钟重叠；真实卖一 a0 触发，30s 窗口）。

口径：买入价按首分钟末价（若已低于限价）或限价；卖出 10:30 收盘；双边成本 2bp。
分钟模型的"首分钟低点触及"剔除集合竞价开盘打印（low==open 且 c931>L 不算盘中触及），
以避免把 09:25 开盘价误当连续竞价成交；tick 模型直接要求 09:30:00-09:30:30 的 a0<=L。
输出：research/v24/limit_anchor_ab_20261222.json
"""
from __future__ import print_function

import io
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bt_clean as bc  # noqa: E402
import bt_rrst_style as rr  # noqa: E402

MIN_PATH = os.environ.get(
    'CB_MIN_PATH',
    r'C:\Users\user\workspace\quant_workspace\strategy_upgrade\hf\cb_min_all.parquet')
TICK_PATH = os.environ.get(
    'CB_TICK_PATH',
    r'C:\Users\user\workspace\quant_workspace\strategy_upgrade\tick\cb_tick_5d.parquet')
OUT_DIR = os.path.join(os.path.dirname(HERE), 'research', 'v24')
OUT = os.path.join(OUT_DIR, 'limit_anchor_ab_20261222.json')
COST_BP = 2.0


def _floor_px(x):
    return float(np.floor(x * 1000.0 + 1e-9) / 1000.0)


def _stats(d):
    d = np.asarray(d, float)
    if len(d) < 2:
        return {'days': int(len(d))}
    sd = d.std(ddof=1)
    t = float(d.mean() / (sd / math.sqrt(len(d)))) if sd > 1e-12 else 0.0
    cum = np.cumprod(1.0 + d / 100.0)
    dd = float((cum / np.maximum.accumulate(cum) - 1.0).min() * 100.0)
    return {'days': int(len(d)), 'mean_pct': round(float(d.mean()), 4),
            't': round(t, 2), 'win_days_pct': round(float((d > 0).mean() * 100.0), 1),
            'max_dd_pct': round(dd, 2), 'cum_pct': round(float((cum[-1] - 1.0) * 100.0), 2)}


def load_minute_candidates():
    """构建 99 日分钟口径的 RRST topN 候选（生产同口径）。"""
    df = pd.read_parquet(MIN_PATH, columns=['sym', 'date', 'hhmm', 'o', 'h', 'l', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)].copy()
    df['date'] = pd.to_datetime(df['date']).dt.date
    rows = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
        g = g.sort_values('hhmm')
        hh = g['hhmm'].values
        if len(hh) < 40:
            continue
        def at(t):
            return max(0, np.searchsorted(hh, t) - 1)
        rows.append(dict(sym=sym, date=day, h931=float(g['h'].values[0]),
                         l931=float(g['l'].values[0]), c1030=float(g['c'].values[at(1030)])))
    m = pd.DataFrame(rows)
    t, R = rr.prepare()
    t = t.drop(columns=[c for c in ('h931', 'l931', 'c1030') if c in t.columns])
    t = t.merge(m[['sym', 'date', 'h931', 'l931', 'c1030']], on=['sym', 'date'], how='inner')
    cands = []
    for i, day in enumerate(list(R.index)):
        c = bc.pool(t[t['date'] == day])
        if not len(c):
            continue
        fac = rr.loadings_for(R, i, 40, 3)
        rows_q = [(str(r.sym), float(r.gap)) for r in c.itertuples(index=False)]
        uni = {}
        for r in c.itertuples(index=False):
            s = str(r.sym)
            uni[s] = {'mom5': float(r.mom5), 'amt20': float(r.amt20), 'vol20': float(r.vol20),
                      'fac': fac.loc[s].values.tolist() if (fac is not None and s in fac.index) else []}
        rk = rr.mirror_rank_cands(rows_q, uni, gamma=0.3, k=3)
        for rank_i, (s, score) in enumerate(rk):
            row = c[c['sym'].astype(str) == s].iloc[0]
            cands.append(dict(date=day, sym=s, rank=rank_i, score=score,
                              prev=float(row.prev), op=float(row.op), c931=float(row.c931),
                              c1030=float(row.c1030), l931=float(row.l931), h931=float(row.h931),
                              gap=float(row.gap)))
    return pd.DataFrame(cands)


def select(cd, sel):
    out = []
    for _, g in cd.groupby('date'):
        if sel == 'base':
            p = g.sort_values('rank').head(5)
        elif sel.startswith('price>='):
            th = float(sel.split('>=')[1])
            p = g[g['prev'] >= th].sort_values('rank').head(5)
        else:
            raise ValueError(sel)
        out.append(p)
    return pd.concat(out, ignore_index=True) if out else cd.iloc[0:0]


RULE_FN = {
    'prev': lambda r: r.prev,
    'open': lambda r: r.op,
    'open-0.2': lambda r: r.op * 0.998,
    'open+0.1': lambda r: r.op * 1.001,
    'open+0.2': lambda r: r.op * 1.002,
    'open+0.3': lambda r: r.op * 1.003,
    'open+0.4': lambda r: r.op * 1.004,
    'open+0.5': lambda r: r.op * 1.005,
    'prev-1.0': lambda r: r.prev * 0.99,
}


def sim_minute(pk, rule, cost_bp=COST_BP):
    op = pk['op'].values
    cv = pk['c931'].values
    low = pk['l931'].values
    prev = pk['prev'].values
    if rule not in RULE_FN:
        raise ValueError(rule)
    L = np.array([_floor_px(RULE_FN[rule](r)) for r in pk.itertuples(index=False)], float)
    fill_c = cv <= L + 1e-9
    # 连续竞价触及：若 low==open，是集合竞价打印，不是盘中成交（除非 c931 已 <= L）
    fill_l = (low <= L + 1e-9) & ((low < op - 1e-9) | (low > op + 1e-9)) & (~fill_c)
    fill = fill_c | fill_l
    px = np.where(fill_c, cv, L)
    if rule in ('open', 'open-0.2'):
        px = np.where(fill, np.minimum(cv, L) if rule == 'open' else L, np.nan)
    net = (pk['c1030'].values / px - 1.0) * 100.0 - cost_bp / 100.0
    nd = pk.groupby('date')['sym'].transform('size').values.astype(float)
    w = np.minimum(0.90 / nd, 0.45)
    r = pd.Series(np.where(fill, net * w, 0.0), index=pd.to_datetime(pk['date']))
    daily = r.groupby(level=0).sum().sort_index()
    return daily, fill, net


def load_tick_candidates():
    d = pd.read_parquet(TICK_PATH, columns=['sym', 'ts', 'px', 'ap0', 'bp0'])
    d['ts'] = pd.to_datetime(d['ts'])
    d['date'] = d['ts'].dt.date
    d['sec'] = d['ts'].dt.hour * 3600 + d['ts'].dt.minute * 60 + d['ts'].dt.second
    d['sym2'] = d['sym'].str[-6:]
    m = pd.read_parquet(MIN_PATH, columns=['sym', 'date', 'hhmm', 'o'])
    m['date'] = pd.to_datetime(m['date']).dt.date
    b = m[m['hhmm'] == 931][['sym', 'date', 'o']].copy()
    b['sym2'] = b['sym'].str[-6:]
    b = b.rename(columns={'o': 'op'})
    clean = bc.build_clean()
    clean['date'] = pd.to_datetime(clean['date']).dt.date
    clean['sym2'] = clean['sym'].astype(str).str[-6:]
    mm = b.merge(clean[['sym2', 'date', 'prev', 'gap', 'c1030']], on=['sym2', 'date'], how='inner')
    cand = mm[(mm['gap'] >= -6.0) & (mm['gap'] <= -0.2) & (mm['op'] > 0)
              & (mm['prev'] > 0) & (mm['c1030'] > 0)].copy()
    tick_dates = set(d['date'].unique())
    cand = cand[cand['date'].isin(tick_dates)].copy()
    d = d[(d['sec'] >= 9 * 3600 + 30 * 60) & (d['sec'] <= 9 * 3600 + 31 * 60) & (d['ap0'] > 0)]
    d = d.sort_values(['sym2', 'date', 'sec'])
    groups = {k: g for k, g in d.groupby(['sym2', 'date'], sort=False)}
    rows = []
    for r in cand.itertuples(index=False):
        g = groups.get((r.sym2, r.date))
        if g is None or not len(g):
            continue
        g30 = g[g['sec'] <= 9 * 3600 + 30 * 60 + 30]
        first_ask = (g30.iloc[0]['ap0'] / r.op - 1.0) * 100.0 if len(g30) else np.nan
        min30 = (g30['ap0'].min() / r.op - 1.0) * 100.0 if len(g30) else np.nan
        min60 = (g['ap0'].min() / r.op - 1.0) * 100.0
        rows.append(dict(date=r.date, sym2=r.sym2, gap=float(r.gap), op=float(r.op),
                         prev=float(r.prev), c1030=float(r.c1030),
                         first_ask_prem=first_ask, min30_prem=min30, min60_prem=min60,
                         path30=((g30['ap0'].values / r.op - 1.0) * 100.0) if len(g30) else np.array([]),
                         path60=((g['ap0'].values / r.op - 1.0) * 100.0)))
    return rows


def tick_sim(rows, rule, window='30'):
    fills, rets = [], []
    for r in rows:
        L = _floor_px(RULE_FN[rule](pd.Series(r)))
        path = r['path30'] if window == '30' else r['path60']
        prem_lim = (L / r['op'] - 1.0) * 100.0
        hit = np.where(path <= prem_lim + 1e-9)[0]
        if len(hit):
            # 首个 a0<=L 的卖一价就是成交价
            px = r['op'] * (1.0 + float(path[hit[0]]) / 100.0)
            fills.append(1.0)
            rets.append((r['c1030'] / px - 1.0) * 100.0 - COST_BP / 100.0)
        else:
            fills.append(0.0)
            rets.append(0.0)
    fills = np.asarray(fills)
    rets = np.asarray(rets)
    daily = {}
    for i, r in enumerate(rows):
        daily[str(r['date'])] = daily.get(str(r['date']), 0.0) + 0.18 * rets[i]
    return {'n': len(rows), 'fill_rate_pct': round(float(fills.mean() * 100.0), 1),
            'mean_ret_filled_pct': round(float(rets[fills > 0].mean()), 3) if fills.any() else None,
            'median_ret_filled_pct': round(float(np.median(rets[fills > 0])), 3) if fills.any() else None,
            'port_day_pct': round(float(np.mean(list(daily.values()))), 3),
            'days': len(daily), 'pos_days': int(sum(v > 0 for v in daily.values())),
            'by_day': {k: round(float(v), 3) for k, v in daily.items()}}


def main():
    cd = load_minute_candidates()
    minute = {}
    base_daily = None
    for sel in ['base', 'price>=140', 'price>=160', 'price>=180']:
        pk = select(cd, sel)
        for rule in ['prev', 'open', 'open+0.1', 'open+0.2', 'open+0.3', 'open+0.4',
                     'open+0.5', 'open-0.2', 'prev-1.0']:
            daily, fill, net = sim_minute(pk, rule)
            st = _stats(daily.values)
            st.update({'fill_rate_pct': round(float(fill.mean() * 100.0), 1),
                       'per_fill_pct': round(float(net[fill].mean()), 3) if fill.any() else 0.0})
            minute['%s|%s' % (sel, rule)] = st
            if sel == 'base' and rule == 'prev':
                base_daily = daily
    paired = {}
    for sel, rule in [('base', 'open+0.2'), ('base', 'open+0.3'), ('base', 'open+0.4'),
                      ('price>=140', 'open+0.2'), ('price>=160', 'open+0.2')]:
        daily, _, _ = sim_minute(select(cd, sel), rule)
        diff = daily.reindex(base_daily.index).fillna(0.0).values - base_daily.values
        paired['%s|%s' % (sel, rule)] = {
            'diff_pct_per_day': round(float(diff.mean()), 3),
            't': round(float(diff.mean() / (diff.std(ddof=1) / math.sqrt(len(diff)))), 2)
            if diff.std(ddof=1) > 1e-12 else 0.0,
            'positive_days_pct': round(float((diff > 0).mean() * 100.0), 1)}

    rows = load_tick_candidates()
    tick = {}
    for window in ['30', '60']:
        for rule in ['prev', 'open', 'open-0.2', 'open+0.2', 'open+0.3', 'open+0.4', 'open+0.5']:
            tick['%ss|%s' % (window, rule)] = tick_sim(rows, rule, window)
    prem = {}
    for col in ['first_ask_prem', 'min30_prem', 'min60_prem']:
        x = pd.Series([r[col] for r in rows]).dropna()
        prem[col] = {'n': int(len(x)),
                     'p25': round(float(x.quantile(0.25)), 3),
                     'p50': round(float(x.quantile(0.50)), 3),
                     'p75': round(float(x.quantile(0.75)), 3)}
    # 选择项诊断：以 open+x 为限价，成交组与未成交组的 open→10:30 毛收益
    diag = {}
    for x in [0.0, 0.2, 0.4]:
        f = np.array([np.nan if r['min30_prem'] != r['min30_prem'] else (r['min30_prem'] <= x + 1e-9)
                      for r in rows])
        rr_open = np.array([(r['c1030'] / r['op'] - 1.0) * 100.0 for r in rows])
        valid = ~np.isnan(f.astype(float))
        f = f[valid].astype(bool)
        rr_open = rr_open[valid]
        diag['open+%.1f' % x] = {
            'fill_rate_pct': round(float(f.mean() * 100.0), 1),
            'filled_open_to_1030_mean_pct': round(float(rr_open[f].mean()), 3) if f.any() else None,
            'unfilled_open_to_1030_mean_pct': round(float(rr_open[~f].mean()), 3) if (~f).any() else None,
            'selection_gap_pct': round(float(rr_open[f].mean() - rr_open[~f].mean()), 3)
            if f.any() and (~f).any() else None}

    out = {
        'version': 'v22.6-execution-limit-ab',
        'date': '2026-12-22',
        'question': '仿真柜台 09:25 单不撮合、09:30 连续竞价才成交；限价锚从昨收改为开盘价溢价是否能提升可执行净收益？',
        'minute_sample': {
            'days': int(cd['date'].nunique()), 'candidates': int(len(cd)),
            'picks': int(len(select(cd, 'base'))), 'window': '2026-07-15~2026-12-08',
            'cost_bp': COST_BP, 'exit': '10:30 close',
            'fill_model': 'c931<=L 或 首分钟低点盘中触及<=L（排除集合竞价开盘打印）；买入价=c931（若已低于L）否则L',
            'note': 'B 级探索性；分钟 bar 不能识别排队优先级，真实成交率可能更低；与实盘成交价 c931 误差均值约 -0.02%（6 笔样本）。'},
        'minute_frontier': minute,
        'minute_paired_vs_base_prev': paired,
        'tick_sample': {
            'days': int(len(set(r['date'] for r in rows))), 'candidates': len(rows),
            'symbols_covered': 60, 'window': '2026-12-04/07/08 与 12-09/10 的 5 日 3 秒 tick',
            'fill_model': '09:30:00 起首 30s（或 60s）内首个卖一 a0<=L 成交，成交价=a0；未成交记 0；5 槽×18%',
            'note': 'tick 子样本很小（n=%d），只验证执行机制与方向，不用于单独参数寻优。' % len(rows)},
        'tick_frontier': tick,
        'tick_spread_diagnostics': prem,
        'tick_selection_diagnostics': diag,
        'decision': {
            'deployed': '01 克隆账户（**ST）限价=floor(min(昨收, 开盘×1.002))；02 保持限价=floor(昨收) 作同源对照',
            'rationale': 'tick 首笔卖一相对开盘价中位 +0.299%，限价=open 只在价格下跌时成交（成交组收益显著低于未成交组）；open+0.2% 跨过点差又不追高，成交组与未成交组收益几乎无差；99 日分钟代理配对 +0.210%/日（t=5.65）。',
            'rejected': 'open（逆向选择）、open-0.2（成交率过低且依赖等待）、open+0.4 及以上（追高选择项转负）',
            'evaluation_plan': '01/02 同源 A/B 至少 20 个交易日或 60 笔成交后，按每日成交笔加权收益与未成交机会成本比较；若 01 成交率<40% 或连续 10 个交易日跑输 02 超过 0.3%/日，则回滚。'},
        'caveats': [
            '分钟样本 97 日、tick 候选 32 券日，均为短样本，不足以宣告普适规律。',
            '仿真柜台的撮合细节（排队、部分成交、实际成交价）只能由 01/02 实盘 A/B 验证。',
            '限价上调 0.2% 不是"多付 0.2%"，实际成交价由卖一决定；但若柜台按限价成交，收益会低于模型。',
            '本次仅改 01 限价上限，未同时改选券价格过滤，避免归因混杂。'],
    }
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(out, ensure_ascii=False, indent=2))
    print('saved', OUT)
    for k in ['base|prev', 'base|open', 'base|open+0.2', 'base|open+0.3', 'price>=160|open+0.2']:
        v = minute[k]
        print('minute %-20s fill=%5.1f%% per=%+6.3f%% port=%+6.3f%% t=%+5.2f' % (
            k, v['fill_rate_pct'], v['per_fill_pct'], v['mean_pct'], v['t']))
    for k in ['30s|prev', '30s|open', '30s|open-0.2', '30s|open+0.2', '30s|open+0.3', '30s|open+0.4']:
        v = tick[k]
        print('tick   %-20s fill=%5.1f%% mean=%+6.3f%% port=%+6.3f%%' % (
            k, v['fill_rate_pct'], v['mean_ret_filled_pct'] or 0.0, v['port_day_pct']))
    print('paired', paired)


if __name__ == '__main__':
    main()