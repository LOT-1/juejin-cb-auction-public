# coding=utf-8
"""解析妙想转债全样本，输出市场结构指标。"""
import json
import os
import re
import statistics

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, 'research_mx_cb_all.json')
OUT = os.path.join(BASE, 'research', 'mx_cb_metrics.json')


def load_items(path):
    with open(path, 'r', encoding='utf-8') as fh:
        rpc = json.load(fh)
    text = rpc['result']['content'][0]['text']
    payload = json.loads(text)
    block = payload['data'][0]
    cols = block['columns']
    rows = [dict(zip(cols, item)) for item in block['items']]
    return rows


def num(v):
    if v is None:
        return None
    s = str(v).strip().replace(',', '')
    if s in ('', '-', '--', 'None'):
        return None
    mult = 1.0
    if s.endswith('亿'):
        mult, s = 1e8, s[:-1]
    elif s.endswith('万'):
        mult, s = 1e4, s[:-1]
    elif s.endswith('%'):
        mult, s = 1.0, s[:-1]
    try:
        return float(s) * mult
    except Exception:
        return None


def col(row, key):
    for k, v in row.items():
        if key in k:
            return v
    return None


def stats(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return {}
    vals = sorted(vals)
    return {
        'n': len(vals), 'mean': round(statistics.mean(vals), 2),
        'median': round(statistics.median(vals), 2),
        'p10': round(vals[int(len(vals) * 0.1)], 2),
        'p25': round(vals[int(len(vals) * 0.25)], 2),
        'p75': round(vals[int(len(vals) * 0.75)], 2),
        'p90': round(vals[int(len(vals) * 0.9)], 2),
        'min': round(vals[0], 2), 'max': round(vals[-1], 2),
    }


def main():
    rows = load_items(SRC)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    recs = []
    for r in rows:
        price = num(col(r, '最新价'))
        if price is None or price <= 0:
            continue
        pct = num(col(r, '涨跌幅'))
        amt = num(col(r, '成交额'))
        prem = num(col(r, '转股溢价率'))
        pure = num(col(r, '纯债溢价率'))
        bal = num(col(r, '当前余额'))
        term = num(col(r, '剩余期限'))
        recs.append({
            'code': col(r, '代码'), 'name': col(r, '名称'),
            'price': price, 'pct': pct, 'amt': amt,
            'prem': prem, 'pure': pure, 'bal': bal, 'term': term,
            'stock': col(r, '正股简称'),
        })
    vals = [x['price'] for x in recs]
    amts = [x['amt'] for x in recs if x['amt'] is not None]
    prems = [x['prem'] for x in recs if x['prem'] is not None]
    pures = [x['pure'] for x in recs if x['pure'] is not None]
    total_amt = sum(amts)
    top = sorted(recs, key=lambda x: x['amt'] or 0, reverse=True)
    top10 = sum((x['amt'] or 0) for x in top[:10]) / total_amt if total_amt else 0
    top20 = sum((x['amt'] or 0) for x in top[:20]) / total_amt if total_amt else 0

    buckets = {
        'lt100': sum(1 for p in vals if p < 100),
        '100_120': sum(1 for p in vals if 100 <= p < 120),
        '120_150': sum(1 for p in vals if 120 <= p < 150),
        '150_200': sum(1 for p in vals if 150 <= p < 200),
        '200_300': sum(1 for p in vals if 200 <= p < 300),
        'ge300': sum(1 for p in vals if p >= 300),
    }
    def bucket_stats(lo, hi):
        xs = [x for x in recs if lo <= x['price'] < hi]
        return {
            'n': len(xs),
            'avg_pct': round(statistics.mean([x['pct'] for x in xs if x['pct'] is not None]), 2) if xs else None,
            'avg_amt_yi': round(statistics.mean([x['amt'] / 1e8 for x in xs if x['amt'] is not None]), 2) if xs else None,
            'avg_prem': round(statistics.mean([x['prem'] for x in xs if x['prem'] is not None]), 1) if xs else None,
            'up_ratio': round(sum(1 for x in xs if (x['pct'] or 0) > 0) / len(xs), 3) if xs else None,
        }
    metrics = {
        'date': '2026-12-08',
        'total_rows': len(rows), 'valid_price': len(recs),
        'price': stats(vals), 'premium': stats(prems), 'pure_bond_premium': stats(pures),
        'turnover_yi': round(total_amt / 1e8, 2),
        'top10_turnover_share': round(top10, 3),
        'top20_turnover_share': round(top20, 3),
        'buckets': buckets,
        'bucket_stats': {
            '<120': bucket_stats(0, 120), '120-150': bucket_stats(120, 150),
            '150-200': bucket_stats(150, 200), '200-300': bucket_stats(200, 300),
            '>=300': bucket_stats(300, 99999),
        },
        'premium_buckets': {
            'lt20': sum(1 for p in prems if p < 20),
            '20_40': sum(1 for p in prems if 20 <= p < 40),
            '40_80': sum(1 for p in prems if 40 <= p < 80),
            'ge80': sum(1 for p in prems if p >= 80),
        },
        'double_low_candidates': sum(1 for x in recs
                                     if x['price'] < 120 and x['prem'] is not None and x['prem'] < 30
                                     and x['bal'] is not None and x['bal'] >= 2e8),
        'top20': [{
            'code': x['code'], 'name': x['name'], 'price': round(x['price'], 2),
            'pct': x['pct'], 'amt_yi': round((x['amt'] or 0) / 1e8, 2),
            'prem': x['prem'], 'pure': x['pure'], 'bal_yi': round((x['bal'] or 0) / 1e8, 2),
        } for x in top[:20]],
        'top_gainers': [{
            'code': x['code'], 'name': x['name'], 'price': round(x['price'], 2),
            'pct': x['pct'], 'amt_yi': round((x['amt'] or 0) / 1e8, 2),
            'prem': x['prem'],
        } for x in sorted(recs, key=lambda x: x['pct'] if x['pct'] is not None else -99,
                          reverse=True)[:15]],
        'low_price_high_turnover': [{
            'code': x['code'], 'name': x['name'], 'price': round(x['price'], 2),
            'pct': x['pct'], 'amt_yi': round((x['amt'] or 0) / 1e8, 2),
            'prem': x['prem'], 'pure': x['pure'],
        } for x in sorted([x for x in recs if x['price'] < 130 and (x['amt'] or 0) > 3e7],
                          key=lambda x: x['amt'], reverse=True)[:20]],
    }
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in metrics.items()
                      if k not in ('top20', 'top_gainers', 'low_price_high_turnover')},
                     ensure_ascii=False, indent=2))
    print('saved', OUT)


if __name__ == '__main__':
    main()
