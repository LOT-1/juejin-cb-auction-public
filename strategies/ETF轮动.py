# coding=utf-8
from __future__ import print_function, absolute_import, unicode_literals
from gm.api import *
import time
import numpy as np
import pandas as pd

"""
ETF 动量轮动 · 升级版 v3（2026-12）

池：16 只宽基 / 行业 / 跨境 / 债券 ETF，周频。
选标：20/60 日动量打分 0.4/0.6，站上 60 日线且 r60>0，取前 2 名。
权重：60 日波动率倒数分配，单只上限 65%。
预算：组合年化波动超 22% 整体缩仓。
风控一：沪深300 周线跌破 40 周线 → 全仓国债 ETF。
风控二：沪深300 从 60 日高点回撤超 10% → 同样清仓奔国债（急跌熔断）。
风控三：14:45 收盘前巡检，盘中触发上述任一条当天就清权益，不等下个调仓日。
执行：先卖后买，卖出后等 15 秒再买，避免卖单未成交导致资金不足。

回测（2018-06 ~ 2026-12，成本单边 0.12%）：
  年化 14.0%，最大回撤 -19.4%，夏普 0.87；2024 年后样本外年化 10.7%、回撤 -16.6%。
"""

UNIVERSE = [
    'SHSE.510300', 'SHSE.510500', 'SZSE.159915', 'SHSE.588000',
    'SHSE.512100', 'SHSE.518880', 'SHSE.513100', 'SHSE.511260',
    'SHSE.512880', 'SHSE.512480', 'SHSE.515030', 'SHSE.510880',
    'SHSE.513050', 'SZSE.159920', 'SHSE.512690', 'SHSE.512010',
]
DEFENSIVE = 'SHSE.511260'
BENCH = 'SHSE.510300'

ACCOUNT_ID = '00000006-0000-4000-8000-000000000006'
TAG = '**ST'
HOLD_NUM = 2
TARGET_VOL = 0.22
REGIME_WEEKS = 40
CRASH_DD = 0.10


def init(context):
    context.hold_num = HOLD_NUM
    context.mom_short = 20
    context.mom_long = 60
    context.regime_weeks = REGIME_WEEKS
    context.target_vol = TARGET_VOL
    context.first_run = True
    context.last_rebalance_date = None
    schedule(schedule_func=algo, date_rule='1d', time_rule='09:35:00')
    schedule(schedule_func=algo, date_rule='1d', time_rule='13:05:00')
    schedule(schedule_func=risk_check, date_rule='1d', time_rule='14:45:00')
    print('{} ETF 轮动 v4 启动：{} 标的 · 波动率加权 · {:.0%} 波动预算 · 40 周线 + 10% 急跌熔断 · 14:45 巡检'.format(
        TAG, HOLD_NUM, TARGET_VOL))
    try:
        print('账户校验：持仓 {} 只'.format(len(get_position(account_id=ACCOUNT_ID))))
    except Exception as exc:
        print('账户校验失败:', exc)
    _catch_up(context)


def _in_session(now):
    minutes = now.hour * 60 + now.minute
    return (9 * 60 + 30 <= minutes <= 11 * 60 + 30) or (13 * 60 <= minutes <= 14 * 60 + 55)


def _catch_up(context):
    if context.now.weekday() >= 5:
        return
    if not _in_session(context.now):
        print('非交易时段启动，等待下一个调度点')
        return
    try:
        print('启动补跑，当前时间 {}'.format(context.now.strftime('%H:%M')))
        algo(context)
    except Exception as exc:
        print('启动补跑失败:', exc)


def _price(symbol):
    try:
        tick = current(symbols=symbol)
        if tick and tick[0].get('price'):
            return float(tick[0]['price'])
    except Exception:
        pass
    try:
        bar = history_n(symbol=symbol, frequency='1d', count=1,
                        fields='close', adjust=ADJUST_NONE, df=False)
        if bar:
            return float(bar[-1]['close'])
    except Exception:
        pass
    return None


def _close_df(symbol, count):
    df = history_n(symbol=symbol, frequency='1d', count=count, fields='close,eob',
                   adjust=ADJUST_PREV, fill_missing='Last', df=True)
    if df is None or len(df) < 70:
        return None
    return df


def _risk_state():
    """返回 (是否停手, 周收盘, 40周线, 是否急跌熔断)"""
    df = _close_df(BENCH, 320)
    if df is None:
        return False, 0.0, 0.0, False
    c = df['close'].values.astype(float)
    series = pd.Series(c, index=pd.to_datetime(df['eob'])).resample('W-FRI').last().dropna()
    ma = series.rolling(40).mean().iloc[-1] if len(series) >= 41 else 0.0
    off_ma = bool(len(series) >= 41 and series.iloc[-1] < ma)
    peak60 = float(c[-60:].max())
    crash = bool(peak60 > 0 and c[-1] < peak60 * (1 - CRASH_DD))
    return (off_ma or crash), float(series.iloc[-1]), float(ma), crash


def _weights(picked, closes):
    vols = {}
    for sym in picked:
        s = closes.get(sym)
        if s is None or len(s) < 21:
            vols[sym] = 0.02
            continue
        v = float(s.pct_change().dropna().std() * np.sqrt(252))
        vols[sym] = v if v > 0.001 else 0.02
    inv = {s: 1.0 / v for s, v in vols.items()}
    total = sum(inv.values())
    w = {s: inv[s] / total for s in picked}

    over = sum(max(0.0, w[s] - 0.65) for s in w)
    if over > 0:
        for s in w:
            w[s] = min(w[s], 0.65)
        room = [s for s in w if w[s] < 0.65]
        base = sum(w[s] for s in room)
        for s in room:
            w[s] += over * (w[s] / base if base > 0 else 1.0 / len(room))

    if len(picked) > 1:
        rets = pd.DataFrame({s: closes[s].pct_change() for s in picked}).dropna()
        if len(rets) > 20:
            cov = rets.cov().values * 252
            vec = np.array([w[s] for s in picked])
            pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
            if pv > TARGET_VOL:
                k = TARGET_VOL / pv
                w = {s: v * k for s, v in w.items()}
                print('组合波动 {:.1%} 超预算，缩仓至 {:.0%}'.format(pv, k))
            else:
                print('组合波动 {:.1%}，满仓'.format(pv))
    return w, vols


def _targets(context):
    off, close_hs, ma_hs, crash = _risk_state()
    print('风控：沪深300 周线 {:.3f} / 40周线 {:.3f}{} → {}'.format(
        close_hs, ma_hs, '（急跌熔断触发）' if crash else '', '停手' if off else '正常'))
    if off:
        return [(DEFENSIVE, 1.0)], off

    scored, closes = [], {}
    for symbol in UNIVERSE:
        try:
            df = _close_df(symbol, 120)
            if df is None:
                continue
            c = df['close'].values.astype(float)
            closes[symbol] = pd.Series(c, index=pd.to_datetime(df['eob']))
            r20 = c[-1] / c[-21] - 1
            r60 = c[-1] / c[-61] - 1
            if c[-1] > c[-60:].mean() and r60 > 0:
                scored.append((symbol, 0.4 * r20 + 0.6 * r60))
        except Exception as exc:
            print('计算失败 {}: {}'.format(symbol, exc))

    scored.sort(key=lambda x: x[1], reverse=True)
    print('合格 {} 只：{}'.format(len(scored), ', '.join('%s(%.3f)' % (s, v) for s, v in scored)))

    picked = [s for s, _ in scored[:context.hold_num]]
    if len(picked) < 2 and DEFENSIVE not in picked:
        picked.append(DEFENSIVE)
    if not picked:
        # 一只都不合格时不留现金空转，退到国债等下一轮信号
        print('无合格权益标的，退守 {}'.format(DEFENSIVE))
        return [(DEFENSIVE, 1.0)], off

    w, vols = _weights(picked, closes)
    print('权重：' + ', '.join('%s %.0f%%(波动%.0f%%)' % (s, w[s] * 100, vols.get(s, 0) * 100) for s in picked))
    return [(s, w[s]) for s in picked], off


def _current_weights():
    cash = get_cash(account_id=ACCOUNT_ID)
    nav = float(cash.get('nav') or 0)
    out = {}
    if nav <= 0:
        return out, nav
    for pos in get_position(account_id=ACCOUNT_ID):
        vol = float(pos.get('volume') or 0)
        if vol <= 0:
            continue
        px = _price(pos['symbol']) or float(pos.get('vwap') or 0)
        out[pos['symbol']] = vol * px / nav
    return out, nav


def algo(context):
    now_str = context.now.strftime('%Y-%m-%d')
    today = context.now.date()

    if context.last_rebalance_date == today:
        return
    if not (context.first_run or context.now.weekday() == 0):
        return
    context.first_run = False
    context.last_rebalance_date = today

    targets, off = _targets(context)
    if not targets:
        print('无合格标的，保持空仓')
        return
    target_symbols = [s for s, _ in targets]
    print('{} 目标：{}'.format(now_str, ', '.join('%s %.0f%%' % (s, w * 100) for s, w in targets)))

    held, nav = _current_weights()
    if not held and not off:
        pass
    # 已在目标附近就不动，避免重启后重复下单
    drift = 0.0
    for s in set(list(held) + target_symbols):
        tgt = dict(targets).get(s, 0.0)
        drift = max(drift, abs(held.get(s, 0.0) - tgt))
    if drift < 0.03:
        print('{} 持仓已与目标一致，跳过'.format(now_str))
        return

    sold = []
    for symbol in list(held):
        if symbol in target_symbols:
            continue
        px = _price(symbol)
        if not px:
            print('无法取价，暂不卖 {}'.format(symbol))
            continue
        order_target_percent(symbol=symbol, percent=0, order_type=OrderType_Limit,
                             position_side=PositionSide_Long, price=round(px * 0.99, 3),
                             account=ACCOUNT_ID)
        sold.append(symbol)
        print('{} 调出 {} 参考价 {:.3f}'.format(now_str, symbol, px))

    if sold:
        time.sleep(15)

    for symbol, weight in targets:
        cur = held.get(symbol, 0.0)
        if abs(cur - weight) < 0.02:
            continue
        px = _price(symbol)
        if not px:
            print('无法取价，跳过 {}'.format(symbol))
            continue
        order_target_percent(symbol=symbol, percent=weight, order_type=OrderType_Limit,
                             position_side=PositionSide_Long, price=round(px * 1.005, 3),
                             account=ACCOUNT_ID)
        print('{} 买入 {} 目标 {:.0%}（当前 {:.0%}）参考价 {:.3f}'.format(
            now_str, symbol, weight, cur, px))

    print('{} 调仓完成，风控 {}'.format(now_str, '停手' if off else '正常'))


def risk_check(context):
    """14:45 收盘前巡检：盘中被砸出熔断或跌破周线，当天就撤，不拖到下周。"""
    if context.now.weekday() >= 5:
        return
    try:
        off, close_hs, ma_hs, crash = _risk_state()
    except Exception as exc:
        print('14:45 巡检取数失败: {}'.format(exc))
        return
    if not off:
        return
    held, _ = _current_weights()
    equity = [s for s, w in held.items() if s != DEFENSIVE and w > 0.02]
    if not equity:
        return
    print('14:45 巡检：风控触发（沪深300 {:.3f} / 40周线 {:.3f}{}），清掉 {} 只权益'.format(
        close_hs, ma_hs, '，急跌' if crash else '', len(equity)))
    for symbol in equity:
        px = _price(symbol)
        if not px:
            print('无法取价，暂不卖 {}'.format(symbol))
            continue
        order_target_percent(symbol=symbol, percent=0, order_type=OrderType_Limit,
                             position_side=PositionSide_Long, price=round(px * 0.99, 3),
                             account=ACCOUNT_ID)
        print('盘中撤出 {} 参考价 {:.3f}'.format(symbol, px))
    time.sleep(15)
    px = _price(DEFENSIVE)
    if px:
        order_target_percent(symbol=DEFENSIVE, percent=1.0, order_type=OrderType_Limit,
                             position_side=PositionSide_Long, price=round(px * 1.005, 3),
                             account=ACCOUNT_ID)
        print('转入 {} 参考价 {:.3f}'.format(DEFENSIVE, px))


def on_order_status(context, order):
    if order['status'] == 3:
        print('{} 成交 {} 方向{} 价格{} 数量{}'.format(
            context.now, order['symbol'], order['side'], order['price'], order['volume']))
