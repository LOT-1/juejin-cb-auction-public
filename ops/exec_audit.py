# coding=utf-8
"""执行质量台账：策略说的、实际做到的、中间漏了多少。

这是"预登记_2026-12-06"里唯一允许继续动的那一层——执行层。

它不评价策略好坏，只回答三个问题：
  1. 目标权重 vs 实际持仓权重（对齐了吗）
  2. 委托价 vs 当日成交区间（滑点多少）
  3. 连续多少天没对齐（工程有没有问题）

用法：
    python exec_audit.py                # 看今天
    python exec_audit.py --day 2026-12-07
    python exec_audit.py --since 2026-12-01   # 扫一段，汇总
"""
import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import gm.api as gm

from live_accounts import ACCOUNTS

TOKEN = 'REDACTED_EMGM_TOKEN'
LEDGER = os.path.join(BASE, 'logs', 'exec_ledger.csv')
COLS = ['day', 'account', 'symbol', 'target_w', 'actual_w', 'gap', 'ref_px', 'fill_px',
        'slip_bp', 'note']

# 策略日志里的三种行
RE_TGT = re.compile(r'目标：(.+)$', re.M)
RE_READ = re.compile(r'回读：(.+)$', re.M)
RE_GAP = re.compile(r'与目标最大偏差 ([\d.]+)%', re.M)
RE_TRADE = re.compile(r'(\S+\.\d{6}) 第 (\d+)/(\d+) 笔 → (\d+)% 参考价 ([\d.]+)', re.M)
# 策略自己会算一遍"成交价 vs 现价"，带的符号是有方向的（负=占便宜）。
# 台账优先用它；没有这一行才退回"成本价 / 参考价"。
RE_SLIP = re.compile(r'成交价 vs 现价（基点）：(.+)$', re.M)


def parse_log(path, day):
    """从策略日志里切出最后一天的执行段落。日志是追加式的，按日期分段。"""
    if not os.path.exists(path):
        return {}
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()
    day_lines, inside = [], False
    for ln in lines:
        if day in ln:
            inside = True
        if inside:
            day_lines.append(ln)
    text = ''.join(day_lines)
    out = {
        'targets': {},
        'reads': {},
        'gap': None,
        'trades': [],
        'slip': {},
    }
    m = RE_TGT.findall(text)
    if m:
        for part in m[-1].split(','):
            kv = part.strip().split()
            if len(kv) == 2 and kv[1].endswith('%'):
                try:
                    out['targets'][kv[0]] = float(kv[1].rstrip('%')) / 100.0
                except ValueError:
                    pass
    m = RE_READ.findall(text)
    if m and m[-1].strip() != '空仓':
        for part in m[-1].split(','):
            kv = part.strip().split()
            if len(kv) == 2 and kv[1].endswith('%'):
                try:
                    out['reads'][kv[0]] = float(kv[1].rstrip('%')) / 100.0
                except ValueError:
                    pass
    g = RE_GAP.findall(text)
    if g:
        out['gap'] = float(g[-1]) / 100.0
    out['trades'] = RE_TRADE.findall(text)
    out['slip'] = {}
    s = RE_SLIP.findall(text)
    if s:
        for part in s[-1].split(','):
            kv = part.strip().split()
            if len(kv) == 2:
                try:
                    out['slip'][kv[0]] = float(kv[1])
                except ValueError:
                    pass
    return out


def live_pos(acct):
    gm.set_token(TOKEN)
    cash = gm.get_cash(account_id=acct['id']) or {}
    nav = float(cash.get('nav') or 0)
    rows = {}
    for p in (gm.get_position(account_id=acct['id']) or []):
        v = float(p.get('volume') or 0)
        if v <= 0:
            continue
        px = float(p.get('price') or 0) or float(p.get('vwap') or 0)
        rows[p['symbol']] = {'volume': v, 'price': px,
                             'cost': float(p.get('vwap') or 0), 'value': v * px}
    mv = sum(r['value'] for r in rows.values())
    for s in rows:
        rows[s]['w'] = rows[s]['value'] / nav if nav else 0.0
    return nav, mv, rows


def write_rows(rows, append=True):
    """同一天重跑就覆盖当天，避免一天里跑三次留下三份重复记录。"""
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    keep = []
    if append and os.path.exists(LEDGER):
        days = set(r['day'] for r in rows)
        accts = set(r['account'] for r in rows)
        with open(LEDGER, 'r', encoding='utf-8-sig') as f:
            for old in csv.DictReader(f):
                if old['day'] in days and old['account'] in accts:
                    continue
                keep.append(old)
    with open(LEDGER, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in keep:
            w.writerow({k: r.get(k, '') for k in COLS})
        for r in rows:
            w.writerow({k: r.get(k, '') for k in COLS})


def audit(day, append):
    print('=' * 66)
    print('执行质量台账  %s' % day)
    print('=' * 66)
    all_rows = []
    for acct in ACCOUNTS:
        log = acct['log']
        p = parse_log(log, day)
        nav, mv, live = live_pos(acct)
        print('\n[%s] 净值 %s  市值 %.0f  仓位 %.1f%%' % (
            acct['name'], '{:,.0f}'.format(nav), mv, (mv / nav * 100) if nav else 0))
        if not p.get('targets'):
            print('  日志里没有解析到目标权重——今天可能还没跑，或日志格式变了')
            print('  实际持仓：%s' % (', '.join('%s %.0f%%' % (s, r['w'] * 100)
                                           for s, r in live.items()) or '空仓'))
            continue
        print('  目标：%s' % ', '.join('%s %.0f%%' % (s, w * 100) for s, w in p['targets'].items()))
        print('  回读：%s' % (', '.join('%s %.0f%%' % (s, w * 100)
                                     for s, w in p['reads'].items()) or '空仓'))
        print('  当时最大偏差 %.2f%%' % (p['gap'] * 100 if p['gap'] is not None else -1))

        # 现在再核对一次（盘中价会变，但权重结构不会突然变）
        tgt = p['targets']
        keys = sorted(set(list(tgt.keys()) + list(live.keys())))
        worst, worst_s = 0.0, ''
        for s in keys:
            tw = tgt.get(s, 0.0)
            aw = live.get(s, {}).get('w', 0.0)
            gap = aw - tw
            if abs(gap) > abs(worst):
                worst, worst_s = gap, s
            if abs(gap) > 0.01 or s in p['trades']:
                all_rows.append(dict(day=day, account=acct['name'], symbol=s,
                                     target_w='%.4f' % tw, actual_w='%.4f' % aw,
                                     gap='%+.4f' % gap, note='结构核对'))
        print('  当前最大偏差 %+.2f%%（%s）' % (worst * 100, worst_s or '-'))

        for sym, i, n, wpct, ref in p.get('trades', []):
            row = dict(day=day, account=acct['name'], symbol=sym,
                       target_w='%.4f' % (float(wpct) / 100.0), ref_px=ref,
                       note='第 %s/%s 笔委托' % (i, n))
            lp = live.get(sym)
            if lp and lp.get('cost'):
                row['fill_px'] = '%.3f' % lp['cost']
            if sym in p.get('slip', {}):
                row['slip_bp'] = '%+.1f' % p['slip'][sym]
                row['note'] += '（策略自报：成交均价/下单时参考价）'
            elif row.get('fill_px'):
                row['slip_bp'] = '%+.1f' % ((lp['cost'] / float(ref) - 1) * 10000)
            all_rows.append(row)
        if p.get('trades'):
            print('  委托：%d 笔' % len(p['trades']))
            for t in p['trades'][:4]:
                print('    %s %s%% 参考价 %s' % (t[0], t[3], t[4]))

    if all_rows and append:
        write_rows(all_rows)
        print('\n已追加 %d 行到 logs\\exec_ledger.csv' % len(all_rows))
    return all_rows


def summary(since):
    if not os.path.exists(LEDGER):
        print('还没有台账')
        return
    rows = []
    with open(LEDGER, 'r', encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['day'] >= since:
                rows.append(r)
    print('自 %s 起 %d 行' % (since, len(rows)))
    days = sorted(set(r['day'] for r in rows))
    print('覆盖 %d 个交易日：%s' % (len(days), days[-5:]))
    slips = [float(r['slip_bp']) for r in rows if r.get('slip_bp')]
    if slips:
        print('已记录滑点 %d 笔：均值 %+.1f bp  中位 %+.1f bp  最大 %+.1f bp'
              '（成交均价/下单时参考价；买入时越高越吃亏）'
              % (len(slips), sum(slips) / len(slips),
                 sorted(slips)[len(slips) // 2], max(slips)))
    gaps = [abs(float(r['gap'])) for r in rows if r.get('gap')]
    if gaps:
        print('结构偏差 %d 条：均值 %.2f%%  最大 %.2f%%'
              % (len(gaps), sum(gaps) / len(gaps) * 100, max(gaps) * 100))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--day', default=datetime.now().strftime('%Y-%m-%d'))
    ap.add_argument('--since', default=None)
    a = ap.parse_args()
    if a.since:
        summary(a.since)
    else:
        audit(a.day, append=True)
