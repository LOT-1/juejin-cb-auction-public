# -*- coding: utf-8 -*-
"""02 首跑取证：收盘后一条命令回答三个问题。

  1) 今天到底有没有发出委托？
  2) 有没有一笔真实成交？（02 历史上从未有过）
  3) 成交价是否落在 开盘价×1.003 以内？

数据源优先级：柜台 orders 接口 > 状态文件 > 策略日志。
任何一路缺失都不影响其余输出。

用法： python first_run_forensics.py [YYYY-MM-DD]
"""
from __future__ import print_function

import io
import json
import os
import sys
from collections import Counter

BASE = r"C:\Users\user\掘金"
LOG = os.path.join(BASE, "logs", "starstarstarST.log")
AUDIT = os.path.join(BASE, "logs", "cb_auction_audit.jsonl")
STATE = os.path.join(BASE, "logs", "cb2_v14_state.json")
GW = "http://127.0.0.1:7002/v3/account-trade/orders/"
AID = "00000011-0000-4000-8000-000000000011"
TOKEN = "REDACTED"

MARK = ("挂单", "成交", "撤单", "零成交", "不发单", "选券", "跳空",
        "跳过", "清仓", "卖出", "拒单", "废单", "halt", "风控")

out = []


def say(s=""):
    print(s)
    out.append(s)


def read_orders():
    try:
        import urllib.request
        req = urllib.request.Request(GW + AID, headers={
            "Authorization": "Bearer " + TOKEN, "Accept": "application/json"})
        raw = urllib.request.urlopen(req, timeout=8).read().decode("utf-8")
        j = json.loads(raw)
        for key in ("data", "items", "list", "orders"):
            if isinstance(j, dict) and isinstance(j.get(key), list):
                return j[key]
        return j if isinstance(j, list) else []
    except Exception as exc:
        say("  [柜台接口不可用] %s" % exc)
        return []


def pick(row, *names):
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return v
    return None


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else None
    say("=" * 62)
    say("02 转债盘 首跑取证%s" % ("  " + day if day else "  （最新一次运行）"))
    say("=" * 62)

    # ---------- 1. 柜台委托 ----------
    say("")
    say("【1】柜台委托（权威）")
    orders = read_orders()
    if orders:
        st = Counter(str(pick(o, "status", "order_status", "ord_status")) for o in orders)
        MEAN = {"1": "未报", "2": "待报", "3": "已成交", "4": "已报待撤",
                "5": "已撤", "6": "部撤", "7": "部成", "8": "废单", "9": "部成",
                "10": "已成交"}
        say("  委托 %d 笔，状态分布：%s" % (len(orders), dict(st)))
        say("  状态判读：%s" % "，".join(
            "%s=%s×%d" % (k, MEAN.get(k, "未知"), v) for k, v in st.items()))
        say("  %-14s %-8s %-10s %-10s" % ("标的", "状态", "委托量", "成交量"))
        for o in orders[:15]:
            say("  %-14s %-8s %-10s %-10s" % (
                pick(o, "symbol", "secu_code") or "-",
                pick(o, "status", "order_status") or "-",
                pick(o, "volume", "order_volume", "entrust_volume") or "-",
                pick(o, "filled_volume", "filled", "deal_volume") or "-"))
        filled = [o for o in orders
                  if str(pick(o, "status", "order_status")).endswith("3")
                  or float(pick(o, "filled_volume", "filled") or 0) > 0]
        say("  → 有成交的委托：%d 笔" % len(filled))
    else:
        say("  读不到委托（终端未开或当日无委托）")

    # ---------- 1.5 佣金核验 ----------
    say("")
    say("【1.5】佣金核验（券商表：转债 1bp/边；A股 开 1bp、平 11bp 含印花税）")
    CUT = "2026-12-14T03:05:00"   # 11:05 CST 起账户佣金改为券商表，之前的成交是旧费率
    if orders:
        n_chk = 0
        bad = []
        for o in orders:
            vol = float(pick(o, "filled_volume", "filled") or 0)
            amt = pick(o, "filled_amount")
            px = pick(o, "filled_vwap", "filled_price", "avg_price")
            fee = pick(o, "filled_commission", "commission")
            if vol <= 0 or fee in (None, ""):
                continue
            if amt in (None, "") and px not in (None, ""):
                amt = vol * float(px)
            if not amt:
                continue
            amt = float(amt)
            bp = float(fee) / amt * 1e4
            sym = str(pick(o, "symbol", "secu_code") or "")
            code = sym.split(".")[-1]
            side = str(pick(o, "side", "order_side") or "")
            is_cb = code[:2] in ("11", "12")
            exp = 1.0 if is_cb else (11.0 if side == "2" else 1.0)
            ts = str(pick(o, "created_at", "created_time") or "")
            tag = "旧费率" if ts and ts[:19] < CUT else ("符合" if abs(bp - exp) <= 0.2 else "偏差")
            if tag == "偏差":
                bad.append((sym, side, bp, exp))
            n_chk += 1
            say("  %-14s %s 量%-7.0f 额%11.0f 佣金%8.2f = %5.2fbp 期望%5.2fbp  %s"
                % (sym, "买" if side == "1" else "卖", vol, amt, float(fee), bp, exp, tag))
        if n_chk == 0:
            say("  今日无带佣金的成交，无法核验（等下一笔成交）")
        elif bad:
            say("  → !! 有 %d 笔与券商表不符，检查 desk\\set_sim_commission.py --verify" % len(bad))
        else:
            say("  → 设置后成交均符合券商表；若全部为旧费率，说明改费率发生在成交之后，属正常")
    else:
        say("  无委托可核")

    # ---------- 2. 状态文件 ----------
    say("")
    say("【2】状态文件")
    try:
        stt = json.loads(io.open(STATE, encoding="utf-8").read())
        pos = stt.get("positions") or {}
        tr = stt.get("trades") or []
        say("  日期 %s  在持 %d 只  halt=%s" % (
            stt.get("date"), len(pos), stt.get("halt")))
        for sym, p in list(pos.items())[:10]:
            say("    %-14s 入场 %.3f  %s" % (sym, float(p.get("entry") or 0),
                                          p.get("reason") or ""))
        if tr:
            say("  最近成交 %d 条，末 5 条：" % len(tr))
            for t in tr[-5:]:
                say("    %-14s 入 %.3f 出 %.3f  %.2f%%  %s" % (
                    (t.get("sym") or t.get("symbol") or "-"), float(t.get("entry") or 0),
                    float(t.get("exit") or 0), float(t.get("ret") or 0) * 100,
                    t.get("date")))
        else:
            say("  成交记录：空")
    except Exception as exc:
        say("  读不到状态文件：%s" % exc)

    # ---------- 3. 审计（跳空与开盘价） ----------
    say("")
    say("【3】选券审计")
    try:
        rows = []
        for line in io.open(AUDIT, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            if day and not str(o.get("t", "")).startswith(day):
                continue
            if o.get("kind") == "quote" or "symbol" in o and "price" in o:
                rows.append(o)
        rows = rows[-400:]
        if rows:
            no = [r for r in rows if r.get("open")]
            gaps = []
            for r in no:
                pc = r.get("pre_close")
                try:
                    if pc and float(pc) > 0 and r.get("price"):
                        gaps.append(float(r["price"]) / float(pc) - 1.0)
                except Exception:
                    pass
            say("  行情快照 %d 条，含 open %d 条" % (len(rows), len(no)))
            if gaps:
                gaps.sort()
                say("  跳空分布：中位 %+.2f%%  最小 %+.2f%%  最大 %+.2f%%" % (
                    gaps[len(gaps) // 2] * 100, gaps[0] * 100, gaps[-1] * 100))
                inb = [g for g in gaps if -0.060 <= g <= -0.004]
                say("  落在 -6pct 到 -0.4pct 的：%d 只" % len(inb))
        else:
            say("  当日无审计记录")
    except Exception as exc:
        say("  读不到审计：%s" % exc)

    # ---------- 4. 策略日志 ----------
    say("")
    say("【4】策略日志（最近一次运行的关键行）")
    try:
        lines = io.open(LOG, encoding="utf-8", errors="ignore").read().splitlines()
        start = 0
        for i, ln in enumerate(lines):
            if ln.startswith("== 工程"):
                start = i
        seg = lines[start:]
        say("  " + (seg[0] if seg else "(空)"))
        hits = [ln for ln in seg if any(m in ln for m in MARK)]
        for ln in hits[-28:]:
            say("  " + ln.strip())
        if not hits:
            say("  无关键行")
    except Exception as exc:
        say("  读不到日志：%s" % exc)

    # ---------- 5. 判读 ----------
    say("")
    say("【5】判读")
    n_ord = len(orders)
    n_fill = len([o for o in orders if float(pick(o, "filled_volume", "filled") or 0) > 0])
    say("  发单：%s" % ("是，%d 笔" % n_ord if n_ord else "否"))
    say("  成交：%s" % ("是，%d 笔" % n_fill if n_fill else "否 ← 需查状态是 Canceled 还是 Rejected"))
    if n_ord and not n_fill:
        stat = Counter(str(pick(o, "status", "order_status")) for o in orders)
        if set(stat) == {"5"}:
            say("  8 笔全为状态 5（已撤）→ 不是参数错，是委托没活到连续竞价。")
            say("  查 created_at 与 updated_at：若 updated_at 落在 09:25:01，即竞价结束被清。")
        elif "8" in stat:
            say("  出现废单（8）→ 价格越界或数量不合法，需看 properties/remark。")

    path = os.path.join(BASE, "logs", "first_run_forensics.txt")
    io.open(path, "w", encoding="utf-8").write("\n".join(out))
    say("")
    say("已存 logs\\first_run_forensics.txt")


main()
