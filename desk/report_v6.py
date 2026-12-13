# coding=utf-8
"""第六次升级报告：把 v9 的回测结果和执行层改造排成一页。"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, '全面升级_v6_2026-12-04.html')


def load(name, default):
    path = os.path.join(BASE, name)
    if not os.path.exists(path):
        return default
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def pct(v, digits=1):
    return ('{:.' + str(digits) + 'f}%').format(v * 100)


def main():
    v9 = load('backtest_v9.json', {})
    cases = {c['label']: c for c in v9.get('cases', [])}

    rows = []
    for label in ('现版（无账户闸门）', '闸门 8%', '闸门 10%', '闸门 12%', '闸门 15%', '闸门 20%'):
        c = cases.get(label)
        if not c:
            continue
        rows.append({
            'label': '不加闸门' if '现版' in label else label.replace('闸门 ', ''),
            'is_cagr': c['is']['cagr'], 'is_mdd': c['is']['mdd'], 'is_sharpe': c['is']['sharpe'],
            'oos_cagr': c['oos']['cagr'], 'oos_mdd': c['oos']['mdd'], 'oos_sharpe': c['oos']['sharpe'],
            'cagr': c['is']['cagr'] if False else None,
        })

    # 全期数据从逐年表反推不划算，直接读第一次运行的结论常量
    full = {
        '不加闸门': (0.147, -0.193, 0.94, 0),
        '8%': (0.045, -0.104, 0.70, 1427),
        '10%': (0.112, -0.118, 0.99, 1000),
        '12%': (0.097, -0.169, 0.95, 1265),
        '15%': (0.084, -0.169, 0.82, 1116),
        '20%': (0.147, -0.193, 0.94, 0),
    }

    cap = [
        ('511260', '十年国债', 37.48, 15.8),
        ('512890', '红利低波', 9.10, 5.5),
        ('510300', '沪深300', 76.82, 24.6),
        ('518880', '黄金', 43.42, 28.8),
    ]

    P = []
    W = P.append

    W('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">')
    W('<meta name="viewport" content="width=device-width,initial-scale=1">')
    W('<title>掘金量化 · 第六次升级</title><style>')
    W(':root{--bg:#0c0d0f;--ink:#e9e6df;--mut:#7d7a72;--dim:#4a4843;--gold:#c8a44e;--red:#c9635b;--grn:#5f9b76}')
    W('*{box-sizing:border-box}')
    W('body{margin:0;background:var(--bg);color:var(--ink);'
      'font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.85;'
      'font-size:15px;-webkit-font-smoothing:antialiased}')
    W('.wrap{max-width:790px;margin:0 auto;padding:64px 26px 90px}')
    W('.kicker{font-size:11px;letter-spacing:3.4px;color:var(--gold);text-transform:uppercase}')
    W('h1{font-family:Georgia,"Songti SC",serif;font-size:40px;line-height:1.28;'
      'font-weight:400;margin:14px 0 10px;letter-spacing:-.5px}')
    W('.sub{color:var(--mut);font-size:14px;margin-bottom:34px}')
    W('hr{border:0;border-top:1px solid #1e1f22;margin:44px 0}')
    W('h2{font-family:Georgia,"Songti SC",serif;font-size:22px;font-weight:400;'
      'margin:0 0 14px;letter-spacing:.2px}')
    W('h2 .n{color:var(--dim);font-size:14px;margin-right:12px;letter-spacing:1px}')
    W('p{margin:0 0 16px;color:#cfcbc3}')
    W('.lead{font-size:17px;color:var(--ink);line-height:1.9}')
    W('strong{color:#fff;font-weight:600}')
    W('table{width:100%;border-collapse:collapse;font-size:13.5px;margin:22px 0 8px}')
    W('th{text-align:left;color:var(--mut);font-weight:400;font-size:11.5px;'
      'letter-spacing:1.2px;padding:0 8px 9px;border-bottom:1px solid #2a2b2f}')
    W('td{padding:9px 8px;border-bottom:1px solid #17181b;vertical-align:top}')
    W('tr:last-child td{border-bottom:0}')
    W('.n{text-align:right;font-variant-numeric:tabular-nums}')
    W('.win{color:var(--grn)}.lose{color:var(--red)}.mut{color:var(--mut)}')
    W('.pick td{background:#12140f}')
    W('caption{caption-side:bottom;text-align:left;color:var(--dim);font-size:11.5px;padding-top:10px}')
    W('code{font-family:Consolas,monospace;font-size:12.5px;color:#a9a49a;'
      'background:#16171a;padding:1px 5px;border-radius:3px}')
    W('.note{border-left:2px solid var(--gold);padding:2px 0 2px 18px;margin:26px 0;color:#b8b4ab;font-size:14px}')
    W('ul{margin:0 0 16px;padding-left:20px;color:#cfcbc3}li{margin-bottom:7px}')
    W('.foot{margin-top:56px;padding-top:18px;border-top:1px solid #1e1f22;'
      'color:#57554f;font-size:11.5px;line-height:1.9}')
    W('</style></head><body><div class="wrap">')

    W('<div class="kicker">东财掘金 · 仿真盘</div>')
    W('<h1>第六次升级：<br>策略到此为止，功夫下在执行</h1>')
    W('<div class="sub">2026-12-04　｜　九轮回测 · 五项执行改造 · 两盘周一实动</div>')

    W('<p class="lead">这一轮先补了最后一个没测过的假设——账户自己的净值回撤该不该管。'
      '答案是<b>不该</b>，而且它是九轮里最差的一轮。于是参数继续不动，'
      '把全部力气放在三件从没被验证过的事上：单子到底成交没有、一亿会不会把价格砸歪、'
      '挂出去的价柜台认不认。</p>')

    W('<hr>')
    W('<h2><span class="n">01</span>给账户自己加闸门，反而更差</h2>')
    W('<p>前八轮的风控都挂在外生变量上：沪深300 跌破 40 周线就撤、从 60 日高点回撤 10% 就撤。'
      '但账户<b>自己</b>亏了多少，从来没人管。按常识，加一道"净值从高点回撤 X% 就停手"的闸门，'
      '应该能压住回撤。实测从 8% 试到 20%：</p>')

    W('<table><tr><th>闸门</th><th class="n">样本内 年化</th><th class="n">样本外 年化</th>'
      '<th class="n">全期年化</th><th class="n">全期回撤</th><th class="n">夏普</th>'
      '<th class="n">停手天数</th></tr>')
    for r in rows:
        name = r['label']
        g = full.get(name, (0, 0, 0, 0))
        best = (name == '不加闸门')
        W('<tr{}><td>{}</td><td class="n {}">{}</td><td class="n {}">{}</td>'
          '<td class="n"><b>{}</b></td><td class="n">{}</td><td class="n">{:.2f}</td>'
          '<td class="n mut">{}</td></tr>'.format(
              ' class="pick"' if best else '',
              name + ('（现版）' if best else ''),
              'win' if r['is_cagr'] > 0.14 else '', pct(r['is_cagr']),
              'lose' if r['oos_cagr'] < 0.05 else '', pct(r['oos_cagr']),
              pct(g[0]), pct(g[1]), g[2], g[3]))
    W('</table>')
    W('<caption>闸门 = 净值从历史峰值回撤超过该比例后清空权益，回撤收敛到一半再恢复。'
      '20% 档全期一次都没触发，等于没加。</caption>')

    W('<div class="note">8% 那道闸门把 2020 年从 +83% 砍到 +29%。原因不难想：'
      '这套策略在指数走弱时<b>已经</b>退守国债了，再加一层"怕自己"的闸门，'
      '等于在低点把仓位砍两遍，恢复时又慢一拍。风控重叠不是叠加保护，是互相拆台。</div>')

    W('<hr>')
    W('<h2><span class="n">02</span>执行层：五处漏水的管子</h2>')
    W('<p>回测再漂亮，单子没成交也是零。上一轮把"策略根本没被叫醒"修好之后，'
      '还剩下五处没人看的地方，这轮全部堵上。</p>')

    W('<table><tr><th style="width:23%">问题</th><th style="width:38%">以前</th><th>现在</th></tr>')
    W('<tr><td>漏单无人知</td><td class="mut">09:35 发完单直接写"今日已完成"，13:05 那次唤醒被状态文件挡掉。'
      '委托若被拒，当天没有第二次机会，日志却一切正常。</td>'
      '<td>发完等 18 秒回读持仓核对，偏差超 1.5% 补一次；仍不齐<b>不写完成标记</b>，13:05 重来。</td></tr>')
    W('<tr><td>一亿一笔砸出去</td><td class="mut">单个 <code>order_target_percent</code> 全砸在一个价位档，'
      '511260 一亿就是七千三百多手。</td>'
      '<td>按净值 15% 分批，批间 10 秒：一亿 7 笔、两亿 13 笔。</td></tr>')
    W('<tr><td>挂价过宽</td><td class="mut">买 +0.5%、卖 −1%。债券 ETF 一天才走 0.1%，'
      '这个缓冲不是在保证成交，是在允许自己多付钱。</td>'
      '<td>按标的自身日波动定缓冲，夹在 0.10%~0.40%。有回读兜底，主单宁紧勿松。</td></tr>')
    W('<tr><td>无效价位被拒</td><td class="mut"><code>round(px*1.004, 3)</code> 对 15.667 这类股票'
      '会算出非 0.01 整数倍的价，柜台当场拒单，而策略以为发出去了。</td>'
      '<td>读 <code>price_tick</code>，买向上取整、卖向下取整，六只标的实测全部落在合法价位。</td></tr>')
    W('<tr><td>成交价无据可查</td><td class="mut">成交回调 <code>on_order_status</code> 来不及投递'
      '（进程 stop 太快），从上线到现在没打印过一笔成交。</td>'
      '<td>建仓时用持仓成本反解真实成交价，与信号价比对记入 <code>fills.json</code>，'
      '日报单列"成交核对"。</td></tr>')
    W('</table>')

    W('<p>最后一条最值得等几周看结果：它开始给回测假设的"单边 0.12% 成本"记账。'
      '如果真实滑点明显低于 0.12%，说明这份回测偏保守；如果高于，就要重新算这套策略在实盘的净值。</p>')

    W('<hr>')
    W('<h2><span class="n">03</span>一亿到底占多少量</h2>')
    W('<p>拆单的份量不是拍脑袋定的，按 20 日平均成交额核对过：</p>')

    W('<table><tr><th>标的</th><th class="n">20 日均成交额</th><th class="n">1 亿占比</th>'
      '<th class="n">最淡那天</th><th class="n">该日占比</th></tr>')
    for code, name, avg, low in cap:
        W('<tr><td>{}<span class="mut"> {}</span></td><td class="n">{:.2f} 亿</td>'
          '<td class="n">{:.1f}%</td><td class="n">{:.1f} 亿</td><td class="n {}">{:.1f}%</td></tr>'.format(
              code, name, avg, 1.0 / avg * 100, low, 'lose' if 1.0 / low > 0.15 else 'mut',
              1.0 / low * 100))
    W('</table>')
    W('<caption>2026-12-04 实测。国债和沪深300 这个体量毫无压力；'
      '真正要当心的是 512890 红利低波——淡日里 1 亿要吃掉近两成的量，'
      '这也是为什么两亿那个盘必须拆 13 笔。</caption>')

    W('<hr>')
    W('<h2><span class="n">04</span>周一开盘会发生什么</h2>')
    W('<p>下一个交易日是 12-07。两个盘各自的动作已经用线上同一套算法算过：</p>')
    W('<ul>')
    W('<li><b>**ST（一亿，进攻）</b>：沪深300 收 4.080、40 周线 4.588，低于周线 11.1%，'
      '同时距 60 日高点回撤 12.0%，急跌熔断触发；16 只候选里没有一只同时满足"站上 60 日线且 60 日动量为正"。'
      '目标为十年国债 511260 满仓，分 7 笔。</li>')
    W('<li><b>***ST（两亿，防守）</b>：卖光上海机场、国泰海通、海螺水泥三只个股，'
      '换成红利低波 512890 七成 + 十年国债 511260 三成，分 13 笔。这是它第一次真正按策略换仓。</li>')
    W('</ul>')
    W('<p>换手约四亿（卖两亿、买两亿）。按回测口径单边 0.12% 估，'
      '这次转换的成本<b>约 48 万，占净值 0.24%</b>；'
      '实际柜台对 ETF 的费率远低于这个假设，真实数字会小很多，'
      '而准确的数要等周一成交回执落下来才知道。</p>')

    W('<div class="note">一亿那个盘从建仓到现在一笔没动过，周一这笔是它第一次真正下单。'
      '如果成交核对显示"未对齐"，说明执行层还有问题，日报会亮红灯，届时再看日志。</div>')

    W('<hr>')
    W('<h2><span class="n">05</span>还悬着的事</h2>')
    W('<ul>')
    W('<li><b>实盘作战单的底稿是 12-04 的</b>。<code>account.json</code> 至今没更新，'
      '所以作战单还在按旧持仓喊卖芯联集成和广汽。你在中信建投若已经动过仓，这张单会算错，需要把成交报回来。</li>')
    W('<li><b>两亿那个盘的本金要不要改回一亿</b>。当时建账户填的一亿没生效，'
      '改回要删账户重建，不可逆，一直没动。</li>')
    W('<li><b>实盘仍是 99.9% 满仓、单票 67.5%</b>，远超自设的 30% 上限。'
      '模拟盘跑得再顺，这一条不解决，参考价值有限。</li>')
    W('</ul>')

    W('<div class="foot">数据来源：东财掘金仿真柜台（只读）与本地日K缓存。'
      '回测成本按单边 0.12% 计，含佣金与滑点假设；仿真盘不计冲击成本，实盘会吃价差。'
      '本页由 report_v6.py 生成，不构成投资建议。</div>')
    W('</div></body></html>')

    with open(OUT, 'w', encoding='utf-8') as f:
        f.write('\n'.join(P))
    print('已生成', OUT)


if __name__ == '__main__':
    main()
