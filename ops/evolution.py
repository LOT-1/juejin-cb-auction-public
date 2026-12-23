# -*- coding: utf-8 -*-
"""每日学习闭环：把已平仓交易和净值序列转成“受约束”的自适应参数。

设计原则（不是拍脑袋调参）：
1. 只对已平仓交易学习，未成交挂单、浮动盈亏不算样本；
2. 单模块样本少于 12 笔不动，避免把一两笔运气当成规律；
3. 胜率做贝叶斯收缩，先验 50%/20 笔，小样本自动向中性靠；
4. 期望值、t 统计量、盈亏比、最大回撤、已实现波动率共同决定风险缩放；
   负向证据越强（t 越低）风险收缩越多；低波动只有在正期望时才算利好；
5. Kelly 只作为“风险上限”的参考，不直接拿来下注，避免过度杠杆；
6. 所有调整有硬边界，最多把风险缩放到 0.5~1.2 倍，不会失控。

输出：research/adaptive_params.json
策略启动时读 valid_from <= 今天 的参数；没有文件就按原参数运行。
"""
from __future__ import print_function, absolute_import, unicode_literals

import json
import math
import os
from datetime import date, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'research', 'adaptive_params.json')
STATE_PATHS = {
    '01': os.path.join(BASE, 'logs', 'dp_state_01.json'),
    '02': os.path.join(BASE, 'logs', 'cb2_v14_state.json'),
}
ACCOUNT_NAMES = {'01': '**ST', '02': '***ST'}
try:  # v22.2：切换后 01 状态文件改为 cb2b_v14_state.json，以账户清单为准
    from live_accounts import BY_NAME as _LIVE_BY_NAME
    for _k, _nm in ACCOUNT_NAMES.items():
        if _nm in _LIVE_BY_NAME:
            STATE_PATHS[_k] = _LIVE_BY_NAME[_nm]['state']
except Exception:
    pass
NAV_HISTORY = os.path.join(BASE, 'logs', 'nav_history.json')

PRIOR_WR = 0.50
PRIOR_N = 20.0
MIN_TRADES = 12
MIN_MODULE_TRADES = 12
MAX_MODULE_TRADES = 30

BASE_CFG = {
    # v22.2：01 账户迁移为 02 v21.5 克隆机，学习层基准与 02 一致
    '01': {'max_pos': 5, 'max_w': 0.18, 'stop_loss': -0.06, 'modules': ['auction']},
    # 2026-12-17 v20.8：对齐 02 现行参数（ORDERS=5 等权 → 单票 18%、总敞口 90%、止损 -6%、
    # 模块名 auction）。旧值 10 / 0.085 / -1.5% / 'CB' 是 v19 做市时代的，早已失效。
    '02': {'max_pos': 5, 'max_w': 0.18, 'stop_loss': -0.06, 'modules': ['auction']},
}


def _load(path, default=None):
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return default if default is not None else {}


def _num(value, default=0.0):
    try:
        x = float(value)
        return x if math.isfinite(x) else default
    except Exception:
        return default


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _trades(state):
    rows = []
    for tr in state.get('trades') or []:
        ret = _num(tr.get('ret'), None)
        if ret is None:
            continue
        rows.append({
            'ret': ret,
            'module': str(tr.get('module') or '未标记'),
            'date': str(tr.get('date') or ''),
            'reason': str(tr.get('reason') or ''),
            'symbol': str(tr.get('symbol') or ''),
        })
    return rows


def _summary(rows):
    n = len(rows)
    if n == 0:
        return {
            'n': 0, 'wins': 0, 'losses': 0, 'win_rate': 0.0,
            'avg_win': 0.0, 'avg_loss': 0.0, 'payoff': 0.0,
            'expectancy': 0.0, 'profit_factor': 0.0, 't_stat': 0.0,
            'posterior_wr': PRIOR_WR, 'kelly': 0.0,
            'max_consec_loss': 0, 'sum_ret': 0.0,
        }
    wins = [r['ret'] for r in rows if r['ret'] > 0]
    losses = [-r['ret'] for r in rows if r['ret'] < 0]
    win_rate = len(wins) / float(n)
    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = sum(losses) / len(losses) if losses else 0.0
    payoff = avg_win / avg_loss if avg_loss > 0 else (99.0 if avg_win > 0 else 0.0)
    expectancy = sum(r['ret'] for r in rows) / float(n)
    # v22.9：收益均值的单样本 t 统计量，用来区分“小样本噪声亏损”和“有统计意义的负边”。
    sd = math.sqrt(sum((r['ret'] - expectancy) ** 2 for r in rows) / float(n - 1)) if n > 1 else 0.0
    t_stat = expectancy / (sd / math.sqrt(n)) if sd > 1e-12 else 0.0
    gross_win = sum(wins)
    gross_loss = sum(losses)
    profit_factor = gross_win / gross_loss if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)
    posterior = (len(wins) + PRIOR_WR * PRIOR_N) / (n + PRIOR_N)
    b = avg_win / avg_loss if avg_loss > 0 else 1.0
    kelly = max(0.0, (posterior * b - (1.0 - posterior)) / b) if b > 0 else 0.0
    max_consec = 0
    cur = 0
    for r in sorted(rows, key=lambda x: x['date']):
        if r['ret'] < 0:
            cur += 1
            max_consec = max(max_consec, cur)
        else:
            cur = 0
    return {
        'n': n, 'wins': len(wins), 'losses': len(losses), 'win_rate': round(win_rate, 4),
        'avg_win': round(avg_win, 5), 'avg_loss': round(avg_loss, 5),
        'payoff': round(payoff, 3), 'expectancy': round(expectancy, 5),
        'profit_factor': round(min(profit_factor, 99.0), 3),
        't_stat': round(t_stat, 3),
        'posterior_wr': round(posterior, 4), 'kelly': round(min(kelly, 0.5), 4),
        'max_consec_loss': max_consec, 'sum_ret': round(sum(r['ret'] for r in rows), 5),
    }


def _module_summary(rows):
    out = {}
    for module in sorted({r['module'] for r in rows}):
        subset = [r for r in rows if r['module'] == module]
        out[module] = _summary(subset[-MAX_MODULE_TRADES:])
    return out


def _nav_stats(account_name):
    """只看最近几段净值，避免早期 1 亿纸面账户污染当前 100 万账户的回撤。"""
    data = _load(NAV_HISTORY, {})
    series = []
    for day, values in sorted(data.items()):
        if not isinstance(values, dict):
            continue
        v = _num(values.get(account_name), 0.0)
        if v > 0:
            series.append((day, v))
    if not series:
        return {'points': 0, 'drawdown': 0.0, 'vol': 0.0}
    last = series[-1][1]
    # 从最近一天往回走，遇到相邻两日跳变>20% 就切断：那是"重置本金/换账户"
    # 留下的断层，不是策略回撤（两套策略日亏上限 5%/4%，正常交易不可能一天跳 20%）。
    # 2026-12-16：旧代码只看最后两天——12-08 旧纸面账户残留的 150.2 万让回撤
    # 被算成 -37.7%、年化波动 219%，01 被学习层误判 defensive（仓位砍半、最多 2 只）。
    # 断层只要不是发生在末尾就永远逃过旧检查，必须把整段扫一遍。
    cut = len(series) - 1
    while cut > 0 and series[cut - 1][1] > 0:
        if abs(series[cut][1] / series[cut - 1][1] - 1.0) > 0.20:
            break
        cut -= 1
    series = series[cut:]
    # 换账户/重置本金会在序列里留下数量级断层，按当前净值 ±50% 过滤。
    series = [(d, v) for d, v in series if 0.5 * last <= v <= 2.0 * last][-10:]
    if not series:
        return {'points': 0, 'drawdown': 0.0, 'vol': 0.0}
    vals = [v for _, v in series]
    peak = max(vals)
    drawdown = last / peak - 1.0 if peak > 0 else 0.0
    returns = []
    for prev, cur in zip(vals[:-1], vals[1:]):
        if prev > 0:
            returns.append(cur / prev - 1.0)
    if len(returns) >= 3:
        mean = sum(returns) / len(returns)
        var = sum((x - mean) ** 2 for x in returns) / max(len(returns) - 1, 1)
        vol = math.sqrt(var) * math.sqrt(252.0)
    else:
        vol = 0.0
    return {'points': len(series), 'drawdown': round(drawdown, 4), 'vol': round(vol, 4)}


def _module_scale(summary, base=1.0):
    n = int(summary.get('n') or 0)
    if n < MIN_MODULE_TRADES:
        return 1.0, '样本不足，不调'
    expectancy = _num(summary.get('expectancy'), 0.0)
    pf = _num(summary.get('profit_factor'), 0.0)
    wr = _num(summary.get('posterior_wr'), 0.5)
    if expectancy <= 0 and pf < 1.0:
        return 0.70, '滚动样本期望为负且盈亏比<1，降权'
    if expectancy <= 0:
        return 0.85, '滚动样本期望为负，小幅降权'
    if wr >= 0.55 and pf >= 1.5:
        return 1.10, '胜率与盈亏比同时达标，小幅加权'
    return 1.0, '样本正常，保持'


def compute_account(tag, state, nav):
    base = BASE_CFG[tag]
    rows = _trades(state)
    if tag in ('01', '02'):
        # 2026-12-17：orphan 是旧做市/遗留仓的统一清仓单（17 笔），不是 A 段信号产生的交易。
        # 算进“策略期望”会把 02 误判成 defensive（风险 0.88、单票压到 7.5%）。
        # v22.2：02 克隆机同样按此口径。
        rows = [r for r in rows if r['module'] != 'orphan']
    overall = _summary(rows[-MAX_MODULE_TRADES:])
    modules = _module_summary(rows)
    module_scales = {}
    module_notes = {}
    for name in base['modules']:
        s = modules.get(name, _summary([]))
        sc, note = _module_scale(s)
        module_scales[name] = sc
        module_notes[name] = note

    risk = 1.0
    notes = []
    dd = _num(nav.get('drawdown'), 0.0)
    vol = _num(nav.get('vol'), 0.0)
    if dd <= -0.20:
        risk *= 0.55
        notes.append('净值回撤>{:.0%}，风险降到 0.55'.format(abs(dd)))
    elif dd <= -0.12:
        risk *= 0.75
        notes.append('净值回撤>{:.0%}，风险降到 0.75'.format(abs(dd)))
    elif dd <= -0.07:
        risk *= 0.90
        notes.append('净值回撤>{:.0%}，风险降到 0.90'.format(abs(dd)))
    if vol >= 0.40:
        risk *= 0.85
        notes.append('已实现年化波动>{:.0%}，风险再降 15%'.format(vol))
    # v22.9：低波动只有在“已经证明有正期望”时才是风险预算扩张的理由。
    # 原逻辑对 vol<=15% 一律乘 1.10：02 在负期望、低仓位空转时已实现波动仅 11.35%，
    # 反而被上调风险，与“只收紧不放宽”的矛盾最直接。现在要求样本数达标、滚动期望为正且
    # 盈亏比>=1，三个条件同时满足才允许低波加权；空仓或亏损造成的低波不再触发。
    if (overall['n'] >= MIN_TRADES and overall['expectancy'] > 0
            and overall['profit_factor'] >= 1.0
            and vol > 0 and vol <= 0.15):
        risk *= 1.10
        notes.append('已实现年化波动<15%且滚动期望为正，风险小幅上调')

    if overall['n'] >= MIN_TRADES:
        if overall['expectancy'] <= 0:
            # v22.9：负期望按统计证据分级，而不是一律 -20%。
            # t<=-1.5 说明“负边”不太像小样本噪声，风险再收紧到 0.70；
            # 同时 mode 置为 defensive，让日报/看板明确显示策略处于防守状态。
            if _num(overall.get('t_stat'), 0.0) <= -1.5:
                risk *= 0.70
                notes.append('滚动期望为负且 t={:.2f}<=-1.5，风险降 30%'.format(
                    _num(overall.get('t_stat'), 0.0)))
            else:
                risk *= 0.80
                notes.append('整体滚动期望为负，风险降 20%')
        elif overall['posterior_wr'] >= 0.55 and overall['profit_factor'] >= 1.4:
            risk *= 1.10
            notes.append('整体胜率/盈亏比达标，风险上调 10%')
        # Kelly 只做上限参考：超过 0.25 也不允许把风险缩放推到 1.2 以上。
        if overall['kelly'] >= 0.25:
            notes.append('Kelly 上限参考 {:.2f}，仍受 1.2 倍硬顶约束'.format(overall['kelly']))
    risk = _clamp(risk, 0.50, 1.20)
    max_pos = int(_clamp(round(base['max_pos'] * risk), 2, base['max_pos']))
    max_w = _clamp(base['max_w'] * risk, base['max_w'] * 0.50, base['max_w'])
    if (overall['n'] >= MIN_TRADES and overall['expectancy'] < 0
            and overall['profit_factor'] < 1.0):
        mode = 'defensive'
    elif risk <= 0.60:
        mode = 'defensive'
    else:
        mode = 'normal'

    return {
        'account': ACCOUNT_NAMES[tag],
        'mode': mode,
        'risk_scalar': round(risk, 4),
        'max_pos': max_pos,
        'max_w': round(max_w, 4),
        'stop_loss': base['stop_loss'],
        'module_scale': {k: round(v, 3) for k, v in module_scales.items()},
        'module_notes': module_notes,
        'overall': overall,
        'modules': modules,
        'nav': nav,
        'notes': notes or ['无回撤/波动异常，保持基础风险'],
    }


def _valid_from():
    try:
        from trading_calendar import next_trading_day
        return next_trading_day(date.today()).strftime('%Y-%m-%d')
    except Exception:
        # 退化：跳过周末，至少不会把周五的参数用到周六。
        d = date.today()
        for _ in range(7):
            d = date.fromordinal(d.toordinal() + 1)
            if d.weekday() < 5:
                break
        return d.strftime('%Y-%m-%d')


def compute(write=True):
    accounts = {}
    for tag in ('01', '02'):
        state = _load(STATE_PATHS[tag], {})
        nav = _nav_stats(ACCOUNT_NAMES[tag])
        accounts[tag] = compute_account(tag, state, nav)
    payload = {
        'version': 'v1',
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'valid_from': _valid_from(),
        'accounts': accounts,
        'principles': {
            'prior_win_rate': PRIOR_WR,
            'prior_trades': PRIOR_N,
            'min_trades': MIN_TRADES,
            'risk_cap': [0.50, 1.20],
            'kelly_usage': '只做风险上限参考，不直接下注',
        },
    }
    if write:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        tmp = OUT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, OUT)
    return payload


def load(tag):
    """策略侧调用：只接受 valid_from 已经到的参数，过期/损坏一律返回空。"""
    data = _load(OUT, {})
    try:
        if str(data.get('valid_from') or '') > date.today().strftime('%Y-%m-%d'):
            return {}
        return data.get('accounts', {}).get(tag) or {}
    except Exception:
        return {}


if __name__ == '__main__':
    payload = compute()
    print(json.dumps({
        'out': OUT,
        'valid_from': payload['valid_from'],
        'accounts': {k: {
            'mode': v['mode'], 'risk_scalar': v['risk_scalar'],
            'max_pos': v['max_pos'], 'max_w': v['max_w'],
            'n': v['overall']['n'], 'notes': v['notes'],
        } for k, v in payload['accounts'].items()},
    }, ensure_ascii=False, indent=2))
