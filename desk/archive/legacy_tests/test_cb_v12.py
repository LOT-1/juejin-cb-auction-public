import importlib.util
import sys

BASE = r'C:\Users\user\掘金'
if BASE not in sys.path:
    sys.path.insert(0, BASE)
path = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
spec = importlib.util.spec_from_file_location('cb_main_v12', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import live_feed
live_feed.quote_age = lambda q: 0.0
mod._book = lambda sym, q: (99.9, 100.0)
q = {'price': 98.2, 'open': 98.0, 'quotes': [{'bid_p': 98.1, 'ask_p': 98.2}]}
d = {'pre_close': 100.0, 'ma20': 105.0, 'amt20': 1e8, 'vol_ratio_prev': 0.5,
     'range_prev': 0.03, 'close_pos_prev': 0.5, 'lower_shadow_prev': 0.01}
rows = mod._gap_signals({'SHSE.110000': q}, {'SHSE.110000': d})
print('rows', rows)
assert rows and rows[0]['cp'] == 0.5
assert abs(rows[0]['score'] - (-(98.0 / 100.0 - 1.0) - 0.10 * 0.03)) < 1e-9
# v13.0：close_pos 只过滤 >0.95；长下影不硬过滤
assert mod._gap_signals({'SHSE.110000': q}, {'SHSE.110000': dict(d, close_pos_prev=0.90)})
assert not mod._gap_signals({'SHSE.110000': q}, {'SHSE.110000': dict(d, close_pos_prev=0.99)})
assert mod._gap_signals({'SHSE.110000': q}, {'SHSE.110000': dict(d, lower_shadow_prev=0.03)})
print('v13.1 gap score/filter test OK')

