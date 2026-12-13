# coding=utf-8
from __future__ import print_function, absolute_import, unicode_literals
from gm.api import *
import numpy as np

"""
动量趋势轮动（周频）
池：16 只流动性好的大盘股，按 20 日动量排序，只买站在 60 日均线上方的强势股，
取前 3 名等权各 30%，留 10% 现金。每日开盘后检查一次 8% 移动止损。
"""

POOL = [
    'SHSE.600519', 'SHSE.601318', 'SHSE.600036', 'SZSE.000858',
    'SHSE.601899', 'SHSE.600276', 'SZSE.300750', 'SZSE.002594',
    'SHSE.601012', 'SHSE.600030', 'SZSE.000001', 'SHSE.600887',
    'SHSE.601888', 'SZSE.002415', 'SHSE.600900', 'SHSE.601166',
]

# 显式指定账户：策略记录里绑定的旧 account_id 已失效（1020 无效的ACCOUNT_ID）
ACCOUNT_ID = '00000006-0000-4000-8000-000000000006'


def init(context):
    context.hold_num = 3
    context.lookback = 20
    context.trend_ma = 60
    context.weight = 0.30
    context.stop_loss = 0.08
    context.first_run = True
    context.last_rebalance_date = None
    schedule(schedule_func=algo, date_rule='1d', time_rule='09:35:00')
    schedule(schedule_func=algo, date_rule='1d', time_rule='13:05:00')
    print('动量轮动启动，股票池 {} 只'.format(len(POOL)))
    try:
        print('账户校验：持仓 {} 只'.format(len(get_position(account_id=ACCOUNT_ID))))
    except Exception as exc:
        print('账户校验失败:', exc)
    _catch_up(context)


def _in_session(now):
    minutes = now.hour * 60 + now.minute
    return (9 * 60 + 30 <= minutes <= 11 * 60 + 30) or (13 * 60 <= minutes <= 14 * 60 + 55)


def _catch_up(context):
    """进程在交易时段内启动时，立刻补做一次，避免错过当天调度点"""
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


def _close_series(symbol, end_time, count):
    bars = history_n(symbol=symbol, frequency='1d', count=count, end_time=end_time,
                     fields='close', adjust=ADJUST_PREV, fill_missing='Last', df=True)
    if bars is None or len(bars) < count:
        return None
    return bars['close'].values.astype(float)


def algo(context):
    now_str = context.now.strftime('%Y-%m-%d')

    # 1) 每日止损
    for pos in get_position(account_id=ACCOUNT_ID):
        symbol = pos['symbol']
        cost = float(pos.get('vwap') or pos.get('avg_price') or 0)
        px = _price(symbol)
        if cost > 0 and px and px <= cost * (1 - context.stop_loss):
            order_target_percent(symbol=symbol, percent=0, order_type=OrderType_Limit,
                                 position_side=PositionSide_Long, price=round(px * 0.99, 2),
                                 account=ACCOUNT_ID)
            print('{} 止损卖出 {} 现价{:.2f} 成本{:.2f}'.format(now_str, symbol, px, cost))

    # 2) 每周一调仓；进程首次运行的那天也先建一次仓
    today = context.now.date()
    if context.last_rebalance_date == today:
        return
    if not (context.first_run or context.now.weekday() == 0):
        return
    context.first_run = False
    context.last_rebalance_date = today

    last_day = get_previous_n_trading_dates(exchange='SHSE', date=now_str, n=1)[0]

    scores = {}
    for symbol in POOL:
        try:
            closes = _close_series(symbol, last_day, context.trend_ma + 1)
            if closes is None:
                continue
            if closes[-1] <= np.mean(closes[-context.trend_ma:]):
                continue
            scores[symbol] = closes[-1] / closes[-context.lookback] - 1
        except Exception as exc:
            print('{} 计算失败 {}: {}'.format(now_str, symbol, exc))

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    to_buy = [s for s, _ in ranked[:context.hold_num]]
    print('{} 动量排名前{}: {}'.format(now_str, context.hold_num, to_buy))

    # 3) 卖出不在目标池的持仓
    for pos in get_position(account_id=ACCOUNT_ID):
        symbol = pos['symbol']
        if symbol in to_buy:
            continue
        px = _price(symbol)
        if px:
            order_target_percent(symbol=symbol, percent=0, order_type=OrderType_Limit,
                                 position_side=PositionSide_Long, price=round(px * 0.99, 2),
                                 account=ACCOUNT_ID)
            print('{} 调出卖出 {}'.format(now_str, symbol))

    # 4) 买入目标股
    for symbol in to_buy:
        px = _price(symbol)
        if not px:
            print('{} 无法取价，跳过 {}'.format(now_str, symbol))
            continue
        order_target_percent(symbol=symbol, percent=context.weight,
                             order_type=OrderType_Limit, position_side=PositionSide_Long,
                             price=round(px * 1.02, 2), account=ACCOUNT_ID)
        print('{} 买入 {} 目标权重{:.0%} 参考价{:.2f}'.format(now_str, symbol, context.weight, px))


def on_order_status(context, order):
    if order['status'] == 3:
        print('{} 成交 {} 方向{} 价格{} 数量{}'.format(
            context.now, order['symbol'], order['side'], order['price'], order['volume']))
