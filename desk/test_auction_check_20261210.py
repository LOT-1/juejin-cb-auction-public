# coding=utf-8
"""auction_check 的判定表：每种竞价结果都要落到一个明确状态。"""
from env_paths import GM_HOME, EMGM3_HOME
import json
import os
import sys
import tempfile

sys.path.insert(0, GM_HOME)
import auction_check as ac

PASS, FAIL = [], []


def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print('{} {} {}'.format('PASS' if cond else 'FAIL', name, detail))


def write(tmp, auction):
    state = os.path.join(tmp, 'state.json')
    with open(state, 'w', encoding='utf-8') as fh:
        json.dump({'auction': auction}, fh)
    return state


def main():
    day = '2026-12-10'
    tmp = tempfile.mkdtemp(prefix='ac_')
    audit = os.path.join(tmp, 'audit.jsonl')
    with open(audit, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps({'t': day + ' 09:25:13', 'kind': 'fill',
                             'symbol': 'SHSE.110000', 'fill_vol': 900}) + '\n')

    st = os.path.join(tmp, 'none.json')
    r = ac.check(st, audit, day)
    check('状态文件缺失 -> NO_STATE', r['status'] == 'NO_STATE' and not r['ok'], r)

    st = write(tmp, {'date': '2026-12-09', 'done': True})
    r = ac.check(st, audit, day)
    check('不是今天的记录 -> NO_AUCTION', r['status'] == 'NO_AUCTION' and not r['ok'], r['status'])

    st = write(tmp, {'date': day, 'skipped': 'off'})
    r = ac.check(st, audit, day)
    check('关闭开关 -> SKIP_OFF 且放行', r['status'] == 'SKIP_OFF' and r['ok'], r['status'])

    st = write(tmp, {'date': day, 'done': False, 'sending': True})
    r = ac.check(st, audit, day)
    check('未收尾 -> INCOMPLETE', r['status'] == 'INCOMPLETE' and not r['ok'], r['status'])

    st = write(tmp, {'date': day, 'done': True, 'mode': 'indicative', 'orders': {},
                     'cancel_left': 0})
    r = ac.check(st, audit, day)
    check('无合格标的 -> NO_ORDERS 且放行', r['status'] == 'NO_ORDERS' and r['ok'], r['status'])

    st = write(tmp, {'date': day, 'done': True, 'mode': 'indicative', 'cancel_left': 0,
                     'orders': {'SHSE.110000': {'ret': 'ERR-volume 拒单'},
                                'SHSE.110001': {'ret': 'ERR-volume 拒单 | ERR-target 拒单'}}})
    r = ac.check(st, audit, day)
    check('全部拒单 -> FAIL_REJECT', r['status'] == 'FAIL_REJECT' and not r['ok'],
          (r['status'], r['rejected']))

    st = write(tmp, {'date': day, 'done': True, 'mode': 'indicative', 'cancel_left': 0,
                     'orders': {'SHSE.110000': {'ret': 'Order(cl_ord_id=1)'},
                                'SHSE.110001': {'ret': 'Order(cl_ord_id=2)'}}})
    r = ac.check(st, audit, day)
    check('正常 -> OK 且成交 1 只', r['status'] == 'OK' and r['ok'] and r['filled'] == 1, r)

    st = write(tmp, {'date': day, 'done': True, 'cancel_left': 0,
                     'orders': {'SHSE.110000': {'ret': 'Order(cl_ord_id=1)'},
                                'SHSE.110001': {'ret': ''}}})
    r = ac.check(st, audit, day)
    check('有单没返回码 -> PARTIAL_RET', r['status'] == 'PARTIAL_RET' and not r['ok'], r['status'])

    m1 = ac.once_per_day(day, tmp)
    m2 = ac.once_per_day(day, tmp)
    check('每天只跑一次', m1 and not m2, (m1, m2))

    print('\n合计 通过 {} 失败 {}'.format(len(PASS), len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())
