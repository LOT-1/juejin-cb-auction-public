# -*- coding: utf-8 -*-
"""事件研究：2-3 板候选 + 龙虎榜星级席位净买/净卖，次日收益对比。

候选用全市场日线重建连板（不依赖东财涨停池的历史保留窗口），
龙虎榜用 2026-10-08 至 2026-12-08 的买卖席位明细。
"""
import os
import sys

import numpy as np
import pandas as pd

BASE = r'C:\Users\user\掘金'
LHB = os.path.join(BASE, 'data_lhb')
CLOSE = os.path.join(BASE, 'data_all', 'mx_close.parquet')

# 基于近一年官方 T+1 战绩 + 近两月实际次日超额，人工分档（只做研究，不是永久标签）
S = ['大连黄河路', '上海松江区中山东路', '上海陆家嘴', '福州东街', '南京胜利路',
     '宁波和源路', '杭州庆春路', '上海徐汇区龙启路', '上海徐汇区瑞平路']
A = ['上海长宁区江苏路', '南京太平南路', '武汉紫阳东路', '宜昌沿江大道',
     '上海静安区新闸路', '湛江万豪世家', '成都天府大道']
C = ['宁波桑田路', '西安朱雀大街', '绍兴解放大道', '杭州环城北路', '佛山绿景路',
     '深圳香蜜湖', '广州寺右新马路', '昌都两江大道', '嘉兴中环南路',
     '海岸城海德三道', '杭州五星路', '深圳红荔西路']
Q = ['开源证券股份有限公司西安太华路', '开源证券股份有限公司西安西大街',
     '高盛', '摩根大通', '瑞银', '沪股通专用', '深股通专用', '机构专用', '总部',
     '拉萨', '自然人', '中小投资者', '国信证券股份有限公司浙江互联网']


def norm_symbol(secucode):
    if not isinstance(secucode, str) or '.' not in secucode:
        return None
    code, mkt = secucode.split('.', 1)
    if mkt == 'SH':
        return 'SHSE.' + code
    if mkt == 'SZ':
        return 'SZSE.' + code
    return None


def hit(name, keys):
    return any(k in str(name) for k in keys)


def sum_net(df, keys):
    if df is None or df.empty or 'NET' not in df.columns:
        return 0.0
    mask = df['OPERATEDEPT_NAME'].map(lambda x: hit(x, keys))
    return float(pd.to_numeric(df.loc[mask, 'NET'], errors='coerce').fillna(0).sum())


def build_streak(px):
    """按板块涨停阈值重建连续涨停数。"""
    pct = px.pct_change()
    flag = pd.DataFrame(False, index=px.index, columns=px.columns)
    for col in px.columns:
        code = col.split('.')[-1]
        if code.startswith(('300', '301', '688', '689')):
            th = 0.195
        elif code.startswith(('8', '4', '920')):
            th = 0.295
        else:
            th = 0.095
        flag[col] = pct[col] >= th
    streak = flag.astype(int).copy()
    for i in range(1, len(streak)):
        streak.iloc[i] = (streak.iloc[i - 1] + 1) * flag.iloc[i]
    return streak


def main():
    px = pd.read_parquet(CLOSE)
    px.index = pd.to_datetime(px.index)
    ret1 = px.pct_change().shift(-1)
    mkt = ret1.median(axis=1)
    streak = build_streak(px)

    # 最近两个月候选
    dates = [d for d in px.index if pd.Timestamp('2026-10-09') <= d <= pd.Timestamp('2026-12-07')]
    rows = []
    for d in dates:
        s = streak.loc[d]
        cand = s[s.isin([2, 3])]
        for sym, lbc in cand.items():
            if sym not in px.columns:
                continue
            i = px.index.get_loc(d)
            if i + 1 >= len(px):
                continue
            r = ret1[sym].iloc[i]
            if not np.isfinite(r):
                continue
            rows.append({'date': d.strftime('%Y-%m-%d'), 'symbol': sym, 'lbc': int(lbc),
                         'ret1': float(r), 'ex1': float(r - mkt.iloc[i])})
    cand = pd.DataFrame(rows)
    print('candidates', len(cand), 'dates', cand.date.nunique())

    buy = pd.read_csv(os.path.join(LHB, 'seat_buy_recent.csv'))
    sell = pd.read_csv(os.path.join(LHB, 'seat_sell_recent.csv'))
    for df in (buy, sell):
        df['date'] = pd.to_datetime(df['TRADE_DATE']).dt.normalize()
        df['symbol'] = df['SECUCODE'].map(norm_symbol)
        for c in ('BUY', 'SELL', 'NET'):
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0.0)
        df.drop_duplicates(subset=['date', 'SECURITY_CODE', 'OPERATEDEPT_CODE', 'OPERATEDEPT_NAME',
                                   'BUY', 'SELL'], inplace=True)
    buy['date_s'] = buy['date'].dt.strftime('%Y-%m-%d')
    sell['date_s'] = sell['date'].dt.strftime('%Y-%m-%d')

    out = []
    for _, c in cand.iterrows():
        b = buy[(buy.date_s == c['date']) & (buy.symbol == c['symbol'])]
        s = sell[(sell.date_s == c['date']) & (sell.symbol == c['symbol'])]
        sb = sum_net(b, S + A)
        ss = -sum_net(s, S + A)
        db = -sum_net(s, C)
        qb = sum_net(b, Q)
        has_seat = len(b) > 0 or len(s) > 0
        if not has_seat:
            sig = 'no_data'
        elif ss > max(0, sb) * 0.25 or db > 0:
            sig = 'star_sell'
        elif sb > 0:
            sig = 'star_buy'
        else:
            sig = 'neutral'
        out.append(dict(c, star_buy=sb, star_sell=ss, dump_sell=db, quant_buy=qb, sig=sig))
    ev = pd.DataFrame(out)
    ev.to_csv(os.path.join(LHB, 'event_2_3_board_seat.csv'), index=False, encoding='utf-8-sig')

    print('\nOverall by signal:')
    print(ev.groupby('sig').agg(n=('ret1', 'size'), ret=('ret1', 'mean'),
                                win=('ret1', lambda s: (s > 0).mean()),
                                ex=('ex1', 'mean'), ex_win=('ex1', lambda s: (s > 0).mean()),
                                ex_med=('ex1', 'median')).to_string())
    print('\nBy lbc and signal:')
    print(ev.groupby(['lbc', 'sig']).agg(n=('ret1', 'size'), ret=('ret1', 'mean'),
                                         win=('ret1', lambda s: (s > 0).mean()),
                                         ex=('ex1', 'mean'), ex_med=('ex1', 'median')).to_string())
    print('\nStar buy events top by amount:')
    print(ev[ev.sig == 'star_buy'].sort_values('star_buy', ascending=False).head(15).to_string(index=False))


if __name__ == '__main__':
    main()
