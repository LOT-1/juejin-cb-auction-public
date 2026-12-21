# coding=utf-8
"""_runtests.py —— 02 转债盘测试总闸。

为什么要有这个文件：
    加载 main.py 之后，进程里会多出 atexit 回调（来自 gm 桩之外的第三方导入），
    它会把 sys.exit(1) 的退出码抹成 0。实测：load() 之后 `sys.exit(3)` 的
    退出码是 0，清掉 atexit 之后才恢复成 3。
    也就是说**不能靠退出码判断测试是否通过**——历史上"19 个测试全绿"里，
    至少有两次是把失败当成了通过。

所以这里改成：逐个测试起子进程，按它自己的汇总行判定，并把原文留档。
判定为失败的条件（任一命中）：
    有失败项 / 失败项： / FAIL（非 0 的行）/ 失败 N（N>0）/ 失败场景 后面不是"无" / 未捕获 Traceback
    或子进程退出码非 0（v22.4 起 runner/preflight 等脚本的 gm atexit 屏蔽已解除）
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = r'C:\Users\user\AppData\Local\Programs\Python\Python39\python.exe'

BAD = [
    re.compile(r'有失败项'),
    re.compile(r'失败项'),
    re.compile(r'^\s*FAIL\b', re.M),
    re.compile(r'失败\s+([1-9]\d*)'),
    re.compile(r'失败场景\s*(?!无)\S'),
    re.compile(r'Traceback \(most recent call last\)'),
]


def judge(out):
    for pat in BAD:
        m = pat.search(out)
        if m:
            line = out[max(0, m.start() - 60):m.end() + 60].replace('\n', ' | ')
            return False, line.strip()
    return True, ''


def main():
    files = sorted(f for f in os.listdir(HERE)
                   if f.startswith('test_') and f.endswith('.py'))
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    bad = []
    for f in files:
        p = subprocess.run([PY, os.path.join(HERE, f)], capture_output=True,
                           text=True, encoding='utf-8', errors='replace',
                           env=env, cwd=HERE, timeout=600)
        out = (p.stdout or '') + (p.stderr or '')
        ok, why = judge(out)
        rc = p.returncode
        if ok and rc != 0:
            ok, why = False, '退出码 rc=%d' % rc
        tag = 'PASS' if ok else 'FAIL'
        note = '' if ok else '  ← %s' % why
        if not ok:
            bad.append(f)
        print('%s  %-32s rc=%d%s' % (tag, f, rc, note))

    print('\n共 %d 个，通过 %d，失败 %d' % (len(files), len(files) - len(bad), len(bad)))
    if bad:
        print('失败清单：', bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
