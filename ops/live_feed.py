# -*- coding: utf-8 -*-
"""盘中实时数据层：东财涨停/炸板池 + 掘金实时行情。

只做数据，不下单。给 01 打板盘和 02 转债盘共用。
"""
import json
import os
import time
from datetime import datetime, date

import pandas as pd
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, 'logs')
os.makedirs(CACHE, exist_ok=True)

UA = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/124.0 Safari/537.36',
    'Referer': 'https://quote.eastmoney.com/',
}
UT = '7eea3edcaed734bea9cbfc24409ed989'
_TEMP_CACHE = {'ts': 0.0, 'day': None, 'data': None}

# v20.6/live_feed：直连会话，不吃系统/环境变量里的代理（12-16 的教训见 _get）
_DIRECT = requests.Session()
_DIRECT.trust_env = False
_DIRECT.proxies = {'http': None, 'https': None}


def _date_str(d=None):
    d = d or date.today()
    return d.strftime('%Y%m%d')


def _get(url, params, retries=3):
    """东财行情 GET。

    2026-12-16：系统代理（注册表 ProxyEnable=1 → 127.0.0.1:7890）在中午前后失效，
    requests 默认 trust_env=True 会把**所有**请求（含 push2ex 这种国内直连站）
    都送进那个死代理 → ProxyError / SSLEOFError → 01 整个下午"温度获取失败"、零交易。
    这里显式关掉 trust_env，直连，不依赖用户机器上的任何代理配置。
    """
    last = None
    for i in range(retries):
        try:
            sess = _DIRECT
            r = sess.get(url, params=params, headers=UA, timeout=10)
            if r.status_code == 200:
                return r.json()
            last = 'HTTP {}'.format(r.status_code)
        except Exception as exc:
            last = str(exc)
        time.sleep(0.4 + i * 0.4)
    raise RuntimeError('{} 请求失败: {}'.format(url, last))


def zt_pool(d=None):
    """涨停池。返回 DataFrame，字段保留东财原始命名。"""
    data = _get('https://push2ex.eastmoney.com/getTopicZTPool', {
        'ut': UT, 'dpt': 'wz.ztzt', 'Pageindex': '0', 'pagesize': '200',
        'sort': 'fbt:asc', 'date': _date_str(d),
    })
    rows = (data.get('data') or {}).get('pool') or []
    df = pd.DataFrame(rows)
    if len(df):
        for col in ('p', 'zdp', 'amount', 'ltsz', 'tshare', 'hs', 'lbc', 'fbt', 'lbt', 'fund', 'zbc'):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        df['price'] = df['p'] / 1000.0
        df['symbol'] = [symbol_from_code(str(c), int(m)) for c, m in zip(df['c'], df['m'])]
        df['name'] = df['n'].fillna('')
        df['industry'] = df['hybk'].fillna('')
    return df


def zb_pool(d=None):
    """炸板池。"""
    data = _get('https://push2ex.eastmoney.com/getTopicZBPool', {
        'ut': UT, 'dpt': 'wz.ztzt', 'Pageindex': '0', 'pagesize': '200',
        'sort': 'fbt:asc', 'date': _date_str(d),
    })
    rows = (data.get('data') or {}).get('pool') or []
    df = pd.DataFrame(rows)
    if len(df):
        for col in ('p', 'ztp', 'zdp', 'amount', 'ltsz', 'hs', 'fbt', 'zbc', 'zf'):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        df['price'] = df['p'] / 1000.0
        df['limit_price'] = df['ztp'] / 1000.0
        df['symbol'] = [symbol_from_code(str(c), int(m)) for c, m in zip(df['c'], df['m'])]
        df['name'] = df['n'].fillna('')
        df['industry'] = df['hybk'].fillna('')
    return df


def symbol_from_code(code, market=None):
    code = str(code).zfill(6)
    if market == 1 or code.startswith(('6', '5', '1', '9')):
        return 'SHSE.' + code
    return 'SZSE.' + code


def market_temperature(d=None, ttl=15):
    """盘中温度：涨停数、炸板数、封板率、连板高度、封单总额、早板占比。

    ttl 秒内复用，避免高频循环里每 5 秒都打一次东财涨停池。
    """
    day = _date_str(d)
    if (_TEMP_CACHE['day'] == day and _TEMP_CACHE['data'] is not None
            and time.time() - _TEMP_CACHE['ts'] < ttl):
        return _TEMP_CACHE['data']
    zt = zt_pool(d)
    zb = zb_pool(d)
    n_zt = len(zt)
    n_zb = len(zb)
    seal_rate = n_zt / float(n_zt + n_zb) if (n_zt + n_zb) else 0.0
    max_streak = int(zt['lbc'].max()) if n_zt and 'lbc' in zt else 0
    lianban = int((zt['lbc'] >= 2).sum()) if n_zt and 'lbc' in zt else 0
    strong = int((zt['lbc'] >= 3).sum()) if n_zt and 'lbc' in zt else 0
    fund = float(zt['fund'].sum()) if n_zt and 'fund' in zt else 0.0
    early = int((zt['fbt'] <= 100000).sum()) if n_zt and 'fbt' in zt else 0
    open_board = int((zt['zbc'] > 0).sum()) if n_zt and 'zbc' in zt else 0
    out = {
        'zt': n_zt, 'zb': n_zb, 'seal_rate': seal_rate, 'max_streak': max_streak,
        'lianban': lianban, 'strong': strong, 'fund': fund, 'early': early,
        'open_board': open_board, 'time': datetime.now().strftime('%H:%M:%S'),
        'zt_df': zt, 'zb_df': zb,
    }
    _TEMP_CACHE.update({'ts': time.time(), 'day': day, 'data': out})
    return out


def _gm():
    from gm.api import current, history_n, set_token
    token = os.environ.get('GM_TOKEN') or 'REDACTED_EMGM_TOKEN'
    set_token(token)
    return current, history_n


def stock_snapshot(symbols):
    current, _ = _gm()
    out = {}
    symbols = list(symbols)
    for i in range(0, len(symbols), 100):
        batch = symbols[i:i + 100]
        try:
            rows = current(symbols=batch)
        except Exception:
            rows = []
        for r in rows or []:
            out[r.get('symbol')] = r
    return out


def _scan_cb_files():
    """扫 data_cb2/*.csv：返回 (rows, cap)。rows=[(symbol, amt20, close, last)]。"""
    import glob
    from datetime import timedelta
    rows = []
    cap = None
    for fp in glob.glob(os.path.join(BASE, 'data_cb2', '*.csv')):
        try:
            d = pd.read_csv(fp, usecols=['symbol', 'close', 'amount', 'eob'])
            if len(d) < 80:
                continue
            last = pd.to_datetime(d['eob'].iloc[-1]).date()
            if cap is None or last > cap:
                cap = last
            close = float(d['close'].iloc[-1])
            amt20 = float(d['amount'].tail(20).mean())
            # 2026-12-11：上限 180→260。原先 >180 直接剔除，导致实盘池从来不含
            # 高价转债，02 策略把 PRICE_MAX 调到 250 也不会生效（选不到）。
            # 实际选股闸门仍在策略侧（PRICE_MIN/PRICE_MAX），这里只负责给足候选。
            if close < 80 or close > 260 or amt20 < 2e7:
                continue
            rows.append((str(d['symbol'].iloc[-1]), amt20, close, last))
        except Exception:
            continue
    if cap is not None:
        # 12-18：过期门槛改为相对「数据自身的最新日」——退市/长期停牌的旧文件照样剔除，
        # 但不会再因为数据源整体滞后（data_cb2 停在 12-07）把全部 556 只筛光。
        cut = cap - timedelta(days=10)
        rows = [r for r in rows if r[3] >= cut]
    return rows, cap


def cb_universe(max_n=120):
    """从本地日线里挑仍在交易、流动性够的转债。

    12-18 事故：data_cb2 停在 12-07（pull_cb_all 的 end_time 写死且遇已有文件就 skip），
    原口径「最后日期 < 今天-10 天就丢」在 12-18 把 556 只全筛掉 → 02 池子 0 只、全天无数据。
    现在：① 过期门槛相对数据自身最新日（见 _scan_cb_files）；
          ② 数据整体超过 3 个自然日没更新，先调 refresh_cb_daily 增量刷新再扫；
          ③ 空池子不写缓存（避免把 [] 落盘后 1 小时内反复命中空池）。
    """
    path = os.path.join(CACHE, 'cb_universe.json')
    try:
        if os.path.exists(path) and time.time() - os.path.getmtime(path) < 3600:
            with open(path, 'r', encoding='utf-8') as fh:
                cached = json.load(fh)
            if cached:
                return cached[:max_n]
    except Exception:
        pass
    rows, cap = _scan_cb_files()
    if cap is None or (date.today() - cap).days > 3:
        try:
            import refresh_cb_daily
            refresh_cb_daily.refresh(quiet=True)
            rows, cap = _scan_cb_files()
        except Exception:
            pass
    rows.sort(key=lambda x: -x[1])
    syms = [r[0] for r in rows]          # 缓存全量，截断放到读取侧
    if syms:
        try:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(syms, fh, ensure_ascii=False)
        except Exception:
            pass
    return syms[:max_n]


def cb_snapshot(symbols=None):
    symbols = symbols or cb_universe()
    current, _ = _gm()
    out = {}
    for i in range(0, len(symbols), 80):
        batch = symbols[i:i + 80]
        try:
            rows = current(symbols=batch)
        except Exception:
            rows = []
        for r in rows or []:
            out[r.get('symbol')] = r
    return out


def cb_bars(symbol, count=48, freq='300s'):
    _, history_n = _gm()
    try:
        return history_n(symbol=symbol, frequency=freq, count=count,
                         fields='open,high,low,close,volume,amount,eob', df=True)
    except Exception:
        return None


def index_snapshot(symbol='SHSE.510300'):
    current, _ = _gm()
    try:
        rows = current(symbols=symbol)
        return rows[0] if rows else {}
    except Exception:
        return {}


def quote_age(quote):
    """快照延迟（秒）。掘金 current 的 created_at 带时区；取不到返回 None。"""
    ts = (quote or {}).get('created_at')
    if not ts:
        return None
    try:
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return max(0.0, (datetime.now(ts.tzinfo) - ts).total_seconds())
    except Exception:
        return None


def order_book_imbalance(quote):
    """五档买卖量失衡，顶档加权（最优报价贡献最高）。

    深交所限价指令簿研究：最优报价的订单行为对价格冲击贡献最高，
    2~5 档平均只有最优档的一半左右。因此不再把五档简单相加。
    """
    book = (quote or {}).get('quotes') or []
    weights = (1.0, 0.60, 0.40, 0.25, 0.15)
    bid = 0.0
    ask = 0.0
    for i, level in enumerate(book[:5]):
        w = weights[i] if i < len(weights) else 0.10
        bid += float(level.get('bid_v') or 0) * w
        ask += float(level.get('ask_v') or 0) * w
    total = bid + ask
    return (bid - ask) / total if total > 0 else 0.0


if __name__ == '__main__':
    t = market_temperature()
    print({k: v for k, v in t.items() if not k.endswith('_df')})
    print('cb universe', len(cb_universe()))
    print('sample', cb_universe()[:5])
