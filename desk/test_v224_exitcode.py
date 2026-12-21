# coding=utf-8
"""v22.4 退出码真实性：解除掘金 SDK atexit os._exit(0) 对失败退出的屏蔽。"""
import io
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import gm_atexit_guard as guard

PASS = 0
FAIL = 0


def ck(cond, name, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('PASS %s %s' % (name, detail))
    else:
        FAIL += 1
        print('FAIL %s %s' % (name, detail))


def run_py_body(body, timeout=30):
    fd, path = tempfile.mkstemp(suffix='.py', prefix='v224_')
    os.close(fd)
    try:
        with io.open(path, 'w', encoding='utf-8') as fh:
            fh.write(body)
        p = subprocess.run([sys.executable, path], cwd=BASE,
                           capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=timeout,
                           env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        return p
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


PRE = (
    "import sys\n"
    "sys.path.insert(0, %r)\n"
    "from gm_atexit_guard import install_exit_code_guard\n"
    "install_exit_code_guard()\n"
) % BASE

p7 = run_py_body(PRE + "sys.exit(7)\n")
ck(p7.returncode == 7, '显式退出码保留', 'rc=%d' % p7.returncode)

p1 = run_py_body(PRE + "raise RuntimeError('boom')\n")
ck(p1.returncode == 1, '未捕获异常退出码', 'rc=%d' % p1.returncode)

p0 = run_py_body(PRE + "print('OK_MARK', flush=False)\n")
ck(p0.returncode == 0 and 'OK_MARK' in (p0.stdout or ''),
   '正常退出且冲刷输出', 'rc=%d out=%r' % (p0.returncode, (p0.stdout or '').strip()))

ck(guard.install_exit_code_guard() and guard.install_exit_code_guard(),
   '守卫安装幂等', '')

required = {
    'worker.py': 'sys.exit(code)',
    'preflight.py': 'sys.exit(main())',
    'cb_preheat.py': 'sys.exit(main())',
    'cutover_01_to_cb2.py': 'sys.exit(',
    'runner.py': 'install_exit_code_guard',
    'account_link.py': 'install_exit_code_guard',
}
for rel, needle in required.items():
    src = io.open(os.path.join(BASE, rel), encoding='utf-8').read()
    ok = ('install_exit_code_guard' in src) and (needle in src)
    if rel in ('worker.py', 'preflight.py', 'cb_preheat.py', 'cutover_01_to_cb2.py'):
        ok = ok and src.find('install_exit_code_guard') < src.find('__main__')
    ck(ok, '真实退出码已接入 ' + rel, '')

rt = io.open(os.path.join(HERE, '_runtests.py'), encoding='utf-8').read()
ck('Traceback' in rt and 'rc != 0' in rt,
   '测试总闸识别 Traceback 与非零退出码', '')

print('\n通过 %d，失败 %d' % (PASS, FAIL))
sys.exit(0 if FAIL == 0 else 1)