# coding=utf-8
"""zzshare 适配层离线回归：字段口径、涨停池、PIT 与快照清单。"""
from __future__ import print_function

import json
import os
import shutil
import tempfile

import pandas as pd

import zzshare_source as Z

PASS, FAIL = [], []


def check(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s  %s  %s' % ('PASS' if cond else 'FAIL', name, extra))


def test_daily():
    raw = pd.DataFrame([
        {'ts_code': '600887.SH', 'trade_date': '20261216', 'open': 34.3,
         'high': 34.5, 'low': 33.9, 'close': 34.06, 'prev_close': 34.44,
         'volume': 1000000, 'turnover': 34060000.0, 'quote_rate': -2.2949,
         'turnover_rate': 1.234, 'factor': 86.63, 'high_limit': 37.88,
         'low_limit': 31.0, 'is_paused': 0, 'is_st': 0},
        {'ts_code': '000001.SZ', 'trade_date': '20261216', 'open': 10.0,
         'high': 10.2, 'low': 9.9, 'close': 10.1, 'prev_close': 10.0,
         'volume': 2000000, 'turnover': 20200000.0, 'quote_rate': 1.0,
         'turnover_rate': 0.5, 'factor': 1.0, 'high_limit': 11.0,
         'low_limit': 9.0, 'is_paused': 0, 'is_st': 0},
    ])
    out = Z.normalize_daily(raw).set_index('code')
    check('code 补零为六位', set(out.index) == {'600887', '000001'}, list(out.index))
    check('date 规整为 ISO', set(out['date']) == {'2026-12-16'}, list(out['date']))
    check('全字段 turnover 映射为 amount_yuan',
          abs(out.loc['600887', 'amount_yuan'] - 34060000.0) < 1e-6)
    check('volume 映射为 volume_shares',
          abs(out.loc['600887', 'volume_shares'] - 1000000) < 1e-6)
    check('除权日 quote_rate 与调整后收益分开',
          abs(out.loc['600887', 'ret_adj_pct'] - (-1.1034)) < 0.01,
          out.loc['600887', 'ret_adj_pct'])
    check('除权日偏差被标记', bool(out.loc['600887', 'pct_flag']))
    check('正常日不误报', not bool(out.loc['000001', 'pct_flag']))
    check('turnover_pct 保留百分比',
          abs(out.loc['000001', 'turnover_pct'] - 0.5) < 1e-9)


def test_uplimit():
    rows = [
        {'date1': '2026-12-23', 'stock_code': '002969', 'up_limit_type': '一',
         'up_limit_desc': '首板', 'plate_code': '801069',
         'next_open_pct': 9.96, 'next_close_pct': 9.96},
        {'date1': '2026-12-23', 'stock_code': '002969', 'up_limit_type': '一',
         'up_limit_desc': '首板', 'plate_code': '801035',
         'next_open_pct': 9.96, 'next_close_pct': 9.96},
        {'date1': '2026-12-23', 'stock_code': '000001', 'up_limit_type': '烂4',
         'up_limit_desc': '首板', 'plate_code': '801001',
         'next_open_pct': 1.0, 'next_close_pct': 2.0},
        {'date1': '2026-12-23', 'stock_code': '600000', 'up_limit_type': '自',
         'up_limit_desc': '2连板', 'plate_code': '801002',
         'next_open_pct': 0.0, 'next_close_pct': 0.0},
    ]
    out = Z.normalize_uplimit(rows)
    check('涨停池按股票去重', len(out) == 3, len(out))
    check('未来字段全部剔除', not any(c.startswith('next_') for c in out.columns),
          list(out.columns))
    check('多板块行聚合', int(out.loc[out['code'] == '002969', 'plate_count'].iloc[0]) == 2)
    check('封板与炸板拆分', int(out['is_sealed'].sum()) == 2 and
          int(out['is_broken'].sum()) == 1,
          out[['is_sealed', 'is_broken']].sum().to_dict())
    check('状态冲突标记为否', not bool(out['state_conflict'].any()))
    sealed = Z.sealed_uplimit(rows)
    check('封板筛选只留非烂板', len(sealed) == 2 and
          '000001' not in set(sealed['code']))
    reasons = [
        {'date': '2026-12-23', 'stock_code': '002969', 'reason': '短文本'},
        {'date': '2026-12-23', 'stock_code': '002969', 'reason': '更完整的涨停原因文本'},
        {'date': '2026-12-23', 'stock_code': '600000', 'reason': '银行'},
    ]
    rr = Z.normalize_uplimit_reason(reasons)
    check('涨停原因按股票去重并保留最长文本', len(rr) == 2 and
          rr.loc[rr['stock_code'] == '002969', 'reason'].iloc[0] == '更完整的涨停原因文本')
    check('原因变体数量保留', int(rr.loc[rr['stock_code'] == '002969',
                                          'reason_variants'].iloc[0]) == 2)


def test_pit():
    raw = pd.DataFrame([
        {'code': '000001.SZ', 'statDate': '2026-09-30', 'pubDate': '2026-10-24',
         'roe': 2.44},
        {'code': '000001.SZ', 'statDate': '2026-06-30', 'pubDate': '2026-08-20',
         'roe': 2.1},
        {'code': '000001.SZ', 'statDate': '2026-09-30', 'pubDate': '2026-12-23',
         'roe': 9.9},
        {'code': '600000.SH', 'statDate': '2026-09-30', 'pubDate': '2026-12-22',
         'roe': 3.0},
    ])
    out = Z.conservative_pit_filter(raw, '2026-12-23')
    check('同日披露被排除', len(out) == 2 and
          '2026-12-23' not in set(out['pubDate']),
          out[['code', 'pubDate', 'roe']].to_dict('records'))
    one = out[out['code'] == '000001.SZ'].iloc[0]
    check('取观察日前最新报告期', abs(one['roe'] - 2.44) < 1e-9)
    check('记录 PIT 规则', one['pit_rule'] == 'pubDate < trade_date')
    out2 = Z.conservative_pit_filter(raw, '2026-12-24')
    check('下一交易日可用前日披露', len(out2) == 2 and
          set(out2['code']) == {'000001.SZ', '600000.SH'})


def test_store():
    tmp = tempfile.mkdtemp(prefix='zzshare_store_')
    try:
        store = Z.SnapshotStore(root=tmp)
        raw = [{'stock_code': '002969', 'up_limit_type': '一', 'next_open_pct': 9.9}]
        norm = Z.normalize_uplimit(raw)
        entry = store.save('uplimit_stocks', '2026-12-23', raw, norm,
                           params={'date1': '2026-12-23'})
        folder = os.path.join(tmp, '2026-12-23')
        manifest = json.load(open(os.path.join(folder, 'manifest.json'),
                                  encoding='utf-8'))
        check('原始快照落盘', os.path.isfile(os.path.join(folder, 'uplimit_stocks.raw.json')))
        check('规范化快照落盘', os.path.isfile(os.path.join(folder, 'uplimit_stocks.norm.csv')))
        check('清单含哈希与参数', len(entry['raw_sha256']) == 64 and
              manifest['snapshots']['uplimit_stocks']['params']['date1'] == '2026-12-23')
        check('错误也能留痕', 'error' in store.save('lhb_list', '2026-12-23',
                                                    error='timeout'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    test_daily()
    test_uplimit()
    test_pit()
    test_store()
    print('\n共 %d 项，通过 %d，失败 %d' % (
        len(PASS) + len(FAIL), len(PASS), len(FAIL)))
    if FAIL:
        raise SystemExit(1)


if __name__ == '__main__':
    main()