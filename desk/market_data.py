# -*- coding: utf-8 -*-
"""轻量行情层：腾讯实时报价 + 日K（前复权），本地缓存，避免反复请求。"""
import json
import os
import time
import urllib.request
from datetime import date, datetime, timedelta

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE, "data")
os.makedirs(CACHE_DIR, exist_ok=True)
GM_TOKEN = "REDACTED_EMGM_TOKEN"


def to_tx(symbol):
    return ("sh" if symbol.upper().startswith("SHSE.") else "sz") + symbol.split(".")[1]


def _get(url, timeout=12, encoding="utf-8"):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode(encoding, "ignore")


def fetch_quotes(symbols):
    """批量取最新报价。返回 {gm_symbol: dict}"""
    codes = ",".join(to_tx(s) for s in symbols)
    text = _get("https://qt.gtimg.cn/q=" + codes, encoding="gb18030")
    out = {}
    for line in text.strip().split(";"):
        if '="' not in line:
            continue
        key, val = line.split('="', 1)
        code = key.split("_")[-1]
        parts = val.strip('"').split("~")
        if len(parts) < 35:
            continue
        symbol = ("SHSE." if code.startswith("sh") else "SZSE.") + code[2:]
        try:
            out[symbol] = {
                "name": parts[1],
                "price": float(parts[3] or 0),
                "prev_close": float(parts[4] or 0),
                "open": float(parts[5] or 0),
                "high": float(parts[33] or 0),
                "low": float(parts[34] or 0),
                "pct": float(parts[32] or 0),
                "volume": float(parts[36] or 0),
                "amount": float(parts[37] or 0) * 10000,
                "time": parts[30],
            }
        except (ValueError, IndexError):
            continue
    return out


def _cache_path(symbol):
    return os.path.join(CACHE_DIR, symbol.replace(".", "_") + ".csv")


def _fetch_gm(symbol, start):
    """腾讯接口被限流时的兜底：走掘金 SDK，结果同样落盘缓存。"""
    try:
        import gm.api as g
        g.set_token(GM_TOKEN)
        df = g.history(symbol, frequency="1d", start_time=start,
                       end_time=(date.today() + timedelta(days=1)).isoformat(),
                       adjust=g.ADJUST_PREV, df=True)
        if df is None or len(df) == 0:
            return None
        df = df[["eob", "open", "close", "high", "low", "volume"]].copy()
        df["eob"] = pd.to_datetime(df["eob"]).dt.tz_localize(None).dt.normalize()
        df = df.set_index("eob").sort_index()
        for col in ["open", "close", "high", "low", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df.to_csv(_cache_path(symbol))
        return df
    except Exception as exc:
        print("GM_FALLBACK_ERR", symbol, exc)
        return None


def fetch_daily(symbol, start="2018-01-01", end=None, refresh=True):
    """取日K，前复权；优先掘金 SDK，缓存只由掘金口径写入。

    掘金连不上时**不再**退回腾讯日K：两家的复权因子不同，混写进同一份 CSV
    会在拼接处产生跳变，回测曲线就失真了。这时用既有缓存（口径统一、只是
    少了最近几天），真没缓存才走腾讯。实时报价另走 fetch_quotes，不受影响。
    """
    gm_df = _fetch_gm(symbol, start)
    if gm_df is not None and len(gm_df) > 20:
        return gm_df

    path = _cache_path(symbol)
    if os.path.exists(path):
        try:
            cached = pd.read_csv(path, parse_dates=["eob"]).set_index("eob")
            if len(cached) > 150:
                return cached
        except Exception:
            pass

    end = end or date.today().isoformat()
    code = to_tx(symbol)
    frames = []
    cur_end = end
    first = True
    for _ in range(14):
        if first:
            url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s,day,,,640,qfq"
                   % code)
        else:
            url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s,day,%s,%s,640,qfq"
                   % (code, start, cur_end))
        first = False
        try:
            payload = json.loads(_get(url))
            node = payload["data"][code]
            bars = node.get("qfqday") or node.get("day") or []
        except Exception:
            bars = []
        if not bars:
            break
        rows = [b[:6] for b in bars if len(b) >= 6]
        df = pd.DataFrame(rows, columns=["date", "open", "close", "high", "low", "volume"])
        df["date"] = pd.to_datetime(df["date"])
        for col in ["open", "close", "high", "low", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        frames.append(df)
        earliest = df["date"].min().date()
        if earliest <= datetime.strptime(start, "%Y-%m-%d").date():
            break
        cur_end = (earliest - timedelta(days=1)).isoformat()
    if not frames:
        path = _cache_path(symbol)
        if os.path.exists(path):
            try:
                cached = pd.read_csv(path, parse_dates=["date"]).set_index("date")
                if len(cached) > 20:
                    return cached
            except Exception:
                pass
        return _fetch_gm(symbol, start)

    df = pd.concat(frames).drop_duplicates(subset=["date"]).sort_values("date").set_index("date")
    path = _cache_path(symbol)
    if os.path.exists(path):
        try:
            old = pd.read_csv(path, parse_dates=["date"]).set_index("date")
            df = pd.concat([old, df])
            df = df[~df.index.duplicated(keep="last")].sort_index()
        except Exception:
            pass
    df = df[["open", "close", "high", "low", "volume"]]
    df.to_csv(path)
    return df


if __name__ == "__main__":
    t0 = time.time()
    q = fetch_quotes(["SHSE.688469", "SHSE.603293", "SHSE.118070", "SZSE.123286"])
    print(q)
    d = fetch_daily("SHSE.510300", start="2018-01-01")
    print(len(d), d.index[0].date(), d.index[-1].date())
    print(d.tail(3).to_string())
    print("elapsed %.2fs" % (time.time() - t0))
