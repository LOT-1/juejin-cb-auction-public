# -*- coding: utf-8 -*-
"""盘中市场脉搏：每 10 分钟抓一次指数/ETF 的分钟线，写 实时脉搏.html。

判断只用三件事：价格在不在当日 VWAP 上、卫星池里有多少只在 VWAP 上、斜率。
不给买卖指令，只给状态（进攻/观察/防守）。
"""
import json
import os
import sys
import time
import traceback
from datetime import datetime

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_HTML = os.path.join(BASE, 'desk', '实时脉搏.html')
OUT_JSON = os.path.join(BASE, 'logs', 'pulse.json')
TOKEN = 'REDACTED_EMGM_TOKEN'

SYMS = [
    ('SHSE.510300', '沪深300'),
    ('SHSE.510500', '中证500'),
    ('SHSE.588000', '科创50'),
    ('SZSE.159915', '创业板'),
    ('SHSE.512890', '红利低波'),
    ('SHSE.518880', '黄金'),
    ('SHSE.511260', '十年国债'),
]
POOL = ['SHSE.510500', 'SZSE.159915', 'SHSE.588000', 'SHSE.512880', 'SHSE.512480',
        'SHSE.515030', 'SHSE.513050', 'SZSE.159920', 'SHSE.512690', 'SHSE.512010']


def bars(sym, day, attempts=3):
    from gm.api import history
    start = '%s 09:30:00' % day
    end = '%s 15:00:00' % day
    last_error = None
    for attempt in range(attempts):
        try:
            h = history(sym, frequency='60s', start_time=start, end_time=end, df=True)
            if h is None or len(h) == 0:
                return None
            h = h.copy()
            h['eob'] = pd.to_datetime(h['eob']).dt.tz_localize(None)
            h = h.sort_values('eob')
            return h
        except Exception as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(2)
    raise last_error


def one(sym, name, day):
    try:
        h = bars(sym, day)
    except Exception as exc:
        print('%s 分钟线失败：%s' % (sym, str(exc)[:80]))
        return None
    if h is None:
        return None
    vol = float(h['volume'].sum())
    amt = float(h['amount'].sum())
    vwap = amt / vol if vol > 0 else float(h['close'].mean())
    last = float(h['close'].iloc[-1])
    first = float(h['open'].iloc[0])
    half = h[h['eob'] <= h['eob'].iloc[-1] - pd.Timedelta(minutes=30)]
    slope = last / float(half['close'].iloc[-1]) - 1 if len(half) else 0.0
    return dict(sym=sym, name=name, last=last, vwap=vwap, day=last / first - 1,
                dev=last / vwap - 1, slope=slope)


def main():
    from gm.api import set_token
    set_token(TOKEN)
    day = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime('%Y-%m-%d')
    rows = [x for x in (one(s, n, day) for s, n in SYMS) if x]
    pool = [x for x in (one(s, s, day) for s in POOL) if x]
    if not rows:
        print('无分钟数据（%s），跳过' % day)
        return
    above = sum(1 for x in pool if x['dev'] > 0) / max(len(pool), 1)
    hs300 = next((x for x in rows if x['sym'] == 'SHSE.510300'), rows[0])
    if hs300['dev'] > 0 and above >= 0.6:
        state, cls = '进攻', 'up'
    elif hs300['dev'] < 0 and above <= 0.4:
        state, cls = '防守', 'down'
    else:
        state, cls = '观察', 'warn'

    cb_breadth = None
    try:
        cb = json.load(open(os.path.join(BASE, 'cb', 'state.json'), encoding='utf-8'))
        cb_breadth = cb.get('breadth')
    except Exception:
        pass

    data = dict(time=datetime.now().strftime('%Y-%m-%d %H:%M'), day=day,
                state=state, above=round(above, 3), cb_breadth=cb_breadth,
                rows=[{k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in rows])
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    json.dump(data, open(OUT_JSON, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    trs = ''.join(
        '<tr><td>%s</td><td class="n %s">%+.2f%%</td><td class="n">%.3f</td><td class="n %s">%+.2f%%</td>'
        '<td class="n %s">%+.2f%%</td></tr>' % (
            r['name'], 'up' if r['day'] >= 0 else 'down', r['day'] * 100, r['vwap'],
            'up' if r['dev'] >= 0 else 'down', r['dev'] * 100,
            'up' if r['slope'] >= 0 else 'down', r['slope'] * 100) for r in rows)

    html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="60">
<title>实时脉搏</title><style>
body{margin:0;background:#0b0f16;color:#dbe2ee;font-family:"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:900px;margin:0 auto;padding:28px 22px 44px}
h1{font-size:24px;margin:0}.mut{color:#7c889d;font-size:12px}
.card{background:#141a24;border:1px solid #222c3c;border-radius:12px;padding:18px 20px;margin:16px 0}
.big{font-size:42px;font-weight:600;letter-spacing:2px}
.up{color:#e05d5d}.down{color:#3ba76a}.warn{color:#e6b45a}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:14px}
.kpi{background:#10161f;border:1px solid #222c3c;border-radius:9px;padding:12px 14px}
.kpi .k{font-size:11px;color:#7c889d}.kpi .v{font-size:20px;font-weight:600;margin-top:4px}
table{width:100%%;border-collapse:collapse;font-size:13px;margin-top:8px}
th,td{padding:8px 6px;border-bottom:1px solid #222c3c;text-align:left}
th{color:#7c889d;font-weight:500}.n{text-align:right;font-variant-numeric:tabular-nums}
.foot{color:#5b677a;font-size:11px;margin-top:18px}
</style></head><body><div class="wrap">
<h1>实时脉搏</h1><div class="mut">%s · 每分钟刷新 · 数据 %s</div>
<div class="card"><div class="mut">市场状态</div><div class="big %s">%s</div>
<div class="grid">
<div class="kpi"><div class="k">沪深300 / VWAP</div><div class="v">%.3f / %.3f</div></div>
<div class="kpi"><div class="k">卫星池站上 VWAP</div><div class="v">%.0f%%</div></div>
<div class="kpi"><div class="k">转债宽度（日频）</div><div class="v">%s</div></div>
</div></div>
<div class="card"><table><tr><th>标的</th><th class="n">日内</th><th class="n">VWAP</th><th class="n">偏离</th><th class="n">30 分钟斜率</th></tr>%s</table></div>
<div class="foot">状态规则：沪深300 在 VWAP 上且卫星池 ≥60%% 站上 → 进攻；跌破 VWAP 且 ≤40%% → 防守；其余观察。本页只描述，不构成指令。</div>
</div></body></html>""" % (day, data['time'], cls, state, hs300['last'], hs300['vwap'], above * 100,
                           ('%.0f%%' % (cb_breadth * 100) if cb_breadth is not None else '—'), trs)
    os.makedirs(os.path.dirname(OUT_HTML), exist_ok=True)
    open(OUT_HTML, 'w', encoding='utf-8').write(html)
    print('%s 状态 %s 300偏离 %+.2f%% 池宽度 %.0f%%' % (
        data['time'], state, hs300['dev'] * 100, above * 100))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        os.makedirs(os.path.join(BASE, 'logs'), exist_ok=True)
        with open(os.path.join(BASE, 'logs', 'pulse_error.log'), 'a', encoding='utf-8') as fh:
            fh.write('\n===== %s =====\n' % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            fh.write(traceback.format_exc())
        raise
