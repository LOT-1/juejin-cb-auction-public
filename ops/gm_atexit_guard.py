# coding: utf-8
"""让脚本的真实退出码不被掘金 gm.api 的 atexit 钩子抹成 0。

背景：gm/api/__init__.py 在导入时注册了 atexit.register(exit_handler)，
而 exit_handler 直接调用 os._exit(0)。因此任何导入 gm.api 的 Python 进程，
无论 sys.exit(2) 还是未捕获异常，父进程看到的 returncode 都是 0：
  - preflight.py 文档约定“退出码 = FAIL 项数”，实际永远为 0；
  - cb_preheat.py 失败时 return 2，runner 却记“生成完成”；
  - worker.py 的 code=1001 / code=9 传不到 runner，1001 终端自愈分支从未生效。

这里不删除 gm 的钩子、也不改变其 os._exit 强制退出语义（避免 C SDK 清理卡死），
而是在 gm 之后注册一个 atexit 回调：atexit 按 LIFO 先执行本回调，记录 sys.exit
的实参或未捕获异常，冲刷 stdout/stderr 后用真实 os._exit(code) 结束进程。
"""
import atexit
import os
import sys

_INSTALLED = False
_REAL_SYS_EXIT = sys.exit
_REAL_EXCEPTHOOK = sys.excepthook
_REAL_OS_EXIT = os._exit
_STATE = {"code": None}


def _coerce_code(code):
    if code is None:
        return 0
    if isinstance(code, bool):
        return int(code)
    if isinstance(code, int):
        return code
    return 1


def _wrapped_exit(code=0):
    _STATE["code"] = _coerce_code(code)
    return _REAL_SYS_EXIT(code)


def _wrapped_excepthook(exc_type, exc_value, exc_tb):
    _STATE["code"] = 1
    return _REAL_EXCEPTHOOK(exc_type, exc_value, exc_tb)


def _final_exit():
    code = _STATE["code"] if _STATE["code"] is not None else 0
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    _REAL_OS_EXIT(int(code))


def install_exit_code_guard():
    """安装真实退出码守卫；重复调用幂等。返回是否已安装。"""
    global _INSTALLED, _REAL_EXCEPTHOOK
    if _INSTALLED:
        return True
    try:
        import gm.api as _gm_api  # noqa: F401  先让 gm 注册它自己的 exit_handler
        _ = _gm_api
    except Exception:
        pass
    _REAL_EXCEPTHOOK = sys.excepthook
    sys.exit = _wrapped_exit
    sys.excepthook = _wrapped_excepthook
    atexit.register(_final_exit)
    _INSTALLED = True
    return True