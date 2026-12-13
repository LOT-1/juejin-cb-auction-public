# -*- coding: utf-8 -*-
"""拉取东财龙虎榜数据：营业部战绩排名 + 近端买卖席位明细。"""
import csv
import json
import os
import time

import requests

BASE = r'C:\Users\user\掘金'
OUT = os.path.join(BASE, 'data_lhb')
os.makedirs(OUT, exist_ok=True)
URL = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
HEAD = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://data.eastmoney.com/'}


def fetch_all(report, filter_str='', sort_columns='', sort_types='-1', page_size=500):
    rows = []
    page = 1
    while True:
        p = {'reportName': report, 'columns': 'ALL', 'filter': filter_str,
             'pageNumber': page, 'pageSize': page_size,
             'sortColumns': sort_columns, 'sortTypes': sort_types,
             'source': 'WEB', 'client': 'WEB'}
        for attempt in range(3):
            try:
                r = requests.get(URL, params=p, headers=HEAD, timeout=30)
                j = r.json()
                if j.get('success'):
                    break
            except Exception as exc:
                print('retry', report, page, exc)
            time.sleep(1 + attempt)
        res = j.get('result') or {}
        data = res.get('data') or []
        rows.extend(data)
        pages = int(res.get('pages') or 0)
        print('{} page {}/{} rows {} total {}'.format(report, page, pages, len(data), len(rows)))
        if page >= pages or not data:
            break
        page += 1
        time.sleep(0.25)
    return rows


def save(rows, name):
    path = os.path.join(OUT, name)
    if not rows:
        print('empty', name)
        return path
    keys = list(rows[0].keys())
    with open(path, 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in keys})
    print('saved', path, len(rows))
    return path


rank = fetch_all('RPT_RATEDEPT_RETURNT_RANKING', sort_columns='TOTAL_BUYER_SALESTIMES_1DAY')
save(rank, 'seat_rank.csv')

start, end = '2026-10-08', '2026-12-08'
flt = "(TRADE_DATE>='{}')(TRADE_DATE<='{}')".format(start, end)
buy = fetch_all('RPT_BILLBOARD_DAILYDETAILSBUY', filter_str=flt, sort_columns='TRADE_DATE')
save(buy, 'seat_buy_recent.csv')
sell = fetch_all('RPT_BILLBOARD_DAILYDETAILSSELL', filter_str=flt, sort_columns='TRADE_DATE')
save(sell, 'seat_sell_recent.csv')

daily = fetch_all('RPT_DAILYBILLBOARD_DETAILSNEW', filter_str="(TRADE_DATE='2026-12-08')")
save(daily, 'daily_20261208.csv')

print('done')
