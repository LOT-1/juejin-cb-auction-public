# coding=utf-8
from __future__ import print_function, absolute_import, unicode_literals
from gm.api import *
import numpy as np

"""
超跌反弹（周频 + 每日风控）
池：20 只中大盘股。用收盘价相对 20 日均线的 z 分数衡量偏离，
z <= -1.5 视为超跌，按 z 从低到高取 3 只，各 30% 仓位；
z 回到 -0.2 以上或持有满 14 个自然日即止盈离场；单票回撤 10% 止损。
"""

POOL = [
    'SHSE.600009', 'SHSE.600031', 'SHSE.600048', 'SHSE.600104',
    'SHSE.600196', 'SHSE.600309', 'SHSE.600438', 'SHSE.600585',
    'SHSE.601088', 'SHSE.601211', 'SHSE.601601', 'SHSE.601668',
    'SZSE.000002', 'SZSE.000063', 'SZSE.000333', 'SZSE.000651',
    'SZSE.002027', 'SZSE.002142', 'SZSE.300059', 'SZSE.300124',
]


def init(context):
    context.hold_num = 3
    context.lookback = 20
    context.z_buy = -1.5
    context.z_exit = -0.2
    context.weight = 0.30
    context.stop_loss = 0.10
    context.max_hold_days = 14
    context.first_run = True
    context.entry = {}
    schedule(schedule_func=algo, date_rule='1d', time_rule='09:35:00')
    print('超跌反弹启动，股票池 {} 只'.format(len(POOL)))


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


def _zscore(symbol, end_time, count):
    bars = history_n(symbol=symbol, frequency='1d', count=count, end_time=end_time,
                     fields='close', adjust=ADJUST_PREV, fill_missing='Last', df=True)
    if bars is None or len(bars) < count:
        return None
    closes = bars['close'].values.astype(float)
    ma = closes.mean()
    std = closes.std()
    if std <= 0:
        return None
    return (closes[-1] - ma) / std


def algo(context):
    now_str = context.now.strftime('%Y-%m-%d')

    # 1) 风控：止损 + 到期离场
    for pos in get_position():
        symbol = pos['symbol']
        cost = float(pos.get('vwap') or pos.get('avg_price') or 0)
        px = _price(symbol)
        if not px:
            continue
        held = context.entry.get(symbol)
        held_days = (context.now.date() - held).days if held else 0
        reason = None
        if cost > 0 and px <= cost * (1 - context.stop_loss):
            reason = '止损{:.0%}'.format(context.stop_loss)
        elif held and held_days >= context.max_hold_days:
            reason = '持有{}天到期'.format(held_days)
        if reason:
            order_target_percent(symbol=symbol, percent=0, order_type=OrderType_Limit,
                                 position_side=PositionSide_Long, price=round(px * 0.99, 2))
            context.entry.pop(symbol, None)
            print('{} 卖出 {}（{}）现价{:.2f}'.format(now_str, symbol, reason, px))

    # 2) 每周三调仓；进程首次运行的那天也先建一次仓
    if not (context.first_run or context.now.weekday() == 2):
        return
    context.first_run = False

    last_day = get_previous_n_trading_dates(exchange='SHSE', date=now_str, n=1)[0]

    zscores = {}
    for symbol in POOL:
        try:
            z = _zscore(symbol, last_day, context.lookback)
            if z is not None:
                zscores[symbol] = z
        except Exception as exc:
            print('{} 计算失败 {}: {}'.format(now_str, symbol, exc))

    oversold = sorted([kv for kv in zscores.items() if kv[1] <= context.z_buy], key=lambda kv: kv[1])
    to_buy = [s for s, _ in oversold[:context.hold_num]]
    print('{} 超跌候选: {}'.format(now_str, [(s, round(z, 2)) for s, z in oversold[:6]]))

    # 3) 已有持仓：回归到均值上方就止盈；同时清掉不在目标池的
    for pos in get_position():
        symbol = pos['symbol']
        z = zscores.get(symbol)
        px = _price(symbol)
        if not px:
            continue
        if symbol in to_buy:
            continue
        if z is not None and z >= context.z_exit:
            order_target_percent(symbol=symbol, percent=0, order_type=OrderType_Limit,
                                 position_side=PositionSide_Long, price=round(px * 0.99, 2))
            context.entry.pop(symbol, None)
            print('{} 均值回归止盈 {} z={:.2f}'.format(now_str, symbol, z))

    # 4) 建仓
    for symbol in to_buy:
        px = _price(symbol)
        if not px:
            print('{} 无法取价，跳过 {}'.format(now_str, symbol))
            continue
        order_target_percent(symbol=symbol, percent=context.weight,
                             order_type=OrderType_Limit, position_side=PositionSide_Long,
                             price=round(px * 1.02, 2))
        context.entry.setdefault(symbol, context.now.date())
        print('{} 超跌买入 {} z={:.2f} 参考价{:.2f}'.format(now_str, symbol, zscores.get(symbol, 0), px))


def on_order_status(context, order):
    if order['status'] == 3:
        print('{} 成交 {} 方向{} 价格{} 数量{}'.format(
            context.now, order['symbol'], order['side'], order['price'], order['volume']))
