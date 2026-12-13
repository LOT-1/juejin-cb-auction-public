# coding=utf-8
"""02 竞价结果自检：开盘后 09:30 起跑一次，判断这天到底发没发出去、柜台收没收。

为什么要有这个：竞价挂单是整条链路上唯一没法在本地验证的一步。柜台拒单时
策略自己只会在日志里留一行 ERR，没人盯着就过去了，收盘看净值才发现一天没交易。
这个脚本把"今天竞价怎么样"压缩成一行状态，写进 logs/auction_check.log，
守护进程每天 09:30 后调用一次，失败会记 WARN。

退出码：0 = 正常/可接受，1 = 需要人看一眼。
"""
import argparse
import json
import os
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, 'logs', 'cb2_v14_state.json')
AUDIT = os.path.join(BASE, 'logs', 'cb_auction_audit.jsonl')
OUT_JSONL = os.path.join(BASE, 'logs', 'auction_check.jsonl')
OUT_LOG = os.path.join(BASE, 'logs', 'auction_check.log')


def _rows(path, day):
    out = []
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if str(row.get('t') or '')[:10] == day:
                    out.append(row)
    except Exception:
        pass
    return out


def check(state_path=STATE, audit_path=AUDIT, day=None):
    day = day or datetime.now().strftime('%Y-%m-%d')
    try:
        with open(state_path, 'r', encoding='utf-8') as fh:
            state = json.load(fh)
    except Exception:
        return {'day': day, 'status': 'NO_STATE', 'ok': False,
                'note': '状态文件读不到，02 今天可能没启动'}
    au = state.get('auction') or {}
    if str(au.get('date') or '') != day:
        return {'day': day, 'status': 'NO_AUCTION', 'ok': False,
                'note': '今天没有竞价记录，runner 09:22 可能没拉起 02'}
    if au.get('skipped') == 'off':
        return {'day': day, 'status': 'SKIP_OFF', 'ok': True, 'note': '关闭开关在场，主动不做'}
    if au.get('skipped') == 'nav0':
        return {'day': day, 'status': 'FAIL_NAV', 'ok': False, 'note': '净值读不到，今日未发单'}
    if not au.get('done'):
        return {'day': day, 'status': 'INCOMPLETE', 'ok': False,
                'note': '竞价未收尾（进程可能中断），需检查未撤委托'}
    orders = au.get('orders') or {}
    rets = {s: str((o or {}).get('ret') or '') for s, o in orders.items()}
    ok_n = sum(1 for r in rets.values() if 'Order(' in r or 'target OK' in r)
    err_n = sum(1 for r in rets.values() if 'ERR' in r)
    pending = sum(1 for r in rets.values() if not r)
    fills = [r for r in _rows(audit_path, day) if r.get('kind') == 'fill']
    filled = sum(1 for r in fills if (r.get('fill_vol') or 0) > 0)
    base = {'day': day, 'mode': au.get('mode'), 'orders': len(orders), 'accepted': ok_n,
            'rejected': err_n, 'no_ret': pending, 'filled': filled,
            'cancel_left': au.get('cancel_left')}
    if not orders:
        base.update({'status': 'NO_ORDERS', 'ok': True, 'note': '没有符合条件的标的，空仓是正常结果'})
        return base
    if err_n and not ok_n:
        base.update({'status': 'FAIL_REJECT', 'ok': False,
                     'note': '全部被柜台拒绝，看 ret 里的 ERR-volume / ERR-target'})
        return base
    if pending:
        base.update({'status': 'PARTIAL_RET', 'ok': False, 'note': '有委托没拿到返回码，核对是否已报'})
        return base
    base.update({'status': 'OK', 'ok': True,
                 'note': '已报 {} 单，成交 {} 只，剩余未撤 {}'.format(ok_n, filled, au.get('cancel_left'))})
    return base


def record(result):
    try:
        os.makedirs(os.path.dirname(OUT_JSONL), exist_ok=True)
        with open(OUT_JSONL, 'a', encoding='utf-8') as fh:
            fh.write(json.dumps(result, ensure_ascii=False) + '\n')
        line = '{} {} {} {}'.format(
            datetime.now().strftime('%Y-%m-%d %H:%M:%S'), result['status'],
            'OK' if result['ok'] else 'WARN', result.get('note', ''))
        with open(OUT_LOG, 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except Exception:
        pass


def once_per_day(day=None, marker_dir=None):
    day = day or datetime.now().strftime('%Y-%m-%d')
    marker_dir = marker_dir or os.path.join(BASE, 'logs')
    path = os.path.join(marker_dir, '.auction_checked_' + day)
    if os.path.exists(path):
        return False
    try:
        os.makedirs(marker_dir, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(datetime.now().strftime('%H:%M:%S'))
    except Exception:
        pass
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state', default=STATE)
    ap.add_argument('--audit', default=AUDIT)
    ap.add_argument('--day', default=None)
    ap.add_argument('--no-record', action='store_true')
    args = ap.parse_args()
    result = check(args.state, args.audit, args.day)
    if not args.no_record:
        record(result)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
