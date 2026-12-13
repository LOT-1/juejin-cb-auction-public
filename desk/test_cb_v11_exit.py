import importlib.util
import time

path = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
spec = importlib.util.spec_from_file_location('cb_main_v11c', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod._hm = lambda: 10 * 60 + 30
mod._API_POS_FAIL = False
mod._positions = lambda: {'SHSE.110000': {'volume': 100, 'available': 100, 'vwap': 100.0}}
mod._snapshot = lambda syms: {'SHSE.110000': {'price': 98.4}}
mod._save = lambda *a, **k: None
mod._log = lambda *a, **k: None
calls = []
mod._sell = lambda sym, p, reason, px=0, state=None: calls.append(reason)
state = {'positions': {'SHSE.110000': {'entry': 100.0, 'kind': 'vwap', 'stop': -0.015,
                                        'take': 0.015, 'entry_ts': time.time(), 'ts': time.time()}},
         'pending_sell': {}}
mod._exit_cycle(state)
print('calls', calls)
assert calls and 'VWAP止损' in calls[0]
print('VWAP exit test OK')
