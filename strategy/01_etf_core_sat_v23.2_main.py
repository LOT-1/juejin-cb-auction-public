# coding=utf-8
from __future__ import print_function, absolute_import, unicode_literals
from gm.api import *
import json
import math
import os
import sys
import time
from datetime import datetime, timedelta
import numpy as np
import pandas as pd

"""
01 多资产核心–卫星 · v23.2（2026-12-23）

定位：01 的独立第二策略，与 02 的可转债日内竞价/T+0 引擎完全分离。
2026-12-19 v22.2 曾把 01 临时并为 02 的克隆机；12-23 按“两个模拟盘不同策略、
不限制买入类别”切回多资产核心–卫星，旧 01 打板 S4 已在 8.6M 行面板证伪，不恢复。

结构：
  核心 20%：红利低波 12% / 十年国债 5% / 黄金 3%（黄金跌破 60 日线转国债）。
  卫星 80%：10 只宽基、行业、跨境 ETF（经验证池），按 20/60 日动量 0.4/0.6 打分，
            站上 60 日线且 60 日动量>0，选前 2 只，相关性<0.80，波动率倒数加权，
            组合年化波动预算 30%，容量闸门为单只不超过日成交额 50%。
  风控：沪深300 52 周线连续仓位 + 60 日高点回撤 10% 熔断；卫星 40 日线止损；
        近 20 日涨超 25% 兑现一半；14:45 巡检，13:05 复核补单。
  核心覆盖红利、国债、黄金，卫星覆盖宽基、行业、跨境权益 ETF；
  股票/ETF 只要列入 UNIVERSE 即走同一套动量、相关性与风控规则，不按资产类别硬过滤。

研究依据（历史回测，非未来保证）：research_v52.json 的 01-cw0.20 档（10 只验证池，
2019-01 至 2026-12）年化 25.3%、最大回撤 −10.5%、夏普 1.63（成本单边 0.12%，
2026-12-24 黄金闸滞后修正后口径）。v23.1 将现役池从 14 只收回到验证池：剔除 510300
（基准、做多 beta）、510880（与核心红利低波同源）、513100（跨时区 QDII，收盘信号与
隔夜跳空冲突）、512100（追逐度与 4 周胜率最弱）。同一口径下 14 只池年化 23.2%、
回撤 −13.3%、夏普 1.47，10 只池更优（research_v61.json）。
v23.2 修正两处现役与研究口径的漂移：
（1）补回入场确认 ENTRY_UP=4（近 20 日为正）。strategy_v51 记录该条使全开口径
年化 23.0%→24.1%、回撤 −16.4%→−13.9%，现役主文件此前只算了 r20 用于打分，
没有把它作为准入条件；
（2）波动/协方差/目标波动缩放统一取最近 60 日（VOL_WIN=60），并补上单只
卫星权重上限 WEIGHT_CAP=0.85，与 backtest_v10.run2 的 60 日窗口和 cap 一致。
"""

CORE_W = 0.20            # 核心仓位占比（进攻盘只留 20% 打底）
CORE_PARTS = (0.60, 0.25, 0.15)   # 核心内部：红利 / 国债 / 黄金
SAT_W = 1.0 - CORE_W

RISK_ASSET = 'SHSE.512890'   # 红利低波 ETF（核心的风险腿）
BOND = 'SHSE.511260'         # 十年国债 ETF（核心的防守腿，也是卫星的避风港）
GOLD = 'SHSE.518880'         # 黄金 ETF（核心的抗通胀腿，与红利不同源）
CORE_SYMS = (RISK_ASSET, BOND, GOLD)
BENCH = 'SHSE.510300'

UNIVERSE = ['SHSE.510500', 'SZSE.159915', 'SHSE.588000', 'SHSE.512880',
            'SHSE.512480', 'SHSE.515030', 'SHSE.513050', 'SZSE.159920',
            'SHSE.512690', 'SHSE.512010']
            # v23.1：与 strategy_v51.UNIVERSE / research_v52 / preflight 对齐为 10 只验证池。
            # 黄金 518880 归核心，不再参与卫星轮动；510300(基准)、510880(核心红利同源)、
            # 513100(跨时区 QDII，隔夜跳空与收盘信号冲突)、512100(池内跟随度与 4 周胜率最弱)
            # 均剔除。research_v61 同一口径：10 只池 25.3%/-10.5%/1.63，14 只池 23.2%/-13.3%/1.47。

HOLD_NUM = 2
TARGET_VOL = 0.30         # 赚钱档：22% 抬到 30%，回测 +2.0 个点年化、+1.5 个点回撤
VOL_WIN = 60              # 逆波动权重/协方差/目标波动缩放窗口：与 backtest_v10.run2 的 60 日一致
ENTRY_UP = 4              # 入场要求近 4 周（20 日）为正，与 strategy_v51 / run2 对齐
WEIGHT_CAP = 0.85         # 卫星单只权重上限，与 run2 cap=0.85 对齐
REGIME_WEEKS = 52
CRASH_DD = 0.10
GRADED_BAND = 0.02
STOP_MA = 40
STOP_MIN_W = 0.02
MAX_CORR = 0.80
CAPACITY_MAX = 0.50
DRIFT_TOL = 0.05         # 周内漂移超过 5% 才提前动手
CORE_TOL = 0.03          # 核心内部的再平衡死区
HEAT_LOOK = 20           # 过热兑现：看近 N 个交易日涨幅
HEAT_THR = 0.25          # 涨幅超过这个数，视为"一致高潮"
HEAT_CUT = 0.50          # 兑现比例（剩下的继续拿）

# v23.2（2026-12-23）：01 独立多资产核心–卫星策略，卫星池 10 只验证池，权重窗口统一 60 日。
# 核心覆盖红利、国债、黄金，卫星覆盖宽基、行业、跨境权益 ETF，不做单一买入类别硬限制；
# 与 02 的日内可转债竞价/T+0 引擎完全独立。旧 01 打板 S4 已在 8.6M 行面板证伪，不恢复。
ACCOUNT_ID = '00000012-0000-4000-8000-000000000012'
TAG = '**ST-v23.2'

STATE_PATH = r'C:\Users\user\掘金\logs\etf01_state.json'
FILL_PATH = r'C:\Users\user\掘金\logs\etf01_fills.json'

SLICE_MAX = 0.15
SLICE_GAP = 10
FILL_TOL = 0.015
WAIT_FILL = 18
DRY = (os.environ.get('BF_DRY') or '').strip() == '1'


# ---------- 状态 ----------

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
        with open(FILL_PATH, 'w', encoding='utf-8') as handle:
            json.dump(data[-400:], handle, ensure_ascii=False, indent=1)
    except Exception as exc:
        print('回执写入失败: {}'.format(exc))


# ---------- 生命周期 ----------

def init(context):
    context.hold_num = HOLD_NUM
    schedule(schedule_func=algo, date_rule='1d', time_rule='09:35:00')
    schedule(schedule_func=algo, date_rule='1d', time_rule='13:05:00')
    schedule(schedule_func=risk_check, date_rule='1d', time_rule='14:45:00')
    print('{} 多资产核心–卫星启动：核心 {:.0%}（内部 红利{:.0%}/国债{:.0%}/黄金{:.0%}）+ 卫星 {:.0%}'
          '（{}标的·相关性<{:.2f}·{}日线止损）{}'.format(
              TAG, CORE_W, CORE_PARTS[0], CORE_PARTS[1], CORE_PARTS[2], SAT_W,
              HOLD_NUM, MAX_CORR, STOP_MA, ' · 演练模式' if DRY else ''))
    try:
        print('账户校验：持仓 {} 只'.format(len(get_position(account_id=ACCOUNT_ID))))
    except Exception as exc:
        print('账户校验失败:', exc)
    _catch_up(context)
    print('{} 本次任务结束，退出进程'.format(TAG))
    stop()


def _in_session(now):
    minutes = now.hour * 60 + now.minute
    return (9 * 60 + 30 <= minutes <= 11 * 60 + 30) or (13 * 60 <= minutes <= 14 * 60 + 55)


# ---------- 安全闸 ----------

def _data_fresh():
    """行情新鲜度：最后一根日线至少要覆盖上一个交易日。
    断线时掘金会静默返回几周前的数据，不检查就会按旧价下单。"""
    today = datetime.now().date()
    try:
        if CAL_DIR not in sys.path:
            sys.path.insert(0, CAL_DIR)
        from trading_calendar import prev_trading_day
        want = prev_trading_day(today)
    except Exception as exc:
        print('交易日历不可用（{}），退回按工作日计算'.format(exc))
        want = today - timedelta(days=1)
        while want.weekday() >= 5:
            want -= timedelta(days=1)
    df = _close_df(BENCH, 60)
    if df is None or not len(df):
        return False, '基准 {} 取不到日线'.format(BENCH)
    last = pd.to_datetime(df['eob'].iloc[-1]).date()
    if last < want:
        return False, '行情停在 {}，应至少到 {}'.format(last, want)
    return True, '最后日线 {}'.format(last)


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


CAL_DIR = r'C:\Users\user\掘金'
_CAL = []
_AMT_CACHE = {}


def _is_trading_day(dt):
    """掘金自己的交易日历，别拿"周一到周五"当交易日。"""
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


def _catch_up(context):
    if not _is_trading_day(context.now):
        print('{} 非交易日（节假日），本次不执行'.format(context.now.date()))
        return
    mode = (os.environ.get('BF_MODE') or 'algo').strip().lower()
    if mode == 'risk':
        print('启动盘中巡检，当前时间 {}'.format(context.now.strftime('%H:%M')))
        risk_check(context)
        return
    if not _in_session(context.now):
        print('非交易时段启动（{}），等待下一次唤醒'.format(context.now.strftime('%H:%M')))
        return
    print('启动执行，当前时间 {}'.format(context.now.strftime('%H:%M')))
    algo(context)


# ---------- 行情 ----------

def _close_df(symbol, count, adjust=ADJUST_PREV):
    try:
        df = history_n(symbol=symbol, frequency='1d', count=count, fields='close,eob',
                       adjust=adjust, fill_missing='Last', df=True)
    except Exception:
        return None
    if df is None or len(df) < 40:
        return None
    return df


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


def _cushion(symbol):
    try:
        bar = history_n(symbol=symbol, frequency='1d', count=22, fields='close',
                        adjust=ADJUST_PREV, fill_missing='Last', df=False)
        c = pd.Series([float(x['close']) for x in bar])
        sd = float(c.pct_change().dropna().std())
        return min(0.004, max(0.001, 1.0 * sd))
    except Exception:
        return 0.002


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


# ---------- 风控 ----------

def _trend_broken(symbol, ma_len=STOP_MA):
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
    """返回 (权益仓位系数, 沪深300 周收盘, 52周线, 是否急跌)。"""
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
        e = 1.0
    else:
        dev = px / ma - 1.0
        e = min(1.0, max(0.0, (dev + GRADED_BAND) / (2.0 * GRADED_BAND)))
    if crash:
        e = 0.0
    return e, px, ma, crash


# ---------- 选标与权重 ----------

def _corr_last(closes, a, b, weeks=60):
    if a not in closes or b not in closes:
        return 1.0
    wa = closes[a].resample("W-FRI").last().pct_change().iloc[-weeks:]
    wb = closes[b].resample("W-FRI").last().pct_change().iloc[-weeks:]
    z = pd.concat([wa, wb], axis=1).dropna()
    if len(z) < 20:
        return 1.0
    return float(z.iloc[:, 0].corr(z.iloc[:, 1]))


def _pick_diverse(scored, closes, n, max_corr):
    if not scored:
        return []
    picked = [scored[0][0]]
    for symbol, _ in scored[1:]:
        if len(picked) >= n:
            break
        if all(_corr_last(closes, symbol, p) <= max_corr for p in picked):
            picked.append(symbol)
    return picked


def _weights(picked, closes):
    vols = {}
    for sym in picked:
        s = closes.get(sym)
        if s is None or len(s) < 21:
            vols[sym] = 0.02
            continue
        r = s.pct_change().dropna()
        if len(r) > VOL_WIN:
            r = r.iloc[-VOL_WIN:]
        v = float(r.std() * np.sqrt(252))
        vols[sym] = v if v > 0.001 else 0.02
    inv = {s: 1.0 / v for s, v in vols.items()}
    total = sum(inv.values())
    w = {s: inv[s] / total for s in picked}
    over = sum(max(0.0, w[s] - WEIGHT_CAP) for s in picked)
    if over > 0:
        for s in picked:
            w[s] = min(w[s], WEIGHT_CAP)
        room = [s for s in picked if w[s] < WEIGHT_CAP]
        base = sum(w[s] for s in room)
        for s in room:
            w[s] += over * (w[s] / base if base > 0 else 1.0 / len(room))
    if len(picked) > 1:
        rets = pd.DataFrame({s: closes[s].pct_change() for s in picked}).dropna()
        if len(rets) > VOL_WIN:
            rets = rets.iloc[-VOL_WIN:]
        if len(rets) > 20:
            cov = rets.cov().values * 252
            vec = np.array([w[s] for s in picked])
            pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
            if pv > TARGET_VOL:
                k = TARGET_VOL / pv
                w = {s: v * k for s, v in w.items()}
                print('卫星组合波动 {:.1%} 超预算，缩仓至 {:.0%}'.format(pv, k))
            else:
                print('卫星组合波动 {:.1%}，满配'.format(pv))
    return w, vols


def _nav():
    if not _NAV_CACHE:
        try:
            _NAV_CACHE.append(float(get_cash(account_id=ACCOUNT_ID).get('nav') or 0))
        except Exception:
            _NAV_CACHE.append(0.0)
    return _NAV_CACHE[0]


_NAV_CACHE = []


GOLD_GATE_MA = 60         # 黄金腿趋势闸：跌破 60 日线，这 15% 让给国债


def _gold_on():
    """黄金腿是否还该拿着。数据不够就保持原样，不拿"未知"当信号。"""
    try:
        df = _close_df(GOLD, GOLD_GATE_MA + 40)
        if df is None or len(df) < GOLD_GATE_MA + 2:
            return True
        c = df['close'].values.astype(float)
        return float(c[-1]) > float(c[-GOLD_GATE_MA:].mean())
    except Exception:
        return True


def _targets(context):
    """核心 20%：红利 12% / 国债 5% / 黄金 3%，卫星 80% 从 10 只验证池选前 2（e=0 时全部转国债）。"""
    out = {RISK_ASSET: CORE_W * CORE_PARTS[0],
           BOND: CORE_W * CORE_PARTS[1],
           GOLD: CORE_W * CORE_PARTS[2]}

    if not _gold_on():
        out[BOND] += out[GOLD]
        print('黄金腿跌破 {} 日线，{:.1%} 让给国债'.format(GOLD_GATE_MA, out[GOLD]))
        out[GOLD] = 0.0
    core_bond = out[BOND]

    e, close_hs, ma_hs, crash = _risk_state()
    print('风控：沪深300 {:.3f} / {}周线 {:.3f} 偏离 {:+.2%}{} → 卫星权益仓位 {:.0%}'.format(
        close_hs, REGIME_WEEKS, ma_hs,
        (close_hs / ma_hs - 1.0) if ma_hs > 0 else 0.0,
        '（急跌熔断）' if crash else '', e))

    if e <= 1e-6:
        out[BOND] = core_bond + SAT_W
        print('卫星全部退到国债：{} {:.0%}'.format(BOND, out[BOND]))
        return list(out.items()), True

    nav = _nav()
    scored, closes, thin = [], {}, []
    for symbol in UNIVERSE:
        try:
            nominal = nav * SAT_W * 0.50
            amt = _daily_amount(symbol)
            if amt and nominal > amt * CAPACITY_MAX:
                thin.append(symbol)
                continue
            df = _close_df(symbol, 320)
            if df is None:
                continue
            c = df['close'].values.astype(float)
            closes[symbol] = pd.Series(c, index=pd.to_datetime(df['eob']))
            r20 = c[-1] / c[-21] - 1
            r60 = c[-1] / c[-61] - 1
            if c[-1] > c[-60:].mean() and r60 > 0 and r20 > 0:
                scored.append((symbol, 0.4 * r20 + 0.6 * r60))
        except Exception as exc:
            print('计算失败 {}: {}'.format(symbol, exc))

    scored.sort(key=lambda x: x[1], reverse=True)
    if thin:
        print('容量闸门：跳过 {}（卫星单只名义仓位超过其日成交额 {:.0%}）'.format(
            ', '.join(thin), CAPACITY_MAX))
    print('卫星合格 {} 只：{}'.format(len(scored), ', '.join('%s(%.3f)' % (s, v) for s, v in scored)))

    picked = _pick_diverse(scored, closes, HOLD_NUM, MAX_CORR)
    if not picked:
        out[BOND] = core_bond + SAT_W
        print('卫星无合格标的，全部退到国债')
        return list(out.items()), True

    w, vols = _weights(picked, closes)
    allocated = 0.0
    for s, v in w.items():
        weight = v * SAT_W * e
        out[s] = out.get(s, 0.0) + weight
        allocated += weight
    out[BOND] = (out.get(BOND, 0.0) + (SAT_W * e - allocated) + (1.0 - e) * SAT_W)
    print('卫星持仓：' + ', '.join('%s %.0f%%(波动%.0f%%)' % (s, w[s] * SAT_W * e * 100, vols.get(s, 0) * 100) for s in w))
    return list(out.items()), False


# ---------- 执行 ----------

_TICK_CACHE = {}


def _tick(symbol):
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
    tick = _tick(symbol)
    raw = px * (1 + cushion) if side > 0 else px * (1 - cushion)
    step = math.ceil(raw / tick - 1e-9) if side > 0 else math.floor(raw / tick + 1e-9)
    return round(step * tick, 3)


PARTICIPATION = 0.05
MAX_STEPS = 12
CAPACITY_WARN = 0.25


def _plan_steps(symbol, gap):
    """两亿的盘，拆几笔取决于这个标的自己一天能成交多少。"""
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
        print('【警告】{} 本次目标占其日均成交额 {:.0%}，实盘一次建不满'.format(
            symbol, money / amt))
    return steps


def _place(symbol, cur_w, tgt_w, cushion_mult=1.0, tag=''):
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
        cur = _current_weights()[0].get(symbol, 0.0)
        issued += _place(symbol, cur, weight, tag=' 建仓')
    return issued, before


def _verify(targets):
    time.sleep(WAIT_FILL)
    held, _ = _current_weights()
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
    held, _ = _current_weights()
    gap = worst_gap(held)
    print('补单后偏差 {:.1%}'.format(gap))
    return gap <= FILL_TOL, gap, held


def _record(before, held, targets, ok, gap):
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

def _week_key(dt):
    iso = dt.isocalendar()
    return '{}-W{:02d}'.format(iso[0], iso[1])


def algo(context):
    now_str = context.now.strftime('%Y-%m-%d')
    today = context.now.date()
    state = _load_state()
    week = _week_key(today)

    if state.get('date') == str(today) and state.get('algo'):
        print('{} 今日已调仓（{}），跳过'.format(now_str, state.get('algo_at', '')))
        return
    if not _is_trading_day(context.now):
        print('{} 非交易日，不调仓'.format(now_str))
        return

    fresh, why = _data_fresh()
    if not fresh:
        print('【闸】行情不新鲜，拒绝调仓：{}'.format(why))
        _save_state(date=str(today), algo=False, blocked=why)
        return
    ok_nav, why_nav = _nav_guard()
    if not ok_nav:
        print('【闸】触发账户熔断，今日不再调仓：{}'.format(why_nav))
        _save_state(date=str(today), algo=False, blocked=why_nav)
        return
    _save_state(nav_ref=round(_nav(), 2))

    targets, off = _targets(context)
    target_symbols = [s for s, _ in targets]
    print('{} 目标：{}'.format(now_str, ', '.join('%s %.0f%%' % (s, w * 100) for s, w in targets)))

    held, nav = _current_weights()
    drift = 0.0
    for s in set(list(held) + target_symbols):
        drift = max(drift, abs(held.get(s, 0.0) - dict(targets).get(s, 0.0)))

    done_this_week = state.get('week') == week and state.get('algo')
    if done_this_week and drift < DRIFT_TOL:
        print('{} 本周（{}）已对齐，偏差 {:.1%} 在容忍内，跳过'.format(now_str, week, drift))
        _save_state(date=str(today), algo=True, algo_at=context.now.strftime('%H:%M'))
        return
    if drift < CORE_TOL:
        print('{} 与目标一致（偏差 {:.1%}），跳过'.format(now_str, drift))
        _save_state(date=str(today), algo=True, algo_at=context.now.strftime('%H:%M'),
                    week=week, week_at=now_str)
        return

    issued, before = _sync(targets)
    if issued == 0:
        print('{} 本次未发出任何指令，保留重试'.format(now_str))
        return

    ok, gap, held_now = _verify(targets)
    _record(before, held_now, targets, ok, gap)

    if not ok:
        print('{} 未完全成交（偏差 {:.1%}），不写完成标记，等 13:05 重试'.format(now_str, gap))
        _save_state(date=str(today), algo=False, partial=round(gap, 4),
                    algo_at=context.now.strftime('%H:%M'))
        return

    print('{} 调仓完成并已核对成交（偏差 {:.1%}），卫星{}'.format(
        now_str, gap, '停手' if off else '在场'))
    _save_state(date=str(today), algo=True, algo_at=context.now.strftime('%H:%M'),
                week=week, week_at=now_str, gap=round(gap, 4))


def risk_check(context):
    """14:45 巡检。只动卫星：破 40 日线的止损，风控归零时卫星整体退到国债。
    核心（红利 + 底仓国债）不设止损——那是 v4 的地基，止损它就等于把
    "两条腿"拆回"一条腿"，回撤反而更大。"""
    if not _is_trading_day(context.now):
        return
    today = str(context.now.date())
    state = _load_state()
    fresh, why = _data_fresh()
    if not fresh:
        print('【闸】行情不新鲜，跳过巡检：{}'.format(why))
        _save_state(risk=False, blocked=why)
        return
    if state.get('date') == today and state.get('risk'):
        print('今日巡检已做过，跳过')
        return

    held, _ = _current_weights()
    satellite = [s for s, w in held.items()
                 if s not in CORE_SYMS and w > STOP_MIN_W]
    stops = []
    for symbol in satellite:
        broken, px, ma = _trend_broken(symbol)
        if broken:
            stops.append((symbol, px, ma))
            print('卫星破位：{} 现价 {:.3f} < {}日线 {:.3f}'.format(symbol, px, STOP_MA, ma))
    if stops:
        for symbol, _, _ in stops:
            _place(symbol, held[symbol], 0.0, tag=' 破位止损')
            time.sleep(SLICE_GAP)
        time.sleep(WAIT_FILL)
        freed = sum(held[s] for s, _, _ in stops)
        cur = _current_weights()[0].get(BOND, 0.0)
        if freed > 0.01:
            _place(BOND, cur, min(CORE_W * CORE_PARTS[1] + SAT_W, cur + freed), tag=' 止损转国债')
        held, _ = _current_weights()

    # 过热兑现：动量腿的固有毛病是只会追、不会在高潮减仓，一段行情吃完之后
    # 往往再把回撤整个吃回去。近 HEAT_LOOK 日涨超 HEAT_THR 就兑现 HEAT_CUT，
    # 那部分转国债——"板块一致高潮是兑现卖点"这句从游资那儿学的，回测过三关。
    held, _ = _current_weights()
    cools = []
    for symbol in satellite:
        if symbol in [s for s, _, _ in stops]:
            continue
        df = _close_df(symbol, max(45, HEAT_LOOK + 5))   # _close_df 少于 40 根直接返回 None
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
        held, _ = _current_weights()

    try:
        e, close_hs, ma_hs, crash = _risk_state()
    except Exception as exc:
        print('14:45 巡检取数失败: {}'.format(exc))
        _save_state(risk=True, stops=[s for s, _, _ in stops])
        return

    satellite = [s for s, w in held.items()
                 if s not in CORE_SYMS and w > STOP_MIN_W]
    if e > 1e-6 or not satellite:
        print('14:45 巡检：沪深300 {:.3f} / {}周线 {:.3f}，卫星权益仓位 {:.0%}，无动作'.format(
            close_hs, REGIME_WEEKS, ma_hs, e))
        _save_state(risk=True, stops=[s for s, _, _ in stops])
        return

    print('14:45 巡检：风控归零（沪深300 {:.3f} / {}周线 {:.3f}{}），卫星 {} 只退到国债'.format(
        close_hs, REGIME_WEEKS, ma_hs, '，急跌' if crash else '', len(satellite)))
    freed = 0.0
    for symbol in satellite:
        _place(symbol, held[symbol], 0.0, tag=' 卫星撤出')
        freed += held[symbol]
        time.sleep(SLICE_GAP)
    time.sleep(WAIT_FILL)
    cur = _current_weights()[0].get(BOND, 0.0)
    if freed > 0.01:
        _place(BOND, cur, min(CORE_W * CORE_PARTS[1] + SAT_W, cur + freed), tag=' 转国债')
    _save_state(risk=True)


def on_order_status(context, order):
    if order['status'] == 3:
        print('{} 成交 {} 方向{} 价格{} 数量{}'.format(
            context.now, order['symbol'], order['side'], order['price'], order['volume']))
