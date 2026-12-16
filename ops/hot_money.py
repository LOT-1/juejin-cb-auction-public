# -*- coding: utf-8 -*-
"""游资席位信号：把龙虎榜买卖席位翻译成 01 进攻盘可用的否决/加分项。

v2（妙想 MCP 全样本 + 617 个龙虎榜事件校验）：
- 星级净买本身没有稳定超额，只有大连黄河路/福州东街/宁波和源路这类
  “T+1 强接力”席位的小额净买才加分；上海长宁江苏路、海岸城、西安朱雀、
  西安太华等近期 T+1 负溢价的席位，净买只降权，不再当星级买入。
- 卖出否决不变：星级/弱席位/机构大额净卖 -> 不接；
- 量化总部与通道席位（中信上海分、华泰总部、国泰海通总部等）不加分、不单独否决。

v3（2026-12-09 数据宝 2025 年百强席位研究）：
- 净买入后的次日胜率超过 50% 的百强营业部只有 24 家；净卖出后次日胜率
  超过 50% 的有 95 家。净卖信号比净买信号可靠，因此把“知名席位净卖”
  从原来的 5000 万门槛下调到 3000 万，并明确标记为 veto。
- 仍不把知名游资净买当成稳定超额：只有 S_PLUS 席位的小额净买才加分，
  其余星级净买只保留中性，避免把“席位名气”误当 alpha。
"""
import json
import os
import time
from datetime import date, datetime

import pandas as pd
import requests

BASE = r'C:\Users\user\掘金'
LHB = os.path.join(BASE, 'data_lhb')
LOGS = os.path.join(BASE, 'logs')
os.makedirs(LOGS, exist_ok=True)
URL = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
HEAD = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://data.eastmoney.com/'}
_DIRECT = requests.Session()          # v20.6：直连，绕开已死的系统代理 127.0.0.1:7890
_DIRECT.trust_env = False
_DIRECT.proxies = {'http': None, 'https': None}

S_PLUS = ['大连黄河路', '福州东街', '宁波和源路']
S = ['大连黄河路', '上海松江区中山东路', '上海陆家嘴', '福州东街', '南京胜利路',
     '宁波和源路', '杭州庆春路', '上海徐汇区龙启路']
A = ['南京太平南路', '武汉紫阳东路', '宜昌沿江大道',
     '上海静安区新闸路', '成都天府大道']
C = ['宁波桑田路', '西安朱雀大街', '绍兴解放大道', '杭州环城北路', '佛山绿景路',
     '深圳香蜜湖', '广州寺右新马路', '昌都两江大道', '嘉兴中环南路',
     '海岸城海德三道', '杭州五星路', '深圳红荔西路',
     '上海长宁区江苏路', '西安太华路']
INST = ['沪股通专用', '深股通专用', '机构专用', '高盛', '摩根大通', '瑞银',
        '中信证券股份有限公司上海分公司', '中国国际金融股份有限公司上海分公司',
        '国泰海通证券股份有限公司总部']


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


def fetch(report, date_str):
    rows, page = [], 1
    while True:
        p = {'reportName': report, 'columns': 'ALL',
             'filter': "(TRADE_DATE='{}')".format(date_str),
             'pageNumber': page, 'pageSize': 500,
             'sortColumns': 'TRADE_DATE', 'sortTypes': '-1',
             'source': 'WEB', 'client': 'WEB'}
        j = {}
        for attempt in range(3):
            try:
                # 2026-12-16：系统代理 127.0.0.1:7890 死了，requests 默认会把国内站也送进代理
                # → ProxyError；这里直连（trust_env=False）。
                r = _DIRECT.get(URL, params=p, headers=HEAD, timeout=25)
                j = r.json()
                if j.get('success'):
                    break
            except Exception:
                j = {}
                time.sleep(1 + attempt)
        res = j.get('result') or {}
        data = res.get('data') or []
        rows.extend(data)
        if page >= int(res.get('pages') or 0) or not data:
            break
        page += 1
    return rows


def _save(df, path):
    df.to_csv(path, index=False, encoding='utf-8-sig')


def refresh(date_str=None):
    date_str = date_str or date.today().strftime('%Y-%m-%d')
    buy = pd.DataFrame(fetch('RPT_BILLBOARD_DAILYDETAILSBUY', date_str))
    sell = pd.DataFrame(fetch('RPT_BILLBOARD_DAILYDETAILSSELL', date_str))
    for df in (buy, sell):
        if df.empty:
            continue
        df['symbol'] = df['SECUCODE'].map(norm_symbol)
        for c in ('BUY', 'SELL', 'NET'):
            df[c] = pd.to_numeric(df[c], errors='coerce').fillna(0.0)
        df.drop_duplicates(subset=['SECURITY_CODE', 'OPERATEDEPT_CODE', 'OPERATEDEPT_NAME',
                                   'BUY', 'SELL'], inplace=True)
    _save(buy, os.path.join(LHB, 'seat_buy_{}.csv'.format(date_str.replace('-', ''))))
    _save(sell, os.path.join(LHB, 'seat_sell_{}.csv'.format(date_str.replace('-', ''))))

    rows = []
    all_syms = set(buy.get('symbol', pd.Series(dtype=str)).dropna()).union(
        set(sell.get('symbol', pd.Series(dtype=str)).dropna()))
    for sym in sorted(s for s in all_syms if isinstance(s, str)):
        b = buy[buy['symbol'] == sym] if not buy.empty else buy
        s = sell[sell['symbol'] == sym] if not sell.empty else sell
        sb = b.loc[b['OPERATEDEPT_NAME'].map(lambda x: hit(x, S + A)), 'NET'].sum() if not b.empty else 0
        ss = -s.loc[s['OPERATEDEPT_NAME'].map(lambda x: hit(x, S + A)), 'NET'].sum() if not s.empty else 0
        strong = b.loc[b['OPERATEDEPT_NAME'].map(lambda x: hit(x, S_PLUS)), 'NET'].sum() if not b.empty else 0
        weak_buy = b.loc[b['OPERATEDEPT_NAME'].map(lambda x: hit(x, C)), 'NET'].sum() if not b.empty else 0
        db = -s.loc[s['OPERATEDEPT_NAME'].map(lambda x: hit(x, C)), 'NET'].sum() if not s.empty else 0
        ib = b.loc[b['OPERATEDEPT_NAME'].map(lambda x: hit(x, INST)), 'NET'].sum() if not b.empty else 0
        isell = -s.loc[s['OPERATEDEPT_NAME'].map(lambda x: hit(x, INST)), 'NET'].sum() if not s.empty else 0
        rows.append({'symbol': sym, 'star_buy': float(sb), 'star_sell': float(ss),
                     'strong_buy': float(strong), 'weak_buy': float(weak_buy),
                     'dump_sell': float(db), 'inst_buy': float(ib), 'inst_sell': float(isell)})
    sig = pd.DataFrame(rows)
    if not sig.empty:
        sig['veto'] = ((sig.star_sell >= 3e7) & (sig.star_sell > sig.star_buy.clip(lower=0) * 0.5)) | \
                      (sig.dump_sell >= 3e7) | (sig.inst_sell >= 5e7)
        # 实证：星级净买本身没有稳定超额；只有强 T+1 席位的小额净买值得加分。
        sig['bonus'] = ((sig.strong_buy > 3e7) | (sig.star_buy > 1.5e8)) & \
                       (sig.star_sell <= sig.star_buy.clip(lower=0) * 0.25) & (~sig.veto)
        sig['weak_buy_flag'] = (sig.weak_buy > 1e8) & (sig.strong_buy < sig.weak_buy * 0.5) & (~sig.veto)
    sig.to_csv(os.path.join(LOGS, 'seat_signal_{}.csv'.format(date_str.replace('-', ''))),
               index=False, encoding='utf-8-sig')
    payload = {'date': date_str, 'generated': datetime.now().strftime('%Y-%m-%d %H:%M'),
               'symbols': {r['symbol']: {k: (bool(v) if k in ('veto', 'bonus', 'weak_buy_flag') else float(v))
                                          for k, v in r.items() if k != 'symbol'} for _, r in sig.iterrows()}}
    with open(os.path.join(LOGS, 'seat_signal_latest.json'), 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print('seat signal', date_str, len(sig), 'veto', int(sig.veto.sum()) if not sig.empty else 0,
          'bonus', int(sig.bonus.sum()) if not sig.empty else 0,
          'weak_buy', int(sig.weak_buy_flag.sum()) if not sig.empty else 0)
    return payload


def load_signal():
    try:
        with open(os.path.join(LOGS, 'seat_signal_latest.json'), 'r', encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return {'date': '', 'symbols': {}}


def score(symbol):
    """返回 {'adj': 分值, 'veto': 是否否决, 'label': 说明}；无数据时中性。"""
    sig = load_signal().get('symbols', {}).get(symbol)
    if not sig:
        return {'adj': 0.0, 'veto': False, 'label': '无席位数据'}
    star_sell = float(sig.get('star_sell') or 0.0)
    star_buy = float(sig.get('star_buy') or 0.0)
    dump_sell = float(sig.get('dump_sell') or 0.0)
    inst_sell = float(sig.get('inst_sell') or 0.0)
    # 2025 年百强席位：净卖出信号远比净买入可靠。知名席位净卖 >=3000 万
    # 且超过净买的 50%，直接 veto；弱席位/机构大额净卖沿用原阈值。
    if (star_sell >= 3e7 and star_sell > max(star_buy, 0.0) * 0.5) or \
            dump_sell >= 3e7 or inst_sell >= 5e7:
        return {'adj': -0.10, 'veto': True, 'label': '席位净卖'}
    if sig.get('veto'):
        return {'adj': -0.08, 'veto': True, 'label': '星级/机构净卖'}
    if sig.get('bonus'):
        return {'adj': 0.04, 'veto': False, 'label': '强席位净买'}
    if sig.get('weak_buy_flag'):
        return {'adj': -0.04, 'veto': False, 'label': '弱席位净买'}
    return {'adj': 0.0, 'veto': False, 'label': '席位中性'}


if __name__ == '__main__':
    refresh()
