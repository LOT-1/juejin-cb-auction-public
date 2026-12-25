from env_paths import GM_HOME, EMGM3_HOME
import importlib.util
import sys

BASE = GM_HOME
if BASE not in sys.path:
    sys.path.insert(0, BASE)
path = EMGM3_HOME + r'\projects\00000002-0000-4000-8000-000000000002\main.py'
spec = importlib.util.spec_from_file_location('a_main_v75', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod._API_POS_FAIL = False
mod._positions = lambda: {'SZSE.002338': {'volume': 100, 'available': 100, 'vwap': 10.0}}
mod._save = lambda *a, **k: None
mod._log = lambda *a, **k: None
mod._today = lambda: '2026-12-09'
calls = []
mod._sell = lambda sym, p, reason, px=0, state=None: calls.append(reason) or True
import live_feed
live_feed.quote_age = lambda q: 0.0
state = {'positions': {'SZSE.002338': {'entry': 10.0, 'date': '2026-12-08', 'module': 'S3',
                                       'stop': -0.03, 'take': 0.03, 'peak': 10.0}}}
q = {'SZSE.002338': {'price': 10.35, 'open': 10.1}}      # +3.5%，越过 3% 阈值
mod._exit_prev(state, q)
assert not calls, calls
assert state['positions']['SZSE.002338'].get('trail') is True
calls.clear()
q2 = {'SZSE.002338': {'price': 9.99, 'open': 10.1}}      # 次日仍不达 3% 就按隔日兑现走
mod._exit_prev(state, q2)
assert calls and '隔日兑现' in calls[0], calls
print('01 v75 gap-hold test OK', calls)
