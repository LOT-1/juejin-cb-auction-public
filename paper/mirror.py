# coding=utf-8
"""实盘镜像盘：把 ****6468 的真实持仓原样搬进引擎，两条线并排走。

  实线｜原样不动：股数、张数、成本一概不改，只按真实收盘价盯市。
  虚线｜策略接管：同一笔钱、同一天起步，按 **ST 的 v5 规则跑。

两条线起点相同，之后每一天的差距就是"割，还是不割"的现价。

持仓不写死在这里，读 desk/account.json——那是实盘唯一的事实来源。
用户哪天真的调了仓，改那个文件，这只镜像盘第二天自己跟着变。

起点取五只标的都有收盘价的第一个交易日：国科转债 2026-10-19 才上市，
所以回填只能从那天开始。这不是挑数据，是账面上真有这张券的最早一天。
"""
import io
import json
import os
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.join(os.path.dirname(BASE), "desk")
DATA = os.path.join(DESK, "data")
sys.path.insert(0, DESK)
sys.path.insert(0, BASE)

ACCOUNT_FILE = os.path.join(DESK, "account.json")

# 兜底：account.json 读不到时用这份快照（2026-12-04 收盘）
FALLBACK = [
    {"symbol": "SHSE.688469", "name": "芯联集成", "qty": 4841, "cost": 8.171},
    {"symbol": "SHSE.603293", "name": "埃泰克", "qty": 500, "cost": 33.490},
    {"symbol": "SHSE.118070", "name": "南芯转债", "qty": 10, "cost": 100.000},
    {"symbol": "SZSE.123286", "name": "国科转债", "qty": 10, "cost": 100.000},
    {"symbol": "SHSE.601238", "name": "广汽集团", "qty": 100, "cost": 5.240},
]
FALLBACK_CASH = 6.72

_CACHE = {}


def holdings():
    """读实盘快照，返回 (持仓列表, 现金, 快照日期)。"""
    if os.path.exists(ACCOUNT_FILE):
        try:
            with io.open(ACCOUNT_FILE, "r", encoding="utf-8") as f:
                snap = json.load(f)
            holds = [h for h in snap.get("holdings", []) if h.get("qty")]
            if holds:
                return holds, float(snap.get("cash", 0.0)), snap.get("as_of", "")
        except Exception:
            pass
    return ([dict(h) for h in FALLBACK], FALLBACK_CASH, "")


def refresh():
    """把持仓标的的日线补到最新。掘金连不上就沿用缓存，绝不阻断台账。"""
    for h in holdings()[0]:
        try:
            from market_data import fetch_daily
            fetch_daily(h["symbol"], start="2019-01-01")
        except Exception:
            pass
    _CACHE.clear()


def _read(sym):
    f = os.path.join(DATA, sym.replace(".", "_") + ".csv")
    df = pd.read_csv(f)
    col = "eob" if "eob" in df.columns else "date"
    df[col] = pd.to_datetime(df[col])
    s = df.set_index(col)["close"].astype(float)
    return s[~s.index.duplicated(keep="last")].sort_index()


def prices():
    """持仓标的的收盘价，取交集——最严格的共同窗口，不做任何插补。"""
    if "px" not in _CACHE:
        _CACHE["px"] = pd.DataFrame(
            {h["symbol"]: _read(h["symbol"]) for h in holdings()[0]}
        ).dropna(how="any")
    return _CACHE["px"]


def hold_curve():
    px, (holds, cash, _) = prices(), holdings()
    return sum(px[h["symbol"]] * h["qty"] for h in holds) + cash


def _v5_ret():
    if "ret" in _CACHE:
        return _CACHE["ret"]
    from backtest_v3 import load_panel
    from backtest_v10 import run2
    from backtest_v37 import account
    from strategy_v51 import UNIVERSE, RISK, BOND, GOLD, BENCH, sat_params
    from core import gated_core
    panel = load_panel(list(UNIVERSE) + [RISK, BOND, GOLD, BENCH])
    core = gated_core(panel)
    r = run2(panel, list(UNIVERSE), **sat_params("01进攻"))
    _CACHE["ret"] = account(core, r["_ret"], 0.20)   # CORE_W=0.20，01 进攻盘口径
    return _CACHE["ret"]


def curves():
    """两条净值线：原样不动 / 策略接管。后者同起点、同本金。

    起点净值取当天的真实市值，当天那根收益已经含在里面，不再重复计算——
    从次日起才叠加策略收益，两条线才在同一点收口。
    """
    hold = hold_curve()
    ret = _v5_ret().reindex(hold.index).fillna(0.0)
    base = float(hold.iloc[0])
    nav, cur = [], base
    for i, r in enumerate(ret.values):
        if i > 0:
            cur *= (1 + float(r))
        nav.append(cur)
    return hold, pd.Series(nav, index=hold.index)


def legs():
    """当前每只的市值与盈亏，用来核对与券商 App 是否一致。"""
    px = prices()
    last, (holds, cash, _) = px.iloc[-1], holdings()
    rows = []
    for h in holds:
        price = float(last[h["symbol"]])
        cost = float(h["cost"])
        rows.append({"name": h["name"], "sym": h["symbol"], "qty": int(h["qty"]),
                     "cost": cost, "price": price, "mv": h["qty"] * price,
                     "ret": price / cost - 1 if cost else 0.0,
                     "pnl": (price - cost) * h["qty"]})
    return rows


if __name__ == "__main__":
    refresh()
    hold, v5 = curves()
    print("区间 %s ~ %s，%d 个交易日" % (
        hold.index[0].date(), hold.index[-1].date(), len(hold)))
    print("原样不动  起点 %10.2f → 最新 %10.2f  %+7.2f%%" % (
        hold.iloc[0], hold.iloc[-1], (hold.iloc[-1] / hold.iloc[0] - 1) * 100))
    print("策略接管  起点 %10.2f → 最新 %10.2f  %+7.2f%%" % (
        v5.iloc[0], v5.iloc[-1], (v5.iloc[-1] / v5.iloc[0] - 1) * 100))
    print("差额 %+.2f 元" % (v5.iloc[-1] - hold.iloc[-1]))
    for r in legs():
        print("  %-6s %6d 成本 %8.3f 现价 %8.3f 市值 %10.2f 盈亏 %+9.2f (%+.2f%%)" % (
            r["name"], r["qty"], r["cost"], r["price"], r["mv"], r["pnl"],
            r["ret"] * 100))
