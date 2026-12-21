import importlib.util
import sys

BASE = r'C:\Users\user\掘金'
if BASE not in sys.path:
    sys.path.insert(0, BASE)

path = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
spec = importlib.util.spec_from_file_location('cb_main', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

import live_feed
live_feed.market_temperature = lambda ttl=15: {'zt': 80, 'zb': 10, 'seal_rate': 0.7}
print('normal', mod._market_guard([{}] * 3, False))
print('cluster', mod._market_guard([{}] * 10, True))

live_feed.market_temperature = lambda ttl=15: {'zt': 5, 'zb': 1, 'seal_rate': 0.2}
print('crash', mod._market_guard([{}] * 10, True))

for name, rets in [('edge_hard', [-0.01] * 20), ('edge_ok', [0.001] * 20), ('edge_half', [-0.001] * 20)]:
    state = {'trades': [{'ret': r} for r in rets]}
    print(name, mod._edge_scale(state))
