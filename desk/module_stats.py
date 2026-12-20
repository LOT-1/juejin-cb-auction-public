# coding=utf-8
"""按策略模块统计胜率/盈亏比，生成 desk/模块胜率.html。"""
import json
import os
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, 'desk', '模块胜率.html')
import sys
if BASE not in sys.path:
    sys.path.insert(0, BASE)
try:
    from live_accounts import ACCOUNTS as _LIVE
    STATES = [(a['name'], a['state']) for a in _LIVE]
except Exception:
    STATES = [
        ('**ST', os.path.join(BASE, 'logs', 'dp_state_01.json')),
        ('***ST', os.path.join(BASE, 'logs', 'cb2_v14_state.json')),
    ]


def load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return {}


def label(module):
    names = {
        'A': '打板接力', 'B': '炸板低吸',
        'S3': '首板回调', 'S4': '弱转强', 'S5': '龙头首阴',
        'auction': '竞价低开', '回踩': '盘中回踩', 'grid': '网格', 'orphan': '遗留清仓',
    }
    if module in names:
        return names[module]
    return str(module or '未标记')


def stats(trades):
    out = {}
    for tr in trades:
        try:
            ret = float(tr.get('ret') or 0)
        except Exception:
            continue
        name = label(tr.get('module'))
        row = out.setdefault(name, {'n': 0, 'win': 0, 'sum': 0.0, 'win_sum': 0.0, 'loss_sum': 0.0})
        row['n'] += 1
        row['sum'] += ret
        if ret > 0:
            row['win'] += 1
            row['win_sum'] += ret
        else:
            row['loss_sum'] += abs(ret)
    return out


def table(rows):
    if not rows:
        return '<tr><td colspan="5" class="muted">暂无已平仓交易；首次运行后这里会出现模块胜率。</td></tr>'
    html = []
    for name, r in sorted(rows.items(), key=lambda kv: -kv[1]['n']):
        n = r['n']
        wr = r['win'] / n if n else 0
        avg = r['sum'] / n if n else 0
        pf = (r['win_sum'] / r['loss_sum']) if r['loss_sum'] > 0 else float('inf')
        tone = 'good' if avg > 0 and wr >= 0.5 else ('bad' if avg < 0 else 'flat')
        pf_s = '∞' if pf == float('inf') else '{:.2f}'.format(pf)
        html.append(
            '<tr><td>{}</td><td>{}</td><td class="{}">{:.1%}</td><td class="{}">{:+.2%}</td><td>{}</td></tr>'.format(
                name, n, tone, wr, tone, avg, pf_s))
    return ''.join(html)


def main():
    blocks = []
    for acct, path in STATES:
        st = load(path)
        trades = st.get('trades') or []
        rows = stats(trades)
        blocks.append((acct, rows, len(trades), st.get('date') or '—'))
    body = []
    for acct, rows, n, day in blocks:
        body.append('<section><div class="head"><h2>{}</h2><span>状态日期 {} · 已平仓 {} 笔</span></div>'.format(acct, day, n))
        body.append('<table><thead><tr><th>模块</th><th>笔数</th><th>胜率</th><th>单笔均值</th><th>盈亏比</th></tr></thead><tbody>')
        body.append(table(rows))
        body.append('</tbody></table></section>')
    html = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>模块胜率 · **ST / ***ST</title>
<style>
body{margin:0;background:#0b1220;color:#e8edf5;font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1000px;margin:0 auto;padding:36px 24px 56px}
h1{font-size:26px;margin:0 0 6px} p.sub{color:#8fa1b8;margin:0 0 28px}
section{background:#131c2e;border:1px solid #22304a;border-radius:14px;padding:20px;margin:0 0 18px}
.head{display:flex;justify-content:space-between;align-items:baseline;gap:16px;margin-bottom:12px}
h2{margin:0;font-size:18px} .head span{color:#8fa1b8;font-size:12px}
table{width:100%;border-collapse:collapse} th,td{padding:10px 8px;border-bottom:1px solid #1f2d45;text-align:right}
th:first-child,td:first-child{text-align:left} th{color:#8fa1b8;font-weight:500;font-size:12px}
.good{color:#36d399} .bad{color:#ff6b6b} .flat{color:#c9d4e5} .muted{color:#8fa1b8;text-align:center}
.note{color:#8fa1b8;font-size:12px;margin-top:14px}
</style></head><body><div class="wrap">
<h1>模块胜率</h1><p class="sub">每个引擎单独记账：只有滚动 20 笔期望为正、胜率≥55%、盈亏比≥1.5 的模块才加仓；连续两周期望为负就降权或停用。</p>
''' + '\n'.join(body) + '''
<p class="note">口径：按已平仓交易的 entry→exit 收益率统计，不含未成交挂单和仍在持仓的浮盈亏。打板/低吸为隔日兑现，转债为日内止盈止损/时间止损。</p>
</div></body></html>'''
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(html)
    print('已生成', OUT)
    for acct, rows, n, day in blocks:
        print(acct, 'trades', n, 'modules', {k: v['n'] for k, v in rows.items()})


if __name__ == '__main__':
    main()
