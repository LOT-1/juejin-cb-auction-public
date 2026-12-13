# -*- coding: utf-8 -*-
"""ETF 轮动策略回测（适合 5 万级小资金），数据来自掘金/腾讯日K，输出 JSON + HTML。"""
import json
import math
import os
import time

import numpy as np
import pandas as pd

from market_data import fetch_daily

BASE = os.path.dirname(os.path.abspath(__file__))
START = "2019-01-01"
END = "2026-12-04"

UNIVERSE = [
    ("SHSE.510300", "沪深300"),
    ("SHSE.510500", "中证500"),
    ("SZSE.159915", "创业板"),
    ("SHSE.588000", "科创50"),
    ("SHSE.512100", "中证1000"),
    ("SHSE.518880", "黄金"),
    ("SHSE.513100", "纳指"),
    ("SHSE.511260", "十年国债"),
    ("SHSE.512880", "证券"),
    ("SHSE.512480", "半导体"),
    ("SHSE.515030", "新能源车"),
    ("SHSE.510880", "红利"),
    ("SHSE.513050", "中概互联"),
    ("SZSE.159920", "恒生"),
    ("SHSE.512690", "酒"),
    ("SHSE.512010", "医药"),
]
NAME = dict(UNIVERSE)
DEFENSIVE = "SHSE.511260"


def load_panel():
    series = {}
    for sym, name in UNIVERSE:
        df = fetch_daily(sym, start="2018-06-01")
        if df is None or len(df) < 150:
            print("SKIP", sym, name)
            continue
        series[sym] = df["close"]
        print("LOADED", sym, name, len(df), df.index[0].date(), df.index[-1].date())
    panel = pd.concat(series, axis=1).sort_index()
    return panel


def run_variant(panel, top_n=2, rule="W", cost=0.0012, abs_mom=True,
                mom_short=4, mom_long=12, label="", regime=False, exposure=1.0):
    weekly = panel.resample(rule).last()
    mom_s = weekly.pct_change(mom_short)
    mom_l = weekly.pct_change(mom_long)
    ma = weekly.rolling(mom_long).mean()
    score = 0.4 * mom_s + 0.6 * mom_l
    hs_ma = weekly["SHSE.510300"].rolling(40).mean() if regime else None

    targets = {}
    for dt in weekly.index[mom_long + 2:]:
        row = weekly.loc[dt]
        if regime and bool(weekly["SHSE.510300"].loc[dt] < hs_ma.loc[dt]):
            syms = [DEFENSIVE] if DEFENSIVE in panel.columns else []
        else:
            ok = (row > ma.loc[dt]) & mom_l.loc[dt].notna()
            if abs_mom:
                ok &= (mom_l.loc[dt] > 0)
            cand = score.loc[dt][ok].dropna().sort_values(ascending=False)
            syms = list(cand.index[:top_n])
            if len(syms) < top_n and DEFENSIVE in panel.columns and DEFENSIVE not in syms:
                syms.append(DEFENSIVE)
        w = pd.Series(0.0, index=panel.columns)
        if syms:
            w[syms] = exposure / len(syms)
        targets[dt] = w

    daily = panel.pct_change()
    idx = list(daily.index)
    exec_map = {}
    for sig_dt, w in targets.items():
        pos = daily.index.searchsorted(sig_dt, side="right")
        if pos < len(idx):
            exec_map[idx[pos]] = w

    w = pd.Series(0.0, index=panel.columns)
    rets, trade_days = [], 0
    for dt in idx:
        c = 0.0
        if dt in exec_map:
            nw = exec_map[dt]
            turnover = float((nw - w).abs().sum())
            if turnover > 1e-9:
                trade_days += 1
            c = turnover * cost
            w = nw
        rets.append(float((w * daily.loc[dt]).sum()) - c)

    ret = pd.Series(rets, index=idx).dropna()
    equity = (1 + ret).cumprod()
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    cagr = equity.iloc[-1] ** (1 / years) - 1
    mdd = float((equity / equity.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan")
    calmar = cagr / abs(mdd) if mdd else float("nan")
    ann = ret.groupby(ret.index.year).apply(lambda x: (1 + x).prod() - 1)
    return {
        "label": label,
        "top_n": top_n,
        "rule": rule,
        "cagr": round(float(cagr), 4),
        "max_drawdown": round(mdd, 4),
        "sharpe": round(sharpe, 3),
        "calmar": round(float(calmar), 3),
        "trade_days": trade_days,
        "annual": {str(k): round(float(v), 4) for k, v in ann.items()},
        "equity": {d.strftime("%Y-%m-%d"): round(float(v), 4) for d, v in equity.items()},
    }


def build_benchmark(panel):
    b = panel["SHSE.510300"].pct_change().dropna()
    eq = (1 + b).cumprod()
    years = (b.index[-1] - b.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / years) - 1
    mdd = float((eq / eq.cummax() - 1).min())
    ann = b.groupby(b.index.year).apply(lambda x: (1 + x).prod() - 1)
    return {
        "cagr": round(float(cagr), 4),
        "max_drawdown": round(mdd, 4),
        "annual": {str(k): round(float(v), 4) for k, v in ann.items()},
        "equity": {d.strftime("%Y-%m-%d"): round(float(v), 4) for d, v in eq.items()},
    }


def svg_chart(lines, width=900, height=320):
    pad_l, pad_r, pad_t, pad_b = 54, 18, 16, 36
    dates = sorted({d for _, s, _ in lines for d in s.keys()})
    xs = {d: i for i, d in enumerate(dates)}
    allv = [v for _, s, _ in lines for v in s.values()]
    vmin, vmax = min(allv), max(allv)
    span = max(vmax - vmin, 1e-9)
    vmin -= span * 0.05
    vmax += span * 0.05

    def X(d):
        return pad_l + (xs[d] / max(len(dates) - 1, 1)) * (width - pad_l - pad_r)

    def Y(v):
        return pad_t + (1 - (v - vmin) / (vmax - vmin)) * (height - pad_t - pad_b)

    parts = ['<svg viewBox="0 0 %d %d" xmlns="http://www.w3.org/2000/svg">' % (width, height)]
    for i in range(5):
        y = pad_t + i * (height - pad_t - pad_b) / 4
        val = vmax - i * (vmax - vmin) / 4
        parts.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#243044" stroke-width="1"/>'
                     % (pad_l, y, width - pad_r, y))
        parts.append('<text x="%d" y="%.1f" fill="#7b879c" font-size="11" text-anchor="end">%.2f</text>'
                     % (pad_l - 8, y + 4, val))
    years = sorted({d[:4] for d in dates})
    for yr in years:
        d0 = next((d for d in dates if d.startswith(yr)), None)
        if not d0:
            continue
        x = X(d0)
        parts.append('<text x="%.1f" y="%d" fill="#7b879c" font-size="11" text-anchor="middle">%s</text>'
                     % (x, height - 12, yr))
    for (name, series, color) in lines:
        pts = []
        keys = sorted(series.keys())
        step = max(1, len(keys) // 400)
        for d in keys[::step] + [keys[-1]]:
            pts.append("%.1f,%.1f" % (X(d), Y(series[d])))
        parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2.2" stroke-linejoin="round"/>'
                     % (" ".join(pts), color))
    parts.append('</svg>')
    return "".join(parts)


def pct(v):
    return "%.1f%%" % (v * 100)


def build_html(results, bench, best, current, period):
    best_line = [("策略 " + best["label"], best["equity"], "#e8b04b"),
                 ("沪深300", bench["equity"], "#4a6fa5")]
    chart = svg_chart(best_line)
    rows = ""
    for r in results:
        rows += ("<tr><td>%s</td><td class='num'>%s</td><td class='num'>%s</td>"
                 "<td class='num'>%.2f</td><td class='num'>%.2f</td><td class='num'>%d</td></tr>"
                 % (r["label"], pct(r["cagr"]), pct(r["max_drawdown"]), r["sharpe"], r["calmar"], r["trade_days"]))
    annual_head = "".join("<th>%s</th>" % y for y in range(2019, 2027))
    annual_rows = ""
    for r in [best, bench]:
        name = "策略" if r is best else "沪深300"
        cells = "".join("<td class='num'>%s</td>" % pct(r["annual"].get(str(y), 0)) for y in range(2019, 2027))
        annual_rows += "<tr><td>%s</td>%s</td>" % (name, cells)
    current_rows = ""
    for c in current[:4]:
        current_rows += ("<tr><td>%s</td><td>%s</td><td class='num'>%s</td>"
                         "<td class='num'>%s</td><td class='num'>%s</td></tr>"
                         % (c["name"], c["symbol"], pct(c["mom20"]), pct(c["mom60"]), c["score"]))
    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>策略验证 · ETF 轮动</title>
<style>
:root{--bg:#0d1117;--card:#161b26;--line:#243044;--txt:#d7dde8;--mut:#7b879c;--gold:#e8b04b;--red:#e05a5a;--green:#3fa66a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.6}
.wrap{max-width:980px;margin:0 auto;padding:36px 22px 60px}
h1{font-size:26px;font-weight:600;margin:0 0 6px;letter-spacing:.5px}
.sub{color:var(--mut);font-size:13px;margin-bottom:26px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:18px 0 26px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.kpi .v{font-size:22px;font-weight:600;margin-top:4px}
.kpi .k{color:var(--mut);font-size:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin:18px 0}
.card h2{font-size:15px;margin:0 0 14px;font-weight:600;color:#aab4c6;letter-spacing:.4px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:9px 8px;border-bottom:1px solid var(--line);text-align:left}
th{color:var(--mut);font-weight:500}
.num{text-align:right;font-variant-numeric:tabular-nums}
.note{color:var(--mut);font-size:12px;margin-top:12px}
.best{color:var(--gold)}
</style></head><body><div class="wrap">
<h1>策略验证 · ETF 轮动</h1>
<div class="sub">回测区间 __P0__ ~ __P1__ · 成本假设 单边 0.12%（佣金+滑点）· 数据：掘金/腾讯日K</div>
<div class="grid">
<div class="kpi"><div class="k">最佳年化</div><div class="v best">__CAGR__</div></div>
<div class="kpi"><div class="k">最大回撤</div><div class="v down">__MDD__</div></div>
<div class="kpi"><div class="k">夏普</div><div class="v">__SHARPE__</div></div>
<div class="kpi"><div class="k">沪深300 年化</div><div class="v">__BENCH__</div></div>
</div>
<div class="card"><h2>净值曲线 · 策略 vs 沪深300</h2>__CHART__</div>
<div class="card"><h2>参数对比</h2><table>
<tr><th>方案</th><th class="num">年化</th><th class="num">最大回撤</th><th class="num">夏普</th><th class="num">Calmar</th><th class="num">调仓天数</th></tr>
__ROWS__</table><div class="note">Calmar = 年化收益 / 最大回撤，衡量“承受一单位回撤换来多少收益”。</div></div>
<div class="card"><h2>年度收益</h2><table><tr><th>年份</th>__YEARHEAD__</tr>__ANNUALROWS__</table></div>
<div class="card"><h2>当前信号 · 前 4 名</h2><table>
<tr><th>标的</th><th>代码</th><th class="num">20日动量</th><th class="num">60日动量</th><th class="num">综合分</th></tr>
__CURRENTROWS__</table><div class="note">只列通过“站上60日均线 + 60日动量为正”的标的；空白表示当前无标的合格，应持货币/国债ETF或现金。</div></div>
<div class="note">回测使用当前存续ETF池，存在选择偏差；结果不代表未来收益，仅用于比较规则优劣。</div>
</div></body></html>"""
    html = (html.replace("__P0__", period[0]).replace("__P1__", period[1])
            .replace("__CAGR__", pct(best["cagr"]))
            .replace("__MDD__", pct(best["max_drawdown"]))
            .replace("__SHARPE__", "%.2f" % best["sharpe"])
            .replace("__BENCH__", pct(bench["cagr"]))
            .replace("__CHART__", chart).replace("__ROWS__", rows)
            .replace("__YEARHEAD__", annual_head).replace("__ANNUALROWS__", annual_rows)
            .replace("__CURRENTROWS__", current_rows))
    return html


def main():
    panel = load_panel()
    print("PANEL", panel.shape, panel.index[0].date(), panel.index[-1].date())
    variants = [
        ("周频 · 双标的 · 趋势+绝对动量", dict(top_n=2, rule="W", abs_mom=True)),
        ("周频 · 双标的 · 加大盘风控", dict(top_n=2, rule="W", abs_mom=True, regime=True)),
        ("周频 · 双标的 · 八成仓", dict(top_n=2, rule="W", abs_mom=True, exposure=0.8)),
        ("周频 · 单标的 · 趋势+绝对动量", dict(top_n=1, rule="W", abs_mom=True)),
        ("双周频 · 双标的", dict(top_n=2, rule="2W", abs_mom=True)),
        ("月频 · 双标的", dict(top_n=2, rule="M", abs_mom=True)),
        ("周频 · 双标的 · 仅趋势", dict(top_n=2, rule="W", abs_mom=False)),
    ]
    results = []
    for label, kw in variants:
        r = run_variant(panel, label=label, **kw)
        results.append(r)
        print("%-26s CAGR %6.2f%%  MDD %6.2f%%  Sharpe %.2f  Calmar %.2f  trades %d" % (
            label, r["cagr"] * 100, r["max_drawdown"] * 100, r["sharpe"], r["calmar"], r["trade_days"]))

    bench = build_benchmark(panel)
    print("BENCH 沪深300 CAGR %.2f%% MDD %.2f%%" % (bench["cagr"] * 100, bench["max_drawdown"] * 100))

    # 当前信号（用最近完整周）
    weekly = panel.resample("W").last()
    mom_s = weekly.pct_change(4)
    mom_l = weekly.pct_change(12)
    ma = weekly.rolling(12).mean()
    score = 0.4 * mom_s + 0.6 * mom_l
    last = weekly.index[-1]
    ok = (weekly.loc[last] > ma.loc[last]) & (mom_l.loc[last] > 0)
    cand = score.loc[last][ok].dropna().sort_values(ascending=False)
    current = [{"symbol": s, "name": NAME.get(s, s), "score": round(float(v), 4),
                "mom20": round(float(mom_s.loc[last, s]), 4),
                "mom60": round(float(mom_l.loc[last, s]), 4)} for s, v in cand.items()]

    best = max(results, key=lambda x: x["calmar"] if not math.isnan(x["calmar"]) else -9)
    period = [panel.index[0].strftime("%Y-%m-%d"), panel.index[-1].strftime("%Y-%m-%d")]
    payload = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "period": period,
        "benchmark": {k: v for k, v in bench.items() if k != "equity"},
        "benchmark_equity": bench["equity"],
        "variants": results,
        "best": best,
        "current_signal": current,
        "universe": [{"symbol": s, "name": n} for s, n in UNIVERSE],
    }
    with open(os.path.join(BASE, "backtest_result.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    with open(os.path.join(BASE, "策略验证.html"), "w", encoding="utf-8") as f:
        f.write(build_html(results, bench, best, current, period))
    print("BEST", best["label"])
    print("CURRENT", json.dumps(current[:6], ensure_ascii=False))


if __name__ == "__main__":
    main()
