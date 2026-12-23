# -*- coding: utf-8 -*-
"""两个仿真账户的策略守护进程 v6。

v1 只会看"emgm3.exe 这个进程在不在"，可今天下午真正的故障是：终端进程好端端
挂着，账户连接却被后台重建（1020 无效 ACCOUNT_ID），策略在跑、订单全废，
从外面完全看不出来。v2 补三件事：

1. 心跳自愈：worker 每 30 秒写心跳文件，交易时段内心跳超过 4 分钟不动就重启；
2. 连接自愈：worker 连续 3 次以 1001（连不上终端服务）退出，自动重启掘金终端；
3. 日志轮转：单个日志超过 3MB 自动折一个 .1，避免长期占用磁盘。

用法：pythonw runner.py
"""
import collections
import ctypes
import json
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)
try:
    from gm_atexit_guard import install_exit_code_guard as _install_exit_guard
    _install_exit_guard()
except Exception:
    pass

try:
    from trading_calendar import is_trading_day
except Exception:                                    # 日历模块坏了也不能让守护停摆
    def is_trading_day(day=None):
        from datetime import date as _d
        return (day or _d.today()).weekday() < 5

LOG_DIR = os.path.join(BASE, "logs")
RUNNER_BEAT = os.path.join(LOG_DIR, "runner_beat.txt")

try:
    from live_accounts import ACCOUNTS as LIVE_ACCOUNTS, BY_NAME as LIVE_BY_NAME
except Exception as _e:                              # 清单读不到就别启动，宁可报错
    raise RuntimeError("live_accounts 加载失败：%s" % _e)

PYTHON = os.environ.get("JUJIN_PYTHON") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
    "Programs", "Python", "Python39", "python.exe")
WORKER = os.path.join(BASE, "worker.py")
DESK = os.path.join(BASE, "desk", "desk.py")
REPORT = os.path.join(BASE, "sim_report.py")
ATTR = os.path.join(BASE, "desk", "attribution.py")
EXEC_AUDIT = os.path.join(BASE, "exec_audit.py")
HEALTH = os.path.join(BASE, "desk", "health.py")
MODSTAT = os.path.join(BASE, "desk", "module_stats.py")
PREFLIGHT = os.path.join(BASE, "preflight.py")
FORENSICS = os.path.join(BASE, "desk", "first_run_forensics.py")   # 02 委托/成交取证：首跑必看
CB_CACHE = os.path.join(BASE, "cb_cache_job.py")
PREHEAT = os.path.join(BASE, "cb_preheat.py")      # v21.4：09:08 盘前预热转债日线
EVOLUTION = os.path.join(BASE, "evolution.py")
EXEC_QUALITY = os.path.join(BASE, "desk", "execution_quality_report.py")
PROJECTS = os.environ.get("JUJIN_PROJECTS") or os.path.join(
    os.path.expanduser("~"), ".emgm3", "projects")
TERMINAL = r"C:\eastmoney\dfcf_high\EastMoneyGoldminer\goldminer3\emgm3.exe"
LIVE_FILE = os.path.join(BASE, "live_accounts.py")


def make_tasks(accounts):
    tasks = []
    for _a in accounts:
        tasks.append({
            "name": _a["name"],
            "account_id": _a["id"],
            "strategy_id": _a["sid"],
            "project": _a["project"],
            "state": _a["state"],
            "tag": _a.get("tag"),
            # 01/02 均以各自 timetable 为准；克隆机 01 也是 09:22 起。
            "timetable": _a.get("timetable"),
            # 01 多引擎 / 02 转债都是盘中连续扫描，09:35 起一直跑到 14:55；
            # 旧的 10 分钟会在 09:45 就把进程砍掉，所以给足 5.5 小时。
            # v18.9：09:22+5h40m=15:02，覆盖策略自己的 LOOP_END(14:55)，不再提前砍
            "timeout": 20400,
        })
    return tasks


def _live_file_stamp():
    try:
        st = os.stat(LIVE_FILE)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def load_live_accounts(path=None):
    """从磁盘重新读取账户清单（与 import 相同的纯数据口径）。"""
    path = path or LIVE_FILE
    scope = {"__file__": path, "__name__": "live_accounts_reload"}
    with open(path, "r", encoding="utf-8") as fh:
        code = fh.read()
    exec(compile(code, path, "exec"), scope)
    accounts = scope.get("ACCOUNTS")
    by_name = scope.get("BY_NAME")
    if not isinstance(accounts, list) or not accounts:
        raise ValueError("live_accounts 没有有效 ACCOUNTS")
    if not isinstance(by_name, dict):
        by_name = {a["name"]: a for a in accounts}
    return accounts, by_name


def reload_live_accounts_if_changed(force=False):
    """v22.3：盘中修改 live_accounts.py 后自动热更新，不再等次日重启。

    12-21 10:10 账户迁移脚本替换了 live_accounts.py，但 09:03 启动的
    runner 仍持旧内存 TASKS，导致新克隆账户当天未进入调度。这里只更新
    后续调度使用的新清单；正在运行的进程继续按启动时的 task 配置收尾。
    """
    global LIVE_ACCOUNTS, LIVE_BY_NAME, TASKS, _LIVE_STAMP
    stamp = _live_file_stamp()
    if stamp is None or (not force and stamp == _LIVE_STAMP):
        return False
    try:
        accounts, by_name = load_live_accounts()
    except Exception as exc:
        _LIVE_STAMP = stamp
        log("账户清单热更新失败，保留旧清单：{}".format(exc))
        return False
    old_sig = [(a.get("name"), a.get("tag"), a.get("project"), a.get("state"))
               for a in LIVE_ACCOUNTS]
    new_sig = [(a.get("name"), a.get("tag"), a.get("project"), a.get("state"))
               for a in accounts]
    LIVE_ACCOUNTS = accounts
    LIVE_BY_NAME = by_name
    TASKS = make_tasks(accounts)
    _LIVE_STAMP = stamp
    if old_sig != new_sig or force:
        log("账户清单热更新：{} 个账户（{}）".format(
            len(TASKS), "；".join("{}:{}".format(t["name"], t.get("tag"))
                                 for t in TASKS)))
        _mis = fast_beat_path_mismatches()
        if _mis:
            log("快速心跳路径配置异常：" + "；".join(_mis))
    return True


def fast_beat_path_mismatches():
    """账户清单的 fast_beat 路径与克隆/常规命名规则是否一致。"""
    bad = []
    for a in LIVE_ACCOUNTS:
        if a.get("engine") != "cb2":
            continue
        expected = ("fast_beat_02{}.txt".format(a.get("ns"))
                    if a.get("ns") else
                    "fast_beat_{}.txt".format(a.get("key")))
        actual = os.path.basename(a.get("fast_beat") or "")
        if actual != expected:
            bad.append("{}: 期望 {} 实际 {}".format(a.get("name"), expected, actual or "空"))
    return bad


TASKS = make_tasks(LIVE_ACCOUNTS)
_LIVE_STAMP = _live_file_stamp()

RUN_TIMEOUT = 360

# 到点起一次进程、干完就退。掘金框架的 run() 靠 while running: gmi_poll() 转，
# 终端服务一抖就返回，常驻必然留下空白期，所以不依赖它常驻。
TIMETABLE = [(9, 35, "algo"), (13, 5, "algo"), (14, 56, "risk")]
AUCTION_FROM = (9, 21)
AUCTION_TO = (9, 30)
WINDOW_MINUTES = 8
# v22.9：risk（收盘强平）给到 15 分钟补做窗，且绝不越过 14:59。
# 12-23 电脑 11:42–14:55 离线：01 的 14:45 risk 因超过 8 分钟窗没补做；
# 若那天 14:55 后仍有遗留仓，只能拖到次日开盘，违反“收盘不留仓”。
# risk 是幂等的强平动作，晚 10 分钟执行仍优于留仓过夜；仍只允许在收盘前完成。
RISK_GRACE_MINUTES = 15
RISK_LAST_MINUTE = 14 * 60 + 59
MAX_ATTEMPTS = 3

# 作战单和日报原先挂在计划任务上，但那几个任务是管理员身份建的，
# 改不动，而且电脑睡眠时会整点跳过。与其赌它，不如让常驻的守护直接管。
DAILY_JOBS = [
    (9, 8, "cb_preheat", [PREHEAT]),     # v21.4：盘前预热 02 转债日线（refresh + 重建，09:22 竞价直接命中缓存）
    # v21.4：开盘前拉起提前到 09:03 后，原来的 09:05 会让盘前条第一次真的在 09:05 跑；
    # 挪到 09:15，保持它一直在 09:20 前后的实跑时点（历史全部是这个点跑的），只把 09:08 让给预热。
    (9, 15, "preopen", [os.path.join(os.path.dirname(PREFLIGHT), 'mx_preopen.py')]),  # 妙想盘前条：必须在 09:20 体检和 09:25 报单之前跑完
    (9, 20, "preflight", [PREFLIGHT]),   # 体检先跑：账户/终端/数据有一项红，当天先别发单
    (15, 5, "report", [REPORT]),         # 收盘日报：账户、净值、健康灯
    (15, 7, "forensics", [FORENSICS]),  # 02 取证：委托状态/成交/开盘锚
    (15, 10, "modstat", [MODSTAT]),      # 模块胜率：打板/低吸/转债分开记账
    (15, 12, "exec_quality", [EXEC_QUALITY]),  # 双账户竞价成交质量：执行楔子/回收比例 f
    (15, 20, "board", [HEALTH]),         # 策略看板：状态/持仓/闸门/冻结口径一页看完
    (15, 25, "cb_cache", [CB_CACHE]),    # 收盘后重建转债日线缓存，次日开盘免等待
    (15, 30, "evolution", [EVOLUTION]),  # 学习闭环：滚动交易 -> 次日受约束参数
]
JOB_GRACE_MINUTES = 90  # 电脑从睡眠里醒过来，仍允许补做当天这一次

CHECK_SECONDS = 20
MAX_BACKOFF = 300
STABLE_SECONDS = 90
HEARTBEAT_TIMEOUT = 240
HEARTBEAT_GRACE = 150
CONN_FAIL_LIMIT = 3
CONN_FAIL_WINDOW = 900
CONN_CHECK_SECONDS = 300   # 每 5 分钟确认两个账户还连着，终端重启后会自己接回来
LOG_MAX_BYTES = 3 * 1024 * 1024

AWAKE_FROM = (9, 0)
AWAKE_TO = (15, 10)
SESSION_FROM = (9, 30)
SESSION_TO = (15, 0)
# 收盘后不再新起任务，但已经在跑的那一笔要让它收尾：14:45 的巡检经常
# 拖到 15:00 之后才走完最后一批委托，这时候一刀切会留下卖了一半的仓位。
HARD_STOP_TO = (15, 6)
# 收盘后最后一个看板任务 15:20 启动，通常 20 秒内结束；15:30 后若没有
# 还在跑的策略/后台任务，守护进程自己退出，不再常驻到第二天。
SHUTDOWN_AT = (15, 35)


def log(message):
    line = "{} {}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message)
    # 文件日志优先；控制台可能不存在（pythonw）或管道已断（父进程退出），
    # 绝不能让 print 的异常打断守护主循环。
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "runner.log"), "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def log_unhandled(where):
    """把未捕获异常写入独立错误日志与 runner.log，作为自愈循环的根因凭据。"""
    tb = traceback.format_exc()
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "runner_errors.log"), "a", encoding="utf-8") as handle:
            handle.write("\n===== {} {} =====\n{}\n".format(
                where, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tb))
    except Exception:
        pass
    log("{} 未捕获异常（已隔离，主循环继续）：{}".format(
        where, (tb.strip().splitlines() or ["unknown"])[-1]))


def write_runner_beat():
    """每 20 秒写一次主循环心跳，给 runner_guard 判断主循环是否卡死。"""
    try:
        with open(RUNNER_BEAT + ".tmp", "w", encoding="utf-8") as handle:
            handle.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        os.replace(RUNNER_BEAT + ".tmp", RUNNER_BEAT)
    except Exception:
        pass


DONE_JOBS_FILE = os.path.join(LOG_DIR, "runner_done_jobs.json")


def load_done_jobs():
    """恢复当天已启动过的辅助任务，避免守护重启后重复发日报/作战单。"""
    today = str(datetime.now().date())
    try:
        with open(DONE_JOBS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return {k for k in data.get("keys", []) if str(k).startswith(today + "|")}
    except Exception:
        return set()


def save_done_jobs(done_jobs):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        tmp = DONE_JOBS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump({"date": str(datetime.now().date()),
                       "keys": sorted(done_jobs)}, handle,
                      ensure_ascii=False, indent=1)
        os.replace(tmp, DONE_JOBS_FILE)
    except Exception as exc:
        log("保存任务完成状态失败：{}".format(exc))


def rotate(path, limit=LOG_MAX_BYTES):
    try:
        if os.path.exists(path) and os.path.getsize(path) > limit:
            backup = path + ".1"
            if os.path.exists(backup):
                os.remove(backup)
            os.replace(path, backup)
            return True
    except Exception:
        pass
    return False


def keep_awake(enable):
    flags = 0x80000000 | (0x00000001 if enable else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(flags)


def in_window(now, start, end):
    return start <= (now.hour, now.minute) <= end


def in_awake_window(now):
    return is_trading_day(now) and in_window(now, AWAKE_FROM, AWAKE_TO)


def in_session(now):
    """真正的连续竞价时段：09:30-11:30、13:00-15:00。

    旧版把 11:30-13:00 也当成交易时段，策略午休正常退出 code=0 被记成
    异常退出，连续三次就触发“今天不再自动重启”。
    """
    if not is_trading_day(now):
        return False
    hm = (now.hour, now.minute)
    return (SESSION_FROM <= hm < (11, 30)) or ((13, 0) <= hm <= SESSION_TO)


def in_auction(now):
    """集合竞价的挂单窗口。02 v14 要在 09:23:30 把单子挂进去，
    原来的 in_session 从 09:30 才放行，竞价窗口永远轮不到。"""
    if not is_trading_day(now):
        return False
    return AUCTION_FROM <= (now.hour, now.minute) < AUCTION_TO


def in_lunch(now):
    return is_trading_day(now) and (11, 30) <= (now.hour, now.minute) < (13, 0)


def past_hard_stop(now):
    return (now.hour, now.minute) >= HARD_STOP_TO


def past_shutdown(now):
    return (now.hour, now.minute) >= SHUTDOWN_AT


def terminal_running():
    try:
        output = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
            capture_output=True, text=True, timeout=15,
            encoding="gbk", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return "emgm3.exe" in output
    except Exception:
        return True


def ensure_terminal(now):
    if terminal_running():
        return True
    if not is_trading_day(now) or not in_window(now, (8, 50), HARD_STOP_TO):
        return False
    if not os.path.exists(TERMINAL):
        log("找不到终端程序：{}".format(TERMINAL))
        return False
    log("掘金终端未运行，自动拉起")
    try:
        # 不用 shell=True / start：那样会派生一个可见的 cmd.exe 窗口，
        # 用户看到的就是“System32 命令行一闪而过”。DETACHED_PROCESS
        # 让 Electron 壳脱离守护进程树，同时不创建新控制台。
        subprocess.Popen(
            [TERMINAL], close_fds=True,
            creationflags=(getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                           | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)),
        )
    except Exception as exc:
        log("拉起终端失败: {}".format(exc))
        return False
    time.sleep(20)
    if not terminal_running():
        # 仍没留住时，用 cmd /c start /b（无新窗口）做最后兜底；
        # 仍加 CREATE_NO_WINDOW，且绝不使用 shell=True。
        log("直接启动没留住，改用无窗口分离方式重试")
        try:
            subprocess.run(
                [os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe"),
                 "/c", "start", "", "/b", TERMINAL],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=30,
            )
        except Exception as exc:
            log("分离启动失败: {}".format(exc))
        time.sleep(40)
    time.sleep(30)
    log("终端拉起完成，运行状态：{}".format(terminal_running()))
    return terminal_running()


def restart_terminal():
    """连续连不上终端服务时，硬重启一次终端。"""
    if past_hard_stop(datetime.now()):
        log("已过硬性收盘线，不再重启终端")
        return False
    log("连续 {} 次 1001，判定终端服务僵死，重启掘金终端".format(CONN_FAIL_LIMIT))
    try:
        subprocess.run(["taskkill", "/F", "/IM", "emgm3.exe", "/T"],
                       capture_output=True, timeout=30,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as exc:
        log("结束终端失败: {}".format(exc))
    time.sleep(6)
    try:
        subprocess.Popen([TERMINAL])
    except Exception as exc:
        log("重启终端失败: {}".format(exc))
        return False
    time.sleep(90)
    ok = terminal_running()
    log("终端重启完成，运行状态：{}".format(ok))
    return ok


def heartbeat_path(name):
    acct = LIVE_BY_NAME.get(name)
    if acct:
        return acct["heartbeat"]
    return os.path.join(LOG_DIR, "heartbeat_{}.txt".format(name.replace("*", "star")))


def heartbeat_age(name):
    try:
        return time.time() - os.path.getmtime(heartbeat_path(name))
    except Exception:
        return None


def fast_beat_path(name):
    """策略主循环写出的快速心跳；克隆账户的命名空间与账户 key 不同，
    必须从账户清单显式取路径，不能只把 heartbeat_ 换成 fast_beat_。"""
    acct = LIVE_BY_NAME.get(name)
    if acct and acct.get("fast_beat"):
        return acct["fast_beat"]
    return heartbeat_path(name).replace("heartbeat_", "fast_beat_")


def fast_beat_age(name, since=None):
    path = fast_beat_path(name)
    try:
        mtime = os.path.getmtime(path)
        if since is not None and mtime < since:
            return None   # 上一轮遗留的心跳，不能拿来判断本轮
        return time.time() - mtime
    except Exception:
        return None


def spawn(task, mode):
    os.makedirs(LOG_DIR, exist_ok=True)
    safe = task["name"].replace("*", "star")
    path = os.path.join(LOG_DIR, "{}.log".format(safe))
    rotate(path)
    logfile = open(path, "a", encoding="utf-8")
    logfile.write("\n===== 启动 {} {} =====\n".format(mode, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    logfile.flush()
    # 起策略前先确认这个账户连着。终端刚重启、策略先跑的那几十秒里，
    # 账户可能是"未连接"，单子会被柜台全拒——那是最冤的一种失败。
    try:
        from account_link import ensure as ensure_accounts
        navs = ensure_accounts(verbose=False)
        logfile.write("账户预检：{}\n".format(
            ', '.join('{} {:,.0f}'.format(k, v) for k, v in navs.items())))
        logfile.flush()
    except Exception as exc:
        logfile.write("账户预检失败：{}\n".format(exc))
        logfile.flush()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", BF_MODE=mode)
    process = subprocess.Popen(
        [PYTHON, WORKER, task["name"], task["strategy_id"], task["project"], mode],
        stdout=logfile, stderr=subprocess.STDOUT, env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return {"proc": process, "logfile": logfile, "started": time.time(),
            "mode": mode, "timeout": task.get("timeout") or RUN_TIMEOUT,
            "task": dict(task)}


def stop_all(running):
    for state in running.values():
        try:
            state["proc"].terminate()
        except Exception:
            pass
    time.sleep(3)
    for state in running.values():
        try:
            state["proc"].kill()
        except Exception:
            pass
        try:
            state["logfile"].close()
        except Exception:
            pass
    running.clear()


def read_state(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return {}


def mutex_busy(task, since):
    """刚退出的这次启动是不是撞了单实例互斥体（= 同一账户已有别的进程在跑）。

    这种退出 code=0、状态里当然也没有 algo=True；旧逻辑把它当"盘中异常退出"
    连着重启 3 次，把当天剩余的重启额度烧光（12-16 13:10–13:13 五连撞）。
    策略日志里认这一句最直接。
    """
    path = task.get("log") or ""
    try:
        if not path or os.path.getmtime(path) < float(since or 0) - 5:
            return False
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            tail = handle.read()[-3000:]
        return "单实例互斥体被占用" in tail
    except Exception:
        return False


def transient_auth_failure(task, since):
    """识别策略因终端认证服务瞬时不可用（1025）而退出。

    这类失败与策略逻辑、行情或订单无关；若按普通异常退出消耗三次重启额度，
    一次几十秒的认证抖动就会让账户停摆整个下午。只认本次启动之后写入日志的
    认证错误标记，避免把上一轮的旧日志算到本轮头上。
    """
    safe = task["name"].replace("*", "star")
    path = os.path.join(LOG_DIR, "{}.log".format(safe))
    try:
        if not os.path.exists(path) or os.path.getmtime(path) < float(since or 0) - 5:
            return False
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            tail = handle.read()[-4000:]
        return ("无法连接到认证服务" in tail) or ('"status": 1025' in tail) or ('"status":1025' in tail)
    except Exception:
        return False


def job_log_has_error(name):
    """进程退出码为 0、但日志里有 Traceback 时，仍判失败。

    12-09 的 cb_cache 就是这种：Python 进程实际返回 0，runner 只看
    退出码，把 AttributeError 记成了“生成完成（20s）”。
    """
    path = os.path.join(LOG_DIR, "job_{}.log".format(name))
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read()
        marker = "----- {} ".format(name)
        idx = text.rfind(marker)
        if idx >= 0:
            text = text[idx:]
        else:
            text = text[-4096:]
        return "traceback (most recent call last)" in text.lower()
    except Exception:
        return False


def run_job(name, args, watcher=None, key=None):
    """后台起一个辅助任务，输出追加到 logs\\job_<name>.log，不占前台。

    watcher 是主循环的列表：把 Popen 句柄塞进去，主循环会回报退出码。
    这些辅助任务以前是点火就不管了，desk.py 因为数据没起来直接抛异常也
    没人知道，第二天才发现作战单还是前一天的。
    """
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, "job_{}.log".format(name))
    rotate(path, 1024 * 1024)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    try:
        with open(path, "a", encoding="utf-8") as logfile:
            logfile.write("\n----- {} {} -----\n".format(
                name, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            logfile.flush()
            proc = subprocess.Popen(
                [PYTHON] + args,
                stdout=logfile, stderr=subprocess.STDOUT, env=env,
                cwd=BASE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        if watcher is not None:
            watcher.append({"name": name, "proc": proc, "started": time.time(),
                            "key": key})
        return True
    except Exception as exc:
        log("{} 启动失败: {}".format(name, exc))
        return False


def due_job(now, done_jobs):
    """到了某个辅助任务的点、当天还没做过、且没超出补做时限，就返回它。"""
    if not is_trading_day(now):
        return None
    today = str(now.date())
    minutes = now.hour * 60 + now.minute
    for hour, minute, name, args in DAILY_JOBS:
        target = hour * 60 + minute
        if target <= minutes <= target + JOB_GRACE_MINUTES:
            key = "{}|{}".format(today, name)
            if key in done_jobs:
                continue
            return key, name, args
    return None


def due_task(now, task, attempts):
    """到点才起进程：每个动作窗口 8 分钟，每个动作每天最多试 3 次。

    策略跑完会写 reb_state_*.json，把"今天某项已完成"落到盘上，所以这里
    只看那份状态就知道还要不要再拉起进程。
    """
    if not is_trading_day(now):
        return None
    today = str(now.date())
    minutes = now.hour * 60 + now.minute
    state = read_state(task["state"])
    for hour, minute, mode in (task.get("timetable") or TIMETABLE):
        target = hour * 60 + minute
        if mode == "risk":
            # v22.9：收盘强平是最后一道防线，电脑休眠/重启错过后可在收盘前补做。
            end = min(target + RISK_GRACE_MINUTES, RISK_LAST_MINUTE)
        else:
            end = target + WINDOW_MINUTES
        if target <= minutes <= end:
            # 竞价这个动作只有真跑完（auction.done）才算完成；只要写过状态就算完成，
            # 09:23 崩掉就不会再拉起，成交的仓位要裸奔到 09:35。
            if state.get("date") == today:
                if mode == "auction":
                    if (state.get("auction") or {}).get("done"):
                        return None
                elif state.get(mode):
                    return None
            # 重试计数按"哪个窗口"分开算。原来只按 名字+动作+日期 计，09:35
            # 连试三次没成交就把配额用光了，13:05 这个本该补做的窗口直接被跳过。
            key = "{}|{}|{}|{:02d}{:02d}".format(task["name"], mode, today, hour, minute)
            if attempts.get(key, 0) >= MAX_ATTEMPTS:
                return None
            attempts[key] = attempts.get(key, 0) + 1
            return mode
    return None


def catchup_due(now, task, state):
    """v22.7：会话中补拉起。休眠/重启导致心跳过期但 algo 未完成时，
    不再等 13:00/13:10 的固定窗口，下一轮主循环就立即起策略去卖持仓。
    14:55 后不补拉，14:56 交给 risk 强平，避免两进程争同一个账户互斥体。"""
    if not is_trading_day(now):
        return False
    hm = (now.hour, now.minute)
    if hm >= (14, 55):
        return False
    if not (in_auction(now) or in_session(now)):
        return False
    if state.get('date') == str(now.date()) and state.get('algo'):
        return False
    return True


_MUTEX = []
_PID_OWNER = False


def _already_running():
    """单实例锁。用命名互斥体，不靠 pid 文件——进程退出后 pid 会被系统回收，
    4142 这种旧号一旦被别人占用，光看 pid 就永远判定"有人在跑"。"""
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "dfcf_goldminer_runner_v1")
        if not handle:
            return False
        if kernel32.GetLastError() == 183:   # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return True
        _MUTEX.append(handle)                 # 持有到进程结束
        return False
    except Exception as exc:
        log("单实例锁创建异常，按可启动处理: {}".format(exc))
        return False


def main():
    global _PID_OWNER
    os.makedirs(LOG_DIR, exist_ok=True)
    if _already_running():
        log("已有守护进程在跑，本次启动直接退出（避免重复下单） pid={} 父pid={}".format(
            os.getpid(), os.getppid()))
        return
    rotate(os.path.join(LOG_DIR, "runner.log"))
    with open(os.path.join(LOG_DIR, "runner.pid"), "w") as handle:
        handle.write(str(os.getpid()))
    _PID_OWNER = True
    write_runner_beat()
    log("守护进程 v6 启动 pid={}，管理 {} 个账户（时刻表驱动，跑完即退）".format(os.getpid(), len(TASKS)))
    _mismatch = fast_beat_path_mismatches()
    if _mismatch:
        log("快速心跳路径配置异常：" + "；".join(_mismatch))
    try:
        from account_link import ensure as ensure_accounts
        navs = ensure_accounts(verbose=False)
        log("账户连接：{}".format(
            ', '.join('{} {:,.0f}'.format(k, v) if v > 0 else '{} 未连接'.format(k)
                      for k, v in navs.items())))
    except Exception as exc:
        log("启动时账户预检失败：{}".format(exc))
    for hour, minute, mode in TIMETABLE:
        log("  每日 {:02d}:{:02d} -> {}".format(hour, minute, mode))
    for hour, minute, name, args in DAILY_JOBS:
        log("  每日 {:02d}:{:02d} -> {}（补做窗口 {} 分钟）".format(
            hour, minute, name, JOB_GRACE_MINUTES))

    running = {}
    attempts = {}
    job_attempts = {}
    restart_at = {}
    restart_modes = {}
    restart_count = collections.defaultdict(int)
    done_jobs = load_done_jobs()
    if done_jobs:
        log("恢复当天已完成任务 {} 项".format(len(done_jobs)))
    # 手动补救入口：盘中改完策略后，用 BF_FORCE_START=1 启动守护，
    # 立即拉起两个策略并纳入 running，避免等到 13:05 才跑、也避免重复进程。
    if str(os.environ.get("BF_FORCE_START") or "").lower() in ("1", "true", "yes", "on"):
        now0 = datetime.now()
        if in_session(now0):
            for task in TASKS:
                try:
                    st0 = read_state(task["state"])
                    if st0.get("halt"):
                        log("{} 已停手，跳过强制启动".format(task["name"]))
                        continue
                    running[task["name"]] = spawn(task, "algo")
                    log("{} 强制启动（{}）".format(task["name"], "algo"))
                except Exception as exc:
                    log("{} 强制启动失败：{}".format(task["name"], exc))
    jobs = []
    failures = collections.defaultdict(list)
    auth_failures = collections.defaultdict(list)
    last_awake = None
    last_day = datetime.now().date()
    last_conn_check = 0.0
    last_conn_key = None
    last_conn_log = 0.0
    last_pm_reset = None

    while True:
        try:
            now = datetime.now()
            write_runner_beat()
            try:
                reload_live_accounts_if_changed()
            except Exception as _reload_exc:
                log("账户清单热更新检查异常：{}".format(_reload_exc))

            if now.date() != last_day:
                last_day = now.date()
                attempts.clear()
                job_attempts.clear()
                restart_at.clear()
                restart_modes.clear()
                restart_count.clear()
                done_jobs = load_done_jobs()
                last_pm_reset = None
                log("换日，重试计数清零")

            # 13:05 是下午场的补做窗口。上午连续异常退出的计数不能带到
            # 下午，否则 13:05 一次正常拉起后，再出问题就直接“今天不再重启”。
            if now.hour >= 13 and last_pm_reset != now.date():
                restart_count.clear()
                restart_at.clear()
                restart_modes.clear()
                auth_failures.clear()
                last_pm_reset = now.date()
                log("午后开盘，重启计数清零")

            awake = in_awake_window(now)
            if awake != last_awake:
                keep_awake(awake)
                log("交易时段防睡眠：{}".format("开启" if awake else "关闭"))
                last_awake = awake

            ensure_terminal(now)

            # 终端每次重启后，***ST 会因为没存凭证停在"未连接"，get_cash 全 0、
            # 策略下的单全被拒。用终端自己的 login 接口把它接回来（幂等）。
            # 判据用 login 返回的 state==3，不再用 get_cash 的净值——常驻进程里的
            # SDK 会话在终端重启后会退化，get_cash 恒返回 0，会刷一堆假警报（12-05 起 124 条）。
            if time.time() - last_conn_check > CONN_CHECK_SECONDS:
                bad = []
                for _acct in LIVE_ACCOUNTS:
                    try:
                        from account_link import login as _link
                        if not _link(_acct["id"]):
                            bad.append(_acct["name"])
                    except Exception as exc:
                        bad.append("{}（{}）".format(_acct["name"], str(exc)[:40]))
                _key = "、".join(bad)
                # v6.1：终端刚重启那几十秒账户必然是"未连接"，同一句话 20 秒一条刷 5 遍没意义；
                # 只在状态变化或每 10 分钟提醒一次。
                if bad and (_key != last_conn_key or time.time() - last_conn_log > 600):
                    log("账户连不上：" + _key)
                    last_conn_log = time.time()
                last_conn_key = _key or None
                last_conn_check = time.time()

            # 作战单、日报不限于交易时段，先于时段判断执行，否则 15:05 那次永远轮不到
            job = due_job(now, done_jobs)
            if job:
                key, name, args = job
                # 同一个任务已经在 jobs 里跑，不能因为 done_jobs 还没写就重复起。
                if any(j.get("key") == key for j in jobs):
                    job = None
                elif run_job(name, args, jobs, key):
                    # 不在这里标完成：等子进程真正 exit 0 且日志无 Traceback
                    # 再写 runner_done_jobs.json，否则失败任务会被当成做完。
                    log("到点，后台生成 {}".format(name))
                else:
                    job_attempts[key] = job_attempts.get(key, 0) + 1
                    if job_attempts[key] >= 3:
                        log("{} 连续 3 次启动失败，今天放弃".format(name))
                        done_jobs.add(key)
                        save_done_jobs(done_jobs)
                    else:
                        log("{} 启动失败，保留待办（第 {} 次）".format(
                            name, job_attempts[key]))

            for j in list(jobs):
                elapsed = time.time() - j["started"]
                if j["proc"].poll() is None:
                    if elapsed > 300:
                        log("{} 超过 5 分钟没结束，强制结束".format(j["name"]))
                        try:
                            j["proc"].kill()
                        except Exception:
                            pass
                    continue
                code = j["proc"].returncode
                bad_log = job_log_has_error(j["name"])
                if code == 0 and not bad_log:
                    log("{} 生成完成（{:.0f}s）".format(j["name"], elapsed))
                    key = j.get("key")
                    if key:
                        done_jobs.add(key)
                        save_done_jobs(done_jobs)
                    job_attempts.pop(j.get("key"), None)
                else:
                    log("{} 生成失败 code={} 日志错误={}（{:.0f}s），看 logs\\job_{}.log".format(
                        j["name"], code, "是" if bad_log else "否", elapsed, j["name"]))
                    key = j.get("key")
                    if key:
                        job_attempts[key] = job_attempts.get(key, 0) + 1
                        if job_attempts[key] >= 3:
                            log("{} 连续 3 次失败，今天放弃".format(j["name"]))
                            done_jobs.add(key)
                            save_done_jobs(done_jobs)
                jobs.remove(j)

            # 收盘后不再新起策略，但已经在跑的仍要盯：超时、异常退出、连续 1001
            # 这几件事在 15:00 之后同样要处理，不能一刀切把进程杀掉就走。
            if not in_session(now) and running and past_hard_stop(now):
                stop_all(running)
                log("已过硬性收盘线，回收策略进程")

            for task in TASKS:
                name = task["name"]
                state = running.get(name)

                if state and state["proc"].poll() is None:
                    limit = state.get("timeout") or RUN_TIMEOUT
                    if time.time() - state["started"] > limit:
                        log("{} 单次运行超过 {} 分钟，强制结束".format(name, int(limit // 60)))
                        try:
                            state["proc"].kill()
                        except Exception:
                            pass
                        continue
                    # 主循环 10 秒心跳；盘中 90 秒不动说明卡在行情/下单里，
                    # 不是"进程还在"就叫健康——直接杀掉，下一轮按异常退出重启。
                    if (in_session(now) or in_auction(now)) and time.time() - state["started"] > 30:
                        age = fast_beat_age(name, since=state["started"])
                        if age is not None and age > 90:
                            log("{} 主循环 {} 秒无心跳，强制重启".format(name, int(age)))
                            try:
                                state["proc"].kill()
                            except Exception:
                                pass
                    continue

                if state:
                    code = state["proc"].returncode
                    try:
                        state["logfile"].close()
                    except Exception:
                        pass
                    running.pop(name, None)
                    exit_task = state.get("task") or task
                    log("{} {} 结束 code={}".format(name, state.get("mode"), code))
                    st = read_state(exit_task["state"])
                    if code == 0 and mutex_busy(exit_task, state.get("started") or 0):
                        # 另一个进程（计划任务/上一轮）已经在跑：不是故障，别重启、别记异常
                        log("{} 已有另一进程在跑（单实例互斥），本次启动退出不计异常".format(name))
                        continue
                    if code == 0 and in_lunch(now):
                        log("{} 午休正常退出 code=0，不记异常".format(name))
                        continue
                    if (state.get("mode") == "algo" and in_session(now) and not past_hard_stop(now)
                            and not st.get("algo") and not st.get("halt")
                            and transient_auth_failure(exit_task, state.get("started") or 0)):
                        stamp = time.time()
                        fails = [t for t in auth_failures[name] if stamp - t < 1800]
                        fails.append(stamp)
                        auth_failures[name] = fails
                        delay = min(MAX_BACKOFF, 15 * (2 ** min(len(fails) - 1, 4)))
                        restart_at[name] = stamp + delay
                        restart_modes[name] = "algo"
                        log("{} 认证服务暂时不可用（1025），{}秒后重试（不消耗异常额度，近30分钟第{}次）".format(
                            name, delay, len(fails)))
                        continue
                    if (code != 1001 and state.get("mode") == "algo"
                            and in_session(now) and not past_hard_stop(now)
                            and not st.get("algo") and not st.get("halt")):
                        # 策略异常退出：盘中立即排一次重启，不等 13:05 的固定窗口。
                        if time.time() - state["started"] > STABLE_SECONDS:
                            restart_count[name] = 0
                        restart_count[name] += 1
                        if restart_count[name] <= 3:
                            delay = min(MAX_BACKOFF, 5 * (2 ** (restart_count[name] - 1)))
                            restart_at[name] = time.time() + delay
                            restart_modes[name] = "algo"
                            log("{} 盘中异常退出，{}秒后重启（第{}次）".format(
                                name, delay, restart_count[name]))
                        else:
                            log("{} 连续异常退出，今天不再自动重启".format(name))
                    if code == 1001:
                        stamp = time.time()
                        failures[name] = [t for t in failures[name] if stamp - t < CONN_FAIL_WINDOW]
                        failures[name].append(stamp)
                        _exit_mode = state.get("mode") or "algo"
                        if len(failures[name]) >= CONN_FAIL_LIMIT:
                            failures[name] = []
                            log("连续 {} 次 1001，重启掘金终端".format(CONN_FAIL_LIMIT))
                            restart_terminal()
                            # v22.7：终端重启完成后不等下一个时刻表窗口，15 秒后原地重试；
                            # 12-22 10:30 就是这样连撞 3 次 1001 后一路空转到 14:46。
                            if in_session(now) and (_exit_mode == "risk" or not st.get("algo")):
                                restart_at[name] = time.time() + 15
                                restart_modes[name] = _exit_mode
                                log("{} 终端已重启，15秒后重试 {}".format(name, _exit_mode))
                        else:
                            delay = min(MAX_BACKOFF, 10 * (2 ** min(len(failures[name]) - 1, 3)))
                            restart_at[name] = stamp + delay
                            restart_modes[name] = _exit_mode
                            log("{} 认证/连接失败 1001，{}秒后重试 {}（第{}次）".format(
                                name, delay, _exit_mode, len(failures[name])))
                        continue
                    continue

                if not in_session(now) and not in_auction(now):
                    continue
                if name in restart_at and time.time() >= restart_at[name]:
                    restart_at.pop(name, None)
                    _retry_mode = restart_modes.pop(name, "algo")
                    log("{} 盘中重启策略（{}）".format(name, _retry_mode))
                    running[name] = spawn(task, _retry_mode)
                    continue
                if name in restart_at:
                    continue
                # v6.1：这个账户的心跳文件 45 秒内还在更新（比如 Windows 计划任务 13:00 直接
                # 拉起的 worker）→ 说明已有进程在跑，不要再按时刻表拉一个去撞互斥体。
                # 12-16 13:10 就是这么连撞 5 次、被记成"连续异常退出，今天不再自动重启"的。
                _hb = heartbeat_age(name)
                if _hb is not None and _hb < 45:
                    continue
                mode = due_task(now, task, attempts)
                if mode is None:
                    st = read_state(task["state"])
                    if catchup_due(now, task, st):
                        mode = "algo"
                        log("{} 心跳过期且今日 algo 未完成，直接补拉起".format(name))
                    else:
                        continue
                restart_at.pop(name, None)
                restart_modes.pop(name, None)
                log("{} 到点，拉起 {} 任务".format(name, mode))
                running[name] = spawn(task, mode)

            if past_shutdown(now) and not running and not jobs:
                log("收盘后策略与后台任务已清空，守护进程退出")
                break

            time.sleep(CHECK_SECONDS)
        except Exception:
            log_unhandled("主循环")
            time.sleep(5)
            continue



if __name__ == "__main__":
    try:
        main()
    finally:
        if _PID_OWNER:
            path = os.path.join(LOG_DIR, "runner.pid")
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    if (handle.read() or "").strip() == str(os.getpid()):
                        os.remove(path)
            except Exception:
                pass
