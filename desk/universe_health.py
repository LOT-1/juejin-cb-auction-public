# coding=utf-8
"""卫星池体检：这 11 只里，哪些还在"选出来能涨"，哪些已经变成噪声。

做法（不引入新参数，纯统计）：
  每周按策略同款动量分排名，取前二，看它们未来 4 周的收益，
  减去同一周池内所有标的的平均未来 4 周收益 —— 这个差叫"跟随度"。
  跟随度长期为正 => 这只票的动量还有信息；为负 => 它被选中之后反而跑输。

同时给出：入选频率、入选后 4 周的胜率、最近 24 个月与全历史的对比。
输出 desk/universe_health.html + 控制台表。
"""
import os
import sys

import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import strategy_v51 as S            # noqa: E402
from backtest_v3 import load_panel   # noqa: E402

NAMES = {
    'SHSE.510500': '中证500', 'SZSE.159915': '创业板', 'SHSE.588000': '科创50',
    'SHSE.512100': '中证1000', 'SHSE.512880': '券商', 'SHSE.512480': '半导体',
    'SHSE.515030': '新能源车', 'SHSE.513050': '中概互联', 'SZSE.159920': '恒生',
    'SHSE.512690': '酒', 'SHSE.512010': '医药',
}


def main():
    panel = load_panel(list(dict.fromkeys(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])))
    px = panel[list(S.UNIVERSE)].resample('W-FRI').last().dropna(how='all')
    mom = S.PROFILES['01进攻']
    score = 0.4 * px.pct_change(4) + 0.6 * px.pct_change(12)
    fwd = px.shift(-4) / px - 1.0
    rank = score.rank(axis=1, ascending=False)
    top2 = rank <= 2
    ex = fwd.mean(axis=1)                       # 池内等权未来 4 周
    excess = fwd.sub(ex, axis=0)                # 每只相对池均的超额

    rows = []
    for s in S.UNIVERSE:
        if s not in px.columns:
            continue
        sel = top2[s] & excess[s].notna()
        n = int(sel.sum())
        if n < 10:
            continue
        follow = float(excess[s][sel].mean()) * 100
        win = float((excess[s][sel] > 0).mean()) * 100
        recent = sel & (px.index >= px.index.max() - pd.Timedelta(days=730))
        follow_r = float(excess[s][recent].mean()) * 100 if recent.sum() >= 6 else float('nan')
        rows.append(dict(sym=s, name=NAMES.get(s, s), n=n, freq=n / len(score) * 100,
                         follow=follow, win=win, follow_recent=follow_r))

    df = pd.DataFrame(rows).sort_values('follow', ascending=False)
    df.to_csv(os.path.join(BASE, 'universe_health.csv'), index=False, encoding='utf-8-sig')

    print('%-12s %-8s %5s %7s %9s %7s %9s' % ('标的', '名称', '入选', '频率', '跟随度', '胜率', '近两年'))
    for _, r in df.iterrows():
        rec = '   n/a' if pd.isna(r['follow_recent']) else '%5.2f%%' % r['follow_recent']
        print('%-12s %-8s %5d %6.1f%% %8.2f%% %6.0f%% %8s' % (
            r['sym'], r['name'], r['n'], r['freq'], r['follow'], r['win'], rec))

    # 简单 HTML
    trs = ''
    for _, r in df.iterrows():
        cls = 'good' if r['follow'] > 0.15 else ('bad' if r['follow'] < -0.15 else 'mid')
        rec = '' if pd.isna(r['follow_recent']) else '%.2f%%' % r['follow_recent']
        trs += ('<tr><td class="sym">%s</td><td>%s</td><td>%d</td><td>%.1f%%</td>'
                '<td class="%s">%+.2f%%</td><td>%.0f%%</td><td>%s</td></tr>') % (
            r['sym'], r['name'], r['n'], r['freq'], cls, r['follow'], r['win'], rec)

    html = '''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>卫星池体检</title>
<style>
:root{--bg:#0b0d12;--card:#141821;--line:#232936;--tx:#e6e9ef;--dim:#8a93a6;
--good:#3ddc97;--bad:#ff6b6b;--warn:#ffb84d}
body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.7 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;padding:30px 34px 50px;max-width:900px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--dim);font-size:12.5px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px}
table{width:100%%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th{text-align:left;font-size:12px;color:var(--dim);font-weight:500;padding:6px;border-bottom:1px solid var(--line)}
td{padding:7px 6px;border-bottom:1px solid #1a1f2a;font-size:13px}
td.sym{font-family:ui-monospace,Consolas,monospace;color:#cfe0ff}
.good{color:var(--good)}.bad{color:var(--bad)}.mid{color:var(--warn)}
tr:last-child td{border-bottom:0}
p{color:#c9d1e0;margin:10px 0 0}.small{color:var(--dim);font-size:12.5px}
</style></head><body>
<h1>卫星池体检</h1>
<div class="sub">2019 起 · 口径与策略一致（0.4×4周 + 0.6×12周动量，取前二）</div>
<div class="card">
<table><thead><tr><th>标的</th><th>名称</th><th>入选次数</th><th>频率</th><th>跟随度</th><th>胜率</th><th>近两年跟随度</th></tr></thead>
<tbody>%s</tbody></table>
<p class="small">跟随度＝入选后未来 4 周相对池内均值的超额。正值说明"选中它之后它确实跑赢"，负值说明"选中它之后它跑输"。
近两年一列为空表示样本不足 6 次。</p>
</div>
<p class="small" style="margin-top:16px">本页由 desk/universe_health.py 生成，只读。</p>
</body></html>''' % trs

    out = os.path.join(BASE, 'universe_health.html')
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    print('\n' + out)


if __name__ == '__main__':
    main()

