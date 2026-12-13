# -*- coding: utf-8 -*-
"""每日作战单：把掘金的数据能力接到中信建投实盘账户上。
生成：持仓诊断、可执行买卖清单、ETF 轮动信号、风险线。
用法：pythonw desk.py            # 盘前/收盘后生成
      pythonw desk.py --close    # 尾盘再生成一次
"""
import argparse
import json
import math
import os
import sys
import time
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from market_data import fetch_daily, fetch_quotes

BASE = os.path.dirname(os.path.abspath(__file__))
ACCOUNT_PATH = os.path.join(BASE, "account.json")
OUT_JSON = os.path.join(BASE, "signals.json")
LATEST_HTML = os.path.join(BASE, "作战单_最新.html")
LOG_DIR = os.path.join(os.path.dirname(BASE), "logs")
LOG_PATH = os.path.join(LOG_DIR, "desk.log")


def log(msg):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass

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
DEFENSIVE = "SHSE.511260"
REGIME_WEEKS = 52      # 长期均线长度，与线上 main.py 一致
GRADED_BAND = 0.02     # 偏离 ±2% 铺满 0%~100% 权益，与线上 v9 一致
MAX_CORR = 0.80        # v11：第二只和第一只的周收益相关度上限


def _corr_series(sa, sb, weeks=60):
    """周收益相关，和 main.py、回测同一口径。"""
    if sa is None or sb is None:
        return 1.0
    wa = sa.resample("W-FRI").last().pct_change().iloc[-weeks:]
    wb = sb.resample("W-FRI").last().pct_change().iloc[-weeks:]
    z = pd.concat([wa, wb], axis=1).dropna()
    if len(z) < 20:
        return 1.0
    return float(z.iloc[:, 0].corr(z.iloc[:, 1]))


def load_account():
    with open(ACCOUNT_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def next_trade_day(now):
    d = now.date()
    if now.time() >= datetime.strptime("15:00", "%H:%M").time():
        d += timedelta(days=1)
    try:
        # 用掘金自己的日历：国庆、春节这种整周休市，"明天"不能是周三就完事
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from trading_calendar import is_trading_day
        for _ in range(30):
            if is_trading_day(d):
                return d
            d += timedelta(days=1)
    except Exception:
        pass
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def tick_round(value, symbol):
    if symbol.startswith("SHSE.11") or symbol.startswith("SZSE.12"):
        return round(value, 3)
    return round(value, 2)


def append_today(bars, quote, symbol):
    if quote is None or not quote.get("price"):
        return bars
    qdate = None
    try:
        qdate = datetime.strptime(quote["time"][:8], "%Y%m%d").date()
    except Exception:
        pass
    if qdate is None or bars.index[-1].date() >= qdate:
        return bars
    row = pd.DataFrame([{
        "open": quote["open"] or quote["price"],
        "close": quote["price"],
        "high": quote["high"] or quote["price"],
        "low": quote["low"] or quote["price"],
        "volume": quote.get("volume", 0),
    }], index=[pd.Timestamp(qdate)])
    return pd.concat([bars, row]).sort_index()


def enrich(symbol, quote, start):
    bars = fetch_daily(symbol, start=start)
    if bars is None or len(bars) < 30:
        return None
    bars = append_today(bars, quote, symbol)
    price = quote["price"] if quote and quote.get("price") else float(bars["close"].iloc[-1])
    close = bars["close"]
    return {
        "price": float(price),
        "bars": bars,
        "as_of": bars.index[-1].date(),
        "ma20": float(close.tail(20).mean()),
        "ma60": float(close.tail(60).mean()) if len(close) >= 60 else float("nan"),
        "low20": float(bars["low"].tail(20).min()),
        "high20": float(bars["high"].tail(20).max()),
        "atr": float((bars["high"] - bars["low"]).tail(14).mean()),
        "r20": float(price / close.iloc[-21] - 1) if len(close) >= 21 else 0.0,
        "r60": float(price / close.iloc[-61] - 1) if len(close) >= 61 else 0.0,
    }


def trend_text(info):
    if info["price"] > info["ma20"] > info["ma60"]:
        return "多头"
    if info["price"] < info["ma20"] < info["ma60"]:
        return "空头"
    return "震荡"


def build_orders(acct):
    total = float(acct["cash"])
    rows = []
    quotes_syms = [h["symbol"] for h in acct["holdings"]]
    quotes = fetch_quotes(quotes_syms + [s for s, _ in UNIVERSE])
    start = (date.today() - timedelta(days=420)).isoformat()

    for h in acct["holdings"]:
        info = enrich(h["symbol"], quotes.get(h["symbol"]), start)
        price = info["price"] if info else 0.0
        value = price * h["qty"]
        total += value
        rows.append({"h": h, "q": quotes.get(h["symbol"], {}), "i": info, "value": value})

    for r in rows:
        i = r["i"]
        h = r["h"]
        price = i["price"] if i else 0
        r["weight"] = r["value"] / total if total else 0
        r["pnl"] = (price - h["cost"]) * h["qty"]
        r["pnl_pct"] = price / h["cost"] - 1 if h["cost"] else 0
        if i:
            if h["kind"] == "stock":
                stop = min(price - 1.2 * i["atr"], i["low20"] - 0.2 * i["atr"])
            else:
                stop = min(price - 1.5 * i["atr"], i["low20"] - 0.2 * i["atr"])
            stop = max(stop, price * 0.88)
            r["stop"] = tick_round(stop, h["symbol"]) if stop > 0 else tick_round(price * 0.95, h["symbol"])
        else:
            r["stop"] = 0

    rules = acct["rules"]
    actions = []
    cash_after = float(acct["cash"])

    for r in rows:
        h, i = r["h"], r["i"]
        if not i:
            continue
        kind = h["kind"]
        cap = rules["max_stock_weight"] if kind == "stock" else rules["max_cb_weight"]
        price = i["price"]
        if r["weight"] > cap * 1.03:
            target_val = cap * total
            excess = r["value"] - target_val
            if kind == "stock":
                qty = int(math.ceil(excess / price / 100) * 100)
            else:
                qty = int(math.ceil(excess / price / 10) * 10)
            if qty > 0:
                limit = tick_round(price * 0.997, h["symbol"])
                cash_after += qty * limit
                actions.append({
                    "type": "sell", "symbol": h["symbol"], "name": h["name"], "qty": qty,
                    "limit": limit, "value": round(qty * limit, 2),
                    "reason": "单票占比 %.1f%%，超过 %.0f%% 上限" % (r["weight"] * 100, cap * 100),
                    "detail": "减完后占比约 %.1f%%" % (cap * 100),
                    "tag": "降集中度",
                })
        elif kind == "stock" and r["value"] < total * 0.012 and h["qty"] <= 200:
            limit = tick_round(price * 0.995, h["symbol"])
            cash_after += h["qty"] * limit
            actions.append({
                "type": "sell", "symbol": h["symbol"], "name": h["name"], "qty": h["qty"],
                "limit": limit, "value": round(h["qty"] * limit, 2),
                "reason": "零头仓位，只占 %.1f%%，清理掉减少干扰" % (r["weight"] * 100),
                "detail": "清仓", "tag": "清零头",
            })

    # ETF 信号
    signals = []
    for sym, name in UNIVERSE:
        q = quotes.get(sym)
        info = enrich(sym, q, start)
        if not info:
            continue
        score = 0.4 * info["r20"] + 0.6 * info["r60"]
        signals.append({"symbol": sym, "name": name, "price": info["price"],
                        "r20": info["r20"], "r60": info["r60"], "score": score,
                        "close": info["bars"]["close"],
                        "ma60": info["ma60"], "ok": info["price"] > info["ma60"] and info["r60"] > 0})
    # 大盘风控：与线上 v9 同一套算法——偏离 52 周线多少，就给多少权益仓位。
    # 这里原来写的是 resample("W")（周日记账），线上用 W-FRI，两者会差一周；
    # 长度门槛也写的 40，实际要 53 根才够算 52 周线。
    hs = enrich("SHSE.510300", quotes.get("SHSE.510300"), start)
    exposure = 1.0
    risk_off = False
    regime_note = ""
    if hs is not None:
        wk = hs["bars"]["close"].resample("W-FRI").last().dropna()
        if len(wk) >= REGIME_WEEKS + 1:
            ma52 = wk.rolling(REGIME_WEEKS).mean()
            dev = float(wk.iloc[-1] / ma52.iloc[-1] - 1)
            exposure = min(1.0, max(0.0, (dev + GRADED_BAND) / (2.0 * GRADED_BAND)))
            risk_off = exposure <= 1e-6
            regime_note = "沪深300 收 %.3f，52 周线 %.3f，偏离 %+.2f%%，权益仓位 %.0f%%" % (
                wk.iloc[-1], ma52.iloc[-1], dev * 100, exposure * 100)

    ranked = sorted([s for s in signals if s["ok"]], key=lambda x: x["score"], reverse=True)

    if risk_off:
        picks = [s for s in signals if s["symbol"] == DEFENSIVE]
    else:
        # v11：先拿最强的，第二只必须和第一只不同源。同涨同跌的两兄弟
        # 各占一半仓位，等于把一份风险买了两遍。
        picks = []
        for s in ranked:
            if len(picks) >= 2:
                break
            if all(_corr_series(p.get("close"), s.get("close")) <= MAX_CORR for p in picks):
                picks.append(s)
        skipped = [s for s in ranked if s not in picks][:2]
        if skipped and picks:
            regime_note += "；分散闸门跳过 " + "、".join(
                "%s(与%s相关%.2f)" % (s["name"], picks[0]["name"],
                                     _corr_series(picks[0].get("close"), s.get("close")))
                for s in skipped)
        if len(picks) < 2:
            for s in signals:
                if s["symbol"] == DEFENSIVE and s["ok"] and s not in picks:
                    picks.append(s)
                    break
    budget = max(0.0, min(total * rules["max_etf_weight"], cash_after - total * rules["min_cash"]))
    budget *= exposure
    effective = [p for p in picks if p["price"] * 100 <= budget] if budget > 0 else []
    max_single = total * rules.get("max_etf_single", 0.15)
    for p in picks:
        p["exec_qty"] = 0
        p["exec_value"] = 0.0
    if effective:
        per = budget / len(effective)
        for p in effective:
            allowance = min(per, max_single)
            qty = int(math.floor(allowance / p["price"] / 100) * 100)
            p["exec_qty"] = qty
            if qty <= 0:
                continue
            limit = tick_round(p["price"] * 1.003, p["symbol"])
            p["exec_value"] = round(qty * limit, 2)
            actions.append({
                "type": "buy", "symbol": p["symbol"], "name": p["name"], "qty": qty,
                "limit": limit, "value": p["exec_value"],
                "reason": "20日动量 %+.1f%%，60日动量 %+.1f%%，综合分 %.3f，站上60日线"
                          % (p["r20"] * 100, p["r60"] * 100, p["score"]),
                "detail": "占组合约 %.1f%%" % (qty * limit / total * 100),
                "tag": "ETF轮动",
            })

    # 策略在防守档是全仓十年国债，这个账户能不能跟上，取决于一手买不买得起。
    # 4.9 万的账户里一手 511260 就是 27% 仓位，很容易一头撞上现金下限，
    # 于是策略满仓国债、作战单却只能空着——这不是策略错，是账户太小装不下，
    # 得把这句实话写在页面上，否则看着像两边跑了两套逻辑。
    bond = {}
    dpick = next((s for s in signals if s["symbol"] == DEFENSIVE), None)
    if dpick:
        lot_cost = dpick["price"] * 100
        affordable = (cash_after - lot_cost) >= total * rules["min_cash"] and lot_cost <= total * rules["max_etf_weight"]
        bond = {"symbol": DEFENSIVE, "name": dpick["name"], "price": round(dpick["price"], 3),
                "lot_cost": round(lot_cost, 2), "lot_pct": round(lot_cost / total * 100, 1),
                "affordable": bool(affordable)}

    # 条件单（止损）
    sold = {a["symbol"] for a in actions if a["type"] == "sell"}
    for r in rows:
        h, i = r["h"], r["i"]
        if not i or h["symbol"] in sold:
            continue
        if r["weight"] <= (rules["max_stock_weight"] if h["kind"] == "stock" else rules["max_cb_weight"]) * 1.03:
            actions.append({
                "type": "stop", "symbol": h["symbol"], "name": h["name"], "qty": h["qty"],
                "limit": r["stop"], "value": round(h["qty"] * r["stop"], 2),
                "reason": "止损线 %.3f（现价下方 1.2 倍 ATR，并用 20 日低点保护）" % r["stop"],
                "detail": "条件单：跌破即卖，不手工扛",
                "tag": "保护",
            })

    return {
        "total": round(total, 2),
        "cash_before": round(float(acct["cash"]), 2),
        "cash_after": round(cash_after, 2),
        "rows": rows,
        "actions": actions,
        "signals": ranked[:6],
        "picks": picks,
        "budget": round(budget, 2),
        "as_of": rows[0]["i"]["as_of"].isoformat() if rows and rows[0]["i"] else date.today().isoformat(),
        "top_weight": max([r["weight"] for r in rows] or [0]),
        "top_name": max(rows, key=lambda r: r["weight"])["h"]["name"] if rows else "",
        "cost_total": sum(r["h"]["qty"] * r["h"]["cost"] for r in rows),
        "pnl_total": sum(r["pnl"] for r in rows),
        "risk_off": risk_off,
        "regime_note": regime_note,
        "bond": bond,
    }


def fmt_money(v):
    return "{:,.0f}".format(v)


def build_html(data, acct, plan_date, now, session):
    total = data["total"]
    rows_html = ""
    for r in data["rows"]:
        h, i = r["h"], r["i"]
        if not i:
            continue
        cls = "up" if r["pnl"] >= 0 else "down"
        act = ""
        for a in data["actions"]:
            if a["symbol"] == h["symbol"] and a["type"] in ("sell", "stop"):
                act = a["tag"] + " " + ("%d" % a["qty"]) + ("股" if h["kind"] == "stock" else "张")
                break
        rows_html += (
            "<tr><td><b>%s</b><div class='code'>%s</div></td>"
            "<td class='num'>%s</td><td class='num'>%.3f</td><td class='num'>%.3f</td>"
            "<td class='num %s'>%+.0f<div class='sub2'>%+.1f%%</div></td>"
            "<td class='num'>%.1f%%</td><td>%s</td>"
            "<td class='num'>%.3f</td><td>%s</td></tr>"
            % (h["name"], h["symbol"].split(".")[1], ("%d" % h["qty"]) + ("股" if h["kind"] == "stock" else "张"),
               h["cost"], i["price"], cls, r["pnl"], r["pnl_pct"] * 100, r["weight"] * 100,
               trend_text(i), r["stop"], act or "—")
        )

    actions_html = ""
    num = 0
    order = [a for a in data["actions"] if a["type"] == "sell"] + \
            [a for a in data["actions"] if a["type"] == "buy"] + \
            [a for a in data["actions"] if a["type"] == "stop"]
    for a in order:
        num += 1
        side = {"sell": "卖出", "buy": "买入", "stop": "条件单"}[a["type"]]
        cls = "sell" if a["type"] == "sell" else ("buy" if a["type"] == "buy" else "stop")
        unit = "股" if not a["symbol"].startswith(("SHSE.11", "SZSE.12")) else "张"
        actions_html += (
            "<div class='act %s'><div class='no'>%02d</div><div class='bt'>"
            "<div class='at'><span class='tag %s'>%s</span>%s <b>%s</b> %d%s</div>"
            "<div class='am'>限价 %.3f · 金额约 %s 元 · %s</div>"
            "<div class='ar'>%s</div></div></div>"
            % (cls, num, cls, side, a["name"], a["symbol"].split(".")[1], a["qty"], unit,
               a["limit"], fmt_money(a["value"]), a["detail"], a["reason"])
        )

    picks_html = ""
    for p in data["picks"]:
        if p.get("exec_qty"):
            exe = "买入 %d 份 / 约 %s 元" % (p["exec_qty"], fmt_money(p["exec_value"]))
        else:
            exe = "跳过"
        picks_html += ("<tr><td><b>%s</b><div class='code'>%s</div></td><td class='num'>%.3f</td>"
                       "<td class='num'>%+.1f%%</td><td class='num'>%+.1f%%</td><td class='num'>%.3f</td>"
                       "<td class='num'>%s</td></tr>"
                       % (p["name"], p["symbol"].split(".")[1], p["price"], p["r20"] * 100,
                          p["r60"] * 100, p["score"], exe))

    cash_pct = data["cash_before"] / total * 100 if total else 0
    pos = 1 - cash_pct / 100
    pos_txt = "%.1f%%" % (math.floor(pos * 1000) / 10)
    pnl_pct = data["pnl_total"] / data["cost_total"] * 100 if data["cost_total"] else 0
    bond_info = data.get("bond") or {}
    if data["risk_off"]:
        if bond_info and not bond_info.get("affordable", True):
            tail_line = ("大盘风控未解除，权益 ETF 暂停；%s 一手就要 %.1f%% 仓位、"
                         "会击穿现金下限，只能空着。" % (bond_info["symbol"].split(".")[1],
                                                     bond_info["lot_pct"]))
        else:
            tail_line = "大盘风控未解除（%s），权益 ETF 暂停买入。" % data["regime_note"]
    else:
        tail_line = "新钱只买信号最强的 ETF，不补亏损股。"
    one_line = ("%s 仓位，%.1f%% 押在 %s 上，账户没有腾挪空间。明天先卖 %s，把单票降到 30%% 以内、现金拉回 15%% 以上；%s"
                % (pos_txt, data["top_weight"] * 100, data["top_name"],
                   "、".join([a["name"] for a in data["actions"] if a["type"] == "sell"][:2]) or "超配部分",
                   tail_line))
    alert = ""
    if data["risk_off"]:
        b = data.get("bond") or {}
        if b and not b.get("affordable", True):
            tail = ("策略这一档是全仓十年国债，但一手（%s）就要 %.0f 元、占 %.1f%%，"
                    "买下去会击穿 %.0f%% 现金下限，所以今天只能空着——不是不跟，是这个账户装不下。"
                    % (b["symbol"].split(".")[1], b["lot_cost"], b["lot_pct"],
                       acct["rules"]["min_cash"] * 100))
        elif b:
            tail = ("要跟这一档，就买一手（%s，%.0f 元，占 %.1f%%），剩下的留现金；"
                    "等指数收回 52 周线再换回权益。"
                    % (b["symbol"].split(".")[1], b["lot_cost"], b["lot_pct"]))
        else:
            tail = "卖出的钱先当现金；等指数收回 52 周线再恢复轮动。"
        alert = ("<div class='alert'><b>大盘风控触发</b>　%s，沪深300 在 52 周线下方。"
                 "权益 ETF 今天不买，%s</div>" % (data["regime_note"], tail))
    stamp = now.strftime("%Y-%m-%d %H:%M")
    session_txt = "盘前计划" if session == "open" else "尾盘复核"

    html = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>作战单 __DATE__</title>
<style>
:root{--bg:#0b0f16;--card:#141a24;--line:#222c3c;--txt:#dbe2ee;--mut:#7c889d;--gold:#e6b45a;--red:#e05d5d;--green:#3ba76a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:900px;margin:0 auto;padding:34px 20px 56px}
.top{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:1px solid var(--line);padding-bottom:18px;margin-bottom:22px}
.eyebrow{color:var(--gold);font-size:12px;letter-spacing:2px}
h1{font-size:30px;margin:6px 0 0;font-weight:600}
.stamp{color:var(--mut);font-size:12px;text-align:right}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:18px 0 20px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.kpi .k{color:var(--mut);font-size:12px}.kpi .v{font-size:20px;font-weight:600;margin-top:2px}
.lead{background:linear-gradient(135deg,#1a2130,#141a24);border:1px solid #2d3a4f;border-left:3px solid var(--gold);border-radius:10px;padding:16px 18px;margin:16px 0 10px;font-size:14px}
.alert{background:#2a1f1f;border:1px solid #4a2f2f;border-left:3px solid var(--red);border-radius:10px;padding:12px 16px;margin:0 0 22px;font-size:13px;color:#d8b6b6}
h2{font-size:14px;color:#a7b3c7;letter-spacing:1px;margin:28px 0 12px;font-weight:600}
.act{display:flex;gap:14px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
.act.sell{border-left:3px solid var(--red)}.act.buy{border-left:3px solid var(--gold)}.act.stop{border-left:3px solid #4f6b91}
.no{color:#4a566b;font-size:18px;font-weight:700;min-width:26px}
.at{font-size:14px;margin-bottom:4px}.tag{display:inline-block;font-size:11px;padding:1px 6px;border-radius:4px;margin-right:6px;background:#26313f;color:#a9b7cc}
.tag.sell{background:#3a2226;color:#e79a9a}.tag.buy{background:#3a3321;color:var(--gold)}.tag.stop{background:#202b3a;color:#9db6d4}
.am{color:var(--mut);font-size:12px}.ar{color:#93a0b5;font-size:12px;margin-top:3px}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{padding:8px 6px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:500}
.num{text-align:right;font-variant-numeric:tabular-nums}
.code{color:#56637a;font-size:10px}
.sub2{font-size:10px;color:var(--mut)}
.up{color:var(--red)}.down{color:var(--green)}
.note{color:var(--mut);font-size:12px;margin-top:10px}
ul{margin:6px 0 0 18px;padding:0}li{margin:5px 0;font-size:13px;color:#b7c2d3}
.foot{color:#5b677a;font-size:11px;margin-top:28px;border-top:1px solid var(--line);padding-top:14px}
</style></head><body><div class="wrap">
<div class="top"><div><div class="eyebrow">掘金决策台 · 中信建投 **6468</div><h1>作战单 · __DATE__</h1></div>
<div class="stamp">__SESSION__<br>生成 __STAMP__<br>数据截至 __ASOF__ 收盘</div></div>

<div class="grid">
<div class="kpi"><div class="k">总资产</div><div class="v">__TOTAL__</div></div>
<div class="kpi"><div class="k">可用现金</div><div class="v">__CASH__</div></div>
<div class="kpi"><div class="k">仓位</div><div class="v">__POS__</div></div>
<div class="kpi"><div class="k">浮亏</div><div class="v down">__PNL__</div></div>
</div>

<div class="lead">__ONELINE__</div>
__ALERT__

<h2>今日动作 · 按顺序执行</h2>
__ACTIONS__

<h2>持仓诊断</h2>
<table><tr><th>标的</th><th class="num">数量</th><th class="num">成本</th><th class="num">现价</th><th class="num">盈亏</th><th class="num">占比</th><th>趋势</th><th class="num">止损线</th><th>动作</th></tr>
__ROWS__</table>
<div class="note">止损线取“现价减 1.2 倍 ATR”与“20 日低点减 0.2 倍 ATR”中较低者，并用 12% 硬底兜住；只作为条件单参考，不追跌杀跌。</div>

<h2>ETF 轮动候选</h2>
<table><tr><th>标的</th><th class="num">现价</th><th class="num">20日</th><th class="num">60日</th><th class="num">综合分</th><th class="num">执行</th></tr>
__PICKS__</table>
<div class="note">只买同时满足“站上 60 日线 + 60 日动量为正”的标的；没有合格标的就持现金或十年国债 ETF，不强行凑数。</div>

<h2>执行纪律</h2>
<ul>
<li>先卖后买：上面的卖出成交了，才执行买入；没成交就不买。</li>
<li>只做清单里的单，不临时加戏；亏损股一律不补仓。</li>
<li>ETF 单笔不超过总资产 15%，单票不超过 30%，现金不低于 15%。</li>
<li>止损用券商条件单挂好，跌破自动走，不手工扛。</li>
<li>成交后把“代码 + 成交价 + 数量”发我，我更新底稿，下一张单才不会重复。</li>
</ul>

<div class="foot">规则建议，不构成投资建议；实盘下单由你确认执行。持仓底稿：account.json（当前按 __ASOF__ 收盘录入）。</div>
</div></body></html>"""

    repl = {
        "__DATE__": plan_date,
        "__SESSION__": session_txt,
        "__STAMP__": stamp,
        "__ASOF__": data["as_of"],
        "__TOTAL__": fmt_money(total),
        "__CASH__": "%.2f" % data["cash_before"],
        "__POS__": pos_txt,
        "__PNL__": "%+.0f（%+.1f%%）" % (data["pnl_total"], pnl_pct),
        "__ONELINE__": one_line,
        "__ALERT__": alert,
        "__ACTIONS__": actions_html or "<div class='note'>今日无动作，持有观察。</div>",
        "__ROWS__": rows_html,
        "__PICKS__": picks_html or "<tr><td colspan='6' class='note'>当前无合格 ETF，持现金。</td></tr>",
    }
    for k, v in repl.items():
        html = html.replace(k, v)
    return html


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--close", action="store_true")
    args = parser.parse_args()

    now = datetime.now()
    log("start session=%s" % ("close" if args.close else "open"))
    acct = load_account()
    data = build_orders(acct)
    plan_date = next_trade_day(now).isoformat()
    session = "close" if args.close else "open"
    html = build_html(data, acct, plan_date, now, session)

    out_path = os.path.join(BASE, "作战单_%s.html" % plan_date)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    with open(LATEST_HTML, "w", encoding="utf-8") as f:
        f.write(html)

    payload = {
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "plan_date": plan_date,
        "session": session,
        "total": data["total"],
        "cash": data["cash_before"],
        "actions": data["actions"],
        "picks": [{"symbol": p["symbol"], "name": p["name"], "score": round(p["score"], 4)} for p in data["picks"]],
        "top_weight": round(data["top_weight"], 4),
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    summary = "总资产 %.2f 现金 %.2f 仓位 %.1f%% 浮亏 %.0f" % (
        data["total"], data["cash_before"], (1 - data["cash_before"] / data["total"]) * 100, data["pnl_total"])
    print(summary)
    log(summary)
    for a in data["actions"]:
        line = "%s %s %s %d @ %.3f (%s)" % (a["type"], a["name"], a["symbol"], a["qty"], a["limit"], a["tag"])
        print(line)
        log(line)
    log("PLAN %s OUT %s" % (plan_date, out_path))
    print("PLAN", plan_date, "OUT", out_path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        log("ERROR\n" + traceback.format_exc())
        raise
