# -*- coding: utf-8 -*-
"""生成《游资与牛散：谁在定价，谁在退场》单页 HTML（内嵌 SVG）。"""
import json
import math
import os
from html import escape

ROOT = r'C:\Users\user\掘金'
D = json.load(open(os.path.join(ROOT, 'desk', 'hotmoney_stats.json'), encoding='utf-8'))
E = json.load(open(os.path.join(ROOT, 'desk', 'hotmoney_extra.json'), encoding='utf-8'))
E2 = json.load(open(os.path.join(ROOT, 'desk', 'hotmoney_extra2.json'), encoding='utf-8'))

INK = '#1b1b19'
MUTED = '#6d6a63'
RED = '#8f2d2d'
NAVY = '#22405c'
GOLD = '#b08a3e'
GREEN = '#3f6b52'
GRID = '#ddd6c8'
PAPER = '#f6f3ec'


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


def svg_dual(labels, bars, line, W=900, H=330, bar_color=RED, line_color=GOLD,
             bar_unit='', line_unit='板', legend=None):
    pl, pr, pt, pb = 62, 56, 34, 52
    pw, ph = W - pl - pr, H - pt - pb
    bmax = max(bars) * 1.16 or 1
    lmax = max(line) * 1.25 or 1
    yb = lambda v: pt + ph - v / bmax * ph
    yl = lambda v: pt + ph - v / lmax * ph
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img">']
    for i in range(5):
        v = bmax * i / 4
        yy = yb(v)
        out.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W-pr}" y2="{yy:.1f}" stroke="{GRID}" stroke-width="0.7"/>')
        out.append(f'<text x="{pl-7}" y="{yy+10:.1f}" text-anchor="end" font-size="10" fill="{MUTED}">{v:.0f}</text>')
    for i in range(5):
        v = lmax * i / 4
        yy = yl(v)
        out.append(f'<text x="{W-pr+7}" y="{yy+10:.1f}" text-anchor="start" font-size="10" fill="{line_color}">{v:.0f}</text>')
    n = len(labels)
    gw = pw / n
    bw = gw * 0.58
    for i, lab in enumerate(labels):
        gx = pl + gw * i
        v = bars[i]
        top = yb(v)
        h = pt + ph - top
        x = gx + gw * 0.21
        out.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{max(h,1):.1f}" fill="{bar_color}" fill-opacity="0.86" rx="1.2"/>')
        out.append(f'<text x="{x+bw/2:.1f}" y="{top-4:.1f}" text-anchor="middle" font-size="9.5" fill="{INK}">{v:.0f}</text>')
        out.append(f'<text x="{gx+gw/2:.1f}" y="{H-pb+20}" text-anchor="middle" font-size="11" fill="{MUTED}">{escape(lab)}</text>')
    pts = [(pl + gw * i + gw / 2, yl(v)) for i, v in enumerate(line)]
    path = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)
    out.append(f'<polyline points="{path}" fill="none" stroke="{line_color}" stroke-width="2.2"/>')
    for (x, y), v in zip(pts, line):
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{line_color}"/>')
        out.append(f'<text x="{x:.1f}" y="{y-8:.1f}" text-anchor="middle" font-size="9.5" fill="{line_color}">{v:.0f}</text>')
    if legend:
        lx = pl
        for name, c in legend:
            out.append(f'<rect x="{lx}" y="10" width="9" height="9" fill="{c}"/>')
            out.append(f'<text x="{lx+14}" y="18" font-size="11" fill="{MUTED}">{escape(name)}</text>')
            lx += 26 + len(name) * 11
    out.append('</svg>')
    return ''.join(out)


def svg_group(labels, series, colors, names, W=900, H=300, unit='%', ymin=0, ymax=None):
    pl, pr, pt, pb = 60, 18, 34, 52
    pw, ph = W - pl - pr, H - pt - pb
    vals = [v for s in series for v in s]
    hi = max(vals) if ymax is None else ymax
    lo = ymin
    if ymax is None:
        hi = hi * 1.15 if hi > 0 else 1
    y = lambda v: pt + ph - (v - lo) / (hi - lo) * ph
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img">']
    for i in range(5):
        v = lo + (hi - lo) * i / 4
        yy = y(v)
        out.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W-pr}" y2="{yy:.1f}" stroke="{GRID}" stroke-width="0.7"/>')
        out.append(f'<text x="{pl-7}" y="{yy+10:.1f}" text-anchor="end" font-size="10" fill="{MUTED}">{v:.1f}{unit}</text>')
    out.append(f'<line x1="{pl}" y1="{y(0):.1f}" x2="{W-pr}" y2="{y(0):.1f}" stroke="#8a8579" stroke-width="1"/>')
    n = len(labels); m = len(series); gw = pw / n; bw = gw * 0.72 / m
    for i, lab in enumerate(labels):
        gx = pl + gw * i
        for j, s in enumerate(series):
            v = s[i]
            x = gx + gw * 0.14 + bw * j
            top = min(y(v), y(0)); h = abs(y(v) - y(0))
            out.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{bw-2:.1f}" height="{max(h,0.6):.1f}" fill="{colors[j]}" rx="1.2"/>')
            out.append(f'<text x="{x+bw/2:.1f}" y="{top-5:.1f}" text-anchor="middle" font-size="9" fill="{INK}">{v:.1f}</text>')
        out.append(f'<text x="{gx+gw/2:.1f}" y="{H-pb+20}" text-anchor="middle" font-size="11" fill="{MUTED}">{escape(lab)}</text>')
    lx = pl
    for name, c in zip(names, colors):
        out.append(f'<rect x="{lx}" y="10" width="9" height="9" fill="{c}"/>')
        out.append(f'<text x="{lx+14}" y="18" font-size="11" fill="{MUTED}">{escape(name)}</text>')
        lx += 30 + len(name) * 11
    out.append('</svg>')
    return ''.join(out)


def svg_hbar(labels, values, W=900, H=280, color=NAVY, unit='亿'):
    pl, pr, pt, pb = 150, 90, 26, 26
    pw, ph = W - pl - pr, H - pt - pb
    vmax = max(values) * 1.08
    n = len(labels); bh = ph / n
    out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img">']
    for i, (lab, v) in enumerate(zip(labels, values)):
        yy = pt + i * bh + bh * 0.18
        w = v / vmax * pw
        out.append(f'<text x="{pl-10}" y="{yy+bh*0.52:.1f}" text-anchor="end" font-size="11" fill="{INK}">{escape(lab)}</text>')
        out.append(f'<rect x="{pl}" y="{yy:.1f}" width="{w:.1f}" height="{bh*0.55:.1f}" fill="{color}" rx="1.5"/>')
        out.append(f'<text x="{pl+w+8:.1f}" y="{yy+bh*0.52:.1f}" font-size="11" fill="{MUTED}">{v:,.2f}{unit}</text>')
    out.append('</svg>')
    return ''.join(out)


def fmt_pct(v):
    return f'{v:+.2f}%'


# ---------- figures ----------
years = [str(x['year']) for x in D['year']]
lu = [x['lu'] for x in D['year']]
mx = [x['max_streak'] for x in D['year']]
amt = [x['amt'] / 1e4 for x in D['year']]  # 万亿
fig_year = svg_dual(years, lu, mx, H=330, legend=[('日均涨停家数（左轴）', RED), ('年内最高连板（右轴）', GOLD)])

months = [x['month'][5:] + '月' for x in D['month26']]
mlu = [x['lu'] for x in D['month26']]
mmx = [x['max_streak'] for x in D['month26']]
fig_month = svg_dual(months, mlu, mmx, H=320, legend=[('月均涨停家数（左轴）', RED), ('月内最高连板（右轴）', GOLD)])

fig_amt = svg_group(years, [[x['amt'] / 1e4 for x in D['year']]], [NAVY], ['日均成交额'], H=250, unit='万亿', ymax=3.0)

run_labels = ['≥5 板', '≥7 板', '≥9 板']
run_series = [
    [241, 81, 30],
    [191, 44, 12],
    [125, 27, 4],
]
fig_run = svg_group(run_labels, run_series, [NAVY, GOLD, RED], ['2024', '2025', '2026'], H=260, unit='', ymax=260)

streak_labels = [x['g'] for x in D['streak']]
f1 = [x['f1'] for x in D['streak']]
f3 = [x['f3'] for x in D['streak']]
f5 = [x['f5'] for x in D['streak']]
fig_streak = svg_group(streak_labels, [f1, f3, f5], [RED, GOLD, NAVY], ['次日', '3 日', '5 日'], H=310, unit='%', ymin=0, ymax=6.8)

seat_labels = ['次日', '5 日', '120 日']
seat_buy = [24, 3, 11]
seat_sell = [95, 98, 92]
fig_seat = svg_group(seat_labels, [seat_buy, seat_sell], [NAVY, RED], ['净买入后胜率 >50% 的席位数', '净卖出后胜率 >50% 的席位数'], H=300, unit=' 家', ymin=0, ymax=100)

h2_labels = ['国泰海通总部', '高盛上海世纪大道', '中信上海分公司', '瑞银上海花园石桥路', '中金上海分公司']
h2_values = [1277.20, 945.12, 900.59, 574.23, 429.72]
fig_h2 = svg_hbar(h2_labels, h2_values, H=270)

# ---------- tables ----------
rows_year = ''.join(
    f"<tr><td>{x['year']}</td><td>{x['lu']:.1f}</td><td>{x['amt']:,.0f}</td><td>{x['max_streak']}</td>"
    f"<td>{x['avg_max']:.1f}</td><td>{x['lian']:.1f}%</td></tr>"
    for x in D['year'])

rows_run = ''
for h in ['1 板', '2 板', '3 板', '4 板', '5 板', '6 板', '7 板', '8 板', '9 板', '10 板+', '5 板+ 合计', '7 板+ 合计', '9 板+ 合计']:
    r24 = E2['run_dist']['2024'].get(h.replace(' 板+', '').replace(' 板', ''), 0)
    r25 = E2['run_dist']['2025'].get(h.replace(' 板+', '').replace(' 板', ''), 0)
    r26 = E2['run_dist']['2026'].get(h.replace(' 板+', '').replace(' 板', ''), 0)
    if h == '10 板+':
        r24 = sum(E2['run_dist']['2024'].get(str(k), 0) for k in range(10, 20))
        r25 = sum(E2['run_dist']['2025'].get(str(k), 0) for k in range(10, 20))
        r26 = sum(E2['run_dist']['2026'].get(str(k), 0) for k in range(10, 20))
    if h == '5 板+ 合计':
        r24, r25, r26 = 241, 191, 125
    if h == '7 板+ 合计':
        r24, r25, r26 = 81, 44, 27
    if h == '9 板+ 合计':
        r24, r25, r26 = 30, 12, 4
    rows_run += f"<tr><td>{h}</td><td>{r24:,}</td><td>{r25:,}</td><td>{r26:,}</td></tr>"

rows_streak = ''.join(
    f"<tr><td>{x['g']}</td><td>{x['n']:,}</td><td>{x['f1']:+.2f}%</td><td>{x['f1m']:+.2f}%</td>"
    f"<td>{x['f3']:+.2f}%</td><td>{x['f5']:+.2f}%</td><td>{x['win']:.1f}%</td>"
    f"<td>{next((y['f1'] for y in D['streak26'] if y['g'] == x['g']), 0):+.2f}%</td></tr>"
    for x in D['streak'])

rows_month = ''
for m in E2['month_streak']:
    rows_month += (
        f"<tr><td>{m['ym']}</td><td>{m.get('1板_f1', 0):+.2f}%</td><td>{m.get('2板_f1', 0):+.2f}%</td>"
        f"<td>{m.get('3板+_f1', 0):+.2f}%</td><td>{m.get('1板_n', 0):,}</td><td>{m.get('3板+_n', 0):,}</td></tr>")

promo = E.get('promote', {})
rows_promo = ''.join(
    f"<tr><td>{k}</td><td>{v:.1f}%</td></tr>"
    for k, v in promo.items()) if promo else ''

rows_spot = ''.join(
    f"<tr><td>{escape(x['name'])}</td><td>{x['max']}</td><td>{x['n']}</td><td>{x['ret']:+.1f}%</td></tr>"
    for x in [y for y in E2['top26'] if 'ST' not in y['name']][:12])

# 手工核对过的公开数据表
seat_rows = [
    ('陈小群', '银河大连黄河路', '2025 成交 320 亿+；净买次日胜率近 57%；60 日后平均 −13%'),
    ('章盟主 / 章建平', '国泰海通上海长宁江苏路、上海徐汇建国西路、宁波广福街', '次日胜率过半、后期走弱；2026 转向“情绪 + 中线趋势”'),
    ('炒股养家', '华鑫上海红宝石路、宛平南路、茅台路', '2025 净买次日胜率 70%；后期回落至 50% 以下'),
    ('孙煜 / 孙国栋', '中信上海溧阳路、光大杭州庆春路', '短中期胜率均未过半，传统打板持续衰减'),
    ('赵老哥 / 赵强', '银河绍兴、银河北京阜成路、浙商绍兴分公司', '短中期胜率未过半；2026 存在感下降'),
    ('作手新一', '国泰海通南京太平南路、南京金融城、武汉紫阳东路', '2026-11 仍活跃；首板 / 一进二为主'),
    ('方新侠', '中信西安朱雀大街、开源西安西大街、国金深圳分公司', '“量化版陈小群”，封板凶、撤退快'),
    ('92 科比', '国泰海通泰州鼓楼南路、兴业南京庐山路、中信宁波天童北路', '情绪接力，擅长弱转强'),
    ('佛山无影脚 / 廖国沛', '光大佛山绿景路、季华六路', '首板点火，隔日兑现'),
    ('消闲派', '国泰海通宜昌沿江大道、珍珠路', '首板为锚、情绪为核、分仓为盾'),
    ('余哥', '财通杭州上塘路（另有东吴苏州相城大道说法）', '2026 注销公众号；席位说法存在冲突'),
    ('量化打板席位', '华鑫上海分公司、华创上海第二分公司', '高频申报 / 撤单受监管；打板因子衰减'),
]
rows_seat = ''.join(f"<tr><td><strong>{escape(a)}</strong></td><td>{escape(b)}</td><td>{escape(c)}</td></tr>" for a, b, c in seat_rows)

niuren_rows = [
    ('章建平 / 方文艳', '云南锗业 2,627.55 万股（4.02%，22.83 亿）；华正新材 4.96%；科翔股份', '趋势 + 情绪，单票 10—20 亿，调仓快', 'Q3 加仓锗 1,961.57 万股；退出中际旭创 / 亨通 / 杭电 / 科翔；Q4 又回补科翔'),
    ('葛卫东 / 王萍 / 葛贵兰', '沐曦 + 混沌 133.9 亿；兆易 + 王萍 88.64 亿；江淮 14.09 亿；中材 7 亿定增', '硬科技长周期，8 年兆易，逆势加仓', 'Q3 兆易 −56.58% 仍坚守；中材定增浮亏 >40%'),
    ('赵建平', '东芯股份占公开持仓 60%+；香山股份、盛景微、渤海轮渡', '硬科技集中，广撒网但重心明确', '新进 3 只，增持震有科技、纵横股份'),
    ('徐开东', '宝泰隆、哈投、陕西黑猫、时代万恒、金岭矿业、金麒麟、北京文化（7 只 / 2 亿+）', '低价小票、分散、反转', '6 只持股不变，新进北京文化'),
    ('张素芬 / 夏重阳', '陕国投 A、振华科技、新兴铸管、ST 海泰、中兴商业（5 只 / 4 亿+）', '低关注、逆势抄底', '加仓振华、新兴铸管、中兴商业'),
    ('陈发树', '雷电微力', '长期持有，极少动', '十年首次减持'),
    ('刘鑫', '天银机电 1,418.29 万股 / 4.17 亿；金利华电 313.32 万股 / 0.77 亿', '商业航天赛道内部切换', '减持天银机电 3,200 股，新进金利华电'),
]
rows_niuren = ''.join(f"<tr><td><strong>{escape(a)}</strong></td><td>{escape(b)}</td><td>{escape(c)}</td><td>{escape(d)}</td></tr>" for a, b, c, d in niuren_rows)

regime_rows = [
    ('进攻', '≥90 家', '≥7 板', '≥22%', '≥2.0 万亿', '40—50%'),
    ('均衡', '70—90 家', '5—6 板', '20—22%', '1.7—2.0 万亿', '20—30%'),
    ('防守', '50—70 家', '≤5 板', '<20%', '1.3—1.7 万亿', '0—10%'),
    ('冰点', '<50 家', '≤4 板', '<18%', '<1.3 万亿', '0（只做 T+0）'),
]
rows_regime = ''.join(f"<tr><td><strong>{a}</strong></td><td>{b}</td><td>{c}</td><td>{d}</td><td>{e}</td><td>{f}</td></tr>" for a, b, c, d, e, f in regime_rows)

strategy_rows = [
    ('情绪温度计', '固定打板 / 固定仓位', '六指标四档 regime：涨停家数、最高板、连板占比、成交额、晋级率、炸板率', '最高板 ≤4 或连板占比 <20% 时，打板权重降到 0—10%', '先活下来，再谈收益'),
    ('龙头筛选', '首板撒网、看板数', '3 板以上 + 成交额 ≥10 亿 + 板块前 2 + 非 ST + 非一字板', '买点放在“分歧转一致”，不追封板瞬间', '把胜率从 17% 的 1 进 2 漏斗里挪出来'),
    ('风控 overlay', '只看个股止损', '龙虎榜净卖出 > 净买入；高位板次日不封减半；5 日强制止盈 / 止损', '净卖出信号优先于净买入信号', '利用“跟卖准”的结构性优势'),
    ('牛散跟踪', '追季报持仓', '只把牛散当产业方向信号，不当买点', '章建平 / 葛卫东加仓方向：AI 上游、存储、PCB、锗', '避免 45 天披露滞后'),
    ('T+0 可转债', '股票 T+1，日内无法纠错', '独立子账户，只做正股涨停 / 主线联动', '溢价率 <30%、成交额 >5 亿、换手 >10%；日内了结', '给进攻档增加日内弹性'),
    ('数据与回测', '无龙虎榜原始数据、无封单', '接入东财 / 同花顺龙虎榜；补炸板率、封单、开盘溢价', '分 regime 回测；成本按 0.1% 滑点 + 0.05% 手续费', '避免“收盘涨停价买入”的不可实现假设'),
]
rows_strategy = ''.join(f"<tr><td><strong>{escape(a)}</strong></td><td>{escape(b)}</td><td>{escape(c)}</td><td>{escape(d)}</td><td>{escape(e)}</td></tr>" for a, b, c, d, e in strategy_rows)

CSS = """
:root{--ink:#1b1b19;--muted:#6d6a63;--red:#8f2d2d;--navy:#22405c;--gold:#b08a3e;--green:#3f6b52;--paper:#f6f3ec;--line:#ddd6c8;}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--paper);color:var(--ink);font-family:"Songti SC","STSong","SimSun",Georgia,serif;line-height:1.78;font-size:15px;-webkit-font-smoothing:antialiased}
.wrap{max-width:1000px;margin:0 auto;padding:58px 52px 90px}
.kicker{font-family:"Microsoft YaHei","PingFang SC",sans-serif;font-size:11px;letter-spacing:.28em;color:var(--red)}
h1{font-size:46px;line-height:1.16;margin:16px 0 10px;font-weight:700;letter-spacing:.01em}
.sub{color:var(--muted);font-size:14px;font-family:"Microsoft YaHei","PingFang SC",sans-serif;line-height:1.7}
.byline{margin-top:22px;font-size:12px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif;letter-spacing:.04em}
.rule{height:1px;background:var(--ink);margin:30px 0 0;opacity:.7}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);margin:30px 0 8px;border:1px solid var(--line)}
.metric{background:#fbf9f3;padding:18px 16px 14px}
.metric b{display:block;font-size:30px;color:var(--red);font-family:Georgia,serif;line-height:1.15;font-weight:700}
.metric span{display:block;margin-top:5px;font-size:11px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif;letter-spacing:.03em}
h2{font-size:24px;margin:56px 0 12px;padding-top:20px;border-top:1px solid var(--line);font-weight:700}
h2 em{font-style:normal;color:var(--red);font-family:Georgia,serif;font-size:14px;letter-spacing:.12em;margin-right:12px;vertical-align:2px}
h3{font-size:17px;margin:28px 0 8px;font-family:"Microsoft YaHei","PingFang SC",sans-serif;font-weight:600;color:var(--navy)}
p{margin:11px 0;text-align:justify}
.lead{font-size:16.5px;line-height:1.85}
.note{font-size:12px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif;margin-top:8px;line-height:1.65}
.fig{margin:20px 0 10px;background:#fbf9f3;border:1px solid var(--line);padding:14px 16px 8px}
.fig svg{width:100%;height:auto;display:block}
table{width:100%;border-collapse:collapse;margin:16px 0;font-family:"Microsoft YaHei","PingFang SC",sans-serif;font-size:12.3px;line-height:1.55}
th,td{padding:8px 7px;border-bottom:1px solid var(--line);text-align:right;vertical-align:top}
th:first-child,td:first-child{text-align:left}
th{color:var(--muted);font-weight:500;border-bottom:1px solid #a9a396;background:#fbf9f3}
.neg{color:var(--red)}
.pos{color:var(--green)}
.callout{border-left:3px solid var(--red);background:#fbf7ef;padding:15px 20px;margin:22px 0;font-size:14.5px;line-height:1.8}
.warn{border-left:3px solid var(--gold);background:#fbf7ef;padding:14px 20px;margin:20px 0;font-size:13.5px;color:#4c463d}
.two{display:grid;grid-template-columns:1fr 1fr;gap:28px}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:18px}
.card{background:#fbf9f3;border:1px solid var(--line);padding:16px 16px 12px}
.card b{display:block;font-size:20px;color:var(--red);font-family:Georgia,serif}
.card span{font-size:12px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif}
ol,ul{margin:10px 0 10px 22px;padding:0}
li{margin:6px 0}
.small{font-size:12px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif}
.footer{margin-top:64px;padding-top:20px;border-top:1px solid var(--ink);font-size:12px;color:var(--muted);font-family:"Microsoft YaHei",sans-serif;line-height:1.8}
.strategy-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:18px 0 8px}
.strategy-card{background:#fbf9f3;border:1px solid var(--line);padding:16px 18px 12px}
.strategy-card h4{margin:0 0 8px;font-size:13px;letter-spacing:.06em;color:var(--red);font-family:"Microsoft YaHei",sans-serif;font-weight:600}
.strategy-card p{margin:6px 0;font-size:12.5px;line-height:1.7;color:#3d3932}
.strategy-card .trig{border-top:1px dotted #cfc7b7;padding-top:7px;margin-top:8px;color:var(--navy)}
a{color:var(--navy);text-decoration:none;border-bottom:1px dotted #a9a396}
@media(max-width:760px){.wrap{padding:32px 18px}.metrics{grid-template-columns:1fr 1fr}h1{font-size:32px}.two,.three,.strategy-grid{grid-template-columns:1fr}table{font-size:11px}th,td{padding:6px 5px}}
"""

body = f"""
<div class="wrap">
<div class="kicker">A-SHARE MICROSTRUCTURE · 2019—2026</div>
<h1>游资与牛散：谁在定价，谁在退场</h1>
<div class="sub">2026 A 股微观交易生态的席位、手法与收益结构研究<br>
全 A 5,224 只 · 1,923 个交易日 · 数据截至 2026-12-07</div>
<div class="byline">步天研究 · 2026-12-08 · 研究记录，不构成投资建议</div>
<div class="rule"></div>

<div class="metrics">
<div class="metric"><b>89.7</b><span>2026 日均涨停家数（截至 12-07）</span></div>
<div class="metric"><b>12</b><span>2026 年内最高连板（2025：19 板）</span></div>
<div class="metric"><b>19.0%</b><span>连板占涨停比（2024：25.3%）</span></div>
<div class="metric"><b>24</b><span>2025 百强席位净买入次日胜率 &gt;50% 的家数</span></div>
</div>

<h2><em>00</em>结论摘要</h2>
<p class="lead">2026 年不缺涨停，缺的是连续性；不缺游资，缺的是能穿越量化的手法。指数从 5 月高点回撤近两成，涨停家数却创下 2019 年以来最高——这不是“牛市”，而是一场高换手、低高度、快轮动的存量博弈。</p>
<ol>
<li><strong>广度最热、高度最冷。</strong>2026 日均涨停 <strong>89.7</strong> 家、日均成交 <strong>2.38 万亿</strong>，均为 2019—2026 最高；但年内最高板只有 <strong>12 板</strong>（2025 为 19 板），连板占涨停 <strong>19.0%</strong>（2024 为 25.3%）。资金很多，但不愿过夜。</li>
<li><strong>首板溢价在退，高位板溢价还在。</strong>2026 首板次日 <strong>+1.40%</strong>（2024 为 +2.37%），3 板以上次日 <strong>+2.99%</strong>；1 进 2 晋级率只有 <strong>17.4%</strong>，3 进 4 为 45.1%。撒网首板是负期望，等 3 板确认反而“越走越顺”——代价是买点更高、回撤更大。</li>
<li><strong>龙虎榜“跟买”是短半衰，“跟卖”才是长有效。</strong>2025 百强席位中，净买入后次日胜率 &gt;50% 只有 <strong>24 家</strong>、5 日 <strong>3 家</strong>、120 日 <strong>11 家</strong>；净卖出后次日 / 5 日 / 120 日胜率 &gt;50% 的分别有 <strong>95 / 98 / 92 家</strong>。陈小群席位次日胜率近 57%，60 日后平均 <strong>−13%</strong>。</li>
<li><strong>龙虎榜不再是“游资榜”。</strong>2026 H1 营业部龙虎榜成交 <strong>2.48 万亿</strong>（同比 +75.65%）；前十席位由国泰海通总部、高盛、中信上海、瑞银、摩根大通等机构 / 外资 / 总部席位占据，东财拉萨系从 2025 年包揽前三退到 H1 第 11—13、H2 最高第 8。传统游资席位存在感明显下降。</li>
<li><strong>牛散分三派，赚的不是同一种钱。</strong>产业趋势派（章建平家族 70 亿+、葛卫东家族沐曦 + 混沌 133.9 亿、兆易 + 王萍 88.64 亿）、硬科技集中派（赵建平东芯占 60%+）、低价反转派（徐开东 7 只 / 2 亿、张素芬 5 只 / 4 亿）。共同点是押产业周期、逆人性、低换手；不同点是集中度与持有周期。</li>
<li><strong>对策略的含义：先开关，再选股。</strong>2026-12-07 涨停 62 家、最高 4 板、连板占比 19%、成交 1.585 万亿——处在“防守 / 冰点边缘”。这个位置不该满仓打板，应该把仓位让给主线龙头低吸和可转债 T+0，等最高板回到 7 板以上再进攻。</li>
</ol>

<h2><em>01</em>2026：指数在退，涨停在疯</h2>
<p>12 月 7 日，上证收 <strong>3600.62</strong>（−0.50%），深成指 <strong>10,599.24</strong>（−0.95%），创业板指 <strong>2301.07</strong>（−2.25%）；两市成交 <strong>1.585 万亿</strong>，较前一日缩量约 4,500 亿；上涨 1,556 家、下跌 3,887 家，涨停 53 家、跌停 46 家。量在退，面在缩，高位算力硬件杀跌，消费 / 建材 / 地产低位轮动。</p>
<p>把时间拉长，2026 的上证从 2025 年末的 3,968.84 点出发，5 月 14 日盘中冲到 <strong>4,258.86</strong>，11 月 26 日回落至 <strong>3,476.88</strong>，最大回撤 <strong>−18.36%</strong>；截至 12 月 7 日，年内 <strong>−9.28%</strong>，距高点 <strong>−15.46%</strong>。这是一轮典型的“指数熊、个股疯”：指数在退，涨停在疯，资金不是没有，而是不敢停留。</p>
<div class="fig">{fig_year}<div class="note">2019—2026 日均涨停家数（红柱，左轴）与年内最高连板（金线，右轴）。2026 为截至 12-07 的 224 个交易日，不是完整年度。</div></div>
<table>
<tr><th>年份</th><th>日均涨停（家）</th><th>日均成交额（亿元）</th><th>年内最高板</th><th>平均最高板</th><th>连板占涨停</th></tr>
{rows_year}
</table>
<p>三个年份放在一起，结构变化非常清楚：2024 年日均涨停 87.3 家、最高 17 板、连板占比 25.3%；2025 年 73.9 家、19 板、23.0%；2026 年 <strong>89.7 家、12 板、19.0%</strong>。涨停更多、成交更大，但高度和连板占比同时下台阶——这是“首板多、接力少、高度压缩”的典型形态，也是量化高频博弈最直接的痕迹。</p>
<div class="fig">{fig_month}<div class="note">2026 月度涨停家数（红柱）与月内最高连板（金线）。6 月、11 月涨停最热，但最高板只有 7；10 月涨停最少，却出现 10 板。</div></div>
<p>月度数据把“热度”和“高度”的脱钩暴露得更彻底：6 月日均涨停 <strong>118.1</strong> 家、11 月 <strong>117.6</strong> 家，月内最高板都只有 <strong>7</strong>；10 月日均涨停只有 <strong>61.6</strong> 家，却出现了 <strong>10 板</strong>。妖股不再由整体热度决定，而由少数资金在少数标的上“抱团造妖”决定。12 月截至 7 日，日均涨停 78.2 家、最高 6 板、日均成交 1.79 万亿；12-07 当日最高只剩 4 板，情绪正在退潮。</p>
<div class="fig">{fig_amt}<div class="note">2019—2026 日均成交额（万亿）。2026 日均 2.38 万亿，是 2019 年的 4.8 倍、2024 年的 2.3 倍。</div></div>
<h3>2026 的资金主线：从算力硬件到上游“卖铲人”</h3>
<p>龙虎榜头部席位在 2026 年的方向并不分散：半导体（兆易创新、长电科技、华天科技）、光模块 / PCB（中际旭创、源杰科技、红板科技）、新能源 / 新材料（先导基电、中国巨石、赣锋锂业）。到 Q3，牛散的方向更往上游走——章建平加仓云南锗业，方文艳卡位华正新材、科翔股份，葛卫东守兆易、沐曦。资金主线的迁移路径很清楚：<strong>从“算力整机”往“材料 / 器件 / 存储”上游找确定性</strong>，从“讲故事”往“涨价、扩产、订单”找证据。</p>
<h3>2026Q4 的宏观底色：托底与扰动并存</h3>
<p>11 月制造业 PMI 为 <strong>49.4</strong>，连续两个月低于荣枯线；美联储 12 月加息 25bp 的概率被市场打到 <strong>95%</strong>；11 月全 A 日均成交 <strong>1.67 万亿</strong>、两融余额 <strong>2.1 万亿</strong>；11 月 30 日融资保证金比例从 100% 降到 80%，理论增量资金近 <strong>4,000 亿</strong>。内部政策托底、外部流动性扰动，决定了 2026Q4 更可能是“震荡 + 结构”，而不是全面牛。对游资而言，这种环境最适合“快进快出”，最不适合“满仓死拿”。</p>

<h2><em>02</em>连板的高度，正在被压缩</h2>
<p>把每一段连续涨停视为一个“run”，按峰值高度统计：2024 年 5 板以上的 run 有 <strong>241</strong> 段，2025 年 <strong>191</strong> 段，2026 年只剩 <strong>125</strong> 段；7 板以上从 81 → 44 → <strong>27</strong>；9 板以上从 30 → 12 → <strong>4</strong>；10 板以上从 20 → 6 → <strong>2</strong>。这不是“没有妖股”，而是“妖股寿命变短”。</p>
<div class="fig">{fig_run}<div class="note">连板 run 的尾部数量：高度 ≥5 / ≥7 / ≥9 板，2024、2025、2026 对比。2026 的 9 板以上只剩 4 段。</div></div>
<table>
<tr><th>run 峰值高度</th><th>2024</th><th>2025</th><th>2026</th></tr>
{rows_run}
</table>
<p>2026 的尾部名单很薄：12 板只有锋龙股份 1 只，10 板只有新华传媒 1 只，9 板只有 *ST 准油、爱丽家居 2 只；2024 则有 17 板、14 板、13 板各 1—3 只。高度压缩的直接后果是：接力的赔率下降，首板撒网需要更多样本才能覆盖成本，高位板变成少数“辨识度资产”。</p>
<div class="callout"><strong>但高度不等于收益。</strong>2026 年 9 板 *ST 准油年内 <strong>−37.4%</strong>、8 板 *ST 宝馨 <strong>−62.0%</strong>、7 板 *ST 闻泰 <strong>−73.8%</strong>；8 板华电辽能 <strong>+180.3%</strong> 是例外。连板高度只说明“有人愿意在更短的时间里接”，不说明“最终能赚钱”。</div>

<h2><em>03</em>接力溢价：首板在退，高位板还在</h2>
<p>把 2019—2026 全部“涨停—次日”样本按连板高度分组，收盘到收盘的理论收益如下。口径是“涨停收盘价买入、次日收盘卖出”，未扣成本，也未考虑封板买不进——这是最大的偏差，后文会单独说明。</p>
<div class="fig">{fig_streak}<div class="note">按连板高度分组的次日 / 3 日 / 5 日平均收益（%）。样本为 2019—2026 全市场，剔除上市不足 60 日的新股。</div></div>
<table>
<tr><th>连板高度</th><th>样本</th><th>次日均值</th><th>次日中位</th><th>3 日</th><th>5 日</th><th>次日胜率</th><th>2026 次日</th></tr>
{rows_streak}
</table>
<p>全样本的规律很干净：板数越高，接力溢价越高——1 板 <strong>+1.62%</strong>、2 板 +1.85%、3 板 +2.74%、4 板 +2.85%、5 板+ <strong>+3.17%</strong>，胜率从 56.7% 抬到 66.8%。中位数更夸张：3 板 +4.93%、4 板 +5.05%、5 板+ <strong>+6.16%</strong>，说明分布右偏，少数大肉、多数小亏，均值被少数样本拉高。</p>
<p>2026 的结构是“首板退、高位稳”：首板次日 <strong>+1.40%</strong>（2024 为 +2.37%），2 板 +1.75%，3 板 +3.12%，4 板 +2.55%，5 板+ <strong>+3.19%</strong>。首板溢价被量化与通道抹平，高位板仍保留“辨识度溢价”，但样本少、买不进、回撤大。</p>
<h3>晋级率：1 进 2 是最狠的漏斗</h3>
<p>全样本的晋级率：1 进 2 <strong>17.4%</strong>、2 进 3 <strong>32.3%</strong>、3 进 4 <strong>45.1%</strong>、4 进 5 <strong>48.0%</strong>。首板晋级极难，3 板以上反而“越走越顺”——这不是因为高位板更容易涨，而是因为能走到 3 板的标的已经经过关注度、题材、资金的层层筛选，是条件概率，不是因果。</p>
<table>
<colgroup><col style="width:40%"><col style="width:30%"><col style="width:30%"></colgroup>
<tr><th>晋级路径</th><th>晋级率</th><th>含义</th></tr>
<tr><td>1 进 2</td><td><strong>17.4%</strong></td><td>首板撒网的最狠漏斗</td></tr>
<tr><td>2 进 3</td><td><strong>32.3%</strong></td><td>淘汰率仍高，但开始分层</td></tr>
<tr><td>3 进 4</td><td><strong>45.1%</strong></td><td>辨识度资金开始抱团</td></tr>
<tr><td>4 进 5</td><td><strong>48.0%</strong></td><td>接近“能走多远看情绪”</td></tr>
</table>
<div class="callout"><strong>可执行的含义：</strong>要么不做首板，要做就等 3 板确认；但 3 板确认的代价是买点更高、回撤更大。对量化系统，正确的做法不是“提高首板预测准确率”，而是“把首板权重降下来，把 3 板以上的辨识度因子权重提上去”。</div>
<h3>2026 月度：高位板穿越情绪，首板跟着情绪坐过山车</h3>
<table>
<tr><th>月份</th><th>1 板次日</th><th>2 板次日</th><th>3 板+ 次日</th><th>1 板样本</th><th>3 板+ 样本</th></tr>
{rows_month}
</table>
<p>7 月是全年最差的一个月：1 板 <strong>+0.23%</strong>、2 板 +0.74%、3 板+ +2.09%；10 月 2 板直接 <strong>−0.01%</strong>；11 月反弹月，1 板 <strong>+3.57%</strong>，但 2 板只有 +0.81%；12 月截至 7 日，1 板 <strong>−0.71%</strong>。3 板+ 在 12 个月里只有 2 月低于 2.1%，其余都在 2.1—3.8%——高位板确实更“抗情绪”，但样本只有 32—158 段/月，容量极小。</p>
<h3>20cm 与 10cm：弹性更大，刀更快</h3>
<p>2026 的 20cm 样本（创业板 / 科创板）次日平均 <strong>+2.46%</strong>、胜率 57.9%；10cm 样本 <strong>+1.67%</strong>、胜率 57.3%。20cm 的次日溢价高 0.79 个百分点，但波动和回撤也更大；它是 2026 的主战场，也是量化最能发挥速度优势的地方。</p>

<h2><em>04</em>席位：跟买是短半衰，跟卖是长有效</h2>
<p>2025 年龙虎榜成交额 <strong>5.56 万亿</strong>，同比 +74%，创历史新高（2015 年为 4.34 万亿）。但成交额大，不等于“跟着买能赚”。证券时报数据宝对 2025 年百强席位的统计给出了一个很不客气的结论：</p>
<div class="fig">{fig_seat}<div class="note">2025 年龙虎榜成交额百强席位中，净买入 / 净卖出后次日、5 日、120 日胜率 &gt;50% 的席位数。净卖出信号明显更准。</div></div>
<p>净买入后次日胜率 &gt;50% 的只有 <strong>24 家</strong>，5 日 <strong>3 家</strong>，120 日 <strong>11 家</strong>；唯一中短期都 &gt;50% 的是华泰证券苏州吴中大道。净卖出后次日 / 5 日 / 120 日胜率 &gt;50% 的分别有 <strong>95 / 98 / 92 家</strong>；机构席位净卖出后 5 / 20 / 60 / 120 日胜率均 &gt;55%。</p>
<div class="callout"><strong>这不是说游资不赚钱，而是说“看见净买入再跟”这个动作不赚钱。</strong>龙虎榜在 16:30—17:30 披露，你看到的是收盘后的底牌；T+1 只能次日买，最好的那段溢价已经被吃掉了。净卖出反而更适合做风控：它不要求你买在低位，只要求你在别人撤退时不要接最后一棒。</div>
<h3>顶级游资：短期越猛，长期越容易衰减</h3>
<table>
<tr><th>称号</th><th>常见席位</th><th>2025 关键数据</th></tr>
<tr><td><strong>陈小群</strong></td><td>银河大连黄河路</td><td>成交 320 亿+；净买次日胜率近 <strong>57%</strong>；60 日后平均 <strong>−13%</strong></td></tr>
<tr><td><strong>章盟主 / 章建平</strong></td><td>国泰海通上海长宁江苏路</td><td>次日胜率过半，后期持续走弱</td></tr>
<tr><td><strong>炒股养家</strong></td><td>华鑫上海红宝石路</td><td>净买次日胜率 <strong>70%</strong>，后期回落至 50% 以下</td></tr>
<tr><td><strong>孙煜 / 孙国栋</strong></td><td>中信上海溧阳路</td><td>短中期胜率均未过半</td></tr>
<tr><td><strong>赵老哥 / 赵强</strong></td><td>银河绍兴</td><td>短中期胜率均未过半</td></tr>
</table>
<p>这五个人代表了三代游资：陈小群是“互联网战法 + 高胜率短打”，章盟主是“情绪 + 中线趋势”，炒股养家是“极短、极准、极快”，孙煜 / 赵强是传统打板的巅峰。2025 的数据说明，<strong>短期胜率越高，越难在 60 日尺度上守住收益</strong>——不是他们变菜了，而是对手从人变成了算法，接力的半衰期被压缩。</p>
<h3>2026：席位大洗牌，龙虎榜不再是游资榜</h3>
<p>2026 H1，券商营业部龙虎榜总成交 <strong>2.48 万亿</strong>，同比 +75.65%；5,486 家营业部上榜 5.69 万次；前 100 名合计 1.87 万亿，占 75.42%。另一口径下，百强活跃席位合计 2.12 万亿、上榜 31,071 次，前十席位占百强 <strong>55.08%</strong>，前五占前十 <strong>64.9%</strong>。</p>
<div class="fig">{fig_h2}<div class="note">2026 下半年（7/1—10/12）龙虎榜成交额前五席位，单位亿元。国泰海通总部、高盛、中信上海、瑞银、中金上海占据前排。</div></div>
<table>
<tr><th>2026 H1 前列席位</th><th>成交额（亿元）</th><th>2026 H2 前列席位</th><th>成交额（亿元） / 上榜次数</th></tr>
<tr><td>国泰海通总部</td><td>2,119.51</td><td>国泰海通总部</td><td>1,277.20 / 618</td></tr>
<tr><td>高盛上海世纪大道</td><td>1,778.93</td><td>高盛上海世纪大道</td><td>945.12 / 569</td></tr>
<tr><td>中信上海分公司</td><td>1,342.21</td><td>中信上海分公司</td><td>900.59</td></tr>
<tr><td>瑞银上海花园石桥路</td><td>1,297.85</td><td>瑞银上海花园石桥路</td><td>574.23</td></tr>
<tr><td>摩根大通上海银城中路</td><td>1,038.82</td><td>中金上海分公司</td><td>429.72</td></tr>
</table>
<p>东财拉萨系的退潮是最直观的信号：2025 年拉萨团结路第一、金融城南环路、东环路第二包揽全年成交额前三；2026 H1 这三家退到第 11—13 名，H2 最高只剩第 8。与此同时，国泰海通 17 席、华泰 11 席、东财 9 席、中信 7 席——头部券商的总部 / 分公司席位，取代了传统游资营业部，成为龙虎榜的“前排”。</p>
<p>游资的存在感也在数据上收缩：2026 年 1 月有游资营业部参与的上榜个股日均 <strong>72 只</strong>，2 月 <strong>58 只</strong>，3 月至 19 日 <strong>57 只</strong>；连板超过 5 个的个股，2026 年以来只有 <strong>15 只</strong>，而 2025 Q3 / Q4 分别为 20 / 35 只。</p>
<p>对手盘的变化更根本：截至 2026 年 2 月，百亿私募 <strong>126 家</strong>，其中量化 <strong>62 家</strong>，首次超过主观多头；量化日均成交占比 <strong>30%—40%</strong>，在小盘股里更高。2025 年末量化私募规模突破 1.8 万亿。价格笼子、异常撤单监管、独立交易单元整改（至少 10 个活跃账户），把传统打板的“通道 + 手速”优势一点点抹平。</p>
<div class="warn"><strong>席位对照的使用说明：</strong>以下对应关系来自市场俗称、媒体整理和营业部公开信息，不是官方认定。席位会迁移、会换马甲，同一营业部也可能有多个资金共用；余哥、小鳄鱼、作手新一等还存在多种说法。把它当“观察线索”，不要当“身份证明”。</div>
<table>
<colgroup><col style="width:13%"><col style="width:39%"><col style="width:48%"></colgroup>
<tr><th>称号</th><th>常见席位（市场俗称）</th><th>手法 / 2026 状态</th></tr>
{rows_seat}
</table>

<h2><em>05</em>游资的四种活法</h2>
<h3>5.1 情绪接力型：从“数板”到“多因子”</h3>
<p>代表：赵老哥、孙煜、陈小群、作手新一、92 科比、佛山无影脚、消闲派。核心手法是首板点火、一进二、龙头首阴、弱转强，赚的是情绪周期从冰点到高潮的那段。2026 的环境对这套打法很不友好：首板次日 +1.40%、1 进 2 只有 17.4%、年内最高 12 板、量化占小盘成交 40%+。纯情绪 alpha 在衰减，活下来的做法是“降频 + 逻辑前置 + 多因子”：把打板当增厚，不当唯一；把情绪监控、龙虎榜、板块联动一起放进模型。</p>
<h3>5.2 主线龙头型：从“打板”到“抱团”</h3>
<p>代表：章盟主、方新侠、炒股养家（后期）。核心是产业主线 + 龙头抱团 + 分歧转一致，持有 3—10 日，单票重仓。2026 最典型的案例是章建平家族：Q3 加仓云南锗业 <strong>1,961.57 万股</strong>，持 <strong>2,627.55 万股 / 4.02% / 22.83 亿</strong>；方文艳新进华正新材 <strong>4.96%</strong>、科翔股份，合计公开持仓 <strong>23 亿+</strong>；同时退出中际旭创、亨通光电、杭电股份、科翔股份前十大，Q4 又回补科翔。方向很明确：沿着 AI 产业链往上游找“卖铲人”——锗、磷化铟、覆铜板、PCB、存储。</p>
<h3>5.3 硬科技长持型：从“赚快钱”到“做时间的朋友”</h3>
<p>代表：葛卫东。兆易创新从 2018 年拿到现在，近 8 年；沐曦 + 混沌投资合计 <strong>133.9 亿</strong>，兆易 + 王萍 <strong>88.64 亿</strong>；Q1 还持有江淮 14.09 亿、曙光数创 1.67 亿、优刻得 1.06 亿、微电生理 0.78 亿。代价也很真实：Q3 兆易股价 <strong>−56.58%</strong>，他仍坚守；中材科技定增 7 亿、51.4 元，11 月 20 日跌到 30.06 元，浮亏 <strong>&gt;40%</strong>。这不是“稳赚”，是“看对产业、扛住回撤”。</p>
<h3>5.4 低价反转型：高赔率，低胜率</h3>
<p>代表：徐开东、张素芬 / 夏重阳、部分 ST 妖股资金。徐开东 7 只 / 2 亿+，宝泰隆、哈投、陕西黑猫、时代万恒、金岭矿业、金麒麟、北京文化，6 只持股不变、新进北京文化；张素芬 5 只 / 4 亿+，陕国投 A、振华科技、新兴铸管、ST 海泰、中兴商业，加仓振华、新兴铸管、中兴商业。2026 的 ST 妖股能把板数打到 8—9 板，但年内收益可以是 −37% 到 −74%：<strong>连板高度是交易热度，不是财富效应</strong>。</p>

<h2><em>06</em>牛散谱系：三种钱，三种时间</h2>
<p>牛散的钱和游资的钱不是一种钱。游资赚“情绪从冰点到高潮”的差价，牛散赚“产业周期从起点到共识”的差价。前者按天算，后者按季度、按年算。2026 三季报把这条分界线画得很清楚：章建平家族把仓位往 AI 上游集中，葛卫东家族在存储 / GPU / 新材料上死守，赵建平把六成公开仓位压在东芯，徐开东继续分散在低价小票，陈发树十年首次减持。</p>
<table>
<colgroup><col style="width:13%"><col style="width:35%"><col style="width:21%"><col style="width:31%"></colgroup>
<tr><th>牛散</th><th>代表持仓（2026 Q3 / Q1）</th><th>风格</th><th>2026 关键动作</th></tr>
{rows_niuren}
</table>
<div class="callout"><strong>牛散跟踪的正确姿势：</strong>季报披露滞后至少 45 天，你看到的是“上季度末的底牌”。章建平加仓云南锗业的消息公开时，股价已经走完一大段；葛卫东的中材定增已经浮亏 40%。牛散持仓是“产业方向信号”，不是“买点信号”。真正可用的，是他们共同押注的产业变量：AI 上游材料、存储、PCB、商业航天。</div>

<h2><em>07</em>八条规律</h2>
<ol>
<li><strong>高度是温度计，不是收益保证。</strong>2026 最高 12 板，但 9 板 *ST 准油年内 −37.4%、8 板 *ST 宝馨 −62.0%。板数只说明短线资金愿意接，不说明公司值这个价。</li>
<li><strong>首板是概率游戏，高位板是辨识度游戏。</strong>1 进 2 只有 17.4%，3 进 4 有 45.1%；首板次日 +1.40%，3 板+ +2.99%。首板要靠大数覆盖成本，高位板要靠少数重仓。</li>
<li><strong>席位“跟买”短半衰，“跟卖”长有效。</strong>2025 百强净买入次日胜率 &gt;50% 仅 24 家，净卖出 95 家；陈小群次日 57%、60 日 −13%。跟买是交易，跟卖是风控。</li>
<li><strong>游资的对手是量化，不是另一个游资。</strong>量化占日均成交 30%—40%，百亿量化私募 62 家首超主观；价格笼子、异常撤单监管、独立交易单元整改，抹平了通道和手速优势。</li>
<li><strong>牛散赚产业周期的钱，不是情绪的钱。</strong>章建平押锗 / PCB，葛卫东押存储 / GPU，持有以年计；游资押情绪，持有以天计。两种钱不能混在一起做。</li>
<li><strong>2026 的定价权在“机构 + 外资 + 总部”。</strong>H1 龙虎榜前十由国泰海通总部、高盛、中信上海、瑞银、摩根大通等占据；东财拉萨系退到 11—13 名。龙虎榜从“游资榜”变成“机构榜”。</li>
<li><strong>越热，越要降低“持久性”假设。</strong>6 月、11 月涨停 118 / 117 家，最高板只有 7；10 月涨停 61.6 家，却出 10 板。妖股与整体热度脱钩，不能用“涨停多”推断“接力好做”。</li>
<li><strong>最好的策略是切换，不是预测。</strong>用涨停家数、最高板、连板占比、成交额、晋级率做 regime switch；进攻档集中打，防守档忍住手。2026-12-07 是防守档，不是满仓档。</li>
</ol>

<h2><em>08</em>把规律变成开关：对“步天”的策略映射</h2>
<p>这套研究对代码的意义，不是再加一个“预测涨停”的因子，而是加一个“环境开关”和“风控 overlay”。2026 的教训是：同样的打板策略，在进攻档能赚，在防守档会把利润全吐回去；同样的牛散持仓，在产业起点能赚，在共识顶部会接盘。</p>
<div class="strategy-grid">
<div class="strategy-card"><h4>01 · 情绪温度计</h4><p><b>现在：</b>固定打板、固定仓位，不看环境。</p><p><b>升级：</b>六指标四档 regime——涨停家数、最高板、连板占比、成交额、晋级率、炸板率。</p><p class="trig"><b>触发：</b>最高板 ≤4 或连板占比 &lt;20% 时，打板权重降到 0—10%。</p></div>
<div class="strategy-card"><h4>02 · 龙头筛选</h4><p><b>现在：</b>首板撒网、只看板数。</p><p><b>升级：</b>3 板以上 + 成交额 ≥10 亿 + 板块前 2 + 非 ST + 非一字板。</p><p class="trig"><b>买点：</b>放在“分歧转一致”，不追封板瞬间。</p></div>
<div class="strategy-card"><h4>03 · 风控 overlay</h4><p><b>现在：</b>只看个股止损。</p><p><b>升级：</b>龙虎榜净卖出 &gt; 净买入；高位板次日不封减半；5 日强制止盈 / 止损。</p><p class="trig"><b>原则：</b>净卖出信号优先于净买入信号。</p></div>
<div class="strategy-card"><h4>04 · 牛散跟踪</h4><p><b>现在：</b>追季报持仓，滞后 45 天。</p><p><b>升级：</b>只把牛散当产业方向信号，不当买点。</p><p class="trig"><b>方向：</b>章建平 / 葛卫东加仓的 AI 上游、存储、PCB、锗。</p></div>
<div class="strategy-card"><h4>05 · T+0 可转债</h4><p><b>现在：</b>股票 T+1，日内无法纠错。</p><p><b>升级：</b>独立子账户，只做正股涨停 / 主线联动。</p><p class="trig"><b>参数：</b>溢价率 &lt;30%、成交额 &gt;5 亿、换手 &gt;10%；日内了结。</p></div>
<div class="strategy-card"><h4>06 · 数据与回测</h4><p><b>现在：</b>无龙虎榜原始数据、无封单。</p><p><b>升级：</b>接入东财 / 同花顺龙虎榜；补炸板率、封单、开盘溢价。</p><p class="trig"><b>成本：</b>分 regime 回测，按 0.1% 滑点 + 0.05% 手续费。</p></div>
</div>
<h3>四档 regime：先决定打不打，再决定打什么</h3>
<table>
<tr><th>状态</th><th>涨停家数（60 日均）</th><th>最高板</th><th>连板占比</th><th>两市成交额</th><th>打板 / 接力权重</th></tr>
{rows_regime}
</table>
<p>当前（2026-12-07）：60 日均涨停 <strong>84.9</strong> 家、60 日最高 <strong>10</strong> 板、60 日均成交 <strong>1.69 万亿</strong>，但当日涨停 <strong>62</strong> 家、最高 <strong>4</strong> 板、连板占比 <strong>19.0%</strong>、成交 <strong>1.585 万亿</strong>。按四档表，这是“防守 / 冰点边缘”：打板权重应降到 <strong>0—10%</strong>，把仓位让给主线龙头低吸和可转债 T+0，等最高板回到 7 板以上、连板占比回到 22% 以上再进攻。</p>
<div class="callout"><strong>如果只做一件事：</strong>把“最高板”和“连板占比”做成总仓位的硬开关。最高板 ≤4 或连板占比 &lt;20% 时，打板策略降为 0；最高板 ≥7 且连板占比 ≥22% 时，才允许把打板权重提到 40—50%。高收益的来源不是“每天满仓”，而是“在进攻档集中打，在防守档忍住手”。</div>
<h3>对“高收益”的三个现实约束</h3>
<ul>
<li><strong>首板撒网不再是高收益策略。</strong>2026 首板次日 +1.40%，扣掉滑点、手续费、封板买不进的偏差，接近零；1 进 2 只有 17.4%，靠概率覆盖成本需要极大的样本量。</li>
<li><strong>高位板仍有溢价，但容量小。</strong>3 板+ 次日 +2.99%，但 2026 每月只有 32—158 段样本；单票容量有限，重仓会改变股性，不能把回测收益直接放大。</li>
<li><strong>可转债 T+0 是“日内弹性”，不是“无风险套利”。</strong>它能解决 T+1 无法纠错的问题，但溢价率、流动性、正股联动缺一不可；双高转债的回撤不比股票小。</li>
</ul>

<h2><em>09</em>数据口径与局限</h2>
<ul>
<li>本地全 A 面板：<strong>1,923 × 5,224</strong>，2019-01-02 至 2026-12-07；收盘价、成交额、成交量。涨停识别为“日收益 ≥ 阈值”：主板 9.8%、创业板 / 科创板 19.6%（2020-08-24 前创业板按 9.8%）、ST 4.8%；剔除上市不足 60 日的新股。</li>
<li>没有最高价 / 最低价 / 封单数据，<strong>无法识别炸板、开板、封单强度</strong>；涨停家数与真实盘口会有差异（例如 12-07 本地口径 62 家、新闻口径 53 家，差异来自 ST / 新股 / 北交所与阈值）。</li>
<li>接力收益是“涨停收盘价买入、次日收盘卖出”的理论值；实际封板买不进、开板滑点、T+1 不能当日卖出，<strong>真实收益会低于回测</strong>。</li>
<li>龙虎榜没有本地原始数据；2025 胜率、2026 席位成交额来自证券时报、财联社、证券日报、中国经济网等公开报道，口径有差异（营业部 / 活跃席位 / 含机构），文中已尽量标注。</li>
<li>席位与游资的对应是市场俗称 / 媒体估算，存在迁移、马甲、同名营业部；余哥、小鳄鱼、作手新一等存在多种说法，不能当官方认定。</li>
<li>2026 年数据截至 12-07，共 224 个交易日，<strong>不是完整年度</strong>；所有“2026 年”表述均指“截至 12-07 的年内数据”。</li>
</ul>

<h2><em>10</em>附录：2026 妖股榜（非 ST，按最高板）</h2>
<table>
<tr><th>股票</th><th>年内最高板</th><th>涨停次数</th><th>年内涨跌幅</th></tr>
{rows_spot}
</table>
<p class="small">ST 妖股另算：*ST 准油 9 板 / 年内 −37.4%，*ST 宝馨 8 板 / −62.0%，*ST 闻泰 7 板 / −73.8%，*ST 高科 7 板 / −44.7%。它们证明“板数”和“收益”可以完全相反。</p>

<h2><em>11</em>资料来源</h2>
<p class="small">本地数据：掘金全 A 日线面板（2019-01-02—2026-12-07）、<code>universe.csv</code>、<code>ladder.csv</code>；统计脚本 <code>hotmoney_stats.py</code>、<code>hotmoney_extra2.py</code>。<br>
公开资料（按文中出现顺序）：</p>
<ul class="small">
<li>证券时报《龙虎榜数据大透视 四大趋势诠释市场新格局》（2025 百强胜率、陈小群 / 章盟主 / 炒股养家 / 孙煜 / 赵强）：<a href="https://stcn.com/article/detail/3573486.html">stcn.com/article/detail/3573486.html</a></li>
<li>证券时报《游资“存在感”降低背后：量化主导了市场“微观定价权”？》（126 家百亿私募 / 62 家量化、游资上榜 72/58/57、连板 &gt;5 仅 15 只）：<a href="https://stcn.com/article/detail/3693958.html">stcn.com/article/detail/3693958.html</a></li>
<li>央广网《陈小群“退网”、流沙河“投降”……A股市场深刻变化，打板策略迭代与重构》：<a href="http://finance.cnr.cn/cjtt/yw/20260413/t20260413_527583268.shtml">finance.cnr.cn</a></li>
<li>中国基金报《市场生态深刻变化 A股打板策略经历迭代与重构》：<a href="https://www.chnfund.com/upload/epaper/2026-04-13/A0420260413C.pdf">chnfund.com</a></li>
<li>财联社《不再是游资榜，上半年营业部龙虎榜变阵》（2026 H1 百强 2.12 万亿、31,071 次、前十 55.08%、东财拉萨 11—13）：<a href="https://www.cls.cn/detail/2413479">cls.cn/detail/2413479</a></li>
<li>证券日报 / 中证网《上半年券商龙虎榜榜单亮点纷呈》（2026 H1 2.48 万亿、+75.65%、5,486 家 / 5.69 万次、百强 1.87 万亿 / 75.42%）：<a href="https://www.cs.com.cn/qs/2026/07/03/detail_2026070310022114.html">cs.com.cn</a></li>
<li>新浪财经《龙虎榜座次“大洗牌”！ “拉萨天团”退潮，外资崛起》（2026 H2 前五席位、东财拉萨最高第 8）：<a href="https://finance.sina.com.cn/wm/2026-10-14/doc-iniveqvq4407819.shtml">finance.sina.com.cn</a></li>
<li>腾讯新闻《游资向量化“投降”：一场降维打击下的生态重塑》（量化 30% 成交、流沙河澄清 13% 正收益）：<a href="http://news.qq.com/rain/a/20260325A064KY00">news.qq.com</a></li>
<li>新浪财经《一个时代落幕？顶级游资大佬向量化投降！》（量化私募 1.8 万亿、128 家百亿 / 62 家量化）：<a href="https://finance.sina.com.cn/stock/bxjj/2026-03-22/doc-inhrvxau2103157.shtml">finance.sina.com.cn</a></li>
<li>证券时报《牛散调仓曝光 章建平、葛卫东、刘鑫重仓股出炉》：<a href="https://stcn.com/article/kx-tag-detail.html?tag=I-Zts5atPVvL">stcn.com</a></li>
<li>格隆汇《牛散狂押AI上游：章建平重仓云南锗业，方文艳23亿卡位PCB》：<a href="https://m.gelonghui.com/p/7153629">m.gelonghui.com/p/7153629</a></li>
<li>经济参考报《投资人葛卫东长周期布局“硬科技”显成效》：<a href="http://www.jjckb.cn/20260608/f5b65479798746e0b7b5df0046469087/c.html">jjckb.cn</a></li>
<li>上海证券报《豪掷7亿元，葛卫东再出手》（中材定增 51.4 元）：<a href="http://www.cnstock.com/commonDetail/800226">cnstock.com</a></li>
<li>36 氪《超级牛散最新调仓曝光：章建平家族13亿押注科翔股份，葛卫东家族坚守科技》（中材跌到 30.06、浮亏 &gt;40%）：<a href="https://36kr.com/p/4082237664040071">36kr.com</a></li>
<li>东方财富研报《政策信号明确，市场聚焦跨年布局》（11 月日均 1.67 万亿、两融 2.1 万亿、融资保证金 100%→80%）：<a href="https://pdf.dfcfw.com/pdf/H3_AP202612071832439458_1.pdf">pdf.dfcfw.com</a></li>
<li>Wind / 同花顺指数行情（2026-12-07 上证 3600.62、深成 10,599.24、创业板 2301.07）：Wind 万得、同花顺。</li>
</ul>

<div class="footer">数据与计算：本机全 A 日线面板 · 5,224 只 · 1,923 个交易日 · 涨停 / 连板 / 接力统计脚本 · 公开资料交叉核对<br>
本报告为量化研究记录，不构成投资建议。历史规律会失效，尤其是当市场结构（量化占比、监管规则、涨跌停制度）发生变化时。席位与牛散对应关系为市场俗称，存在迁移与误判可能。</div>
</div>
"""

html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>游资与牛散：谁在定价，谁在退场（2026）</title>
<style>{CSS}</style></head>
<body>{body}</body></html>"""

path = os.path.join(ROOT, 'desk', '游资与牛散_2026-12-08.html')
open(path, 'w', encoding='utf-8').write(html)
print('written', path, len(html), 'bytes')
