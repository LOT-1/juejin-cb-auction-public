# -*- coding: utf-8 -*-
"""给两个账户的 main.py 加"过热兑现"：卫星持仓近 20 日涨超 25% → 兑现一半转国债。

依据 backtest_v37/v38：样本内 +2.6、样本外 +1.6、成本翻倍后仍 +2.1，
回撤同步改善 1.4~1.8 个点。这是第一条三关全过的结构性改动。
"""
import io

FILES = [r'C:\Users\user\.emgm3\projects\00000003-0000-4000-8000-000000000003\main.py',
         r'C:\Users\user\.emgm3\projects\00000004-0000-4000-8000-000000000004\main.py']

CONST_ANCHOR = "CORE_TOL = 0.03          # 核心内部的再平衡死区"
CONST_NEW = CONST_ANCHOR + """
HEAT_LOOK = 20           # 过热兑现：看近 N 个交易日涨幅
HEAT_THR = 0.25          # 涨幅超过这个数，视为"一致高潮"
HEAT_CUT = 0.50          # 兑现比例（剩下的继续拿）"""

CODE_ANCHOR = """        if freed > 0.01:
            _place(BOND, cur, min(CORE_W * CORE_PARTS[1] + SAT_W, cur + freed), tag=' 止损转国债')
        held, _ = _current_weights()"""

CODE_NEW = CODE_ANCHOR + """

    # 过热兑现：动量腿的固有毛病是只会追、不会在高潮减仓，一段行情吃完之后
    # 往往再把回撤整个吃回去。近 HEAT_LOOK 日涨超 HEAT_THR 就兑现 HEAT_CUT，
    # 那部分转国债——"板块一致高潮是兑现卖点"这句从游资那儿学的，回测过三关。
    held, _ = _current_weights()
    cools = []
    for symbol in satellite:
        if symbol in [s for s, _, _ in stops]:
            continue
        df = _close_df(symbol, HEAT_LOOK + 5)
        if df is None or len(df) < HEAT_LOOK + 1:
            continue
        try:
            r = float(df['close'].iloc[-1]) / float(df['close'].iloc[-1 - HEAT_LOOK]) - 1.0
        except Exception:
            continue
        if r > HEAT_THR:
            cools.append((symbol, r))
    if cools:
        freed_heat = 0.0
        for symbol, r in cools:
            w = held.get(symbol, 0.0)
            if w <= STOP_MIN_W:
                continue
            part = w * HEAT_CUT
            print('过热兑现：{} 近{}日 {:+.1%} > {:.0%}，减 {:.1%}'.format(
                symbol, HEAT_LOOK, r, HEAT_THR, part))
            _place(symbol, w, w - part, tag=' 过热兑现')
            freed_heat += part
            time.sleep(SLICE_GAP)
        if freed_heat > 0.01:
            time.sleep(WAIT_FILL)
            cur = _current_weights()[0].get(BOND, 0.0)
            _place(BOND, cur, cur + freed_heat, tag=' 兑现转国债')
        held, _ = _current_weights()"""


def patch(path):
    with io.open(path, encoding='utf-8') as f:
        t = f.read()
    if 'HEAT_THR' in t:
        print('已存在，跳过 %s' % path)
        return
    assert CONST_ANCHOR in t, '常量锚点没找到'
    assert CODE_ANCHOR in t, '代码锚点没找到'
    t = t.replace(CONST_ANCHOR, CONST_NEW, 1).replace(CODE_ANCHOR, CODE_NEW, 1)
    with io.open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(t)
    print('已打补丁 %s' % path)


if __name__ == '__main__':
    for p in FILES:
        patch(p)
