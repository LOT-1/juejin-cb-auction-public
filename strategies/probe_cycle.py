# -*- coding: utf-8 -*-
import requests

URL = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
HEAD = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://data.eastmoney.com/'}

for cycle in ['01', '02', '03', '04', '05', '06']:
    p = {'reportName': 'RPT_RATEDEPT_RETURNT_RANKING', 'columns': 'ALL',
         'filter': "(STATISTICSCYCLE='{}')".format(cycle),
         'pageNumber': 1, 'pageSize': 1, 'source': 'WEB', 'client': 'WEB'}
    r = requests.get(URL, params=p, headers=HEAD, timeout=20)
    j = r.json()
    res = j.get('result') or {}
    print(cycle, 'count', res.get('count'), 'sample', (res.get('data') or [{}])[0].get('STATISTICSCYCLE'))
