# coding=utf-8
from __future__ import print_function, absolute_import, unicode_literals
from gm.api import *
import json
import math
import os
import sys
import time
import numpy as np
import pandas as pd

"""
ETF 动量轮动 · v11（2026-12）

v5 解决了"策略根本没被叫醒"，v6 解决"叫醒了但没确认单子真的成交"。

v5 的三个执行层漏洞：
① 09:35 发完单立刻写"今日已完成"，13:05 那次唤醒被状态文件挡掉。
   委托若被拒或部分成交，当天再无第二次机会，而日志显示一切正常。
② 一亿资金一笔 order_target_percent 打出去。511260 一手 136 元，
   一亿是七千三百多手，全砸在一个价位档。
③ 买单固定挂 +0.5% 缓冲。债券 ETF 日波动只有 0.1%，这个缓冲不是在
   保证成交，是在允许自己多付钱。

v6 的做法：
· 分批下单 —— 单笔不超过净值 15%（一亿即 1500 万），批间 10 秒。
· 自适应缓冲 —— 按该标的 1 倍日波动，夹在 0.10%~0.40% 之间。
  债券自然收窄，权益自然放宽，不写死。
· 成交校验 —— 委托发完等 18 秒回读持仓，按实际权重核对；偏差超 1.5%
  补一次（缓冲放宽到 2 倍），仍不齐就**不写完成标记**，把机会留给 13:05。
· 成交回执 —— 从建仓（原持仓为 0）的情形可以反解出真实成交价，
  与信号价比对记入 fills.json，用来验证回测假设的单边 0.12% 成本。

v7 只改一个数字：风控均线 40 周 → 52 周。

起因是查出 v2~v9 的回测有口径错误。周线重采样在春节、国庆那种整周休市的
周次上会产生整行 NaN，rolling(40).mean() 吃到它，后面 39 周的均线全是 NaN；
而 NaN 跟价格比较恒为 False——40 周线风控在 68% 的周次里等于不存在。
线上这段代码一直写着 dropna，反而是对的，所以真实在跑的版本比回测里那个好。

修好之后重测：现版真实成绩是年化 11.7%、回撤 -20.2%、样本外 10.6%，
不是之前引用的 14.7%/-19.3%。旧口径下样本外只有 4.6%、回撤 -31.1%，
因为它在大跌里没有真正撤出去。

在正确口径上重扫风控均线：26/40/52 周对应全期 8.9% → 11.7% → 12.7%，
单调变好；2021~2024 那四年从 -1.8% 变成 +9.2%。48~56 周是一段平台而不是
尖峰，下跌年份 2018 与 2022 跟 40 周完全一致，最大回撤也相同，代价只有
2020 大牛年少赚 4 个点。选 52 而不选更高的 56/64：那几个点样本外只有
9.4%~9.6%，不如 40 周的 10.6%，样本内的优势是靠多持仓换来的，不可信。

选标、加权、波动预算、分批执行，全部照旧。

v8 改动：单只持仓上限 65% → 85%。

前十轮改的都是"买什么、何时买"，仓位从来没动过。可绝对收益上不去，最直接的
原因就是两把锁：单只 65%，组合波动预算 22%。回撤是压住了，钱也压在国债里。
把单只上限单独放开（波动预算仍 22%），0.65/0.75/0.85/0.95/1.00 五档：
年化 12.7% → 13.1% → 13.2% → 13.2% → 13.2%，回撤只从 -20.2% 走到 -20.7%，
夏普 0.76 → 0.79，样本内 13.8% → 14.1%，样本外 10.5% → 11.1%。
0.75 以上是一整段平台，不是尖峰，所以取平台中间的 85%，不去够 100%。

v9 改动：风控从"开关"改成"旋钮"。

先试过更激进的路：把开关整个拿掉，让动量排名在股票和债券之间自己选。
结果是年化 11.1%、回撤 −36.5%——熊市里没有强制退出的机制，回撤直接翻倍。
也试过"防守轮动"（防守时在国债/短债/货币/黄金里挑动量最强的）：全期 14.5%、
样本内 16.4%，但样本外掉到 8.1%（现版 11.2%），是典型的过拟合，不要。
也试过持三只：10.8%，更差。

所以开关本身是对的，问题只在它的形状——二值，均线附近来回穿就 0/100 反复切。
改成按偏离度线性给仓位：低于 52 周线 2% 以上空仓，高于 2% 以上满仓，
中间连续过渡。band 从 1% 到 2.5% 是一整块平台，年化 13.8%~13.9%、夏普 0.83~0.84、
回撤 −20.6%~−20.7%、样本外 11.1%~11.3%，取 2%。

顺带修一个 v7 留下的漏洞：改成 52 周时只换了常量，_risk_state() 的函数体里
还写死着 rolling(40)，线上跑的其实一直是 40 周，跟报表里的 52 周对不上。

v10 改动：给持仓加日频趋势止损。

v9 之后又试了五组方向，都否掉：跨资产排名（回撤 −36.5%）、防守轮动（样本外 8.1%）、
持三只（11.1%）、宽度二次确认（无增益）、把动量窗口拉到 16~26 周（唯一好看的
"20 周 + 3 只"左右各挪一格就塌，是孤点）。

真正漏掉的不是"买什么"，是"买了之后怎么办"。周度换仓意味着周一到周五之间，
一只 ETF 无论怎么跌都要等到下个周五才可能被换掉，而亏钱往往就发生在一周里。

所以加一道：某只持仓收盘跌破它自己的 40 日均线，14:45 当天就清掉，钱并入十年国债。
指数级风控（52 周线 + 急跌熔断）不变。

止损 10/20/30 日线都更差（10 日线年化只剩 3.7%，因为被反复震出）；35~50 日线
是一整块平台：年化 14.1%~14.5%、回撤 −18.6%~−21.0%、夏普 0.87~0.89、
样本外 12.1%~12.6%，全都优于 v9 的 13.9%/−20.7%/0.83/11.2%。取 40。

v11 改动：两只持仓之间加一道相关性闸门。

前十轮试的都是"窗口、持仓数、止损线、仓位形状"，全在同一个方向上拧参数。
这一轮换的是**选谁**：仍然取动量最强的一只，但第二只不再机械地取第二名。

理由很实在：动量榜前列经常是同一波行情的双胞胎——半导体和半导体设备、
券商和证券、创业板和中证1000。两只各 40% 看着分散，其实是一份风险押了两遍。
把第二只换成"排名稍低、但和第一只不同源"的那只，风险预算才是真花掉的。

回测（52 周线、±2% 连续仓位、85% 单只上限、40 日线止损全部不动）：
闸门从无到 0.55~0.90 扫一遍，0.75~0.85 是一段连续的平台而不是孤点：
全期年化 16.1%~16.4%、回撤 −19.1%~−20.5%、夏普 0.99~1.02、样本外 13.6%~14.0%，
全都优于无闸门的 14.1%/−19.6%/0.87/12.1%。换一条切分（2021 年前训练、
2022 年起检验）同样更好：无闸门 5.9% → 有闸门 7.2%~7.5%。成本翻倍到单边
0.24% 时也站得住：10.6% → 12.8%~12.9%。取平台中部的 0.80。

同批测过但没采用的：按"动量/波动"排序（单位波动的涨幅）。全期掉到 11.7%、
2021~2024 是 −0.2%，说明低波动品种在震荡市里并不领涨，这条路是错的。
"""

STATE_PATH = r'C:\Users\user\掘金\logs\reb_state_starstarST.json'
FILL_PATH = r'C:\Users\user\掘金\logs\fills.json'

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
REGIME_WEEKS = 52
CRASH_DD = 0.10
GRADED_BAND = 0.02
STOP_MA = 40          # 单只持仓跌破自己的 40 日线就出，不等下周
STOP_MIN_W = 0.02     # 权重小于 2% 的碎仓不折腾
MAX_CORR = 0.80       # 第二只要和第一只不同源；高于这个相关度就换次优
CAPACITY_MAX = 0.50   # 名义 40% 仓位超过某标的日成交额的一半，就不选它

SLICE_MAX = 0.15      # 单笔最大占净值比例
SLICE_GAP = 10        # 批间隔秒。守护对单次运行有 6 分钟硬上限，节奏要留余量
FILL_TOL = 0.015      # 权重容差，超出即视为没成交
WAIT_FILL = 18        # 每轮回读前等待秒
DRY = (os.environ.get('BF_DRY') or '').strip() == '1'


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
    print('{} ETF 轮动 v11 启动：{} 标的 · 相关性<{:.2f} · {}日破位止损 · 分批执行{}'.format(
        TAG, HOLD_NUM, MAX_CORR, STOP_MA, ' · 演练模式' if DRY else ''))
    try:
        print('账户校验：持仓 {} 只'.format(len(get_position(account_id=ACCOUNT_ID))))
    except Exception as exc:
        print('账户校验失败:', exc)
    _catch_up(context)
    print('{} 本次任务结束，退出进程'.format(TAG))
    stop()


# ---------- 时间与状态 ----------

def _in_session(now):
    minutes = now.hour * 60 + now.minute
    return (9 * 60 + 30 <= minutes <= 11 * 60 + 30) or (13 * 60 <= minutes <= 14 * 60 + 55)


CAL_DIR = r'C:\Users\user\掘金'
_CAL = []
_AMT_CACHE = {}


def _is_trading_day(dt):
    """掘金自己的交易日历。国庆、春节那种整周休市，周三也照样不该开张——
    旧代码只判断"周一到周五"，于是节假日会准时醒来、按昨天的收盘算一遍、
    发一批必然被柜台拒掉的单。取不到日历时退回旧口径，不倒过来卡住交易。
    """
    if not _CAL:
        try:
            if CAL_DIR not in sys.path:
                sys.path.insert(0, CAL_DIR)
            from trading_calendar import is_trading_day
            _CAL.append(is_trading_day)
        except Exception:
            _CAL.append(None)
    fn = _CAL[0]
    if fn is None:
        return dt.weekday() < 5
    try:
        return fn(dt)
    except Exception:
        return dt.weekday() < 5


def _daily_amount(symbol, days=20):
    """日均成交额（元）。算不出来的返回 None，拆单时按原逻辑处理。"""
    if symbol in _AMT_CACHE:
        return _AMT_CACHE[symbol]
    try:
        bar = history_n(symbol=symbol, frequency='1d', count=days,
                        fields='amount', df=False)
        vals = [float(x.get('amount') or 0) for x in (bar or [])]
        vals = [v for v in vals if v > 0]
        val = float(sum(vals) / len(vals)) if vals else None
    except Exception:
        val = None
    _AMT_CACHE[symbol] = val
    return val


def _load_state():
    try:
        with open(STATE_PATH, 'r', encoding='utf-8') as handle:
            return json.load(handle)
    except Exception:
        return {}


def _save_state(**fields):
    data = _load_state()
    data.update(fields)
    try:
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        tmp = STATE_PATH + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(tmp, STATE_PATH)
    except Exception as exc:
        print('状态落盘失败: {}'.format(exc))


def _append_fill(record):
    try:
        data = []
        if os.path.exists(FILL_PATH):
            with open(FILL_PATH, 'r', encoding='utf-8') as handle:
                data = json.load(handle)
        data.append(record)
        data = data[-400:]
        with open(FILL_PATH, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
    except Exception as exc:
        print('回执写入失败: {}'.format(exc))


def _catch_up(context):
    if not _is_trading_day(context.now):
        print('{} 非交易日（节假日），本次不执行'.format(context.now.date()))
        return
    mode = (os.environ.get('BF_MODE') or 'algo').strip().lower()
    if mode == 'risk':
        print('收盘前巡检模式，当前时间 {}'.format(context.now.strftime('%H:%M')))
        risk_check(context)
        return
    if not _in_session(context.now):
        print('非交易时段启动（{}），等待下一次唤醒'.format(context.now.strftime('%H:%M')))
        return
    print('启动执行，当前时间 {}'.format(context.now.strftime('%H:%M')))
    algo(context)


# ---------- 行情 ----------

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


def _close_df(symbol, count, adjust=ADJUST_PREV):
    df = history_n(symbol=symbol, frequency='1d', count=count, fields='close,eob',
                   adjust=adjust, fill_missing='Last', df=True)
    if df is None or len(df) < 70:
        return None
    return df


def _cushion(symbol):
    """按该标的自身波动定缓冲：1 倍日波动，夹在 0.10%~0.40%。

    敢收这么紧，是因为后面有回读核对和补单兜底。主单宁可挂紧一点、
    没成交再补，也不要一开始就把可支付上限放宽到 0.5%——对一亿的资金，
    那 0.4 个百分点就是四十万。
    """
    try:
        bar = history_n(symbol=symbol, frequency='1d', count=22, fields='close',
                        adjust=ADJUST_PREV, fill_missing='Last', df=False)
        c = pd.Series([float(x['close']) for x in bar])
        sd = float(c.pct_change().dropna().std())
        return min(0.004, max(0.001, 1.0 * sd))
    except Exception:
        return 0.002


def _trend_broken(symbol, ma_len=STOP_MA):
    """单只持仓是否跌破自己的均线。返回 (是否破位, 现价, 均线)。

    这里刻意不看指数：指数还在 52 周线上方的时候，某一只 ETF 完全可能自己
    先走坏（半导体、医药都发生过）。周度换仓要等到下个周五才处理，
    那一周就是纯挨打。
    """
    # 均线和现价必须同一基准：都取不复权。前复权的历史价含分红调整，
    # 拿去跟实时行情比会凭空差出百分之一二——predict.py 就栽在这上面。
    df = _close_df(symbol, ma_len + 60, adjust=ADJUST_NONE)
    if df is None:
        return False, None, None
    c = df['close'].values.astype(float)
    if len(c) < ma_len:
        return False, None, None
    ma = float(c[-ma_len:].mean())
    px = _price(symbol) or float(c[-1])
    return bool(ma > 0 and px < ma), px, ma


def _risk_state():
    """返回 (权益仓位系数, 沪深300 收盘, 周线均线, 是否急跌熔断)。

    v9 把开关改成旋钮：指数比 52 周线低 2% 以上算空仓，高 2% 以上算满仓，
    中间按偏离度线性给。均线附近来回穿的时候，仓位是慢慢加减的，不再
    0/100 反复切、每切一次付一遍成本。急跌熔断仍然直接归零。

    这里的均线必须用 REGIME_WEEKS 这个常量。v7 改成 52 周时，函数体里
    留了个写死的 40，线上跑的其实还是 40 周，跟报表用的 52 周对不上。
    """
    df = _close_df(BENCH, 400)
    if df is None:
        return 1.0, 0.0, 0.0, False
    c = df['close'].values.astype(float)
    series = pd.Series(c, index=pd.to_datetime(df['eob'])).resample('W-FRI').last().dropna()
    if len(series) >= REGIME_WEEKS + 1:
        ma = float(series.rolling(REGIME_WEEKS).mean().iloc[-1])
    else:
        ma = 0.0
    px = float(series.iloc[-1])
    peak60 = float(c[-60:].max())
    crash = bool(peak60 > 0 and c[-1] < peak60 * (1 - CRASH_DD))

    if ma <= 0:
        e = 1.0                      # 均线尚未形成，按在场处理，与回测口径一致
    else:
        dev = px / ma - 1.0
        e = min(1.0, max(0.0, (dev + GRADED_BAND) / (2.0 * GRADED_BAND)))
    if crash:
        e = 0.0
    return e, px, ma, crash


# ---------- 选标与权重 ----------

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

    over = sum(max(0.0, w[s] - 0.85) for s in w)
    if over > 0:
        for s in w:
            w[s] = min(w[s], 0.85)
        room = [s for s in w if w[s] < 0.85]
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


def _corr_last(closes, a, b, weeks=60):
    """按周收益算相关，和回测同一口径（60 个周收益率，约 300 个交易日）。

    用日收益算会让相关度被噪声稀释：同一对兄弟在日线上经常只有 0.8，
    隔着两周的节奏更是看不出来。周线是策略自己的决策频率，就在这个频率上比。
    """
    if a not in closes or b not in closes:
        return 1.0
    wa = closes[a].resample("W-FRI").last().pct_change().iloc[-weeks:]
    wb = closes[b].resample("W-FRI").last().pct_change().iloc[-weeks:]
    z = pd.concat([wa, wb], axis=1).dropna()
    if len(z) < 20:
        return 1.0
    return float(z.iloc[:, 0].corr(z.iloc[:, 1]))


def _pick_diverse(scored, closes, n, max_corr):
    """先取最强的一只，后面每只都要和已选的都不同源。

    两只都按动量取最强，经常同时抓到同一波行情的双胞胎（半导体 + 半导体设备、
    券商 + 证券）：仓位看着是两份，风险其实只有一份。加这道闸门后，第二只
    换成排名稍低但相关性低的那只——分散是真的，不是名义上的。
    """
    if not scored:
        return []
    if not max_corr:
        return [s for s, _ in scored[:n]]
    picked = [scored[0][0]]
    for symbol, _ in scored[1:]:
        if len(picked) >= n:
            break
        if all(_corr_last(closes, symbol, p) <= max_corr for p in picked):
            picked.append(symbol)
    return picked


def _targets(context):
    e, close_hs, ma_hs, crash = _risk_state()
    dev = (close_hs / ma_hs - 1.0) if ma_hs > 0 else 0.0
    print('风控：沪深300 {:.3f} / {}周线 {:.3f} 偏离 {:+.2%}{} → 权益仓位 {:.0%}'.format(
        close_hs, REGIME_WEEKS, ma_hs, dev, '（急跌熔断）' if crash else '', e))
    if e <= 1e-6:
        return [(DEFENSIVE, 1.0)], True

    scored, closes = [], {}
    # 防守标的（十年国债）不进选标池：回测里它是"剩余仓位的去处"，
    # 不是"和权益一起排名的候选"。混进来会让线上和回测各跑一套逻辑。
    nav = _nav()
    thin = []
    for symbol in [s for s in UNIVERSE if s != DEFENSIVE]:
        try:
            # 容量闸门：名义 40% 仓位要吃掉它日成交额的一半以上，就直接不选。
            # 1 亿本金时这一条不挡任何标的（515030 是 39%）；本金一旦变大，
            # 它会自动把"买不进去的标的"剔出去，而不是照样下单、假装成交。
            if nav > 0:
                amt = _daily_amount(symbol)
                if amt and nav * 0.40 > amt * CAPACITY_MAX:
                    thin.append('%s(40%%=其日额%.0f%%)' % (symbol, nav * 0.40 / amt * 100))
                    continue
            df = _close_df(symbol, 320)   # 320 个交易日，够取 60 个周收益率算相关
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
    if thin:
        print('容量闸门：剔除 {}（名义 40% 仓位超过其日成交额 {:.0%}）'.format(
            ', '.join(thin), CAPACITY_MAX))
    print('合格 {} 只：{}'.format(len(scored), ', '.join('%s(%.3f)' % (s, v) for s, v in scored)))

    picked = _pick_diverse(scored, closes, context.hold_num, MAX_CORR)
    dropped = [s for s, _ in scored if s not in picked][:2]
    if dropped and picked:
        print('分散闸门：跳过 {}（与 {} 的相关性 > {:.2f}）'.format(
            ', '.join('%s %.2f' % (s, _corr_last(closes, s, picked[0])) for s in dropped),
            picked[0], MAX_CORR))
    if len(picked) < 2 and DEFENSIVE not in picked:
        picked.append(DEFENSIVE)
    if not picked:
        print('无合格权益标的，退守 {}'.format(DEFENSIVE))
        return [(DEFENSIVE, 1.0)], False
    if DEFENSIVE in picked and DEFENSIVE not in closes:
        # 补位时要把国债自己的价格也读进来，否则 _weights 里没有它的波动率
        df = _close_df(DEFENSIVE, 70)
        if df is not None:
            closes[DEFENSIVE] = pd.Series(df['close'].values.astype(float),
                                          index=pd.to_datetime(df['eob']))

    w, vols = _weights(picked, closes)
    if e < 1.0:
        # 旋钮没打满：权益部分按系数缩，其余放十年国债
        w = {s: v * e for s, v in w.items()}
        w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + (1.0 - e)
    print('权重：' + ', '.join('%s %.0f%%(波动%.0f%%)' % (s, w[s] * 100, vols.get(s, 0) * 100) for s in w))
    return [(s, w[s]) for s in w], False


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


# ---------- 执行 ----------

_TICK_CACHE = {}


def _tick(symbol):
    """交易所的最小变动单位。股票 0.01，ETF 0.001，不能凭价格高低猜。"""
    if symbol in _TICK_CACHE:
        return _TICK_CACHE[symbol]
    tick = 0.001
    try:
        info = get_instrumentinfos(symbols=[symbol], df=True)
        value = float(info['price_tick'].iloc[0])
        if value > 0:
            tick = value
    except Exception:
        pass
    _TICK_CACHE[symbol] = tick
    return tick


def _limit_price(symbol, px, cushion, side):
    """按最小变动单位取整：买向上、卖向下，保证挂出来的价是合法价位。

    以前直接 round(px*1.004, 3)，对 15.667 这种股票会算出 15.730 之外的
    15.604 一类无效价，柜台当场拒单——而策略以为发出去了。
    """
    tick = _tick(symbol)
    raw = px * (1 + cushion) if side > 0 else px * (1 - cushion)
    step = math.ceil(raw / tick - 1e-9) if side > 0 else math.floor(raw / tick + 1e-9)
    return round(step * tick, 3)


_NAV_CACHE = []
PARTICIPATION = 0.05        # 单笔最多吃日均成交额的 5%
MAX_STEPS = 12              # 一个窗口最多 12 笔（12×10 秒 ≈ 2 分钟）
CAPACITY_WARN = 0.25        # 目标金额超过日均成交额 25% 就告警


def _nav():
    if not _NAV_CACHE:
        try:
            _NAV_CACHE.append(float(get_cash(account_id=ACCOUNT_ID).get('nav') or 0))
        except Exception:
            _NAV_CACHE.append(0.0)
    return _NAV_CACHE[0]


def _plan_steps(symbol, gap):
    """拆几笔，取决于这个标的自己一天的成交额，而不是固定的 15%。

    1 亿的账户买 515030（20 日均成交额只有 1.02 亿），按老逻辑一刀 15%
    就是一笔砸掉日成交额的 15%，看着是"分 7 笔很谨慎"，其实每笔都很大。
    这里按 5% 参与率反推笔数，并且把"这笔单根本吃不下"的事实打印出来。
    """
    steps = int(math.ceil(abs(gap) / SLICE_MAX))
    steps = max(1, min(steps, 8))
    money = abs(gap) * _nav()
    if money <= 0:
        return steps
    amt = _daily_amount(symbol)
    if not amt or amt <= 0:
        return steps
    need = int(math.ceil(money / (amt * PARTICIPATION)))
    if need > steps:
        steps = min(need, MAX_STEPS)
        print('{} 拟成交 {:.2f}亿 / 日均 {:.2f}亿({:.0%}) → 拆 {} 笔'.format(
            symbol, money / 1e8, amt / 1e8, money / amt, steps))
    if money > amt * CAPACITY_WARN:
        print('【警告】{} 本次目标占其日均成交额 {:.0%}，实盘一次建不满，'
              '未成交部分靠 13:05 与次日续建'.format(symbol, money / amt))
    return steps


def _place(symbol, cur_w, tgt_w, cushion_mult=1.0, tag=''):
    """把 cur_w → tgt_w 拆成若干笔发出去，每笔前重取一次价。返回发出笔数。"""
    gap = tgt_w - cur_w
    if abs(gap) < 0.004:
        return 0
    steps = _plan_steps(symbol, gap)
    issued = 0
    for i in range(1, steps + 1):
        px = _price(symbol)
        if not px:
            print('无法取价，跳过 {} 第 {}/{} 笔'.format(symbol, i, steps))
            break
        cushion = _cushion(symbol) * cushion_mult
        step_w = cur_w + gap * i / steps
        price = _limit_price(symbol, px, cushion, 1 if gap > 0 else -1)
        if DRY:
            print('[演练] {} 目标 {:.0%} 参考价 {:.3f} 缓冲 {:.2%}{}'.format(
                symbol, step_w, price, cushion, tag))
            issued += 1
            continue
        order_target_percent(symbol=symbol, percent=step_w, order_type=OrderType_Limit,
                             position_side=PositionSide_Long, price=price,
                             account=ACCOUNT_ID)
        issued += 1
        print('{} 第 {}/{} 笔 → {:.0%} 参考价 {:.3f} 缓冲 {:.2%}{}'.format(
            symbol, i, steps, step_w, price, cushion, tag))
        if i < steps:
            time.sleep(SLICE_GAP)
    return issued


def _sync(targets):
    """先清后建。返回 (发出笔数, 建仓前各标的权重的快照)。"""
    target_map = dict(targets)
    held, nav = _current_weights()
    before = dict(held)
    issued = 0

    for symbol in list(held):
        if symbol in target_map:
            continue
        issued += _place(symbol, held[symbol], 0.0, tag=' 调出')

    if issued:
        time.sleep(WAIT_FILL)

    for symbol, weight in targets:
        cur = (_current_weights()[0]).get(symbol, 0.0)
        issued += _place(symbol, cur, weight, tag=' 建仓')

    return issued, before


def _verify(targets):
    """回读持仓核对。不齐则放宽缓冲补一次。返回 (是否对齐, 最大偏差, 实际权重)。"""
    time.sleep(WAIT_FILL)
    held, nav = _current_weights()
    target_map = dict(targets)

    def worst_gap(current):
        gap = 0.0
        for s in set(list(current) + list(target_map)):
            gap = max(gap, abs(current.get(s, 0.0) - target_map.get(s, 0.0)))
        return gap

    gap = worst_gap(held)
    print('回读：{}'.format(', '.join('%s %.0f%%' % (s, w * 100) for s, w in held.items()) or '空仓'))
    print('与目标最大偏差 {:.1%}（容差 {:.1%}）'.format(gap, FILL_TOL))
    if gap <= FILL_TOL:
        return True, gap, held

    print('偏差超容差，放宽缓冲补单一次')
    for symbol, weight in targets:
        cur = held.get(symbol, 0.0)
        if abs(cur - weight) > FILL_TOL * 0.8:
            _place(symbol, cur, weight, cushion_mult=2.0, tag=' 补单')
    for symbol in list(held):
        if symbol not in target_map:
            _place(symbol, held[symbol], 0.0, cushion_mult=2.0, tag=' 补卖')

    time.sleep(WAIT_FILL)
    held, nav = _current_weights()
    gap = worst_gap(held)
    print('补单后偏差 {:.1%}'.format(gap))
    return gap <= FILL_TOL, gap, held


def _record(before, held, nav, targets, ok, gap):
    """建仓（原持仓为 0）的情形能反解真实成交价，用于核对回测假设的 0.12% 成本。"""
    record = {'date': time.strftime('%Y-%m-%d %H:%M'), 'tag': TAG,
              'targets': {s: round(w, 4) for s, w in targets},
              'achieved': {s: round(w, 4) for s, w in held.items()},
              'gap': round(gap, 4), 'ok': ok}
    try:
        pos = {p['symbol']: p for p in get_position(account_id=ACCOUNT_ID)}
    except Exception:
        pos = {}
    slips = {}
    for symbol, weight in targets:
        if before.get(symbol, 0.0) > 0.01:
            continue
        p = pos.get(symbol)
        if not p:
            continue
        vwap = float(p.get('vwap') or 0)
        ref = _price(symbol)
        if vwap > 0 and ref:
            slips[symbol] = round((vwap / ref - 1) * 10000, 1)
    if slips:
        record['slip_bp'] = slips
        print('成交价 vs 现价（基点）：' + ', '.join('%s %+.1f' % (s, v) for s, v in slips.items()))
    _append_fill(record)


# ---------- 主流程 ----------

def algo(context):
    now_str = context.now.strftime('%Y-%m-%d')
    today = context.now.date()
    state = _load_state()

    if state.get('date') == str(today) and state.get('algo'):
        print('{} 今日已调仓（{}），跳过'.format(now_str, state.get('algo_at', '')))
        return
    if not _is_trading_day(context.now):
        print('{} 非交易日，不调仓'.format(now_str))
        return
    context.first_run = False
    context.last_rebalance_date = today

    targets, off = _targets(context)
    if not targets:
        print('无合格标的，保持空仓')
        _save_state(date=str(today), algo=True, algo_at=context.now.strftime('%H:%M'))
        return
    target_symbols = [s for s, _ in targets]
    print('{} 目标：{}'.format(now_str, ', '.join('%s %.0f%%' % (s, w * 100) for s, w in targets)))

    held, nav = _current_weights()
    drift = 0.0
    for s in set(list(held) + target_symbols):
        drift = max(drift, abs(held.get(s, 0.0) - dict(targets).get(s, 0.0)))
    if drift < 0.03:
        print('{} 持仓已与目标一致（偏差 {:.1%}），跳过'.format(now_str, drift))
        _save_state(date=str(today), algo=True, algo_at=context.now.strftime('%H:%M'))
        return

    issued, before = _sync(targets)
    if issued == 0:
        # 该动却没发出任何指令，多半是取不到价。不写"已完成"，
        # 留给守护在窗口内再拉一次，比当天就这么空过去强。
        print('{} 本次未发出任何指令，保留重试'.format(now_str))
        return

    ok, gap, held_now = _verify(targets)
    _record(before, held_now, nav, targets, ok, gap)

    if not ok:
        # 关键改动：没对齐就不写完成标记，13:05 才有机会重来。
        print('{} 未完全成交（偏差 {:.1%}），不写完成标记，等 13:05 重试'.format(now_str, gap))
        _save_state(date=str(today), algo=False, partial=round(gap, 4),
                    algo_at=context.now.strftime('%H:%M'))
        return

    print('{} 调仓完成并已核对成交，风控 {}'.format(now_str, '停手' if off else '正常'))
    _save_state(date=str(today), algo=True, algo_at=context.now.strftime('%H:%M'),
                gap=round(gap, 4))


def risk_check(context):
    """14:45 收盘前巡检。两件事：单只破位止损，指数风控归零。"""
    if not _is_trading_day(context.now):
        return
    today = str(context.now.date())
    state = _load_state()
    if state.get('date') == today and state.get('risk'):
        print('今日巡检已做过，跳过')
        return

    # 第一件：哪只权益跌破了它自己的 40 日线，当天就出，不等下周的周度信号
    held, _ = _current_weights()
    equity = [s for s, w in held.items() if s != DEFENSIVE and w > STOP_MIN_W]
    stops = []
    for symbol in equity:
        broken, px, ma = _trend_broken(symbol)
        if broken:
            stops.append((symbol, px, ma))
            print('破位：{} 现价 {:.3f} < {}日线 {:.3f}'.format(symbol, px, STOP_MA, ma))
    if stops:
        for symbol, _, _ in stops:
            _place(symbol, held[symbol], 0.0, tag=' 破位止损')
            time.sleep(SLICE_GAP)
        time.sleep(WAIT_FILL)
        freed = sum(held[s] for s, _, _ in stops)
        cur = _current_weights()[0].get(DEFENSIVE, 0.0)
        if freed > 0.01:
            _place(DEFENSIVE, cur, min(1.0, cur + freed), tag=' 止损转国债')
        held, _ = _current_weights()

    try:
        e, close_hs, ma_hs, crash = _risk_state()
    except Exception as exc:
        print('14:45 巡检取数失败: {}'.format(exc))
        _save_state(risk=True, stops=[s for s, _, _ in stops])
        return
    if e > 1e-6:
        print('14:45 巡检：沪深300 {:.3f} / {}周线 {:.3f}，权益仓位 {:.0%}，其余持仓不动'.format(
            close_hs, REGIME_WEEKS, ma_hs, e))
        _save_state(risk=True, stops=[s for s, _, _ in stops])
        return
    equity = [s for s, w in held.items() if s != DEFENSIVE and w > STOP_MIN_W]
    if not equity:
        print('14:45 巡检：风控已触发但无权益仓位，无需动作')
        _save_state(risk=True)
        return
    print('14:45 巡检：风控归零（沪深300 {:.3f} / {}周线 {:.3f}{}），清掉 {} 只权益'.format(
        close_hs, REGIME_WEEKS, ma_hs, '，急跌' if crash else '', len(equity)))
    for symbol in equity:
        _place(symbol, held[symbol], 0.0, tag=' 盘中撤出')
        time.sleep(SLICE_GAP)
    time.sleep(WAIT_FILL)
    cur = _current_weights()[0].get(DEFENSIVE, 0.0)
    if cur < 0.95:
        _place(DEFENSIVE, cur, 1.0, tag=' 转国债')
    _save_state(risk=True)


def on_order_status(context, order):
    if order['status'] == 3:
        print('{} 成交 {} 方向{} 价格{} 数量{}'.format(
            context.now, order['symbol'], order['side'], order['price'], order['volume']))
