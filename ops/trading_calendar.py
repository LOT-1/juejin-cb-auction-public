# coding=utf-8
"""交易日历：别再拿"周一到周五"当交易日。

这是这套系统里一直存在的一个真错误：所有地方都用 `weekday() < 5` 判断
"今天能不能交易"。国庆、春节、清明这些整周休市的日子，周三也是周三，
于是一到 09:35 策略准时醒来、拿昨天的收盘价算一遍仓位、发一批单，
柜台全部拒掉，日志里看着像"下单失败"，其实是根本不该开张。

掘金自己有交易日历（get_trading_dates），按月取一次缓存到
logs/calendar_YYYY-MM.json，之后都是本地读。终端没开、取不到日历的时候
退回"周一到周五"，但会打印告警——宁可退化成旧行为，也不能因为查不到
日历就整天不交易。
"""
import json
import os
from datetime import date, datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE, "logs")
TOKEN = "REDACTED_EMGM_TOKEN"


def _cache_path(year, month):
    return os.path.join(CACHE_DIR, "calendar_{:04d}-{:02d}.json".format(year, month))


def _load_month(year, month):
    path = _cache_path(year, month)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("year") == year and data.get("month") == month:
            return [str(d) for d in data.get("days", [])]
    except Exception:
        pass
    return None


def _fetch_month(year, month):
    """从掘金取整月交易日。取不到返回 None。"""
    first = date(year, month, 1)
    last = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1))
    try:
        from gm.api import set_token, get_trading_dates
        set_token(TOKEN)
        days = get_trading_dates(exchange="SHSE",
                                 start_date=str(first), end_date=str(last))
        days = [str(d)[:10] for d in (days or [])]
    except Exception as exc:
        print("取交易日历失败 {}: {}".format("%04d-%02d" % (year, month), exc))
        return None
    if not days:
        return None
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        path = _cache_path(year, month)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump({"year": year, "month": month, "days": days}, handle)
        os.replace(tmp, path)
    except Exception:
        pass
    return days


def days_of(year, month):
    con = _load_month(year, month)
    if con is None:
        con = _fetch_month(year, month)
    return con


def is_trading_day(day=None):
    day = day or date.today()
    if isinstance(day, datetime):
        day = day.date()
    days = days_of(day.year, day.month)
    if days is None:
        return day.weekday() < 5      # 取不到就退回旧口径，并已在上面打印过告警
    return str(day) in days


def next_trading_day(day=None, include_today=False):
    """day 之后的第一个交易日（include_today=True 时包含当天）。"""
    day = day or date.today()
    if isinstance(day, datetime):
        day = day.date()
    if include_today and is_trading_day(day):
        return day
    cursor = day + timedelta(days=1)
    for _ in range(30):
        if is_trading_day(cursor):
            return cursor
        cursor += timedelta(days=1)
    return cursor


def prev_trading_day(day=None, include_today=False):
    day = day or date.today()
    if isinstance(day, datetime):
        day = day.date()
    if include_today and is_trading_day(day):
        return day
    cursor = day - timedelta(days=1)
    for _ in range(30):
        if is_trading_day(cursor):
            return cursor
        cursor -= timedelta(days=1)
    return cursor


if __name__ == "__main__":
    today = date.today()
    print("今天 %s 是交易日：%s" % (today, is_trading_day(today)))
    print("下一个交易日：%s" % next_trading_day(today))
    print("上一个交易日：%s" % prev_trading_day(today))
    for m in {(today.year, today.month), (2027, 1), (2026, 10)}:
        d = days_of(*m)
        print("%04d-%02d 共 %s 个交易日%s" % (
            m[0], m[1], len(d) if d else "?", "" if d else "（取不到）"))
