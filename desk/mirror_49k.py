# coding=utf-8
"""4.9 万镜像盘：把 **ST 的 ETF 动量轮动，按散户真实约束重跑一遍。

1 亿的仿真盘和你的账户不是一个世界。区别不在本金大小，在这四件事：

  1. 整手约束：ETF 最小 100 份。债券 ETF 单价 100 元左右，一手就是 1 万元，
     4.9 万最多买 4 手，仓位精度只有 25%，而 1 亿盘可以精确到 0.01%。
  2. 最低佣金：券商对每笔收 5 元起步（万三费率），4.9 万每周换一次标的，
     一年光起步费就是几百块，占本金 1% 以上；1 亿盘按万三算，起步费可以忽略。
  3. 冲击成本：4.9 万在 ETF 里几乎没有冲击，这是散户唯一占优的地方。
  4. T+1 与可用资金：卖出的钱当天能买，但整手卡住时会出现"想买买不起"。

本文件只做历史重演，不连接账户，不下单。
"""
import json
import math
import os

import numpy as np
import pandas as pd

from market_data import fetch_daily

BASE = os.path.dirname(os.path.abspath(__file__))

PRINCIPAL = 49174.22          # 中信建投 **6468 当前总资产
LOT = 100                     # ETF 一手 100 份
FEE_RATE = 0.0003             # 佣金万三
FEE_MIN = 5.0                 # 每笔最低 5 元
SLIP = 0.001                  # 单边滑点 0.1%

UNIVERSE = ['SHSE.510300', 'SHSE.510500', 'SZSE.159915', 'SHSE.588000',
            'SHSE.512100', 'SHSE.518880', 'SHSE.513100', 'SHSE.511260',
            'SHSE.512880', 'SHSE.512480', 'SHSE.515030', 'SHSE.510880',
            'SHSE.513050', 'SZSE.159920', 'SHSE.512690', 'SHSE.512010']
DEFENSIVE = 'SHSE.511260'
BENCH = 'SHSE.510300'

HOLD_NUM = 2
TARGET_VOL = 0.22
REGIME_WEEKS = 52
CRASH_DD = 0.10
START = "2019-03-01"


def load_panel(symbols):
    series = {}
    for sym in symbols:
        df = fetch_daily(sym, start="2018-06-01")
        if df is None or len(df) < 150:
            print("缺数据:", sym)
            continue
        s = df["close"]
        s = s[~s.index.duplicated(keep="last")]
        series[sym] = s
    panel = pd.concat(series, axis=1).sort_index()
    return panel[~panel.index.duplicated(keep="last")]


def fee_of(amount):
    return max(amount * FEE_RATE, FEE_MIN)


def signals(panel, defensive=DEFENSIVE):
    """周频生成目标权重，与线上 v4 同规则；defensive 可按资金量替换"""
    eq = [s for s in UNIVERSE if s in panel.columns and s != defensive]
    weekly = panel[eq + [defensive]].resample("W-FRI").last().dropna(how="all")
    mom_s = weekly.pct_change(4)
    mom_l = weekly.pct_change(12)
    ma = weekly.rolling(12).mean()
    score = 0.4 * mom_s + 0.6 * mom_l
    hs = weekly[BENCH]
    hs_ma = hs.rolling(REGIME_WEEKS).mean()

    out = {}
    for dt in weekly.index[14:]:
        if dt not in score.index:
            continue
        row = weekly.loc[dt]
        off = bool(hs.loc[dt] < hs_ma.loc[dt])
        peak60 = float(panel[BENCH].loc[:dt].iloc[-60:].max())
        crash = bool(hs.loc[dt] < peak60 * (1 - CRASH_DD))
        if off or crash:
            out[dt] = {defensive: 1.0}
            continue
        ok = (row[eq] > ma.loc[dt, eq]) & (mom_l.loc[dt, eq] > 0)
        cand = score.loc[dt].reindex(eq)[ok].dropna().sort_values(ascending=False)
        picked = list(cand.index[:HOLD_NUM])
        if len(picked) < HOLD_NUM and defensive not in picked:
            picked.append(defensive)
        if not picked:
            out[dt] = {defensive: 1.0}
            continue

        vols = {}
        for s in picked:
            pos = panel.index.searchsorted(dt, side="right")
            r = panel[s].pct_change().iloc[max(0, pos - 60):pos]
            v = float(r.std() * np.sqrt(252))
            vols[s] = v if v > 0.001 else 0.02
        inv = {s: 1.0 / v for s, v in vols.items()}
        tot = sum(inv.values())
        w = {s: inv[s] / tot for s in picked}
        if len(picked) > 1:
            pos = panel.index.searchsorted(dt, side="right")
            sub = panel[picked].iloc[max(0, pos - 60):pos]
            if len(sub) > 20:
                cov = sub.pct_change().cov().values * 252
                vec = np.array([w[s] for s in picked])
                pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
                if pv > TARGET_VOL:
                    k = TARGET_VOL / pv
                    w = {s: v * k for s, v in w.items()}
        out[dt] = w
    return out


def simulate(panel, sigs, principal=PRINCIPAL, lot=LOT, fee_min=FEE_MIN, slip=SLIP,
             label="镜像盘"):
    """逐日推进：现金 + 持仓，按整手撮合，扣真实佣金"""
    idx = list(panel.index)
    pending = None
    cash = principal
    shares = {}
    trades = []
    navs = []

    def px(s, dt):
        v = panel[s].loc[dt]
        if pd.notna(v):
            last_px[s] = float(v)
            return float(v)
        return last_px.get(s)

    def value(dt):
        total = cash
        for s, q in shares.items():
            p = px(s, dt)
            if p:
                total += q * p
        return total

    last_px = {}

    for i, dt in enumerate(idx):
        # 信号在周末生成，下一交易日执行
        if pending:
            w = pending
            pending = None
            # 先卖：不在目标里的全部清掉
            for s in list(shares):
                if s in w:
                    continue
                price = px(s, dt)
                qty = shares.pop(s)
                if not price:
                    trades.append((dt, "卖", s, qty, 0.0))
                    continue
                amt = qty * price
                cash += amt - fee_of(amt) - amt * slip
                trades.append((dt, "卖", s, qty, price))
            # 再买：按当前总资产换算目标份数，整手向下取
            total = value(dt)
            for s, weight in w.items():
                price = px(s, dt)
                if not price:
                    continue
                want = int(total * weight / price / lot) * lot
                cur = shares.get(s, 0)
                gap = want - cur
                if gap > 0:
                    while gap > 0:
                        cost = gap * price
                        if cost + fee_of(cost) + cost * slip <= cash:
                            break
                        gap -= lot
                    if gap > 0:
                        cost = gap * price
                        shares[s] = cur + gap
                        cash -= cost + fee_of(cost) + cost * slip
                        trades.append((dt, "买", s, gap, price))
                elif gap < 0:
                    qty = -gap
                    amt = qty * price
                    shares[s] = cur + gap
                    if shares[s] <= 0:
                        shares.pop(s)
                    cash += amt - fee_of(amt) - amt * slip
                    trades.append((dt, "卖", s, qty, price))

        if dt in sigs and i + 1 < len(idx):
            pending = sigs[dt]

        navs.append((dt, value(dt)))

    series = pd.Series({d: v for d, v in navs}).sort_index()
    ret = series.pct_change().dropna()
    years = (series.index[-1] - series.index[0]).days / 365.25
    cagr = (series.iloc[-1] / series.iloc[0]) ** (1 / years) - 1
    mdd = float((series / series.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")

    total_fee = sum(fee_of(t[3] * t[4]) for t in trades)
    return {
        "label": label,
        "cagr": float(cagr), "mdd": mdd, "sharpe": sharpe,
        "final": float(series.iloc[-1]),
        "trades": len(trades),
        "fee": float(total_fee),
        "fee_pct": float(total_fee / principal),
        "series": series, "trades_list": trades,
    }


def main():
    pool = list(UNIVERSE)
    if 'SHSE.511020' not in pool:
        pool.append('SHSE.511020')
    panel_full = load_panel(pool)
    panel = panel_full.loc[START:]

    cases = [
        ('SHSE.511260', '防守用十年国债 511260（线上同款）'),
        ('SHSE.511020', '防守用活跃国债 511020（一手更小）'),
    ]
    rows = []
    for dfd, label in cases:
        sigs = signals(panel_full, defensive=dfd)
        sigs = {k: v for k, v in sigs.items() if k >= pd.Timestamp(START)}
        r = simulate(panel, sigs, label=label)
        r_free = simulate(panel, sigs, lot=1, fee_min=0.0, slip=0.0,
                          label=label + ' · 无摩擦')
        rows.append((r, r_free, label))
        last_sig = sorted(sigs)[-1]
        print("%s\n  目标(最后一次信号 %s): %s" % (
            label, last_sig.date(),
            ", ".join("%s %.1f%%" % (k, v * 100) for k, v in sigs[last_sig].items())))

    print("\n=== 结果（%s ~ %s）===" % (panel.index[0].date(), panel.index[-1].date()))
    for r, r_free, label in rows:
        print("%-34s 年化 %5.2f%% 回撤 %6.2f%% 夏普 %.2f 期末 %8.0f 成交 %d 笔 佣金 %.0f 元(%.1f%%)" % (
            label, r["cagr"] * 100, r["mdd"] * 100, r["sharpe"],
            r["final"], r["trades"], r["fee"], r["fee_pct"] * 100))
        print("%-34s 无摩擦年化 %5.2f%%（摩擦吃掉 %.2f 个百分点）" % (
            "", r_free["cagr"] * 100, (r_free["cagr"] - r["cagr"]) * 100))

    # 当前可执行指令：按最后一根K线算份数
    best_r, best_free, best_label = rows[1]
    sigs = signals(panel_full, defensive='SHSE.511020')
    last_sig = sorted(sigs)[-1]
    targets = sigs[last_sig]
    print("\n=== 现在照这套做，4.9 万该下什么单 ===")
    total = PRINCIPAL
    left = total
    for sym, w in targets.items():
        price = float(panel[sym].iloc[-1])
        want = int(total * w / price / LOT) * LOT
        amt = want * price
        if amt + fee_of(amt) > total:
            want -= LOT
            amt = want * price
        print("  %s  %.1f%%  -> %d 份 @ %.3f = %.0f 元（佣金 %.0f 元）" % (
            sym, w * 100, want, price, amt, fee_of(amt)))
        left -= amt + fee_of(amt)
    print("  剩余现金 %.0f 元（%.1f%%，受整手约束）" % (left, left / total * 100))

    payload = {
        "principal": PRINCIPAL,
        "window": [str(panel.index[0].date()), str(panel.index[-1].date())],
        "cases": [{"label": l,
                   "real": {k: v for k, v in r.items() if k not in ("series", "trades_list")},
                   "free": {k: v for k, v in fr.items() if k not in ("series", "trades_list")}}
                  for r, fr, l in rows],
        "nav": [{"d": str(d.date()), "v": float(v)} for d, v in best_r["series"].items()],
        "trades": [{"d": str(t[0].date()), "side": t[1], "symbol": t[2],
                    "qty": int(t[3]), "price": float(t[4])} for t in best_r["trades_list"]],
        "plan": {"signal_date": str(last_sig.date()),
                 "targets": {k: float(v) for k, v in targets.items()},
                 "price": {k: float(panel[k].iloc[-1]) for k in targets}},
    }
    with open(os.path.join(BASE, "mirror_result.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("\nSAVED mirror_result.json")


if __name__ == "__main__":
    main()

