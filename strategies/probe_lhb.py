# -*- coding: utf-8 -*-
import json
import requests

URL = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
HEAD = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://data.eastmoney.com/'}


def get(report, **kw):
    p = {'reportName': report, 'columns': 'ALL', 'pageNumber': 1, 'pageSize': 20,
         'source': 'WEB', 'client': 'WEB'}
    p.update(kw)
    r = requests.get(URL, params=p, headers=HEAD, timeout=20)
    print(report, r.status_code)
    j = r.json()
    print('keys', j.keys(), 'success', j.get('success'), 'message', j.get('message'))
    res = j.get('result') or {}
    print('result keys', res.keys(), 'count', res.get('count'), 'pages', res.get('pages'))
    data = res.get('data') or []
    print('rows', len(data))
    if data:
        print(json.dumps(data[0], ensure_ascii=False, indent=2)[:1800])
    print('---')


get('RPT_RATEDEPT_RETURNT_RANKING')
get('RPT_DAILYBILLBOARD_DETAILSNEW', filter="(TRADE_DATE='2026-12-08')",
    sortColumns='TRADE_DATE', sortTypes='-1')
get('RPT_BILLBOARD_DAILYDETAILSBUY', filter="(TRADE_DATE='2026-12-08')",
    sortColumns='BUY', sortTypes='-1')
