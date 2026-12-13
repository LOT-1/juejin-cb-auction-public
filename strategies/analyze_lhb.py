# -*- coding: utf-8 -*-
"""龙虎榜席位画像：官方战绩 + 近两月实际次日超额 + 当前活跃度。"""
import json
import os
import sys

import numpy as np
import pandas as pd

BASE = r'C:\Users\user\掘金'
LHB = os.path.join(BASE, 'data_lhb')
OUT = os.path.join(LHB, 'seat_profiles.json')
CLOSE = os.path.join(BASE, 'data_all', 'mx_close.parquet')

ALIASES = {
    '章盟主': ['上海长宁区江苏路', '宁波广福街'],
    '作手新一': ['南京太平南路', '武汉紫阳东路'],
    '陈小群': ['大连黄河路'],
    '消闲派': ['宜昌沿江大道'],
    '徐晓': ['上海虹桥路'],
    '桑田路': ['宁波桑田路'],
    '方新侠': ['西安朱雀大街'],
    '佛山无影脚': ['佛山绿景路', '季华六路'],
    '炒股养家': ['上海红宝石路', '宛平南路', '上海分公司'],
    '赵老哥': ['绍兴', '淮海中路'],
    '上塘路': ['杭州环城北路'],
    '成都系': ['成都北一环路'],
    '呼家楼': ['北京呼家楼'],
    '越王大道': ['河源越王大道'],
    '宁波敢死队': ['宁波解放南路'],
}

CHANNEL_KW = ['拉萨', '深股通专用', '沪股通专用', '机构专用', '自然人', '总部']


def norm_symbol(secucode):
    if not isinstance(secucode, str) or '.' not in secucode:
        return None
    code, mkt = secucode.split('.', 1)
    if mkt == 'SH':
        return 'SHSE.' + code
    if mkt == 'SZ':
        return 'SZSE.' + code
    return None


def load_close():
    px = pd.read_parquet(CLOSE)
    px.index = pd.to_datetime(px.index)
    return px


def calc_returns(px):
    ret1 = px.pct_change().shift(-1)          # d -> d+1
    ret5 = px.shift(-5) / px - 1.0            # d -> d+5
    m1 = ret1.median(axis=1)
    m5 = ret5.median(axis=1)
    return ret1, ret5, m1, m5


def norm_seat(name):
    name = str(name)
    for token in ('股份有限公司', '有限责任公司', '有限公司'):
        name = name.replace(token, '')
    return name


def num(x, default=0.0):
    return float(x) if pd.notna(x) else default


def main():
    px = load_close()
    ret1, ret5, m1, m5 = calc_returns(px)
    dates = list(px.index)

    buy = pd.read_csv(os.path.join(LHB, 'seat_buy_recent.csv'))
    sell = pd.read_csv(os.path.join(LHB, 'seat_sell_recent.csv'))
    for df in (buy, sell):
        df['date'] = pd.to_datetime(df['TRADE_DATE']).dt.normalize()
        df['symbol'] = df['SECUCODE'].map(norm_symbol)
        for c in ('BUY', 'SELL', 'NET'):
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0.0)
        # 同一席位同一股票同一天可能因多条上榜原因重复出现，先按金额去重
        df.drop_duplicates(subset=['date', 'SECURITY_CODE', 'OPERATEDEPT_CODE', 'OPERATEDEPT_NAME',
                                   'BUY', 'SELL'], inplace=True)

    # 只保留有后续行情的交易日；12-08 留给当前信号
    perf_dates = set(dates[:-1])
    buy_p = buy[buy['date'].isin(perf_dates) & buy['symbol'].notna()].copy()
    sell_p = sell[sell['date'].isin(perf_dates) & sell['symbol'].notna()].copy()

    buy_rows = []
    for _, r in buy_p.iterrows():
        sym, d = r['symbol'], r['date']
        if sym not in px.columns or d not in px.index:
            continue
        i = px.index.get_loc(d)
        if i + 1 >= len(px):
            continue
        p0 = px[sym].iloc[i]
        p1 = px[sym].iloc[i + 1]
        p5 = px[sym].iloc[i + 5] if i + 5 < len(px) else np.nan
        if not np.isfinite(p0) or p0 <= 0:
            continue
        r1 = p1 / p0 - 1.0 if np.isfinite(p1) else np.nan
        r5 = p5 / p0 - 1.0 if np.isfinite(p5) else np.nan
        buy_rows.append({
            'date': d, 'symbol': sym, 'code': r['SECURITY_CODE'],
            'name': r.get('SECURITY_NAME_ABBR', ''),
            'seat': r['OPERATEDEPT_NAME'], 'buy': r['BUY'], 'sell': r['SELL'], 'net': r['NET'],
            'ret1': r1, 'ret5': r5,
            'ex1': r1 - m1.iloc[i] if np.isfinite(r1) else np.nan,
            'ex5': r5 - m5.iloc[i] if np.isfinite(r5) else np.nan,
        })
    ev = pd.DataFrame(buy_rows)
    print('buy events with returns', len(ev))

    grp = ev.groupby('seat')
    prof = pd.DataFrame({
        'events': grp.size(),
        'stocks': grp['symbol'].nunique(),
        'buy': grp['buy'].sum(),
        'sell': grp['sell'].sum(),
        'net': grp['net'].sum(),
        'avg_net': grp['net'].mean(),
        'med_net': grp['net'].median(),
        'max_net': grp['net'].max(),
        'd1_win': grp['ret1'].apply(lambda s: (s > 0).mean()),
        'd1_ex_win': grp['ex1'].apply(lambda s: (s > 0).mean()),
        'd1_ex_med': grp['ex1'].median(),
        'd1_ex_mean': grp['ex1'].mean(),
        'd5_ex_win': grp['ex5'].apply(lambda s: (s > 0).mean()),
        'd5_ex_med': grp['ex5'].median(),
        'last_date': grp['date'].max(),
    }).reset_index()
    prof['net_ratio'] = prof['net'] / prof['buy'].replace(0, np.nan)
    prof['avg_ticket'] = prof['buy'] / prof['events']

    prof['seat_key'] = prof['seat'].map(norm_seat)
    rank = pd.read_csv(os.path.join(LHB, 'seat_rank.csv'))
    rank['seat_key'] = rank['OPERATEDEPT_NAME'].map(norm_seat)
    r1 = rank[rank['STATISTICSCYCLE'] == 1].copy()
    r4 = rank[rank['STATISTICSCYCLE'] == 4].copy()
    cols = ['seat_key', 'RISE_PROBABILITY_1DAY', 'AVERAGE_INCREASE_1DAY',
            'TOTAL_BUYER_SALESTIMES_1DAY', 'RISE_PROBABILITY_5DAY',
            'AVERAGE_INCREASE_5DAY', 'TOTAL_BUYER_SALESTIMES_5DAY']
    r1 = r1[cols].rename(columns={
        'RISE_PROBABILITY_1DAY': 'off_win1_m1', 'AVERAGE_INCREASE_1DAY': 'off_avg1_m1',
        'TOTAL_BUYER_SALESTIMES_1DAY': 'off_n1_m1',
        'RISE_PROBABILITY_5DAY': 'off_win5_m1', 'AVERAGE_INCREASE_5DAY': 'off_avg5_m1',
        'TOTAL_BUYER_SALESTIMES_5DAY': 'off_n5_m1',
    })
    r4 = r4[cols].rename(columns={
        'RISE_PROBABILITY_1DAY': 'off_win1_y1', 'AVERAGE_INCREASE_1DAY': 'off_avg1_y1',
        'TOTAL_BUYER_SALESTIMES_1DAY': 'off_n1_y1',
        'RISE_PROBABILITY_5DAY': 'off_win5_y1', 'AVERAGE_INCREASE_5DAY': 'off_avg5_y1',
        'TOTAL_BUYER_SALESTIMES_5DAY': 'off_n5_y1',
    })
    prof = prof.merge(r1, on='seat_key', how='left')
    prof = prof.merge(r4, on='seat_key', how='left')

    # 通道/散户标记
    def is_channel(name):
        return any(k in name for k in CHANNEL_KW)
    prof['channel'] = prof['seat'].apply(is_channel)

    # 综合分：优先近一年官方 T+1 胜率，叠加近两月实际超额
    def score(r):
        if r['channel'] or r['events'] < 5:
            return np.nan
        s = 0.0
        s += 0.35 * (num(r['off_win1_y1'], 45.0) / 100.0)
        s += 0.25 * num(r['d1_ex_win'], 0.45)
        s += 0.20 * np.clip(num(r['d1_ex_med']) / 2.0 + 0.5, 0, 1)
        s += 0.10 * np.clip(num(r['off_avg1_y1']) / 2.0 + 0.5, 0, 1)
        s += 0.10 * np.clip(np.log1p(r['events']) / np.log(40), 0, 1)
        return s
        return s
    prof['score'] = prof.apply(score, axis=1)
    prof = prof.sort_values('score', ascending=False)
    prof.to_csv(os.path.join(LHB, 'seat_profiles.csv'), index=False, encoding='utf-8-sig')
    print('\nTop pure seats by composite:')
    show = ['seat', 'events', 'stocks', 'net_ratio', 'd1_ex_win', 'd1_ex_med', 'd5_ex_med',
            'off_win1_y1', 'off_avg1_y1', 'off_n1_y1', 'score']
    print(prof[(~prof['channel']) & (prof.events >= 5)][show].head(30).to_string(index=False))
    print('\nWorst pure seats (events>=8):')
    print(prof[(~prof['channel']) & (prof.events >= 8)][show].tail(20).to_string(index=False))

    # 别名匹配
    print('\nAlias matching:')
    for alias, kws in ALIASES.items():
        m = prof[prof['seat'].apply(lambda x: any(k in x for k in kws))]
        if len(m):
            for _, r in m.sort_values('events', ascending=False).head(2).iterrows():
                print(alias, '|', r['seat'], '| events', int(r['events']), '| d1_ex', round(r['d1_ex_med'], 3) if pd.notna(r['d1_ex_med']) else None,
                      '| off_y1', round(r['off_win1_y1'], 1) if pd.notna(r['off_win1_y1']) else None,
                      '| net', round(r['net'] / 1e8, 2))
        else:
            print(alias, '| NOT FOUND in recent data')

    # 当前 12-08 席位买入强度
    today = buy[buy['date'] == pd.Timestamp('2026-12-08')].copy()
    today['seat'] = today['OPERATEDEPT_NAME']
    today['net_yi'] = today['NET'] / 1e8
    cur = today.groupby('seat').agg(events=('symbol', 'nunique'), buy_yi=('BUY', lambda s: s.sum() / 1e8),
                                    sell_yi=('SELL', lambda s: s.sum() / 1e8), net_yi=('NET', lambda s: s.sum() / 1e8)).reset_index()
    cur = cur.sort_values('net_yi', ascending=False)
    print('\nCurrent 12-08 top buy seats:')
    print(cur.head(25).to_string(index=False))

    # 当前 12-08 个股净买
    dcur = pd.read_csv(os.path.join(LHB, 'daily_20261208.csv'))
    dcur['net_yi'] = pd.to_numeric(dcur['BILLBOARD_NET_AMT'], errors='coerce') / 1e8
    dcur = dcur.sort_values('net_yi', ascending=False)
    print('\nCurrent 12-08 top stocks by billboard net:')
    print(dcur[['SECURITY_NAME_ABBR', 'SECURITY_CODE', 'CHANGE_RATE', 'net_yi', 'EXPLANATION']].head(20).to_string(index=False))

    # 保存当前与别名
    payload = {
        'generated': pd.Timestamp.now().strftime('%Y-%m-%d %H:%M'),
        'events': len(ev),
        'top': prof[~prof['channel']].head(30).to_dict('records'),
        'current_seats': cur.head(40).to_dict('records'),
        'current_stocks': dcur.head(30).to_dict('records'),
    }
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
    print('\nsaved', OUT)


if __name__ == '__main__':
    main()
