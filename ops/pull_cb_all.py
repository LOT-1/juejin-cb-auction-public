# -*- coding: utf-8 -*-
"""把全部可转债（含已退市/已强赎）的日线抓到 data_cb2/，避免幸存者偏差。

筛选：sec_name 含“转”，代码前缀 110/111/113/118（沪）与 123/127/128/125/126（深）。
8 线程，断点续跑。
"""
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from gm.api import history, set_token, get_symbols

TOKEN = 'REDACTED_EMGM_TOKEN'
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'data_cb2')
os.makedirs(OUT, exist_ok=True)
PREF = ('SHSE.110', 'SHSE.111', 'SHSE.113', 'SHSE.118',
        'SZSE.123', 'SZSE.127', 'SZSE.128', 'SZSE.125', 'SZSE.126')
LOCK = threading.Lock()


def job(sym):
    path = os.path.join(OUT, sym.replace('.', '_') + '.csv')
    if os.path.exists(path) and os.path.getsize(path) > 200:
        return 'skip', 0
    try:
        # 12-18 修复：end_time 原来写死 2026-12-08，重跑也只能抓到 12-07 为止。
        h = history(sym, frequency='1d', start_time='2019-01-01',
                    end_time=time.strftime('%Y-%m-%d'), df=True)
        if h is None or len(h) == 0:
            return 'empty', 0
        h.to_csv(path, index=False, encoding='utf-8')
        return 'ok', len(h)
    except Exception:
        return 'fail', 0


def main():
    # 12-18 修复：平时直接走 refresh_cb_daily.refresh() 增量刷新（按文件尾行 eob 续抓，
    # 不再「文件存在就 skip」把旧数据永远锁死）。只有显式 --full 或 data_cb2 为空时才全量重建。
    if '--full' not in sys.argv and any(f.endswith('.csv') for f in os.listdir(OUT)):
        import refresh_cb_daily
        r = refresh_cb_daily.refresh(quiet=False, full=False)
        print('refresh_cb_daily:', r, flush=True)
        return
    set_token(TOKEN)
    d = get_symbols(sec_type1=1030, exchanges=['SHSE', 'SZSE'], df=True)
    d = d[[s.startswith(PREF) for s in d['symbol']]]
    name_col = 'sec_name' if 'sec_name' in d.columns else ('name' if 'name' in d.columns else None)
    syms = list(d['symbol'])
    print('转债代码 %d 只' % len(syms), flush=True)
    t0 = time.time()
    cnt = {'ok': 0, 'skip': 0, 'empty': 0, 'fail': 0}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for i, (st, n) in enumerate(ex.map(job, syms), 1):
            with LOCK:
                cnt[st] += 1
            if i % 50 == 0:
                print('进度 %d/%d %s 用时 %.0fs' % (i, len(syms), cnt, time.time() - t0), flush=True)
    print('DONE', cnt, '%.0fs' % (time.time() - t0), flush=True)


if __name__ == '__main__':
    main()
