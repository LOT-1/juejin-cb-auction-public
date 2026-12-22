# coding=utf-8
"""掘金仿真盘日报 v2：账户快照 + 净值曲线 + 基准对照 + 运行健康 + 小资金镜像。

只读，不下单；每次运行 1-3 秒。
比 v1 多四件事：
  1. 运行健康灯——终端端口、守护进程、策略心跳，哪个断了当场看得见；
  2. 基准对照——同期沪深300 涨跌与超额，避免"赚了但跑输大盘"的错觉；
  3. 小资金镜像——把 1 亿的仓位按 4.9 万换算成可下单的份数，仿真才有落地意义；
  4. 净值曲线——从 nav_history 累积，两个点以上才画。
"""
from __future__ import print_function
import datetime as dt
import json
import os
import socket

import gm.api as gm

TOKEN = 'REDACTED_EMGM_TOKEN'
BASE = r'C:\Users\user\掘金'
OUT = os.path.join(BASE, 'desk', '仿真日报.html')
HIST = os.path.join(BASE, 'logs', 'nav_history.json')
from live_accounts import ACCOUNTS as _LIVE

HEARTBEAT = {a['name']: a['heartbeat'] for a in _LIVE}
# v5 起策略不再常驻，改为到点跑一次就退，所以看"今天哪个动作做完了"比看心跳准
# 状态文件唯一从 live_accounts 取：切换账户策略后这里自动跟随，不写死旧路径
STATE = {a['name']: a['state'] for a in _LIVE}
LOG_FILES = {a['name']: a['log'] for a in _LIVE}
# v6 起策略发完单会回读持仓核对，把结果写进这里。日志里的"成交"字样不可靠
# ——进程 stop() 太快，框架的成交回调根本来不及投递。
FILLS = os.path.join(BASE, 'logs', 'fills.json')
RESET_STATE = os.path.join(BASE, 'logs', 'reset_capital_state.json')
BENCH = 'SHSE.510300'
REAL_BASE = 50000.0   # 某券商实盘 **** 的总资产

def _init_for(acct):
    """重置成功的账户按 100 万记，未成功的仍按原本金记。"""
    try:
        with open(RESET_STATE, encoding='utf-8') as fh:
            st = json.load(fh)
        if st.get(acct['id'], {}).get('ok'):
            return 1000000.0
    except Exception:
        pass
    return acct['init']


ACCOUNTS = [
    {'name': a['name'], 'id': a['id'], 'init': _init_for(a), 'role': a['role'],
     'strategy': a['strategy'], 'cycle': a['cycle']} for a in _LIVE]


def reset_note():
    try:
        with open(RESET_STATE, encoding='utf-8') as fh:
            st = json.load(fh)
        ok = sum(1 for v in st.values() if isinstance(v, dict) and v.get('ok'))
        if ok >= 2:
            return '已重置：01/02 各 100 万'
    except Exception:
        pass
    return '待重置：12-09 09:30 计划任务会把 01/02 出金到各 100 万'

WEEK_CN = '一二三四五六日'


def ymd(d):
    return d.strftime('%Y-%m-%d')


def load_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def port_open(port=7001):
    s = socket.socket()
    s.settimeout(1.2)
    try:
        s.connect(('127.0.0.1', port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def heartbeat_age(path):
    try:
        return (dt.datetime.now() - dt.datetime.fromtimestamp(os.path.getmtime(path))).total_seconds()
    except Exception:
        return None


def runner_alive():
    """守护进程是否在：读 runner.pid，用 OpenProcess 探测（不能用 os.kill，Windows 上会真杀进程）"""
    pid_file = os.path.join(BASE, 'logs', 'runner.pid')
    try:
        with open(pid_file) as f:
            pid = int(f.read().strip())
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    except Exception:
        return False


def regime_watch():
    """沪深300 周线 vs 52 周线：策略的权益闸门，顺带算出解除条件还差多少"""
    try:
        rows = gm.history_n(symbol=BENCH, frequency='1d', count=340,
                            fields='close,eob', adjust=gm.ADJUST_PREV, df=False)
        pts = [(r['eob'].date(), float(r['close'])) for r in rows]
        weekly = {}
        for day, close in pts:
            weekly[day.isocalendar()[:2]] = close
        series = [weekly[k] for k in sorted(weekly)]
        if len(series) < 41:
            return None
        ma40 = sum(series[-52:]) / 52.0   # 键名沿用，窗口已改为 52 周
        last = series[-1]
        return {'close': last, 'ma40': ma40, 'gap': last / ma40 - 1,
                'need': ma40 / last - 1, 'off': last < ma40}
    except Exception:
        return None


def gold_watch():
    """黄金的 60 日线闸：闸开＝黄金腿正常持有，闸关＝那 15% 已让给国债"""
    try:
        rows = gm.history_n(symbol='SHSE.518880', frequency='1d', count=90,
                            fields='close,eob', adjust=gm.ADJUST_PREV, df=False)
        c = [float(r['close']) for r in rows]
        if len(c) < 62:
            return None
        ma = sum(c[-60:]) / 60.0
        return {'close': c[-1], 'ma': ma, 'gap': c[-1] / ma - 1, 'off': c[-1] < ma}
    except Exception:
        return None


def div_watch():
    """红利低波 512890 的 200 日线闸：02 稳健盘那 51% 的开关"""
    try:
        rows = gm.history_n(symbol='SHSE.512890', frequency='1d', count=240,
                            fields='close,eob', adjust=gm.ADJUST_PREV, df=False)
        c = [float(r['close']) for r in rows]
        if len(c) < 202:
            return None
        ma = sum(c[-200:]) / 200.0
        return {'close': c[-1], 'ma': ma, 'gap': c[-1] / ma - 1,
                'need': ma / c[-1] - 1, 'off': c[-1] < ma}
    except Exception:
        return None


def bench_return(since):
    """以记账起点前一个交易日的收盘为基准，算同期沪深300 涨跌"""
    try:
        rows = gm.history_n(symbol=BENCH, frequency='1d', count=400,
                            fields='close,eob', adjust=gm.ADJUST_PREV, df=False)
        pts = [(r['eob'].date(), float(r['close'])) for r in rows]
        base, last = None, None
        for day, close in pts:
            if day < since:
                base = close
            last = close
        if base is None or last is None or base <= 0:
            return None
        return last / base - 1
    except Exception:
        return None


def snapshot(acct):
    cash = gm.get_cash(account_id=acct['id']) or {}
    nav = float(cash.get('nav') or 0)
    positions = gm.get_position(account_id=acct['id']) or []
    rows = []
    symbols = [p['symbol'] for p in positions if float(p.get('volume') or 0) > 0]
    names = {}
    if symbols:
        try:
            info = gm.get_instrumentinfos(symbols=symbols, df=True)
            names = dict(zip(info['symbol'], info['sec_name']))
        except Exception:
            pass
    for p in positions:
        vol = float(p.get('volume') or 0)
        if vol <= 0:
            continue
        px = float(p.get('price') or 0) or float(p.get('vwap') or 0)
        rows.append({
            'symbol': p['symbol'],
            'name': names.get(p['symbol'], p['symbol'].split('.')[-1]),
            'volume': vol,
            'cost': float(p.get('vwap') or 0),
            'price': px,
            'value': vol * px,
        })
    rows.sort(key=lambda r: -r['value'])
    mv = sum(r['value'] for r in rows)
    for r in rows:
        r['weight'] = r['value'] / mv if mv else 0.0
    return {'nav': nav, 'available': float(cash.get('available') or 0),
            'market_value': mv, 'positions': rows}


def today_trades(path, day):
    """最近一次执行轨迹。

    v6 的分批委托行不带日期（一跑就是几十行），按日期 grep 会漏掉，
    所以这里改成抓最近若干条执行动作本身，尾部即最新一次。
    """
    out = []
    if not os.path.exists(path):
        return out
    keys = ('笔 →', '调出', '补单', '补卖', '回读', '偏差', '目标：', '风控：')
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if any(k in line for k in keys):
                out.append(line.strip())
    return out[-12:]


def latest_target(path):
    """从策略日志里取最近一次的目标权重行"""
    if not os.path.exists(path):
        return None
    last = None
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if '目标：' in line:
                last = line.strip()
    return last


def recent_fills(tag, count=6):
    """策略回读持仓后的核对记录，最近的在前。"""
    data = load_json(FILLS, [])
    if not isinstance(data, list):
        return []
    rows = [r for r in data if r.get('tag') == tag]
    return rows[::-1][:count]


def fmt_money(v):
    if abs(v) >= 1e8:
        return '{:.2f} 亿'.format(v / 1e8)
    if abs(v) >= 1e4:
        return '{:,.0f} 万'.format(v / 1e4)
    return '{:,.0f}'.format(v)


def fmt_pct(v):
    return '{:+.2f}%'.format(v * 100)


def curve_svg(points, width=560, height=90):
    """points: [(date, value)]，按首值归一"""
    if len(points) < 2:
        return None
    vals = [p[1] for p in points]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = width / float(len(vals) - 1)
    xy = []
    for i, v in enumerate(vals):
        x = i * step
        y = height - (v - lo) / span * (height - 12) - 6
        xy.append('{:.1f},{:.1f}'.format(x, y))
    return ('<svg viewBox="0 0 {} {}" width="100%" height="{}" preserveAspectRatio="none">'
            '<polyline fill="none" stroke="#e6b45a" stroke-width="1.6" points="{}"/></svg>').format(
                width, height, height, ' '.join(xy))


def mirror(snap):
    """把当前权重按实盘 4.9 万换算成可下单份数"""
    if not snap['positions'] or snap['market_value'] <= 0:
        return None, []
    out = []
    for r in snap['positions']:
        target_amt = REAL_BASE * r['weight']
        price = r['price'] or r['cost']
        if not price:
            continue
        lot = 100
        shares = int(target_amt / price / lot) * lot
        actual = shares * price
        out.append({'name': r['name'], 'symbol': r['symbol'], 'price': price,
                    'shares': shares, 'amount': actual, 'weight': r['weight']})
    return REAL_BASE, out


def main():
    gm.set_token(TOKEN)
    today = dt.date.today()
    today_s = ymd(today)
    hist = load_json(HIST, {})
    prev_date = None
    for d in sorted(hist.keys()):
        if d < today_s:
            prev_date = d

    blocks, summary = [], []
    first_day = min(hist.keys()) if hist else today_s
    bench = bench_return(dt.date.fromisoformat(first_day))

    for acct in ACCOUNTS:
        snap = snapshot(acct)
        nav = snap['nav']
        # 账户没连接时 SDK 不报错，而是回一整张 0 的单子。以前直接算收益，
        # 日报就会把净值写成 0、累计 -100%，看着像爆仓。这种情况标记为不可读。
        readable = nav > 0
        total_ret = (nav / acct['init'] - 1) if (readable and acct['init']) else None
        prev_nav = hist.get(prev_date, {}).get(acct['name']) if prev_date else None
        day_pnl = (nav - prev_nav) if (readable and prev_nav) else None
        day_pct = day_pnl / prev_nav if (prev_nav and day_pnl is not None) else None

        if readable:
            hist.setdefault(today_s, {})[acct['name']] = nav
        series = [(d, hist[d][acct['name']]) for d in sorted(hist)
                  if acct['name'] in hist[d]]
        summary.append((acct['name'], nav, total_ret, day_pnl, day_pct, readable))

        blocks.append({
            'acct': acct, 'snap': snap, 'total_ret': total_ret,
            'readable': readable,
            'day_pnl': day_pnl, 'day_pct': day_pct,
            'series': series,
            'trades': today_trades(LOG_FILES.get(acct['name'], ''), today_s),
            'target': latest_target(LOG_FILES.get(acct['name'], '')),
            'fills': recent_fills(acct['name']),
        })

    save_json(HIST, hist)

    bench_txt = '基准数据缺失'
    if bench is not None:
        bench_txt = '沪深300 同期 {}'.format(fmt_pct(bench))

    health = {
        'port': port_open(7001),
        'runner': runner_alive(),
        'beat': {name: heartbeat_age(p) for name, p in HEARTBEAT.items()},
    }

    parts = []
    W = parts.append
    W('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">')
    W('<meta name="viewport" content="width=device-width,initial-scale=1">')
    W('<title>掘金仿真盘日报 {}</title>'.format(today_s))
    W('<style>')
    W(':root{--bg:#0b0f16;--card:#141a24;--line:#222c3c;--txt:#dbe2ee;--mut:#7c889d;--gold:#e6b45a;--red:#e05d5d;--green:#3ba76a}')
    W('*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font-family:"Segoe UI","Microsoft YaHei",sans-serif;line-height:1.6}')
    W('.wrap{max-width:980px;margin:0 auto;padding:32px 20px 56px}')
    W('.top{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:1px solid var(--line);padding-bottom:16px;margin-bottom:18px}')
    W('.eyebrow{color:var(--gold);font-size:12px;letter-spacing:2px}')
    W('h1{font-size:28px;margin:6px 0 0;font-weight:600}.stamp{color:var(--mut);font-size:12px;text-align:right}')
    W('h2{font-size:15px;color:#a7b3c7;letter-spacing:1px;margin:26px 0 10px;font-weight:600}')
    W('.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin:12px 0}')
    W('.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:14px 0 6px}')
    W('.kpi{background:#10161f;border:1px solid var(--line);border-radius:9px;padding:12px 14px}')
    W('.kpi .k{color:var(--mut);font-size:12px}.kpi .v{font-size:19px;font-weight:600;margin-top:3px;font-variant-numeric:tabular-nums}')
    W('.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:4px;background:#26313f;color:#a9b7cc;margin-left:8px;vertical-align:2px}')
    W('table{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:8px}')
    W('th,td{padding:7px 6px;border-bottom:1px solid var(--line);text-align:left}')
    W('th{color:var(--mut);font-weight:500}.num{text-align:right;font-variant-numeric:tabular-nums}')
    W('.up{color:var(--red)}.down{color:var(--green)}.mut{color:var(--mut)}')
    W('.log{font-size:12px;color:#93a0b5;font-family:Consolas,monospace;white-space:pre-wrap;line-height:1.8}')
    W('.banner{background:linear-gradient(135deg,#1a2130,#141a24);border:1px solid #2d3a4f;border-left:3px solid var(--gold);border-radius:10px;padding:14px 16px;font-size:13px;margin:0 0 6px}')
    W('.health{display:flex;gap:18px;flex-wrap:wrap;font-size:12.5px}')
    W('.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px;vertical-align:1px}')
    W('.ok{background:#3ba76a}.bad{background:#e05d5d}.warn{background:#c8963e}')
    W('.foot{color:#5b677a;font-size:11px;margin-top:26px;border-top:1px solid var(--line);padding-top:12px}')
    W('</style></head><body><div class="wrap">')
    W('<div class="top"><div><div class="eyebrow">东财掘金 · 仿真交易</div><h1>仿真盘日报 · {}</h1></div>'.format(today_s))
    W('<div class="stamp">数据 {} {}<br>{}</div></div>'.format(
        today_s, dt.datetime.now().strftime('%H:%M'), bench_txt))

    # 新口径：01 多引擎（打板主仓 + 炸板低吸试验仓） / 02 可转债高频，两盘各 100 万
    W('<div class="banner" style="border-left-color:#e6b45a">'
      '新口径：01 进攻盘改成 <b>多引擎</b>——打板主仓只做 <b>2-3 板</b>，'
      '首板只留“同板块≥3只涨停”的主线补位，最多 4 只各 18%；'
      '炸板龙头低吸试验仓最多 2 只各 8%，合计最多 6 只约 88%；'
      '0-100 情绪分决定 2/3/4 只，不是每天都打板。02 稳健盘做 '
      '<b>可转债高频 T+0</b>（120 只流动性池、突破/回踩、最多 8 只各 11%、移动止盈、20日内有赎回公告不新开、14:55 全平）。'
      '旧的红利/国债/黄金 ETF 核心+卫星规则已停用，下面账户卡里的策略描述才是现役规则。'
      '<br><b>本金重置</b>：' + reset_note() + '；重置完成前，账户卡按原口径显示。'
      '<br><b>首次运行</b>：2026-12-09 09:35。</div>')

    rg = None   # 旧 ETF 盘已停用，52 周线闸门不再适用于 01 多引擎

    if rg:
        if rg['off']:
            gate = ('沪深300 周线 {:.3f} 低于 52 周线 {:.3f}（{:.1f}%），进攻盘停手、全仓国债；'
                    '重新买权益要等周线回到 {:.3f}，还差 {:.1f}%').format(
                        rg['close'], rg['ma40'], rg['gap'] * 100, rg['ma40'], rg['need'] * 100)
        else:
            gate = '沪深300 周线 {:.3f} 高于 52 周线 {:.3f}（{:+.1f}%），进攻盘允许持有权益'.format(
                rg['close'], rg['ma40'], rg['gap'] * 100)
        W('<div class="banner">风控闸门：{}</div>'.format(gate))

    gw = None   # 旧黄金腿闸门停用
    if gw:
        if gw['off']:
            txt = ('黄金 {:.3f} 跌破 60 日线 {:.3f}（{:.1f}%），核心里的黄金腿已让给国债'
                   '（01 让 3%、02 让 9%）；收盘站回 {:.3f} 才拿回来').format(
                       gw['close'], gw['ma'], gw['gap'] * 100, gw['ma'])
        else:
            txt = '黄金 {:.3f} 站在 60 日线 {:.3f}（{:+.1f}%）之上，核心腿满配'.format(
                gw['close'], gw['ma'], gw['gap'] * 100)
        W('<div class="banner" style="border-left-color:#7c8fa8">黄金闸：{}</div>'.format(txt))

    dw = None   # 旧红利腿闸门停用
    if dw:
        if dw['off']:
            txt = ('红利低波 {:.3f} 跌破 200 日线 {:.3f}（{:.1f}%），02 稳健盘那 51% 已让给国债；'
                   '收盘站回 {:.3f}（还差 {:.1f}%）才拿回来').format(
                       dw['close'], dw['ma'], dw['gap'] * 100, dw['ma'], dw['need'] * 100)
        else:
            txt = ('红利低波 {:.3f} 站在 200 日线 {:.3f}（{:+.1f}%）之上，02 那 51% 保留；'
                   '要再跌 {:.1f}% 到 {:.3f} 才会让给国债').format(
                       dw['close'], dw['ma'], dw['gap'] * 100,
                       abs(dw['need'] * 100), dw['ma'])
        W('<div class="banner" style="border-left-color:#b06a8a">红利闸：{}</div>'.format(txt))

    # 三道闸门离翻转还有多远：任何一道进 3% 以内就先提醒，别等它发生了才反应
    gates = []
    if rg:
        gates.append(('沪深300 52 周线', abs(rg['need']), rg['off']))
    if gw:
        gates.append(('黄金 60 日线', abs(gw['ma'] / gw['close'] - 1), gw['off']))
    if dw:
        gates.append(('红利 200 日线', abs(dw['need']), dw['off']))
    if gates:
        near = min(gates, key=lambda x: x[1])
        if near[1] <= 0.03:
            W('<div class="banner" style="border-left-color:#c8963e">翻转预警：'
              '<b>{}</b> 距闸门只剩 {:.1f}%（现在是{}），下一两个交易日就可能换挡，'
              '当天 09:35 那一轮会直接按新状态算目标。</div>'.format(
                  near[0], near[1] * 100, '关闭' if near[2] else '打开'))
        else:
            W('<div class="banner" style="border-left-color:#2d3a4f;color:#93a0b5">闸门距离：'
              '{}（最近的一道 {:.1f}%，暂时不用管）。</div>'.format(
                  ' · '.join('%s %s %.1f%%' % (g[0], '关' if g[2] else '开', g[1] * 100)
                             for g in gates), near[1] * 100))

    now = dt.datetime.now()
    minutes_now = now.hour * 60 + now.minute
    is_workday = now.weekday() < 5

    def progress(name):
        st = load_json(STATE[name], {})
        if st.get('date') != today_s:
            if is_workday and minutes_now > 9 * 60 + 40:
                return ('bad', '今日未执行')
            return ('warn', '待执行')
        items = []
        if st.get('algo'):
            items.append('调仓 {}'.format(st.get('algo_at') or ''))
        elif st.get('partial'):
            # 发过单但回读没对齐，没写完成标记，13:05 会再来一次
            items.append('委托未对齐（偏差 {:.0%}）待重试'.format(st.get('partial') or 0))
        if st.get('risk'):
            items.append('巡检')
        if not items:
            return ('bad' if (is_workday and minutes_now > 14 * 60 + 50) else 'warn',
                    '今日无动作')
        tone = 'bad' if (st.get('partial') and not st.get('algo')) else 'ok'
        over = is_workday and minutes_now > 14 * 60 + 50
        _open_pos = len(st.get('positions') or {})
        if over and _open_pos:
            items.append('遗留持仓{}只'.format(_open_pos))
            tone = 'bad'
        if over and st.get('risk') and int(st.get('risk_positions') or 0) > 0:
            items.append('强平未完成')
            tone = 'bad'
        if over and not st.get('risk'):
            items.append('未巡检')
        if over and not st.get('algo'):
            items.append('未完成调仓')
        if over and (not st.get('risk') or not st.get('algo')):
            tone = 'bad'
        return ('bad' if tone == 'bad' else 'ok', '、'.join(items))

    # 健康条
    W('<div class="card"><div class="health">')
    W('<span><i class="dot {}"></i>终端服务 7001 {}</span>'.format(
        'ok' if health['port'] else 'bad', '在线' if health['port'] else '未连上'))
    W('<span><i class="dot {}"></i>守护进程 {}</span>'.format(
        'ok' if health['runner'] else 'bad', '在跑' if health['runner'] else '不在了'))
    for name in STATE:
        tone, txt = progress(name)
        W('<span><i class="dot {}"></i>{} {}</span>'.format(tone, name, txt))
    W('</div></div>')

    # 两盘本金都是 100 万（12-05 已统一），仍按收益率口径横比，方便日后加减本金
    W('<div class="card"><div class="mut" style="font-size:12px;margin-bottom:6px">'
      '两盘并列 · 口径统一为收益率（两盘本金各 100 万，加减本金后仍可横比）</div>')
    W('<table><tr><th>账户</th><th>定位</th><th class="num">本金</th><th class="num">总资产</th>'
      '<th class="num">累计收益</th><th class="num">较沪深300</th></tr>')
    for b in blocks:
        acct, snap = b['acct'], b['snap']
        if not b['readable']:
            W('<tr><td>{}</td><td class="mut">{}</td><td class="num">{}</td>'
              '<td class="num mut" colspan="3">账户未连接，读不到资金，不代表亏损</td></tr>'.format(
                  acct['name'], acct['role'], fmt_money(acct['init'])))
            continue
        excess = (b['total_ret'] - bench) if bench is not None else None
        W('<tr><td>{}</td><td class="mut">{}</td><td class="num">{}</td><td class="num">{}</td>'
          '<td class="num {}">{}</td><td class="num {}">{}</td></tr>'.format(
              acct['name'], acct['role'], fmt_money(acct['init']), fmt_money(snap['nav']),
              'up' if b['total_ret'] >= 0 else 'down', fmt_pct(b['total_ret']),
              'up' if (excess or 0) >= 0 else 'down', fmt_pct(excess) if excess is not None else '—'))
    W('</table></div>')

    for b in blocks:
        acct, snap = b['acct'], b['snap']
        total_ret = b['total_ret']
        W('<div class="card">')
        W('<div style="font-size:17px;font-weight:600">{}<span class="tag">{}</span><span class="tag">{}</span></div>'.format(
            acct['name'], acct['role'], acct['strategy']))
        W('<div class="mut" style="font-size:12px;margin-top:2px">本金 {} ｜ {} ｜ 记账起点 {}</div>'.format(
            fmt_money(acct['init']), acct['cycle'], first_day))
        if not b['readable']:
            W('<div class="mut" style="margin-top:10px">账户当前未连接，资金与持仓读不出来。'
              '到账户管理里点一下"连接"再看，这不是亏损。</div></div>')
            continue
        W('<div class="grid">')
        W('<div class="kpi"><div class="k">总资产</div><div class="v">{}</div></div>'.format(fmt_money(snap['nav'])))
        ret_label = '累计收益'
        if bench is not None:
            ret_label = '累计收益 · 较沪深300 {}'.format(fmt_pct(total_ret - bench))
        W('<div class="kpi"><div class="k">{}</div><div class="v {}">{}</div></div>'.format(
            ret_label, 'up' if total_ret >= 0 else 'down', fmt_pct(total_ret)))
        if b['day_pnl'] is None:
            W('<div class="kpi"><div class="k">今日盈亏</div><div class="v mut">首次记账</div></div>')
        else:
            W('<div class="kpi"><div class="k">今日盈亏</div><div class="v {}">{} / {}</div></div>'.format(
                'up' if b['day_pnl'] >= 0 else 'down', fmt_money(b['day_pnl']), fmt_pct(b['day_pct'])))
        W('<div class="kpi"><div class="k">可用 / 持仓市值</div><div class="v" style="font-size:15px">{} / {}</div></div>'.format(
            fmt_money(snap['available']), fmt_money(snap['market_value'])))
        W('</div>')

        if snap['positions']:
            W('<table><tr><th>标的</th><th class="num">数量</th><th class="num">成本</th><th class="num">现价</th>'
              '<th class="num">市值</th><th class="num">仓位</th><th class="num">盈亏</th></tr>')
            for r in snap['positions']:
                pl = (r['price'] / r['cost'] - 1) if r['cost'] else 0.0
                W('<tr><td>{}<div class="mut" style="font-size:10px">{}</div></td>'
                  '<td class="num">{:,.0f}</td><td class="num">{:.3f}</td><td class="num">{:.3f}</td>'
                  '<td class="num">{}</td><td class="num">{:.1f}%</td><td class="num {}">{}</td></tr>'.format(
                      r['name'], r['symbol'], r['volume'], r['cost'], r['price'],
                      fmt_money(r['value']), r['weight'] * 100, 'up' if pl >= 0 else 'down', fmt_pct(pl)))
            W('</table>')
        else:
            W('<div class="mut" style="font-size:12.5px;margin-top:10px">当前空仓</div>')

        if b['target']:
            W('<div class="mut" style="font-size:12px;margin-top:10px">最近一次目标：{}</div>'.format(
                b['target'].split('目标：')[-1]))

        if b['fills']:
            W('<div style="margin-top:14px"><div class="mut" style="font-size:11.5px;margin-bottom:2px">'
              '成交核对 · 策略发完单回读持仓得出，不是委托价</div>')
            W('<table><tr><th>时间</th><th>目标</th><th class="num">最大偏差</th>'
              '<th class="num">建仓滑点</th><th>结果</th></tr>')
            for r in b['fills']:
                tg = '、'.join('{} {:.0%}'.format(k.split('.')[-1], v)
                               for k, v in (r.get('targets') or {}).items())
                slip = r.get('slip_bp') or {}
                slip_txt = '、'.join('{} {:+.0f}bp'.format(k.split('.')[-1], v)
                                    for k, v in slip.items()) or '—'
                ok = bool(r.get('ok'))
                W('<tr><td class="mut" style="font-size:11.5px">{}</td><td style="font-size:11.5px">{}</td>'
                  '<td class="num">{:.1%}</td><td class="num">{}</td><td class="{}">{}</td></tr>'.format(
                      r.get('date', ''), tg, r.get('gap') or 0.0, slip_txt,
                      'down' if ok else 'up', '已对齐' if ok else '未对齐'))
            W('</table></div>')

        svg = curve_svg(b['series'])
        if svg:
            W('<div style="margin-top:14px"><div class="mut" style="font-size:11px;margin-bottom:4px">仿真净值</div>{}</div>'.format(svg))
        else:
            W('<div class="mut" style="font-size:11.5px;margin-top:12px">净值曲线从第二个交易日开始绘制（当前仅 {} 个点）</div>'.format(len(b['series'])))

        base, rows = mirror(snap)
        if rows:
            W('<div style="margin-top:16px"><div class="mut" style="font-size:12px;margin-bottom:4px">'
              '若按 {} 实盘照抄当前持仓（下次调仓后需重算）</div>'.format(fmt_money(REAL_BASE)))
            W('<table><tr><th>标的</th><th class="num">价格</th><th class="num">份数</th><th class="num">金额</th></tr>')
            used = 0.0
            for r in rows:
                used += r['amount']
                W('<tr><td>{}</td><td class="num">{:.3f}</td><td class="num">{:,}</td><td class="num">{:,.0f}</td></tr>'.format(
                    r['name'], r['price'], r['shares'], r['amount']))
            W('</table><div class="mut" style="font-size:11.5px;margin-top:4px">'
              '合计占用 {:,.0f} 元，剩余现金 {:,.0f} 元（按 100 份整数手）</div></div>'.format(
                  used, REAL_BASE - used))
        W('</div>')

        if b['trades']:
            W('<h2>最近一次执行轨迹</h2><div class="card"><div class="log">{}</div></div>'.format(
                '\n'.join(t.replace('<', '&lt;') for t in b['trades'])))

    # 第三个盘：03转债-ST（独立纸面盘，不占掘金仿真名额）
    try:
        cbs = load_json(os.path.join(BASE, 'cb', 'state.json'), None)
        if cbs:
            W('<h2>03转债-ST · 只做可转债（独立纸面盘 100 万，不占掘金名额）</h2>')
            W('<div class="card">')
            ret = (cbs['nav'] / cbs['capital'] - 1) * 100
            gate_on = bool(cbs.get('gate'))
            br = cbs.get('breadth', 0.0) * 100
            W('<div class="grid">')
            W('<div class="kpi"><div class="k">净值</div><div class="v">{:,.0f}</div></div>'.format(cbs['nav']))
            W('<div class="kpi"><div class="k">累计收益</div><div class="v {}">{:+.2f}%</div></div>'.format(
                'up' if ret >= 0 else 'down', ret))
            W('<div class="kpi"><div class="k">现金</div><div class="v">{:,.0f}</div></div>'.format(cbs['cash']))
            W('<div class="kpi"><div class="k">宽度 / 仓位上限</div><div class="v">{}% · {:.0f}%</div></div>'.format(
                int(round(br)), float(cbs.get('target_frac', 1.0)) * 100))
            W('</div>')
            pos = cbs.get('positions') or {}
            if pos:
                W('<table><tr><th>代码</th><th class="num">张数</th><th class="num">价格</th>'
                  '<th class="num">市值</th><th class="num">占比</th></tr>')
                for s, v in sorted(pos.items()):
                    mv = v['vol'] * v.get('px', 0)
                    W('<tr><td>{}</td><td class="num">{:,}</td><td class="num">{:.2f}</td>'
                      '<td class="num">{:,.0f}</td><td class="num">{:.1f}%</td></tr>'.format(
                          s, v['vol'], v.get('px', 0), mv, mv / max(cbs['nav'], 1) * 100))
                W('</table>')
            else:
                W('<div class="mut" style="font-size:12.5px;margin-top:10px">'
                  '当前空仓：宽度 {}% 处于底部区，按新规则应保留 60% 敞口；等待 14:50 执行器建仓。</div>'.format(int(round(br))))
            W('<div class="mut" style="font-size:11.5px;margin-top:10px">'
              '策略：95~125 低价 + 流动性倾斜前 30 只等权；宽度 &lt;25% 建 60%、25~50% 建 75%、&gt;50% 满仓；'
              '周五调仓，跌破 90 止损。回测 2019-2026 年化 6.4%、回撤 −15.2%、Calmar 0.42；'
              '2024 起样本外年化 18.2%。</div>')
            W('</div>')
    except Exception as e:
        W('<div class="mut">转债盘读取失败：{}</div>'.format(e))

    W('<div class="foot">数据来源：东财掘金仿真柜台（只读）。本页由 sim_report.py 生成，交易日 15:05 自动刷新；'
      '仿真盘只验证策略，不构成投资建议。</div>')
    W('</div></body></html>')

    with open(OUT, 'w', encoding='utf-8') as f:
        f.write('\n'.join(parts))

    print('已生成', OUT)
    for name, nav, ret, pnl, pct, ok in summary:
        if not ok:
            print('{}  未连接，资金读不到（不是亏损）'.format(name))
            continue
        print('{}  资产 {}  累计 {}'.format(name, fmt_money(nav), fmt_pct(ret)))


if __name__ == '__main__':
    main()
