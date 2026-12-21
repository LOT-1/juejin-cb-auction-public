# coding=utf-8
"""策略看板：把两个仿真盘的实时状态、执行质量、冻结口径、诚实期望值压成一页 HTML。

数据来源全部是本机可核验的：
  - gm.api 的 get_cash / get_position（终端在线才取，离线自动降级为"离线"）
  - logs/reb_state_*.json（当日 algo 是否跑过、漂移 gap、周标记）
  - logs/exec_ledger.csv（每笔委托的成交价 vs 下单参考价）
  - data/510300.csv（闸门距离）

用法：
  python health.py            # 生成 desk/策略看板.html
  python health.py --open     # 生成并打开
"""
import argparse
import ast
import csv
import html as _html
import json
import os
import sys
import time
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESK = os.path.join(BASE, 'desk')
sys.path.insert(0, BASE)
from live_accounts import ACCOUNTS  # noqa: E402

TOKEN = 'REDACTED_EMGM_TOKEN'

# 策略常量快照：来自 01 克隆机与 02 转债主引擎（v21.5 冻结口径）。
# 看板每次生成时用 AST 只读解析两个工程 main.py，实际值与这里不一致就标红；
# 以前这里还是旧 01 进攻盘的常量且从未真正比对，属于“假冻结”。
FROZEN = {
    'GAP_LO': -0.060,
    'GAP_HI': -0.002,
    'AUC_SOFT': -0.002,
    'RET1_FLOOR': -0.05,
    'ORDERS': 5,
    'MAX_EXPOSURE': 0.90,
    'MAX_W_SINGLE': 0.45,
    'AUC_LIM_PREM': 0.000,
    'RRST_ON': True,
    'RRST_GAMMA': 0.30,
    'RRST_LH': 40,
    'RRST_K': 3,
    'RRST_LAMBDA': 0.01,
    'DAILY_VERSION': 16,
    'STALE_QUOTE_SEC': 30,
    'GRID_ON': True,
    'MM_ON': False,
}
FROZEN_SINCE = '2026-12-19'
NEXT_REVIEW = '30 笔新样本后或 2027-01-31'

# v22.2：两账户均跑 02 v21.5 转债竞价主引擎（01 为克隆机）；用 99 日干净回测口径
EXPECT = [
    ('**ST', '转债竞价二号（克隆 02 v21.5，99日样本）', 70.67, -3.61, 0.55),
    ('***ST', '转债竞价 v21.5（99日样本）', 70.67, -3.61, 0.55),
]
SINCE = '2026-08-04（99 个干净样本日）'


STATE_MAP = {a['name']: a['state'] for a in ACCOUNTS}


def load_state(acct):
    path = STATE_MAP.get(acct['name'], acct['state'])
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def live(acct):
    """取净值/现金/持仓；终端离线返回 None。"""
    try:
        import gm.api as gm
        gm.set_token(TOKEN)
        cash = gm.get_cash(account_id=acct['id']) or {}
        pos = gm.get_position(account_id=acct['id']) or []
        rows = []
        for p in pos:
            vol = float(getattr(p, 'volume', 0) or 0)
            if vol <= 0:
                continue
            rows.append(dict(
                symbol=getattr(p, 'symbol', ''),
                volume=vol,
                vwap=float(getattr(p, 'vwap', 0) or 0),
                price=float(getattr(p, 'price', 0) or 0),
                avail=float(getattr(p, 'available', 0) or 0),
            ))
        return dict(nav=float(cash.get('nav') or 0),
                    avail=float(cash.get('available') or 0),
                    order_frozen=float(cash.get('order_frozen') or 0),
                    rows=rows)
    except Exception as e:
        return dict(error=str(e)[:120])


def gate_distance():
    """沪深300 收盘距 200 日线多少。"""
    path = os.path.join(DESK, 'data', 'SHSE_510300.csv')
    if not os.path.exists(path):
        return None
    import pandas as pd
    df = pd.read_csv(path)
    col = 'close' if 'close' in df.columns else df.columns[-1]
    s = pd.to_numeric(df[col], errors='coerce').dropna()
    if len(s) < 210:
        return None
    ma = s.tail(200).mean()
    last = float(s.iloc[-1])
    return dict(last=last, ma200=float(ma), gap=(last / ma - 1) * 100)


def ledger_stats():
    path = os.path.join(BASE, 'logs', 'exec_ledger.csv')
    if not os.path.exists(path):
        return dict(n=0, slips=[], fails=0)
    slips, fails, n = [], 0, 0
    with open(path, encoding='utf-8', newline='') as f:
        for row in csv.reader(f):
            if len(row) < 9:
                continue
            n += 1
            try:
                slip = float(row[8])
                slips.append(slip)
            except Exception:
                fails += 1
    return dict(n=n, slips=slips[-40:], fails=fails)


def fmt_pct(x, nd=2):
    return ('%+.' + str(nd) + 'f%%') % x


def _project_main(acct):
    path = acct.get('project') or ''
    if os.path.isdir(path):
        path = os.path.join(path, 'main.py')
    return path


def read_main_literals(acct, names):
    """只读解析工程 main.py 的顶层字面量赋值；不执行策略代码。"""
    path = _project_main(acct)
    with open(path, encoding='utf-8') as f:
        tree = ast.parse(f.read(), filename=path)
    vals = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in names:
                try:
                    vals[target.id] = ast.literal_eval(node.value)
                except Exception:
                    pass
    return vals, path


def frozen_status():
    """返回每个现役 cb2 账户的冻结参数核对结果。"""
    out = []
    for a in ACCOUNTS:
        if a.get('engine') != 'cb2':
            continue
        item = dict(name=a['name'], key=a['key'], tag=a.get('tag', '—'),
                    ok=False, detail='')
        try:
            vals, path = read_main_literals(a, set(FROZEN))
        except Exception as exc:
            item['detail'] = '读取失败：%s' % str(exc)[:100]
            out.append(item)
            continue
        diffs = []
        for k, want in FROZEN.items():
            got = vals.get(k)
            if isinstance(want, bool):
                ok = (got is want)
            elif isinstance(want, float):
                ok = isinstance(got, (int, float)) and abs(float(got) - want) < 1e-12
            else:
                ok = (got == want)
            if not ok:
                diffs.append('%s=%r（应%r）' % (k, got, want))
        item['ok'] = not diffs
        item['detail'] = ('一致（%d 项）' % len(FROZEN)) if not diffs else '；'.join(diffs[:4])
        out.append(item)
    return out


def _age_text(path):
    try:
        age = max(0.0, time.time() - os.path.getmtime(path))
    except Exception:
        return '<span class="dim">未生成</span>'
    if age < 90:
        txt = '%.0f秒前' % age
        cls = 'good'
    elif age < 600:
        txt = '%.0f分钟前' % (age / 60.0)
        cls = 'warn'
    else:
        txt = '%.1f小时前' % (age / 3600.0)
        cls = 'warn'
    return '<span class="%s">%s</span>' % (cls, txt)


def _selfcheck_html():
    rows = []
    for a in ACCOUNTS:
        st = load_state(a)
        fb = a.get('fast_beat') or ''
        hb = a.get('heartbeat') or ''
        fb_name = _html.escape(os.path.basename(fb) or '—')
        age = _age_text(fb) if fb else '<span class="dim">未配置</span>'
        hb_age = _age_text(hb) if hb else '<span class="dim">未配置</span>'
        date = _html.escape(str(st.get('date') or '—'))
        flags = []
        flags.append('algo✓' if st.get('algo') else 'algo—')
        flags.append('risk✓' if st.get('risk') else 'risk—')
        flag_txt = ' '.join(flags)
        rows.append((a, fb_name, age, os.path.basename(hb) or '—', hb_age, date, flag_txt))
    frozen = frozen_status()
    fmap = {x['name']: x for x in frozen}
    trs = ''
    for a, fb_name, age, hb_name, hb_age, date, flag_txt in rows:
        fr = fmap.get(a['name'], {})
        ok = fr.get('ok')
        fcls = 'good' if ok else 'bad'
        ftxt = _html.escape(fr.get('detail', '未核对'))
        trs += ('<tr><td>%s</td><td class="sym">%s</td><td class="%s">%s</td>'
                '<td>%s<span class="dim"> · %s<br>%s</span></td>'
                '<td>%s</td><td>%s · %s</td></tr>') % (
            _html.escape(a['name']), _html.escape(a.get('tag', '—')), fcls, ftxt,
            _html.escape(fb_name), age, _html.escape(hb_name), hb_age, date, flag_txt)
    all_ok = all(x.get('ok') for x in frozen) and len(frozen) == sum(
        1 for a in ACCOUNTS if a.get('engine') == 'cb2')
    badge = ('<span class="good">冻结参数全部一致</span>' if all_ok
             else '<span class="bad">冻结参数核对未通过</span>')
    return '''<section class="card">
  <h3>系统自检 · 冻结参数 / 克隆心跳</h3>
  <div class="rule" style="margin-bottom:10px">%s；快速心跳与策略 FAST_BEAT 必须同路径，普通心跳由 worker 每 30 秒更新。冻结核对直接读取两个工程 main.py 的顶层常量，不执行策略代码。</div>
  <table><thead><tr><th>账户</th><th>版本闸</th><th>冻结参数</th><th>快速心跳</th><th>普通心跳</th><th>状态</th></tr></thead>
  <tbody>%s</tbody></table>
</section>''' % (badge, trs)


def build():
    now = datetime.now()
    led = ledger_stats()
    gate = gate_distance()
    cards = []
    for a in ACCOUNTS:
        st = load_state(a)
        lv = live(a)
        nav = lv.get('nav') or 0
        init = a['init']
        pnl = (nav / init - 1) * 100 if nav and init else 0
        rows_html = ''
        expo = 0.0
        if lv.get('rows'):
            for r in sorted(lv['rows'], key=lambda x: -x['volume'] * x['price']):
                mv = r['volume'] * (r['price'] or r['vwap'])
                w = mv / nav * 100 if nav else 0
                expo += w
                rows_html += ('<tr><td class="sym">%s</td><td>%s</td><td>%.3f</td>'
                              '<td>%.1f</td><td>%.2f%%</td></tr>') % (
                    r['symbol'], '{:,.0f}'.format(r['volume']), r['vwap'] or r['price'],
                    mv, w)
        else:
            rows_html = '<tr><td colspan="5" class="dim">持仓未取到（终端离线或账户未连接）</td></tr>'
        algo = '已跑 %s' % st.get('algo_at', '?') if st.get('algo') else '<b class="warn">今日未跑</b>'
        gap = st.get('gap')
        gap_txt = ('%.2f%%' % (gap * 100)) if isinstance(gap, (int, float)) else '—'
        cards.append(dict(a=a, nav=nav, pnl=pnl, algo=algo, gap=gap_txt,
                          rows=rows_html, expo=expo, st=st, lv=lv))

    # 期望值表
    exp_rows = ''
    for name, pool, cum, mdd, daily in EXPECT:
        cls = 'good' if daily > 0 else ('mid' if daily >= 0 else 'bad')
        exp_rows += ('<tr><td>%s</td><td>%s</td><td>%.2f%%</td><td>%.2f%%</td>'
                     '<td class="%s">%+.2f%%</td></tr>') % (name, pool, cum, mdd, cls, daily)

    # 执行质量
    if led['slips']:
        avg = sum(led['slips']) / len(led['slips'])
        worst = min(led['slips'])
        exec_txt = ('近 %d 笔委托，平均滑点 %+.2f‰，最差 %+.2f‰，失败 %d 笔'
                    % (len(led['slips']), avg, worst, led['fails']))
    else:
        exec_txt = '台账为空'

    gate_txt = '无数据'
    gate_cls = 'dim'
    if gate:
        gate_txt = '沪深300 %.2f / 200日线 %.2f，距离 %s' % (gate['last'], gate['ma200'], fmt_pct(gate['gap'], 1))
        gate_cls = 'good' if gate['gap'] > 0 else 'warn'

    blocks = ''
    for c in cards:
        nav_txt = '{:,.0f}'.format(c['nav']) if c['nav'] else '—'
        pnl_cls = 'good' if c['pnl'] >= 0 else 'bad'
        blocks += '''
  <section class="card">
    <div class="card-head">
      <div><span class="tag">%s</span><h2>%s</h2></div>
      <div class="kv"><span>净值</span><b>%s</b><span>累计</span><b class="%s">%+.2f%%</b></div>
    </div>
    <div class="meta">
      <span>本金基数 <b>%s</b></span>
      <span>可用 <b>%s</b></span>
      <span>仓位 <b>%.1f%%</b></span>
      <span>今日 <b>%s</b></span>
      <span>漂移 <b>%s</b></span>
    </div>
    <table class="pos"><thead><tr><th>标的</th><th>数量</th><th>成本</th><th>市值</th><th>占比</th></tr></thead>
    <tbody>%s</tbody></table>
  </section>''' % (
            c['a']['key'], c['a']['name'], nav_txt, pnl_cls, c['pnl'],
            '{:,.0f}'.format(c['a']['init']),
            '{:,.0f}'.format(c['lv'].get('avail') or 0),
            c['expo'], c['algo'], c['gap'], c['rows'])

    html = '''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>策略看板 · %s</title>
<style>
:root{--bg:#0b0d12;--card:#141821;--line:#232936;--tx:#e6e9ef;--dim:#8a93a6;
--good:#3ddc97;--bad:#ff6b6b;--warn:#ffb84d;--acc:#5b8cff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;padding:28px 32px 48px}
h1{font-size:20px;margin:0 0 4px;letter-spacing:.5px}
.sub{color:var(--dim);font-size:13px;margin-bottom:22px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:16px}
.card-head{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
.tag{display:inline-block;font-size:11px;color:var(--acc);border:1px solid #2a3a5e;background:#111a2b;border-radius:6px;padding:1px 7px;margin-bottom:6px}
h2{font-size:16px;margin:2px 0 0;font-weight:600}
.kv{display:flex;gap:10px;align-items:baseline;color:var(--dim);font-size:12px}
.kv b{color:var(--tx);font-size:15px;font-variant-numeric:tabular-nums}
.meta{display:flex;gap:22px;flex-wrap:wrap;margin:12px 0 10px;color:var(--dim);font-size:12.5px}
.meta b{color:var(--tx);font-variant-numeric:tabular-nums}
table{width:100%%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{text-align:left;font-weight:500;color:var(--dim);font-size:12px;padding:6px 8px;border-bottom:1px solid var(--line)}
td{padding:7px 8px;border-bottom:1px solid #1a1f2a;font-size:13px}
td.sym{font-family:ui-monospace,Consolas,monospace;color:#cfe0ff}
tr:last-child td{border-bottom:0}
.good{color:var(--good)}.bad{color:var(--bad)}.warn{color:var(--warn)}.dim{color:var(--dim)}
.grid{display:grid;grid-template-columns:1.1fr 1fr;gap:16px}
@media(max-width:880px){.grid{grid-template-columns:1fr}}
h3{font-size:13px;color:var(--dim);font-weight:500;margin:0 0 10px;letter-spacing:.4px}
.rule{border-left:2px solid var(--line);padding-left:14px;color:var(--dim);font-size:13px}
.rule b{color:var(--tx);font-weight:500}
.foot{color:#5c6478;font-size:12px;margin-top:26px}
</style></head><body>
<h1>策略看板</h1>
<div class="sub">生成于 %s · 数据源 gm.api + 本地台账 · 冻结参数实时核对</div>
%s
%s
<div class="grid">
  <section class="card">
    <h3>诚实期望值（%s，含成本 12bp）</h3>
    <table><thead><tr><th>账户</th><th>池</th><th>区间累计</th><th>最大回撤</th><th>日均</th></tr></thead>
    <tbody>%s</tbody></table>
    <div class="rule" style="margin-top:12px">v22.2 起 01 与 02 都跑转债竞价 v21.5：09:25 定盘后按真实开盘价选券，5 只、单票≤45%%、总敞口≤90%%、10:30 卖出。v22.6 起 01 为执行 A/B 实验组（限价=min(昨收,开盘×1.002)），02 保持限价=昨收对照；差异仅在买入限价上限，选券、仓位、出场完全一致。上表是 99 个干净样本日的历史回测（v21.5，RRST 风险中性化），不是未来收益保证；旧 01 进攻盘因生产口径 S4 被 8.6M 行面板证伪（−0.60%%/笔、八年全负）而停用。</div>
  </section>
  <section class="card">
    <h3>执行与闸门</h3>
    <div class="rule" style="margin-bottom:10px">%s</div>
    <div class="rule %s" style="margin-bottom:10px">%s</div>
    <div class="rule">冻结口径：两账户共用 02 v21.5 引擎，自 <b>%s</b> 起参数冻结、任何改动先过回测与盘前数值闸；复核点 <b>%s</b>。</div>
  </section>
</div>
<section class="card">
  <h3>交易动作</h3>
  <div class="rule">
    09:22 两账户同时拉起 → 09:24:56 抓竞价基准 → 09:25:01 起等定盘 → 02 限价=昨收；01 限价=min(昨收,开盘×1.002) → 09:30:30 撤未成交 → 10:30 全部卖出；<br>
    09:35-14:40 触价网 B 段并行；14:55 退出。两账户状态/日志独立，日线缓存共享，任一账户日亏超限单独停手。
  </div>
</section>
<div class="foot">本页由 desk/health.py 生成，只读本地数据，不下单、不改状态。</div>
</body></html>''' % (
        now.strftime('%Y-%m-%d'), now.strftime('%Y-%m-%d %H:%M'), blocks,
        _selfcheck_html(), SINCE, exp_rows, exec_txt, gate_cls, gate_txt,
        FROZEN_SINCE, NEXT_REVIEW)

    out = os.path.join(DESK, '策略看板.html')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    return out


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--open', action='store_true')
    args = ap.parse_args()
    path = build()
    print(path)
    if args.open:
        os.startfile(path)

