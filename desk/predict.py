# coding=utf-8
"""用和线上策略完全一致的算法，算出下一个交易日开盘它会怎么动。

用途：收盘后跑一遍，就能知道 09:35 那个进程到底打算买什么、买多少，
不用等到第二天看日志。这里只读数据不下单。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
from gm.api import *

TOKEN = "REDACTED_EMGM_TOKEN"
ACCOUNT_ID = "00000006-0000-4000-8000-000000000006"
ACCOUNT_NAME = "**ST"

UNIVERSE = [
    'SHSE.510300', 'SHSE.510500', 'SZSE.159915', 'SHSE.588000',
    'SHSE.512100', 'SHSE.518880', 'SHSE.513100', 'SHSE.511260',
    'SHSE.512880', 'SHSE.512480', 'SHSE.515030', 'SHSE.510880',
    'SHSE.513050', 'SZSE.159920', 'SHSE.512690', 'SHSE.512010',
]
DEFENSIVE = 'SHSE.511260'
BENCH = 'SHSE.510300'
TARGET_VOL = 0.22
CRASH_DD = 0.10
HOLD_NUM = 2
GRADED_BAND = 0.02
REGIME_WEEKS = 52
STOP_MA = 40
MAX_CORR = 0.80   # v11：第二只要和第一只不同源


def _corr(sa, sb, weeks=60):
    """周收益相关，和 main.py、回测同一口径（60 个周收益率）。"""
    wa = sa.resample('W-FRI').last().pct_change().iloc[-weeks:]
    wb = sb.resample('W-FRI').last().pct_change().iloc[-weeks:]
    z = pd.concat([wa, wb], axis=1).dropna()
    if len(z) < 20:
        return 1.0
    return float(z.iloc[:, 0].corr(z.iloc[:, 1]))

NAMES = {
    'SHSE.510300': '沪深300', 'SHSE.510500': '中证500', 'SZSE.159915': '创业板',
    'SHSE.588000': '科创50', 'SHSE.512100': '中证1000', 'SHSE.518880': '黄金',
    'SHSE.513100': '纳指', 'SHSE.511260': '十年国债', 'SHSE.512880': '证券',
    'SHSE.512480': '半导体', 'SHSE.515030': '新能源车', 'SHSE.510880': '红利',
    'SHSE.513050': '中概互联', 'SZSE.159920': '恒生', 'SHSE.512690': '酒',
    'SHSE.512010': '医药',
}


def closes(symbol, count=130, adjust=ADJUST_PREV):
    try:
        # 必须和线上 main.py 一样用前复权。这里原来是 ADJUST_NONE，算出的
        # 52 周线是 4.622，而策略内部是 4.606——作战单和实际执行对不上。
        # 破位止损那段的均线要跟实时现价同基准，所以单独传 ADJUST_NONE。
        df = history_n(symbol=symbol, frequency='1d', count=count,
                       fields='close,eob', adjust=adjust, df=True)
        if df is None or len(df) < 70:
            return None
        return df
    except Exception as exc:
        print('取数失败 {}: {}'.format(symbol, exc))
        return None


def main():
    set_token(TOKEN)

    # 52 周线风控（2026-12 由 40 周加长，依据 backtest_v11）
    b = closes(BENCH, 300)
    if b is None:
        print('基准取数失败，退出')
        return
    b['eob'] = pd.to_datetime(b['eob'])
    weekly = b.set_index('eob')['close'].resample('W-FRI').last().dropna()
    ma52 = weekly.rolling(REGIME_WEEKS).mean()
    ratio = float(weekly.iloc[-1] / ma52.iloc[-1] - 1)
    high60 = float(b['close'].tail(60).max())
    last = float(b['close'].iloc[-1])
    dd = float(last / high60 - 1)

    # v9：不再 0/100，按偏离度给仓位
    e = min(1.0, max(0.0, (ratio + GRADED_BAND) / (2.0 * GRADED_BAND)))
    if dd < -CRASH_DD:
        e = 0.0

    print('数据截止：{}'.format(b['eob'].iloc[-1].strftime('%Y-%m-%d')))
    print('沪深300 收盘 {:.3f} ｜ {} 周线 {:.3f} ｜ 偏离 {:+.2%}'.format(
        last, REGIME_WEEKS, float(ma52.iloc[-1]), ratio))
    print('距 60 日高点 {:.2%}'.format(dd))
    print('风控判定：权益仓位 {:.0%}（52周线{}{}）'.format(
        e,
        '在上方' if ratio >= 0 else '已跌破',
        '，急跌熔断' if dd < -CRASH_DD else ''))

    if e <= 1e-6:
        print('\n下个调仓日目标：{} 100%'.format(DEFENSIVE))
        _show_position()
        return

    # 动量打分
    scored, series = [], {}
    for symbol in [s for s in UNIVERSE if s != DEFENSIVE]:
        df = closes(symbol, 320)
        if df is None:
            continue
        c = df['close'].values.astype(float)
        series[symbol] = pd.Series(c, index=pd.to_datetime(df['eob']))
        r20 = c[-1] / c[-21] - 1
        r60 = c[-1] / c[-61] - 1
        if c[-1] > c[-60:].mean() and r60 > 0:
            scored.append((symbol, 0.4 * r20 + 0.6 * r60, r20, r60))

    scored.sort(key=lambda x: x[1], reverse=True)
    print('\n合格 {} 只：'.format(len(scored)))
    for s, v, r20, r60 in scored:
        print('  {:<12} {:<8} 分 {:+.3f} ｜ 20日 {:+.1%} 60日 {:+.1%}'.format(
            s, NAMES.get(s, ''), v, r20, r60))

    if not scored:
        print('\n下个调仓日目标：无合格标的，退守 {} 100%'.format(DEFENSIVE))
        _show_position()
        return

    picked = [scored[0][0]]
    for s, _v, _a, _b in scored[1:]:
        if len(picked) >= HOLD_NUM:
            break
        if all(_corr(series[s], series[p]) <= MAX_CORR for p in picked):
            picked.append(s)
    skipped = [s for s, *_ in scored if s not in picked][:2]
    if skipped:
        print('  分散闸门：跳过 {}'.format(', '.join(
            '{}（与{}相关{:.2f}）'.format(NAMES.get(s, s), NAMES.get(picked[0], picked[0]),
                                       _corr(series[s], series[picked[0]])) for s in skipped)))
    if len(picked) < HOLD_NUM and DEFENSIVE not in picked:
        picked.append(DEFENSIVE)

    # 波动率倒数加权
    vols = {}
    for s in picked:
        df = closes(s, 70)
        if df is None:
            vols[s] = 0.02
            continue
        c = df['close'].values.astype(float)
        ret = c[1:] / c[:-1] - 1
        vols[s] = max(float(ret.std()) * (252 ** 0.5), 0.001)
    inv = {s: 1.0 / v for s, v in vols.items()}
    tot = sum(inv.values())
    w = {s: inv[s] / tot for s in picked}

    # 组合波动预算
    if len(picked) > 1:
        import numpy as np
        cols = {}
        for s in picked:
            df = closes(s, 70)
            if df is not None:
                cols[s] = df['close'].values.astype(float)[-60:]
        n = min(len(v) for v in cols.values())
        mat = np.array([[cols[s][-n + i] for s in picked] for i in range(n)], dtype=float)
        rets = mat[1:] / mat[:-1] - 1
        cov = np.cov(rets.T) * 252
        vec = np.array([w[s] for s in picked])
        pv = float(np.sqrt(max(vec @ cov @ vec, 1e-8)))
        print('\n组合年化波动 {:.1%}，预算 {:.0%}'.format(pv, TARGET_VOL))
        if pv > TARGET_VOL:
            f = TARGET_VOL / pv
            w = {s: v * f for s, v in w.items()}
            w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + (1 - f)
            print('超出预算，权益缩至 {:.0%}，其余补国债'.format(f))

    print('\n下个调仓日目标：')
    if e < 1.0:
        w = {s: v * e for s, v in w.items()}
        w[DEFENSIVE] = w.get(DEFENSIVE, 0.0) + (1.0 - e)
        print('  权益按 {:.0%} 折算，其余补国债'.format(e))
    for s, weight in sorted(w.items(), key=lambda x: -x[1]):
        print('  {:<12} {:<8} {:.1%}'.format(s, NAMES.get(s, ''), weight))
    _show_line_stop(w)
    _show_position()


def _show_line_stop(w):
    """v10 的日频止损线：每只权益自己的 40 日线。跌破就在 14:45 当天出。"""
    eq = [s for s, v in w.items() if s != DEFENSIVE and v > 0.02]
    if not eq:
        return
    print('\n破位止损线（不复权，40 日线）：')
    for s in eq:
        df = closes(s, 120, adjust=ADJUST_NONE)
        if df is None:
            continue
        c = float(df['close'].iloc[-1])
        ma = float(df['close'].tail(STOP_MA).mean())
        flag = '已破位' if c < ma else '在线上'
        print('  {:<12} {:<8} 现价 {:.3f} ｜ 40 日线 {:.3f} ｜ {}'.format(
            s, NAMES.get(s, ''), c, ma, flag))


def _show_position():
    try:
        cash = get_cash(account_id=ACCOUNT_ID)
        nav = float(cash.get('nav') or 0)
        print('\n当前账户：净值 {:,.0f} 元'.format(nav))
        for pos in get_position(account_id=ACCOUNT_ID):
            if float(pos.get('volume') or 0) <= 0:
                continue
            print('  持有 {:<12} {:>10,.0f} 股 成本 {:.3f}'.format(
                pos['symbol'], float(pos['volume']), float(pos.get('vwap') or 0)))
        if not list(get_position(account_id=ACCOUNT_ID)):
            print('  空仓（全部现金）')
    except Exception as exc:
        print('读取持仓失败: {}'.format(exc))


if __name__ == '__main__':
    import pandas as pd
    main()
