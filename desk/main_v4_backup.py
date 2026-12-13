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
稳健盘 · 核心 + 卫星 · v4（2026-12）

v3 是"70% 红利低波 + 30% 十年国债，每月拉回一次"，年化 10.4%、回撤 −11.7%、
夏普 0.91。它的问题不是配置错，是只有一条收益来源：红利资产的慢涨。
指数一走弱，整个账户就跟着慢慢晃，没有第二条腿。

v4 把账户切成两块：

  核心 60%  —— 还是 70/30 的红利低波 + 国债（即 42% 512890 + 18% 511260）。
               这块不做择时、不设止损，是账户的地基。
  卫星 40%  —— 跑 **ST 那套动量轮动（52 周线连续仓位、两只持仓、
               相关性闸门 0.80、40 日线止损），只是仓位限制在 40% 以内。

为什么这么改（backtest_v24/v25，2019-01 ~ 2026-12，月度再平衡、成本 0.12%）：

  核心/卫星      年化     回撤     夏普
  100/0        10.4%   -11.9%   0.90     ← v3 原样
   80/20        12.3%   -10.0%   1.13
   70/30        13.2%    -9.2%   1.20
   60/40        14.1%    -9.6%   1.23     ← 采用
   50/50        14.9%   -10.0%   1.23
   0/100        18.5%   -20.7%   1.02     ← **ST 原样

关键是 60/40 这一档：年化比 v3 高 3.7 个点，回撤反而小了 2.3 个点。
多加的收益不是从"多冒险"里挤出来的，是因为两条腿的收益来源不同——
动量轮动在趋势里赚钱、在指数跌破 52 周线时自动退到国债；红利核心
则不管指数怎么走都在收股息。两者同时回撤的概率低，拼起来回撤就低了。
70/30 ~ 50/50 一整段夏普都在 1.20 以上，是平台不是孤点；2024 年之后
单独切出来，60/40 仍是 13.0% / −7.9% / 1.19，没有崩。

执行频率：卫星每周调一次（周内漂移超过 5% 才额外动手），核心随卫星
的再平衡被动拉回 42/18，等于每周做一次恒定比例再平衡。
"""

CORE_W = 0.60            # 核心仓位占比
CORE_DIV = 0.70          # 核心内部：红利低波 70% / 国债 30%
SAT_W = 1.0 - CORE_W

RISK_ASSET = 'SHSE.512890'   # 红利低波 ETF（核心的风险腿）
BOND = 'SHSE.511260'         # 十年国债 ETF（核心的防守腿，也是卫星的避风港）
BENCH = 'SHSE.510300'

UNIVERSE = ['SHSE.510300', 'SHSE.510500', 'SZSE.159915', 'SHSE.588000',
            'SHSE.512100', 'SHSE.518880', 'SHSE.513100', 'SHSE.512880',
            'SHSE.512480', 'SHSE.515030', 'SHSE.510880', 'SHSE.513050',
            'SZSE.159920', 'SHSE.512690', 'SHSE.512010']

HOLD_NUM = 2
TARGET_VOL = 0.22
REGIME_WEEKS = 52
CRASH_DD = 0.10
GRADED_BAND = 0.02
STOP_MA = 40
STOP_MIN_W = 0.02
MAX_CORR = 0.80
CAPACITY_MAX = 0.50
DRIFT_TOL = 0.05         # 周内漂移超过 5% 才提前动手
CORE_TOL = 0.03          # 核心内部的再平衡死区

ACCOUNT_ID = '00000007-0000-4000-8000-000000000007'
TAG = '***ST'

STATE_PATH = r'C:\Users\user\掘金\logs\reb_state_starstarstarST.json'
FILL_PATH = r'C:\Users\user\掘金\logs\fills.json'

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
    print('{} 核心+卫星 v4 启动：核心 {:.0%}（红利{:.0%}/国债{:.0%}）+ 卫星 {:.0%}（{}标的·相关性<{:.2f}·{}日线止损）{}'.format(
        TAG, CORE_W, CORE_DIV, 1 - CORE_DIV, SAT_W, HOLD_NUM, MAX_CORR, STOP_MA,
        ' · 演练模式' if DRY else ''))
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
        v = float(s.pct_change().dropna().std() * np.sqrt(252))
        vols[sym] = v if v > 0.001 else 0.02
    inv = {s: 1.0 / v for s, v in vols.items()}
    total = sum(inv.values())
    w = {s: inv[s] / total for s in picked}
    if len(picked) > 1:
        rets = pd.DataFrame({s: closes[s].pct_change() for s in picked}).dropna()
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


def _targets(context):
    """核心 42% 红利 + 18% 国债，卫星 40% 按 v11 口径配。"""
    core_risk = CORE_W * CORE_DIV
    core_bond = CORE_W * (1.0 - CORE_DIV)
    out = {RISK_ASSET: core_risk, BOND: core_bond}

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
            if c[-1] > c[-60:].mean() and r60 > 0:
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
    if state.get('date') == today and state.get('risk'):
        print('今日巡检已做过，跳过')
        return

    held, _ = _current_weights()
    satellite = [s for s, w in held.items()
                 if s not in (RISK_ASSET, BOND) and w > STOP_MIN_W]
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
            _place(BOND, cur, min(CORE_W * (1 - CORE_DIV) + SAT_W, cur + freed), tag=' 止损转国债')
        held, _ = _current_weights()

    try:
        e, close_hs, ma_hs, crash = _risk_state()
    except Exception as exc:
        print('14:45 巡检取数失败: {}'.format(exc))
        _save_state(risk=True, stops=[s for s, _, _ in stops])
        return

    satellite = [s for s, w in held.items()
                 if s not in (RISK_ASSET, BOND) and w > STOP_MIN_W]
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
        _place(BOND, cur, min(CORE_W * (1 - CORE_DIV) + SAT_W, cur + freed), tag=' 转国债')
    _save_state(risk=True)


def on_order_status(context, order):
    if order['status'] == 3:
        print('{} 成交 {} 方向{} 价格{} 数量{}'.format(
            context.now, order['symbol'], order['side'], order['price'], order['volume']))
