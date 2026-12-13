# coding=utf-8
"""纸面账户台账：自己开的仿真盘。

掘金的 REST 网关不支持建号（POST /v3/account-connections 直接回
"V5终端不支持此接口"），SDK 里也没有建号函数，只有终端 UI 能建、而 UI 需登录。
所以新盘开在这套自己的引擎里：资金、策略、数量都由这里说了算。

机制刻意做得"无状态"：
  每次运行，从 2019 年把这只盘重放一遍，算出截至最新收盘的净值，
  写进 paper/accounts/<id>.json。重放是确定性的，所以不会出现"漏跑一天就断档"，
  也不需要修状态文件。

用法：
  python ledger.py            # 建盘 + 回填历史 + 生成报告
  python ledger.py --update   # 只更新到今天（每日 15:12 由计划任务调用）
"""
import argparse
import io
import json
import math
import os
import sys
from datetime import datetime
from string import Template

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.join(os.path.dirname(BASE), "desk")
sys.path.insert(0, DESK)
sys.path.insert(0, BASE)

import g5                                            # noqa: E402
import mirror                                        # noqa: E402
from core import gated_core                          # noqa: E402
from backtest_v3 import load_panel                    # noqa: E402
from backtest_v10 import run2                         # noqa: E402
from backtest_v26 import LIVE, blend_multi            # noqa: E402
from backtest_v37 import (account,                     # noqa: E402
                          RISK as CORE_RISK,
                          BOND as CORE_BOND,
                          GOLD as CORE_GOLD)
from strategy_v51 import UNIVERSE as V51_UNIVERSE      # noqa: E402
from strategy_v51 import sat_params, BENCH             # noqa: E402

OUT = os.path.join(BASE, "accounts")
UNIVERSE = list(V51_UNIVERSE)          # 第五十一版：12 只，剔掉 510300 与 510880
BOND = "SHSE.511260"

LIVE = dict(regime="none", graded_band=0.02, regime_weeks=52, cap=0.85,
            stop_ma=40, max_corr=0.80, target_vol=0.30,
            heat_look=20, heat_thr=0.25, heat_cut=0.5,
            entry_up=4, deadband=0.05)

NAV0 = 1000000.0          # 本金改成一亿的百分之一，与实盘可动用的量级贴近

ACCOUNTS = [
    {"id": "g5", "name": "****ST", "label": "全球趋势 G5", "nav0": NAV0,
     "desc": "沪深300 / 纳指 / 黄金 / 红利四资产，月末看趋势，目标波动 12%"},
    {"id": "sat", "name": "*****ST", "label": "纯动量对照", "nav0": NAV0,
     "desc": "去掉核心底仓，14 只 ETF 纯动量，用来验证核心腿到底是拖累还是减震"},
    {"id": "ens", "name": "*******ST", "label": "主辅组合 70/30", "nav0": NAV0,
     "desc": "七成走 **ST 的 v5、三成走全球趋势 G5；回撤 −13.9%，代价是年化让掉 2.8 个点"},
]


def curve_g5():
    p = g5.load()
    r = g5.backtest(p, nav0=NAV0)
    return r["nav"], r["ret"]


def curve_sat():
    p = load_panel(UNIVERSE + [BOND, "SHSE.518880", BENCH])
    r = run2(p, UNIVERSE, **LIVE)
    nav = NAV0 * (1 + r["_ret"]).cumprod()
    return nav, r["_ret"]


ENS_W = (0.70, 0.30)     # 主腿 A / 辅腿 G5，第 40 号研究定档（夏普 1.36→1.41，边际改善）


def curve_ens():
    """主辅组合：七成资金走 **ST 的 v5，三成走全球趋势 G5。

    两条腿各自满仓运作，所以这既不是加杠杆，也不是"把钱分成两笔各雇一个交易员"。
    每月末按漂移拉回 70/30，并按漂移额计一次成本。
    """
    panel = load_panel(UNIVERSE + [CORE_RISK, CORE_BOND, CORE_GOLD, BENCH])
    core = gated_core(panel)
    kw = dict(LIVE)
    kw["target_vol"] = 0.30
    sat = run2(panel, UNIVERSE, **kw)["_ret"].dropna()
    a = account(core, sat, 0.20).dropna()
    b = g5.backtest(g5.load())["ret"].dropna()
    # 卫星腿要等 52 周均线成立才有值，A 的前头是空的；先削掉再拼，
    # 否则 NaN 会顺着权重漂移一路污染，年化能虚高两个点。
    r = blend_multi([a.dropna(), b.dropna()], list(ENS_W)).dropna()
    nav = NAV0 * (1 + r).cumprod()
    return nav / float(nav.iloc[0]) * NAV0, r          # 起点归位到本金


BUILD = {"g5": curve_g5, "sat": curve_sat, "ens": curve_ens}


def stats(nav):
    ret = nav.pct_change().dropna()
    n = len(ret)
    return {"cagr": float((nav.iloc[-1] / nav.iloc[0]) ** (252.0 / n) - 1),
            "mdd": float((nav / nav.cummax() - 1).min()),
            "sharpe": float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else float("nan"),
            "n": n, "start": nav.index[0].strftime("%Y-%m-%d"),
            "end": nav.index[-1].strftime("%Y-%m-%d"),
            "last": float(nav.iloc[-1]),
            "ret_total": float(nav.iloc[-1] / nav.iloc[0] - 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true")
    ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    curves, rows = {}, []

    for a in ACCOUNTS:
        nav, _ = BUILD[a["id"]]()
        curves[a["id"]] = nav
        st = stats(nav)
        st["id"] = a["id"]
        st["name"] = a["name"]
        st["label"] = a["label"]
        rows.append(st)

        payload = {"id": a["id"], "name": a["name"], "label": a["label"],
                   "nav0": a["nav0"], "desc": a["desc"],
                   "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
                   "stats": st,
                   "history": [{"d": d.strftime("%Y-%m-%d"), "v": round(float(v), 2)}
                               for d, v in nav.items()]}
        with io.open(os.path.join(OUT, "%s.json" % a["id"]), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)

    df = pd.DataFrame({k: v.pct_change() for k, v in curves.items()}).dropna()
    corr = df.corr()
    print("%-10s %-12s %8s %8s %7s %16s" % ("账户", "策略", "年化", "回撤", "夏普", "最新净值"))
    for r in rows:
        print("%-10s %-12s %7.1f%% %7.1f%% %7.2f %16s" % (
            r["name"], r["label"], r["cagr"] * 100, r["mdd"] * 100, r["sharpe"],
            "{:,.0f}".format(r["last"])))
    print("\n两盘日收益相关 %.2f" % corr.loc["g5", "sat"])

    write_html(rows, curves, corr)
    print("OUT %s" % os.path.join(BASE, "纸面账户.html"))


def spark(nav, w=300, h=60):
    v = nav.values.astype(float)
    lo, hi = float(v.min()), float(v.max())
    rng = (hi - lo) or 1.0
    n = len(v)
    step = max(1, n // 220)
    pts = []
    for i in range(0, n, step):
        x = i / (n - 1) * w
        y = h - (v[i] - lo) / rng * (h - 6) - 3
        pts.append("%.1f,%.1f" % (x, y))
    return ("<svg class='spk' viewBox='0 0 %d %d' preserveAspectRatio='none'>"
            "<polyline points='%s' fill='none' stroke='#1e7f4f' stroke-width='1.4'/>"
            "</svg>") % (w, h, " ".join(pts))


CARD = Template("""
    <section class="card">
      <div class="hd"><div><div class="nm">$name</div><div class="lb">$label</div></div>
        <div class="nav">$last</div></div>
      $spark
      <table class="k">
        <tr><td>年化</td><td>$cagr</td><td>最大回撤</td><td>$mdd</td><td>夏普</td><td>$sharpe</td></tr>
        <tr><td>本金</td><td>$nav0</td><td>净赚</td><td>$pnl</td><td>累计</td><td>$total</td></tr>
        <tr><td>区间</td><td colspan="5">$start → $end</td></tr>
      </table>
    </section>""")

PAGE = Template("""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>纸面账户</title>
<style>
:root{--ink:#12151a;--sub:#6b7280;--line:#e6e8ec;--bg:#fbfbfc}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:820px;margin:0 auto;padding:40px 22px 64px}
.eyebrow{font-size:12px;letter-spacing:.16em;color:var(--sub);text-transform:uppercase}
h1{font-size:28px;margin:6px 0 6px;letter-spacing:-.01em}
.lead{color:var(--sub);margin:0 0 26px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 18px 12px;margin-bottom:16px}
.hd{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:8px}
.nm{font-size:17px;font-weight:600;letter-spacing:.02em}
.lb{font-size:12.5px;color:var(--sub);margin-top:2px}
.nav{font-size:20px;font-variant-numeric:tabular-nums}
.spk{width:100%;height:60px;display:block;margin:6px 0 10px}
table.k{width:100%;border-collapse:collapse;font-size:13.5px}
table.k td{padding:5px 4px;border-top:1px solid #f2f3f5;color:#40454d}
table.k td:nth-child(odd){color:var(--sub)}
table.k td:nth-child(even){font-variant-numeric:tabular-nums}
.foot{color:var(--sub);font-size:12.5px;margin-top:28px;line-height:1.7}
h2{font-size:16px;margin:30px 0 10px}
table.m{width:100%;border-collapse:collapse;font-size:13.5px}
table.m th{text-align:left;color:var(--sub);font-weight:500;font-size:12px;padding:7px 4px;border-bottom:1px solid var(--line)}
table.m td{padding:7px 4px;border-bottom:1px solid #f2f3f5;font-variant-numeric:tabular-nums}
.lg{font-size:12.5px;color:var(--sub);margin:-2px 0 8px}
.lg span{display:inline-block;width:16px;height:2px;margin:0 6px 0 16px;vertical-align:middle}
.lg span:first-child{margin-left:0}
.k1{background:#c0392b}
.k2{background:#1e7f4f}
.up{color:#c0392b}.dn{color:#1e7f4f}
</style></head><body><div class="wrap">
<div class="eyebrow">掘金仿真 · 自建纸面账户</div>
<h1>四只盘</h1>
<p class="lead">掘金网关不支持建号，所以这些盘开在自己的引擎里：每天收盘后重放一遍、把净值写进台账。三只 100 万的纸面盘各走一条路，再加一只完全复制中信建投 ****6468 现有持仓的镜像盘。</p>
$mirror
$cards
<h2>相关性</h2>
<table class="m"><thead><tr><th>日收益</th><th>全球趋势</th><th>纯动量</th></tr></thead>
<tbody><tr><td>全球趋势</td><td>1.00</td><td>$c1</td></tr>
<tr><td>纯动量</td><td>$c2</td><td>1.00</td></tr></tbody></table>
<p class="foot">纸面推演，不构成投资建议。数据来自本地日线（前复权），成本单边 0.12%。更新于 $now。</p>
</div></body></html>""")


def spark2(a, b, w=300, h=68):
    """一张图里画两条线：a 实线（原样不动），b 虚线（策略接管）。"""
    va, vb = a.values.astype(float), b.values.astype(float)
    lo = float(min(va.min(), vb.min()))
    hi = float(max(va.max(), vb.max()))
    rng = (hi - lo) or 1.0
    n = len(va)
    step = max(1, n // 220)

    def pts(v):
        out = []
        for i in range(0, n, step):
            x = i / (n - 1) * w if n > 1 else 0
            y = h - (v[i] - lo) / rng * (h - 6) - 3
            out.append("%.1f,%.1f" % (x, y))
        return " ".join(out)

    return ("<svg class='spk' viewBox='0 0 %d %d' preserveAspectRatio='none'>"
            "<polyline points='%s' fill='none' stroke='#c0392b' stroke-width='1.3'/>"
            "<polyline points='%s' fill='none' stroke='#1e7f4f' stroke-width='1.3'"
            " stroke-dasharray='4 3'/></svg>") % (w, h, pts(va), pts(vb))


MIRROR = Template("""
    <section class="card">
      <div class="hd"><div><div class="nm">******ST</div>
        <div class="lb">实盘镜像 · 中信建投 **6468 现有持仓，原样搬进引擎</div></div>
        <div class="nav">$last</div></div>
      $spark
      <div class="lg"><span class="k1"></span>原样不动 $ha
        <span class="k2"></span>策略接管 $hb</div>
      <table class="k">
        <tr><td>区间</td><td colspan="5">$start → $end（$n 个交易日）</td></tr>
        <tr><td>原样不动</td><td>$ra</td><td>策略接管</td><td>$rb</td><td>差额</td><td>$gap</td></tr>
      </table>
      <table class="m">
        <thead><tr><th>持仓</th><th>数量</th><th>成本</th><th>现价</th><th>市值</th><th>盈亏</th></tr></thead>
        <tbody>$rows</tbody></table>
    </section>""")

LEG = Template("<tr><td>$name</td><td>$qty</td><td>$cost</td><td>$price</td>"
               "<td>$mv</td><td class='$cls'>$pnl</td></tr>")


def write_mirror():
    try:
        mirror.refresh()          # 先把持仓标的的日线补到最新，连不上就吃缓存
    except Exception as exc:
        print("MIRROR_REFRESH_ERR", exc)
    hold, v5 = mirror.curves()
    legs = mirror.legs()
    base = float(hold.iloc[0])
    rows = ""
    for g in legs:
        rows += LEG.substitute(
            name=g["name"], qty="{:,.0f}".format(g["qty"]),
            cost="%.3f" % g["cost"], price="%.3f" % g["price"],
            mv="{:,.2f}".format(g["mv"]),
            cls="up" if g["pnl"] >= 0 else "dn",
            pnl="{:+,.2f}".format(g["pnl"]))
    gap = float(v5.iloc[-1] - hold.iloc[-1])
    html = MIRROR.substitute(
        last="{:,.0f}".format(hold.iloc[-1]),
        spark=spark2(hold, v5),
        ha="{:,.0f}".format(hold.iloc[-1]), hb="{:,.0f}".format(v5.iloc[-1]),
        start=hold.index[0].strftime("%Y-%m-%d"),
        end=hold.index[-1].strftime("%Y-%m-%d"), n=len(hold),
        ra="%+.1f%%" % ((hold.iloc[-1] / base - 1) * 100),
        rb="%+.1f%%" % ((v5.iloc[-1] / base - 1) * 100),
        gap="{:+,.0f}".format(gap), rows=rows)

    payload = {"id": "mirror", "name": "******ST",
               "label": "实盘镜像 · 原样不动 / 策略接管",
               "nav0": round(base, 2), "desc": "复制 ****6468 真实持仓",
               "updated": datetime.now().strftime("%Y-%m-%d %H:%M"),
               "stats": {"start": hold.index[0].strftime("%Y-%m-%d"),
                          "end": hold.index[-1].strftime("%Y-%m-%d"),
                          "n": len(hold),
                          "hold_last": float(hold.iloc[-1]),
                          "v5_last": float(v5.iloc[-1]),
                          "hold_ret": float(hold.iloc[-1] / base - 1),
                          "v5_ret": float(v5.iloc[-1] / base - 1),
                          "gap": gap},
               "legs": legs,
               "history": [{"d": d.strftime("%Y-%m-%d"),
                            "hold": round(float(a), 2),
                            "v5": round(float(b), 2)}
                           for d, a, b in zip(hold.index, hold, v5)]}
    with io.open(os.path.join(OUT, "mirror.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return html


def write_html(rows, curves, corr):
    cards = ""
    for r in rows:
        nav0 = next(a["nav0"] for a in ACCOUNTS if a["id"] == r["id"])
        pnl = r["last"] - nav0
        cards += CARD.substitute(
            name=r["name"], label=r["label"],
            last="{:,.0f}".format(r["last"]), spark=spark(curves[r["id"]]),
            nav0="{:,.0f}".format(nav0),
            pnl="{:+,.0f}".format(pnl),
            cagr="%.1f%%" % (r["cagr"] * 100), mdd="%.1f%%" % (r["mdd"] * 100),
            sharpe="%.2f" % r["sharpe"], start=r["start"], end=r["end"],
            total="%+.0f%%" % (r["ret_total"] * 100))
    html = PAGE.substitute(
        mirror=write_mirror(),
        cards=cards, c1="%.2f" % corr.loc["g5", "sat"], c2="%.2f" % corr.loc["sat", "g5"],
        now=datetime.now().strftime("%Y-%m-%d %H:%M"))
    with io.open(os.path.join(BASE, "纸面账户.html"), "w", encoding="utf-8") as f:
        f.write(html)


if __name__ == "__main__":
    main()
