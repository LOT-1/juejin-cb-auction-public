# -*- coding: utf-8 -*-
"""v1.6 影子检验自动采集器。

冻结依据：research/v30/PREREGISTRATION_v1_6.md
修正说明：research/v30/AMENDMENT_01_20261221.md（仅将 2026-12-21 失效日顺延补足
40 个有效交易日，不改变任何变体或判定阈值）

每个交易日 15:40 之后运行：
  1. 读取当日 02 策略状态快照（uni 特征、竞价委托、当日竞价成交）；
  2. 抓取全部候选券的新浪 1 分钟 K 线，取 09:31 首根 open 作为 09:25 集合竞价
     真实开盘价，记录 09:31 / 10:15 / 10:30 / 收盘价；
  3. 复算 V0/V1/V2/V3 四个冻结变体的选券与 10bp 双边净收益；
  4. 追加一行到 daily.csv，并把逐券原始记录保存到 raw/YYYY-MM-DD.json。

只使用标准库；不写入任何账户、密钥、手机号等敏感字段。
缺失数据按预注册记为无效日，不补造、不延窗追显著。
"""
import argparse
import concurrent.futures
import csv
import datetime as _dt
import json
import math
import os
import random
import re
import sys
import time
import urllib.request

# ---- 冻结参数（与预注册一致） ----
GAP_LO = -0.060
GAP_HI = -0.002
RET1_FLOOR = -0.05
TOP_N = 5
COST = 0.0010                 # 10bp 双边基准（小数）
RRST_ON = True
RRST_GAMMA = 0.30
RRST_K = 3
RRST_LAMBDA = 0.01
W_V0 = (0.4, 0.4, 0.2)
W_V1 = (0.5, 0.3, 0.2)
TARGET_VALID_DAYS = 40
TARGET_CANDIDATE_BOND_DAYS = 600   # 预注册 §1：有效日不足 40 或候选券日不足 600 时顺延

KNOWN_INVALID = {
    '2026-12-21': (
        '生产 v21.6 定盘新鲜度缺陷：09:25 选券把未刷新的昨日 open 当成今日开盘，'
        '预注册“沿用生产选券”口径失效；当日数据只作审计，不计入有效窗口'
        '（见 research/v30/AMENDMENT_01_20261221.md）'
    )
}

CSV_FIELDS = [
    'date', 'status', 'invalid_reason',
    'n_uni', 'n_no_trade', 'n_late_open', 'n_fetch_error', 'n_pool',
    'n_picks_v0', 'gross_v0_pct', 'net_v0_pct',
    'n_picks_v1', 'gross_v1_pct', 'net_v1_pct',
    'n_picks_v2', 'gross_v2_pct', 'net_v2_pct',
    'n_picks_v3', 'gross_v3_pct', 'net_v3_pct',
    'prod_n_orders', 'prod_n_filled', 'prod_match_v0', 'prod_order_syms',
    'actual_n_trades', 'actual_mean_ret_pct',
    'collect_time',
]

META = {
    'protocol': 'research/v30/PREREGISTRATION_v1_6.md',
    'amendment': 'research/v30/AMENDMENT_01_20261221.md',
    'start_date': '2026-12-21',
    'target_valid_days': TARGET_VALID_DAYS,
    'target_candidate_bond_days': TARGET_CANDIDATE_BOND_DAYS,
    'cost_bps_round_trip': 10,
    'cost_sensitivity_bps': [5, 10, 15],
    'variants': {
        'V0': {'weights': [0.4, 0.4, 0.2], 'rrst': [0.30, 3, 0.01], 'top_n': 5,
               'exit': '10:30'},
        'V1': {'weights': [0.5, 0.3, 0.2], 'rrst': [0.30, 3, 0.01], 'top_n': 5,
               'exit': '10:30'},
        'V2': {'select': 'same as V0', 'exit': '09:31 if 09:31/open-1 < -0.5% else 10:30'},
        'V3': {'select': 'pure deep gap z + RRST', 'rrst': [0.30, 3, 0.01], 'top_n': 5,
               'exit': '10:30'},
    },
    'price_source': 'Sina 1-minute K-line; 09:25 auction open = first 09:31 bar open',
    'script': 'shadow_v16_collect.py v1.0',
}


_LOG_PATH = [None]


def _log(msg):
    line = '[%s] %s' % (_dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), msg)
    # pythonw.exe 下 sys.stdout 可能为 None：写日志文件优先，控制台输出容错
    if _LOG_PATH[0]:
        try:
            with open(_LOG_PATH[0], 'a', encoding='utf-8') as fh:
                fh.write(line + '\n')
        except Exception:
            pass
    try:
        if sys.stdout is not None:
            print(line)
            sys.stdout.flush()
    except Exception:
        pass


def _default_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _atomic_write(path, text):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)
    os.replace(tmp, path)


def _load_json(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def _sina_code(sym):
    s = str(sym).upper()
    num = s.split('.')[-1]
    if s.startswith('SHSE.'):
        return 'sh' + num
    if s.startswith('SZSE.'):
        return 'sz' + num
    if s.startswith('SH') and num.isdigit():
        return 'sh' + num
    if s.startswith('SZ') and num.isdigit():
        return 'sz' + num
    return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_get(url, timeout=12):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Referer': 'https://finance.sina.com.cn/',
    })
    return _OPENER.open(req, timeout=timeout).read().decode('utf-8', 'ignore')


def _parse_jsonp(txt):
    m = re.search(r'=\s*\((.*)\)\s*;?\s*$', txt or '', re.S)
    if not m:
        raise ValueError('bad jsonp')
    body = m.group(1).strip()
    if body in ('', 'null'):
        return []
    return json.loads(body)


def _fetch_1m(sym, date_str, retries=2):
    code = _sina_code(sym)
    if not code:
        return {'ok': False, 'error': 'bad_symbol', 'bars': []}
    url = ('https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_=/'
           'CN_MarketDataService.getKLineData?symbol=' + code + '&scale=1&ma=no&datalen=320')
    last = ''
    for attempt in range(retries + 1):
        try:
            data = _parse_jsonp(_http_get(url))
            bars = [b for b in (data or []) if str(b.get('day', '')).startswith(date_str)]
            return {'ok': True, 'error': '', 'bars': bars}
        except Exception as exc:
            last = '%s: %s' % (type(exc).__name__, exc)
            if attempt < retries:
                time.sleep(0.8 + 1.2 * attempt + random.random() * 0.4)
    return {'ok': False, 'error': last, 'bars': []}


def _num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else 0.0
    except Exception:
        return 0.0


def _bars_to_prices(resp, date_str):
    out = {'fetch_ok': bool(resp.get('ok')), 'fetch_error': resp.get('error', ''),
           'no_trade': False, 'first_bar': '', 'n_bars': 0,
           'open_0925': None, 'p_0931': None, 'p_1015': None,
           'p_1030': None, 'close': None}
    if not resp.get('ok'):
        return out
    bars = sorted(resp.get('bars') or [], key=lambda b: str(b.get('day', '')))
    out['n_bars'] = len(bars)
    if not bars:
        out['no_trade'] = True
        return out
    first_t = str(bars[0].get('day', ''))[11:19]
    out['first_bar'] = first_t
    if first_t <= '09:31:00':
        o = _num(bars[0].get('open'))
        out['open_0925'] = o if o > 0 else None
    # 分钟 bar 的 close 是该分钟末价格；09:31 即首分钟收盘
    def close_at(hms):
        pick = None
        for b in bars:
            t = str(b.get('day', ''))[11:19]
            if '09:30:00' <= t <= hms:
                pick = _num(b.get('close'))
        return pick if pick and pick > 0 else None

    out['p_0931'] = close_at('09:31:00')
    out['p_1015'] = close_at('10:15:00')
    out['p_1030'] = close_at('10:30:00')
    out['close'] = close_at('15:00:00')
    return out


def _is_trading_day_sina(date_str):
    """用上证指数日线确认今天是否交易日（收盘后可用）。"""
    url = ('https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_=/'
           'CN_MarketDataService.getKLineData?symbol=sh000001&scale=240&ma=no&datalen=6')
    try:
        data = _parse_jsonp(_http_get(url))
        return any(str(b.get('day', '')).startswith(date_str) for b in (data or []))
    except Exception as exc:
        _log('交易日校验失败（按非交易日处理，等待下次运行）：%s' % exc)
        return None


# ---- 与生产 main.py v21.5/v21.6 完全一致的评分代码 ----
def _zrow_sample(a):
    n = len(a)
    if n < 2:
        return [0.0] * n
    m = sum(a) / float(n)
    var = sum((x - m) ** 2 for x in a) / float(n - 1)
    if var <= 1e-24:
        return [0.0] * n
    sd = var ** 0.5
    return [(x - m) / sd for x in a]


def _avg_ranks(vals):
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    out = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        r = (i + j) / 2.0 + 1.0
        for t in range(i, j + 1):
            out[order[t]] = r
        i = j + 1
    return out


def _ridge_solve(Xc, y, lam):
    n = len(Xc)
    p = len(Xc[0]) if n else 0
    A = [[0.0] * p for _ in range(p)]
    b = [0.0] * p
    for r in range(n):
        xr = Xc[r]
        yr = y[r]
        for a in range(p):
            xa = xr[a]
            b[a] += xa * yr
            for c in range(a, p):
                A[a][c] += xa * xr[c]
    M = []
    for a in range(p):
        for c in range(a):
            A[a][c] = A[c][a]
        A[a][a] += lam
        M.append(A[a][:] + [b[a]])
    for col in range(p):
        piv = col
        for r in range(col + 1, p):
            if abs(M[r][col]) > abs(M[piv][col]):
                piv = r
        if abs(M[piv][col]) < 1e-15:
            return None
        if piv != col:
            M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for r in range(col + 1, p):
            fac = M[r][col] / pv
            if fac:
                for c in range(col, p + 1):
                    M[r][c] -= fac * M[col][c]
    beta = [0.0] * p
    for r in range(p - 1, -1, -1):
        s = M[r][p] - sum(M[r][c] * beta[c] for c in range(r + 1, p))
        beta[r] = s / M[r][r]
    return beta


def _rrst_neutral(f, rows, uni):
    if not RRST_ON or len(f) < 2:
        return list(f)
    n = len(f)
    vols = [float((uni.get(s) or {}).get('vol20') or 0.0) for s, _ in rows]
    valid = sorted(v for v in vols if v > 0)
    if not valid:
        return list(f)
    med = valid[len(valid) // 2]
    vols = [v if v > 0 else med for v in vols]
    zlv = _zrow_sample([math.log(max(v * 100.0, 0.05)) for v in vols])
    cols = [zlv, [x * x for x in zlv]]
    moms = [float((uni.get(s) or {}).get('mom5') or 0.0) for s, _ in rows]
    cols.append(_zrow_sample(_avg_ranks(moms)))
    facs, has_any = [], False
    for s, _ in rows:
        b = (uni.get(s) or {}).get('fac')
        if isinstance(b, (list, tuple)) and len(b) >= 1:
            has_any = True
            facs.append([float(b[j]) if j < len(b) and b[j] is not None else 0.0
                         for j in range(RRST_K)])
        else:
            facs.append([0.0] * RRST_K)
    if has_any:
        for j in range(RRST_K):
            cols.append(_zrow_sample([facs[r][j] for r in range(n)]))
    p = len(cols)
    means = [sum(cols[a]) / float(n) for a in range(p)]
    Xc = [[cols[a][r] - means[a] for a in range(p)] for r in range(n)]
    fv = [float(x) for x in f]
    beta = _ridge_solve(Xc, fv, RRST_LAMBDA)
    if beta is None:
        return list(f)
    res = [fv[r] - sum(Xc[r][a] * beta[a] for a in range(p)) for r in range(n)]
    zf, zr = _zrow_sample(fv), _zrow_sample(res)
    g = RRST_GAMMA
    out = [(1.0 - g) * zf[r] + g * zr[r] for r in range(n)]
    if not any(abs(x) > 1e-15 for x in out):
        return list(f)
    return out


def _composite_scores(rows, uni, weights):
    if len(rows) <= 1:
        return [(s, 0.0) for s, _ in rows]

    def zs(a):
        m = sum(a) / len(a)
        sd = (sum((x - m) ** 2 for x in a) / len(a)) ** 0.5
        return [(x - m) / sd if sd > 1e-12 else 0.0 for x in a]

    gaps = [-float(g) for _, g in rows]
    moms = [float((uni.get(s) or {}).get('mom5') or 0.0) for s, _ in rows]
    amts = [float((uni.get(s) or {}).get('amt20') or 0.0) for s, _ in rows]
    zg, zm, za = zs(gaps), zs(moms), zs(amts)
    wg, wm, wa = weights
    f = [wg * zg[i] + wm * zm[i] + wa * za[i] for i in range(len(rows))]
    try:
        sc = _rrst_neutral(f, rows, uni)
    except Exception:
        sc = f
    out = [(rows[i][0], sc[i]) for i in range(len(rows))]
    out.sort(key=lambda x: -x[1])
    return out


def _deep_scores(rows, uni):
    if len(rows) <= 1:
        return [(s, 0.0) for s, _ in rows]
    f = [-float(g) for _, g in rows]
    try:
        sc = _rrst_neutral(f, rows, uni)
    except Exception:
        sc = f
    out = [(rows[i][0], sc[i]) for i in range(len(rows))]
    out.sort(key=lambda x: -x[1])
    return out


def _ret_pct(entry, exit_px):
    if not entry or not exit_px or entry <= 0 or exit_px <= 0:
        return None
    return (exit_px / entry - 1.0) * 100.0


def _eval_variant(picks, prices, cost=COST, early_exit=False):
    """picks: [(sym, gap, score)]；返回组合等权当日毛/净收益（百分点）。"""
    details = []
    for sym, gap, score in picks:
        p = prices.get(sym) or {}
        entry = p.get('open_0925')
        exit_px = p.get('p_1030')
        rule = '10:30'
        if early_exit:
            p31 = p.get('p_0931')
            if entry and p31 and (p31 / entry - 1.0) < -0.005:
                exit_px = p31
                rule = '09:31_weak'
        gross = _ret_pct(entry, exit_px)
        net = (gross - cost * 100.0) if gross is not None else None
        details.append({
            'symbol': sym, 'gap_pct': round(gap * 100.0, 4),
            'score': round(float(score), 6), 'exit_rule': rule,
            'entry_px': entry, 'exit_px': exit_px,
            'gross_pct': None if gross is None else round(gross, 4),
            'net_pct': None if net is None else round(net, 4),
        })
    gs = [d['gross_pct'] for d in details if d['gross_pct'] is not None]
    ns = [d['net_pct'] for d in details if d['net_pct'] is not None]
    if len(gs) != len(details) or not details:
        return {'picks': details, 'n': len(details), 'complete': False,
                'gross_pct': None, 'net_pct': None}
    return {
        'picks': details, 'n': len(details), 'complete': True,
        'gross_pct': round(sum(gs) / len(gs), 4),
        'net_pct': round(sum(ns) / len(ns), 4),
    }


def _sanitize_orders(orders):
    out = {}
    if not isinstance(orders, dict):
        return out
    for sym, o in orders.items():
        if not isinstance(o, dict):
            continue
        out[sym] = {k: o.get(k) for k in
                    ('limit', 'weight', 'volume', 'pre_close', 'ind_gap', 'sent_at')
                    if k in o}
    return out


def _sanitize_trades(trades, date_str):
    out = []
    for t in (trades or []):
        if not isinstance(t, dict) or str(t.get('date')) != date_str:
            continue
        if t.get('module') != 'auction':
            continue
        out.append({k: t.get(k) for k in ('date', 'symbol', 'module', 'entry', 'exit', 'ret', 'reason')})
    return out


def _read_daily(path):
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8', newline='') as fh:
        return list(csv.DictReader(fh))


def _write_daily(path, rows):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as fh:
        wr = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction='ignore')
        wr.writeheader()
        for r in rows:
            wr.writerow({k: r.get(k, '') for k in CSV_FIELDS})
    os.replace(tmp, path)


def _upsert_row(path, row):
    rows = _read_daily(path)
    rows = [r for r in rows if r.get('date') != row.get('date')]
    rows.append(row)
    rows.sort(key=lambda r: r.get('date', ''))
    _write_daily(path, rows)


def _blank_row(date_str, status, reason, now_str, **kw):
    r = {k: '' for k in CSV_FIELDS}
    r.update({'date': date_str, 'status': status, 'invalid_reason': reason,
              'collect_time': now_str})
    r.update(kw)
    return r


def main():
    ap = argparse.ArgumentParser(description='v1.6 shadow test collector (frozen protocol)')
    root = _default_root()
    ap.add_argument('--state', default=os.path.join(root, 'logs', 'cb2_v14_state.json'))
    ap.add_argument('--out', default=os.path.join(root, 'research', 'shadow_v16'))
    ap.add_argument('--date', default='')
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--dry-run', action='store_true', help='抓取并计算，但不写入正式 daily.csv/meta.json')
    ap.add_argument('--force', action='store_true', help='忽略已有当日记录重新采集')
    ap.add_argument('--max-symbols', type=int, default=0, help='调试用：只抓前 N 只')
    args = ap.parse_args()

    now = _dt.datetime.now()
    now_str = now.strftime('%Y-%m-%d %H:%M:%S')
    date_str = args.date or now.strftime('%Y-%m-%d')
    out_dir = os.path.join(args.out, 'dryrun') if args.dry_run else args.out
    daily_path = os.path.join(out_dir, 'daily.csv')
    raw_dir = os.path.join(out_dir, 'raw')
    if not args.dry_run:
        if not os.path.isdir(out_dir):
            os.makedirs(out_dir)
        _LOG_PATH[0] = os.path.join(out_dir, 'collector.log')
        if os.path.exists(os.path.join(out_dir, 'COMPLETE.txt')) and not args.force:
            _log('目标 %d 个有效交易日已完成（COMPLETE.txt），停止采集，保持固定窗口' % TARGET_VALID_DAYS)
            return 0

    if not os.path.exists(args.state):
        _log('状态文件不存在：%s' % args.state)
        if not args.dry_run:
            # 无法确认交易日，不写无效记录，交给次日排查
            return 2
        return 2
    state = _load_json(args.state)
    state_date = str(state.get('date') or '')
    _log('date=%s state_date=%s state=%s' % (date_str, state_date, args.state))

    if not args.dry_run:
        if not os.path.exists(os.path.join(out_dir, 'meta.json')):
            _atomic_write(os.path.join(out_dir, 'meta.json'),
                          json.dumps(META, ensure_ascii=False, indent=2) + '\n')
        old_rows = _read_daily(daily_path)
        old = [r for r in old_rows if r.get('date') == date_str]
        if old and not args.force and old[0].get('status') == 'valid':
            _log('%s 已有 valid 记录，幂等跳过' % date_str)
            return 0

    if state_date != date_str:
        # 可能是周末/节假日，或生产当天没跑。用上证指数日线判定交易日。
        if args.dry_run:
            _log('dry-run 状态日期与目标日期不一致，仍继续按 state 的 uni 计算（仅供调试）')
        else:
            is_td = _is_trading_day_sina(date_str)
            if is_td is True:
                row = _blank_row(date_str, 'invalid', '交易日但状态快照未更新到当日（生产未运行或状态缺失）', now_str)
                _upsert_row(daily_path, row)
                _log('写入 invalid：交易日状态快照缺失')
            else:
                _log('非交易日或无法确认交易日，未写记录')
        if not args.dry_run:
            return 0

    uni = state.get('uni') or {}
    if not isinstance(uni, dict) or not uni:
        if not args.dry_run:
            _upsert_row(daily_path, _blank_row(date_str, 'invalid', '状态快照无 uni 候选池', now_str))
        _log('uni 为空，终止')
        return 1 if args.dry_run else 0
    syms = list(uni.keys())
    fetch_syms = syms[:args.max_symbols] if args.max_symbols else syms
    _log('候选池 %d 只，开始抓取 1 分钟线（workers=%d）' % (len(fetch_syms), args.workers))

    responses = {}
    t0 = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(_fetch_1m, s, date_str): s for s in fetch_syms}
        done_n = 0
        for fut in concurrent.futures.as_completed(futs):
            s = futs[fut]
            try:
                responses[s] = fut.result()
            except Exception as exc:
                responses[s] = {'ok': False, 'error': '%s: %s' % (type(exc).__name__, exc), 'bars': []}
            done_n += 1
            if done_n % 40 == 0:
                _log('抓取进度 %d/%d，累计 %.1fs' % (done_n, len(fetch_syms), time.time() - t0))

    # 对失败项串行补抓一轮，降低限流误判
    failed = [s for s, r in responses.items() if not r.get('ok')]
    if failed:
        _log('首轮失败 %d 只，串行补抓...' % len(failed))
        for s in failed:
            time.sleep(0.35)
            responses[s] = _fetch_1m(s, date_str, retries=2)

    prices = {s: _bars_to_prices(responses.get(s) or {'ok': False, 'error': 'no_response', 'bars': []}, date_str)
              for s in fetch_syms}
    n_fetch_error = sum(1 for p in prices.values() if not p['fetch_ok'])
    n_no_trade = sum(1 for p in prices.values() if p['fetch_ok'] and p['no_trade'])
    n_late_open = sum(1 for p in prices.values()
                      if p['fetch_ok'] and not p['no_trade'] and p['open_0925'] is None)

    # 构造跳空候选池（与生产 _plan 相同过滤；生产已在外层筛过 pre_close/amt20/ret1 等）
    rows = []
    n_pool = 0
    for sym, u in uni.items():
        p = prices.get(sym)
        if not p or not p.get('open_0925'):
            continue
        pc = _num((u or {}).get('pre_close'))
        if pc <= 0 or not (0.5 * pc <= p['open_0925'] <= 2.0 * pc):
            continue
        gap = p['open_0925'] / pc - 1.0
        ret1 = _num((u or {}).get('ret1'))
        if (GAP_LO - 1e-9 <= gap <= GAP_HI + 1e-9) and ret1 >= RET1_FLOOR - 1e-9:
            rows.append((sym, gap))
    n_pool = len(rows)

    # 变体选券
    rk0 = _composite_scores(rows, uni, W_V0)
    rk1 = _composite_scores(rows, uni, W_V1)
    rk3 = _deep_scores(rows, uni)
    gap_of = dict(rows)
    picks0 = [(s, gap_of.get(s, 0.0), sc) for s, sc in rk0[:TOP_N]]
    picks1 = [(s, gap_of.get(s, 0.0), sc) for s, sc in rk1[:TOP_N]]
    picks3 = [(s, gap_of.get(s, 0.0), sc) for s, sc in rk3[:TOP_N]]

    ev0 = _eval_variant(picks0, prices)
    ev1 = _eval_variant(picks1, prices)
    ev2 = _eval_variant(picks0, prices, early_exit=True)
    ev3 = _eval_variant(picks3, prices)

    # 生产实际委托/成交（仅白名单字段）
    auc = state.get('auction') or {}
    prod_orders = _sanitize_orders(auc.get('orders') or {})
    prod_syms = sorted((auc.get('orders') or {}).keys())
    prod_match = (prod_syms == sorted(s for s, _, _ in picks0))
    trades_today = _sanitize_trades(state.get('trades') or [], date_str)
    trades_ret = [_num(t.get('ret')) * 100.0 for t in trades_today if t.get('ret') is not None]
    actual_mean_ret = round(sum(trades_ret) / len(trades_ret), 4) if trades_ret else ''

    # 有效性判定（预注册 §4）
    invalid_reasons = []
    if date_str in KNOWN_INVALID:
        invalid_reasons.append(KNOWN_INVALID[date_str])
    if n_fetch_error > 0:
        invalid_reasons.append('有 %d 只候选券 1 分钟线抓取失败' % n_fetch_error)
    if args.max_symbols and args.max_symbols < len(syms):
        invalid_reasons.append('调试模式只抓取前 %d 只（非完整样本）' % args.max_symbols)
    # 只有被选中券的退出分钟缺失才使该变体/当日无效；任何被选券缺 09:31/10:30 即无效
    req_syms = set(s for s, _, _ in (picks0 + picks1 + picks3))
    missing_exit = []
    for s in sorted(req_syms):
        p = prices.get(s) or {}
        if not p.get('open_0925') or not p.get('p_0931') or not p.get('p_1030') or not p.get('close'):
            missing_exit.append(s)
    if missing_exit:
        invalid_reasons.append('被选券缺少 09:31/10:30/收盘分钟价：%s' % ','.join(missing_exit))
    if not ev0.get('complete') or not ev1.get('complete') or not ev2.get('complete') or not ev3.get('complete'):
        invalid_reasons.append('变体退出价不完整')
    # 若生产有委托而对应券行情缺失（非 no_trade），同样无效
    missing_prod = [s for s in prod_syms
                    if s not in prices or (prices.get(s) and not prices.get(s).get('fetch_ok'))
                    or not (prices.get(s) or {}).get('open_0925')]
    if missing_prod:
        invalid_reasons.append('生产委托券行情缺失：%s' % ','.join(missing_prod))

    status = 'invalid' if invalid_reasons else 'valid'
    reason = '；'.join(invalid_reasons)

    # 原始记录（永远保存，含必填行信息，方便审计与复算）
    raw_doc = {
        'date': date_str,
        'collect_time': now_str,
        'status': status,
        'invalid_reason': reason,
        'known_issue': date_str in KNOWN_INVALID,
        'uni': uni,
        'prices': prices,
        'auction': {
            'mode': auc.get('mode'), 'plan_b': auc.get('plan_b'),
            'done': auc.get('done'), 'filled': auc.get('filled'),
            'orders': prod_orders,
        },
        'trades_auction_today': trades_today,
        'computed': {
            'n_pool': n_pool,
            'rows': [{'symbol': s, 'gap_pct': round(g * 100.0, 4)} for s, g in rows],
            'v0': ev0, 'v1': ev1, 'v2': ev2, 'v3': ev3,
            'prod_match_v0': prod_match,
        },
    }
    if args.dry_run:
        raw_path = os.path.join(raw_dir, '%s_%s.json' % (date_str, now.strftime('%H%M%S')))
    else:
        raw_path = os.path.join(raw_dir, '%s.json' % date_str)
    _atomic_write(raw_path, json.dumps(raw_doc, ensure_ascii=False, indent=1) + '\n')
    _log('原始记录写入 %s' % raw_path)

    row = _blank_row(date_str, status, reason, now_str)
    if status == 'valid':
        row.update({
            'n_uni': len(syms),
            'n_no_trade': n_no_trade, 'n_late_open': n_late_open,
            'n_fetch_error': n_fetch_error, 'n_pool': n_pool,
            'n_picks_v0': ev0['n'], 'gross_v0_pct': ev0['gross_pct'], 'net_v0_pct': ev0['net_pct'],
            'n_picks_v1': ev1['n'], 'gross_v1_pct': ev1['gross_pct'], 'net_v1_pct': ev1['net_pct'],
            'n_picks_v2': ev2['n'], 'gross_v2_pct': ev2['gross_pct'], 'net_v2_pct': ev2['net_pct'],
            'n_picks_v3': ev3['n'], 'gross_v3_pct': ev3['gross_pct'], 'net_v3_pct': ev3['net_pct'],
            'prod_n_orders': len(prod_syms), 'prod_n_filled': auc.get('filled', ''),
            'prod_match_v0': 1 if prod_match else 0,
            'prod_order_syms': ','.join(prod_syms),
            'actual_n_trades': len(trades_today), 'actual_mean_ret_pct': actual_mean_ret,
        })
    else:
        # 逐券计数仍保留，便于诊断；收益字段留空避免误聚合
        row.update({
            'n_uni': len(syms), 'n_no_trade': n_no_trade, 'n_late_open': n_late_open,
            'n_fetch_error': n_fetch_error, 'n_pool': n_pool,
            'prod_n_orders': len(prod_syms), 'prod_n_filled': auc.get('filled', ''),
            'prod_match_v0': 1 if prod_match else 0,
            'prod_order_syms': ','.join(prod_syms),
            'actual_n_trades': len(trades_today), 'actual_mean_ret_pct': actual_mean_ret,
        })

    if not args.dry_run:
        _upsert_row(daily_path, row)
        rows_now = _read_daily(daily_path)
        n_valid = sum(1 for r in rows_now if r.get('status') == 'valid')
        n_pool_valid = 0
        for r in rows_now:
            if r.get('status') == 'valid':
                try:
                    n_pool_valid += int(float(r.get('n_pool') or 0))
                except Exception:
                    pass
        _log('daily.csv 更新：%s | 有效 %d / 目标 %d | 候选券日 %d / 目标 %d' % (
            status, n_valid, TARGET_VALID_DAYS, n_pool_valid, TARGET_CANDIDATE_BOND_DAYS))
        done_path = os.path.join(out_dir, 'COMPLETE.txt')
        if (n_valid >= TARGET_VALID_DAYS and n_pool_valid >= TARGET_CANDIDATE_BOND_DAYS):
            if not os.path.exists(done_path):
                _atomic_write(done_path, 'valid_days=%d candidate_bond_days=%d completed_at=%s\n' % (
                    n_valid, n_pool_valid, now_str))
        elif n_valid >= TARGET_VALID_DAYS and not os.path.exists(done_path):
            _log('有效日已达 %d，但候选券日 %d < %d，按预注册 §1 继续采集' % (
                n_valid, n_pool_valid, TARGET_CANDIDATE_BOND_DAYS))
    else:
        _log('DRY-RUN status=%s reason=%s pool=%d picks V0=%d V1=%d V3=%d' % (
            status, reason, n_pool, ev0['n'], ev1['n'], ev3['n']))
        for name, ev in [('V0', ev0), ('V1', ev1), ('V2', ev2), ('V3', ev3)]:
            _log('%s gross=%s net=%s picks=%s' % (
                name, ev.get('gross_pct'), ev.get('net_pct'),
                ','.join('%s(%.2f%%,%.2f)' % (d['symbol'], d['gap_pct'], d['net_pct'] or 0.0)
                         for d in ev.get('picks', []))))
    return 0


if __name__ == '__main__':
    sys.exit(main())