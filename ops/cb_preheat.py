# coding=utf-8
"""09:08 盘前预热 02 转债日线（v21.4）。

为什么要有它：
  12-18 09:22 竞价时 data_cb2 停在 12-07，池子被筛成 0 只 → 竞价不挂单，
  网格到 11:15 才恢复，全天空转（日志里从 09:35 起每 15 秒一行"日线指标为空"）。
  09:22 那一刻同步跑 refresh（558 只）+ 重建（340 只）本就贴着 09:24:56 的
  挂单点，09:20 的 preflight 只报 WARN 不做事。现在把这两步搬到 09:08
  （开盘前拉起同步提前到 09:03）：refresh → 重建 → 校验 data_date 到位，
  09:22 的 _daily_cache() 直接命中缓存，零等待。

退出码（runner 口径：0 且日志无 Traceback 记完成，非 0 每次循环重试、满 3 次放弃）：
  0  已预热到上一交易日；或数据源尚未发布（日志有 NOTE，交给 09:22 策略的陈旧守卫，不重试）
  2  刷新/重建失败（既没拿到 rows、也不是"数据源还没发"）
"""
import datetime as _dt
import importlib.util
import json
import os
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
PROJECT = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001"
TERMINAL = r"C:\eastmoney\dfcf_high\EastMoneyGoldminer\goldminer3\emgm3.exe"
LOG_DIR = os.path.join(BASE, "logs")
UNIVERSE_CACHE = os.path.join(LOG_DIR, "cb_universe.json")
STATUS_PATH = os.path.join(LOG_DIR, "cb_preheat_status.json")
sys.path.insert(0, BASE)
sys.path.insert(0, PROJECT)
try:
    from gm_atexit_guard import install_exit_code_guard as _install_exit_guard
    _install_exit_guard()
except Exception:
    pass

MAX_ATTEMPTS = 3
RETRY_WAIT = 45            # 数据源没发布时等 45 秒再试
DEADLINE_HM = 9 * 60 + 19  # 09:19 之后不再重试，留给 09:20 的 preflight 和 09:22 的竞价


def _say(msg):
    print("cb preheat {} {}".format(time.strftime("%H:%M:%S"), msg), flush=True)


def _write_status(status):
    """写盘给 09:20 preflight 和盘后审计看；失败不阻断预热。"""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        tmp = STATUS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(status, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, STATUS_PATH)
    except Exception as exc:
        _say("写状态失败 {}".format(exc))


def _status(ok, stage, want, data_date="", rows=0, version=0, elapsed=0.0,
            detail="", vol20_ok=0, fac_ok=0):
    return {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "ok": bool(ok), "stage": stage,
        "want": want, "data_date": data_date, "rows": int(rows),
        "version": int(version), "vol20_ok": int(vol20_ok), "fac_ok": int(fac_ok),
        "elapsed": round(float(elapsed), 1), "detail": detail,
    }


def _cache_quality(mod, cache, rows):
    """v22：不只看 rows 非空，还要看版本和 RRST 字段覆盖，避免旧缓存静默退回旧分。"""
    version = int(cache.get("version") or 0)
    want_ver = int(getattr(mod, "DAILY_VERSION", 16) or 16)
    vol_ok = 0
    fac_ok = 0
    for row in (rows or {}).values():
        if not isinstance(row, dict):
            continue
        try:
            if float(row.get("vol20") or 0.0) > 0.0:
                vol_ok += 1
        except Exception:
            pass
        fac = row.get("fac")
        if isinstance(fac, (list, tuple)) and len(fac) >= 1:
            fac_ok += 1
    return version, want_ver, vol_ok, fac_ok


def _terminal_running():
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
            capture_output=True, text=True, timeout=15,
            encoding="gbk", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return "emgm3.exe" in out
    except Exception:
        return True


def _ensure_terminal():
    if _terminal_running():
        return True
    if not os.path.exists(TERMINAL):
        _say("终端程序不存在 {}".format(TERMINAL))
        return False
    _say("掘金终端未运行，自动拉起")
    try:
        subprocess.Popen(
            [TERMINAL], close_fds=True,
            creationflags=(getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                           | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)),
        )
    except Exception as exc:
        _say("拉起终端失败 {}".format(exc))
        return False
    for _ in range(18):
        time.sleep(5)
        if _terminal_running():
            time.sleep(15)
            _say("终端已就绪")
            return True
    _say("终端拉起超时")
    return False


def _load_main():
    spec = importlib.util.spec_from_file_location(
        "cb_main_preheat", os.path.join(PROJECT, "main.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _drop_universe_cache():
    """让 live_feed.cb_universe 重新扫一遍 data_cb2（刷新后的 amt20 排序）。"""
    try:
        os.remove(UNIVERSE_CACHE)
    except Exception:
        pass


def main():
    t0 = time.time()
    _say("start v22.0")
    if not _ensure_terminal():
        _say("FAILED 终端不可用")
        _write_status(_status(False, "terminal", "", detail="终端不可用"))
        return 2
    os.environ.setdefault("CB2_LOG_DIR", LOG_DIR)
    from gm.api import set_token
    import reset_capital as rc
    set_token(rc.TOKEN)
    mod = _load_main()
    want = str(mod._prev_trading_day(_dt.date.today()))
    _say("目标数据日 {}".format(want))

    for attempt in range(1, MAX_ATTEMPTS + 1):
        t1 = time.time()
        _drop_universe_cache()
        try:
            import refresh_cb_daily
            cnt = refresh_cb_daily.refresh(quiet=True)
            _say("第{}轮 refresh {} {:.0f}s".format(attempt, cnt, time.time() - t1))
        except Exception as exc:
            _say("第{}轮 refresh 失败：{}: {}".format(
                attempt, type(exc).__name__, str(exc)[:120]))
        t2 = time.time()
        try:
            rows = mod._daily_cache(force=True) or {}
        except Exception as exc:
            _say("第{}轮 重建异常：{}: {}".format(attempt, type(exc).__name__, str(exc)[:120]))
            rows = {}
        cache = mod._load(mod.CACHE_PATH) or {}
        dd = str(cache.get("data_date") or "")
        if rows:
            version, want_ver, vol_ok, fac_ok = _cache_quality(mod, cache, rows)
            n = len(rows)
            if version < want_ver:
                msg = "缓存版本 {} < {}，09:22 会回退旧分".format(version, want_ver)
                _say("FAILED 第{}轮 {}".format(attempt, msg))
                _write_status(_status(False, "version", want, dd, n, version,
                                      time.time() - t0, msg))
                return 2
            if dd != want:
                msg = "缓存数据日 {} != 目标 {}".format(dd, want)
                _say("FAILED 第{}轮 {}".format(attempt, msg))
                _write_status(_status(False, "data_date", want, dd, n, version,
                                      time.time() - t0, msg))
                return 2
            if vol_ok < max(1, int(n * 0.8)):
                msg = "vol20 覆盖不足 {}/{}".format(vol_ok, n)
                _say("WARN 第{}轮 {}（继续，旧分只对缺失券降级）".format(attempt, msg))
            if fac_ok < max(1, int(n * 0.5)):
                msg2 = "fac 覆盖不足 {}/{}（RRST 对新券降级）".format(fac_ok, n)
                _say("WARN 第{}轮 {}".format(attempt, msg2))
            msg = "rows={} data_date={} ver={} vol20={}/{} fac={}/{} 重建{:.0f}s 总{:.0f}s".format(
                n, dd, version, vol_ok, n, fac_ok, n, time.time() - t2, time.time() - t0)
            _say("OK 第{}轮 {}".format(attempt, msg))
            _write_status(_status(True, "ok", want, dd, n, version, time.time() - t0, msg,
                                  vol_ok, fac_ok))
            return 0
        stale_dd = str((getattr(mod, "_DAILY_STALE", None) or {}).get("dd") or "")
        if stale_dd:
            now = _dt.datetime.now()
            left = DEADLINE_HM - (now.hour * 60 + now.minute)
            _say("第{}轮 数据源只到 {}（应为 {}），重建{:.0f}s".format(
                attempt, stale_dd, want, time.time() - t2))
            if attempt < MAX_ATTEMPTS and left > 1:
                _say("等 {} 秒重试".format(RETRY_WAIT))
                time.sleep(RETRY_WAIT)
                continue
            _say("NOTE 数据源尚未发布到 {}（最新 {}），不阻塞；"
                 "09:22 策略自带陈旧守卫，数据到位自动恢复".format(want, stale_dd))
            _write_status(_status(False, "stale_source", want, stale_dd, 0, 0,
                                  time.time() - t0,
                                  "数据源只到 {}，未写缓存，交给 09:22 陈旧守卫".format(stale_dd)))
            return 0
        _say("第{}轮 重建得到空 rows（原因见上一行 02 日志），重建{:.0f}s".format(
            attempt, time.time() - t2))
        if attempt < MAX_ATTEMPTS:
            time.sleep(5)
            continue
    msg = "预热带未完成 总{:.0f}s".format(time.time() - t0)
    _say("FAILED " + msg)
    _write_status(_status(False, "failed", want, detail=msg))
    return 2


if __name__ == "__main__":
    sys.exit(main())