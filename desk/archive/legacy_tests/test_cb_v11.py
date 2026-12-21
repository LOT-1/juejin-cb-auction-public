import importlib.util
import sys

BASE = r'C:\Users\user\掘金'
if BASE not in sys.path:
    sys.path.insert(0, BASE)

path = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
spec = importlib.util.spec_from_file_location('cb_main_v11', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import live_feed
live_feed.quote_age = lambda q: 0.0
live_feed.order_book_imbalance = lambda q: 0.25
mod._vwap_metrics = lambda sym: {'vwap': 103.0, 'low': 98.5, 'slope': -0.001, 'bars': 12}
mod._book = lambda sym, q: (99.9, 100.0)
q = {'price': 100.0, 'quotes': [{'bid_p': 99.9, 'ask_p': 100.0}]}
daily = {'SHSE.110000': {'amt20': 1e8}}
rows = mod._vwap_signals({'SHSE.110000': q}, daily)
print('vwap rows', rows)
assert rows and rows[0]['dev'] < 0
print('VWAP signal test OK')
