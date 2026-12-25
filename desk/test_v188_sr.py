# coding=utf-8
"""v18.7 日内 T0 增厚（SR）单元测试。

被测规则（main.py::_sr_cycle）：
    SR_LIVE=False 时只记信号，绝不下单
    日内涨幅（相对持仓成本）< 400bp 不触发
    >= 400bp 且持仓 > 0 → 记一条 spike，卖价取买一
    SR_ONLY_SH=True 时深市券一律跳过
    卖出后跌到卖价 -1% → 记 buyback；1800 秒不回 → 记 timeout 并按卖一认账
    同一只券在待买回期间不重复触发
    09:31 之前、11:20 之后、熔断后不动作
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import io
import json
import os
import sys
import time as _t

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v184_mm import check, FAIL, load, setup      # noqa: E402

SH = 'SHSE.110001'
SZ = 'SZSE.123001'


def read_book(mod):
    if not os.path.exists(mod.SR_BOOK):
        return []
    rows = []
    with io.open(mod.SR_BOOK, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def held(cost):
    return {'available': 100, 'volume': 100, 'vwap': cost}


def main():
    mod = load()
    mod.SR_LIVE = False
    mod.SR_ON = True

    print('\n【0】常量口径')
    check('版本号 v20.8', mod.TAG in ('***ST-v20.8', '***ST-v20.7', '***ST-v20.6', '***ST-v20.5', '***ST-v20.4', '***ST-v20.3', '***ST-v20.2', '***ST-v20.1', '***ST-v20.0', '***ST-v19.9', '***ST-v19.8', '***ST-v19.7', '***ST-v19.6', '***ST-v19.5', '***ST-v19.4', '***ST-v19.2'), mod.TAG)
    check('观察模式（不下单）', mod.SR_LIVE is False, mod.SR_LIVE)
    check('日内涨幅门槛 400bp', abs(mod.SR_GAIN_BP - 400.0) < 1e-9, mod.SR_GAIN_BP)
    check('只做沪市', mod.SR_ONLY_SH is True, mod.SR_ONLY_SH)
    check('30 分钟买回', abs(mod.SR_TIMEOUT - 1800.0) < 1e-9, mod.SR_TIMEOUT)
    check('11:20 前收回', mod.SR_END == 11 * 60 + 20, mod.SR_END)

    print('\n【1】无持仓 → 什么都不做')
    st = setup(mod, {SH: (104.00, 104.02)}, held={})
    mod._SR_PEND.clear()
    if os.path.exists(mod.SR_BOOK):
        os.remove(mod.SR_BOOK)
    mod._sr_cycle(st)
    check('无持仓不记信号', len(read_book(mod)) == 0, read_book(mod))

    print('\n【2】涨 300bp（不够 400）→ 不触发')
    st = setup(mod, {SH: (103.00, 103.02)}, held={SH: held(100.0)})
    mod._SR_PEND.clear()
    if os.path.exists(mod.SR_BOOK):
        os.remove(mod.SR_BOOK)
    mod._sr_cycle(st)
    check('+300bp 不触发', len(read_book(mod)) == 0, read_book(mod))

    print('\n【3】涨到 400bp 以上 → 记一条 spike，不发单')
    mod._SENT = []
    mod._SOLD = []
    st = setup(mod, {SH: (104.50, 104.52)}, held={SH: held(100.0)})
    mod._SR_PEND.clear()
    if os.path.exists(mod.SR_BOOK):
        os.remove(mod.SR_BOOK)
    mod._sr_cycle(st)
    rows = read_book(mod)
    spike = [r for r in rows if r.get('kind') == 'spike']
    check('记了一条 spike', len(spike) == 1, rows)
    if spike:
        check('涨幅约 450bp', 440 <= spike[0]['gain_bp'] <= 460, spike[0]['gain_bp'])
        check('卖价取买一 104.50', abs(spike[0]['sell'] - 104.50) < 1e-6, spike[0]['sell'])
        check('成本记 100.0', abs(spike[0]['cost'] - 100.0) < 1e-9, spike[0]['cost'])
        check('标记观察不下单', spike[0]['live'] is False, spike[0]['live'])
    check('没有真发单', len(mod._SENT) == 0 and len(mod._SOLD) == 0, (mod._SENT, mod._SOLD))
    check('进了待买回', SH in mod._SR_PEND, list(mod._SR_PEND))

    print('\n【4】待买回期间不重复触发')
    n0 = len([r for r in read_book(mod) if r.get('kind') == 'spike'])
    st = setup(mod, {SH: (106.00, 106.02)}, held={SH: held(100.0)})
    mod._sr_cycle(st)
    n1 = len([r for r in read_book(mod) if r.get('kind') == 'spike'])
    check('不重复记 spike', n1 == n0, (n0, n1))

    print('\n【5】深市券一律跳过')
    st = setup(mod, {SZ: (104.50, 104.52)}, held={SZ: held(100.0)})
    mod._SR_PEND.clear()
    if os.path.exists(mod.SR_BOOK):
        os.remove(mod.SR_BOOK)
    mod._sr_cycle(st)
    check('深市不触发', len(read_book(mod)) == 0, read_book(mod))

    print('\n【6】跌到卖价 -1% → 记 buyback，净 bp 扣 4')
    mod._SR_PEND.clear()
    mod._SR_PEND[SH] = {'t': _t.time() - 60.0, 'sell': 104.50, 'spike': 450.0}
    st = setup(mod, {SH: (103.40, 103.42)}, held={SH: held(100.0)})
    if os.path.exists(mod.SR_BOOK):
        os.remove(mod.SR_BOOK)
    before_hist = list(mod._SR_PEND)
    mod._sr_cycle(st)
    rows = read_book(mod)
    close = [r for r in rows if r.get('kind') == 'close']
    check('记了一条 close', len(close) == 1, rows)
    if close:
        check('原因 buyback', close[0]['why'] == 'buyback', close[0]['why'])
        check('买入价 103.40', abs(close[0]['buy'] - 103.40) < 1e-6, close[0]['buy'])
        check('净 bp 约 +102', 100 <= close[0]['net_bp'] <= 106, close[0]['net_bp'])
    check('待买回已清', SH not in mod._SR_PEND, list(mod._SR_PEND))

    print('\n【7】1800 秒不回 → timeout 认账')
    mod._SR_PEND.clear()
    mod._SR_PEND[SH] = {'t': _t.time() - 1801.0, 'sell': 104.50, 'spike': 450.0}
    st = setup(mod, {SH: (103.90, 103.92)}, held={SH: held(100.0)})
    before = len([r for r in read_book(mod) if r.get('kind') == 'close'])
    mod._sr_cycle(st)
    after = [r for r in read_book(mod) if r.get('kind') == 'close']
    check('记了一条 timeout', len(after) == before + 1, len(after))
    if len(after) > before:
        check('原因 timeout', after[-1]['why'] == 'timeout', after[-1]['why'])
        check('按卖一 103.92 认账', abs(after[-1]['buy'] - 103.92) < 1e-6, after[-1]['buy'])

    print('\n【8】时段与熔断')
    mod._SR_PEND.clear()
    for hm, name, cost in ((9 * 60 + 20, '09:20 之前', 100.0),
                           (11 * 60 + 25, '11:20 之后', 100.0)):
        st = setup(mod, {SH: (104.50, 104.52)}, held={SH: held(cost)}, hm=hm)
        if os.path.exists(mod.SR_BOOK):
            os.remove(mod.SR_BOOK)
        mod._sr_cycle(st)
        check('%s 不触发' % name, len(read_book(mod)) == 0, read_book(mod))
    st = setup(mod, {SH: (104.50, 104.52)}, held={SH: held(100.0)}, halt=True)
    if os.path.exists(mod.SR_BOOK):
        os.remove(mod.SR_BOOK)
    mod._sr_cycle(st)
    check('熔断后不触发', len(read_book(mod)) == 0, read_book(mod))

    print('\n【9】SR_ON=False → 整段关掉')
    mod.SR_ON = False
    st = setup(mod, {SH: (104.50, 104.52)}, held={SH: held(100.0)})
    if os.path.exists(mod.SR_BOOK):
        os.remove(mod.SR_BOOK)
    mod._sr_cycle(st)
    check('关掉后不记任何东西', len(read_book(mod)) == 0, read_book(mod))

    print('')
    if FAIL:
        print('有失败项（%d 项失败）' % len(FAIL))
        for f in FAIL:
            print('  - %s' % f)
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())


# ---- v19.0 空跑守卫：早退不得写 algo=True ----
import io as _io
_src = _io.open(EMGM3_HOME + r'\projects\00000001-0000-4000-8000-000000000001\main.py',
                encoding='utf-8').read()
check('v19.0 空跑守卫（algo 只在 DONE_HM 之后才记）',
      "if _hm() >= DONE_HM:" in _src and "v19.0 早退" in _src, '缺失')
check('v19.0 审计 filled 标记', "'filled': bool(vol > 0)" in _src, '缺失')
