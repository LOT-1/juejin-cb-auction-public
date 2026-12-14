# coding=utf-8
"""Z7：09:31 vs 10:00 出场的样本外检验

Z4 只给了一个全样本均值（+0.5065% → +0.9299%）。单项提升 84%、同时又和 P3 的
旧结论打架，这种量级必须过四道关，任何一道不过就不该上线：

  1. 前后半段：两个半段都要赢，且不能全靠某一段
  2. 逐月：至少 4/6 个月赢
  3. 留一月：去掉任何单月后仍为正（防"一个月撑全样本"）
  4. 分块 bootstrap：5 日块、2000 次，看 95% 区间下界是否 > 0
"""
from __future__ import print_function

import numpy as np
import pandas as pd

import bt_exit_band as Z

NBOOT = 2000
BLOCK = 5


def series(t):
    """自己算，bt_exit_band.run 只认 e931/e1000/band，没有 e1030。"""
    out = {}
    key = {'e931': 'n931', 'e1000': 'n1000', 'e1030': 'n1030'}
    for sc, col in key.items():
        daily = []
        for day, g in t.groupby('date'):
            c = g[(g['gap'] >= -6.0) & (g['gap'] <= -0.4) &
                  (g['amt20'] >= 2e7) & (g['prev'] >= 90) & (g['prev'] <= 250) &
                  (g['ret1'] >= -5.0)]
            if not len(c):
                daily.append(0.0)
                continue
            sc_ = 0.4 * Z.zs(-c['gap']) + 0.4 * Z.zs(c['mom5']) + 0.2 * Z.zs(c['amt20'])
            sub = c.assign(score=sc_).sort_values('score', ascending=False).head(5)
            w = min(Z.CAP / len(sub), Z.W_MAX)
            daily.append((sub[col].values * w).sum() / 100.0)
        out[sc] = np.array(daily)
    return out


def stats(v):
    mu = v.mean()
    tv = mu / (v.std(ddof=1) / np.sqrt(len(v)))
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    return mu, tv, (v > 0).mean() * 100, dd


def block_boot(d, nboot=NBOOT):
    n = len(d)
    nb = int(np.ceil(n / float(BLOCK)))
    means = np.empty(nboot)
    for i in range(nboot):
        starts = np.random.randint(0, n - BLOCK + 1, nb)
        s = np.concatenate([d[a:a + BLOCK] for a in starts])[:n]
        means[i] = s.mean()
    return np.percentile(means, [2.5, 50, 97.5])


def main():
    t = Z.build()
    days = np.array(sorted(t['date'].unique()))
    print('样本 %d 日（%s ~ %s），%d 只\n' %
          (len(days), days[0], days[-1], t['sym'].nunique()))

    v = series(t)
    print('【全样本】')
    print('%-8s %10s %8s %8s %9s' % ('出场', '日均', 't', '胜率', '回撤'))
    for sc, lab in (('e931', '09:31'), ('e1000', '10:00'), ('e1030', '10:30')):
        mu, tv, wr, dd = stats(v[sc])
        print('%-8s %+9.4f%% %+8.2f %7.1f%% %8.2f%%' % (lab, mu, tv, wr, dd))

    d1000 = v['e1000'] - v['e931']
    d1030 = v['e1030'] - v['e931']

    print('\n【1】前后半段（各 %d 日）' % (len(days) // 2))
    h = len(days) // 2
    for lab, sl in (('前半', slice(0, h)), ('后半', slice(h, None))):
        a, b = v['e931'][sl], v['e1000'][sl]
        d = b - a
        tv = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        print('  %s  09:31 %+.4f%%  10:00 %+.4f%%  差 %+.4f%%  t=%+.2f  %s'
              % (lab, a.mean(), b.mean(), d.mean(), tv,
                 '赢' if d.mean() > 0 else '输'))

    print('\n【2】逐月（10:00 - 09:31）')
    df = pd.DataFrame({'date': pd.to_datetime(list(days)),
                       'd': d1000, 'd30': d1030})
    df['ym'] = df['date'].dt.strftime('%Y-%m')
    win = 0
    for ym, g in df.groupby('ym'):
        s = g['d'].mean()
        sig = '  ' if abs(s) < 0.02 else ''
        print('  %s  %+8.4f%%  n=%2d%s' % (ym, s, len(g), sig))
        win += 1 if s > 0 else 0
    print('  胜 %d/%d 个月' % (win, df['ym'].nunique()))

    print('\n【3】留一月（去掉该月后 10:00-09:31 的均值）')
    worst = 9e9
    for ym in sorted(df['ym'].unique()):
        s = df.loc[df['ym'] != ym, 'd'].mean()
        worst = min(worst, s)
        print('  去掉 %s  %+.4f%%' % (ym, s))
    print('  最差留一 %+.4f%%  %s' % (worst, 'OK' if worst > 0 else '不过'))

    print('\n【4】分块 bootstrap（%d 日块 × %d 次）' % (BLOCK, NBOOT))
    for lab, d in (('10:00 - 09:31', d1000), ('10:30 - 09:31', d1030)):
        lo, mid, hi = block_boot(d)
        print('  %-14s 均值 %+.4f%%  95%%区间 [%+.4f%%, %+.4f%%]  %s'
              % (lab, d.mean(), lo, hi, '显著' if lo > 0 else '不显著'))

    print('\n【5】10:30 的诱惑：')
    mu30, tv30, wr30, dd30 = stats(v['e1030'])
    print('  日均 %+.4f%%（比 10:00 再高 %+.4f%%），t=%+.2f，回撤 %.2f%%'
          % (mu30, mu30 - stats(v['e1000'])[0], tv30, dd30))
    print('  注：10:30 是趋势外推的第三步，10:00 是"竞价后第一个半小时结束"这个自然边界。')


if __name__ == '__main__':
    np.random.seed(20261215)
    main()