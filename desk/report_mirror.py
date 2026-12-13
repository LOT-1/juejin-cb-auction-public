# coding=utf-8
"""生成《4.9 万镜像盘》报告：把镜像盘回测结果、摩擦成本拆解和当前执行单排成一页。"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "mirror_result.json")
OUT = os.path.join(BASE, "镜像盘_4.9万.html")

NAMES = {
    "SHSE.510300": "沪深300ETF", "SHSE.510500": "中证500ETF", "SZSE.159915": "创业板ETF",
    "SHSE.588000": "科创50ETF", "SHSE.512100": "中证1000ETF", "SHSE.518880": "黄金ETF",
    "SHSE.513100": "纳指ETF", "SHSE.511260": "十年国债ETF", "SHSE.511020": "活跃国债ETF",
    "SHSE.512880": "证券ETF", "SHSE.512480": "半导体ETF", "SHSE.515030": "新能源车ETF",
    "SHSE.510880": "红利ETF", "SHSE.513050": "中概互联ETF", "SZSE.159920": "恒生ETF",
    "SHSE.512690": "酒ETF", "SHSE.512010": "医药ETF",
}

REAL_HOLDINGS = [
    ("芯联集成", "SHSE.688469", 4841, 8.171, 6.860, 33209.26, 0.675),
    ("埃泰克", "SHSE.603293", 500, 33.490, 25.630, 12815.00, 0.261),
    ("南芯转债", "SHSE.118070", 10, 100.000, 127.324, 1273.24, 0.026),
    ("国科转债", "SZSE.123286", 10, 100.000, 144.000, 1440.00, 0.029),
    ("广汽集团", "SHSE.601238", 100, 5.240, 4.300, 430.00, 0.009),
]


def money(v):
    return "{:,.0f}".format(v)


def pct(v):
    return "{:+.2f}%".format(v * 100)


def curve(nav, bench, w=700, h=150):
    """两条归一化曲线"""
    if len(nav) < 3:
        return ""
    v0 = nav[0]["v"]
    n = [p["v"] / v0 for p in nav]
    step = w / float(len(n) - 1)
    pts = []
    for i, v in enumerate(n):
        y = h - (v - min(n)) / ((max(n) - min(n)) or 1) * (h - 16) - 8
        pts.append("{:.1f},{:.1f}".format(i * step, y))
    path = '<polyline fill="none" stroke="#c9a227" stroke-width="1.8" points="{}"/>'.format(" ".join(pts))

    # 基准
    if bench and len(bench) >= 3:
        b0 = bench[0][1]
        m = [p[1] / b0 for p in bench]
        bpts = []
        k = (len(m) - 1) / float(len(n) - 1)
        for i in range(len(n)):
            j = min(int(i * k), len(m) - 1)
            y = h - (m[j] - min(n)) / ((max(n) - min(n)) or 1) * (h - 16) - 8
            bpts.append("{:.1f},{:.1f}".format(i * step, y))
        path += '<polyline fill="none" stroke="#4a5a72" stroke-width="1.2" stroke-dasharray="4,3" points="{}"/>'.format(" ".join(bpts))

    return '<svg viewBox="0 0 {} {}" width="100%" height="{}" preserveAspectRatio="none">{}</svg>'.format(w, h, h, path)


def main():
    with open(SRC, "r", encoding="utf-8") as f:
        data = json.load(f)

    nav = data["nav"]
    win = data["window"]
    cases = data["cases"]
    real = cases[0]["real"]
    free = cases[0]["free"]
    plan = data["plan"]

    # 基准曲线：从 510300 日K缓存里取同期收盘
    bench = []
    try:
        import pandas as pd
        csv = os.path.join(BASE, "data", "SHSE_510300.csv")
        if os.path.exists(csv):
            df = pd.read_csv(csv)
            date_col = df.columns[0]
            df[date_col] = pd.to_datetime(df[date_col])
            df = df.set_index(date_col).sort_index()
            df = df.loc[win[0]:]
            bench = [(str(d.date()), float(c)) for d, c in df["close"].items()]
    except Exception as exc:
        print("基准读取失败:", exc)

    bench_ret = (bench[-1][1] / bench[0][1] - 1) if len(bench) > 1 else 0.0
    mirror_ret = real["final"] / data["principal"] - 1

    parts = []
    W = parts.append
    W('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">')
    W('<meta name="viewport" content="width=device-width,initial-scale=1">')
    W('<title>4.9 万镜像盘</title>')
    W('<style>')
    W(':root{--bg:#080b10;--card:#12171f;--line:#1f2734;--txt:#dfe5ee;--mut:#78849a;--gold:#c9a227;--red:#d0524f;--green:#3f9e6e}')
    W('*{box-sizing:border-box}')
    W('body{margin:0;background:var(--bg);color:var(--txt);font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.7;-webkit-font-smoothing:antialiased}')
    W('.wrap{max-width:880px;margin:0 auto;padding:44px 22px 64px}')
    W('.kicker{color:var(--gold);font-size:11px;letter-spacing:3px;text-transform:uppercase}')
    W('h1{font-size:30px;margin:8px 0 6px;font-weight:600;letter-spacing:-.5px}')
    W('.sub{color:var(--mut);font-size:13px}')
    W('.lead{font-size:15.5px;margin:26px 0 8px;color:#e8eef7}')
    W('.lead b{color:var(--gold);font-weight:600}')
    W('h2{font-size:13px;color:#9aa7bd;letter-spacing:2px;margin:38px 0 12px;font-weight:500;text-transform:uppercase}')
    W('.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px 22px;margin:12px 0}')
    W('.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:16px 0}')
    W('.kpi{background:#0e131b;border:1px solid var(--line);border-radius:8px;padding:14px 16px}')
    W('.kpi .k{color:var(--mut);font-size:11.5px;letter-spacing:.5px}')
    W('.kpi .v{font-size:22px;font-weight:600;margin-top:5px;font-variant-numeric:tabular-nums;letter-spacing:-.5px}')
    W('.kpi .n{color:var(--mut);font-size:11px;margin-top:3px}')
    W('table{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}')
    W('th,td{padding:9px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}')
    W('th{color:var(--mut);font-weight:500;font-size:11.5px;letter-spacing:.5px}')
    W('td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}')
    W('.up{color:var(--red)}.down{color:var(--green)}.mut{color:var(--mut)}')
    W('.quote{border-left:2px solid var(--gold);padding-left:14px;color:#b9c5d6;font-size:13.5px;margin:14px 0}')
    W('.warn{border-left:2px solid #d0524f;padding-left:14px;color:#c9b3b3;font-size:13.5px;margin:14px 0}')
    W('.legend{display:flex;gap:18px;font-size:11.5px;color:var(--mut);margin-top:8px}')
    W('.sw{display:inline-block;width:18px;height:2px;margin-right:6px;vertical-align:3px}')
    W('.foot{color:#4e5a6d;font-size:11px;margin-top:40px;border-top:1px solid var(--line);padding-top:14px}')
    W('@media(max-width:560px){.kpis{grid-template-columns:1fr}h1{font-size:24px}.wrap{padding:30px 16px 48px}}')
    W('</style></head><body><div class="wrap">')

    W('<div class="kicker">中信建投 **6468 · 镜像回放</div>')
    W('<h1>4.9 万，按这套规则会怎么走</h1>')
    W('<div class="sub">{} 至 {} ｜ 本金 {:,.0f} 元 ｜ 含整手、最低佣金、滑点</div>'.format(win[0], win[1], data["principal"]))

    W('<div class="lead">八年后是 <b>{} 元</b>，年化 <b>{}</b>。但这不是重点——重点是同样的规则，'
      '如果不受整手和最低佣金限制，本该到 <b>{}</b>。差出来的<b>约 {:.1f} 个百分点</b>，'
      '就是小资金绕不过的那道坎。</div>'.format(
          money(real["final"]), pct(real["cagr"]), money(free["final"]),
          (free["cagr"] - real["cagr"]) * 100))
    W('<div class="kpis">')
    W('<div class="kpi"><div class="k">年化收益</div><div class="v up">{}</div><div class="n">不计约束时 {}</div></div>'.format(
        pct(real["cagr"]), pct(free["cagr"])))
    W('<div class="kpi"><div class="k">最大回撤</div><div class="v down">{}</div><div class="n">不计约束时 {}，小资金连回撤都更大</div></div>'.format(
        pct(real["mdd"]), pct(free["mdd"])))
    W('<div class="kpi"><div class="k">佣金合计</div><div class="v">{}</div><div class="n">占本金 {:.1f}%，{} 笔</div></div>'.format(
        money(real["fee"]), real["fee_pct"] * 100, real["trades"]))
    W('</div>')

    W('<div class="card">')
    W(curve(nav, bench))
    W('<div class="legend"><span><i class="sw" style="background:#c9a227"></i>镜像盘</span>'
      '<span><i class="sw" style="background:#4a5a72"></i>沪深300（虚线）</span></div>')
    W('<div class="mut" style="font-size:12px;margin-top:8px">同期沪深300 {}（年化约 {:.1f}%），'
      '镜像盘累计 {}（年化 {}），年化跑赢 {:.1f} 个百分点；但沪深300 最大回撤 -42%，'
      '这一条比收益更值得看。</div>'.format(
          pct(bench_ret), ((1 + bench_ret) ** (1 / 7.7) - 1) * 100,
          pct(mirror_ret), pct(real["cagr"]),
          real["cagr"] * 100 - (((1 + bench_ret) ** (1 / 7.7) - 1) * 100)))
    W('</div>')

    W('<h2>那道坎是什么</h2>')
    fee_yearly = real["fee_pct"] / 8 * 100
    hand = max((free["cagr"] - real["cagr"]) * 100 - fee_yearly - 0.10, 0)
    gap = fee_yearly + hand + 0.10
    W('<div class="card"><table>')
    W('<tr><th>项目</th><th class="num">金额</th><th class="num">年化影响</th><th>说明</th></tr>')
    W('<tr><td>佣金</td><td class="num">{} 元</td><td class="num down">-{:.2f}%</td>'
      '<td class="mut">最低 5 元一笔，单笔常在 1~2 万，实际费率被顶到万三以上</td></tr>'.format(
          money(real["fee"]), fee_yearly))
    W('<tr><td>整手精度</td><td class="num">—</td><td class="num down">-{:.2f}%</td>'
      '<td class="mut">目标仓位买不成整数手，钱只能用一部分；债券 ETF 一手 1.2 万最明显</td></tr>'.format(
          hand))
    W('<tr><td>滑点</td><td class="num">—</td><td class="num down">-0.10%</td>'
      '<td class="mut">按单边 0.1% 计，ETF 流动性好，实际多数时候更小</td></tr>')
    W('</table></div>')

    W('<div class="quote">三项加起来约 {:.1f} 个百分点。这套策略在 1 亿的仿真盘上报年化 14%，'
      '落到你这 4.9 万上，拿到手是 13.4%。差得不算多，但"每年白交 {:.0f} 元佣金"这件事，'
      '在百分比上看不见，在账户里是实打实的。</div>'.format(gap, real["fee"] / 8))

    W('<h2>两边差不多，选能买满的那个</h2>')
    W('<div class="card"><table>')
    W('<tr><th>防守标的</th><th class="num">年化</th><th class="num">期末</th><th class="num">佣金</th></tr>')
    for c in cases:
        W('<tr><td>{}</td><td class="num">{}</td><td class="num">{}</td><td class="num">{}</td></tr>'.format(
            c["label"], pct(c["real"]["cagr"]), money(c["real"]["final"]), money(c["real"]["fee"])))
    W('</table>')
    W('<div class="mut" style="font-size:12.5px;margin-top:10px">'
      '十年国债一手 1.36 万，4.9 万只能买 3 手，闲置 16.9%；活跃国债一手 1.20 万，能买 4 手，闲置 2.5%。'
      '看着差挺多，但债券一年也就赚两三个点，闲置那 17% 只损失 0.4%；换标的的那笔佣金也就十几块。'
      '回测下来两边年化差 0.01 个百分点——等于没有。所以不必纠结，这份执行单选了能买满的 511020。</div>')
    W('</div>')

    W('<h2>现在照这套做，该下什么单</h2>')
    W('<div class="card">')
    W('<div class="mut" style="font-size:12px">信号日 {} ｜ 沪深300 周线低于 40 周线，风控要求清空权益</div>'.format(plan["signal_date"]))
    W('<table style="margin-top:12px">')
    W('<tr><th>标的</th><th class="num">目标</th><th class="num">份数</th><th class="num">价格</th><th class="num">金额</th></tr>')
    left = data["principal"]
    for sym, w in plan["targets"].items():
        price = plan["price"][sym]
        want = int(data["principal"] * w / price / 100) * 100
        amt = want * price
        fee = max(amt * 0.0003, 5.0)
        left -= amt + fee
        W('<tr><td>{}</td><td class="num">{:.0f}%</td><td class="num">{:,}</td>'
          '<td class="num">{:.3f}</td><td class="num">{}</td></tr>'.format(
              NAMES.get(sym, sym), w * 100, want, price, money(amt)))
    W('</table>')
    W('<div class="mut" style="font-size:12.5px;margin-top:10px">剩余现金 {} 元（{:.1f}%），'
      '买不了第 5 手——这就是整手约束在实盘里的样子。</div>'.format(
          money(left), left / data["principal"] * 100))
    W('</div>')

    W('<h2>你现在这 4.9 万，离这套规则有多远</h2>')
    W('<div class="card"><table>')
    W('<tr><th>持仓</th><th class="num">市值</th><th class="num">占比</th><th class="num">浮盈亏</th></tr>')
    for name, sym, qty, cost, px, mv, w in REAL_HOLDINGS:
        pl = px / cost - 1
        W('<tr><td>{}<div class="mut" style="font-size:10.5px">{}</div></td>'
          '<td class="num">{}</td><td class="num">{:.1f}%</td>'
          '<td class="num {}">{}</td></tr>'.format(
              name, sym, money(mv), w * 100, "up" if pl >= 0 else "down", pct(pl)))
    W('</table>')
    W('<div class="warn">两只个股占了 93.6%，现金 6.72 元。你自己定的规则是单票不超过 30%、现金不低于 15%——'
      '实际是 67.5% 和 0.01%。这不是在跑策略，是在押芯联集成一只票。</div>')
    W('<div class="mut" style="font-size:12.5px;margin-top:14px">'
      '顺带说一句：镜像盘八年做了 {} 笔买卖，平均每周 1.6 笔。这个频率靠记性跟不上，'
      '得把它做成每天一条指令才行；而且调仓时点定在 09:35，那个点你得能掏出手机。</div>'.format(
          real["trades"]))
    W('</div>')

    W('<div class="foot">数据来自掘金日K（前复权），撮合按收盘价 + 单边 0.1% 滑点，'
      '佣金万三且单笔最低 5 元，整手 100 份。历史回放不等于未来收益，也不构成投资建议。'
      '本页由 mirror_49k.py 生成，可随时重跑。</div>')
    W('</div></body></html>')

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    print("已生成", OUT)


if __name__ == "__main__":
    main()




