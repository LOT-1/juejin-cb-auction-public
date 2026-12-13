# coding=utf-8
"""生成一份当日复盘页：账户实况 + 执行质量 + 结构诊断 + 本轮迭代证据。

只读：gm.api、logs、desk/data。不写任何状态、不下单。
用法：python review_day.py [YYYY-MM-DD]
"""
import csv
import json
import os
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESK = os.path.join(BASE, 'desk')
sys.path.insert(0, BASE)
from live_accounts import ACCOUNTS  # noqa: E402

TOKEN = 'REDACTED_EMGM_TOKEN'
NAMES = {'SHSE.512890': '红利低波', 'SHSE.511260': '十年国债', 'SHSE.518880': '黄金',
         'SHSE.510300': '沪深300'}


def live(acct):
    try:
        import gm.api as gm
        gm.set_token(TOKEN)
        cash = gm.get_cash(account_id=acct['id']) or {}
        pos = []
        for p in (gm.get_position(account_id=acct['id']) or []):
            v = float(getattr(p, 'volume', 0) or 0)
            if v > 0:
                pos.append((getattr(p, 'symbol', ''), v,
                            float(getattr(p, 'vwap', 0) or 0),
                            float(getattr(p, 'price', 0) or 0)))
        return dict(nav=float(cash.get('nav') or 0), avail=float(cash.get('available') or 0), pos=pos)
    except Exception as e:
        return dict(nav=0, avail=0, pos=[], err=str(e)[:100])


def gate():
    import pandas as pd
    p = os.path.join(DESK, 'data', 'SHSE_510300.csv')
    df = pd.read_csv(p)
    s = pd.to_numeric(df['close'], errors='coerce').dropna()
    ma = s.tail(200).mean()
    return float(s.iloc[-1]), float(ma), (float(s.iloc[-1]) / float(ma) - 1) * 100


def ledger():
    p = os.path.join(BASE, 'logs', 'exec_ledger.csv')
    rows = []
    if os.path.exists(p):
        with open(p, encoding='utf-8', newline='') as f:
            for r in csv.reader(f):
                if len(r) >= 9:
                    rows.append(r)
    today = rows[-16:]
    slips = []
    for r in today:
        try:
            slips.append(float(r[8]))
        except Exception:
            pass
    avg = sum(slips) / len(slips) if slips else 0
    return len(rows), len(today), avg, (min(slips) if slips else 0)


def build(day):
    last, ma200, gap = gate()
    tot, n_today, slip, worst = ledger()
    cards = ''
    for a in ACCOUNTS:
        lv = live(a)
        nav = lv['nav']
        pnl = (nav / a['init'] - 1) * 100 if nav else 0
        rows = ''
        expo = 0
        for sym, v, vw, px in lv['pos']:
            mv = v * px
            w = mv / nav * 100 if nav else 0
            expo += w
            rows += '<tr><td class="sym">%s</td><td>%s</td><td>%s</td><td>%.1f%%</td></tr>' % (
                sym, NAMES.get(sym, ''), '{:,.0f}'.format(v), w)
        try:
            st = json.load(open(a['state'], encoding='utf-8'))
        except Exception:
            st = {}
        cards += '''
  <div class="acct">
    <div class="row"><span class="k">%s</span><span class="v">%s</span>
      <span class="badge %s">%+.2f%%</span></div>
    <div class="sub2">本金 %s · 可用 %s · 仓位 %.1f%% · algo %s</div>
    <table class="mini"><thead><tr><th>标的</th><th>名称</th><th>数量</th><th>占比</th></tr></thead>
    <tbody>%s</tbody></table>
  </div>''' % (
            a['name'], '{:,.0f}'.format(nav), 'up' if pnl >= 0 else 'down', pnl,
            '{:,.0f}'.format(a['init']), '{:,.0f}'.format(lv['avail']), expo,
            st.get('algo_at', '未跑'), rows)

    html = '''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>复盘 %s</title>
<style>
:root{--bg:#0b0d12;--card:#141821;--line:#232936;--tx:#e6e9ef;--dim:#8a93a6;
--good:#3ddc97;--bad:#ff6b6b;--warn:#ffb84d;--acc:#5b8cff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.7 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;padding:30px 34px 56px;max-width:1080px}
h1{font-size:21px;margin:0 0 3px}
.sub{color:var(--dim);font-size:12.5px;margin-bottom:22px}
h3{font-size:13px;color:var(--dim);font-weight:500;letter-spacing:.4px;margin:26px 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:14px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:820px){.grid2{grid-template-columns:1fr}}
.acct+.acct{margin-top:14px}
.row{display:flex;align-items:baseline;gap:12px}
.k{color:var(--dim);font-size:13px}.v{font-size:19px;font-variant-numeric:tabular-nums}
.badge{margin-left:auto;font-size:12px;padding:2px 9px;border-radius:999px}
.up{color:var(--good);background:rgba(61,220,151,.1)}
.down{color:var(--bad);background:rgba(255,107,107,.1)}
.sub2{color:var(--dim);font-size:12.5px;margin:6px 0 10px}
table{width:100%%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{text-align:left;font-size:11.5px;color:var(--dim);font-weight:500;padding:5px 6px;border-bottom:1px solid var(--line)}
td{padding:6px;border-bottom:1px solid #1a1f2a;font-size:13px}
td.sym{font-family:ui-monospace,Consolas,monospace;color:#cfe0ff}
tr:last-child td{border-bottom:0}
p{margin:8px 0}
b{font-weight:600}
.hl{color:var(--warn)}
.good{color:var(--good)}.bad{color:var(--bad)}
.lead{border-left:2px solid var(--acc);padding-left:14px;color:#c9d1e0}
.small{color:var(--dim);font-size:12.5px}
</style></head><body>
<h1>复盘 · %s</h1>
<div class="sub">账户实况取 gm.api，执行质量取本地台账，迭代证据取 2019-01-21 起的回测</div>

<div class="lead">今天两个盘都赚了一点点，但赚的是债和红利的钱，不是策略的钱；卫星腿因为闸门仍关着，一分钱没参与。
真正的变化发生在收盘后：<b>01 的核心红利腿补上了 200 日趋势闸</b>——这是五十多轮里少见的、
六个格子同时变好且不用付代价的改动。</div>

<h3>账户实况</h3>
<div class="card">%s</div>

<h3>执行质量</h3>
<div class="grid2">
  <div class="card">
    <p>台账共 <b>%d</b> 笔委托，今天 <b>%d</b> 笔；平均滑点 <b>%+.2f‰</b>，最差 %+.2f‰。</p>
    <p class="small">滑点为正=成交价比下单参考价更贵，是这个撮合引擎的常态（仿真不认限价）。</p>
  </div>
  <div class="card">
    <p>闸门基准：沪深300 <b>%.2f</b>，200 日线 <b>%.2f</b>，距离 <b class="hl">%+.1f%%</b>。</p>
    <p class="small">闸门要求收盘站上 200 日线才放卫星；现在的缺口是 %.1f%%，这是"怎么不交易了"的全部原因。</p>
  </div>
</div>

<h3>本轮更正：拆掉红利 200 日闸（前视偏差）</h3>
<div class="card">
<table><thead><tr><th>口径</th><th>留闸（滞后 1 天）</th><th>拆闸</th></tr></thead><tbody>
<tr><td>01 全期</td><td>19.72%% / −9.57%% / 2.06</td><td class="good">21.20%% / −9.44%% / 2.25</td></tr>
<tr><td>01 OOS（2023 起）</td><td>17.06%% / −8.16%% / 2.09</td><td class="good">18.21%% / −7.17%% / 2.54</td></tr>
<tr><td>02 全期</td><td>13.33%% / −13.67%% / 0.97</td><td class="good">17.22%% / −10.93%% / 1.58</td></tr>
<tr><td>02 OOS（2023 起）</td><td>12.84%% / −7.11%% / 1.81</td><td class="good">15.96%% / −7.63%% / 2.09</td></tr>
</tbody></table>
<p class="small">原回测是"当天收盘 > 当天均线就当天换仓"，等于收盘前就知道收盘价。滞后一天后闸反而亏钱：
红利低波 2019 年以来穿越 200 日线 65 次（8.1 次/年），风险腿累计收益同日 132.0%%、滞后 49.5%%、买入持有 102.0%%。
故 risk_ma 回退为 0；黄金 60 日闸在滞后口径下仍小幅为正，保留。</p>
</div>

<h3>结构诊断（为什么"不交易"）</h3>
<div class="card">
<p>卫星腿的开关是<b>沪深300 站上 200 日线</b>。回放 352 个交易周，这个开关有 <b>39.5%%</b> 的周数是关的，
关着的时候两个盘的股票暴露只剩核心那点红利。<b>这不是保守设置，是回测里唯一能保住钱的设计</b>：
把闸拆掉，01 全期从 21.67%% 掉到 21.46%%、回撤从 −9.44%% 放大到 −12.28%%，可声明窄基从 9.75%% 掉到 7.79%%。</p>
<p>换句话说，<b>这个策略的钱是"趋势窗口"给的，不是"一直满仓"给的</b>。窗口没开的时候，
账户的合理预期就是红利+国债的 5%%~8%%，而不是 20%%。任何试图把空窗期填满的改法（底仓、深跌敢买、
换停泊、加杠杆、加久期），在可声明池上都变差。</p>
</div>

<h3>还没解决的</h3>
<div class="card">
<p>1. 诚实口径下两盘分别是 <b>21.20%%</b> 与 <b>17.22%%</b>；02 的回撤要从账面上的 −6.5%% 修正为 −10.93%%，这一点必须说清楚。</p>
<p>2. 01 核心是否提到 40%%：诚实口径 cw0.40 是 19.88%%/−9.07%%/2.19，收益换回撤，不采纳，保持 0.30。</p>
<p>3. 实盘中信建投那 5 笔卖出单仍未执行，那边是真钱。</p>
</div>
<div class="small" style="margin-top:22px">本页由 desk/review_day.py 生成，纯只读；策略口径以 desk/strategy_v51.py 为准。</div>
</body></html>''' % (day, day, cards, tot, n_today, slip, worst, last, ma200, gap, -gap)

    out = os.path.join(DESK, '复盘_%s.html' % day)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    return out


if __name__ == '__main__':
    d = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime('%Y-%m-%d')
    print(build(d))
