# coding=utf-8
"""第十轮：换信息源，不换参数。

前九轮改的都是同一族的旋钮——动量窗口、加权方式、确认方式、缓冲带宽。
这一轮换两个更根本的东西：

一、判断牛熊用的信息。
   现版只看沪深300 一根 40 周线。它在震荡市里反复穿越，策略跟着反复进出，
   2021~2024 四年只赚了 17% 就是这么磨掉的。
   换成「广度」：16 只 ETF 里有多少只站上自己的 60 日线。截面信息比单指数
   平滑，穿越次数应该更少。

二、选标的方向。
   现版买最强（动量）。反过来想：在一个已经确认的上升趋势里，买刚回调的那只，
   等价于"追高"换成"等回踩"。这是相反方向的假设，之前一次都没测过。

指标口径全部沿用 v4/v5：周频信号、2 标的、波动率倒数加权、单只上限 65%、
组合波动 22% 预算、10% 急跌熔断、成本单边 0.12%。
"""
import json
import math
import os

import numpy as np
import pandas as pd

from backtest_v3 import load_panel
from backtest_v2 import POOL, BONDS, DEFENSIVE, COST

BASE = os.path.dirname(os.path.abspath(__file__))
BENCH = "SHSE.510300"


def run2(panel, eq_symbols, regime="index", breadth_min=0.40, select="momentum",
         top_n=2, crash_dd=0.10, target_vol=0.22, cost=COST, clean=True, mom_weeks=12,
         regime_weeks=40, cap=0.65, extra_cand=None, off_pick="bond",
         graded_band=None, graded_step=0.0,
         breadth_weight=0.0, breadth_lo=0.25, breadth_hi=0.55,
         stop_ma=None, rank_mode="momentum", max_corr=None, deadband=0.0,
         crash_deep=None, crash_win=20, crash_mult=0.5,
         heat_look=None, heat_thr=0.25, heat_cut=0.5,
         entry_up=0, rebal="weekly", weight_mode="invvol", lag=1,
         mom_mix=0.4, trail_pct=None, stop_lock=0, stop_confirm=1,
         dead_zone=0.0, gate_mom=0, rand_seed=None, vol_pool=None, vol_win=12,
         e_floor=0.0, deep_thr=0.0, deep_e=0.0, off_sym=None, off_ma=0, vol_tilt=0.0,
         ext_breath=None, eb_w=0.0, eb_lo=0.30, eb_hi=0.55, eb_mode="mult",
         return_path=False):
    rng = np.random.RandomState(rand_seed) if rand_seed is not None else None
    eq_cols = [c for c in eq_symbols if c in panel.columns]
    extra = [c for c in (extra_cand or []) if c in panel.columns and c not in eq_cols]
    sel_cols = eq_cols + extra
    off_cols = list(off_sym) if isinstance(off_sym, dict) else ([off_sym] if off_sym else [])
    cols = list(dict.fromkeys(sel_cols + [DEFENSIVE, BENCH] + off_cols))
    weekly = panel[cols].resample("W-FRI").last()
    if clean:
        # 春节、国庆整周休市时 resample 会产生整行 NaN。rolling(40).mean() 吃到
        # 一个 NaN，后面 39 周的均线全是 NaN；而 NaN 与价格比较恒为 False，
        # 等于风控在这段时间里静默失效。旧版回测漏了这一步，68% 的周次受影响。
        weekly = weekly.dropna(how="all")

    mom_s = weekly.pct_change(4)
    mom_l = weekly.pct_change(mom_weeks)
    ma12 = weekly[sel_cols].rolling(mom_weeks).mean()          # 60 个交易日
    score = mom_mix * mom_s + (1.0 - mom_mix) * mom_l

    if rank_mode == "riskadj":
        # 动量除以同期波动：同样涨 30%，走得稳的那只更值得拿。
        # 这是把"谁涨得多"换成"谁涨得干净"，与窗口、持仓数的调参不是一族。
        wk_ret = weekly[sel_cols].pct_change()
        rv = wk_ret.rolling(mom_weeks).std() * math.sqrt(52)
        score = score[sel_cols] / rv.where(rv > 1e-6)
        corr_ret = wk_ret
    elif rank_mode == "high52":
        # 52 周高点邻近度（George & Hwang）：离一年新高越近，说明筹码越干净、
        # 上方没有套牢盘。它和"过去 12 周涨了多少"不是同一个东西。
        hi = weekly[sel_cols].rolling(52, min_periods=40).max()
        score = (weekly[sel_cols] / hi).where(hi > 0)
        corr_ret = weekly[sel_cols].pct_change()
    elif rank_mode == "mix52":
        # 动量与 52 周高点各占一半（先各自截面标准化，避免量纲差太多）
        hi = weekly[sel_cols].rolling(52, min_periods=40).max()
        h52 = (weekly[sel_cols] / hi).where(hi > 0)
        z1 = score[sel_cols].rank(axis=1, pct=True)
        z2 = h52.rank(axis=1, pct=True)
        score = 0.5 * z1 + 0.5 * z2
        corr_ret = weekly[sel_cols].pct_change()
    elif rank_mode == "momentum":
        corr_ret = weekly[sel_cols].pct_change()
    elif rank_mode == "dual":
        # 截面分位各占一半：把"近一月强"和"近一季强"当成两个同等重要的证据，
        # 先各自排成 0~1 的分位再相加，避免 r60 的量纲把 r20 盖掉。
        z1 = mom_s[sel_cols].rank(axis=1, pct=True)
        z2 = mom_l[sel_cols].rank(axis=1, pct=True)
        score = 0.5 * z1 + 0.5 * z2
        corr_ret = weekly[sel_cols].pct_change()
    elif rank_mode == "skip1m":
        # 12-1 动量：跳过最近 4 周。学术口径（Jegadeesh-Titman），
        # 躲开短期反转，也躲开刚刚冲高那几周的均值回归。
        skip = 4
        score = (weekly[sel_cols].shift(skip) /
                 weekly[sel_cols].shift(mom_weeks + skip) - 1.0)
        corr_ret = weekly[sel_cols].pct_change()
    else:
        raise ValueError(rank_mode)

    if vol_tilt:
        # 弹性偏好：在动量分位之上再混一层"这段波动有多大"的分位。
        # vol_tilt=0 是纯动量；=1 是"谁最疯买谁"。用户口径："尽量买弹性好波动大的"。
        wk_ret0 = weekly[sel_cols].pct_change()
        rv0 = wk_ret0.rolling(mom_weeks).std() * math.sqrt(52)
        mz = score[sel_cols].rank(axis=1, pct=True)
        vz = rv0.rank(axis=1, pct=True)
        score = (1.0 - vol_tilt) * mz + vol_tilt * vz

    hs = weekly[BENCH]
    hs_ma = hs.rolling(regime_weeks).mean()
    off_ma_s = None
    if isinstance(off_sym, str) and off_ma and off_sym in weekly.columns:
        off_ma_s = weekly[off_sym].rolling(off_ma).mean()

    # 波动池：只在前 K 个"近期最活跃"的标的里选。
    # 动量赚的是横截面的差异，宽基之间没有差异；妖的、波动大的品种才有trend。
    # 这条规则只用当日之前的数据，可以事先声明、事后复现。
    vol_ok = None
    if vol_pool:
        _v = weekly[sel_cols].pct_change().rolling(vol_win).std()
        vol_ok = _v.rank(axis=1, ascending=False) <= vol_pool

    valid = weekly[eq_cols].notna()
    above = (weekly[eq_cols] > ma12[eq_cols]).where(valid)
    breadth = above.sum(axis=1) / valid.sum(axis=1).replace(0, np.nan)

    hsd = panel[BENCH]
    peak60 = hsd.rolling(60).max()

    ebw = None
    if ext_breath is not None:
        # 全市场宽度（全 A 股个股口径），按周索引前值填充：本周信号用的是上周五及
        # 之前的宽度，再叠加回测 lag=1 的次日执行，信息链条上不偷看未来。
        ebw = pd.Series(ext_breath).astype(float).reindex(weekly.index, method="ffill")

    # 动量崩溃保护：指数从 60 日高点跌超 crash_deep 之后，信号本身最不可信
    # （那通常是急跌转反弹、动量刚被甩下车的阶段）。用"近 crash_win 日内出现过
    # 深跌"来判定，命中就把仓位系数再乘 crash_mult。
    protect = None
    if crash_deep:
        deep = (hsd < peak60 * (1 - crash_deep)).fillna(False)
        protect = deep.rolling(crash_win, min_periods=1).max().astype(bool)

    signals = {}
    last_e = None
    month_end = None
    if rebal == "monthly":
        idx_m = pd.Series(weekly.index)
        month_end = set(idx_m.groupby(idx_m.dt.to_period("M")).max().tolist())
    for dt in weekly.index[mom_weeks + 2:]:
        if dt not in score.index:
            continue
        if month_end is not None and dt not in month_end:
            continue
        pos = panel.index.searchsorted(dt, side="right") - 1
        if pos < 0:
            continue

        crash = bool(hsd.iloc[pos] < peak60.iloc[pos] * (1 - crash_dd)) if crash_dd else False
        # 40 周线还没形成时按"未触发"处理，和 v4 保持同一口径（此时选标也过不了
        # 均线条件，结果仍是空仓待命），避免预热期一个持债一个持币、两条曲线不可比。
        index_off = bool(pd.notna(hs_ma.loc[dt]) and hs.loc[dt] < hs_ma.loc[dt])
        b = breadth.loc[dt]
        breadth_off = bool(pd.notna(b) and b < breadth_min)

        if graded_band:
            # 连续仓位：不再二选一，偏离多少配多少。
            # dev 为指数相对均线的偏离率，在 ±band 之间线性铺开 0~100% 权益。
            off = crash
        elif regime == "index":
            off = index_off
        elif regime == "breadth":
            off = breadth_off
        elif regime == "both":
            off = index_off or breadth_off
        elif regime == "either":
            off = index_off and breadth_off
        elif regime == "none":
            off = False
        else:
            raise ValueError(regime)
        off = off or crash

        if off:
            if off_pick == "best":
                # 防守不等于只能拿十年国债：债券里挑动量最强的，黄金也参选。
                cand_off = [c for c in (DEFENSIVE, "SHSE.511010", "SHSE.511880",
                                        "SHSE.518880") if c in weekly.columns]
                sc_off = score.loc[dt].reindex(cand_off).dropna()
                if len(sc_off):
                    signals[dt] = {sc_off.idxmax(): 1.0}
                    continue
            signals[dt] = {DEFENSIVE: 1.0}
            continue

        row = weekly.loc[dt]
        ok = (row[sel_cols] > ma12.loc[dt, sel_cols]) & (mom_l.loc[dt, sel_cols] > 0)
        if entry_up:
            # 入场确认：近 entry_up 周还得是正的。只在"顺势里挑最强"，
            # 不买刚掉头的那只——动量最怕买在拐点。
            ok = ok & (weekly[sel_cols].pct_change(entry_up).loc[dt, sel_cols] > 0)
        ok = ok.reindex(sel_cols).fillna(False)
        if vol_ok is not None:
            ok = ok & vol_ok.loc[dt].reindex(sel_cols).fillna(False)
        sc = score.loc[dt].reindex(sel_cols)
        sh = mom_s.loc[dt].reindex(sel_cols)
        # 与 v4 保持一致：只按动量分是否有效来筛，不因 4 周涨幅缺失而剔除。
        keep = [s for s in sel_cols if bool(ok.get(s)) and pd.notna(sc.get(s))]
        cand = pd.DataFrame({"score": sc.reindex(keep), "short": sh.reindex(keep)})
        if cand.empty:
            signals[dt] = {DEFENSIVE: 1.0}
            continue

        if rng is not None:
            # 猴子对照：同样的池、同样的均线/入场门槛、同样的仓位管理，
            # 只把"按动量分排序"换成"随机抽"。用来判断选股规则本身有没有 alpha。
            picked = list(cand.sample(n=min(top_n, len(cand)),
                                      random_state=int(rng.randint(1 << 31))).index)
        elif select == "momentum":
            picked = list(cand.sort_values("score", ascending=False).index[:top_n])
        elif select == "pullback":            # 趋势向上的池子里，买这 20 日跌得最多的
            pool = cand.dropna(subset=["short"])
            picked = list(pool.sort_values("short").index[:top_n])
        elif select == "blend":
            first = cand.sort_values("score", ascending=False).index[0]
            rest = cand.drop(index=[first]).dropna(subset=["short"])
            picked = [first]
            if len(rest):
                picked.append(rest.sort_values("short").index[0])
        else:
            raise ValueError(select)

        if max_corr and len(picked) > 1:
            # 两只都按动量最强选，很容易同时抓到同一波行情的两兄弟（半导体+半导体设备、
            # 券商+证券）。相关性太高等于把仓位压在同一个东西上，分散是假的。
            win = corr_ret.iloc[max(0, len(corr_ret.loc[:dt]) - 60):len(corr_ret.loc[:dt])]

            def _corr(a, b):
                if a not in win.columns or b not in win.columns:
                    return 1.0
                z = win[[a, b]].dropna()
                if len(z) < 20:
                    return 1.0
                return float(z[a].corr(z[b]))

            rest = [s for s in cand.sort_values("score", ascending=False).index
                    if s != picked[0]]
            chosen = [picked[0]]
            for s in rest:
                if len(chosen) >= top_n:
                    break
                if all(_corr(s, c) <= max_corr for c in chosen):
                    chosen.append(s)
            picked = chosen

        if len(picked) < top_n and DEFENSIVE not in picked:
            picked.append(DEFENSIVE)

        vols = {}
        for s in picked:
            r = panel[s].pct_change().iloc[max(0, pos - 60):pos]
            v = float(r.std() * np.sqrt(252))
            vols[s] = v if v > 0.001 else 0.02
        inv = {s: 1.0 / v for s, v in vols.items()}
        tot = sum(inv.values())
        w = {s: inv[s] / tot for s in picked}
        if weight_mode == "equal":
            # 不看波动，平均分。低波动品种在 invvol 下会被多配，
            # 那份"稳"是拿收益换来的，值不值要单独验。
            w = {s: 1.0 / len(picked) for s in picked}
        elif weight_mode == "rank":
            raw = [1.0 / (i + 1) for i in range(len(picked))]
            tot_r = sum(raw)
            w = {s: raw[i] / tot_r for i, s in enumerate(picked)}

        over = sum(max(0.0, w[s] - cap) for s in picked)
        if over > 0:
            for s in picked:
                w[s] = min(w[s], cap)
            room = [s for s in picked if w[s] < cap]
            base = sum(w[s] for s in room)
            for s in room:
                w[s] += over * (w[s] / base if base > 0 else 1.0 / len(room))

        if len(picked) > 1:
            sub = panel[picked].iloc[max(0, pos - 60):pos]
            if len(sub) > 20:
                cov = sub.pct_change().cov().values * 252
                vec = np.array([w[s] for s in picked])
                pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
                if pv > target_vol:
                    k = target_vol / pv
                    w = {s: v * k for s, v in w.items()}

        if graded_band:
            dev = float(hs.loc[dt] / hs_ma.loc[dt] - 1) if pd.notna(hs_ma.loc[dt]) else 1.0
            e = min(1.0, max(0.0, (dev + graded_band) / (2.0 * graded_band)))
            if dead_zone and abs(dev) < dead_zone:
                # 无趋势区：指数贴着 52 周线磨（偏离不到 X%），当它没有趋势，
                # 一寸仓位都不给。线性档位在震荡市里会一直给半仓，来回被甩。
                e = 0.0
            if gate_mom:
                mm = hs.pct_change(gate_mom).loc[dt]
                if pd.notna(mm) and mm <= 0:
                    # 指数自己的 gate_mom 周动量还得为正，价格站上均线不算数。
                    e = 0.0
            if breadth_weight and pd.notna(b):
                # 宽度二次确认：候选池里站上 60 日线的比例越低，说明这波"转多"
                # 只是少数品种在撑，于是再压一层仓位。
                bf = min(1.0, max(0.0, (float(b) - breadth_lo) / (breadth_hi - breadth_lo)))
                e *= (1.0 - breadth_weight) + breadth_weight * bf
            if ebw is not None and pd.notna(ebw.get(dt)):
                # 全市场宽度：把"全 A 股里有多少只站上自己的 60 日线"当成第二个
                # 独立的证据源。指数站上 52 周线但个股普遍破位（缩量抱团），
                # 这种"假转多"用指数自己是看不出来的。
                eb_b = float(ebw.get(dt))
                eb_f = min(1.0, max(0.0, (eb_b - eb_lo) / (eb_hi - eb_lo)))
                if eb_mode == "driver":
                    # 完全用宽度决定仓位，不再看指数偏离
                    e = eb_f
                elif eb_mode == "min":
                    # 两个证据取更保守的那个
                    e = min(e, eb_f)
                else:
                    # 在指数档位之上再乘一层宽度系数
                    e *= (1.0 - eb_w) + eb_w * eb_f
            if graded_step and last_e is not None and abs(e - last_e) < graded_step:
                e = last_e          # 仓位变动不够一个档就不动，省掉来回的摩擦
            if protect is not None and bool(protect.iloc[pos]):
                e *= crash_mult
            if deep_thr and dev <= -deep_thr:
                # 深度跌破 52 周线（如 -10% 以下）：历史上一半是熊市中段，
                # 一半是恐慌尾声。这条分支专门测"跌深了反而敢买"。
                e = deep_e
            if e_floor:
                # 底仓系数：急跌闸把卫星压到 0 时，仍留一条最小暴露，
                # 免得"进攻盘"在熊市里退化成一堆债券。
                e = max(e, e_floor)
            last_e = e
            w = {s: v * e for s, v in w.items()}
            if 1.0 - e > 1e-9:
                share = 1.0 - e
                if off_sym:
                    mix = off_sym if isinstance(off_sym, dict) else {off_sym: 1.0}
                    if off_ma_s is not None:
                        v = weekly[off_sym].get(dt)
                        m = off_ma_s.get(dt)
                        if not (pd.notna(v) and pd.notna(m) and v > m):
                            mix = {}
                    used = 0.0
                    for s0, w0 in mix.items():
                        part = share * w0
                        if s0 in panel.columns and pd.notna(panel[s0].get(dt)):
                            w[s0] = w.get(s0, 0.0) + part
                            used += part
                    if used < share - 1e-12:
                        w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + (share - used)
                else:
                    w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + share
        signals[dt] = w

    daily = panel.pct_change()
    idx = list(daily.index)
    exec_map = {}
    for sig_dt, wv in signals.items():
        p = daily.index.searchsorted(sig_dt, side="right") + (lag - 1)
        if p < len(idx):
            exec_map[idx[p]] = wv

    w = {}
    rets, trades = [], 0
    w_hist, cost_hist = [], []
    blocked = {}
    peak = {}
    # 日频持仓止损：只用一个持仓自己的趋势破位来判断，不看指数。
    # 用 shift(1) 保证当天开盘前只知道昨天的收盘，不会偷看当天。
    broke = None
    if stop_ma:
        below = (panel[cols] < panel[cols].rolling(stop_ma).mean()).shift(1).fillna(False)
        if stop_confirm and stop_confirm > 1:
            # 破位确认：连续 N 天收在均线下方才认，单日插针不算。
            below = (below.astype(int).rolling(stop_confirm).sum() >= stop_confirm)
        broke = below
    # 过热兑现：游资那句"板块一致高潮就是兑现卖点"。动量策略的固有缺陷是
    # 只会追、不会在高潮减仓，涨完一段之后把回撤全吃回来。这里用"持仓标的
    # 近 heat_look 日涨幅超过 heat_thr"当作高潮的代理，兑现一部分转国债。
    # 同样 shift(1)，当天开盘前只知道昨天的收盘。
    hot = None
    if heat_look:
        hot = (panel[cols] / panel[cols].shift(heat_look) - 1.0).shift(1)
    for dt in idx:
        c = 0.0
        if dt in exec_map:
            nw = dict(exec_map[dt])
            if stop_lock:
                # 冷静期：刚被止损打出去的标的，N 个交易日内不许接回来。
                # 那一份先放国债——"不追刚出事的票"是纪律，不是仓位管理。
                for s in list(nw):
                    if s != DEFENSIVE and blocked.get(s) is not None and blocked[s] > dt:
                        nw[DEFENSIVE] = nw.get(DEFENSIVE, 0.0) + nw[s]
                        nw[s] = 0.0
                nw = {k: v for k, v in nw.items() if v > 1e-9}
            keys = set(nw) | set(w)
            turnover = sum(abs(nw.get(k, 0.0) - w.get(k, 0.0)) for k in keys)
            if deadband and w and turnover < deadband:
                # 死区：目标只挪了一点点就不动。周频信号本来就有噪声，
                # 为了 2% 的权重差付一次来回成本不划算——顺带把换手砍下来。
                turnover = 0.0
                nw = dict(w)
            if turnover > 1e-9:
                trades += 1
            c = turnover * cost
            w = nw
        pdt = daily.index.searchsorted(dt)
        cut = 0.0
        for s in list(w):
            if s == DEFENSIVE or w[s] <= 0:
                continue
            hit = False
            if trail_pct and s in panel.columns:
                pk = peak.get(s)
                if pk and pdt > 0:
                    pc = panel[s].iloc[pdt - 1]
                    if pd.notna(pc) and float(pc) < pk * (1.0 - trail_pct):
                        hit = True
            if (not hit) and broke is not None and s in broke.columns \
                    and bool(broke.loc[dt, s]):
                hit = True
            if hit:
                cut += w[s]
                w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + w[s]
                w[s] = 0.0
                peak.pop(s, None)
                if stop_lock:
                    blocked[s] = idx[min(pdt + stop_lock, len(idx) - 1)]
        if cut > 1e-9:
            c += cut * cost
            trades += 1
        if hot is not None and dt in hot.index:
            moved = 0.0
            for s in list(w):
                if s == DEFENSIVE or w[s] <= 0:
                    continue
                if s not in hot.columns:
                    continue
                hv = hot.loc[dt, s]
                if pd.isna(hv) or hv <= heat_thr:
                    continue
                part = w[s] * heat_cut
                w[s] -= part
                w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + part
                moved += part
            if moved > 1e-9:
                c += moved * cost
                trades += 1
        w_hist.append(dict(w))
        cost_hist.append(c)
        r = sum(v * float(daily.loc[dt, s]) for s, v in w.items()
                if s in daily.columns and pd.notna(daily.loc[dt, s]))
        rets.append(r - c)
        for s in list(w):
            if s == DEFENSIVE or w[s] <= 0:
                peak.pop(s, None)
                continue
            if s in panel.columns and pd.notna(panel[s].iloc[pdt]):
                px = float(panel[s].iloc[pdt])
                peak[s] = max(peak.get(s, px), px)

    ret = pd.Series(rets, index=idx).dropna()
    eq = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    res = {"cagr": float(cagr), "mdd": mdd, "sharpe": sharpe,
           "calmar": float(cagr / abs(mdd)) if mdd else float("nan"),
           "trades": trades, "_ret": ret, "_sig": signals}
    if return_path:
        res["_w"] = pd.DataFrame(w_hist, index=idx).fillna(0.0)
        res["_cost"] = pd.Series(cost_hist, index=idx)
    return res


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]
    IS = panel.loc[:"2023-12-31"]
    OOS = panel.loc["2023-12-29":]

    cases = [("修正后基线（现版逻辑）", dict()),
             ("旧口径基线（风控半失效）", dict(clean=False))]
    cases.append(("修正 · 只用广度", dict(regime="breadth", breadth_min=0.40)))
    cases.append(("修正 · 广度<50% 停手", dict(regime="breadth", breadth_min=0.50)))
    cases.append(("修正 · 指数且广度<40%", dict(regime="both", breadth_min=0.40)))
    cases.append(("修正 · 上升趋势买回调", dict(select="pullback")))
    cases.append(("修正 · 一只动量一只回调", dict(select="blend")))

    print("%-26s %22s %22s" % ("方案", "样本内 年化/回撤/夏普", "样本外 年化/回撤/夏普"))
    print("-" * 74)
    rows = []
    for label, kw in cases:
        a = run2(IS, core, **kw)
        b = run2(OOS, core, **kw)
        rows.append((label, a, b, kw))
        print("%-26s  %5.1f%%/%6.1f%%/%.2f    %5.1f%%/%6.1f%%/%.2f" % (
            label, a["cagr"] * 100, a["mdd"] * 100, a["sharpe"],
            b["cagr"] * 100, b["mdd"] * 100, b["sharpe"]))

    print("\n==== 全期 ====")
    print("%-26s %7s %7s %7s %8s   %s" % ("方案", "年化", "回撤", "夏普", "调仓次", "2021~2024"))
    years = {}
    for label, _, _, kw in rows:
        r = run2(panel, core, **kw)
        y = r["_ret"].groupby(r["_ret"].index.year).apply(lambda x: (1 + x).prod() - 1)
        years[label] = y
        mid = 1.0
        for yy in (2021, 2022, 2023, 2024):
            if yy in y.index:
                mid *= (1 + y[yy])
        print("%-26s %6.1f%% %6.1f%% %7.2f %8d   %+6.1f%%" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["trades"],
            (mid - 1) * 100))

    print("\n==== 逐年 ====")
    head = [l for l, _, _, _ in rows]
    yy = [i for i in range(2018, 2027)]
    print("%-26s" % "方案" + "".join("%7d" % i for i in yy))
    for label in head:
        s = years[label]
        print("%-26s" % label[:26] + "".join(
            "%6.0f%%" % (s[i] * 100) if i in s.index else "      -" for i in yy))

    payload = {
        "cases": [{"label": l,
                   "is": {k: v for k, v in a.items() if k not in ("_ret", "_sig")},
                   "oos": {k: v for k, v in b.items() if k not in ("_ret", "_sig")}} for l, a, b, _ in rows],
        "yearly": {k: {str(i): float(v) for i, v in s.items()} for k, s in years.items()},
    }
    with open(os.path.join(BASE, "backtest_v10.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED backtest_v10.json")


if __name__ == "__main__":
    main()



