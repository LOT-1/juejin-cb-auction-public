# -*- coding: utf-8 -*-
"""v22.2 切换：旧 01 进攻盘清仓后，把 01 账户改挂 02 v21.5 转债克隆机。

触发方式：2026-12-21 10:10 计划任务（失败时 13:20 重试；pythonw 无窗口）。只有同时满足
  1) 柜台 **ST 账户 0 持仓；
  2) logs/dp_state_01.json 里没有 positions / pending / pending_sell / pending_meta；
  3) 克隆工程 main.py 存在且 TAG 与 live_accounts_cb2.py 一致；
才原子替换 live_accounts.py 并初始化 cb2b 状态。任何一项不满足就原样退出，
旧 01 继续接管，不会让账户裸奔。
"""
from __future__ import print_function, absolute_import, unicode_literals

import io
import json
import os
import sys
import time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
try:
    from gm_atexit_guard import install_exit_code_guard as _install_exit_guard
    _install_exit_guard()
except Exception:
    pass
LOGS = os.path.join(BASE, "logs")
LIVE = os.path.join(BASE, "live_accounts.py")
NEW_LIVE = os.path.join(BASE, "live_accounts_cb2.py")
BACKUP = os.path.join(BASE, "live_accounts.py.bak_pre_cb2")
DP_STATE = os.path.join(LOGS, "dp_state_01.json")
CB2B_STATE = os.path.join(LOGS, "cb2b_v14_state.json")
RESULT = os.path.join(LOGS, "cutover_01_to_cb2_result.json")
LOGFILE = os.path.join(LOGS, "cutover_01_to_cb2.log")
CLONE_MAIN = r"C:\Users\user\.emgm3\projects\cb2_second_20261219\main.py"
ACC_ID = "00000012-0000-4000-8000-000000000012"


def _read(path):
    return io.open(path, "r", encoding="utf-8").read()


def _log(msg):
    line = "%s %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        os.makedirs(LOGS, exist_ok=True)
        with io.open(LOGFILE, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass
    print(line, flush=True)


def _write_result(ok, action, detail, extra=None):
    payload = {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "ok": bool(ok),
        "action": action,
        "detail": detail,
    }
    if extra:
        payload.update(extra)
    try:
        tmp = RESULT + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, RESULT)
    except Exception:
        pass
    return payload


def _already_switched():
    try:
        return "cb2_second_20261219" in _read(LIVE)
    except Exception:
        return False


def _broker_positions():
    """返回 **ST 账户模拟持仓列表；接口异常直接抛错（fail closed）。"""
    from account_link import TOKEN
    from gm.api import set_token, get_position
    set_token(TOKEN)
    pos = get_position(account_id=ACC_ID) or []

    def _vol(p):
        try:
            if isinstance(p, dict):
                return float(p.get("volume") or 0)
            return float(getattr(p, "volume", 0) or 0)
        except Exception:
            return 0.0

    return [p for p in pos if _vol(p) > 0]


def _state_flat():
    if not os.path.exists(DP_STATE):
        return True, "no dp_state"
    try:
        d = json.load(io.open(DP_STATE, "r", encoding="utf-8"))
    except Exception as exc:
        return False, "dp_state 读不了: %s" % exc
    busy = {k: len(d.get(k) or {}) for k in ("positions", "pending", "pending_sell", "pending_meta")
            if d.get(k)}
    if busy:
        return False, "dp_state 未清空: %s" % busy
    return True, "dp_state flat"


def _check_clone():
    if not os.path.isfile(CLONE_MAIN):
        return False, "找不到克隆 main.py: %s" % CLONE_MAIN
    if not os.path.isfile(NEW_LIVE):
        return False, "找不到 live_accounts_cb2.py"
    txt = _read(CLONE_MAIN)
    if "ACCOUNT_ID = '%s'" % ACC_ID not in txt:
        return False, "克隆 ACCOUNT_ID 不匹配"
    if "TAG = '**ST-v21.5'" not in txt:
        return False, "克隆 TAG 不是 **ST-v21.5"
    if "CB2_NS = os.environ.get('CB2_NS') or 'b'" not in txt:
        return False, "克隆缺少 CB2_NS 命名空间"
    if "evolution.load('01')" not in txt:
        return False, "克隆未切到独立学习层 key=01"
    # 验证模板清单能 exec 且 01 指向克隆工程
    ns = {"__file__": NEW_LIVE, "__name__": "probe_la_cb2"}
    exec(compile(_read(NEW_LIVE), NEW_LIVE, "exec"), ns)  # noqa: S102
    acc = [a for a in (ns.get("ACCOUNTS") or []) if a.get("key") == "01"]
    if not acc:
        return False, "live_accounts_cb2 缺少 01 账户"
    a = acc[0]
    if a.get("tag") != "**ST-v21.5" or "cb2_second_20261219" not in a.get("project", ""):
        return False, "live_accounts_cb2 的 01 配置不对: %s / %s" % (a.get("tag"), a.get("project"))
    return True, "clone ok"


def _seed_state():
    if os.path.exists(CB2B_STATE):
        try:
            d = json.load(io.open(CB2B_STATE, "r", encoding="utf-8"))
            if isinstance(d, dict) and not (d.get("positions") or d.get("pending_sell")):
                return "exists"
        except Exception:
            pass
    now = datetime.now()
    payload = {
        # v21.6.1：切换当天用当日日期并落 algo/risk 完成标记，15:05 日报不会把
        # 迁移首日误报成“今日未执行”；次一交易日 _fresh_state 按日期差自动复位。
        "date": now.strftime("%Y-%m-%d"),
        "positions": {},
        "pending": {},
        "pending_sell": {},
        "pending_meta": {},
        "trades": [],
        "algo": True,
        "algo_at": now.strftime("%H:%M"),
        "risk": True,
        "risk_at": now.strftime("%H:%M"),
        "risk_positions": 0,
        "halt": False,
    }
    tmp = CB2B_STATE + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, CB2B_STATE)
    return "seeded"


def run(broker_positions_fn=None, dry_run=False):
    if _already_switched():
        _log("已切换（live_accounts 已指向 cb2_second），跳过")
        return _write_result(True, "already_switched", "no-op")
    ok, detail = _check_clone()
    if not ok:
        _log("拒绝切换：" + detail)
        return _write_result(False, "precheck_failed", detail)
    ok, detail = _state_flat()
    if not ok:
        _log("暂缓切换：" + detail)
        return _write_result(False, "deferred", detail)
    try:
        fn = broker_positions_fn or _broker_positions
        pos = fn()
    except Exception as exc:
        _log("查询柜台持仓失败，拒绝切换：%s" % exc)
        return _write_result(False, "broker_error", str(exc))
    if pos:
        _log("暂缓切换：柜台仍有 %d 只持仓" % len(pos))
        return _write_result(False, "deferred", "broker positions=%d" % len(pos))
    if dry_run:
        _log("dry-run 通过：账户空仓、状态清空、克隆校验通过")
        return _write_result(True, "dry_run", "all checks passed")
    # 1) 备份旧清单（只保留第一次，避免覆盖原始版本）
    if os.path.isfile(LIVE) and not os.path.exists(BACKUP):
        with io.open(LIVE, "r", encoding="utf-8") as src:
            txt = src.read()
        tmp = BACKUP + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as dst:
            dst.write(txt)
        os.replace(tmp, BACKUP)
    # 2) 原子替换 live_accounts.py
    new_txt = _read(NEW_LIVE)
    tmp = LIVE + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new_txt)
    os.replace(tmp, LIVE)
    # 3) 初始化 01 克隆机状态（让 _fresh_state 次日走换日复位）
    seed = _seed_state()
    _log("切换成功：live_accounts.py → cb2_second；cb2b 状态=%s" % seed)
    return _write_result(True, "switched", "01 **ST -> cb2 v21.5 clone (ns=b)", {"seed": seed})


def main():
    try:
        res = run()
        sys.exit(0 if res.get("ok") else 2)
    except Exception as exc:
        _log("切换脚本异常：%r" % exc)
        _write_result(False, "exception", repr(exc))
        sys.exit(2)


if __name__ == "__main__":
    main()