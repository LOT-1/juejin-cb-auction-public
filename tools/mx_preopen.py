# coding=utf-8
"""盘前妙想研究条：用 mx-ds-mcp 生成 research/mx_regime_latest.json。

用法（PowerShell）：
  $env:EM_API_KEY="em_..."
  python mx_preopen.py

输出给两个策略读：
  01 v67：mode=caution/risk_off 时压仓位；
  02 v6：cb_regime=hot/neutral/cold 时决定高价弹性与阶段仓位。

密钥只从环境变量 EM_API_KEY 读取，不落盘、不打印。
"""
import json
import os
import sys
from datetime import datetime

import mx_mcp
from trading_calendar import is_trading_day, next_trading_day, prev_trading_day

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'research', 'mx_regime_latest.json')
os.makedirs(os.path.dirname(OUT), exist_ok=True)


def _data(resp):
    text = resp['result']['content'][0]['text']
    payload = json.loads(text)
    return payload['data'][0]


def _num(v):
    s = str(v).strip().replace(',', '')
    mult = 1.0
    if s.endswith('万亿'):
        mult, s = 1e12, s[:-2]
    elif s.endswith('亿'):
        mult, s = 1e8, s[:-1]
    elif s.endswith('万'):
        mult, s = 1e4, s[:-1]
    elif s.endswith('%'):
        mult, s = 1.0, s[:-1]
    elif s.endswith('元'):
        mult, s = 1.0, s[:-1]
    elif s.endswith('家'):
        mult, s = 1.0, s[:-1]
    try:
        return float(s) * mult
    except Exception:
        return None


def _rows(block):
    cols = block['columns']
    return [dict(zip(cols, r)) for r in block['items']]


def _col(row, key):
    for k, v in row.items():
        if key in k:
            return v
    return None


def _breadth(data_date):
    block = _data(mx_mcp.rpc('tools/call', {
        'name': 'mx_ashare_finance_data',
        'arguments': {'query': '全部A股近20个交易日每日上涨家数、下跌家数、成交额'},
    }, req_id=10))
    cols = block['columns']
    rows = {r[0]: r[1:] for r in block['items']}
    dates = [c[:10] for c in cols[1:]]
    out = []
    for i, d in enumerate(dates):
        up = _num(rows.get('上涨家数', [None] * 99)[i]) if i < len(rows.get('上涨家数', [])) else None
        down = _num(rows.get('下跌家数', [None] * 99)[i]) if i < len(rows.get('下跌家数', [])) else None
        amt = _num(rows.get('成交额(合计)', [None] * 99)[i]) if i < len(rows.get('成交额(合计)', [])) else None
        ratio = up / (up + down) if up is not None and down and up + down else None
        out.append({'date': d, 'up': up, 'down': down,
                    'amount_yi': round(amt / 1e8, 0) if amt else None,
                    'up_ratio': round(ratio, 3) if ratio is not None else None})
    return out


def _etf(data_date):
    block = _data(mx_mcp.rpc('tools/call', {
        'name': 'mx_fund_finance_data',
        'arguments': {'query': '华泰柏瑞沪深300ETF(510300)近30个交易日收盘价'},
    }, req_id=11))
    cols = block['columns']
    rows = {r[0]: r[1:] for r in block['items']}
    dates = [c[:10] for c in cols[1:]]
    closes = [_num(v) for v in rows.get('收盘价', [])]
    out = [{'date': d, 'close': c} for d, c in zip(dates, closes) if c]
    out.sort(key=lambda x: x['date'])
    closes = [x['close'] for x in out]
    def ma(n):
        return round(sum(closes[-n:]) / n, 4) if len(closes) >= n else None
    def slope(n):
        if len(closes) < n + 5:
            return None
        a, b = closes[-n - 5:-5], closes[-n:]
        return round((sum(b) / len(b)) / (sum(a) / len(a)) - 1, 4)
    return {'last': out[-1]['close'] if out else None,
            'ma20': ma(20), 'ma20_slope5': slope(20),
            'above_ma20': round(closes[-1] / ma(20) - 1, 4) if out and ma(20) else None}


def _sectors(data_date):
    q = '东方财富行业板块{}成交额、涨跌幅、主力净额，按成交额从高到低排序，取前30个板块'.format(data_date)
    block = _data(mx_mcp.rpc('tools/call', {
        'name': 'mx_stocks_screener', 'arguments': {'query': q},
    }, req_id=12))
    out = []
    for r in _rows(block):
        name = _col(r, '板块名称')
        pct = _num(_col(r, '涨跌幅'))
        amt = _num(_col(r, '成交额'))
        net = _num(_col(r, '主力净额'))
        if name:
            out.append({'name': name, 'pct': pct, 'amount_yi': round(amt / 1e8, 2) if amt else None,
                        'net_yi': round(net / 1e8, 2) if net else None})
    out.sort(key=lambda x: -(x.get('pct') if x.get('pct') is not None else -99))
    return out


def _cb(data_date):
    q = ('{}全部可转债，列出代码、名称、正股名称、收盘价、涨跌幅、成交额、换手率、'
         '转股溢价率、纯债溢价率、剩余规模，按成交额从高到低排序，取前500只').format(data_date)
    block = _data(mx_mcp.rpc('tools/call', {
        'name': 'mx_stocks_screener', 'arguments': {'query': q},
    }, req_id=13))
    recs = []
    for r in _rows(block):
        price = _num(_col(r, '最新价'))
        if not price or price <= 0:
            continue
        recs.append({'price': price, 'pct': _num(_col(r, '涨跌幅')),
                     'amt': _num(_col(r, '成交额')), 'prem': _num(_col(r, '转股溢价率'))})
    if not recs:
        return {}
    ups = sum(1 for x in recs if (x['pct'] or 0) > 0)
    prices = sorted(x['price'] for x in recs)
    high = [x for x in recs if x['price'] >= 150]
    return {'n': len(recs), 'up_ratio': round(ups / len(recs), 3),
            'median_price': round(prices[len(prices) // 2], 2),
            'high_avg_pct': round(sum((x['pct'] or 0) for x in high) / len(high), 2) if high else None,
            'high_n': len(high),
            'total_amt_yi': round(sum((x['amt'] or 0) for x in recs) / 1e8, 1)}


def _news(data_date):
    q = '{}A股复盘、涨停梯队、资金情绪、游资席位'.format(data_date)
    block = _data(mx_mcp.rpc('tools/call', {
        'name': 'mx_finance_search_news',
        'arguments': {'query': q, 'size': 8, 'chunkType': 'chunk'},
    }, req_id=14))
    titles = []
    for r in _rows(block)[:8]:
        t = _col(r, '标题') or ''
        if t:
            titles.append(str(t)[:80])
    return titles


def main():
    now = datetime.now()
    today = now.date()
    if is_trading_day(today):
        data_date = today if now.hour >= 15 else prev_trading_day(today)
        trade_date = today if now.hour < 10 else next_trading_day(today)
    else:
        data_date = prev_trading_day(today)
        trade_date = next_trading_day(today)
    data_date = str(data_date)
    trade_date = str(trade_date)

    mx_mcp.init()
    breadth = _breadth(data_date)
    etf = _etf(data_date)
    sectors = _sectors(data_date)
    cb = _cb(data_date)
    news = _news(data_date)

    latest = breadth[0] if breadth else {}
    prev = breadth[1] if len(breadth) > 1 else {}
    amount_change = (latest.get('amount_yi') or 0) - (prev.get('amount_yi') or 0)
    up_ratio = latest.get('up_ratio') or 0
    above = etf.get('above_ma20')
    slope = etf.get('ma20_slope5')

    if (etf.get('last') and etf.get('ma20') and above is not None and above < -0.01) or \
       (slope is not None and slope < -0.01):
        mode = 'risk_off'
        max_pos, weight, max_total = 2, 0.15, 4
    elif up_ratio >= 0.85 and (amount_change < 0 or (above is not None and above < 0.01)):
        mode = 'caution'
        max_pos, weight, max_total = 3, 0.16, 5
    elif up_ratio >= 0.60 and amount_change > 0 and (above is not None and above > 0.01):
        mode = 'offense'
        max_pos, weight, max_total = 4, 0.18, 6
    else:
        mode = 'neutral'
        max_pos, weight, max_total = 4, 0.18, 6

    cb_up = cb.get('up_ratio') or 0
    med = cb.get('median_price') or 0
    high_pct = cb.get('high_avg_pct') or 0
    if cb_up >= 0.75 and med >= 125 and high_pct > 2:
        cb_regime, cb_max_price, elastic_pos = 'hot', 160, 2
    elif cb_up < 0.50 or high_pct < -1:
        cb_regime, cb_max_price, elastic_pos = 'cold', 140, 0
    else:
        cb_regime, cb_max_price, elastic_pos = 'neutral', 150, 1
    if mode == 'risk_off':
        cb_max_price = min(cb_max_price, 150)
        elastic_pos = min(elastic_pos, 1)
    stage_cut = {'risk_off': 0.10, 'caution': 0.05}.get(mode, 0.0)
    if cb_regime == 'cold':
        stage_cut = max(stage_cut, 0.10)

    hot_sectors = []
    for s in sectors:
        name = str(s.get('name') or '').replace('Ⅱ', '').replace('Ⅲ', '').strip()
        if name and name not in hot_sectors and len(hot_sectors) < 8:
            hot_sectors.append(name)
    avoid_sectors = []
    for s in sectors[-6:]:
        name = str(s.get('name') or '').replace('Ⅱ', '').replace('Ⅲ', '').strip()
        if name and name not in avoid_sectors:
            avoid_sectors.append(name)
    avoid_sectors = avoid_sectors[-3:]
    payload = {
        'trade_date': trade_date,
        'data_date': data_date,
        'generated': now.strftime('%Y-%m-%d %H:%M'),
        'source': '妙想 MCP / mx-ds-mcp / mx_ashare_finance_data + mx_fund_finance_data + mx_stocks_screener + mx_finance_search_news',
        'mode': mode,
        'label': {'caution': '修复次日', 'risk_off': '指数风险', 'offense': '进攻', 'neutral': '中性'}.get(mode, mode),
        'max_pos': max_pos, 'max_total': max_total, 'weight': weight,
        'reason': '{}；上涨占比{:.1%}；成交{:.0f}亿，较前日{:+d}亿；510300 收盘{} / MA20 {}，高于MA20 {:.2%}，MA20 5日斜率 {:.2%}'.format(
            '宽度修复' if mode == 'caution' else '市场状态', up_ratio,
            latest.get('amount_yi') or 0, int(amount_change),
            etf.get('last'), etf.get('ma20'),
            above or 0, slope or 0),
        'hot_sectors': hot_sectors,
        'avoid_sectors': avoid_sectors,
        'watch': ['成交额能否回到1.7万亿以上', '最高板能否从4板继续抬高', '主线板块次日晋级率'],
        'cb_regime': cb_regime, 'cb_max_price': cb_max_price,
        'elastic_pos': elastic_pos, 'stage_cut': stage_cut,
        'cb_stats': cb,
        'market': {'latest': latest, 'prev': prev, 'amount_change_yi': int(amount_change),
                   'etf510300': etf, 'recent': breadth},
        'news_titles': news,
    }
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in payload.items() if k not in ('market', 'news_titles')},
                     ensure_ascii=False, indent=2))
    print('saved', OUT)


if __name__ == '__main__':
    main()
