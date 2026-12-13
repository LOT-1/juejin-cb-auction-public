# -*- coding: utf-8 -*-
"""ETF 轮动信号试算：不交易，只验证数据可取、规则算得对。"""
import sys

import numpy as np
import pandas as pd
import gm.api as g

TOKEN = "REDACTED_EMGM_TOKEN"
UNIVERSE = [
    ("SHSE.510300", "沪深300"), ("SHSE.510500", "中证500"), ("SZSE.159915", "创业板"),
    ("SHSE.588000", "科创50"), ("SHSE.512100", "中证1000"), ("SHSE.518880", "黄金"),
    ("SHSE.513100", "纳指"), ("SHSE.511260", "十年国债"), ("SHSE.512880", "证券"),
    ("SHSE.512480", "半导体"), ("SHSE.515030", "新能源车"), ("SHSE.510880", "红利"),
    ("SHSE.513050", "中概互联"), ("SZSE.159920", "恒生"), ("SHSE.512690", "酒"),
    ("SHSE.512010", "医药"),
]
DEFENSIVE = "SHSE.511260"


def closes(sym, count=320):
    df = g.history_n(symbol=sym, frequency="1d", count=count, fields="close,eob",
                     adjust=g.ADJUST_PREV, fill_missing="Last", df=True)
    if df is None or len(df) < 70:
        return None
    return df["close"].values.astype(float), pd.to_datetime(df["eob"])


def main():
    g.set_token(TOKEN)
    print("%-12s %-8s %8s %8s %8s %6s" % ("代码", "名称", "现价", "20日", "60日", "合格"))
    rows = []
    for sym, name in UNIVERSE:
        data = closes(sym)
        if data is None:
            print("%-12s %-8s 数据不足" % (sym, name))
            continue
        c, _ = data
        r20 = c[-1] / c[-21] - 1
        r60 = c[-1] / c[-61] - 1
        ma60 = c[-60:].mean()
        score = 0.4 * r20 + 0.6 * r60
        ok = (c[-1] > ma60) and (r60 > 0)
        rows.append((sym, name, c[-1], r20, r60, score, ok))
        print("%-12s %-8s %8.3f %+7.2f%% %+7.2f%% %6s" % (
            sym, name, c[-1], r20 * 100, r60 * 100, "是" if ok else ""))

    # 大盘风控
    c, eob = closes("SHSE.510300", 320)
    wk = pd.Series(c, index=eob).resample("W-FRI").last().dropna()
    ma52 = wk.rolling(52).mean()
    risk_off = bool(wk.iloc[-1] < ma52.iloc[-1]) if len(wk) >= 52 else False
    print("\n沪深300 周线 %.3f  52周线 %.3f  风控=%s" % (wk.iloc[-1], ma52.iloc[-1], "停手" if risk_off else "正常"))

    target = []
    if risk_off:
        target = [DEFENSIVE]
    else:
        cand = sorted([r for r in rows if r[6]], key=lambda x: x[5], reverse=True)
        target = [r[0] for r in cand[:2]]
        if len(target) < 2 and DEFENSIVE not in target:
            target.append(DEFENSIVE)
    print("目标持仓:", target)
    print("权重:", {s: round(1.0 / max(len(target), 1), 3) for s in target})


if __name__ == "__main__":
    main()
