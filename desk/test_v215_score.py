# coding=utf-8
"""v21.5：RRST 启发打分风险中性化（_pca_loadings / _rrst_neutral / _daily_cache / _rank_cands）。

锁死以下事实：
  1) 常量：γ=0.30、Lh=40、k=3、λ=0.01、缓存 version=16、拉取 48 根日线
  2) _pca_loadings：合成因子数据上复现 numpy 参考；剔除有效天数<80% 的券；只用最近 Lh 日
     （改更早的数据结果不变）；数据不足（<10 日 / <20 只）返回 {}
  3) _rrst_neutral：与 numpy 参考逐元素一致；γ=1 时残差对暴露正交（岭回归）；
     γ=0.3 是 z(f) 与 z(resid) 的凸组合；缺 vol20 → 原样退回；fac 部分缺失按 0 补齐；
     vol20 部分缺失按中位数补；n=1 / 常量输入不炸
  4) _rank_cands：无 vol20 时与 v20.8 旧公式逐元素一致；有 vol20/fac 时按中性分排序；
     RRST_ON=False 退回旧分；单只候选原样返回
  5) _daily_cache：新字段 vol20 与手册一致；fac 与 _pca_loadings 参考一致；version 16；
     count=48；今日未收盘 bar 先丢再算（fac 不含今日）；旧 version 15 缓存不命中会重建；
     缓存命中不重拉；_universe 透传 vol20/fac
  6) _plan：选出的前 5 与 _rank_cands 排序一致，限价=昨收，仓位口径不变
"""
from __future__ import print_function
from env_paths import GM_HOME, EMGM3_HOME

import datetime
import json
import math
import os
import sys

import numpy as np
import pandas as pd

import test_v181_grid as base

mod = base.load()
ROOT = GM_HOME
FAIL = []
LOGS = []


def check(name, cond, extra=''):
    if cond:
        print('  ok   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, extra))
        FAIL.append(name)


def _zrow(a):
    a = np.asarray(a, float)
    sd = a.std(ddof=1)
    return (a - a.mean()) / sd if sd > 1e-12 else np.zeros_like(a)


def _ref_neutral(f, rows, uni, gamma=0.30, k=3, lam=0.01, use_fac=True):
    vols = [float((uni.get(s) or {}).get('vol20') or 0.0) for s, _ in rows]
    valid = sorted(v for v in vols if v > 0)
    med = valid[len(valid) // 2]
    vols = [v if v > 0 else med for v in vols]
    zlv = _zrow(np.log(np.maximum(np.array(vols) * 100.0, 0.05)))
    cols = [zlv, zlv ** 2]
    moms = [float((uni.get(s) or {}).get('mom5') or 0.0) for s, _ in rows]
    cols.append(_zrow(pd.Series(moms).rank().values))
    if use_fac:
        fac = []
        for s, _ in rows:
            b = (uni.get(s) or {}).get('fac')
            fac.append(list(b) if b else [0.0] * k)
        for j in range(k):
            cols.append(_zrow([fac[r][j] for r in range(len(rows))]))
    X = np.column_stack(cols)
    Xc = X - X.mean(0)
    fv = np.asarray(f, float)
    beta = np.linalg.solve(Xc.T @ Xc + lam * np.eye(Xc.shape[1]), Xc.T @ fv)
    res = fv - Xc @ beta
    return (1 - gamma) * _zrow(fv) + gamma * _zrow(res)


def test_const():
    print('\n【0】常量')
    check('RRST_ON=True', mod.RRST_ON is True, mod.RRST_ON)
    check('RRST_GAMMA=0.30', abs(mod.RRST_GAMMA - 0.30) < 1e-12, mod.RRST_GAMMA)
    check('RRST_LH=40', mod.RRST_LH == 40, mod.RRST_LH)
    check('RRST_K=3', mod.RRST_K == 3, mod.RRST_K)
    check('RRST_LAMBDA=0.01', abs(mod.RRST_LAMBDA - 0.01) < 1e-12, mod.RRST_LAMBDA)
    check('DAILY_VERSION=16', mod.DAILY_VERSION == 16, mod.DAILY_VERSION)
    check('DAILY_BARS=48', mod.DAILY_BARS == 48, mod.DAILY_BARS)
    check('TAG 仍 ***ST-v20.8（版本闸不破）', mod.TAG == '***ST-v20.8', mod.TAG)


def _synth_returns(n_sym=30, n_day=45, seed=7):
    rng = np.random.default_rng(seed)
    F = rng.normal(size=(n_day, 2))
    L = rng.normal(size=(n_sym, 2))
    R = F @ L.T + 0.35 * rng.normal(size=(n_day, n_sym))
    dates = ['2026-01-%02d' % (d + 1) for d in range(n_day)]
    syms = ['S%02d' % i for i in range(n_sym)]
    return dates, syms, R


def test_pca():
    print('\n【1】_pca_loadings')
    dates, syms, R = _synth_returns()
    ret_of = {s: {dates[t]: float(R[t, j]) for t in range(len(dates))} for j, s in enumerate(syms)}
    fac = mod._pca_loadings(ret_of, Lh=40, k=3)
    check('返回 30 只', len(fac) == 30, len(fac))
    check('每只 3 维', all(len(v) == 3 for v in fac.values()), [len(v) for v in fac.values()][:3])
    # numpy 参考
    W = R[-40:]
    W = W - W.mean(0)
    W = W / W.std(0, ddof=1)
    G = W @ W.T / W.shape[1]
    _w, v = np.linalg.eigh(G)
    B = W.T @ v[:, -3:][:, ::-1]
    diff = max(abs(fac[s][j] - B[i, j]) for i, s in enumerate(syms) for j in range(3))
    check('与 numpy 参考一致 (<1e-8)', diff < 1e-8, diff)

    # 更早 5 天的数据被改掉 → 最近 40 日窗口不含它们，结果不变
    R2 = R.copy()
    R2[:5] *= 100.0
    ret2 = {s: {dates[t]: float(R2[t, j]) for t in range(len(dates))} for j, s in enumerate(syms)}
    fac2 = mod._pca_loadings(ret2, Lh=40, k=3)
    d2 = max(abs(fac[s][j] - fac2[s][j]) for s in fac for j in range(3))
    check('只用最近 Lh=40 日（改更早数据不变）', d2 < 1e-12, d2)

    # 缺失 >20% 的券剔除；缺失 ≤20% 的券保留
    ret3 = {s: dict(m) for s, m in ret_of.items()}
    drop_s = syms[0]
    for d in dates[-40:][:9]:          # 9/40 = 22.5% 缺失
        del ret3[drop_s][d]
    keep_s = syms[1]
    for d in dates[-40:][:5]:          # 5/40 = 12.5% 缺失
        del ret3[keep_s][d]
    fac3 = mod._pca_loadings(ret3, Lh=40, k=3)
    check('缺失 22.5% 的券被剔除', drop_s not in fac3 and len(fac3) == 29, len(fac3))
    check('缺失 12.5% 的券保留', keep_s in fac3, keep_s)

    # 数据不足
    ret_short = {s: {d: ret_of[s][d] for d in dates[:9]} for s in syms}
    check('<10 个交易日返回 {}', mod._pca_loadings(ret_short, Lh=40, k=3) == {}, '')
    ret_few = {s: ret_of[s] for s in syms[:19]}
    check('<20 只返回 {}', mod._pca_loadings(ret_few, Lh=40, k=3) == {}, '')


def _synth_cands(n=24, seed=11):
    rng = np.random.default_rng(seed)
    syms = ['C%02d' % i for i in range(n)]
    rows = [(syms[i], float(rng.normal(-0.02, 0.01))) for i in range(n)]
    uni = {}
    for i, s in enumerate(syms):
        uni[s] = {
            'pre_close': 100.0, 'amt20': float(5e7 * math.exp(rng.normal(0, 0.3))),
            'mom5': float(rng.normal(0, 0.03)), 'ret1': float(rng.normal(0, 0.01)),
            'vol20': float(abs(rng.normal(0.015, 0.006)) + 0.002),
            'fac': [float(x) for x in rng.normal(0, 1, 3)],
        }
    f = [float(x) for x in rng.normal(0, 1, n)]
    return rows, uni, f, syms


def test_neutral():
    print('\n【2】_rrst_neutral')
    rows, uni, f, syms = _synth_cands()
    old = (mod.RRST_GAMMA, mod.RRST_ON, mod.RRST_K)
    try:
        mod.RRST_GAMMA = 0.30
        mod.RRST_ON = True
        out = np.array(mod._rrst_neutral(f, rows, uni))
        ref = _ref_neutral(f, rows, uni)
        check('γ=0.30 与 numpy 参考一致 (<1e-9)', np.max(np.abs(out - ref)) < 1e-9,
              float(np.max(np.abs(out - ref))))
        check('长度不变', len(out) == len(f), len(out))
        # γ=1：残差对每个暴露正交
        mod.RRST_GAMMA = 1.0
        out1 = np.array(mod._rrst_neutral(f, rows, uni))
        ref1 = _ref_neutral(f, rows, uni, gamma=1.0)
        check('γ=1 与参考一致', np.max(np.abs(out1 - ref1)) < 1e-9, float(np.max(np.abs(out1 - ref1))))
        vols = [uni[s]['vol20'] for s, _ in rows]
        zlv = _zrow(np.log(np.array(vols) * 100.0))
        moms = pd.Series([uni[s]['mom5'] for s, _ in rows]).rank().values
        exps = [zlv, zlv ** 2 - (zlv ** 2).mean(), _zrow(moms)]
        for j in range(3):
            exps.append(_zrow([uni[s]['fac'][j] for s, _ in rows]))
        cors = [float(np.corrcoef(out1, x)[0, 1]) for x in exps]
        check('γ=1 残差与 6 个暴露列相关≈0 (<0.01)', max(abs(c) for c in cors) < 0.01, cors)
        check('γ=1 方差归一到 ~1', abs(out1.std(ddof=1) - 1.0) < 1e-6, out1.std(ddof=1))
        mod.RRST_GAMMA = 0.30
        # γ=0.3：确实混合了原始 z(f)
        zf = _zrow(f)
        check('γ=0.3 与 z(f) 正相关且不等于 z(f)', np.corrcoef(out, zf)[0, 1] > 0.5
              and np.max(np.abs(out - zf)) > 1e-3, float(np.corrcoef(out, zf)[0, 1]))

        # 缺 vol20（全 0）→ 原样退回 f
        uni0 = {s: dict(u, vol20=0.0) for s, u in uni.items()}
        check('无 vol20 → 退回原 f', mod._rrst_neutral(f, rows, uni0) == list(f), '')
        # 缺 fac → 仅用 Z 残差化（与参考无 fac 一致）
        unif = {s: dict(u, fac=[]) for s, u in uni.items()}
        out_nf = np.array(mod._rrst_neutral(f, rows, unif))
        ref_nf = _ref_neutral(f, rows, unif, use_fac=False)
        check('缺 fac → 只用 Z 残差化（与参考一致）', np.max(np.abs(out_nf - ref_nf)) < 1e-9,
              float(np.max(np.abs(out_nf - ref_nf))))
        # fac 部分缺失 → 缺失按 0 补
        unip = {s: (dict(u) if i % 2 == 0 else dict(u, fac=[])) for i, (s, u) in enumerate(uni.items())}
        out_p = np.array(mod._rrst_neutral(f, rows, unip))
        ref_p = _ref_neutral(f, rows, unip)
        check('fac 部分缺失按 0 补（与参考一致）', np.max(np.abs(out_p - ref_p)) < 1e-9,
              float(np.max(np.abs(out_p - ref_p))))
        # vol20 部分缺失 → 中位数补
        univ = {s: (dict(u) if i % 3 else dict(u, vol20=0.0)) for i, (s, u) in enumerate(uni.items())}
        out_v = np.array(mod._rrst_neutral(f, rows, univ))
        ref_v = _ref_neutral(f, rows, univ)
        check('vol20 部分缺失按中位数补（与参考一致）', np.max(np.abs(out_v - ref_v)) < 1e-9,
              float(np.max(np.abs(out_v - ref_v))))
        # 边界
        check('n=1 原样返回', mod._rrst_neutral([1.0], rows[:1], uni) == [1.0], '')
        cst = [3.0] * len(f)
        outc = mod._rrst_neutral(cst, rows, uni)
        check('常量 f 不炸且长度不变', len(outc) == len(f), outc[:2])
        # RRST_ON=False → 原样
        mod.RRST_ON = False
        check('RRST_ON=False → 原样', mod._rrst_neutral(f, rows, uni) == list(f), '')
    finally:
        mod.RRST_GAMMA, mod.RRST_ON, mod.RRST_K = old


def test_rank():
    print('\n【3】_rank_cands 兼容与切换')
    rows, uni, f0, syms = _synth_cands(n=16, seed=13)
    # 旧公式参考
    gaps = [-g for _, g in rows]
    moms = [uni[s]['mom5'] for s, _ in rows]
    amts = [uni[s]['amt20'] for s, _ in rows]

    def zs(a):
        a = np.asarray(a, float)
        sd = a.std(ddof=0)
        return (a - a.mean()) / sd if sd > 1e-12 else a * 0

    exp = 0.4 * zs(gaps) + 0.4 * zs(moms) + 0.2 * zs(amts)
    # 无 vol20/fac 的旧 universe
    uni_old = {s: {k: v for k, v in u.items() if k in ('pre_close', 'amt20', 'mom5', 'ret1')}
               for s, u in uni.items()}
    rk_old = mod._rank_cands(rows, uni_old)
    got = dict(rk_old)
    check('无 vol20 → 与 v20.8 旧公式逐元素一致',
          max(abs(got[s] - exp[i]) for i, (s, _) in enumerate(rows)) < 1e-12,
          max(abs(got[s] - exp[i]) for i, (s, _) in enumerate(rows)))
    order_ref = sorted(range(len(rows)), key=lambda i: -exp[i])
    check('无 vol20 → 排序与旧公式一致', [s for s, _ in rk_old] == [rows[i][0] for i in order_ref], '')
    # 有 vol20/fac → 中性分排序
    rk_new = mod._rank_cands(rows, uni)
    check('有字段 → 数量与集合不变', len(rk_new) == len(rows) and set(s for s, _ in rk_new) == set(syms), '')
    sc_map = dict(rk_new)
    ref = _ref_neutral([float(exp[i]) for i in range(len(rows))], rows, uni)
    check('有字段 → 分值=中性分（与参考一致）',
          max(abs(sc_map[rows[i][0]] - ref[i]) for i in range(len(rows))) < 1e-9,
          max(abs(sc_map[rows[i][0]] - ref[i]) for i in range(len(rows))))
    check('有字段 → 与旧排序不同（确实生效）',
          [s for s, _ in rk_new] != [s for s, _ in rk_old], '排序未变化')
    # RRST_ON=False
    old = mod.RRST_ON
    try:
        mod.RRST_ON = False
        rk_off = mod._rank_cands(rows, uni)
        check('RRST_ON=False → 退回旧公式', [s for s, _ in rk_off] == [s for s, _ in rk_old]
              and max(abs(dict(rk_off)[s] - got[s]) for s in syms) < 1e-12, '')
    finally:
        mod.RRST_ON = old
    check('单只候选原样返回', mod._rank_cands(rows[:1], uni) == rows[:1], '')


def _hist_frame(last_date, n, sym_i, seed=23, add_today=None):
    rng = np.random.default_rng(seed + sym_i)
    d0 = datetime.datetime.strptime(last_date, '%Y-%m-%d').date()
    rows = []
    px = 100.0
    for i in range(n):
        e = d0 - datetime.timedelta(days=n - 1 - i)
        px *= float(math.exp(rng.normal(0, 0.012)))
        rows.append({'open': px * 0.999, 'close': px, 'high': px * 1.02, 'low': px * 0.98,
                     'volume': 1000.0, 'amount': float(5e7 * (1 + 0.01 * rng.normal())),
                     'eob': str(e)})
    if add_today is not None:
        td, tpx = add_today
        rows.append({'open': tpx, 'close': tpx, 'high': tpx * 1.02, 'low': tpx * 0.98,
                     'volume': 1000.0, 'amount': 6e7, 'eob': td})
    return pd.DataFrame(rows)


def test_daily_cache():
    print('\n【4】_daily_cache v21.5 字段 + version + 命中')
    if ROOT not in sys.path:
        sys.path.append(ROOT)
    import live_feed

    N_SYM, N_BAR = 25, 52
    syms = ['SHSE.%06d' % (110000 + i) for i in range(N_SYM)]
    LAST = '2026-12-18'
    frames = {s: _hist_frame(LAST, N_BAR, i) for i, s in enumerate(syms)}
    CALLS = {'uni': 0, 'hist': 0, 'counts': []}

    def fake_uni(n):
        CALLS['uni'] += 1
        return list(syms)

    def fake_hist(symbol, frequency='1d', count=30, fields=None, df=True, **kw):
        CALLS['hist'] += 1
        CALLS['counts'].append(count)
        return frames[symbol].copy()

    saved = (mod.history_n, mod._prev_trading_day, mod._today, mod._sec, mod._now, mod._log,
             getattr(live_feed, 'cb_universe', None))
    try:
        live_feed.cb_universe = fake_uni
        mod.history_n = fake_hist
        mod._prev_trading_day = lambda day: datetime.date(2026, 12, 18)
        mod._today = lambda: '2026-12-21'
        mod._sec = lambda: 9 * 3600 + 30 * 60
        mod._now = lambda: datetime.datetime(2026, 12, 21, 9, 8, 0)
        mod._log = lambda msg: LOGS.append(str(msg))
        mod._DAILY_STALE.update({'ts': 0.0, 'log': 0.0, 'dd': ''})
        try:
            os.remove(mod.CACHE_PATH)
        except Exception:
            pass
        rows = mod._daily_cache(force=True)
        check('重建 25 只', len(rows) == N_SYM, len(rows))
        check('history_n count=48', CALLS['counts'] and set(CALLS['counts']) == {48},
              set(CALLS['counts']))
        cache = mod._load(mod.CACHE_PATH)
        check('缓存 version=16', int(cache.get('version') or 0) == 16, cache.get('version'))
        check('缓存 data_date=2026-12-18', cache.get('data_date') == LAST, cache.get('data_date'))
        check('每行有 vol20>0', all(float(rows[s].get('vol20') or 0) > 0 for s in syms), '')
        check('每行 fac 3 维', all(isinstance(rows[s].get('fac'), list) and len(rows[s]['fac']) == 3
                                  for s in syms), '')

        # vol20 手册核对
        s0 = syms[0]
        cl = frames[s0]['close'].astype(float).values
        rets = cl[1:] / cl[:-1] - 1.0
        v_ref = float(np.std(rets[-20:], ddof=1))
        check('vol20 = 最近 20 个日收益样本标准差', abs(rows[s0]['vol20'] - v_ref) < 1e-12,
              (rows[s0]['vol20'], v_ref))

        # fac 与 _pca_loadings 参考逐只一致
        ret_of = {}
        for s in syms:
            cl = frames[s]['close'].astype(float).values
            ds = [str(x) for x in frames[s]['eob'].tolist()]
            ret_of[s] = {ds[j]: float(cl[j] / cl[j - 1] - 1.0) for j in range(1, len(cl))}
        ref_fac = mod._pca_loadings(ret_of, Lh=40, k=3)
        dfac = max(abs(rows[s]['fac'][j] - ref_fac[s][j]) for s in syms for j in range(3))
        check('fac 与 _pca_loadings 参考一致 (舍入 1e-8)', dfac < 1e-8, dfac)
        check('fac 不是全零', max(abs(x) for s in syms for x in rows[s]['fac']) > 1e-3, '')

        # 缓存命中
        CALLS.update({'uni': 0, 'hist': 0})
        rows2 = mod._daily_cache()
        check('有效缓存直接命中（不重拉）', CALLS['uni'] == 0 and CALLS['hist'] == 0
              and len(rows2) == N_SYM, CALLS)

        # 旧 version 15 不命中 → 重建
        old_cache = mod._load(mod.CACHE_PATH)
        old_cache['version'] = 15
        mod._write_json(mod.CACHE_PATH, old_cache)
        CALLS.update({'uni': 0, 'hist': 0})
        rows3 = mod._daily_cache()
        check('旧 version 15 不命中 → 重建为 16',
              CALLS['hist'] == N_SYM and int(mod._load(mod.CACHE_PATH).get('version')) == 16, CALLS)

        # 今日未收盘 bar（含巨大涨幅）必须先丢掉：fac / vol20 / pre_close 都不含它
        TODAY = '2026-12-21'
        frames_t = {s: _hist_frame(LAST, N_BAR, i, add_today=(TODAY, 9999.0))
                    for i, s in enumerate(syms)}
        for s in syms:
            frames_t[s] = frames_t[s].copy()
            # _hist_frame 的 add_today 把 open/close 都设为 9999，但 eob 顺序是今日；保证 close 最后一根
        saved_frames = dict(frames)
        frames.clear()
        frames.update(frames_t)
        mod._today = lambda: TODAY
        mod._prev_trading_day = lambda day: datetime.date(2026, 12, 18)
        try:
            os.remove(mod.CACHE_PATH)
        except Exception:
            pass
        rows_t = mod._daily_cache(force=True)
        check('今日未收盘 bar 已丢：pre_close=周五收盘',
              abs(rows_t[s0]['pre_close'] - saved_frames[s0]['close'].iloc[-1]) < 1e-9,
              (rows_t[s0]['pre_close'], saved_frames[s0]['close'].iloc[-1]))
        dfac_t = max(abs(rows_t[s]['fac'][j] - ref_fac[s][j]) for s in syms for j in range(3))
        check('今日未收盘 bar 不进 fac', dfac_t < 1e-6, dfac_t)
        check('今日未收盘 bar 不进 vol20',
              abs(rows_t[s0]['vol20'] - v_ref) < 1e-12, (rows_t[s0]['vol20'], v_ref))

        # _universe 透传
        uni = mod._universe(rows_t)
        check('_universe 正常过滤后仍 >=20 只', len(uni) >= 20, len(uni))
        check('_universe 透传 vol20/fac',
              all(abs(uni[s]['vol20'] - rows_t[s]['vol20']) < 1e-12 and uni[s]['fac'] == rows_t[s]['fac']
                  for s in uni), '')
    finally:
        (mod.history_n, mod._prev_trading_day, mod._today, mod._sec, mod._now, mod._log,
         orig_uni) = saved
        if orig_uni is not None:
            live_feed.cb_universe = orig_uni
        frames.clear()


def test_plan():
    print('\n【5】_plan 集成：排序来自 _rank_cands，限价/仓位不变')
    rows, uni, _f, syms = _synth_cands(n=12, seed=31)
    quotes = {}
    for s, g in rows:
        pc = uni[s]['pre_close']
        quotes[s] = {'open': pc * (1.0 + max(g, -0.055)), 'price': pc}
    # 让所有 gap 落在 [-6%,-0.2%]
    for s in syms:
        g = [gg for ss, gg in rows if ss == s][0]
        gg2 = min(max(g, -0.055), -0.004)
        uni[s]['pre_close'] = 100.0
        quotes[s] = {'open': 100.0 * (1.0 + gg2), 'price': 100.0}
    # 组装与 _plan 相同的 rows 过滤
    filt = []
    for s in syms:
        g = quotes[s]['open'] / 100.0 - 1.0
        if mod.GAP_LO - 1e-9 <= g <= mod.AUC_SOFT + 1e-9 and uni[s]['ret1'] >= mod.RET1_FLOOR - 1e-9:
            filt.append((s, g))
    rk = mod._rank_cands(filt, uni)
    # 固定自适应参数为空，避免外部 adaptive_params 影响仓位断言
    saved_adapt = mod.ADAPT_CACHE
    try:
        mod.ADAPT_CACHE = {}
        mode, plan, ind = mod._plan(uni, quotes, max_orders=5)
        check('mode=open0930', mode == 'open0930', mode)
        check('选出 min(5,候选) 只', len(plan) == min(5, len(filt)), (len(plan), len(filt)))
        check('顺序 = _rank_cands 前 N', [p[0] for p in plan] == [s for s, _ in rk[:len(plan)]],
              ([p[0] for p in plan], [s for s, _ in rk[:len(plan)]]))
        check('限价 = 昨收（AUC_LIM_PREM=0）',
              all(abs(p[1] - mod._floor_px(100.0)) < 1e-9 for p in plan), [p[1] for p in plan])
        w_exp = min(mod.MAX_EXPOSURE / len(plan), mod.MAX_W_SINGLE)
        check('仓位 = min(90%/n, 45%)', all(abs(p[2] - w_exp) < 1e-12 for p in plan),
              ([p[2] for p in plan], w_exp))
    finally:
        mod.ADAPT_CACHE = saved_adapt


def main():
    test_const()
    test_pca()
    test_neutral()
    test_rank()
    test_daily_cache()
    test_plan()
    print('\n==== v21.5 %s ====' % ('PASS' if not FAIL else 'FAIL: %d' % len(FAIL)))
    return 0 if not FAIL else 1


if __name__ == '__main__':
    sys.exit(main())