# coding=utf-8
"""生成第三轮升级报告：参数寻优、结构改造、以及两个仿真盘的最终配置。"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))


def pct(v):
    return "%.1f%%" % (v * 100)


def load(name):
    with open(os.path.join(BASE, name), "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    v3 = load("backtest_v3.json")
    v4 = load("backtest_v4.json")

    rows3 = ""
    for item in v3["ranking"][:6]:
        i, o = item["is"], item["oos"]
        rows3 += ("<tr><td>%s</td><td class='num'>%s</td><td class='num'>%s</td><td class='num'>%.2f</td>"
                  "<td class='num'>%s</td><td class='num'>%s</td><td class='num'>%.2f</td></tr>" % (
                      item["label"], pct(i["cagr"]), pct(i["mdd"]), i["sharpe"],
                      pct(o["cagr"]), pct(o["mdd"]), o["sharpe"]))
    live = v3["live"]
    rows3 += ("<tr class='hl'><td>线上现版（4/12 周·单周·40 周线·510300）</td>"
              "<td class='num'>%s</td><td class='num'>%s</td><td class='num'>—</td>"
              "<td class='num'>%s</td><td class='num'>%s</td><td class='num'>—</td></tr>" % (
                  pct(live["is"]["cagr"]), pct(live["is"]["mdd"]),
                  pct(live["oos"]["cagr"]), pct(live["oos"]["mdd"])))

    rows4 = ""
    for item in v4["ranking"]:
        f, i, o = item["full"], item["is"], item["oos"]
        cls = " class='hl'" if item["label"].startswith("熔断10%/清仓") else ""
        rows4 += ("<tr%s><td>%s</td><td class='num'>%s</td><td class='num'>%s</td><td class='num'>%.2f</td>"
                  "<td class='num'>%s</td><td class='num'>%s</td></tr>" % (
                      cls, item["label"], pct(f["cagr"]), pct(f["mdd"]), f["sharpe"],
                      pct(i["cagr"]), pct(o["cagr"])))

    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>策略升级 · 第二轮</title>
<style>
:root{--bg:#0b0f16;--card:#141a24;--line:#222c3c;--txt:#dbe2ee;--mut:#7c889d;--gold:#e6b45a;--red:#e05d5d;--green:#3ba76a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:1000px;margin:0 auto;padding:34px 20px 56px}
.eyebrow{color:var(--gold);font-size:12px;letter-spacing:2px}
h1{font-size:27px;margin:6px 0 4px;font-weight:600}
.sub{color:var(--mut);font-size:12.5px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:14px 0}
.card h2{font-size:14px;margin:0 0 10px;font-weight:600;color:#a7b3c7;letter-spacing:.5px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th,td{padding:7px 6px;border-bottom:1px solid var(--line);text-align:left}
th{color:var(--mut);font-weight:500}
.num{text-align:right;font-variant-numeric:tabular-nums}
tr.hl td{color:var(--gold)}
.note{color:var(--mut);font-size:12px;margin-top:10px}
.lead{background:linear-gradient(135deg,#1a2130,#141a24);border:1px solid #2d3a4f;border-left:3px solid var(--gold);border-radius:10px;padding:14px 16px;font-size:13.5px;margin:12px 0}
ul{margin:6px 0 0 18px;padding:0}li{margin:5px 0;font-size:13px;color:#b7c2d3}
.grid{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin:12px 0}
.kv{background:#10161f;border:1px solid var(--line);border-radius:10px;padding:13px 15px}
.kv .k{color:var(--mut);font-size:12px}.kv .v{font-size:15px;font-weight:600;margin-top:3px}
.kv .d{color:#93a0b5;font-size:12px;margin-top:3px}
.foot{color:#5b677a;font-size:11px;margin-top:24px;border-top:1px solid var(--line);padding-top:12px}
</style></head><body><div class="wrap">
<div class="eyebrow">东财掘金 · 仿真盘策略</div>
<h1>第二轮升级 · 参数与结构</h1>
<div class="sub">样本内 2018-06 ~ 2023-12 ／ 样本外 2024-01 ~ 2026-12 ／ 成本单边 0.12%</div>

<div class="lead">先说结论：参数没必要再动了。24 组参数里，线上这套（20/60 日动量、单周确认、沪深300 40 周线）就是样本内最优，样本外也没塌。真正值得加的只有一条——沪深300 从 60 日高点回撤超 10% 就先跑。</div>

<div class="card"><h2>参数寻优（各取前 6 名，按样本内外综合排序）</h2>
<table><tr><th>参数组合</th><th class="num">样本内年化</th><th class="num">样本内回撤</th><th class="num">夏普</th><th class="num">样本外年化</th><th class="num">样本外回撤</th><th class="num">夏普</th></tr>
__ROWS3__
</table><div class="note">动量窗口、连续确认周数、风控指数三条线做了全组合。加“连续两周合格”反而全线变差，说明这个池子的动量持续性没那么强，等确认就迟了。</div></div>

<div class="card"><h2>结构改造（14 组）</h2>
<table><tr><th>方案</th><th class="num">全期年化</th><th class="num">全期回撤</th><th class="num">夏普</th><th class="num">样本内年化</th><th class="num">样本外年化</th></tr>
__ROWS4__
</table><div class="note">熔断 8% 太紧，来回被扫，年化掉到 11%；12% 与 10% 接近。调仓缓冲（权重变动小于 5% 不动）几乎没差别，说明换手本身不是问题。</div></div>

<div class="card"><h2>这一轮改了什么</h2>
<ul>
<li><b>加急跌熔断</b>：沪深300 收盘比 60 日最高点低 10% 以上，当期直接清权益、全仓国债 ETF，不等周线走坏。样本外年化从 8.9% 抬到 10.7%，回撤从 -20.1% 收窄到 -16.6%。</li>
<li><b>执行拆成两步</b>：先挂卖单，等 15 秒再挂买单，避免卖单没成交、账户没钱导致买单被拒。这条对 2 亿的盘尤其重要。</li>
<li><b>两个盘用同一套引擎</b>：<b>**ST</b> 2 标的 / 22% 波动预算；<b>***ST</b> 3 标的 / 20% 波动预算，作为分散度更高的对照组。</li>
</ul></div>

<div class="card"><h2>两个仿真盘的最终配置</h2>
<div class="grid">
<div class="kv"><div class="k">**ST</div><div class="v">1 亿 · 双标的 · 22% 预算</div><div class="d">年化 14.0% / 回撤 -19.4% / 夏普 0.87</div></div>
<div class="kv"><div class="k">***ST</div><div class="v">2 亿 · 三标的 · 20% 预算</div><div class="d">年化 11.6% / 回撤 -17.9% / 夏普 0.87</div></div>
</div>
<div class="note">两套都带 40 周线风控与 10% 急跌熔断。***ST 原来跑的超跌反弹没有做过任何样本外检验，这次一并换掉。</div></div>

<div class="foot">回测使用当前存续 ETF 池，存在选择偏差；0.12% 单边成本未计冲击成本。历史结果不代表未来收益。</div>
</div></body></html>"""

    html = html.replace("__ROWS3__", rows3).replace("__ROWS4__", rows4)
    out = os.path.join(BASE, "策略升级_v3.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("WROTE", out)


if __name__ == "__main__":
    main()
