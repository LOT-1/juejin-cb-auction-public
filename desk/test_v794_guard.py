# coding=utf-8
"""v79.4 回归：01 进攻盘的两个停摆 bug。

12-15 09:35 起 01 再没交易过（12-15 全天、12-16 上午），两处原因：
  1) v79.3 的 _log_once 里写了 `_sec()` —— 02 有这个函数、01 没有。
     情绪闸第一次触发（日志节流）就 NameError，gm 回调吞掉异常后
     进程以 code=0 退出，runner 当成正常结束。
  2) 跨日复位用 state = {...} 重建了 state，但落盘是 `_save(**state)`
     = 读旧文件再 update：昨天 14:55 写下的 algo/risk=True 原样留到今天，
     runner.due_task 看到 date==今天 且 algo==True 就认为今天跑完了，
     13:05 / 14:45 窗口全跳过，盘中崩了也不会被重启。

测试：
  【1】01 main.py 没有未定义全局名字（symtable 扫描，gm.api 星号导入兜底）
  【2】TAG == **ST-v79.5
  【3】跨日复位之后显式清掉 algo/risk/algo_at
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

MAIN01 = EMGM3_HOME + r'\projects\00000002-0000-4000-8000-000000000002\main.py'

FAIL = []


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


def main():
    src = io.open(MAIN01, encoding='utf-8').read()

    print('\n【1】未定义名字扫描')
    try:
        import check_undefined
        bad = check_undefined.check(MAIN01)
    except Exception as exc:  # noqa: BLE001
        bad = [('import-fail', str(exc), 0)]
    check('01 无未定义全局名字', not bad, bad)
    check('_log_once 不再引用 _sec', 'now = _sec()' not in src)
    check('_log_once 用 time.time()', 'now = time.time()' in src)

    print('\n【2】版本')
    check('TAG == **ST-v79.5', "TAG = '**ST-v79.5'" in src)

    print('\n【3】跨日复位清 algo/risk 标记')
    check('跨日显式清标记', "_save(algo=False, risk=False, algo_at='')" in src)

    # 复位块里 _save(**state) 之后必须紧跟清标记那一行
    i = src.find("if state.get('date') != today:")
    seg = src[i:i + 900] if i >= 0 else ''
    check('清标记紧跟 _save(**state) 之后', "_save(**state)" in seg and
          "_save(algo=False, risk=False, algo_at='')" in seg)

    print('\n' + ('=' * 30))
    if FAIL:
        print('有失败项（%d 项失败）' % len(FAIL))
        for n in FAIL:
            print('  - ' + n)
        sys.exit(1)
    print('全部通过')


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()