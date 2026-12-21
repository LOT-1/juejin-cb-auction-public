# -*- coding: utf-8 -*-
"""v18.8：把 A 段进场从集合竞价挪到连续竞价。

证据（2026-12-11 收盘后核实）：
  柜台 /v3/account-trade/orders/<account> 权威记录
    01 **ST  09:35:05 下的 5 笔股票单 → 5/5 Filled，0~25 秒内成交
    02 ***ST 09:23:30 下的 8 笔转债单 → 8/8 Canceled，filled=0
  全部历史日志里没有一条"成交>0"的记录 —— 02 建仓至今一笔未成。
  结论：集合竞价时点挂单在本柜台不产生成交，连续竞价正常。与策略参数、费率、
  版本、迁移都无关。

改动：SEND_AT 09:25:05 → 09:30:05；SEND_LAST 09:30:00 → 09:31:30；
      CANCEL_AT 09:30:20 → 09:33:00；PLAN_B_AT 09:30:02 → 09:31:30；
      PLAN_B_CANCEL 09:30:50 → 09:34:00；TAG v18.7 → v18.8。
"""
import io
import os
import shutil
import sys

PROJ = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001'
MAIN = os.path.join(PROJ, 'main.py')
BASE = r'C:\Users\user\掘金'
LA = os.path.join(BASE, 'live_accounts.py')
DESK = os.path.join(BASE, 'desk')

NEW = {
    'SEND_AT': 'SEND_AT = 9 * 3600 + 30 * 60 + 5      # v18.8：09:25→09:30:05，进连续竞价（09:25 竞价单本柜台不成交）',
    'SEND_LAST': 'SEND_LAST = 9 * 3600 + 31 * 60 + 30   # v18.8：发单截止 09:31:30',
    'CANCEL_AT': 'CANCEL_AT = 9 * 3600 + 33 * 60        # v18.8：撤残余 09:33:00，给足撮合时间',
    'PLAN_B_AT': 'PLAN_B_AT = 9 * 3600 + 31 * 60 + 30   # v18.8：Plan B 现场定价 09:31:30',
    'PLAN_B_CANCEL': 'PLAN_B_CANCEL = 9 * 3600 + 34 * 60  # v18.8：Plan B 撤单 09:34:00',
}


def patch_main():
    shutil.copy2(MAIN, MAIN + '.bak_20261211_v187pre_v188')
    src = io.open(MAIN, encoding='utf-8').read()
    lines = src.split('\n')
    hit = {}
    for i, ln in enumerate(lines):
        st = ln.strip()
        for k in NEW:
            if st.startswith(k + ' ='):
                lines[i] = NEW[k]
                hit[k] = hit.get(k, 0) + 1
        if st.startswith('TAG = '):
            lines[i] = "TAG = '***ST-v18.8'"
            hit['TAG'] = hit.get('TAG', 0) + 1
    out = '\n'.join(lines)
    io.open(MAIN, 'w', encoding='utf-8', newline='\n').write(out)
    print('main.py 替换命中:', hit)
    assert all(v == 1 for v in hit.values()) and len(hit) == 6, '替换不完整'
    return out


def patch_la():
    shutil.copy2(LA, LA + '.bak_20261211_v187')
    s = io.open(LA, encoding='utf-8').read()
    assert s.count("tag='***ST-v18.7'") == 1, 'tag 锚点不唯一'
    s = s.replace("tag='***ST-v18.7'", "tag='***ST-v18.8'")
    anchor = "回撤 -3.41%。'"
    assert s.count(anchor) == 1, '策略文本锚点不唯一'
    add = ("回撤 -3.41%。【v18.8 进场改到连续竞价，12-11 核实】"
           "柜台委托记录：01 的 5 笔股票单 09:35:05 发出、5/5 Filled（0~25 秒成交）；"
           "02 的 8 笔转债单 09:23:30 发出、8/8 Canceled、filled=0；全部历史日志无一条「成交>0」——"
           "02 建仓至今一笔未成。根因是 02 所有单都挂在本柜台不撮合的集合竞价时段，且 v16.1 在 09:25:03 就自行撤单。"
           "v18.8 把 SEND_AT 从 09:25:05 改到 09:30:05，选券价与限价改用 09:30 实时价（限价=现价×1.005，"
           "与 01 已验证的成交路径完全一致），CANCEL_AT 09:30:20→09:33:00 给足撮合时间，"
           "SEND_LAST→09:31:30、PLAN_B_AT→09:31:30、PLAN_B_CANCEL→09:34:00。"
           "这一改也让实盘进场价与回测口径（09:30 开盘价买入、11:24 卖出）对齐，此前用 09:25 指示价属于执行错位。'")
    s = s.replace(anchor, add)
    io.open(LA, 'w', encoding='utf-8', newline='\n').write(s)
    print('live_accounts.py 已改 v18.8')


def patch_tests():
    edits = [
        (os.path.join(DESK, 'test_v180_sizing.py'),
         [("mod.TAG in ('***ST-v18.0', '***ST-v18.1', '***ST-v18.2', '***ST-v18.5', '***ST-v18.7')",
           "mod.TAG in ('***ST-v18.0', '***ST-v18.1', '***ST-v18.2', '***ST-v18.5', '***ST-v18.7', '***ST-v18.8')"),
          ("check('09:25:05 开始等开盘', mod.SEND_AT == 9 * 3600 + 25 * 60 + 5, mod.SEND_AT)",
           "check('09:30:05 连续竞价进场', mod.SEND_AT == 9 * 3600 + 30 * 60 + 5, mod.SEND_AT)"),
          ("check('09:30:20 撤残余', mod.CANCEL_AT == 9 * 3600 + 30 * 60 + 20, mod.CANCEL_AT)",
           "check('09:33:00 撤残余', mod.CANCEL_AT == 9 * 3600 + 33 * 60, mod.CANCEL_AT)")]),
        (os.path.join(DESK, 'test_v181_grid.py'),
         [("check('版本号 v18.7', mod.TAG == '***ST-v18.7', mod.TAG)",
           "check('版本号 v18.8', mod.TAG == '***ST-v18.8', mod.TAG)")]),
        (os.path.join(DESK, 'test_v184_mm.py'),
         [("check('版本号 v18.7', mod.TAG == '***ST-v18.7', mod.TAG)",
           "check('版本号 v18.8', mod.TAG == '***ST-v18.8', mod.TAG)")]),
        (os.path.join(DESK, 'test_v188_sr.py'),
         [("check('版本号 v18.7', mod.TAG == '***ST-v18.7', mod.TAG)",
           "check('版本号 v18.8', mod.TAG == '***ST-v18.8', mod.TAG)")]),
    ]
    for path, pairs in edits:
        s = io.open(path, encoding='utf-8').read()
        for old, new in pairs:
            assert s.count(old) == 1, '锚点不唯一 {} :: {}'.format(os.path.basename(path), old[:40])
            s = s.replace(old, new)
        io.open(path, 'w', encoding='utf-8', newline='\n').write(s)
        print('已更新', os.path.basename(path))


if __name__ == '__main__':
    patch_main()
    patch_la()
    patch_tests()
    print('OK')
