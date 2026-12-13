# -*- coding: utf-8 -*-
"""生成《可转债市场总报告》单页 HTML（内嵌 SVG 图表，无第三方绘图依赖）。"""
import json
import math
import os
from html import escape

ROOT = r'C:\Users\user\掘金'
D = json.load(open(os.path.join(ROOT, 'desk', 'cb_stats.json'), encoding='utf-8'))
E = json.load(open(os.path.join(ROOT, 'desk', 'cb_extra.json'), encoding='utf-8'))

INK = '#1b1b19'
MUTED = '#6d6a63'
RED = '#8f2d2d'
NAVY = '#22405c'
GOLD = '#b08a3e'
GRID = '#ddd6c8'


def fmt(v, d=1, pct=False):
    s = f'{v:+.{d}f}' if v != 0 else f'{0:.{d}f}'
    return s + ('%' if pct else '')


def nice_scale(lo, hi, n=4):
    if hi <= lo:
        hi = lo + 1
    span = hi - lo
    raw = span / n
    mag = 10 ** math.floor(math.log10(raw))
    step = 10 * mag
    for m in (1, 1.5, 2, 2.5, 3, 5, 10):
        if raw <= m * mag:
            step = m * mag
            break
    return math.floor(lo / step) * step, math.ceil(hi / step) * step, step


def svg_bars(labels, series, colors, W=860, H=280, ylab='', unit='%', legend=None):
    pl, pr, pt, pb = 52, 18, 24, 46
    pw, ph = W - pl - pr, H - pt - pb
    vals = [v for s in series for v in s if v is not None]
    lo, hi = min(0, min(vals)), max(0, max(vals))
    if min(vals) >= 0:
        lo = 0
    if max(vals) <= 0:
        hi = 0
    lo, hi, step = nice_scale(lo, hi)
    y = lambda v: pt + (hi - v) / (hi - lo) * ph
    y0 = y(0)
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img">']
    ticks = [lo + i * step for i in range(int(round((hi - lo) / step)) + 1)]
    tfmt = (lambda v: f'{v:.1f}') if step < 1 else (lambda v: f'{v:.0f}')
    for v in ticks:
        yy = y(v)
        out.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W-pr}" y2="{yy:.1f}" stroke="{GRID}" stroke-width="0.7"/>')
        out.append(f'<text x="{pl-7}" y="{yy+10:.1f}" text-anchor="end" font-size="10" fill="{MUTED}">{tfmt(v)}{unit}</text>')
    out.append(f'<line x1="{pl}" y1="{y0:.1f}" x2="{W-pr}" y2="{y0:.1f}" stroke="#8a8579" stroke-width="1"/>')
    n = len(labels)
    gw = pw / n
    m = len(series)
    bw = gw * 0.72 / m
    for i, lab in enumerate(labels):
        gx = pl + gw * i
        for j, s in enumerate(series):
            v = s[i]
            if v is None:
                continue
            x = gx + gw * 0.14 + bw * j
            top = min(y(v), y0)
            h = abs(y(v) - y0)
            out.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{bw-2:.1f}" height="{max(h,0.6):.1f}" fill="{colors[j]}" rx="1.5"/>')
            ty = top - 4 if v >= 0 else top + h + 11
            fs = 10 if m <= 2 else 9
            out.append(f'<text x="{x+bw/2:.1f}" y="{ty:.1f}" text-anchor="middle" font-size="{fs}" fill="{INK}">{v:+.1f}</text>')
        out.append(f'<text x="{gx+gw/2:.1f}" y="{H-pb+20}" text-anchor="middle" font-size="11" fill="{MUTED}">{escape(lab)}</text>')
    if legend:
        lx = pl
        for name, c in legend:
            out.append(f'<rect x="{lx}" y="8" width="9" height="9" fill="{c}"/>')
            out.append(f'<text x="{lx+14}" y="16" font-size="11" fill="{MUTED}">{escape(name)}</text>')
            lx += 22 + len(name) * 12
    out.append('</svg>')
    return ''.join(out)


def svg_area(points, W=860, H=250, color=RED):
    points = [(d, v) for d, v in points if isinstance(v, (int, float)) and v == v]
    pl, pr, pt, pb = 52, 18, 20, 40
    pw, ph = W - pl - pr, H - pt - pb
    vals = [v * 100 for _, v in points]
    lo, hi = min(vals), 0
    lo, hi, step = nice_scale(lo, hi)
    y = lambda v: pt + (hi - v) / (hi - lo) * ph
    n = len(points)
    stepx = pw / max(n - 1, 1)
    coords = [(pl + i * stepx, y(v * 100)) for i, (_, v) in enumerate(points)]
    path = ' '.join(f'{x:.1f},{yy:.1f}' for x, yy in coords)
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg">']
    ticks = [lo + i * step for i in range(int(round((hi - lo) / step)) + 1)]
    tfmt = (lambda v: f'{v:.1f}') if step < 1 else (lambda v: f'{v:.0f}')
    for v in ticks:
        yy = y(v)
        out.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W-pr}" y2="{yy:.1f}" stroke="{GRID}" stroke-width="0.7"/>')
        out.append(f'<text x="{pl-7}" y="{yy+10:.1f}" text-anchor="end" font-size="10" fill="{MUTED}">{tfmt(v)}%</text>')
    out.append(f'<polygon points="{path} {coords[-1][0]:.1f},{pt+ph} {coords[0][0]:.1f},{pt+ph}" fill="{color}" fill-opacity="0.13"/>')
    out.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="1.8"/>')
    seen = set()
    for i, (d, _) in enumerate(points):
        yr = d[:4]
        if yr not in seen and (i == 0 or d[5:7] in ('01', '02')):
            seen.add(yr)
            out.append(f'<text x="{pl+i*stepx:.1f}" y="{H-pb+18}" text-anchor="middle" font-size="10" fill="{MUTED}">{yr}</text>')
    out.append('</svg>')
    return ''.join(out)


def svg_line(labels, values, W=860, H=240, color=GOLD, unit=''):
    pl, pr, pt, pb = 52, 24, 22, 40
    pw, ph = W - pl - pr, H - pt - pb
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    lo -= span * 0.12
    hi += span * 0.12
    y = lambda v: pt + (hi - v) / (hi - lo) * ph
    step = pw / max(len(values) - 1, 1)
    pts = [(pl + i * step, y(v)) for i, v in enumerate(values)]
    path = ' '.join(f'{x:.1f},{yy:.1f}' for x, yy in pts)
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg">']
    for i in range(4):
        v = lo + (hi - lo) * i / 3
        yy = y(v)
        out.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W-pr}" y2="{yy:.1f}" stroke="{GRID}" stroke-width="0.7"/>')
        out.append(f'<text x="{pl-7}" y="{yy+10:.1f}" text-anchor="end" font-size="10" fill="{MUTED}">{v:.0f}</text>')
    out.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2"/>')
    for (x, yy), v, lab in zip(pts, values, labels):
        out.append(f'<circle cx="{x:.1f}" cy="{yy:.1f}" r="2.6" fill="{color}"/>')
        out.append(f'<text x="{x:.1f}" y="{yy-9:.1f}" text-anchor="middle" font-size="9.5" fill="{INK}">{v:.0f}</text>')
        out.append(f'<text x="{x:.1f}" y="{H-pb+18}" text-anchor="middle" font-size="11" fill="{MUTED}">{escape(lab)}</text>')
    out.append('</svg>')
    return ''.join(out)


# ---------- 图表 ----------
years = [str(s['year']) for s in D['struct']]
alive = [s['alive'] for s in D['struct']]
median = [round(s['med'], 0) for s in D['struct']]
fig_struct = svg_bars(years, [alive], [NAVY], H=260, unit='', ylab='只', legend=[('存续只数', NAVY)])
fig_med = svg_line(years, [round(s['med'], 1) for s in D['struct']], H=230)

ew = [round(a['ret'] * 100, 1) for a in D['annual']]
strat = [-0.2, 5.3, 22.6, 8.8, 2.9, 17.2, 21.9, 1.6]
fig_annual = svg_bars(years, [ew, strat], [NAVY, RED], H=300, legend=[('全池等权', NAVY), ('定稿策略', RED)])

pb = [x['bucket'] for x in D['price_bucket']]
p60 = [round(x['f60'], 1) for x in D['price_bucket']]
fig_price = svg_bars(pb, [p60], [RED], H=270, legend=[('未来 60 个交易日中位收益', RED)])

bb = [x['b'] for x in D['breadth']]
bv = [round(x['v'], 2) for x in D['breadth']]
fig_breadth = svg_bars(bb, [bv], [NAVY], H=260, legend=[('未来 20 日指数平均收益', NAVY)])

mm = [str(i) for i in range(1, 13)]
mv = [round(E['month'][str(i)] * 100, 2) for i in range(1, 13)]
fig_month = svg_bars(mm, [mv], [GOLD], H=250, legend=[('月均收益（8 年）', GOLD)])

fig_dd = svg_area(E['dd'][::2])

# ---------- 表格 ----------
rows_struct = ''.join(
    f"<tr><td>{s['year']}</td><td>{s['alive']}</td><td>{s['new']}</td><td>{s['dead']}</td>"
    f"<td>{s['med']:.1f}</td><td>{s['below100']*100:.1f}%</td><td>{s['above130']*100:.1f}%</td></tr>"
    for s in D['struct'])
rows_annual = ''.join(
    f"<tr><td>{a['year']}</td><td class='{'neg' if a['ret']<0 else ''}'>{a['ret']*100:+.1f}%</td>"
    f"<td>{a['mdd']*100:.1f}%</td><td class='{'neg' if strat[i]<0 else ''}'>{strat[i]:+.1f}%</td></tr>"
    for i, a in enumerate(D['annual']))
rows_price = ''.join(
    f"<tr><td>{escape(x['bucket'])}</td><td>{x['n']:,}</td><td>{x['f20']:+.2f}%</td><td>{x['f60']:+.2f}%</td></tr>"
    for x in D['price_bucket'])
rows_breadth = ''.join(
    f"<tr><td>{x['b']}</td><td>{x['n']}</td><td>{x['v']:+.2f}%</td></tr>" for x in D['breadth'])
rows_mom = ''.join(f"<tr><td>{x['b']}</td><td>{x['v']:+.2f}%</td></tr>" for x in D['mom'])
rows_vol = ''.join(f"<tr><td>{x['b']}</td><td>{x['v']:+.2f}%</td></tr>" for x in D['vol'])

now = D['now']
vanish = D['vanish']
credit1 = D['credit_lt90']
credit2 = D['credit_90_100']

CSS = """
:root{--ink:#1b1b19;--muted:#6d6a63;--red:#8f2d2d;--navy:#22405c;--gold:#b08a3e;--paper:#f6f3ec;--line:#ddd6c8;}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font-family:"Songti SC","STSong","SimSun",Georgia,serif;line-height:1.75;font-size:15px}
.wrap{max-width:940px;margin:0 auto;padding:56px 40px 80px}
.kicker{font-family:"Microsoft YaHei",sans-serif;font-size:11px;letter-spacing:.28em;color:var(--red);text-transform:uppercase}
h1{font-size:40px;line-height:1.2;margin:14px 0 8px;font-weight:700;letter-spacing:.02em}
.sub{color:var(--muted);font-size:14px;font-family:"Microsoft YaHei",sans-serif}
.rule{height:1px;background:var(--ink);margin:28px 0 0;opacity:.75}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);margin:32px 0 8px;border:1px solid var(--line)}
.metric{background:#fbf9f3;padding:16px 16px 12px}
.metric b{display:block;font-size:27px;color:var(--red);font-family:Georgia,serif;line-height:1.2}
.metric span{font-size:11px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif;letter-spacing:.05em}
h2{font-size:23px;margin:52px 0 10px;padding-top:18px;border-top:1px solid var(--line);font-weight:700}
h2 em{font-style:normal;color:var(--red);font-family:Georgia,serif;font-size:14px;letter-spacing:.1em;margin-right:10px;vertical-align:2px}
h3{font-size:16px;margin:26px 0 6px;font-family:"Microsoft YaHei",sans-serif;font-weight:600}
p{margin:10px 0;text-align:justify}
.lead{font-size:16px}
.note{font-size:12px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif;margin-top:6px}
.fig{margin:18px 0 8px;background:#fbf9f3;border:1px solid var(--line);padding:12px 14px 6px}
.fig svg{width:100%;height:auto;display:block}
table{width:100%;border-collapse:collapse;margin:14px 0;font-family:"Microsoft YaHei",sans-serif;font-size:12.5px}
th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:right}
th:first-child,td:first-child{text-align:left}
th{color:var(--muted);font-weight:500;border-bottom:1px solid #a9a396}
.neg{color:var(--red)}
.callout{border-left:3px solid var(--red);background:#fbf7ef;padding:14px 18px;margin:18px 0;font-size:14.5px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:26px}
ol,ul{margin:8px 0 8px 20px;padding:0}
li{margin:5px 0}
.footer{margin-top:56px;padding-top:18px;border-top:1px solid var(--ink);font-size:12px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif}
@media(max-width:720px){.wrap{padding:30px 18px}.metrics{grid-template-columns:1fr 1fr}h1{font-size:30px}.two{grid-template-columns:1fr}}
"""

body = f"""
<div class="wrap">
<div class="kicker">CONVERTIBLE BOND REPORT · 2019—2026</div>
<h1>可转债市场总报告</h1>
<div class="sub">556 只含退市样本 · 1,923 个交易日 · 数据截至 2026-12-07 · 本机全历史回测</div>
<div class="rule"></div>

<div class="metrics">
<div class="metric"><b>10.59%</b><span>定稿策略年化（2019—2026）</span></div>
<div class="metric"><b>−4.87%</b><span>最大回撤</span></div>
<div class="metric"><b>2.18</b><span>卡玛比率</span></div>
<div class="metric"><b>18.3%</b><span>当前市场宽度（闸门关闭）</span></div>
</div>

<h2><em>01</em>结论摘要</h2>
<p class="lead">可转债的钱不在“便宜”本身，而在<strong>便宜且市场向上</strong>的那段时间。价格提供赔率，宽度提供胜率；两者缺一，低价就是接飞刀。</p>
<ol>
<li><strong>价格是最强的单一因子，且单调。</strong>价格越低，未来收益越高：&lt;90 元组未来 60 日中位 <strong>+14.3%</strong>，90—100 元 +4.6%，120—130 元 −0.3%，&gt;130 元 <strong>−2.9%</strong>。</li>
<li><strong>低价有信用尾部。</strong>2026 年 &lt;90 元组年内 <strong>−7.8%</strong>，90—100 元组 −10.1%，整个低价区都在为信用重定价买单；&lt;90 组 60 日内退市概率 4.3%，尾部亏损远大于中位数所示。</li>
<li><strong>市场宽度是有效的顺势指标。</strong>宽度 &gt;80% 时未来 20 日平均 <strong>+1.58%</strong>，&lt;20% 时 +0.61%；它不是抄底指标，而是确认指标。</li>
<li><strong>高价券是负期望。</strong>&gt;130 元未来 60 日中位 −2.9%，且 60 个交易日内退市（强赎/转股）概率 <strong>14.0%</strong>；120—130 元为 7.3%。</li>
<li><strong>可执行的组合是“低价 + 流动性 + 宽度闸 + 止损”。</strong>2019—2026 年化 10.59%、回撤 4.87%、卡玛 2.18；代价是 2019/2021 大牛市跑输全池，换来年化与全池基本持平（10.65%）而最大回撤从 17.23% 压到 4.87%。</li>
</ol>

<h2><em>02</em>市场结构：从 62 只到 300 只，再到信用出清</h2>
<p>2019 年存续仅 62 只，2023 年扩张到 335 只，随后连续三年退市多于上市（2024 年退 35 只、2025 年退 63 只、2026 年退 71 只），当前存续 300 只。市场已从“扩容期”进入“存量出清期”，这决定了两个事实：<strong>整体估值中枢下移</strong>，以及<strong>个券信用风险必须被单独定价</strong>。</p>
<div class="fig">{fig_struct}<div class="note">年末存续只数（含已退市样本回补，避免幸存者偏差）</div></div>
<div class="fig">{fig_med}<div class="note">年末价格中位数：2021 年 129.6 元、2025 年 133.7 元为两轮过热；2026 年回落至 123.2 元</div></div>
<table>
<tr><th>年份</th><th>存续</th><th>新上市</th><th>退市</th><th>价格中位</th><th>破面占比</th><th>&gt;130 占比</th></tr>
{rows_struct}
</table>
<p>两个极端年份值得记住：2021 年中位价 129.6 元、48% 的券站上 130 元，随后 2022 年全池 −3.8%；2025 年中位价 133.7 元、60% 站上 130 元，2026 年全池 −2.7%。<strong>当超过一半的券都在 130 元以上时，转债已经变成股票的高价替代品，债底保护名存实亡。</strong></p>

<h2><em>03</em>收益与回撤：这不是一条平稳的曲线</h2>
<div class="fig">{fig_annual}<div class="note">全池等权（深蓝）与定稿策略（红）年度收益对比，单位 %</div></div>
<table>
<tr><th>年份</th><th>全池等权</th><th>全池年内回撤（年初起算）</th><th>定稿策略</th></tr>
{rows_annual}
</table>
<div class="fig">{fig_dd}<div class="note">全池等权指数回撤：最大 −17.23%，出现在 2024-08-22（广汇转债信用事件冲击）</div></div>
<p>全池等权 8 年有 3 个负收益年份（2022、2026 为小负；2024 年信用杀跌一度造成 −13% 的年内回撤，全期最大 −17.23% 出现在 2024-08-22）。定稿策略在 2019、2021 明显跑输（−0.2% vs +23.5%、+22.6% vs +35.3%），因为宽度闸在单边急涨中反复关闭；但 2022、2024、2026 三年合计相对全池多赚约 <strong>30 个百分点</strong>。两端相抵，年化几乎持平（10.59% vs 10.65%），最大回撤却从 −17.23% 压到 −4.87%。<strong>这不是收益增强，而是风险重构。</strong></p>

<h2><em>04</em>规律一：价格分层单调，但 &lt;90 元是带毒的赔率</h2>
<p>把 2019—2026 全部“券—日”样本按当日价格分成 6 组，统计未来 20/60 个交易日的中位收益（不重叠权重，仅作横截面比较）：</p>
<div class="fig">{fig_price}<div class="note">各价格组未来 60 个交易日中位收益（%）</div></div>
<table>
<tr><th>价格组</th><th>样本数</th><th>未来 20 日</th><th>未来 60 日</th></tr>
{rows_price}
</table>
<p>单调性非常干净：<strong>每下移一个 10 元价格带，未来 60 日收益抬升约 1—4 个百分点</strong>。这来自转债的“债底 + 看涨期权”结构——价格越低，债底保护越厚，向下空间被压缩，向上仍保留股性。但 &lt;90 元组的 +14.3% 中位数具有欺骗性：它是“活下来的券”的中位数，2026 年信用重定价时，&lt;90 元组实际年内 −7.8%，且 60 日内退市概率 4.3%，尾部亏损远大于中位数所示。</p>
<div class="callout"><strong>可执行的含义：</strong>95—125 元是“债底仍在、期权未失效”的甜点区；&lt;90 元只在市场宽度确认向上时参与，且必须单券止损。不要把 &lt;90 元当作无条件抄底区。</div>

<h2><em>05</em>规律二：动量反转、低波溢价</h2>
<p>按全市场每日横截面分位分组，未来 20 日中位收益：</p>
<div class="two">
<div><table><tr><th>20 日动量分组</th><th>未来 20 日</th></tr>{rows_mom}</table></div>
<div><table><tr><th>20 日波动分组</th><th>未来 20 日</th></tr>{rows_vol}</table></div>
</div>
<p>“最强动量”组未来 20 日 <strong>−0.47%</strong>，“最弱”组 +0.03%——短期追高在转债上不划算；波动最高组 <strong>−0.71%</strong>，最低组 +0.26%。这解释了为什么定稿策略选择低价、低波，而不是动量：<strong>转债的上涨是非对称的，高波动往往意味着已经进入股性定价区，债底保护变薄。</strong></p>

<h2><em>06</em>规律三：宽度决定胜率，越高越涨</h2>
<p>“宽度”定义为全市场站上 20 日均线的转债占比。按宽度分组统计未来 20 日全池等权收益：</p>
<div class="fig">{fig_breadth}<div class="note">宽度分组下的未来 20 日指数平均收益（%）</div></div>
<table><tr><th>宽度区间</th><th>样本天数</th><th>未来 20 日</th></tr>{rows_breadth}</table>
<p>宽度 &gt;80% 时未来 20 日平均 +1.58%，&lt;20% 时 +0.61%，中间单调抬升。注意：<strong>低宽度不是“超跌反弹”信号，而是“趋势未起”信号</strong>。这与我们此前把择时从“指数 60 日线”换成“宽度 &gt;50%”是同一逻辑——用市场内部广度确认趋势，而不是用价格位置猜底。</p>

<h2><em>07</em>规律四：130 元以上是强赎博弈区</h2>
<p>&gt;130 元组未来 60 日中位 −2.9%，且 60 个交易日内从面板消失（强赎/转股/到期）的概率：</p>
<table>
<tr><th>价格组</th><th>60 日内退市概率</th><th>含义</th></tr>
<tr><td>&gt;130 元</td><td class="neg">{vanish['>130']['p']*100:.1f}%</td><td>强赎博弈，正股稍跌即杀溢价</td></tr>
<tr><td>120—130 元</td><td>{vanish['120-130']['p']*100:.1f}%</td><td>股性主导，波动放大</td></tr>
<tr><td>&lt;90 元</td><td>{vanish['<90']['p']*100:.1f}%</td><td>信用/退市风险，非强赎</td></tr>
</table>
<p>高价券的负期望不是“估值贵”这么简单：一旦触发强赎，转债价格会被压向转股价值，溢价率快速归零；而正股在触发前往往已经透支。<strong>130 元以上不碰，是转债最朴素的风控。</strong></p>

<h2><em>08</em>规律五：季节性有，但不能当主策略</h2>
<div class="fig">{fig_month}<div class="note">2019—2026 月均收益（%），2 月 +2.6%、7 月 +2.6%、11 月 +2.1% 最强；9/10 月接近 0</div></div>
<p>2 月（胜率 88%）、7 月（88%）、11 月（62%）偏强，9—10 月偏弱。但样本只有 8 年，且 2 月强势与“春季躁动”重合、7 月与“年中资金面”重合，<strong>只能作为仓位节奏的辅助，不能作为独立信号</strong>。</p>

<h2><em>09</em>策略对照：为什么定稿是这一版</h2>
<table>
<tr><th>版本</th><th>年化</th><th>最大回撤</th><th>卡玛</th><th>2026</th></tr>
<tr><td>全池等权（无择时）</td><td>10.65%</td><td>−17.23%</td><td>0.62</td><td class="neg">−2.7%</td></tr>
<tr><td>低价 30（无闸门）</td><td>7.46%</td><td>−19.79%</td><td>0.38</td><td class="neg">−5.2%</td></tr>
<tr><td>低价 30 + 指数 MA60</td><td>9.62%</td><td>−7.87%</td><td>1.22</td><td class="neg">−3.4%</td></tr>
<tr><td>低价 30 + 宽度 &gt;50%</td><td>9.90%</td><td>−5.14%</td><td>1.93</td><td>+1.6%</td></tr>
<tr><td><strong>定稿：宽度闸 + 流动性倾斜 + 90 止损</strong></td><td><strong>10.59%</strong></td><td><strong>−4.87%</strong></td><td><strong>2.18</strong></td><td>+1.6%</td></tr>
</table>
<p>逐项拆解：宽度闸把回撤从 −19.79% 压到 −5.14%，是最大贡献；流动性倾斜（价格分位 + 0.2×成交额分位）把年化从 9.90% 抬到 10.53%，且不增加回撤；90 元止损再把年化抬到 10.59%、回撤压到 4.87%。<strong>三项叠加，卡玛从 0.38 提升到 2.18，接近 6 倍。</strong></p>

<h3>执行时点比参数更重要</h3>
<table>
<tr><th>信号 → 成交</th><th>年化</th><th>最大回撤</th><th>卡玛</th></tr>
<tr><td>周五收盘信号 → 当日收盘成交</td><td>10.53%</td><td>−5.08%</td><td>2.07</td></tr>
<tr><td>周五收盘信号 → 下周一开盘成交</td><td class="neg">6.33%</td><td class="neg">−8.71%</td><td>0.73</td></tr>
<tr><td>周四收盘信号 → 周五开盘成交</td><td>8.34%</td><td>−7.22%</td><td>1.15</td></tr>
<tr><td>周四收盘信号 → 周五收盘成交</td><td>6.91%</td><td>−7.71%</td><td>0.90</td></tr>
</table>
<p>同一套参数，只因成交从“当日收盘前”拖到“次日开盘”，年化从 10.53% 掉到 6.33%，卡玛从 2.07 掉到 0.73。<strong>转债的周频信号有强烈的“周五效应”，必须在 14:50 用实时价执行，不能用收盘价记账。</strong></p>

<h2><em>10</em>当前状态与操作含义</h2>
<p>截至 2026-12-07：存续 {now['alive']} 只，价格中位 {now['med']:.1f} 元，破面占比 {now['below100']*100:.1f}%，&gt;130 占比 {now['above130']*100:.1f}%，<strong>宽度 {now['breadth']*100:.1f}%</strong>（约 55/300 只站上 20 日线），闸门关闭。这意味着定稿策略当前应<strong>空仓等待</strong>，而不是因为“价格便宜”提前埋伏。</p>
<ul>
<li><strong>开闸条件：</strong>宽度回到 50% 以上（约需 150 只站上 20 日线），且最好连续 2—3 日确认；当前距离尚远。</li>
<li><strong>开闸后的组合：</strong>95—125 元、20 日成交额中位 ≥500 万、上市 ≥60 日，按“价格分位 + 0.2×成交额分位”取 30 只等权。</li>
<li><strong>执行：</strong>周五 14:50 用实时价调仓；跌破 90 元单券止损；不要用周一开盘价追。</li>
<li><strong>风控：</strong>单券止损之外，若宽度在持仓期跌回 30% 以下，应主动降仓而非等到周五。</li>
</ul>
<div class="callout"><strong>一句话：</strong>现在不是买点，是观察点。宽度 18% 的市场里，任何“低价”都可能是信用重定价的半山腰；等宽度回到 50% 以上，再让价格因子去选券。</div>

<h2><em>11</em>数据口径与局限</h2>
<ul>
<li>样本：掘金 `get_symbols(sec_type1=1030)` 全量 575 只，成功落地 556 只，含已退市券，规避幸存者偏差；面板 1,923×548，2019-01-02 至 2026-12-07。</li>
<li>价格分组的前瞻收益为重叠样本的中位数，仅用于横截面规律比较，不是可交易组合的净值。</li>
<li>缺少转股溢价率、评级、正股波动率等字段：真“双低”无法回测，本报告的“低价”是绝对价格口径，不是“价格 + 溢价率”双低。</li>
<li>退市券的最终偿付按面板最后价格计，未模拟强赎/到期按 100 元附近兑付的现金流，因此低价组的实际收益可能被低估或高估（取决于最后成交价）。</li>
<li>策略回测成本按单边 0.0005 计，年换手约 15 倍；容量测试未做，500 万以上资金需考虑冲击成本。</li>
</ul>

<div class="footer">数据与计算：本机掘金全历史面板 · 556 只转债 · 周频回测 · 成本 0.0005 · 报告生成 2026-12-08<br>
本报告为量化研究记录，不构成投资建议。历史规律会失效，尤其是当市场结构（信用风险、退市制度）发生变化时。</div>
</div>
"""

html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>可转债市场总报告 2019—2026</title>
<style>{CSS}</style></head>
<body>{body}</body></html>"""

path = os.path.join(ROOT, 'desk', '可转债总报告.html')
open(path, 'w', encoding='utf-8').write(html)
print('written', path, len(html), 'bytes')
