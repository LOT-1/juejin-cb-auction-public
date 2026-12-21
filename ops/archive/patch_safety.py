# -*- coding: utf-8 -*-
"""给两个账户加两道安全闸（不改任何收益逻辑）：

 1) 行情新鲜度：最后一根日线必须至少到上一个交易日。掘金断线时 history_n
    会静默返回旧数据，拿旧价算目标会把仓位下错方向，而且日志上完全看不出来。
 2) 账户熔断：净值较上一次运行时跌超 5%，当天不再自动下单，等人工确认。
    只拦 algo（调仓），不拦 14:45 巡检——急跌时更需要减仓，不是更需要停手。
"""
import io
import sys

FILES = [r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py',
         r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py']

GUARDS = '''

# ---------- 安全闸 ----------

def _data_fresh():
    """行情新鲜度：最后一根日线至少要覆盖上一个交易日。
    断线时掘金会静默返回几周前的数据，不检查就会按旧价下单。"""
    try:
        if CAL_DIR not in sys.path:
            sys.path.insert(0, CAL_DIR)
        from trading_calendar import prev_trading_day
        want = prev_trading_day(datetime.now().date())
    except Exception as exc:
        print('交易日历不可用（{}），跳过新鲜度校验'.format(exc))
        return True, ''
    df = _close_df(BENCH, 60)
    if df is None or not len(df):
        return False, '基准 {} 取不到日线'.format(BENCH)
    last = pd.to_datetime(df['eob'].iloc[-1]).date()
    if last < want:
        return False, '行情停在 {}，应至少到 {}'.format(last, want)
    return True, ''


def _nav_guard():
    """账户熔断：净值较上次记录跌超 5%，当天不再自动调仓。"""
    state = _load_state()
    try:
        ref = float(state.get('nav_ref') or 0)
    except Exception:
        ref = 0.0
    nav = _nav()
    if ref > 0 and nav > 0 and nav < ref * 0.95:
        return False, '净值 {:.0f} 较上次 {:.0f} 跌 {:.1%}'.format(nav, ref, nav / ref - 1)
    return True, ''
'''


def patch(path):
    with io.open(path, encoding='utf-8') as f:
        text = f.read()

    if '_data_fresh' in text:
        print('已打过补丁，跳过 %s' % path)
        return True

    anchor = ("def _in_session(now):\n"
              "    minutes = now.hour * 60 + now.minute\n"
              "    return (9 * 60 + 30 <= minutes <= 11 * 60 + 30) or (13 * 60 <= minutes <= 14 * 60 + 55)\n")
    if text.count(anchor) != 1:
        print('锚点 A 异常 %d: %s' % (text.count(anchor), path))
        return False
    text = text.replace(anchor, anchor + GUARDS)

    anchor_b = ("    if not _is_trading_day(context.now):\n"
                "        print('{} 非交易日，不调仓'.format(now_str))\n"
                "        return\n")
    if text.count(anchor_b) != 1:
        print('锚点 B 异常 %d: %s' % (text.count(anchor_b), path))
        return False
    text = text.replace(anchor_b, anchor_b +
                        "\n    fresh, why = _data_fresh()\n"
                        "    if not fresh:\n"
                        "        print('【闸】行情不新鲜，拒绝调仓：{}'.format(why))\n"
                        "        _save_state(date=str(today), algo=False, blocked=why)\n"
                        "        return\n"
                        "    ok_nav, why_nav = _nav_guard()\n"
                        "    if not ok_nav:\n"
                        "        print('【闸】触发账户熔断，今日不再调仓：{}'.format(why_nav))\n"
                        "        _save_state(date=str(today), algo=False, blocked=why_nav)\n"
                        "        return\n"
                        "    _save_state(nav_ref=round(_nav(), 2))\n")

    anchor_c = ("    today = str(context.now.date())\n"
                "    state = _load_state()\n")
    if text.count(anchor_c) != 1:
        print('锚点 C 异常 %d: %s' % (text.count(anchor_c), path))
        return False
    text = text.replace(anchor_c, anchor_c +
                        "    fresh, why = _data_fresh()\n"
                        "    if not fresh:\n"
                        "        print('【闸】行情不新鲜，跳过巡检：{}'.format(why))\n"
                        "        _save_state(risk=False, blocked=why)\n"
                        "        return\n")

    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    print('已打补丁 %s' % path)
    return True


if __name__ == '__main__':
    for p in FILES:
        if not patch(p):
            sys.exit(1)
