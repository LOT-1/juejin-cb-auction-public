# coding=utf-8
"""把两轮回测结果压成一页研究结论；只在本地生成，不下单。"""
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, 'desk', '研究结论.html')
LU = os.path.join(BASE, 'strategies', 'limitup_research_v2.json')
CB = os.path.join(BASE, 'strategies', 'cb_intraday_research_v2.json')


def load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return []


def row(cells, cls=''):
    return '<tr class="{}">{}</tr>'.format(cls, ''.join('<td>{}</td>'.format(c) for c in cells))


def main():
    lu = load(LU)
    cb = load(CB)
    lu_rows = []
    for s in lu:
        name = s.get('name', '')
        if name.startswith('2-3'):
            cls = 'good'
        elif 'h2' in name or 'h3' in name:
            cls = 'bad'
        else:
            cls = ''
        lu_rows.append(row([
            name,
            '{:.1f}%'.format(float(s.get('cagr', 0))),
            '{:.1f}%'.format(float(s.get('mdd', 0))),
            '{:.1f}%'.format(float(s.get('win', 0))),
            '{:.2f}%'.format(float(s.get('avg', 0))),
            '{:.1f}%'.format(float(s.get('oos', {}).get('cagr', 0))),
        ], cls))
    cb_rows = []
    for s in cb:
        name = '回踩 {}只'.format(s.get('maxpos'))
        cls = 'good' if s.get('maxpos') == 3 else ''
        cb_rows.append(row([
            name,
            '{:.1f}%'.format(float(s.get('cagr', 0))),
            '{:.1f}%'.format(float(s.get('mdd', 0))),
            '{:.1f}%'.format(float(s.get('win', 0))),
            '{:.2f}%'.format(float(s.get('avg', 0))),
            '{:.1f}%'.format(float(s.get('oos', {}).get('cagr', 0))),
        ], cls))

    html = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>研究结论 · 两轮参数验证</title>
<style>
body{margin:0;background:#0b1220;color:#e8edf5;font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:36px 24px 56px}
h1{font-size:27px;margin:0 0 6px} .sub{color:#8fa1b8;margin:0 0 26px}
section{background:#131c2e;border:1px solid #22304a;border-radius:14px;padding:18px 20px;margin:0 0 18px}
h2{font-size:18px;margin:0 0 4px} .hint{color:#8fa1b8;font-size:12px;margin:0 0 12px}
table{width:100%;border-collapse:collapse} th,td{padding:9px 8px;border-bottom:1px solid #1f2d45;text-align:right}
th:first-child,td:first-child{text-align:left} th{color:#8fa1b8;font-weight:500;font-size:12px}
.good{background:#123326} .bad{background:#2a161c;color:#ffb4b4}
.note{color:#8fa1b8;font-size:12px;margin:10px 0 0} .key{color:#e6b45a}
</style></head><body><div class="wrap">
<h1>研究结论：两轮参数验证</h1>
<p class="sub">日线近似回测，不是实盘收益承诺；封单排队、买不到、滑点都没有完整建模。</p>

<section>
<h2>01 打板：2-3 板明显优于全梯队，持有超过 1 天是灾难</h2>
<p class="hint">2019-01 至 2026-12；收盘买/次日收盘卖；成本 0.2%。</p>
<table><thead><tr><th>参数</th><th>年化</th><th>最大回撤</th><th>胜率</th><th>单笔均值</th><th>2024 起 OOS</th></tr></thead>
<tbody>''' + ''.join(lu_rows) + '''</tbody></table>
<p class="note"><span class="key">结论：</span>2-3 板年化 60.6%、回撤 -30.0%，但这是“收盘买在涨停价”的近似，实盘封单排队会打折；持有 2/3 天年化直接转负（-40% 左右），所以现役策略坚持“今天买、明天 09:35 兑现”。</p>
</section>

<section>
<h2>02 可转债：宽度闸门不能关，回踩形态比突破更稳</h2>
<p class="hint">2020-11 至 2026-12；开盘买、日内止盈止损、收盘平；成本 0.1%。</p>
<table><thead><tr><th>参数</th><th>年化</th><th>最大回撤</th><th>胜率</th><th>单笔均值</th><th>2024 起 OOS</th></tr></thead>
<tbody>''' + ''.join(cb_rows) + '''</tbody></table>
<p class="note"><span class="key">结论：</span>关闭转债宽度闸门时，动量腿年化 -37.7%、回撤 -94.4%，所以闸门必须保留；回踩腿 3/5/8 只分别为 38.1%/36.5%/32.9%，8 只更分散、交易机会更多，实盘采用 8 只×11%，并叠加盘口价差过滤，不能无脑接飞刀。</p>
</section>

<section>
<h2>这轮落到代码的改动</h2>
<p class="note">01 主仓从 1-3 板改为 2-3 板，首板只留“同板块≥3只涨停”的主线补位；情绪分决定 2/3/4 只。02 从 5 只×18% 改为 8 只×11%，并加 +1.5% 后的移动止盈与 0.6% 盘口价差过滤。两份回测都只用于定方向，实盘仍按模块账本滚动 20 笔复核。</p>
</section>
</div></body></html>'''
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(html)
    print('已生成', OUT)


if __name__ == '__main__':
    main()
