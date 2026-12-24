# coding=utf-8
"""zzshare 事件、情绪与财务数据适配层。

所有规范化输出统一为：金额元、成交量股、换手率百分比、收益率百分比。
涨停池保留封板与炸板标记；默认剔除 next_* 未来字段。
财务 PIT 默认只使用观察日之前已披露的记录，并将原始快照落盘。
"""
from __future__ import print_function

import argparse
import hashlib
import io
import json
import os
import sys
import time
from datetime import datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SNAPSHOT_DIR = os.path.join(
    os.path.dirname(HERE), 'research', 'zzshare', 'snapshots')
RET_GAP_FLAG_PP = 0.05


def library_version():
    try:
        from importlib.metadata import version
        return version('zzshare')
    except Exception:
        return 'unknown'


def make_api(token=None, timeout=20):
    from zzshare.client import DataApi
    if token is None:
        token = os.environ.get('ZZSHARE_TOKEN', '')
    return DataApi(token=token, timeout=timeout)


def _now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def _records(obj):
    if obj is None:
        return []
    if isinstance(obj, pd.DataFrame):
        return obj.to_dict('records')
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        return [obj]
    return []


def _frame(obj):
    if isinstance(obj, pd.DataFrame):
        return obj.copy()
    return pd.DataFrame(_records(obj))


def _date_text(series):
    s = series.astype(str).str.slice(0, 10).str.replace('-', '', regex=False)
    return pd.to_datetime(s, format='%Y%m%d', errors='coerce').dt.strftime('%Y-%m-%d')


def _num(df, col):
    if col not in df.columns:
        return pd.Series(index=df.index, dtype='float64')
    return pd.to_numeric(df[col], errors='coerce')


def normalize_daily(df):
    if df is None or len(df) == 0:
        return pd.DataFrame()
    out = df.copy()
    out.columns = [str(c) for c in out.columns]
    date_col = 'trade_date' if 'trade_date' in out.columns else 'date'
    out['date'] = _date_text(out[date_col])
    if 'ts_code' in out.columns:
        out['ts_code'] = out['ts_code'].astype(str)
        out['code'] = out['ts_code'].str.slice(0, 6)
    else:
        base = out['code'].astype(str) if 'code' in out.columns else pd.Series('', index=out.index)
        out['ts_code'] = base
        out['code'] = base.str.slice(0, 6)

    close = _num(out, 'close')
    prev = _num(out, 'prev_close')
    if prev.isna().all():
        prev = _num(out, 'pre_close')
    vol = _num(out, 'volume')
    if vol.isna().all():
        vol = _num(out, 'vol')
    amount = _num(out, 'amount')
    if amount.isna().all():
        amount = _num(out, 'turnover')
    quote = _num(out, 'quote_rate')
    if quote.isna().all():
        quote = _num(out, 'pct_chg')

    ret_adj = (close / prev.where(prev != 0) - 1.0) * 100.0
    ret_adj = pd.to_numeric(ret_adj, errors='coerce')
    gap = quote - ret_adj
    res = pd.DataFrame({
        'date': out['date'],
        'code': out['code'],
        'ts_code': out['ts_code'],
        'open': _num(out, 'open'),
        'high': _num(out, 'high'),
        'low': _num(out, 'low'),
        'close': close,
        'prev_close': prev,
        'volume_shares': vol,
        'amount_yuan': amount,
        'turnover_pct': _num(out, 'turnover_rate'),
        'pct_quote': quote,
        'ret_adj_pct': ret_adj,
        'pct_gap': gap,
        'pct_flag': gap.abs() > RET_GAP_FLAG_PP,
        'factor': _num(out, 'factor'),
        'high_limit': _num(out, 'high_limit'),
        'low_limit': _num(out, 'low_limit'),
        'is_paused': _num(out, 'is_paused'),
        'is_st': _num(out, 'is_st'),
    })
    return res.sort_values(['date', 'code']).reset_index(drop=True)


def normalize_uplimit(rows):
    """原始接口按板块展开，同一股票可有多行；这里聚合为一股一行。"""
    df = _frame(rows)
    if df.empty:
        return df
    drop = [c for c in df.columns if str(c).startswith('next_')]
    base = df.drop(columns=drop).copy()
    if 'date1' in base.columns:
        base['date'] = _date_text(base['date1'])
    if 'stock_code' in base.columns:
        base['code'] = base['stock_code'].astype(str).str.zfill(6)
    typ = base.get('up_limit_type', pd.Series('', index=base.index)).astype(str)
    base['_broken'] = typ.str.startswith('烂')
    base['_sealed'] = ~base['_broken']
    if 'up_limit_keep_times' in base.columns:
        base['up_limit_keep_times'] = pd.to_numeric(
            base['up_limit_keep_times'], errors='coerce')
    out_rows = []
    skip = {'plate_code', '_broken', '_sealed'}
    for _, g in base.groupby('code', sort=False):
        first = g.iloc[0].to_dict()
        rec = {k: v for k, v in first.items() if k not in skip}
        if 'plate_code' in g.columns:
            plates = sorted(set(g['plate_code'].dropna().astype(str)))
            rec['plate_codes'] = ','.join(plates)
            rec['plate_count'] = len(plates)
        else:
            rec['plate_codes'] = ''
            rec['plate_count'] = 0
        if 'up_limit_type' in g.columns:
            rec['up_limit_types'] = ';'.join(sorted(set(g['up_limit_type'].astype(str))))
        rec['is_sealed'] = bool(g['_sealed'].any())
        rec['is_broken'] = bool(g['_broken'].all())
        rec['state_conflict'] = bool(g['_sealed'].any() and g['_broken'].any())
        out_rows.append(rec)
    return pd.DataFrame(out_rows).reset_index(drop=True)


def sealed_uplimit(rows):
    df = normalize_uplimit(rows)
    if df.empty:
        return df
    return df[df['is_sealed']].reset_index(drop=True)


def normalize_lhb(rows, trade_date=None):
    df = _frame(rows)
    if df.empty:
        return df
    out = df.copy()
    if 'buy_group_icons' in out.columns:
        vals = []
        for item in out['buy_group_icons']:
            if isinstance(item, list):
                vals.append(';'.join(
                    '%s:%s' % (x.get('name', ''), x.get('amount', ''))
                    for x in item if isinstance(x, dict)))
            else:
                vals.append('')
        out['trader_groups'] = vals
        out = out.drop(columns=['buy_group_icons'])
    if trade_date is not None:
        out['date'] = str(trade_date)[:10]
    return out.reset_index(drop=True)


def normalize_plates_rank(rows, trade_date=None):
    df = _frame(rows)
    if df.empty:
        return df
    out = df.copy()
    if 'date1' in out.columns:
        out['date'] = _date_text(out['date1'])
    elif trade_date is not None:
        out['date'] = str(trade_date)[:10]
    for col in ('score', 'rate', 'speed', 'money_leader', 'trade_money',
                'market_cap_cir', 'volume_ration'):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors='coerce')
    return out.reset_index(drop=True)


def normalize_hot_top(rows, trade_date=None):
    df = _frame(rows)
    if df.empty:
        return df
    out = df.copy()
    if 'collect_date' in out.columns:
        out['date'] = _date_text(out['collect_date'])
    elif trade_date is not None:
        out['date'] = str(trade_date)[:10]
    for col in ('rank', 'rank_diff', 'last_pct', 'last_price'):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors='coerce')
    return out.reset_index(drop=True)


def normalize_sentiment(rows):
    df = _frame(rows)
    if df.empty:
        return df
    out = df.copy()
    if 'date' in out.columns:
        out['date'] = _date_text(out['date'])
    return out.reset_index(drop=True)


def normalize_uplimit_reason(rows, trade_date=None):
    df = _frame(rows)
    if df.empty:
        return df
    out = df.copy()
    if 'date1' in out.columns:
        out['date'] = _date_text(out['date1'])
    elif 'date' in out.columns:
        out['date'] = _date_text(out['date'])
    elif trade_date is not None:
        out['date'] = str(trade_date)[:10]
    if 'stock_code' in out.columns:
        out['stock_code'] = out['stock_code'].astype(str).str.zfill(6)
        if 'reason' in out.columns:
            out['_len'] = out['reason'].fillna('').astype(str).str.len()
            variants = out.groupby('stock_code')['reason'].nunique()
            out = out.sort_values(['stock_code', '_len'])
            out = out.groupby('stock_code', as_index=False).tail(1)
            out['reason_variants'] = out['stock_code'].map(variants).astype(int)
            out = out.drop(columns=['_len'])
        out = out.sort_values('stock_code').reset_index(drop=True)
    return out.reset_index(drop=True)


def conservative_pit_filter(df, trade_date):
    """只保留披露日早于观察日的记录，并按证券取最新报告期。"""
    out = _frame(df)
    if out.empty:
        return out
    d = pd.Timestamp(trade_date)
    if 'pubDate' not in out.columns:
        raise ValueError('财务表缺少 pubDate，无法做保守 PIT 过滤')
    pub = pd.to_datetime(out['pubDate'], errors='coerce')
    out = out[pub.notna() & (pub < d)].copy()
    if out.empty:
        out['pit_trade_date'] = d.strftime('%Y-%m-%d')
        out['pit_rule'] = 'pubDate < trade_date'
        return out.reset_index(drop=True)
    if 'code' in out.columns:
        out['_stat'] = pd.to_datetime(out.get('statDate'), errors='coerce')
        out['_pub'] = pd.to_datetime(out['pubDate'], errors='coerce')
        out = out.sort_values(['code', '_stat', '_pub'])
        out = out.groupby('code', as_index=False).tail(1)
        out = out.drop(columns=['_stat', '_pub'])
    out['pit_trade_date'] = d.strftime('%Y-%m-%d')
    out['pit_rule'] = 'pubDate < trade_date'
    return out.sort_values('code').reset_index(drop=True) if 'code' in out.columns else out.reset_index(drop=True)


def fetch_finance_pit(api, trade_date, table='indicator', source='jq'):
    d = pd.Timestamp(trade_date)
    raw = api.finance_pit(table=table, trade_date=d.strftime('%Y-%m-%d'),
                          source=source)
    df = conservative_pit_filter(raw, d)
    df['pit_source'] = source
    return raw, df


class SnapshotStore:
    def __init__(self, root=None):
        self.root = root or os.environ.get('ZZSHARE_SNAPSHOT_DIR') or DEFAULT_SNAPSHOT_DIR

    def save(self, endpoint, trade_date, raw=None, normalized=None, params=None,
             error=None):
        day = str(trade_date)[:10]
        folder = os.path.join(self.root, day)
        if not os.path.isdir(folder):
            os.makedirs(folder)
        entry = {
            'endpoint': endpoint,
            'trade_date': day,
            'fetched_at': _now(),
            'params': params or {},
            'library': 'zzshare==%s' % library_version(),
        }
        if error is not None:
            entry['error'] = str(error)
        if raw is not None:
            raw_path = os.path.join(folder, endpoint + '.raw.json')
            with io.open(raw_path, 'w', encoding='utf-8') as fh:
                json.dump(_records(raw) if not isinstance(raw, (dict, list)) else raw,
                          fh, ensure_ascii=False, indent=1, default=str)
            with io.open(raw_path, 'rb') as fh:
                content = fh.read()
            entry['raw_file'] = os.path.basename(raw_path)
            entry['raw_sha256'] = hashlib.sha256(content).hexdigest()
            entry['rows'] = len(_records(raw))
        if normalized is not None:
            norm_path = os.path.join(folder, endpoint + '.norm.csv')
            normalized.to_csv(norm_path, index=False, encoding='utf-8')
            entry['normalized_file'] = os.path.basename(norm_path)
            entry['normalized_rows'] = int(len(normalized))
            entry['normalized_columns'] = list(normalized.columns)
        manifest_path = os.path.join(folder, 'manifest.json')
        manifest = {}
        if os.path.isfile(manifest_path):
            try:
                with io.open(manifest_path, encoding='utf-8') as fh:
                    manifest = json.load(fh)
            except Exception:
                manifest = {}
        manifest.setdefault('trade_date', day)
        manifest['updated_at'] = _now()
        manifest.setdefault('snapshots', {})[endpoint] = entry
        with io.open(manifest_path, 'w', encoding='utf-8') as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=1, default=str)
        return entry


def _call_and_save(store, name, date, fn, normalizer, params):
    try:
        t0 = time.time()
        raw = fn()
        norm = normalizer(raw) if normalizer else _frame(raw)
        entry = store.save(name, date, raw, norm, params=params)
        return {'ok': True, 'rows': int(len(norm)), 'latency_sec': round(time.time() - t0, 2)}
    except Exception as exc:
        store.save(name, date, None, None, params=params,
                   error='%s: %s' % (type(exc).__name__, exc))
        return {'ok': False, 'error': '%s: %s' % (type(exc).__name__, exc)}


def pull_day(date, store=None, api=None):
    date = str(date)[:10]
    ymd = date.replace('-', '')
    api = api or make_api()
    store = store or SnapshotStore()
    tasks = [
        ('daily', 'limit=10000&fields=all',
         lambda: api.daily(trade_date=ymd, limit=10000, fields='all'),
         normalize_daily),
        ('uplimit_stocks', 'date1=%s' % date,
         lambda: api.uplimit_stocks(date1=date),
         normalize_uplimit),
        ('uplimit_reason', 'date1=%s' % date,
         lambda: api.review_uplimit_reason_open(date1=date),
         lambda x: normalize_uplimit_reason(x, date)),
        ('lhb_list', 'date1=%s' % date,
         lambda: api.lhb_list(date1=date),
         lambda x: normalize_lhb(x, date)),
        ('plates_rank_17', 'plate_type=17&date1=%s&limit=100' % date,
         lambda: api.plates_rank(plate_type=17, date1=date, limit=100),
         lambda x: normalize_plates_rank(x, date)),
        ('plates_rank_15', 'plate_type=15&date1=%s&limit=100' % date,
         lambda: api.plates_rank(plate_type=15, date1=date, limit=100),
         lambda x: normalize_plates_rank(x, date)),
        ('plates_rank_14', 'plate_type=14&date1=%s&limit=100' % date,
         lambda: api.plates_rank(plate_type=14, date1=date, limit=100),
         lambda x: normalize_plates_rank(x, date)),
        ('ths_hot_top', 'date1=%s&top_n=100' % date,
         lambda: api.ths_hot_top(date1=date, top_n=100),
         lambda x: normalize_hot_top(x, date)),
        ('market_sentiment', 'date1=%s&date2=%s' % (date, date),
         lambda: api.market_sentiment(date1=date, date2=date),
         normalize_sentiment),
    ]
    summary = {}
    for name, param_text, fn, normalizer in tasks:
        params = {'query': param_text}
        summary[name] = _call_and_save(store, name, date, fn, normalizer, params)
    summary['trade_date'] = date
    summary['snapshot_dir'] = os.path.join(store.root, date)
    return summary


def audit_against_panel(date, panel_path, daily=None, api=None):
    date = str(date)[:10]
    ymd = date.replace('-', '')
    if daily is None:
        api = api or make_api()
        raw = api.daily(trade_date=ymd, limit=10000, fields='all')
    else:
        raw = daily
    zz = normalize_daily(raw)
    cols = ['code', 'date', 'close', 'volume', 'amount', 'pct', 'turnover']
    p = pd.read_parquet(panel_path)
    keep = [c for c in cols if c in p.columns]
    p = p[keep].copy()
    p['code'] = p['code'].astype(str).str.zfill(6)
    p['date'] = pd.to_datetime(p['date'], errors='coerce').dt.strftime('%Y-%m-%d')
    ps = p[p['date'] == date].copy()
    m = ps.merge(zz, on='code', how='outer', suffixes=('_p', '_z'), indicator=True)
    both = m[m['_merge'] == 'both'].copy()
    out = {
        'trade_date': date,
        'panel_rows': int(len(ps)),
        'zzshare_rows': int(len(zz)),
        'matched': int(len(both)),
        'zzshare_only': int((m['_merge'] == 'right_only').sum()),
        'panel_only': int((m['_merge'] == 'left_only').sum()),
    }
    if len(both) == 0:
        return out
    close_p = pd.to_numeric(both['close_p'], errors='coerce')
    close_z = pd.to_numeric(both['close_z'], errors='coerce')
    cd = (close_z - close_p).abs()
    out['close'] = {
        'max_abs_diff': float(cd.max()),
        'exact_rate': float((cd <= 1e-6).mean()),
    }
    if 'volume' in both.columns and 'volume_shares' in both.columns:
        vp = pd.to_numeric(both['volume'], errors='coerce')
        vz = pd.to_numeric(both['volume_shares'], errors='coerce')
        ratio = vz / vp.where(vp != 0)
        out['volume'] = {
            'ratio_median': float(ratio.median()),
            'ratio_about_1': int((ratio - 1).abs().le(0.01).sum()),
            'ratio_about_100': int((ratio - 100).abs().le(0.1).sum()),
            'other': int(len(ratio) - (ratio - 1).abs().le(0.01).sum()
                         - (ratio - 100).abs().le(0.1).sum()),
        }
    if 'amount' in both.columns and 'amount_yuan' in both.columns:
        ap = pd.to_numeric(both['amount'], errors='coerce')
        az = pd.to_numeric(both['amount_yuan'], errors='coerce')
        ad = (az - ap).abs()
        out['amount'] = {
            'median_abs_diff': float(ad.median()),
            'max_abs_diff': float(ad.max()),
        }
    if 'pct' in both.columns and 'ret_adj_pct' in both.columns:
        rp = pd.to_numeric(both['pct'], errors='coerce')
        ra = pd.to_numeric(both['ret_adj_pct'], errors='coerce')
        rg = (pd.to_numeric(both['pct_quote'], errors='coerce') - ra).abs()
        out['return'] = {
            'quote_vs_adj_gt_0.05pp': int((rg > RET_GAP_FLAG_PP).sum()),
            'quote_vs_adj_max_abs_pp': float(rg.max()),
            'panel_vs_adj_mean_abs_pp': float((rp - ra).abs().mean()),
            'panel_vs_adj_max_abs_pp': float((rp - ra).abs().max()),
        }
    if 'turnover' in both.columns and 'turnover_pct' in both.columns:
        tp = pd.to_numeric(both['turnover'], errors='coerce')
        tz = pd.to_numeric(both['turnover_pct'], errors='coerce')
        tr = (tz - tp).abs() / tp.abs().clip(lower=1e-9)
        out['turnover'] = {
            'median_rel_diff': float(tr.median()),
            'within_1pct': int((tr <= 0.01).sum()),
            'gt_5pct': int((tr > 0.05).sum()),
        }
    return out


def _print_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def main(argv=None):
    parser = argparse.ArgumentParser(description='zzshare 数据适配与核验')
    sub = parser.add_subparsers(dest='cmd')
    p_pull = sub.add_parser('pull')
    p_pull.add_argument('--date', required=True)
    p_pull.add_argument('--root', default=None)
    p_audit = sub.add_parser('audit')
    p_audit.add_argument('--date', required=True)
    p_audit.add_argument('--panel', required=True)
    p_audit.add_argument('--out', default=None)
    args = parser.parse_args(argv)
    if args.cmd == 'pull':
        store = SnapshotStore(args.root)
        res = pull_day(args.date, store=store)
        _print_json(res)
        return 0 if all(v.get('ok', True) for k, v in res.items()
                        if isinstance(v, dict)) else 1
    if args.cmd == 'audit':
        res = audit_against_panel(args.date, args.panel)
        if args.out:
            out_dir = os.path.dirname(os.path.abspath(args.out))
            if out_dir and not os.path.isdir(out_dir):
                os.makedirs(out_dir)
            with io.open(args.out, 'w', encoding='utf-8') as fh:
                json.dump(res, fh, ensure_ascii=False, indent=1, default=str)
        _print_json(res)
        return 0
    parser.print_help()
    return 2


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())