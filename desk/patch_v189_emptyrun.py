# -*- coding: utf-8 -*-
"""v18.9：修掉「空跑也把全天标成完成」这个静默杀手，外加两处收口。

1) main.py `_manage_exits` 结尾原来无条件写 state['algo']=True。
   12-11 实盘：02 的空仓进程 09:30:04 退出，写下 algo=True/algo_at=09:30，
   于是 runner 的 09:35 / 10:30 / 13:10 三个窗口全部被判"今天做过了"而跳过，
   下午的触价网一次都没跑。改为只有跑到 DONE_HM（11:29）之后才记完成。

2) 审计行补一个 filled 布尔量。原来不管成没成交都写 kind='fill'，
   只能靠 fill_vol=0 自己判断，极易被误读成"8 笔成交"。

3) runner 的 02 单进程超时 19800 秒（09:22+5h30m=14:52）短于策略自己的
   LOOP_END 14:55，会被提前砍掉；放到 20400（5h40m）。
"""
import io
import os
import shutil

PROJ = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001'
MAIN = os.path.join(PROJ, 'main.py')
BASE = r'C:\Users\user\掘金'
RUNNER = os.path.join(BASE, 'runner.py')
LA = os.path.join(BASE, 'live_accounts.py')
DESK = os.path.join(BASE, 'desk')

OLD_TAIL = """    state['algo'] = True
    state['algo_at'] = _now().strftime('%H:%M')
    _save(state)
    _log('v14 退出 持仓{}只'.format(len(_positions())))"""

NEW_TAIL = """    # v18.9：只有真跑到上午收盘之后，才把「今日 algo」记成完成。
    # 原来无条件写，12-11 的空仓进程在 09:30:04 退出时也写了 algo=True，
    # runner 的 09:35 / 10:30 / 13:10 三个窗口因此全被判"今天做过了"而跳过，
    # 下午的触价网一次都没跑。空跑不记完成，留给下一个窗口再试。
    if _hm() >= DONE_HM:
        state['algo'] = True
        state['algo_at'] = _now().strftime('%H:%M')
        _save(state)
        _log('v14 退出 持仓{}只'.format(len(_positions())))
    else:
        _log('v18.9 早退（{:.0f} 分，未到 11:29），不记今日完成，留给下个窗口'.format(_hm()))"""

OLD_AUDIT = """                        'fill_px': px if vol > 0 else None, 'fill_vol': vol,"""
NEW_AUDIT = """                        'fill_px': px if vol > 0 else None, 'fill_vol': vol,
                        'filled': bool(vol > 0),"""


def patch_main():
    shutil.copy2(MAIN, MAIN + '.bak_20261212_v188pre')
    s = io.open(MAIN, encoding='utf-8').read()
    assert s.count(OLD_TAIL) == 1, '退出尾部锚点不唯一'
    s = s.replace(OLD_TAIL, NEW_TAIL)
    assert s.count(OLD_AUDIT) == 1, '审计锚点不唯一'
    s = s.replace(OLD_AUDIT, NEW_AUDIT)
    assert s.count("TAG = '***ST-v18.8'") == 1
    s = s.replace("TAG = '***ST-v18.8'", "TAG = '***ST-v18.9'")
    io.open(MAIN, 'w', encoding='utf-8', newline='\n').write(s)
    print('main.py -> v18.9')


def patch_runner():
    shutil.copy2(RUNNER, RUNNER + '.bak_20261212_timeout')
    s = io.open(RUNNER, encoding='utf-8').read()
    old = '        "timeout": 19800,'
    assert s.count(old) == 1, 'runner timeout 锚点不唯一'
    s = s.replace(old, '        # v18.9：09:22+5h40m=15:02，覆盖策略自己的 LOOP_END(14:55)，不再提前砍\n'
                       '        "timeout": 20400,')
    io.open(RUNNER, 'w', encoding='utf-8', newline='\n').write(s)
    print('runner.py timeout -> 20400')


def patch_la():
    shutil.copy2(LA, LA + '.bak_20261212_v188')
    s = io.open(LA, encoding='utf-8').read()
    assert s.count("tag='***ST-v18.8'") == 1
    s = s.replace("tag='***ST-v18.8'", "tag='***ST-v18.9'")
    anchor = "此前用 09:25 指示价属于执行错位。'"
    assert s.count(anchor) == 1, '策略文本锚点不唯一'
    s = s.replace(anchor,
                  "此前用 09:25 指示价属于执行错位。"
                  "【v18.9 修掉空跑污染日程】12-11 复盘发现 02 的空仓进程 09:30:04 退出时写下 "
                  "algo=True/algo_at=09:30，runner 的 09:35 / 10:30 / 13:10 三个窗口全被判「今天做过了」而跳过，"
                  "下午触价网一次都没跑。改成只有跑到 DONE_HM(11:29) 之后才记完成，空跑留给下个窗口重试；"
                  "审计行补 filled 布尔量，避免把 kind='fill' 误读成成交；runner 单进程超时 19800→20400 秒，"
                  "不再在 14:52 提前砍掉跑到 14:55 的进程。'")
    io.open(LA, 'w', encoding='utf-8', newline='\n').write(s)
    print('live_accounts.py -> v18.9')


def patch_tests():
    files = ['test_v180_sizing.py', 'test_v181_grid.py', 'test_v184_mm.py', 'test_v188_sr.py']
    for fn in files:
        p = os.path.join(DESK, fn)
        s = io.open(p, encoding='utf-8').read()
        s = s.replace("mod.TAG == '***ST-v18.8'", "mod.TAG == '***ST-v18.9'")
        s = s.replace("mod.TAG == '***ST-v18.7'", "mod.TAG == '***ST-v18.9'")
        s = s.replace("'***ST-v18.7', '***ST-v18.8')", "'***ST-v18.7', '***ST-v18.8', '***ST-v18.9')")
        s = s.replace("check('版本号 v18.8'", "check('版本号 v18.9'")
        io.open(p, 'w', encoding='utf-8', newline='\n').write(s)
        print('更新', fn)
    # 追加：空跑不得记完成的静态守卫
    p = os.path.join(DESK, 'test_v188_sr.py')
    s = io.open(p, encoding='utf-8').read()
    if 'v18.9 空跑守卫' not in s:
        s += """

# ---- v18.9 空跑守卫：早退不得写 algo=True ----
import io as _io
_src = _io.open(r'C:\\Users\\27939\\.emgm3\\projects\\00000001-0000-4000-8000-000000000001\\main.py',
                encoding='utf-8').read()
check('v18.9 空跑守卫（algo 只在 DONE_HM 之后才记）',
      "if _hm() >= DONE_HM:" in _src and "v18.9 早退" in _src, '缺失')
check('v18.9 审计 filled 标记', "'filled': bool(vol > 0)" in _src, '缺失')
"""
        io.open(p, 'w', encoding='utf-8', newline='\n').write(s)
        print('test_v188_sr.py 追加空跑守卫')


if __name__ == '__main__':
    patch_main()
    patch_runner()
    patch_la()
    patch_tests()
    print('OK')
