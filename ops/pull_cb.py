# -*- coding: utf-8 -*-
"""把在市可转债的日线全部落到 desk/data_cb/，给"低价/双低轮动"引擎准备数据。

只保留还在交易的（delisted_date 晚于今天），字段只要 eob/open/high/low/close/volume/amount。
可断点续跑：已存在的文件跳过。
"""
import os
import sys
import time

from gm.api import set_token, get_symbols, history

TOKEN = 'REDACTED_EMGM_TOKEN'
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, 'data_cb')
os.makedirs(OUT, exist_ok=True)


def main():
    set_token(TOKEN)
    d = get_symbols(sec_type1=1030, exchanges=['SHSE', 'SZSE'], df=True)
    d = d[d['delisted_date'].astype(str) > '2026-12-01']
    syms = [s for s in d['symbol'].tolist()]
    print('在市转债 %d 只' % len(syms), flush=True)

    done = fail = 0
    t0 = time.time()
    for i, s in enumerate(syms, 1):
        path = os.path.join(OUT, s.replace('.', '_') + '.csv')
        if os.path.exists(path) and os.path.getsize(path) > 200:
            done += 1
            continue
        try:
            h = history(s, frequency='1d', start_time='2019-01-01',
                        end_time='2026-12-07', df=True)
            if h is None or len(h) == 0:
                fail += 1
            else:
                h.to_csv(path, index=False, encoding='utf-8')
                done += 1
        except Exception:
            fail += 1
        if i % 50 == 0:
            print('进度 %d/%d  成功 %d 失败 %d  用时 %.0fs' % (
                i, len(syms), done, fail, time.time() - t0), flush=True)
    print('DONE 成功 %d 失败 %d 用时 %.0fs' % (done, fail, time.time() - t0), flush=True)


if __name__ == '__main__':
    main()
