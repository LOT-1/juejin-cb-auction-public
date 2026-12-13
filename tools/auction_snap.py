# coding=utf-8
"""集合竞价快照采集器（只读，不下单、不改策略）。

背景
----
02 转债盘的收益来自"以集合竞价成交价买入"。09:24:50 的虚拟撮合价与 09:25:00 的
最终竞价价之间，5 个交易日 300 个券日测出来平均绝对误差 31bp、σ 44bp；把时点
推到 09:24:58 能降到 19bp，但样本只有 5 天，无法判定可执行收益。

要判定，必须有 ≥60 个交易日的竞价过程快照。这个脚本就是用来攒那批数据的。

数据源
------
新浪 hq.sinajs.cn 的 L1 快照。集合竞价期间买一价 = 卖一价 = 虚拟撮合价，
买一量 = 卖一量 = 可撮合量（历史 tick 文件里 bp0==ap0 占 98%，同源同构）。

用法
----
    python auction_snap.py            # 交易日 09:13 前启动，09:25:40 自动退出
    python auction_snap.py --once     # 立即抓一轮，检查接口
    python auction_snap.py --date 2026-12-14   # 覆盖输出文件名（补采时用）

输出
----
    research\\auction_snap\\YYYY-MM-DD.csv
    列：ts,code,name,open,prev_close,price,bid1,ask1,bid1_vol,ask1_vol,date,time
"""
from __future__ import print_function

import csv
import io
import os
import sys
import time
from datetime import datetime, timedelta

try:
    import requests
except Exception:
    requests = None

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, 'research', 'auction_snap')
UNIV = os.path.join(
    r'C:\Users\user\WorkBuddy\2026-11-12-16-01-24\strategy_upgrade',
    'hf', 'cb_min_all.parquet')

BATCH = 55
CADENCE = 3.0
T_START = (9, 13, 30)
T_STOP = (9, 25, 40)
UA = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://finance.sina.com.cn'}
HEADER = ['ts', 'code', 'name', 'open', 'prev_close', 'price',
          'bid1', 'ask1', 'bid1_vol', 'ask1_vol', 'date', 'time']


def _log(msg):
    line = '%s %s' % (datetime.now().strftime('%H:%M:%S'), msg)
    print(line)
    try:
        os.makedirs(OUT_DIR, exist_ok=True)
        with io.open(os.path.join(OUT_DIR, 'collect.log'), 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except Exception:
        pass


def universe():
    """从本地转债分钟数据取标的池，转成新浪代码（sh/sz 前缀）。"""
    import pandas as pd
    df = pd.read_parquet(UNIV, columns=['sym'])
    out = []
    seen = set()
    for raw in sorted(set(str(x) for x in df['sym'].unique())):
        mkt, code = None, None
        parts = [p for p in raw.replace('_', '.').split('.') if p]
        for p in parts:
            u = p.upper()
            if u in ('SH', 'SHSE', 'SSE'):
                mkt = 'sh'
            elif u in ('SZ', 'SZSE'):
                mkt = 'sz'
            elif p.isdigit() and len(p) == 6:
                code = p
        if not code:
            digits = ''.join(ch for ch in raw if ch.isdigit())
            if len(digits) >= 6:
                code = digits[:6]
        if not code:
            continue
        if not mkt:
            mkt = 'sh' if code.startswith('11') else 'sz'
        key = mkt + code
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def fetch(codes):
    """取一批快照，返回 [code,name,open,prev,price,bid1,ask1,bid1vol,ask1vol,date,time]。"""
    if requests is None:
        raise RuntimeError('requests 不可用')
    url = 'https://hq.sinajs.cn/list=' + ','.join(codes)
    r = requests.get(url, headers=UA, timeout=4)
    r.encoding = 'gbk'
    rows = []
    for ln in r.text.split('\n'):
        ln = ln.strip()
        if not ln or '="' not in ln:
            continue
        code = ln.split('=')[0].strip().split('_')[-1]
        body = ln.split('"')[1] if ln.count('"') >= 2 else ''
        f = body.split(',')
        if len(f) < 32:
            continue
        rows.append([code, f[0], f[1], f[2], f[3], f[6], f[7], f[10], f[20], f[30], f[31]])
    return rows


def once():
    codes = universe()
    got = []
    for i in range(0, len(codes), BATCH):
        try:
            got.extend(fetch(codes[i:i + BATCH]))
        except Exception as exc:
            _log('批次失败 %d: %s' % (i, exc))
        time.sleep(0.15)
    _log('标的池 %d 只，取回 %d 条' % (len(codes), len(got)))
    for row in got[:3]:
        print('  样本:', row)
    if got:
        ok = sum(1 for r in got if str(r[5]) == str(r[6]) and r[5] not in ('0.000', '0'))
        _log('买一价==卖一价 的条数: %d / %d' % (ok, len(got)))
    return len(got)


def run(date_tag=None):
    if requests is None:
        _log('缺少 requests，退出')
        return 2
    today = datetime.now()
    if today.weekday() >= 5:
        _log('非交易日（%s），退出' % today.strftime('%Y-%m-%d'))
        return 0

    os.makedirs(OUT_DIR, exist_ok=True)
    name = (date_tag or today.strftime('%Y-%m-%d')) + '.csv'
    path = os.path.join(OUT_DIR, name)
    exists = os.path.exists(path)
    fh = io.open(path, 'a', encoding='utf-8', newline='')
    writer = csv.writer(fh)
    if not exists:
        writer.writerow(HEADER)

    codes = universe()
    _log('采集开始，标的 %d 只，写入 %s' % (len(codes), path))

    t0 = today.replace(hour=T_START[0], minute=T_START[1], second=T_START[2], microsecond=0)
    t1 = today.replace(hour=T_STOP[0], minute=T_STOP[1], second=T_STOP[2], microsecond=0)

    # 迟到启动也继续采，只要还没到 09:25:40
    while datetime.now() < t0:
        time.sleep(0.2)

    total = 0
    rounds = 0
    nxt = datetime.now()
    while nxt <= t1:
        ts = datetime.now().isoformat(timespec='milliseconds')
        for i in range(0, len(codes), BATCH):
            try:
                for row in fetch(codes[i:i + BATCH]):
                    writer.writerow([ts] + row)
                    total += 1
            except Exception as exc:
                _log('抓取失败: %s' % exc)
        fh.flush()
        rounds += 1
        nxt += __import__('datetime').timedelta(seconds=CADENCE)
        gap = (nxt - datetime.now()).total_seconds()
        if gap > 0:
            time.sleep(gap)
        else:
            nxt = datetime.now()

    fh.close()
    _log('采集结束：%d 轮 / %d 行' % (rounds, total))
    return 0


if __name__ == '__main__':
    args = sys.argv[1:]
    if '--once' in args:
        once()
    else:
        tag = None
        if '--date' in args:
            tag = args[args.index('--date') + 1]
        sys.exit(run(tag))
