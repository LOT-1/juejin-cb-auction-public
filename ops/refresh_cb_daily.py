# coding=utf-8
"""把 data_cb2/ 的可转债日线增量刷新到最新交易日。

背景（12-18 事故）：pull_cb_all.py 的 end_time 写死在 2026-12-08 且遇已有文件
就 skip，data_cb2 的最后一根 K 线停在 12-07。live_feed.cb_universe 的
"最后日期 < 今天-10 天就丢" 门槛在 12-18 当天把 556 只全部筛掉 → 02 转债盘
09:22 的池子变成 0 只（"竞价阶段 标的 0 只" / "v14 日线指标为空"），全天空转。

本脚本：逐只读文件最后一根 eob，只拉增量；没有文件的从 2019-01-01 全量拉。
对外接口 refresh(quiet=False, full=False) -> dict 计数；live_feed.cb_universe
（数据过期时）与 cb_cache_job（每日 15:25 重建前）都会直接 import 调用。
用法：python refresh_cb_daily.py [--full]
"""
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from gm.api import history, set_token, get_symbols

TOKEN = 'REDACTED_EMGM_TOKEN'
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'data_cb2')
os.makedirs(OUT, exist_ok=True)
PREF = ('SHSE.110', 'SHSE.111', 'SHSE.113', 'SHSE.118',
        'SZSE.123', 'SZSE.127', 'SZSE.128', 'SZSE.125', 'SZSE.126')
_LOCK = threading.Lock()


def _last_date(path):
    try:
        with open(path, 'rb') as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 4096))
            tail = fh.read().decode('utf-8', 'ignore').strip().splitlines()
        for line in reversed(tail):
            parts = line.split(',')
            if len(parts) >= 12 and parts[11][:4].isdigit():
                return parts[11][:10]
    except Exception:
        pass
    return None


def _job(sym, today, full=False):
    path = os.path.join(OUT, sym.replace('.', '_') + '.csv')
    last = None
    if not full and os.path.exists(path):
        last = _last_date(path)
    if last and last >= today:
        return 'skip', 0
    start = last if last else '2019-01-01'
    try:
        h = history(sym, frequency='1d', start_time=start, end_time=today, df=True)
        if h is None or len(h) == 0:
            return 'empty', 0
        if last:
            d = pd.to_datetime(h['eob']).dt.strftime('%Y-%m-%d')
            h = h[d > last]
        if len(h) == 0:
            return 'skip', 0
        h.to_csv(path, mode='a' if last else 'w', header=not last,
                 index=False, encoding='utf-8')
        return 'ok', len(h)
    except Exception as exc:
        return 'fail:{}'.format(str(exc)[:60]), 0


def refresh(quiet=False, full=False):
    """增量刷新 data_cb2/，返回 {'ok':n,'skip':n,'empty':n,'fail':n}。"""
    set_token(TOKEN)
    today = time.strftime('%Y-%m-%d')
    d = get_symbols(sec_type1=1030, exchanges=['SHSE', 'SZSE'], df=True)
    d = d[[s.startswith(PREF) for s in d['symbol']]]
    syms = list(d['symbol'])
    if not quiet:
        print('转债代码 %d 只' % len(syms), flush=True)
    t0 = time.time()
    cnt = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for i, (st, n) in enumerate(ex.map(lambda s: _job(s, today, full), syms), 1):
            k = st.split(':')[0]
            with _LOCK:
                cnt[k] = cnt.get(k, 0) + 1
                if k == 'fail' and not quiet:
                    print('  FAIL', i, st, flush=True)
            if not quiet and i % 100 == 0:
                print('进度 %d/%d %s %.0fs' % (i, len(syms), cnt, time.time() - t0), flush=True)
    if not quiet:
        print('DONE', cnt, '%.0fs' % (time.time() - t0), flush=True)
    return cnt


def main():
    refresh(quiet=False, full=('--full' in sys.argv))


if __name__ == '__main__':
    main()
