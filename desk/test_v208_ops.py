# coding=utf-8
"""2026-12-16 夜「全面核验」修掉的两条运维问题回归测试。

1) evolution._nav_stats：净值序列里 12-08 旧纸面账户残留 150.2 万，旧代码只检查
   最后两天有没有跳变，断层藏在序列中间 → 回撤被算成 -37.7%、年化波动 219%
   → 01 被学习层误判 defensive（最多 2 只、每只 9%）。现在从最近一天往回扫，
   遇到相邻两日 >20% 的断层就切断，只统计断层之后的真实净值。
2) main._daily_cache：12-16 15:25 终端已退出，history_n 全抛 GmError 被静默吞掉，
   日志只有"为空"。现在把第一条异常原因写进日志。
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import importlib.util
import json
import os
import sys
import tempfile

EVOLUTION = GM_HOME + r'\evolution.py'

FAIL = []
PASS = []


def check(name, cond, extra=''):
    if cond:
        PASS.append(name)
        print('  ok   %s' % name)
    else:
        FAIL.append(name)
        print('  FAIL %s  %s' % (name, extra))


def load_evolution():
    spec = importlib.util.spec_from_file_location('evolution_probe', EVOLUTION)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    print('【1】_nav_stats 断层切断')
    ev = load_evolution()
    tmp = tempfile.mkdtemp(prefix='evo208_')
    path = os.path.join(tmp, 'nav_history.json')
    legacy = {
        '2026-12-04': {'**ST': 100000000.0},
        '2026-12-08': {'**ST': 1502182.395},
        '2026-12-09': {'**ST': 981279.9948545912},
        '2026-12-10': {'**ST': 979569.1539138498},
        '2026-12-11': {'**ST': 965622.296034825},
        '2026-12-14': {'**ST': 964644.7019521656},
        '2026-12-15': {'**ST': 935571.1947428624},
        '2026-12-16': {'**ST': 935571.1947428624},
    }
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(legacy, fh)
    ev.NAV_HISTORY = path
    nav = ev._nav_stats('**ST')
    check('断层前的 150.2 万被切掉（points=6）', nav['points'] == 6, nav)
    check('回撤 = -4.66%（不是 -37.7%）', abs(nav['drawdown'] + 0.0466) < 0.003, nav)
    check('年化波动落在 12%~30%（不是 219%）', 0.12 < nav['vol'] < 0.30, nav)

    acc = ev.compute_account('01', {'trades': []}, nav)
    # v22.2：01 迁移为 02 v21.5 克隆机，基准参数改为 5 只 / 18% / 止损 -6%
    check('01 不再被误判 defensive（normal/1.0/5 只/18%/止损 -6%）',
          acc['mode'] == 'normal' and acc['risk_scalar'] == 1.0
          and acc['max_pos'] == 5 and abs(acc['max_w'] - 0.18) < 1e-9
          and abs(acc['stop_loss'] + 0.06) < 1e-9, acc)

    path2 = os.path.join(tmp, 'nav_history_reset.json')
    with open(path2, 'w', encoding='utf-8') as fh:
        json.dump({'2026-12-01': {'**ST': 1000000.0},
                   '2026-12-02': {'**ST': 1000000.0},
                   '2026-12-03': {'**ST': 1500000.0}}, fh)
    ev.NAV_HISTORY = path2
    nav2 = ev._nav_stats('**ST')
    check('末尾发生重置（+50%）→ 只取重置后一天', nav2['points'] == 1
          and nav2['drawdown'] == 0.0 and nav2['vol'] == 0.0, nav2)

    print('\n【2】_daily_cache 全失败时日志留原因')
    import test_v184_mm as base
    mod = base.load()
    base_dir = os.path.dirname(os.path.abspath(EVOLUTION))
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)
    import live_feed
    live_feed.cb_universe = lambda n=340: ['SHSE.111024']

    def boom(**kw):
        raise RuntimeError('错误或无效的token')

    mod.history_n = boom
    rows = mod._daily_cache(force=True)
    check('全失败时返回空 dict', rows == {}, rows)
    logtxt = ''
    if os.path.exists(mod.LOG_PATH):
        with open(mod.LOG_PATH, 'r', encoding='utf-8', errors='ignore') as fh:
            logtxt = fh.read()
    check('保留原文"v14 日线指标为空，保留旧缓存"',
          'v14 日线指标为空，保留旧缓存' in logtxt, logtxt[-200:])
    check('写明第一条异常原因', '错误或无效的token' in logtxt, logtxt[-200:])

    print('\n通过 %d，失败 %d' % (len(PASS), len(FAIL)))
    raise SystemExit(1 if FAIL else 0)


if __name__ == '__main__':
    main()