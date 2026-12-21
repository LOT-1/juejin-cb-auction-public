import importlib.util
import sys
import pandas as pd

BASE = r'C:\Users\user\掘金'
if BASE not in sys.path:
    sys.path.insert(0, BASE)
path = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
spec = importlib.util.spec_from_file_location('cb_main_v11d', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import live_feed
live_feed.cb_bars = lambda *a, **k: None
fake = pd.DataFrame({
    'eob': ['2026-12-09 09:31:00', '2026-12-09 09:32:00', '2026-12-09 09:33:00', '2026-12-09 09:34:00'],
    'close': [100.0, 100.5, 101.0, 100.8],
    'low': [99.8, 100.0, 100.5, 100.2],
    'amount': [1e6, 1e6, 1e6, 1e6],
    'volume': [1e4, 1e4, 1e4, 1e4],
})
mod.history = lambda *a, **k: fake
mod._VWAP_CACHE.clear()
m = mod._vwap_metrics('SHSE.110000')
print(m)
assert m and abs(m['vwap'] - 100.0) < 0.01
print('VWAP metric fallback test OK')
