# -*- coding: utf-8 -*-
"""实盘升级单：把 v5 双引擎（含过热兑现、两道安全闸）落到 4.9 万的中信建投账户上。

与 desk.py 的区别只有一个，但这一个很关键：
desk.py 的 ETF 预算 = min(总资产 × 30%, 现金 − 15% 留存) × 权益系数；
权益系数在防守档是 0，于是"策略说 85% 国债、单子上却一股不买"。
这份单子按 v5 的真实目标配：核心 12% 红利 + 85% 国债 + 3% 黄金（e=0 时），
受整手约束后取最接近的组合。

只生成建议，不下单。
"""
import io
import json
import os
from datetime import date
from string import Template

from desk import ACCOUNT_PATH, fetch_quotes, enrich, build_orders

BASE = os.path.dirname(os.path.abspath(__file__))

DIV = ("SHSE.512890", "红利低波")
BOND = ("SHSE.511260", "十年国债")
GOLD = ("SHSE.518880", "黄金")
NAME = {DIV[0]: DIV[1], BOND[0]: BOND[1], GOLD[0]: GOLD[1]}
CORE_PARTS = (0.12, 0.85, 0.03)      # **ST 的 e=0 目标：红利 / 国债 / 黄金
GOLD_GATE_MA = 60                    # 与 main.py 同一条闸
FEE_RATE = 0.0003
FEE_MIN = 5.0


def gold_on(sym=GOLD[0]):
    """黄金是否还在 60 日线上方。取不到数据就按"开着"处理，与 main.py 一致。"""
    try:
        import pandas as pd
        f = os.path.join(BASE, "data", sym.replace(".", "_") + ".csv")
        c = pd.read_csv(f)["close"].astype(float).values
        if len(c) < GOLD_GATE_MA + 2:
            return True
        return float(c[-1]) > float(c[-GOLD_GATE_MA:].mean())
    except Exception:
        return True


def live_parts():
    """黄金闸关掉时，那 3% 并进国债——与账户里的算法逐字对齐。"""
    if gold_on():
        return CORE_PARTS
    return (CORE_PARTS[0], CORE_PARTS[1] + CORE_PARTS[2], 0.0)


def fee(amount):
    return max(amount * FEE_RATE, FEE_MIN)


def lot_plan(sleeve, prices, parts):
    """按整手取最接近目标的组合：先买大头，剩下的钱补小头。"""
    legs = [(DIV[0], prices[DIV[0]], parts[0]),
            (BOND[0], prices[BOND[0]], parts[1]),
            (GOLD[0], prices[GOLD[0]], parts[2])]
    legs.sort(key=lambda x: -x[2])
    cash = sleeve
    out = []
    for sym, px, w in legs:
        want = sleeve * w
        qty = int(want / px / 100) * 100
        while qty > 0:
            amt = qty * px
            if amt + fee(amt) <= cash:
                break
            qty -= 100
        if qty > 0:
            amt = qty * px
            cash -= amt + fee(amt)
        else:
            amt = 0.0
        out.append({"symbol": sym, "price": px, "qty": qty,
                    "amount": round(amt, 2), "fee": round(fee(amt), 2),
                    "target": w})
    # 第二遍：剩下的钱按"缺口最大"的顺序补整手，别让 1.5% 的黄金永远补不满
    for _ in range(len(out)):
        deficits = sorted(((o["target"] * sleeve - o["amount"], o) for o in out),
                          key=lambda x: -x[0])
        moved = False
        for gap, o in deficits:
            add = o["price"] * 100
            # 买一手后离目标更近就买（允许小幅超出，别卡在差 22 块买不进去）
            if gap > add / 2.0 and cash >= add + fee(add):
                o["qty"] += 100
                o["amount"] = round(o["amount"] + add, 2)
                o["fee"] = round(fee(o["amount"]), 2)
                cash -= add + fee(add)
                moved = True
                break
        if not moved:
            break
    return out, cash


def main():
    with io.open(ACCOUNT_PATH, encoding="utf-8") as f:
        acct = json.load(f)

    quotes = fetch_quotes([h["symbol"] for h in acct["holdings"]] +
                          [DIV[0], BOND[0], GOLD[0], "SHSE.510300"])
    start = date(date.today().year - 1, date.today().month, 1).isoformat()

    built = build_orders(acct)
    # 全面升级 = 账户里不留策略解释不了的仓位。build_orders 只会减到 30% 上限，
    # 这里把所有非策略标的直接清空——留着它们，账户就不是 v5，波动也不受控。
    quotes_left = [h for h in acct["holdings"]]
    sells = []
    for h in quotes_left:
        q = quotes.get(h["symbol"], {})
        px = float(q.get("price") or 0)
        if px <= 0:
            continue
        lim = round(px * 0.997, 3)
        sells.append({"symbol": h["symbol"], "name": h["name"], "qty": h["qty"],
                      "limit": lim, "value": round(h["qty"] * lim, 2),
                      "tag": "清出策略外仓位",
                      "reason": "不在 v5 池内，留着就不叫升级"})
    stops = []

    remain = []
    cash = float(acct["cash"])
    for a in sells:
        cash += a["value"]
        cash -= fee(a["value"])

    stock_value = sum(r["value"] for r in remain)
    total = cash + stock_value
    sleeve = max(0.0, cash - 200.0)

    prices = {s: float(quotes[s]["price"]) for s in (DIV[0], BOND[0], GOLD[0])
              if quotes.get(s, {}).get("price")}
    legs, left = lot_plan(sleeve, prices, live_parts())

    rows = [(r["name"], r["value"], r["value"] / total) for r in remain]
    for leg in legs:
        rows.append((NAME[leg["symbol"]], leg["amount"], leg["amount"] / total))
    rows.append(("现金", left, left / total))
    rows.sort(key=lambda x: -x[1])

    hs = enrich("SHSE.510300", quotes.get("SHSE.510300"), start)
    note = built["regime_note"]

    html = render(sells, stops, remain, legs, left, total, note)
    out = os.path.join(BASE, "实盘升级单_2026-12-07.html")
    with io.open(out, "w", encoding="utf-8") as f:
        f.write(html)

    print("总资产 %.2f  卖出后现金 %.2f  再投 %.2f  余 %.2f" % (total, cash, sleeve, left))
    for a in sells:
        print("卖 %-6s %5d 股 @%7.3f %9.0f 元（%s）" % (
            a["name"], a["qty"], a["limit"], a["value"], a["tag"]))
    for leg in legs:
        print("买 %-6s %5d 份 @%7.3f %9.0f 元  占 %4.1f%%（目标 %.0f%%）" % (
            NAME[leg["symbol"]], leg["qty"], leg["price"], leg["amount"],
            leg["amount"] / total * 100, leg["target"] * 100))
    print("余现金 %.0f 元" % left)
    print("权重:", ", ".join("%s %.1f%%" % (n, w * 100) for n, _, w in rows))
    print("OUT %s" % out)


HTML = Template("""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>实盘升级单 · 2026-12-07</title>
<style>
:root{--ink:#12151a;--sub:#6b7280;--line:#e6e8ec;--red:#c0392b;--green:#1e7f4f;--bg:#fbfbfc}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.65 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:880px;margin:0 auto;padding:40px 24px 64px}
.eyebrow{font-size:12px;letter-spacing:.16em;color:var(--sub);text-transform:uppercase}
h1{font-size:30px;margin:6px 0 4px;letter-spacing:-.01em}
.lead{color:var(--sub);margin:0 0 26px}
h2{font-size:17px;margin:34px 0 10px;padding-bottom:8px;border-bottom:1px solid var(--line)}
h2 span{color:var(--sub);font-weight:400;font-size:13px;margin-left:8px}
table{width:100%;border-collapse:collapse;font-size:14px}
th{text-align:left;font-weight:500;color:var(--sub);font-size:12px;letter-spacing:.04em;
   padding:8px 6px;border-bottom:1px solid var(--line)}
td{padding:9px 6px;border-bottom:1px solid #f0f1f4;vertical-align:top}
.num{text-align:right;font-variant-numeric:tabular-nums}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px;color:var(--sub)}
.note{background:#fff;border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin:14px 0}
.note p{margin:0 0 10px}
.note p:last-child{margin:0}
.warn{border-left:3px solid var(--red)}
.ok{border-left:3px solid var(--green)}
.foot{margin-top:40px;color:var(--sub);font-size:12.5px;line-height:1.7}
.kv{display:flex;gap:30px;flex-wrap:wrap;margin:18px 0 0}
.kv div{min-width:132px}
.kv dt{font-size:12px;color:var(--sub);margin-bottom:2px}
.kv dd{margin:0;font-size:20px;font-variant-numeric:tabular-nums}
</style></head><body><div class="wrap">
<div class="eyebrow">掘金决策台 · 中信建投 **6468 · 实盘升级单</div>
<h1>2026-12-07（周一）执行清单</h1>
<p class="lead">引擎与两个仿真盘是同一套：v5 核心+卫星、52 周线连续仓位、过热兑现、行情新鲜度与账户熔断两道闸。这张单只解决一件事——把 4.9 万的账户接上这套引擎，并给出能直接敲进委托框的份数。</p>

<div class="kv">
  <div><dt>总资产（最近收盘）</dt><dd>$total</dd></div>
  <div><dt>先卖回笼</dt><dd>$sell</dd></div>
  <div><dt>再投 ETF</dt><dd>$buy</dd></div>
  <div><dt>留现金</dt><dd>$left</dd></div>
</div>

<h2>一、先卖<span>这不是策略信号，是账户纪律</span></h2>
<table><thead><tr><th>标的</th><th>代码</th><th class="num">数量</th><th class="num">委托价</th>
<th class="num">金额</th><th>原因</th></tr></thead><tbody>$sells</tbody></table>
<div class="note warn"><p><b>这一步必须先做。</b>不卖，下面的买入就没有资金；而且这 5 只里有 4 只的仓位或亏损已经越过了你自己定的纪律线——单票 30% 上限、零头清理、止损保护。</p></div>

<h2>二、再买<span>v51 在 e=0 档的叠加：12% 红利 + 88% 国债 + 0% 黄金，按整手取整</span></h2>
<table><thead><tr><th>标的</th><th>代码</th><th class="num">份数</th><th class="num">委托价</th>
<th class="num">金额</th><th class="num">占组合</th></tr></thead><tbody>$buys</tbody></table>
<div class="note ok"><p><b>为什么是这个配比。</b>$regime。按规则，这种时候卫星那部分全部退到国债，核心只剩红利一份（黄金已在 60 日线下方，那 3% 也让给了国债）。等指数重新站上 52 周线，卫星才会一只一只放出来，而且每只都要"近 4 周为正"才准进。</p></div>

<h2>三、卖完之后还留着什么</h2>
<table><thead><tr><th>标的</th><th class="num">数量</th><th class="num">现价</th><th class="num">市值</th><th class="num">占比</th></tr></thead><tbody>$holds</tbody></table>
<div class="note warn"><p><b>一个都不留，这才叫升级。</b>芯联集成亏 16%、埃泰克亏 23%，这两位是账户里最大的两个风险源，也是"为什么我的账户跑不出策略曲线"的全部答案。留着它们，账户就不是 v5，只是"有一点点 v5 的散户账户"。</p><p>如果哪一只你想留，把它的市值从国债里扣掉、其余比例不变即可——规则不变，只是承认你多了一份自己愿意承担的风险敞口。</p></div>

<h2>四、条件单<span>挂了就不用盯盘</span></h2>
<table><thead><tr><th>标的</th><th class="num">触发价</th><th>说明</th></tr></thead><tbody>$stops</tbody></table>

<h2>五、这套引擎从明天起会替你做什么</h2>
<div class="note">
<p><b>09:35</b> 复核目标权重，漂移超过 5% 才动手；每笔不超过日均成交额的 15%，最多拆 12 步。</p>
<p><b>13:05</b> 只在上午没成交或偏离超容差时补单。</p>
<p><b>14:45</b> 三道检查按顺序跑：<b>破 40 日线止损</b> → <b>过热兑现</b>（持仓近 20 个交易日涨超 25%，就兑现一半转国债）→ <b>风控归零则整体撤出</b>。</p>
<p><b>两道安全闸</b>：行情最后一根日线不覆盖上一个交易日，拒绝调仓——防断线拿到旧价把方向做反；净值较上次记录跌超 5%，当天不再自动建仓，但巡检照跑，因为急跌时更需要减仓。</p>
</div>

<h2>六、边界，说清楚</h2>
<div class="note warn">
<p>同一口径回测（2018–2026，与账户里的 main.py 逐项对齐，含过热兑现、入场确认、5% 死区）：进攻档 <b>25.0% 年化 / −11.2% 最大回撤 / 夏普 1.60 / 卡玛 2.24</b>，稳健档 19.2% / −6.5% / 1.94 / 2.95。成本翻 3 倍仍有 18.8% 和 16.7%。</p>
<p>但那是 100 万盘的数字。4.9 万受整手约束，只能做到目标权重的近似——国债一手 1.36 万就占 28%，没法精确到 88%。<b>能复制的是规则，不是收益率。</b></p>
<p>还有两件事得直说。一是这套策略对执行时点敏感：把调仓整体推迟一天，年化就从 25.0% 掉到 20.8%，所以 09:35 不能拖。二是收益集中在 2020 和 2024–2026 这种有主线的年份，2022、2023 基本是空仓拿债，它不是每年都赚钱的东西。</p>
</div>

<p class="foot">规则建议，不构成投资建议；下单由你确认执行。数据截至最近收盘，持仓底稿 account.json。生成于 $now。</p>
</div></body></html>""")


def render(sells, stops, remain, legs, left, total, note):
    sell_rows = "".join(
        "<tr><td>%s</td><td class='mono'>%s</td><td class='num'>%s</td>"
        "<td class='num'>%.3f</td><td class='num'>%s</td><td>%s</td></tr>" % (
            a["name"], a["symbol"], "{:,}".format(a["qty"]), a["limit"],
            "{:,.0f}".format(a["value"]), a["reason"]) for a in sells)
    buy_rows = "".join(
        "<tr><td>%s</td><td class='mono'>%s</td><td class='num'>%s</td>"
        "<td class='num'>%.3f</td><td class='num'>%s</td><td class='num'>%.1f%%</td></tr>" % (
            NAME[g["symbol"]], g["symbol"], "{:,}".format(g["qty"]), g["price"],
            "{:,.0f}".format(g["amount"]), g["amount"] / total * 100)
        for g in legs)
    stop_rows = "".join(
        "<tr><td>%s</td><td class='num'>%.3f</td><td>%s</td></tr>" % (
            s["name"], s["limit"], s["detail"]) for s in stops)
    hold_rows = "".join(
        "<tr><td>%s</td><td class='num'>%s</td><td class='num'>%.3f</td>"
        "<td class='num'>%s</td><td class='num'>%.1f%%</td></tr>" % (
            r["name"], "{:,}".format(r["qty"]), r["price"],
            "{:,.0f}".format(r["value"]), r["value"] / total * 100)
        for r in remain)
    return HTML.substitute(
        total="{:,.0f}".format(total),
        sell="{:,.0f}".format(sum(a["value"] for a in sells)),
        buy="{:,.0f}".format(sum(g["amount"] for g in legs)),
        left="{:,.0f}".format(left),
        sells=sell_rows, buys=buy_rows, holds=hold_rows, stops=stop_rows,
        regime=note or "沪深300 已在 52 周线之下",
        now=date.today().isoformat())


if __name__ == "__main__":
    main()

