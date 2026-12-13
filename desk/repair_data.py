# -*- coding: utf-8 -*-
"""按掘金口径整体重建日线缓存。

腾讯接口的复权因子和掘金不同，混写进同一个 CSV 会在拼接处产生跳变，
回测曲线就不可信了。这里不合并、不追加，每个标的整份覆盖。
"""
import os
import sys
from datetime import date, timedelta

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backtest_v2 import POOL, BONDS, DEFENSIVE

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "data")
TOKEN = "REDACTED_EMGM_TOKEN"


def main():
    import gm.api as g
    g.set_token(TOKEN)
    symbols = [s for s, _ in POOL + BONDS]
    ok, fail = 0, []
    for sym in symbols:
        try:
            df = g.history(sym, frequency="1d", start_time="2018-01-01",
                           end_time=(date.today() + timedelta(days=1)).isoformat(),
                           adjust=g.ADJUST_PREV, df=True)
            if df is None or len(df) < 150:
                fail.append((sym, "empty"))
                continue
            df = df[["eob", "open", "close", "high", "low", "volume"]].copy()
            df["eob"] = pd.to_datetime(df["eob"]).dt.tz_localize(None).dt.normalize()
            df = df.set_index("eob").sort_index()
            for c in ["open", "close", "high", "low", "volume"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            df.to_csv(os.path.join(CACHE, sym.replace(".", "_") + ".csv"))
            ok += 1
        except Exception as exc:
            fail.append((sym, str(exc)[:60]))
    print("重建完成 {} 个，失败 {}".format(ok, len(fail)))
    for f in fail:
        print("  ", f)

    # 拼接处不该有跳变：逐日涨跌幅超过 12% 的（ETF 不可能），列出来核对
    bad = []
    for sym in symbols:
        p = os.path.join(CACHE, sym.replace(".", "_") + ".csv")
        if not os.path.exists(p):
            continue
        s = pd.read_csv(p, parse_dates=["eob"]).set_index("eob")["close"]
        r = s.pct_change().dropna()
        jumps = r[abs(r) > 0.12]
        if len(jumps):
            bad.append((sym, len(jumps), str(jumps.index[0].date())))
    print("异常跳变:", bad if bad else "无")


if __name__ == "__main__":
    main()
