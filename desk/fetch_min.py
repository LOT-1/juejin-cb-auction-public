# -*- coding: utf-8 -*-
"""拉 60 秒线（掘金只授权最近 180 个自然日，即 2026-06-09 起）。"""
import os
import sys
import time
from datetime import date

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "data_min")
os.makedirs(OUT, exist_ok=True)
TOKEN = "REDACTED_EMGM_TOKEN"

sys.path.insert(0, BASE)
import strategy_v51 as S

SYMS = list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD]


def main():
    import gm.api as g
    g.set_token(TOKEN)
    for sym in SYMS:
        path = os.path.join(OUT, sym.replace(".", "_") + ".csv")
        if os.path.exists(path) and os.path.getsize(path) > 5000:
            print("skip", sym)
            continue
        ok = False
        for attempt in range(3):
            try:
                df = g.history(sym, frequency="60s", start_time="2026-06-09",
                               end_time="2026-12-05", adjust=g.ADJUST_PREV, df=True)
                if df is None or len(df) == 0:
                    print("empty", sym)
                    break
                df = df[["eob", "open", "high", "low", "close", "volume", "amount"]].copy()
                df["eob"] = pd.to_datetime(df["eob"]).dt.tz_localize(None)
                for c in ["open", "high", "low", "close", "volume", "amount"]:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
                df = df.sort_values("eob")
                df.to_csv(path, index=False)
                print("ok", sym, len(df), df["eob"].min(), df["eob"].max())
                ok = True
                break
            except Exception as e:
                print("ERR", sym, attempt, type(e).__name__, str(e)[:160])
                time.sleep(3)
        if not ok:
            print("FAIL", sym)


if __name__ == "__main__":
    main()
