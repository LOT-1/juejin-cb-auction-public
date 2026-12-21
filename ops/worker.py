# -*- coding: utf-8 -*-
"""单个仿真账户的策略进程：连本地掘金终端，按策略实时交易。

除跑策略外，每 30 秒往 logs/heartbeat_<账户>.txt 写一次时间戳。
runner 靠它区分"进程还活着"和"连接已经死了"——今天下午就是进程在、
账户连接被重建掉的那几十分钟，肉眼完全看不出来。
"""
import os
import sys
import threading
import time
import traceback
from datetime import datetime

from gm.api import *

TOKEN = "REDACTED_EMGM_TOKEN"
BASE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE, "logs")
if BASE not in sys.path:
    sys.path.insert(0, BASE)
try:
    from gm_atexit_guard import install_exit_code_guard as _install_exit_guard
    _install_exit_guard()
except Exception:
    pass


def _beat_path(name):
    """心跳文件路径统一从 live_accounts 取，runner 读的是同一个。"""
    try:
        from live_accounts import BY_NAME
        if name in BY_NAME:
            return BY_NAME[name]["heartbeat"]
    except Exception:
        pass
    return os.path.join(LOG_DIR, "heartbeat_{}.txt".format(name.replace("*", "star")))


def _heartbeat(path, stop):
    tmp = path + ".tmp"
    while not stop.is_set():
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            os.replace(tmp, path)
        except Exception:
            pass
        stop.wait(30)


def _expected_tag(name):
    try:
        from live_accounts import BY_NAME
        return (BY_NAME.get(name) or {}).get('tag')
    except Exception:
        return None


def _account_field(name, key):
    try:
        from live_accounts import BY_NAME
        return (BY_NAME.get(name) or {}).get(key)
    except Exception:
        return None


def _file_tag(path):
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as handle:
            for line in handle:
                if line.startswith('TAG'):
                    return line.split('=', 1)[1].strip().strip("'\"")
    except Exception:
        pass
    return None


def main():
    name, strategy_id, project = sys.argv[1], sys.argv[2], sys.argv[3]
    mode = sys.argv[4] if len(sys.argv) > 4 else 'algo'
    os.environ['BF_MODE'] = mode
    # 02 / 01 策略的日志目录分别取 CB2_LOG_DIR、BF01_LOG_DIR，缺省会落回各自写死的
    # 旧工作区。生产必须统一写到 掘金\logs，否则状态/竞价审计/停手开关与守护、体检、
    # 取证各看一边。测试脚本自带的同名变量优先级更高，不受这两行影响。
    os.environ.setdefault('CB2_LOG_DIR', LOG_DIR)
    os.environ.setdefault('BF01_LOG_DIR', LOG_DIR)
    # v22.2：同一套转债主引擎跑在 01/02 两个账户时，用清单里的 ns 给
    # 状态/日志/审计/心跳命名空间隔离；未配置 ns 的账户不继承残留环境变量。
    ns = _account_field(name, 'ns')
    if ns:
        os.environ['CB2_NS'] = str(ns)
    else:
        os.environ.pop('CB2_NS', None)
    os.makedirs(LOG_DIR, exist_ok=True)
    beat = _beat_path(name)

    # 版本闸：12-10 14:09 有一个 v72 旧进程和 v74 同时在同一账户上跑，
    # 重复下单、状态文件互相覆盖。工程目录里的 main.py 版本对不上清单就不许起。
    expect = _expected_tag(name)
    actual = _file_tag(os.path.join(project, 'main.py'))
    if expect and actual and expect != actual:
        print("== 拒绝启动 {}：main.py 版本 {} 与清单 {} 不一致 ==".format(
            name, actual, expect), flush=True)
        sys.exit(9)

    stop_event = threading.Event()
    threading.Thread(target=_heartbeat, args=(beat, stop_event), daemon=True).start()

    print("== 启动 {} strategy={} mode={} pid={} ppid={} ==".format(
        name, strategy_id, mode, os.getpid(), os.getppid()), flush=True)
    print("== 工程 {} TAG {} ==".format(project, actual or '未知'), flush=True)
    os.chdir(project)
    sys.path.insert(0, project)

    code = 0
    try:
        run(strategy_id=strategy_id, filename="main.py", mode=MODE_LIVE, token=TOKEN)
    except SystemExit as exc:
        # 策略自己收工（stop() 走 sys.exit(2)）不是故障
        code = exc.code if isinstance(exc.code, int) else 0
        print("策略主动结束，code={}".format(code), flush=True)
    except Exception as exc:
        text = str(exc)
        print("run 异常: {}".format(text), flush=True)
        if not text.strip():
            traceback.print_exc()
        code = 1001 if "1001" in text else 2
    finally:
        stop_event.set()
        try:
            os.remove(beat)
        except Exception:
            pass

    print("== 退出 {} code={} ==".format(name, code), flush=True)
    sys.exit(code)


if __name__ == "__main__":
    main()
