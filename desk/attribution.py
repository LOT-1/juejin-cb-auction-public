# coding=utf-8
"""归因表：这套钱到底是哪条腿赚的，哪一年靠什么赚的。

两个仿真盘一个 20% 核心 + 80% 卫星、一个 60% + 40%，如果不知道钱从哪来，
下次回撤时就没法判断该改哪一半。这张表按"核心贡献 / 卫星贡献 / 成本"三段拆，
每段都按账户真实权重折算成百分点，年度与全样本各一份。

口径与 main.py 完全一致（strategy_v51 的池子、参数、两条核心腿的闸）。
"""
import datetime as dt
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import pandas as pd
from backtest_v3 import load_panel
import backtest_v10 as bt
from backtest_v26 import blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S

OUT = os.path.join(BASE, "归因_%s.html" % dt.date.today().isoformat())
COST_CORE = 0.0012


def sleeve(panel, profile):
    p = S.PROFILES[profile]
    core = S.core_ret(panel, parts=p["parts"], risk_ma=p["risk_ma"],
                      gold_ma=S.GOLD_GATE_MA)
    r = bt.run2(panel, list(S.UNIVERSE), **S.sat_params(profile))
    return core, r


def year_table(core, sat, cw):
    """按年拆：核心贡献 / 卫星贡献 / 成本差，单位是百分点"""
    idx = core.index.union(sat.index)
    core, sat = core.reindex(idx), sat.reindex(idx).fillna(0.0)
    # 两条腿都到位之后才算，否则 2018 上半年只有卫星、核心记 0，年度表会出现"分项和大于合计"
    start = max(core.dropna().index[0], sat.dropna().index[0])
    core, sat = core.loc[start:], sat.loc[start:]
    acct = blend_multi([core, sat], [cw, 1.0 - cw], COST)
    rows = []
    for y, grp in acct.groupby(acct.index.year):
        c = core.loc[grp.index]
        s = sat.loc[grp.index]
        gross = (1 + cw * c + (1 - cw) * s)
        net = (1 + grp)
        rows.append(dict(year=int(y),
                         core=((1 + cw * c).prod() - 1) * 100,
                         sat=((1 + (1 - cw) * s).prod() - 1) * 100,
                         total=(net.prod() - 1) * 100,
                         cost=(net.prod() - gross.prod()) * 100))
    return rows, acct


def symbol_contrib(panel, r, cw):
    """卫星每只标的对账户的累计贡献（毛，不含成本）：权重 × 次日收益"""
    ret = panel.pct_change()
    sig = r["_sig"]
    cols = list(S.UNIVERSE)
    exec_dates = {}
    for d, row in sig.items():
        pos = panel.index.searchsorted(d, side="right")
        if pos >= len(panel.index):
            continue
        exec_dates[panel.index[pos]] = row
    w = pd.DataFrame(0.0, index=sorted(exec_dates), columns=cols)
    for d, row in exec_dates.items():
        for s in cols:
            w.loc[d, s] = float(row.get(s, 0.0))
    # 只在换仓日有行，中间的日子靠 ffill 把那一手带过去——不能在整条日历上先铺 0，
    # 否则 ffill 看到的是 0 而不是空，持有天数会只剩换仓日那几十天。
    w = w.reindex(panel.index).ffill().fillna(0.0)
    contrib = (w.shift(1) * ret[cols]).sum()
    days_held = (w.shift(1) > 0).sum()
    gross = float(contrib.sum())
    # 卫星层里还有一部分钱在没满仓时躺着吃债息，逐只标的没法归到它头上。
    # 所以这里不比绝对值，只报"这只占卫星层毛收益的多少份额"，加起来正好 100%。
    share = contrib / gross * 100 if gross else contrib * 0
    tbl = pd.DataFrame({"份额": share, "持有天数": days_held})
    return tbl[tbl["持有天数"] > 0].sort_values("份额", ascending=False)


def pct(x):
    return "%+.1f" % x


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    data = {}
    for name, profile in (("01进攻-ST", "01进攻"), ("02稳健-ST", "02稳健")):
        cw = S.PROFILES[profile]["core_w"]
        core, r = sleeve(panel, profile)
        rows, acct = year_table(core, r["_ret"], cw)
        s = stats(acct)
        sym = symbol_contrib(panel, r, cw)
        data[name] = dict(cw=cw, stats=s, rows=rows, sym=sym,
                          first=acct.index[0].date().isoformat(),
                          last=acct.index[-1].date().isoformat(),
                          trades=r["trades"])

    # ---------- 页面 ----------
    P = []
    W = P.append
    W('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">')
    W('<meta name="viewport" content="width=device-width,initial-scale=1">')
    W('<title>策略归因 · 钱是哪条腿赚的</title><style>')
    W(':root{--bg:#0b0f16;--card:#141a24;--line:#222c3c;--txt:#dbe2ee;--mut:#7c889d;--gold:#e6b45a;--red:#e05d5d;--green:#3ba76a}')
    W('*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.65}')
    W('.wrap{max-width:1000px;margin:0 auto;padding:34px 20px 60px}')
    W('.eyebrow{color:var(--gold);font-size:12px;letter-spacing:2px}')
    W('h1{font-size:27px;margin:6px 0 4px;font-weight:600}.sub{color:var(--mut);font-size:12.5px}')
    W('h2{font-size:15px;color:#a7b3c7;letter-spacing:1px;margin:28px 0 8px;font-weight:600}')
    W('.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:12px 0}')
    W('.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0 4px}')
    W('.kpi{background:#10161f;border:1px solid var(--line);border-radius:9px;padding:12px 14px}')
    W('.kpi .k{color:var(--mut);font-size:12px}.kpi .v{font-size:19px;font-weight:600;margin-top:3px;font-variant-numeric:tabular-nums}')
    W('table{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:8px}')
    W('th,td{padding:7px 6px;border-bottom:1px solid var(--line);text-align:left}')
    W('th{color:var(--mut);font-weight:500}.num{text-align:right;font-variant-numeric:tabular-nums}')
    W('.up{color:var(--red)}.down{color:var(--green)}.mut{color:var(--mut)}')
    W('.note{background:#10161f;border-left:3px solid var(--gold);border-radius:8px;padding:12px 14px;font-size:13px;margin:10px 0}')
    W('.foot{color:#5b677a;font-size:11px;margin-top:26px;border-top:1px solid var(--line);padding-top:12px}')
    W('</style></head><body><div class="wrap">')
    W('<div class="eyebrow">东财掘金 · 第五十一版</div>')
    W('<h1>策略归因：钱是哪条腿赚的</h1>')
    W('<div class="sub">全样本 %s ~ %s · 口径与 main.py 逐项一致（含过热兑现、入场确认、5%% 死区）</div>'
      % (data["01进攻-ST"]["first"], data["01进攻-ST"]["last"]))

    for name, d in data.items():
        s = d["stats"]
        W('<h2>%s<span class="mut"> · 核心 %d%% / 卫星 %d%%</span></h2>'
          % (name, round(d["cw"] * 100), round((1 - d["cw"]) * 100)))
        W('<div class="card"><div class="grid">')
        W('<div class="kpi"><div class="k">年化</div><div class="v">%.2f%%</div></div>' % (s["cagr"] * 100))
        W('<div class="kpi"><div class="k">最大回撤</div><div class="v">%.2f%%</div></div>' % (s["mdd"] * 100))
        W('<div class="kpi"><div class="k">夏普</div><div class="v">%.2f</div></div>' % s["sharpe"])
        W('<div class="kpi"><div class="k">卡玛</div><div class="v">%.2f</div></div>'
          % (s["cagr"] / abs(s["mdd"])))
        W('</div><table><thead><tr><th>年份</th><th class="num">核心贡献</th>'
          '<th class="num">卫星贡献</th><th class="num">成本</th><th class="num">合计</th></tr></thead><tbody>')
        for r in d["rows"]:
            cls = lambda v: "up" if v >= 0 else "down"
            W('<tr><td>%d</td><td class="num %s">%s</td><td class="num %s">%s</td>'
              '<td class="num mut">%+.1f</td><td class="num %s"><b>%s</b></td></tr>'
              % (r["year"], cls(r["core"]), pct(r["core"]), cls(r["sat"]),
                 pct(r["sat"]), r["cost"], cls(r["total"]), pct(r["total"])))
        W('</tbody></table></div>')

        W('<div class="card"><div class="mut" style="font-size:12px;margin-bottom:6px">'
          '卫星每只标的占<b>卫星层</b>毛收益的份额（%，归一后相加正好 100；只统计被持有过的）</div>')
        W('<table><thead><tr><th>标的</th><th class="num">占卫星收益</th><th class="num">持有天数</th></tr></thead><tbody>')
        names = dict((s, n) for s, n in [
            ("SHSE.510500", "中证500"), ("SZSE.159915", "创业板"), ("SHSE.588000", "科创50"),
            ("SHSE.512100", "中证1000"), ("SHSE.513100", "纳指"), ("SHSE.512880", "证券"),
            ("SHSE.512480", "半导体"), ("SHSE.515030", "新能源车"), ("SHSE.513050", "中概互联"),
            ("SZSE.159920", "恒生"), ("SHSE.512690", "酒"), ("SHSE.512010", "医药")])
        for sym, row in d["sym"].head(8).iterrows():
            if abs(row["份额"]) < 2.0:
                continue
            cls = "up" if row["份额"] >= 0 else "down"
            W('<tr><td>%s</td><td class="num %s">%s</td><td class="num mut">%d</td></tr>'
              % (names.get(sym, sym), cls, pct(row["份额"]), int(row["持有天数"])))
        W('</tbody></table></div>')

    W('<div class="note"><b>怎么读这张表。</b>核心贡献是"钱放着不动"的那部分——股息、债券票息、'
      '黄金；卫星贡献是"择时换仓"的那部分。如果某一年的正收益几乎全来自核心，说明那年是防守年；'
      '如果几乎全来自卫星，说明那年吃到了主线。两列的绝对值加起来比"合计"略高，差的是每次调仓的成本。'
      '判断策略有没有坏掉，看的是"卫星贡献是否长期为正"——它连续三年为负，就说明动量层失效了，'
      '该动的不是参数，是这一层要不要留。</div>')
    W('<div class="foot">口径：strategy_v51.py · 数据截至最近收盘 · 生成于 %s<br>'
      '规则推演，不构成投资建议。</div>' % dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    W('</div></body></html>')

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(P))
    print("OUT", OUT)
    for name, d in data.items():
        print("\n%s  年化 %.2f%% 回撤 %.2f%% 调仓 %d" % (
            name, d["stats"]["cagr"] * 100, d["stats"]["mdd"] * 100, d["trades"]))
        for r in d["rows"]:
            print("  %d 核心 %+6.1f 卫星 %+6.1f 合计 %+6.1f" % (
                r["year"], r["core"], r["sat"], r["total"]))

    with open(os.path.join(BASE, "归因.json"), "w", encoding="utf-8") as f:
        json.dump({k: dict(cw=v["cw"], stats=v["stats"], rows=v["rows"],
                           first=v["first"], last=v["last"]) for k, v in data.items()},
                  f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()

