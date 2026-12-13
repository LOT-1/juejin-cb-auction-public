# coding=utf-8
"""生成 全市场研究_2026-12-08.html：把四组研究、前视体检、重估、落地改动写成一页。"""
import os
import pandas as pd

ROOT = r'C:\Users\user\掘金'
OUT = os.path.join(ROOT, 'desk', '全市场研究_2026-12-08.html')

# ---------- 宽度曲线 ----------
b = pd.read_parquet(os.path.join(ROOT, 'data_all', 'breadth.parquet'))
m = b['b60'].resample('M').last().dropna()
W, H = 880, 250
L, R, T, B = 46, 14, 16, 28
pw, ph = W - L - R, H - T - B
ymin, ymax = 0.0, 0.65


def x(i):
    return L + pw * i / (len(m) - 1)


def y(v):
    return T + ph * (1 - (v - ymin) / (ymax - ymin))


pts = ' '.join('%.1f,%.1f' % (x(i), y(v)) for i, v in enumerate(m.values))
area = ('%.1f,%.1f ' % (x(0), T + ph)) + pts + (' %.1f,%.1f' % (x(len(m) - 1), T + ph))
grid = ''
for gv in (0.0, 0.2, 0.4, 0.6):
    gy = y(gv)
    grid += '<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#d9d3c4"/>' % (L, gy, W - R, gy)
    grid += '<text x="%d" y="%.1f" font-size="11" fill="#8a867c" text-anchor="end">%d%%</text>' % (L - 8, gy + 4, int(gv * 100))
thr = y(0.35)
thr_line = ('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#9d3b2b" stroke-dasharray="5 4" stroke-width="1"/>'
            % (L, thr, W - R, thr)
            + '<text x="%d" y="%.1f" font-size="11" fill="#9d3b2b">0.35 闸线</text>' % (W - R - 4, thr - 6))
xt = ''
for yr in range(2019, 2027):
    idx = [i for i, d in enumerate(m.index) if d.year == yr and d.month == 1]
    if idx:
        xt += '<text x="%.1f" y="%d" font-size="11" fill="#8a867c" text-anchor="middle">%d</text>' % (x(idx[0]), H - 8, yr)
last_x, last_y = x(len(m) - 1), y(m.values[-1])
dot = ('<circle cx="%.1f" cy="%.1f" r="4" fill="#0f5b48"/>'
       '<text x="%.1f" y="%.1f" font-size="12" font-weight="600" fill="#0f5b48">%.1f%%</text>'
       % (last_x, last_y, last_x - 6, last_y - 12, m.values[-1] * 100))
svg = ('<svg viewBox="0 0 %d %d" width="100%%" preserveAspectRatio="xMidYMid meet" role="img" aria-label="全A股站上60日线比例">'
       '%s<path d="M %s" fill="rgba(15,91,72,0.10)" stroke="none"/>'
       '<polyline points="%s" fill="none" stroke="#0f5b48" stroke-width="1.8"/>%s%s%s</svg>'
       % (W, H, grid, area, pts, thr_line, xt, dot))

html = open(os.path.join(os.path.dirname(__file__), '_report_body.html'), encoding='utf-8').read()
html = html.replace('{{BREADTH_SVG}}', svg)
html = html.replace('{{B60_LAST}}', '%.1f' % (m.values[-1] * 100))
html = html.replace('{{B60_MAX}}', '%.1f' % (m.max() * 100))
html = html.replace('{{B60_MIN}}', '%.1f' % (m.min() * 100))
with open(OUT, 'w', encoding='utf-8') as f:
    f.write(html)
print('written', OUT, len(html), 'chars')
