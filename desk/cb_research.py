# -*- coding: utf-8 -*-
"""转债轮动：几族打分的第一轮对照。"""
import sys
import time

sys.path.insert(0, r'C:\Users\user\掘金\desk')
import cb_bt as cb  # noqa: E402

t0 = time.time()
P, A = cb.load_panel()
print('面板', P.shape, P.index.min().date(), P.index.max().date(), '%.1fs' % (time.time() - t0))

tests = [
    ('等权全池（周）', cb.score_price, dict(N=1000, freq='W')),
    ('低价10（周）', cb.score_price, dict(N=10, freq='W')),
    ('低价20（周）', cb.score_price, dict(N=20, freq='W')),
    ('低价10 上限120（周）', cb.score_price, dict(N=10, freq='W', pmax=120)),
    ('低价10 上限130（周）', cb.score_price, dict(N=10, freq='W', pmax=130)),
    ('动量20 前10（周）', cb.score_mom, dict(N=10, freq='W', pmax=140)),
    ('反转20 前10（周）', cb.score_rev, dict(N=10, freq='W', pmax=140)),
    ('低波20 前10（周）', cb.score_lowvol, dict(N=10, freq='W', pmax=130)),
    ('低价10（月）', cb.score_price, dict(N=10, freq='M')),
    ('低价20（月）', cb.score_price, dict(N=20, freq='M')),
]

for name, fn, kw in tests:
    r, tc, w = cb.run(P, A, fn, **kw)
    s = cb.report(name, r)
print('done %.1fs' % (time.time() - t0))
