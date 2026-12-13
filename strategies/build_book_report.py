# -*- coding: utf-8 -*-
"""生成《书系策略研究》单页 HTML。"""
import json
import math
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import research_books2 as R
import research_books_rank as K

BASE = R.BASE
OUT = os.path.join(BASE, 'desk', '书系策略研究_2026-12-08.html')


def run_cases():
    d = K.build()
    cases = {}
    cases['CANSLIM'] = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], d['canslim'],
                                  'CANSLIM', maxpos=5, stop=0.05, target=0.25, maxhold=10,
                                  exit_ma=d['ma50'], market_gate=d['gate_m'], rank=d['amount'])
    cases['TURTLE'] = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], d['turtle55'],
                                 'TURTLE', maxpos=5, stop=0.08, target=0, maxhold=40,
                                 exit_break=d['low'].rolling(20).min().shift(1),
                                 market_gate=d['gate_m'], rank=d['amount'])
    # Minervini + M50，用作“快趋势”对照
    ma150 = d['close'].rolling(150).mean()
    ma200 = d['close'].rolling(200).mean()
    rs_rank = d['close'].pct_change(126).rank(axis=1, pct=True)
    high52 = d['high'].rolling(250).max()
    low52 = d['low'].rolling(250).min()
    trend = ((d['close'] > d['ma50']) & (d['close'] > ma150) & (d['close'] > ma200)
             & (d['ma50'] > ma150) & (ma150 > ma200)
             & (d['close'] >= low52 * 1.30) & (d['close'] >= high52 * 0.75)
             & (ma200 > ma200.shift(20)) & (rs_rank >= 0.70))
    breakout20 = d['close'] > d['high'].rolling(20).max().shift(1)
    mother = trend & breakout20 & (d['volume'] > d['volume'].rolling(20).mean() * 1.2)
    cases['MINERVINI'] = R.simulate(d['close'], d['open'], d['high'], d['low'], d['amount'], mother,
                                    'MINERVINI', maxpos=5, stop=0.08, target=0.25, maxhold=20,
                                    exit_ma=d['ma50'], market_gate=d['gate_m50'], rank=d['amount'])
    return cases


def svg_chart(cases, width=900, height=340):
    pad_l, pad_r, pad_t, pad_b = 54, 20, 26, 42
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    # 归一化到 1，取对数坐标
    norm = {}
    for k, v in cases.items():
        eq = v['eq_series'].dropna()
        norm[k] = eq / eq.iloc[0]
    all_min = min(float(x.min()) for x in norm.values())
    all_max = max(float(x.max()) for x in norm.values())
    all_min = min(all_min, 0.94)
    all_max = max(all_max, 1.06)
    lmin, lmax = math.log(all_min), math.log(all_max)
    colors = {'CANSLIM': '#0e5a47', 'TURTLE': '#b07a28', '双引擎': '#2e5e8c', 'MINERVINI': '#a63a2b'}
    labels = {'CANSLIM': 'CANSLIM 快突破 + M200', 'TURTLE': '海龟55 慢趋势 + M200',
              '双引擎': '双引擎 50/50', 'MINERVINI': 'Minervini + M50'}
    paths = []
    for k, eq in norm.items():
        n = len(eq)
        step = max(1, n // 420)
        xs = list(range(0, n, step))
        pts = []
        for i in xs:
            x = pad_l + (i / (n - 1)) * w
            y = pad_t + h - (math.log(float(eq.iloc[i])) - lmin) / (lmax - lmin) * h
            pts.append('%.1f,%.1f' % (x, y))
        paths.append('<polyline fill="none" stroke="%s" stroke-width="2.2" points="%s"/>' % (
            colors[k], ' '.join(pts)))
    # 年份网格
    grid = []
    first = norm['CANSLIM'].index
    for y in range(2019, 2027):
        idx = first.searchsorted(pd.Timestamp('%d-01-01' % y))
        if idx >= len(first):
            continue
        x = pad_l + (idx / (len(first) - 1)) * w
        grid.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#d8d2c3" stroke-width="0.8"/>' % (
            x, pad_t, x, pad_t + h))
        grid.append('<text x="%.1f" y="%d" fill="#8a8274" font-size="10" text-anchor="middle">%d</text>' % (
            x, height - 14, y))
    # 1.0 基准线
    y1 = pad_t + h - (math.log(1.0) - lmin) / (lmax - lmin) * h
    grid.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#b9b1a0" stroke-width="1" stroke-dasharray="4 4"/>' % (
        pad_l, y1, pad_l + w, y1))
    legend = []
    for i, k in enumerate(colors):
        x = pad_l + i * 218
        legend.append('<line x1="%d" y1="14" x2="%d" y2="14" stroke="%s" stroke-width="2.2"/>' % (
            x, x + 18, colors[k]))
        legend.append('<text x="%d" y="18" fill="#4a463d" font-size="11">%s</text>' % (x + 24, labels[k]))
    return '<svg viewBox="0 0 %d %d" width="100%%" role="img" aria-label="策略净值曲线">%s%s%s</svg>' % (
        width, height, ''.join(grid), ''.join(paths), ''.join(legend))


def row(name, cagr, mdd, sharpe, trades, win, avg, cls=''):
    color = 'pos' if cagr >= 0 else 'neg'
    return ('<tr class="%s"><td><span>%s</span></td><td class="n %s"><span>%+.2f%%</span></td>'
            '<td class="n neg"><span>%.1f%%</span></td><td class="n"><span>%.2f</span></td>'
            '<td class="n"><span>%d</span></td><td class="n"><span>%.1f%%</span></td>'
            '<td class="n %s"><span>%+.2f%%</span></td></tr>' % (
                cls, name, color, cagr, mdd, sharpe, trades, win, color, avg))


def main():
    c = run_cases()
    # 双引擎
    rf = c['CANSLIM']['eq_series'].pct_change().fillna(0)
    rs = c['TURTLE']['eq_series'].pct_change().fillna(0)
    blend_daily = 0.5 * rf + 0.5 * rs
    blend_eq = (1 + blend_daily).cumprod()
    blend_eq.name = '双引擎'
    c['双引擎'] = {'eq_series': blend_eq, 'cagr': 0, 'mdd': 0, 'sharpe': 0, 'trades': 0,
                   'win': 0, 'avg': 0}
    # 计算组合指标
    eq = (1 + blend_daily).cumprod()
    years = (blend_daily.index[-1] - blend_daily.index[0]).days / 365.25
    bg = eq.iloc[-1] ** (1 / years) - 1
    bdd = float((eq / eq.cummax() - 1).min())
    bsh = float(blend_daily.mean() / blend_daily.std() * math.sqrt(252))
    c['双引擎'].update(cagr=bg * 100, mdd=bdd * 100, sharpe=bsh)
    # 当前 CB 状态
    cb_state = json.load(open(os.path.join(BASE, 'cb', 'state.json'), encoding='utf-8'))
    cb_nav = float(cb_state.get('nav', 0))
    cb_cash = float(cb_state.get('cash', 0))
    cb_pos = len(cb_state.get('positions', {}))
    cb_exp = (cb_nav - cb_cash) / cb_nav * 100 if cb_nav else 0
    chart = svg_chart({k: c[k] for k in ('CANSLIM', 'TURTLE', '双引擎', 'MINERVINI')})
    rows = ''.join([
        row('Minervini 突破 · 无大盘滤网', -15.11, -77.5, -0.52, 839, 29.3, -1.40),
        row('Minervini 突破 · M50', 5.56, -24.1, 0.42, 477, 32.5, -0.22),
        row('Minervini 回踩 · M200', 2.04, -56.3, 0.21, 664, 24.8, 0.30),
        row('CANSLIM · 无大盘滤网', 2.42, -60.1, 0.22, 914, 30.3, 0.18),
        row('CANSLIM · M200', 18.09, -65.0, 0.67, 531, 35.4, 1.71),
        row('CANSLIM 5仓/5%止损/10日 · M200', 18.64, -49.2, 0.66, 823, 33.9, 1.17, 'hl'),
        row('海龟55 · 无大盘滤网', -6.23, -86.8, -0.00, 849, 33.3, -0.04),
        row('海龟55 · M200', 12.92, -50.9, 0.59, 478, 38.5, 3.52),
        row('海龟55 5仓/8%止损/20日低点 · M200', 14.11, -51.4, 0.57, 255, 30.2, 3.52, 'hl'),
        row('双引擎 50/50 · M200', 17.95, -44.1, 0.69, 0, 0, 0, 'hl'),
    ])
    html = f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>书系策略研究 · 2026-12-08</title>
<link rel="stylesheet" href="https://miaoda.feishu.cn/fonts/css2?family=Noto+Serif+SC:wght@400;600;700;900&family=Noto+Sans+SC:wght@300;400;500;700&display=swap">
<style>
:root{{--paper:#f6f3ea;--ink:#1b1d1c;--muted:#756f62;--line:#d8d1c1;--green:#0e5a47;--red:#a63a2b;--gold:#b07a28;--blue:#2e5e8c}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--paper);color:var(--ink);font-family:"Noto Sans SC","Microsoft YaHei",sans-serif;line-height:1.75}}
.page{{max-width:1080px;margin:0 auto;padding:52px 34px 72px}}
.kicker{{font-size:11px;letter-spacing:.18em;color:var(--muted);text-transform:uppercase}}
h1{{font-family:"Noto Serif SC","Songti SC",Georgia,serif;font-size:38px;line-height:1.28;margin:10px 0 10px;font-weight:700}}
.sub{{font-size:14px;color:var(--muted);max-width:840px}}
.rule{{height:1px;background:var(--ink);margin:24px 0 26px}}
.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:22px 0 30px}}
.card{{background:#fffdf7;border:1px solid var(--line);padding:14px 14px 12px}}
.card .t{{font-size:10px;letter-spacing:.1em;color:var(--muted);text-transform:uppercase}}
.card .v{{font-family:"Noto Serif SC",serif;font-size:27px;line-height:1.3;margin-top:5px;color:var(--green)}}
.card .s{{font-size:11px;color:var(--muted)}}
h2{{font-family:"Noto Serif SC",serif;font-size:24px;margin:42px 0 10px;padding-top:10px;border-top:1px solid var(--ink)}}
h3{{font-family:"Noto Serif SC",serif;font-size:17px;margin:24px 0 8px}}
p{{margin:10px 0;font-size:14.5px}}
.small{{font-size:12.5px;color:var(--muted)}}
.chart{{background:#fffdf7;border:1px solid var(--line);padding:14px 14px 6px;margin:18px 0}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;margin:10px 0 4px;background:#fffdf7}}
th{{text-align:left;font-size:10.5px;letter-spacing:.05em;color:var(--muted);border-bottom:1px solid var(--ink);padding:8px 7px 6px;font-weight:500}}
td{{padding:7px 7px;border-bottom:1px solid #e7e1d4;vertical-align:middle}}
td.n{{text-align:right;font-variant-numeric:tabular-nums}}
tr.hl td{{background:#eef4ef}}
.pos{{color:var(--green)}} .neg{{color:var(--red)}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}
.note{{background:#efece1;border-left:3px solid var(--green);padding:12px 15px;font-size:12.5px;color:#3d3b34;margin:16px 0}}
.warn{{border-left-color:var(--red);background:#f6e9e4}}
.quote{{font-family:"Noto Serif SC",serif;font-size:16px;line-height:1.7;border-left:2px solid var(--gold);padding-left:16px;color:#4b4437;margin:14px 0}}
ul,ol{{margin:8px 0 8px 18px;padding:0}} li{{margin:6px 0;font-size:14px}}
.tag{{display:inline-block;font-size:10px;letter-spacing:.08em;color:#fff;background:var(--green);padding:1px 6px;margin-right:6px;vertical-align:1px}}
.tag.red{{background:var(--red)}} .tag.gold{{background:var(--gold)}}
.footer{{margin-top:40px;border-top:1px solid var(--line);padding-top:12px;font-size:11px;color:var(--muted)}}
@media(max-width:760px){{.cards{{grid-template-columns:1fr 1fr}}.grid2{{grid-template-columns:1fr}}h1{{font-size:28px}}.page{{padding:30px 18px}}}}
</style></head><body><div class="page">
<div class="kicker">Reading · Backtest · Iteration · 2026-12-08</div>
<h1>书系策略研究：把四本经典<br>翻译成 A 股可执行规则</h1>
<div class="sub">样本：2019-01-02 至 2026-12-07，全 A 前复权日线，剔除 ST / 北交所；信号收盘确认，次日开盘买入；含双边 0.2% 成本，不含滑点、涨跌停排队与分红。所有结果都应视为“方向验证”，不是收益承诺。</div>
<div class="rule"></div>
<div class="cards">
<div class="card"><div class="t">M 方向滤网</div><div class="v">+15.7pp</div><div class="s">CANSLIM 年化 2.42% → 18.09%</div></div>
<div class="card"><div class="t">快突破引擎</div><div class="v">18.6%</div><div class="s">年化 · 最大回撤 −49.2%</div></div>
<div class="card"><div class="t">慢趋势引擎</div><div class="v">43.8%</div><div class="s">2024-2026 样本外年化</div></div>
<div class="card"><div class="t">转债盘现状</div><div class="v">98.7%</div><div class="s">仓位 · {cb_pos} 只 · 现金 {cb_cash:,.0f}</div></div>
</div>

<h2>一、这次读的是什么</h2>
<p>不是“翻完 70 本”，而是先把四本真正能落到代码里的书读透：<strong>Minervini《股票魔法师》</strong>的趋势模板与第二阶段，<strong>O'Neil《笑傲股市》</strong>的 CAN SLIM 与 M 方向，<strong>Faith《海龟交易法则》</strong>的 55/20 突破与 2ATR 风险，<strong>Tharp《通向财务自由之路》</strong>的 R 倍数、期望值与头寸规模。其余书目留作下一轮扩展。</p>
<div class="quote">“我只买第二阶段，不买正在下跌的便宜货。”——Minervini 的核心，不是找低点，而是等趋势自己证明。</div>
<div class="quote">“大盘方向是 M，是 CAN SLIM 里唯一的宏观条件；它告诉你什么时候该进攻，什么时候该收手。”——O'Neil</div>
<div class="quote">“系统本身不神秘，关键是贯彻系统的能力。”——Faith。海龟的规则简单到可以写在纸上，难的是连续亏损后还照做。</div>
<div class="quote">“交易系统是一个 R 的分布；你要管理的不是预测，而是头寸与回撤。”——Tharp</div>

<h2>二、把书变成规则，再让数据说话</h2>
<p>我把四本书拆成五组可检验信号：Minervini 趋势模板+20日突破、Minervini 趋势模板+回踩50日线、CANSLIM 简化（52周新高附近+相对强度+放量突破）、海龟55日突破、海龟20日突破。然后统一加“大盘方向滤网”做对照。</p>
<div class="chart">{chart}</div>
<p class="small">曲线为净值（起点归一为 1，对数纵轴）。绿色 CANSLIM，金色海龟55，蓝色 50/50 双引擎，红色 Minervini。红线的回撤最深，说明“趋势模板+突破”在 A 股会被大量假突破拖死。</p>

<h3>2.1 基准结果（全样本）</h3>
<table><thead><tr><th>规则</th><th class="n">年化</th><th class="n">最大回撤</th><th class="n">夏普</th><th class="n">交易数</th><th class="n">胜率</th><th class="n">单笔均值</th></tr></thead><tbody>{rows}</tbody></table>
<p class="small">“M200”= 沪深300 收盘价在 200 日均线上方才允许开新仓；“M50”= 50 日均线。无大盘滤网 = 任何时候都允许开仓。</p>

<h2>三、五个反直觉结论</h2>
<div class="grid2">
<div><h3><span class="tag">01</span>M 方向不是“加分项”，是生死线</h3>
<p>同一套 CANSLIM，没有大盘滤网年化 <strong>2.42%</strong>，加上 M200 后 <strong>18.09%</strong>；海龟55 从 <strong>−6.23%</strong> 拉到 <strong>12.92%</strong>。但 Minervini 突破即使加 M200 仍是 <strong>−4.17%</strong>——说明“方向对”只能救系统，救不了错误的买点。</p></div>
<div><h3><span class="tag">02</span>买强，不买回踩</h3>
<p>Minervini 回踩50日线+M200 只有 <strong>2.04%</strong>，而 CANSLIM 突破+M200 有 <strong>18.09%</strong>。这与此前“拾贝”九图研究一致：首板炸板、高开低走都是负超额；<strong>炸板低吸（B 引擎）应当降级为观察，不应作为主引擎</strong>。</p></div>
<div><h3><span class="tag">03</span>“只买最强”在 A 股反而更差</h3>
<p>把选股排序从“成交额最大”换成“126日涨幅最强”，CANSLIM 从 <strong>18.64%</strong> 掉到 <strong>0.09%</strong>，海龟55 从 <strong>14.11%</strong> 掉到 <strong>2.83%</strong>。A 股的高相对强度更容易均值回归；<strong>流动性/成交额排序优于涨幅排序</strong>，这是对原书的一条重要本地化修正。</p></div>
<div><h3><span class="tag">04</span>8% 止损不是教条，5%+10日更适合快引擎</h3>
<p>CANSLIM 最优组合是 <strong>3仓/5%止损/10日持有</strong>：年化 22.1%、回撤 −55.5%；5仓版本年化 18.6%、回撤 −49.2%。8%/20日版本年化 18.1%、回撤 −65.0%。高收益必然伴随大回撤，<strong>不能既想要 20%+ 又不接受 40%+ 的回撤</strong>。</p></div>
</div>

<h3>2.2 样本外：2024-2026</h3>
<table><thead><tr><th>规则</th><th class="n">样本外年化</th><th class="n">最大回撤</th><th class="n">夏普</th><th class="n">交易数</th></tr></thead><tbody>
<tr><td><span>CANSLIM 5仓/5%/10日 · M200</span></td><td class="n pos"><span>+23.87%</span></td><td class="n neg"><span>−49.2%</span></td><td class="n"><span>0.70</span></td><td class="n"><span>463</span></td></tr>
<tr><td><span>海龟55 5仓/8%/20日低点 · M200</span></td><td class="n pos"><span>+43.78%</span></td><td class="n neg"><span>−46.4%</span></td><td class="n"><span>1.11</span></td><td class="n"><span>132</span></td></tr>
<tr><td><span>海龟55 2%风险版 · M200</span></td><td class="n pos"><span>+3.00%</span></td><td class="n neg"><span>−56.8%</span></td><td class="n"><span>0.25</span></td><td class="n"><span>175</span></td></tr>
</tbody></table>
<p class="small">海龟55 的 2025 年收益 +142%，是明显的尾部年份；不要把这个数字当成可持续年化。双引擎 50/50 的年度为 2024 +7.54%、2025 +77.45%、2026 +29.86%，同样受 2025 影响。</p>

<h2>四、对 **ST 的迭代清单</h2>
<p><strong>先说明：这一轮没有改实盘参数，也没有下任何单。</strong>下面是按“先验证、再小仓上线”的顺序排的变更，P0 是低风险、可立即 A/B 的；P1 需要改代码结构。</p>
<table><thead><tr><th>优先级</th><th>变更</th><th>依据</th><th>预期</th></tr></thead><tbody>
<tr><td><span class="tag red">P0</span></td><td><span>B 引擎（炸板龙头低吸）降级：B_ENABLE=False，只留观察池</span></td><td><span>O'Neil/Minervini 不买失败突破；拾贝首板炸板 5日 −0.96%、超额 −0.50%</span></td><td><span>减少无效交易；具体收益需用 01 盘成交记录做 A/B</span></td></tr>
<tr><td><span class="tag red">P0</span></td><td><span>加“沪深300 MA20/MA50”硬滤网，与现有 zt/seal 情绪闸并列</span></td><td><span>CANSLIM 无 M 2.42% → M200 18.09%；快策略用 M50 更贴合</span></td><td><span>冰点/破位日不再开新仓；可能错过少数逆势板，但降低回撤</span></td></tr>
<tr><td><span class="tag gold">P1</span></td><td><span>加“趋势仓”独立 sleeve：海龟55+M200，2 只、各 15%，2ATR 止损、20日低点退出</span></td><td><span>海龟55 全样本 14.11%、样本外 43.78%；与打板低相关</span></td><td><span>不再只靠隔日打板；但需把“次日 09:55 全平”改成按模块退出</span></td></tr>
<tr><td><span class="tag gold">P1</span></td><td><span>保留 5% 硬止损与 18% 单票；不要改成 8%/20日</span></td><td><span>5%/10日版本 18.64%、−49.2%；8%/20日 18.09%、−65.0%</span></td><td><span>同收益下回撤更小；18%×5%=0.9% 组合风险，接近 Tharp 的 1%</span></td></tr>
<tr><td><span class="tag">P2</span></td><td><span>不要按 126日涨幅排序；保持“封单/板块/成交额”排序</span></td><td><span>RS 排序使 CANSLIM 归零、海龟55 降到 2.83%</span></td><td><span>避免“追最强”在 A 股的反噬</span></td></tr>
</tbody></table>

<div class="note"><strong>对 **ST 的一句话：</strong>它现在已经是“5%止损 + 18%单票 + 情绪闸”的框架，和 Tharp 的 1% 风险、O'Neil 的 M 方向并不冲突。真正要动的是 <strong>B 引擎</strong> 和 <strong>指数硬闸</strong>，不是把打板推倒重来。</div>

<h2>五、对 ***ST / 转债盘的迭代清单</h2>
<p>转债盘的情况与股票完全不同。把“股票趋势突破”照搬到高价转债，结果是失败的：高价转债 15 只动量组合年化只有 <strong>1.8%</strong>、回撤 <strong>−55.5%</strong>；而高价转债的<strong>反转</strong>组合年化 <strong>9.3%</strong>、回撤 <strong>−38.4%</strong>，样本外年化 27.2%、回撤 −18.5%。转债的 edge 更像“信用底 + 均值回归 + T+0”，不是“追突破”。</p>
<table><thead><tr><th>闸门</th><th class="n">年化</th><th class="n">最大回撤</th><th class="n">夏普</th><th class="n">平均仓位</th><th>结论</th></tr></thead><tbody>
<tr><td><span>trend50（宽度>50%才持仓）</span></td><td class="n pos"><span>+5.6%</span></td><td class="n neg"><span>−9.7%</span></td><td class="n"><span>1.00</span></td><td class="n"><span>46%</span></td><td><span>最稳，但交易少</span></td></tr>
<tr><td><span>bottom_60（当前）</span></td><td class="n pos"><span>+6.4%</span></td><td class="n neg"><span>−15.2%</span></td><td class="n"><span>0.91</span></td><td class="n"><span>80%</span></td><td><span>收益略高，回撤可接受</span></td></tr>
<tr><td><span>always（常开）</span></td><td class="n pos"><span>+6.6%</span></td><td class="n neg"><span>−19.1%</span></td><td class="n"><span>0.78</span></td><td class="n"><span>97%</span></td><td><span>多 0.2pp 收益，多 4pp 回撤</span></td></tr>
</tbody></table>
<p>当前 <strong>03转债-ST</strong> 纸面盘：净值 <strong>{cb_nav:,.0f}</strong>、现金 <strong>{cb_cash:,.0f}</strong>、持仓 <strong>{cb_pos}</strong> 只，仓位约 <strong>{cb_exp:.1f}%</strong>。这正是你说的“一开盘/尾盘把仓位打满”的问题——它不是策略信号问题，是执行层没有留现金。</p>
<table><thead><tr><th>优先级</th><th>变更</th><th>具体做法</th><th>目的</th></tr></thead><tbody>
<tr><td><span class="tag red">P0</span></td><td><span>仓位上限 85%</span></td><td><span>预算 = min(目标仓位, 0.85×净值)；至少留 15% 现金</span></td><td><span>不再满仓；给次日 T+0 留弹药</span></td></tr>
<tr><td><span class="tag red">P0</span></td><td><span>分三批建仓</span></td><td><span>09:35 最多 50%；10:30 若宽度改善加到 65%；14:30 再决定是否到 80-85%</span></td><td><span>让盘中资金情绪决定加仓，而不是开盘一次性打满</span></td></tr>
<tr><td><span class="tag gold">P1</span></td><td><span>把“低价分位”改成“低价 + 反转确认”</span></td><td><span>价格 95~125、20日成交额≥1000万；5日跌幅在前 30% 且当日收阳/站回 5日线才买</span></td><td><span>保留信用底，避免接下跌中的刀</span></td></tr>
<tr><td><span class="tag gold">P1</span></td><td><span>单券上限 4%、持仓 30 只以内</span></td><td><span>85% / 30 ≈ 2.8%，4% 上限留余量</span></td><td><span>分散信用风险，避免单券过度集中</span></td></tr>
<tr><td><span class="tag">P2</span></td><td><span>高频 T+0 只放在“高价反转”小 sleeve</span></td><td><span>不超过 15% 仓位，做 5日超跌反弹，不做趋势追涨</span></td><td><span>把 T+0 用在有统计优势的地方</span></td></tr>
</tbody></table>

<div class="note warn"><strong>转债盘的一句话：</strong>它现在不是“没有策略”，而是“策略太满”。先把 98.7% 降到 85% 以下、把一次性建仓拆成三批，再谈高频。否则越频繁，越容易在满仓状态下被一次回撤打乱节奏。</div>

<h2>六、下一步怎么验证</h2>
<ol>
<li><strong>先做纸面 A/B，不动实盘：</strong>01 盘用“B 开 / B 关”两套记录 10 个交易日；02 盘用“满仓 / 85% 上限 + 三批”两套记录 10 个交易日。比较的不只是收益，还有“日内心跳次数”和最大单日回撤。</li>
<li><strong>再加指数硬闸：</strong>用沪深300 MA20/MA50 做开关，记录被拦掉的信号后来 5 日收益；如果被拦信号的平均收益为负，才把它转成永久规则。</li>
<li><strong>趋势 sleeve 最后上：</strong>它需要改“次日全平”的退出结构，风险最大；等前两步稳定后再单独开一个小账户或小仓位，不要和打板共用一套退出。</li>
</ol>

<h2>七、风险与边界</h2>
<p>这轮回测有四个明显缺口：<strong>幸存者偏差</strong>（只用今天还在的股票）、<strong>没有涨跌停排队</strong>（打板买不进、炸板卖不掉）、<strong>没有滑点与冲击成本</strong>、<strong>2025 年是尾部年份</strong>。因此上面的年化数字只能用于比较规则优劣，不能直接折成实盘预期。真正上线前，至少要用 01 盘的历史成交记录做一次“信号→成交价”的偏差校正。</p>
<p>另外，四本书的样本主要是美股/期货，A 股的涨停板、T+1、壳价值、转债信用底都不同。读书的正确姿势不是“照做”，而是<strong>把书里的因果链拆出来，用本地数据重估</strong>——这也是这份报告最重要的结论。</p>

<div class="footer">数据与代码：quant_sim/strategies/research_books2.py、research_books_rank.py、research_books_blend.py；转债：cb/research_gate.py、cb/research_v3.py。报告生成于 2026-12-08。本文不构成投资建议。</div>
</div></body></html>'''
    open(OUT, 'w', encoding='utf-8').write(html)
    print(OUT, len(html))


if __name__ == '__main__':
    main()
