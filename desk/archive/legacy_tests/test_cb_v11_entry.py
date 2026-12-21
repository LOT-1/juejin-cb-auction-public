import importlib.util
import sys

BASE = r'C:\Users\user\掘金'
if BASE not in sys.path:
    sys.path.insert(0, BASE)

path = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'
spec = importlib.util.spec_from_file_location('cb_main_v11b', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod._hm = lambda: 10 * 60 + 30
mod._positions = lambda: {}
mod._API_POS_FAIL = False
mod._save = lambda *a, **k: None
mod._log = lambda *a, **k: None
mod._buy = lambda sym, px, state, weight=0: True
mod._vwap_signals = lambda q, d: [{'symbol': 'SHSE.110000', 'px': 100.0, 'dev': -0.029,
                                  'vwap': 103.0, 'slope': -0.001, 'imb': 0.25,
                                  'score': 0.16, 'amt20': 1e8}]
state = {'date': mod._today(), 'positions': {}, 'pending': {}, 'entry_meta': {},
         'vwap_entries': {'date': mod._today(), 'count': 0, 'symbols': {}},
         'vwap_seen': {'date': mod._today(), 'items': {}},
         'last_exit': {}, 'halt': False}
mod._entry_vwap(state, {'SHSE.110000': {'amt20': 1e8}}, {'SHSE.110000': {'price': 100.0}})
assert 'SHSE.110000' in state['entry_meta']
assert state['entry_meta']['SHSE.110000']['kind'] == 'vwap'
print('VWAP entry test OK', state['vwap_entries'])
