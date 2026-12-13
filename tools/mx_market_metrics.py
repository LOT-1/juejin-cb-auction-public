# coding=utf-8
"""把妙想 MCP 的市场宽度与 510300 行情整理成可复用的市场状态文件。"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'research', 'mx_market_metrics.json')


def payload(path):
    with open(path, 'r', encoding='utf-8') as fh:
        rpc = json.load(fh)
    return json.loads(rpc['result']['content'][0]['text'])['data'][0]


def parse_num(s):
    s = str(s).strip().replace(',', '')
    mult = 1.0
    if s.endswith('万亿'):
        mult, s = 1e12, s[:-2]
    elif s.endswith('亿'):
        mult, s = 1e8, s[:-1]
    elif s.endswith('万'):
        mult, s = 1e4, s[:-1]
    elif s.endswith('元'):
        mult, s = 1.0, s[:-1]
    elif s.endswith('家'):
        mult, s = 1.0, s[:-1]
    try:
        return float(s) * mult
    except Exception:
        return None


def breadth(path):
    block = payload(path)
    cols = block['columns']
    rows = {r[0]: r[1:] for r in block['items']}
    dates = [c[:10] for c in cols[1:]]
    data = []
    for i, d in enumerate(dates):
        up = parse_num(rows['上涨家数'][i])
        down = parse_num(rows['下跌家数'][i])
        amt = parse_num(rows['成交额(合计)'][i])
        ratio = up / (up + down) if up is not None and down is not None and up + down else None
        data.append({'date': d, 'up': up, 'down': down, 'amount_yi': round(amt / 1e8, 0) if amt else None,
                     'up_ratio': round(ratio, 3) if ratio is not None else None})
    return data


def etf(path):
    block = payload(path)
    cols = block['columns']
    rows = {r[0]: r[1:] for r in block['items']}
    dates = [c[:10] for c in cols[1:]]
    closes = [parse_num(v) for v in rows.get('收盘价', [])]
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
    return {
        'last': out[-1] if out else None,
        'ma5': ma(5), 'ma10': ma(10), 'ma20': ma(20),
        'ma20_slope5': slope(20),
        'above_ma20': round(closes[-1] / ma(20) - 1, 4) if out and ma(20) else None,
        'series': out,
    }


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    b = breadth(os.path.join(BASE, 'research_mx_breadth20_test.json'))
    e = etf(os.path.join(BASE, 'research_mx_510300.json'))
    latest = b[0] if b else {}
    prev = b[1] if len(b) > 1 else {}
    phase = '未知'
    if latest.get('up_ratio') is not None:
        if latest['up_ratio'] >= 0.85:
            phase = '宽度修复/普涨'
        elif latest['up_ratio'] <= 0.15:
            phase = '冰点/恐慌'
        elif latest['up_ratio'] >= 0.60:
            phase = '偏强'
        elif latest['up_ratio'] <= 0.40:
            phase = '偏弱'
        else:
            phase = '分歧'
    payload_out = {
        'date': latest.get('date'),
        'phase': phase,
        'latest': latest,
        'prev': prev,
        'amount_change_yi': round((latest.get('amount_yi') or 0) - (prev.get('amount_yi') or 0), 0),
        'recent': b,
        'etf510300': {k: v for k, v in e.items() if k != 'series'},
        'note': '宽度修复型普涨；若成交额不放大、最高板不抬高，次日按分化处理。',
    }
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(payload_out, fh, ensure_ascii=False, indent=2)
    print(json.dumps(payload_out, ensure_ascii=False, indent=2)[:5000])
    print('saved', OUT)


if __name__ == '__main__':
    main()
