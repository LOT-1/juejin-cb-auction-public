# coding=utf-8
"""开盘前体检：一条命令回答"明天 09:35 到底会不会正常跑"。

为什么需要它：这套东西每次出问题都不是策略算错，而是外围——终端没起、
账户掉线、数据停在昨天、状态文件里还留着"今天已做过"、守护进程被会话
回收。这些在盘前五分钟发现都来不及，必须提前用一次静态检查全扫出来。

检查项（顺序即故障发生频率）：
  0 今天是不是交易日（掘金日历，不是"周一到周五"）
  1 终端进程 + 7001 端口
  2 两个仿真账户的连接与净值
  3 策略池 16 只标的的最新 K 线日期（数据是否跟到最近交易日）
  3b 容量：每只标的放 40% 仓位占它自己日成交额的几成
  4 两个 main.py 语法
  5 状态文件里是否留着"今天已完成"的标记（会把当天动作静默跳过）
  6 守护进程存活 + 最后一条日志的时间
  7 计划任务
  8 持仓漂移：账户里有、策略池里没有的标的，下一次建仓会被卖掉

退出码 = 失败项数（0 表示全绿）。
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
try:
    from gm_atexit_guard import install_exit_code_guard as _install_exit_guard
    _install_exit_guard()
except Exception:
    pass

PYTHON = r"C:\Users\user\AppData\Local\Programs\Python\Python39\python.exe"
LOG_DIR = os.path.join(BASE, "logs")
PROJECTS = r"C:\Users\user\.emgm3\projects"

from live_accounts import ACCOUNTS as _LIVE
from live_accounts import BY_NAME as _BY_NAME
ACCOUNTS = [(a["name"], a["id"], a["sid"]) for a in _LIVE]

# 09:20 顺手把上一交易日的龙虎榜席位信号刷进 logs/seat_signal_latest.json
try:
    from trading_calendar import prev_trading_day
    import hot_money
    _seat_day = prev_trading_day()
    hot_money.refresh(_seat_day.strftime("%Y-%m-%d"))
    print("[preflight] 席位信号已刷新", _seat_day)
except Exception as _seat_exc:
    print("[preflight] 席位信号刷新失败（不阻断开盘）", _seat_exc)

sys.path.insert(0, os.path.join(BASE, "desk"))
from strategy_v51 import UNIVERSE as TRADED, BENCH, RISK, BOND, GOLD   # noqa: E402
UNIVERSE = list(TRADED) + [BENCH, RISK, BOND, GOLD]

ROWS = []
FAILS = 0
WARNS = 0


def say(level, item, detail):
    global FAILS, WARNS
    if level == "FAIL":
        FAILS += 1
    elif level == "WARN":
        WARNS += 1
    ROWS.append((level, item, detail))
    print("[%-4s] %-16s %s" % (level, item, detail))


def check_terminal():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
                             capture_output=True, text=True, timeout=15,
                             encoding="gbk", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception as exc:
        say("WARN", "终端进程", "查不到 tasklist：%s" % exc)
        out = ""
    if "emgm3.exe" in out:
        n = out.count("emgm3.exe")
        say("OK", "终端进程", "在跑（%d 个进程：主进程 + 渲染进程）" % n)
    else:
        say("FAIL", "终端进程", "没在跑，09:35 前必须起来")
    # 原来解析 netstat 的输出，中文 Windows 上是 GBK，守护用 UTF-8 起进程时
    # 解码直接抛异常 → 天天误报"7001 没监听"。改成直接连一下，还更接近 SDK 的真实需求。
    listening = False
    try:
        import socket
        _s = socket.create_connection(("127.0.0.1", 7001), timeout=3)
        _s.close()
        listening = True
    except Exception:
        listening = False
    if listening:
        say("OK", "本地服务端口", "7001 在监听")
    else:
        say("FAIL", "本地服务端口", "7001 没监听，SDK 连不上")


def check_accounts():
    try:
        import account_link
    except Exception as exc:
        say("FAIL", "账户模块", "import 失败：%s" % exc)
        return {}
    try:
        navs = account_link.ensure(verbose=False)
    except Exception as exc:
        say("FAIL", "账户连接", "检查异常：%s" % exc)
        return {}
    for name, nav in navs.items():
        if nav > 0:
            say("OK", "账户 %s" % name, "已连接，净值 {:,.0f} 元".format(nav))
        else:
            say("FAIL", "账户 %s" % name, "读不到净值（登录也没救回来）")
    return navs


def check_data():
    from gm.api import history_n
    from gm.api import ADJUST_PREV
    last_dates, missing = {}, []
    for sym in UNIVERSE:
        try:
            df = history_n(symbol=sym, frequency='1d', count=3,
                           fields='close,eob', adjust=ADJUST_PREV, df=True)
            if df is None or len(df) == 0:
                missing.append(sym)
                continue
            last_dates[sym] = str(df['eob'].iloc[-1])[:10]
        except Exception:
            missing.append(sym)
    if missing:
        say("WARN", "行情数据", "取不到：%s" % ", ".join(missing))
    if last_dates:
        newest = max(last_dates.values())
        oldest = min(last_dates.values())
        if oldest != newest:
            lag = [s for s, d in last_dates.items() if d != newest]
            say("WARN", "行情数据", "最新 %s，但这些停在更早：%s" % (newest, ", ".join(lag[:5])))
        else:
            say("OK", "行情数据", "%d 只标的都到 %s" % (len(last_dates), newest))
    return last_dates


def check_syntax():
    for name, _, _ in ACCOUNTS:
        path = os.path.join(_BY_NAME[name]["project"], "main.py")
        if not os.path.exists(path):
            say("FAIL", "策略 %s" % name, "找不到 %s" % path)
            continue
        rc = subprocess.run([PYTHON, "-m", "py_compile", path],
                            capture_output=True, text=True,
                            encoding="utf-8", errors="replace").returncode
        mtime = datetime.fromtimestamp(os.path.getmtime(path)).strftime("%m-%d %H:%M")
        if rc == 0:
            say("OK", "策略 %s" % name, "语法通过（改于 %s）" % mtime)
        else:
            say("FAIL", "策略 %s" % name, "语法错误")


def check_state():
    today = str(datetime.now().date())
    for name, _, _ in ACCOUNTS:
        path = (_BY_NAME[name]["state"] if name in _BY_NAME
                else os.path.join(LOG_DIR, "reb_state_%s.json" % name.replace("*", "star")))
        if not os.path.exists(path):
            say("OK", "状态 %s" % name, "无状态文件，今天会完整执行")
            continue
        try:
            st = json.load(open(path, "r", encoding="utf-8"))
        except Exception as exc:
            say("WARN", "状态 %s" % name, "读不了：%s" % exc)
            continue
        flags = [k for k in ("algo", "risk") if st.get(k)]
        if st.get("date") == today and flags:
            say("WARN", "状态 %s" % name,
                "已标记今天完成 %s —— 若现在还没开盘，这是脏数据，会被静默跳过" % flags)
        else:
            say("OK", "状态 %s" % name, "上次 %s，不影响下一次" % st.get("date", "—"))


def check_runner():
    """必须认准 runner.pid + 进程映像，不能"系统里有 pythonw 就算活着"。

    不再启动 PowerShell/CMD 查询：旧实现每 10 分钟弹一次 System32 命令行。
    非交易时段不要求守护常驻，避免凌晨体检误报 FAIL。
    """
    alive, pids = False, []
    try:
        import runner_guard
        alive = runner_guard.runner_alive()
        if alive:
            try:
                with open(os.path.join(LOG_DIR, "runner.pid"), "r", encoding="utf-8") as fh:
                    pids = [(fh.read() or "").strip()]
            except Exception:
                pids = []
    except Exception:
        alive = False
    now_hm = datetime.now().hour * 60 + datetime.now().minute
    required = 9 * 60 + 25 <= now_hm <= 15 * 60 + 35
    if alive:
        say("OK", "守护进程", "runner.py 在跑" + ("（pid %s）" % ",".join(pids) if pids else ""))
    elif required:
        say("FAIL", "守护进程", "没在跑，盘中不会自动交易；先看 runner_guard.log")
    else:
        say("WARN", "守护进程", "当前非交易时段未常驻，09:20/09:25 计划任务会拉起")

    path = os.path.join(LOG_DIR, "runner.log")
    if os.path.exists(path):
        mtime = os.path.getmtime(path)
        age = (time.time() - mtime) / 60.0
        when = datetime.fromtimestamp(mtime).strftime("%m-%d %H:%M")
        if age < 30:
            say("OK", "守护日志", "最后一条 %s（%.0f 分钟前）" % (when, age))
        else:
            say("WARN", "守护日志", "最后一条 %s（%.0f 分钟前），非交易时段正常" % (when, age))


def check_task():
    try:
        out = subprocess.run(["schtasks", "/Query", "/TN", "掘金仿真-开盘前拉起", "/FO", "LIST"],
                             capture_output=True, text=True, timeout=20,
                             encoding="gbk", errors="ignore").stdout
        ok = "就绪" in out or "Ready" in out or "正在运行" in out or "Running" in out
        say("OK" if ok else "FAIL", "计划任务", "已注册%s" % ("" if ok else "，但状态异常"))
    except Exception as exc:
        say("WARN", "计划任务", "查不到：%s" % exc)


def check_drift():
    """柜台持仓与策略状态文件对账。

    旧版拿写死的 ETF 名单（UNIVERSE）当"策略池"，选股策略买的任何一只股票
    都会被报成漂移，天天三行警告，真正的对账问题反而被埋掉。
    现在比的是策略自己的状态文件：柜台有、策略没记录 = 没人管，才是真风险。
    """
    try:
        from gm.api import get_position
    except Exception:
        return
    import json
    for name, acc_id, _ in ACCOUNTS:
        try:
            pos = get_position(account_id=acc_id) or []
        except Exception:
            continue
        try:
            with open(_BY_NAME[name]['state'], encoding='utf-8') as fh:
                _st = json.load(fh) or {}
                local = set((_st.get('positions') or {}).keys())
                # v19.7：做市库存、网格库存由各自模块管，不算"无人处置"
                local |= set(((_st.get('mm') or {}).get('pos') or {}).keys())
                local |= set(((_st.get('grid') or {}).get('pos') or {}).keys())
        except Exception:
            local = set()
        broker = set(str(p.get('symbol') or '') for p in pos)
        orphan = broker - local
        ghost = local - broker
        if orphan:
            say("WARN", "持仓对账 %s" % name,
                "柜台有 %d 只策略无记录，退出规则管不到：%s" % (len(orphan), ", ".join(sorted(orphan))))
        elif not broker:
            say("OK", "持仓对账 %s" % name, "空仓")
        else:
            extra = "（另有 %d 条虚账待下次同步自清）" % len(ghost) if ghost else ""
            say("OK", "持仓对账 %s" % name, "%d 只持仓与策略记录一致%s" % (len(broker), extra))


def check_calendar():
    """今天到底是不是交易日——别再靠"周一到周五"猜。"""
    try:
        import trading_calendar as cal
    except Exception as exc:
        say("WARN", "交易日历", "import 失败：%s" % exc)
        return
    from datetime import date
    today = date.today()
    days = cal.days_of(today.year, today.month)
    if days is None:
        say("WARN", "交易日历", "%04d-%02d 取不到，已退回周一到周五（节假日会发废单）"
            % (today.year, today.month))
    else:
        say("OK", "交易日历", "%04d-%02d 缓存 %d 个交易日" % (today.year, today.month, len(days)))
    if cal.is_trading_day(today):
        plan = "、".join("%s %s" % (a["name"], "09:22 竞价" if a.get("timetable") else "09:35 起跑")
                       for a in _LIVE)
        say("OK", "今日安排", "今天是交易日：" + plan)
    else:
        say("OK", "今日安排", "今天休市，下一个交易日 %s" % cal.next_trading_day(today))


def check_capacity(navs):
    """按当前净值算：每只 ETF 放 40% 仓位，占它自己日均成交额的几成。

    1 亿的账户买 515030（日均 1.02 亿），一笔 4000 万就是日成交额的 39%，
    实盘根本吃不下。这类标的不是"策略选错了"，是"买了也建不满仓"，
    必须提前知道是哪几只。
    """
    try:
        from gm.api import history_n
    except Exception:
        return
    worst = {}
    for sym in UNIVERSE:
        try:
            bar = history_n(symbol=sym, frequency="1d", count=20, fields="amount", df=False)
            vals = [float(x.get("amount") or 0) for x in (bar or [])]
            vals = [v for v in vals if v > 0]
            if not vals:
                continue
            worst[sym] = sum(vals) / len(vals)
        except Exception:
            continue
    if not worst:
        return
    for name, nav in (navs or {}).items():
        if nav <= 0:
            continue
        tight = []
        for sym, amt in sorted(worst.items(), key=lambda kv: kv[1]):
            share = nav * 0.40 / amt
            if share >= 0.30:
                tight.append("%s %.0f%%" % (sym.split(".")[-1], share * 100))
        if tight:
            say("WARN", "容量 %s" % name,
                "40%%仓位占其日成交额：%s（会拆细并留到次日）" % ", ".join(tight[:5]))
        else:
            say("OK", "容量 %s" % name, "全部标的一笔 40%% 都不超日成交额 30%")


def _numeric_gate(label, path):
    """转债主引擎数值闸：同一套引擎跑两个账户时逐个账户检查。"""
    try:
        import ast as _ast

        def _num(node):
            if isinstance(node, _ast.Constant) and isinstance(node.value, (int, float)):
                return node.value
            if isinstance(node, _ast.BinOp):
                a, b = _num(node.left), _num(node.right)
                if isinstance(node.op, _ast.Add):
                    return a + b
                if isinstance(node.op, _ast.Sub):
                    return a - b
                if isinstance(node.op, _ast.Mult):
                    return a * b
                if isinstance(node.op, _ast.Div):
                    return a / b
            raise ValueError("non-const")

        with open(path, "r", encoding="utf-8") as fh:
            _src = fh.read()
        _c2 = {}
        for _n in _ast.parse(_src).body:
            if isinstance(_n, _ast.Assign) and len(_n.targets) == 1:
                _t = _n.targets[0]
                if isinstance(_t, _ast.Name):
                    try:
                        _c2[_t.id] = _num(_n.value)
                    except Exception:
                        pass
        _bad = []
        if "SEND_AT" not in _c2:
            _bad.append("SEND_AT 未找到")
        _EXIT_EXP = 10 * 60 + 30
        _ORDERS_EXP = 5
        _tag = (re.search(r"^TAG\s*=\s*['\"]([^'\"]+)", _src, re.M) or [None, "?"])[1]
        _auc = _c2.get("SEND_AT") == 9 * 3600 + 24 * 60 + 56
        if not _auc and _c2["SEND_AT"] < 9 * 3600 + 30 * 60:
            _bad.append("SEND_AT=%d 落在集合竞价内，会被柜台撤单" % _c2["SEND_AT"])
        if _auc and _c2.get("AUC_SNAP_AT") != 9 * 3600 + 25 * 60 + 1:
            _bad.append("AUC_SNAP_AT=%s 不是 09:25:01（定盘轮询起点）" % _c2.get("AUC_SNAP_AT"))
        if _auc and _c2.get("AUC_LANDED_DEADLINE") != 9 * 3600 + 26 * 60 + 40:
            _bad.append("AUC_LANDED_DEADLINE=%s 不是 09:26:40" % _c2.get("AUC_LANDED_DEADLINE"))
        if _c2.get("EXIT_HM") != _EXIT_EXP:
            _bad.append("EXIT_HM=%s 不是 %02d:%02d" % (
                _c2.get("EXIT_HM"), _EXIT_EXP // 60, _EXIT_EXP % 60))
        if _c2.get("ORDERS") != _ORDERS_EXP:
            _bad.append("ORDERS=%s 不是 %d" % (_c2.get("ORDERS"), _ORDERS_EXP))
        if not _auc and abs(float(_c2.get("OPEN_CAP", -1)) - 0.003) > 1e-9:
            _bad.append("OPEN_CAP 不是 0.003（限价失去开盘锚）")
        _lim_open = bool(_c2.get("AUC_LIM_ANCHOR_OPEN"))
        if _auc and _lim_open and abs(float(_c2.get("AUC_LIM_OPEN_PREM", -1)) - 0.002) > 1e-9:
            _bad.append("AUC_LIM_OPEN_PREM 不是 0.002（v22.6 A/B 限价锚）")
        _lim_txt = ("限价=min(昨收,开盘×1.002)" if (_auc and _lim_open) else "限价=昨收x1.000")
        if _bad:
            say("WARN", label, "%s：" % _tag + "；".join(_bad))
        else:
            say("OK", label,
                ("%s / 竞价进场 09:24:56→09:25:01 定盘 / %s / 撤单 09:30:30 / 出场 %02d:%02d / %d 只"
                 % (_tag, _lim_txt, _EXIT_EXP // 60, _EXIT_EXP % 60, _ORDERS_EXP))
                + (" 全部在位" if _auc else " / 开盘锚 0.3% 全部在位"))
    except Exception as exc:
        say("WARN", label, "读不到策略文件：" + str(exc))


def check_live_config():
    """检查真正在跑的现役策略，账户/工程路径/TAG 全部从 live_accounts 取。"""
    old01_needles = [
        "FAST_SECONDS = 10", "TEMP_SECONDS = 15", "ENTRY_SECONDS = 15",
        "STALE_QUOTE_SEC = 30", "fast_beat", "_intraday_guard",
        "evolution", "_wide_board", "state['halt'] = True",
        "_POS_EMPTY", "gm_single_", "S3_ENABLE"]
    etf_core_needles = [
        "RISK_ASSET", "CORE_PARTS", "SAT_W", "HOLD_NUM", "GOLD_GATE_MA",
        "MAX_CORR", "CAPACITY_MAX", "def _targets(", "def risk_check(",
        "def algo(", "52", "GOLD_GATE_MA"]
    cb2_needles = [
        "SEND_AT", "CANCEL_AT", "_cancel_ours", "MAX_EXPOSURE",
        "DAY_LOSS_LIMIT", "cb_auction_audit", "gm_single_",
        "_floor_px", "_poll_fills", "_unfinished", "_prev_trading_day",
        "data_date", "_lot_volume", "_sizing", "order_volume",
        "_rank_cands", "mom5", "CACHE_SIZE = 340",
        "PRICE_MAX = 250.0", "TILT = (1.25", "_tilt_weights",
        "today = _today()",
        "MM_ON = False", "AUC_SNAP_AT", "AUC_LANDED_DEADLINE",
        "AUC_LANDED_RATIO", "MM_TICK_SEC = 0.30", "_mm_cycle",
        "_sr_cycle", "SR_GAIN_BP = 400.0", "SR_ONLY_SH = True",
        "SR_LIVE = False", "SR_END = 11 * 60 + 20", "PLAN_B_AT",
        "evolution", "_adaptive", "ADAPT_CACHE"]

    def _engine(a):
        if a.get("engine"):
            return a["engine"]
        # 旧清单没有 engine 字段：带竞价时刻表的视为转债主引擎
        return "cb2" if a.get("timetable") else "01"

    cb2_paths = []
    for a in _LIVE:
        label = "%s %s" % (a.get("key", "?"), a["name"])
        path = os.path.join(a["project"], "main.py")
        engine = _engine(a)
        needles = (cb2_needles if engine == "cb2" else
                   etf_core_needles if engine == "etf_core" else old01_needles)
        if engine == "cb2":
            cb2_paths.append((label, path))
        try:
            with open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
        except Exception as exc:
            say("FAIL", "策略文件 %s" % label, "读不到 %s：%s" % (path, exc))
            continue
        if engine == "cb2":
            want = ("fast_beat_02{}.txt".format(a.get("ns"))
                    if a.get("ns") else "fast_beat_{}.txt".format(a.get("key")))
            got = os.path.basename(a.get("fast_beat") or "")
            if got != want:
                say("FAIL", "快速心跳 %s" % label,
                    "live_accounts.fast_beat=%s，应为 %s（否则 90 秒卡死检测失效）"
                    % (got or "空", want))
            else:
                say("OK", "快速心跳 %s" % label, "%s（与策略 FAST_BEAT 对齐）" % got)
        hit = re.search(r"^TAG = '([^']+)'", text, re.M)
        tag = hit.group(1) if hit else None
        if not tag:
            say("FAIL", "策略配置 %s" % label, "main.py 里找不到 TAG")
            continue
        if a.get("tag") and tag != a["tag"]:
            say("FAIL", "策略配置 %s" % label,
                "版本闸不符：main.py=%s，live_accounts=%s，worker 会拒绝启动" % (tag, a["tag"]))
            continue
        missing = [n for n in needles if n not in text]
        if missing:
            say("WARN", "策略配置 %s" % label,
                "缺常量 %s（版本闸 %s 已对上）" % (", ".join(missing), tag))
        else:
            say("OK", "策略配置 %s" % label, "版本闸 %s 一致，关键常量都在" % tag)

    for label, path in cb2_paths:
        _numeric_gate("%s 数值闸" % label.split()[0], path)

    try:
        with open(os.path.join(BASE, "runner.py"), "r", encoding="utf-8") as fh:
            runner_text = fh.read()
        missing = [n for n in ("fast_beat_age", "fast_beat_path", "restart_at",
                               "STABLE_SECONDS", "reload_live_accounts_if_changed",
                               "DETACHED_PROCESS", "evolution")
                   if n not in runner_text]
        if missing:
            say("WARN", "守护配置", "缺少：%s" % ", ".join(missing))
        else:
            say("OK", "守护配置", "90 秒无心跳强杀 + 盘中异常重启 + 账户清单热更新 + 15:30 学习任务已接入")
    except Exception as exc:
        say("WARN", "守护配置", "读不到 runner.py：%s" % exc)


def check_cb_cache():
    """02 的日线缓存是否覆盖到上一交易日；v22 起同时校验版本与 RRST 字段覆盖。"""
    path = os.path.join(LOG_DIR, "cb2_daily_v9.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:
        say("WARN", "02日线缓存", "读不到：%s" % exc)
        return
    if not isinstance(data, dict):
        say("WARN", "02日线缓存", "格式异常：顶层不是 JSON 对象")
        return
    rows = data.get("rows") or {}
    if not isinstance(rows, dict):
        say("WARN", "02日线缓存", "格式异常：rows 不是对象")
        rows = {}
    today = datetime.now().date()
    want = set()
    try:
        from trading_calendar import prev_trading_day, is_trading_day
        want.add(prev_trading_day(today).strftime("%Y-%m-%d"))
        if is_trading_day(today):
            want.add(today.strftime("%Y-%m-%d"))
    except Exception:
        pass
    want_ver = 16
    try:
        _a02 = _BY_NAME.get("***ST")
        main_path = (os.path.join(_a02["project"], "main.py") if _a02
                     else os.path.join(PROJECTS, "00000001-0000-4000-8000-000000000001", "main.py"))
        with open(main_path, "r", encoding="utf-8", errors="ignore") as fh:
            m = re.search(r"^DAILY_VERSION\s*=\s*(\d+)", fh.read(), re.M)
            if m:
                want_ver = int(m.group(1))
    except Exception:
        pass
    try:
        version = int(data.get("version") or 0)
    except Exception:
        version = 0
    data_date = data.get("data_date") or data.get("date")

    def _pos(v):
        try:
            return float(v or 0) > 0
        except Exception:
            return False

    vol_ok = sum(1 for r in rows.values()
                 if isinstance(r, dict) and _pos(r.get("vol20")))
    fac_ok = sum(1 for r in rows.values()
                 if isinstance(r, dict) and isinstance(r.get("fac"), (list, tuple))
                 and len(r.get("fac")) >= 1)
    # 09:08 预热脚本写的状态，盘前让失败原因直接出现在体检表里
    status_path = os.path.join(LOG_DIR, "cb_preheat_status.json")
    try:
        with open(status_path, "r", encoding="utf-8") as fh:
            st = json.load(fh)
        if isinstance(st, dict) and str(st.get("ts") or "").startswith(today.strftime("%Y-%m-%d")):
            if st.get("ok"):
                say("OK", "02预热记录", "09:08 预热完成：%s 只，版本 %s，vol20 %s，fac %s，%.0f 秒" % (
                    st.get("rows"), st.get("version"), st.get("vol20_ok"),
                    st.get("fac_ok"), float(st.get("elapsed") or 0)))
            elif st.get("stage") == "stale_source":
                say("WARN", "02预热记录", "数据源尚未发布到 %s（最新 %s），交给策略陈旧守卫" % (
                    st.get("want"), st.get("data_date")))
            else:
                say("WARN", "02预热记录", "09:08 预热未完成：%s（%s）" % (
                    st.get("stage"), st.get("detail")))
    except Exception:
        pass
    if rows and data_date in want and version >= want_ver:
        if vol_ok >= max(1, int(len(rows) * 0.8)) and fac_ok >= max(1, int(len(rows) * 0.5)):
            say("OK", "02日线缓存", "覆盖到 %s，%d 只，版本 %d，vol20 %d/%d，fac %d，09:22 直接加载"
                % (data_date, len(rows), version, vol_ok, len(rows), fac_ok))
        else:
            say("WARN", "02日线缓存", "数据日 %s 版本 %d，但字段覆盖不足：vol20 %d/%d，fac %d/%d；"
                "缺失券会退回旧复合分" % (data_date, version, vol_ok, len(rows), fac_ok, len(rows)))
        return
    if rows and data_date in want and version < want_ver:
        say("WARN", "02日线缓存", "旧版缓存 version=%d < %d：09:22 会回退旧复合分，需重建"
            % (version, want_ver))
        return
    say("WARN", "02日线缓存", "数据日 %s / %d 只 / 版本 %d，09:22 会重建（约 1-2 分钟）"
        % (data.get("data_date") or data.get("date"), len(rows), version))


def check_params_file():
    """v19.9：做市参数热加载文件的守卫。

    这个文件能在 30 秒内改掉生产参数，所以必须在开盘前确认它没写坏：
    必须是合法 JSON、键必须是认识的 MM_ 常量、值必须落在能跑的区间里。
    写错一个数（比如 MM_W=0.3 当成 30%）一天就能亏掉预算。
    """
    path = os.path.join(LOG_DIR, "cb2_params.json")
    if not os.path.isfile(path):
        say("WARN", "做市参数文件", "不存在，用代码里的默认值（不影响运行）")
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception as exc:
        say("FAIL", "做市参数文件", "JSON 坏了：%s（生产会忽略整份文件）" % exc)
        return
    # 与 main.py 的默认值/合理区间对齐
    RANGE = {
        "MM_MIN_SPREAD": (0.0004, 0.005),
        "MM_MAX": (4, 20),
        "MM_W": (0.0005, 0.01),
        "MM_STOP": (-0.02, -0.001),
        "MM_HOLD_MIN": (2, 15),
        "MM_TTL": (20, 180),
        "MM_SELL_TTL": (20, 180),
        "MM_SPREAD_CAP": (8.0, 60.0),
        "MM_LIFT_TICK": (0, 5),
        "MM_PACE_SEC": (2, 60),
        "MM_ROUNDS": (60, 1000),
        "MM_HOURLY": (10, 300),
        "MM_DAY_STOP": (-5000.0, -100.0),
        "MM_VOL_CAP": (20.0, 300.0),
        "MM_BAN_ROUNDS": (2, 10),
        "MM_BAN_BP": (-100.0, -5.0),
        "MM_OBI_MIN": (-0.9, 0.9),
    }
    bad = []
    for k, v in cfg.items():
        if k.startswith("_"):
            continue
        if k in ("MM_BOOK", "MM_PARAMS", "MM_FEE_BP", "MM_ON", "MM_ADAPT",
                 "MM_ADVERTISE_BP", "MM_ADVERSE_BP"):
            continue
        if k not in RANGE:
            bad.append("%s 不是认识的参数" % k)
            continue
        lo, hi = RANGE[k]
        try:
            fv = float(v)
        except Exception:
            bad.append("%s 不是数字" % k)
            continue
        if not (lo <= fv <= hi):
            bad.append("%s=%s 超出 [%s, %s]" % (k, v, lo, hi))
    if bad:
        say("FAIL", "做市参数文件", "；".join(bad[:4]))
    else:
        say("OK", "做市参数文件", "合法，%d 项，改完 30 秒内生效" % len(
            [k for k in cfg if not k.startswith("_")]))


def main():
    print("=== 掘金仿真开盘前体检  %s ===" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    from gm.api import set_token
    set_token("REDACTED_EMGM_TOKEN")
    check_calendar()
    check_terminal()
    navs = check_accounts()
    check_live_config()
    check_cb_cache()
    check_params_file()
    check_data()
    check_capacity(navs)
    check_syntax()
    check_state()
    check_runner()
    check_task()
    check_drift()
    print("-" * 64)
    print("结果：%d 项失败，%d 项提示（共 %d 项）" % (FAILS, WARNS, len(ROWS)))
    return FAILS


if __name__ == "__main__":
    sys.exit(main())



