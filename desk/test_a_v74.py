from env_paths import GM_HOME, EMGM3_HOME
import importlib.util

path = EMGM3_HOME + r'\projects\00000002-0000-4000-8000-000000000002\main.py'
spec = importlib.util.spec_from_file_location('a_main_v74', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
state = {'trades': [{'module': 'S3', 'ret': -0.01}] * 10}
assert mod._module_scale(state, 'S3') == 0.0
state = {'trades': [{'module': 'S3', 'ret': -0.001}] * 10}
assert mod._module_scale(state, 'S3') == 0.5
state = {'trades': [{'module': 'S3', 'ret': 0.01}] * 10}
assert mod._module_scale(state, 'S3') == 1.0
state = {'trades': [{'module': 'S3', 'ret': -0.01}] * 5}
assert mod._module_scale(state, 'S3') == 1.0
print('module edge test OK')
