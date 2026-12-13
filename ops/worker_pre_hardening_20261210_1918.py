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


def main():
    name, strategy_id, project = sys.argv[1], sys.argv[2], sys.argv[3]
    mode = sys.argv[4] if len(sys.argv) > 4 else 'algo'
    os.environ['BF_MODE'] = mode
    os.makedirs(LOG_DIR, exist_ok=True)
    beat = _beat_path(name)

    stop_event = threading.Event()
    threading.Thread(target=_heartbeat, args=(beat, stop_event), daemon=True).start()

    print("== 启动 {} strategy={} mode={} ==".format(name, strategy_id, mode), flush=True)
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
