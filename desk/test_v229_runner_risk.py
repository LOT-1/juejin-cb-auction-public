# coding=utf-8
"""v22.9 runner 回归：收盘 risk 强平补做窗口放宽到 15 分钟且不越过 14:59。

背景：12-23 电脑 11:42–14:55 离线，01 的 14:45 risk 超过原 8 分钟窗口没有补做。
risk 是幂等强平，晚做优于留仓过夜；但 algo 等其它动作仍维持原 8 分钟窗口。
"""
from __future__ import print_function

import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import runner

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s  %s  %s' % ('PASS' if cond else 'FAIL', name, extra))


def main():
    orig_state, orig_trading = runner.read_state, runner.is_trading_day
    task = {'name': '**ST', 'state': 'unused',
            'timetable': [(9, 35, 'algo'), (13, 5, 'algo'), (14, 45, 'risk')]}
    st_todo = {'date': '2026-12-23', 'algo': True}
    st_done = {'date': '2026-12-23', 'algo': True, 'risk': True}
    runner.is_trading_day = lambda now: True
    try:
        print('\n[1] 01 时间表：14:45 risk 可在 14:54–14:59 补做')
        runner.read_state = lambda path: st_todo
        check('14:44 未到点 -> None',
              runner.due_task(datetime(2026, 12, 23, 14, 44), task, {}) is None)
        check('14:46 到点 -> risk',
              runner.due_task(datetime(2026, 12, 23, 14, 46), task, {}) == 'risk')
        check('14:54 超过旧 8 分钟窗仍补 risk',
              runner.due_task(datetime(2026, 12, 23, 14, 54), task, {}) == 'risk')
        check('14:59 仍在补做窗内',
              runner.due_task(datetime(2026, 12, 23, 14, 59), task, {}) == 'risk')
        check('15:00 收盘即停止补做',
              runner.due_task(datetime(2026, 12, 23, 15, 0), task, {}) is None)
        check('15:05 不补做',
              runner.due_task(datetime(2026, 12, 23, 15, 5), task, {}) is None)

        print('\n[2] risk 已完成不再重复拉起')
        runner.read_state = lambda path: st_done
        check('14:56 risk 已写盘 -> None',
              runner.due_task(datetime(2026, 12, 23, 14, 56), task, {}) is None)

        print('\n[3] 02 时间表：14:56 risk 在 14:56–14:59 有效')
        task2 = {'name': '***ST', 'state': 'unused',
                 'timetable': [(9, 22, 'auction'), (14, 56, 'risk')]}
        runner.read_state = lambda path: {'date': '2026-12-23', 'auction': {'done': True}}
        check('14:55 未到点 -> None',
              runner.due_task(datetime(2026, 12, 23, 14, 55), task2, {}) is None)
        check('14:56 到点 -> risk',
              runner.due_task(datetime(2026, 12, 23, 14, 56), task2, {}) == 'risk')
        check('14:59 可补做',
              runner.due_task(datetime(2026, 12, 23, 14, 59), task2, {}) == 'risk')

        print('\n[4] 非 risk 动作仍按 8 分钟窗口')
        task3 = {'name': '**ST', 'state': 'unused',
                 'timetable': [(13, 5, 'algo'), (14, 45, 'risk')]}
        runner.read_state = lambda path: {'date': '2026-12-23'}
        check('13:13 algo 到点 8 分钟内 -> algo',
              runner.due_task(datetime(2026, 12, 23, 13, 13), task3, {}) == 'algo')
        check('13:14 algo 超 8 分钟 -> None',
              runner.due_task(datetime(2026, 12, 23, 13, 14), task3, {}) is None)

        print('\n[5] 静态接线')
        rs = open(runner.__file__, encoding='utf-8').read()
        check('定义 RISK_GRACE_MINUTES=15',
              'RISK_GRACE_MINUTES = 15' in rs)
        check('risk 补做窗封顶 14:59',
              'RISK_LAST_MINUTE = 14 * 60 + 59' in rs
              and 'end = min(target + RISK_GRACE_MINUTES, RISK_LAST_MINUTE)' in rs)
    finally:
        runner.read_state, runner.is_trading_day = orig_state, orig_trading

    print('\n通过 %d，失败 %d' % (len(PASS), len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())