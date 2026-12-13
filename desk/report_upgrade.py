# coding=utf-8
"""生成策略升级对比报告：原版 vs 升级版（同一份数据、同一套成本假设）"""
import os

from backtest_etf import svg_chart
from backtest_v2 import POOL, BONDS, run, load_panel

BASE = os.path.dirname(os.path.abspath(__file__))

VARIANTS = [
    ("原版 · 双标的等权", dict(top_n=2, weight="equal", regime_ma=40)),
    ("升级版 · 波动率加权 + 22% 波动预算", dict(top_n=2, weight="invvol", regime_ma=40, target_vol=0.22)),
]

BENCH_SYM = "SHSE.510300"


def pct(v):
    return "%.1f%%" % (v * 100)


def main():
    symbols = [s for s, _ in POOL + BONDS]
    panel = load_panel(symbols)
    core = [s for s, _ in POOL[:15] if s in panel.columns]

    res = []
    for label, kw in VARIANTS:
        r = run(panel, eq_symbols=core, **kw)
        r["label"] = label
        res.append(r)
        print("%-32s CAGR %.2f%% MDD %.2f%% Sharpe %.2f Calmar %.2f" % (
            label, r["cagr"] * 100, r["max_drawdown"] * 100, r["sharpe"], r["calmar"]))

    bench = panel[BENCH_SYM].pct_change().dropna()
    beq = (1 + bench).cumprod()
    years = (bench.index[-1] - bench.index[0]).days / 365.25
    bench_info = {
        "cagr": float(beq.iloc[-1] ** (1 / years) - 1),
        "max_drawdown": float((beq / beq.cummax() - 1).min()),
        "equity": {d.strftime("%Y-%m-%d"): round(float(v), 4) for d, v in beq.items()},
    }

    old, new = res
    chart = svg_chart([
        ("升级版", new["equity"], "#e8b04b"),
        ("原版", old["equity"], "#7d8ea8"),
        (BENCH_SYM, bench_info["equity"], "#4a6fa5"),
    ])

    rows = ""
    for r in res:
        rows += ("<tr><td>%s</td><td class='num'>%s</td><td class='num'>%s</td><td class='num'>%.2f</td>"
                 "<td class='num'>%.2f</td><td class='num'>%.2f</td><td class='num'>%d</td>"
                 "<td class='num'>%s</td><td class='num'>%s</td></tr>" % (
                     r["label"], pct(r["cagr"]), pct(r["max_drawdown"]), r["sharpe"], r["sortino"],
                     r["calmar"], r["trade_days"],
                     "%s / %s" % (pct(r["seg1"][0]), pct(r["seg1"][1])),
                     "%s / %s" % (pct(r["seg2"][0]), pct(r["seg2"][1]))))
    rows += ("<tr><td>沪深300（买入持有）</td><td class='num'>%s</td><td class='num'>%s</td>"
             "<td class='num'>—</td><td class='num'>—</td><td class='num'>—</td><td class='num'>—</td>"
             "<td class='num'>—</td><td class='num'>—</td></tr>"
             % (pct(bench_info["cagr"]), pct(bench_info["max_drawdown"])))

    yrs = [str(y) for y in range(2018, 2027)]
    head = "".join("<th class='num'>%s</th>" % y for y in yrs)
    ann_rows = ""
    for r, name in [(old, "原版"), (new, "升级版")]:
        cells = "".join("<td class='num'>%s</td>" % pct(r["annual"].get(y, 0.0)) for y in yrs)
        ann_rows += "<tr><td>%s</td>%s</tr>" % (name, cells)

    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>策略升级 · ETF 轮动</title>
<style>
:root{--bg:#0b0f16;--card:#141a24;--line:#222c3c;--txt:#dbe2ee;--mut:#7c889d;--gold:#e6b45a;--red:#e05d5d;--green:#3ba76a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:980px;margin:0 auto;padding:34px 20px 56px}
.eyebrow{color:var(--gold);font-size:12px;letter-spacing:2px}
h1{font-size:28px;margin:6px 0 4px;font-weight:600}
.sub{color:var(--mut);font-size:12.5px;margin-bottom:22px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:16px 0 8px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.kpi .k{color:var(--mut);font-size:12px}.kpi .v{font-size:21px;font-weight:600;margin-top:2px;font-variant-numeric:tabular-nums}
.delta{font-size:11.5px;color:var(--green);margin-top:2px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:16px 0}
.card h2{font-size:14px;margin:0 0 12px;font-weight:600;color:#a7b3c7;letter-spacing:.5px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th,td{padding:8px 6px;border-bottom:1px solid var(--line);text-align:left}
th{color:var(--mut);font-weight:500}
.num{text-align:right;font-variant-numeric:tabular-nums}
.up{color:#e05d5d}
.note{color:var(--mut);font-size:12px;margin-top:10px}
ul{margin:6px 0 0 18px;padding:0}li{margin:5px 0;font-size:13px;color:#b7c2d3}
.foot{color:#5b677a;font-size:11px;margin-top:24px;border-top:1px solid var(--line);padding-top:12px}
</style></head><body><div class="wrap">
<div class="eyebrow">东财掘金 · 仿真盘策略</div>
<h1>ETF 轮动 · 升级对照</h1>
<div class="sub">回测区间 2018-06 ~ 2026-12 ｜ 成本单边 0.12% ｜ 数据 掘金日K（前复权）</div>

<div class="grid">
<div class="kpi"><div class="k">升级版年化</div><div class="v">__CAGR__</div><div class="delta">原版 __CAGR0__</div></div>
<div class="kpi"><div class="k">最大回撤</div><div class="v up">__MDD__</div><div class="delta">原版 __MDD0__</div></div>
<div class="kpi"><div class="k">夏普</div><div class="v">__SHARPE__</div><div class="delta">原版 __SHARPE0__</div></div>
<div class="kpi"><div class="k">Calmar</div><div class="v">__CALMAR__</div><div class="delta">原版 __CALMAR0__</div></div>
</div>

<div class="card"><h2>净值曲线</h2>__CHART__
<div class="note">金色为升级版，灰色为原版，蓝色为沪深300。纵轴为净值倍数。</div></div>

<div class="card"><h2>指标对比</h2><table>
<tr><th>方案</th><th class="num">年化</th><th class="num">最大回撤</th><th class="num">夏普</th><th class="num">索提诺</th><th class="num">Calmar</th><th class="num">调仓天数</th><th class="num">前半段 年化/回撤</th><th class="num">后半段 年化/回撤</th></tr>
__ROWS__
</table><div class="note">前后半段按交易日对半分，用来检查收益是不是只靠某一段行情。</div></div>

<div class="card"><h2>年度收益</h2><table><tr><th>方案</th>__YEARHEAD__</tr>__ANNUALROWS__</table></div>

<div class="card"><h2>改了什么</h2>
<ul>
<li><b>权重</b>：两只各 50% → 按 60 日波动率倒数分配，低波资产多给、高波资产少给，单只最多 65%。</li>
<li><b>风险预算</b>：用 60 日协方差估组合年化波动，超过 22% 就整体缩仓，剩下的留现金。</li>
<li><b>其余不动</b>：仍是周一双标的、20/60 日动量打分（0.4/0.6）、站上 60 日线且 r60&gt;0、沪深300 跌破 40 周线清权益奔国债。</li>
</ul></div>

<div class="foot">回测用现存活 ETF 池，存在选择偏差；成本假设 0.12% 单边，未计冲击成本。历史结果不代表未来收益。</div>
</div></body></html>"""

    html = (html.replace("__CAGR__", pct(new["cagr"])).replace("__CAGR0__", pct(old["cagr"]))
            .replace("__MDD__", pct(new["max_drawdown"])).replace("__MDD0__", pct(old["max_drawdown"]))
            .replace("__SHARPE__", "%.2f" % new["sharpe"]).replace("__SHARPE0__", "%.2f" % old["sharpe"])
            .replace("__CALMAR__", "%.2f" % new["calmar"]).replace("__CALMAR0__", "%.2f" % old["calmar"])
            .replace("__CHART__", chart).replace("__ROWS__", rows)
            .replace("__YEARHEAD__", head).replace("__ANNUALROWS__", ann_rows))

    out = os.path.join(BASE, "策略升级.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("WROTE", out)


if __name__ == "__main__":
    main()
