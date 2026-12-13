# -*- coding: utf-8 -*-
"""两个掘金仿真账户的部署审计：逐条比对，确认升级真的落到了两个盘上。

只读取，不改动。输出一份可直接看的对照表。
"""
import io
import re

A = r'C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py'   # **ST
B = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'   # ***ST

KEYS = ["ACCOUNT_ID", "TAG", "STATE_PATH", "CORE_W", "CORE_PARTS", "RISK_ASSET", "BOND",
        "GOLD", "HOLD_NUM", "TARGET_VOL", "REGIME_WEEKS", "CRASH_DD", "GRADED_BAND",
        "STOP_MA", "MAX_CORR", "CAPACITY_MAX", "DRIFT_TOL", "CORE_TOL", "HEAT_LOOK",
        "HEAT_THR", "HEAT_CUT", "ENTRY_UP", "SLICE_MAX", "SLICE_GAP", "MAX_STEPS"]

FEATURES = [
    ("核心+卫星双引擎", "SAT_W = 1.0 - CORE_W"),
    ("黄金腿", "GOLD = 'SHSE.518880'"),
    ("52 周线连续仓位", "GRADED_BAND"),
    ("急跌熔断", "CRASH_DD"),
    ("相关性闸门", "MAX_CORR"),
    ("40 日线止损", "STOP_MA"),
    ("容量闸", "CAPACITY_MAX"),
    ("拆单执行", "SLICE_MAX"),
    ("行情新鲜度闸", "def _data_fresh"),
    ("入场四确认", "ENTRY_UP = 4"),
    ("红利腿趋势闸", "_core_risk_on"),
    ("账户熔断闸", "def _nav_guard"),
    ("过热兑现", "HEAT_THR"),
    ("14:45 巡检", "def risk_check"),
]


def read(p):
    with io.open(p, encoding='utf-8') as f:
        return f.read()


def const(t, key):
    m = re.search(r'^%s\s*=\s*(.+?)\s*(#.*)?$' % key, t, re.M)
    return m.group(1).strip() if m else '—'


def main():
    ta, tb = read(A), read(B)
    print("%-14s %-34s %-34s %s" % ("常量", "01 进攻（100 万）", "02 稳健（100 万）", ""))
    print("-" * 96)
    INTENT = ('ACCOUNT_ID', 'TAG', 'STATE_PATH', 'CORE_W', 'CORE_PARTS',
              'RISK_GATE_MA', 'TARGET_VOL')
    for k in KEYS:
        va, vb = const(ta, k), const(tb, k)
        flag = '' if va == vb else '← 有意不同' if k in INTENT else '⚠ 不一致'
        print("%-14s %-34s %-34s %s" % (k, va[:34], vb[:34], flag))

    print("\n功能部署：")
    print("-" * 96)
    for name, needle in FEATURES:
        print("%-18s %-12s %-12s" % (name, '有' if needle in ta else '缺', '有' if needle in tb else '缺'))

    # 除 4 个身份常量外，正文是否一致
    def body(t):
        lines = []
        for ln in t.splitlines():
            if re.match(r'^(ACCOUNT_ID|TAG|STATE_PATH|CORE_W)\s*=', ln):
                continue
            lines.append(ln)
        return lines

    ba, bb = body(ta), body(tb)
    diff = [(i, x, y) for i, (x, y) in enumerate(zip(ba, bb)) if x != y]
    print("\n正文比对（已排除 4 个身份常量）：%d 行，差异 %d 行" % (len(ba), len(diff)))
    for i, x, y in diff[:10]:
        print("  L%d\n    **ST : %s\n    ***ST: %s" % (i + 1, x.strip()[:70], y.strip()[:70]))

    print("\n行数：**ST %d，***ST %d" % (len(ta.splitlines()), len(tb.splitlines())))


if __name__ == '__main__':
    main()

