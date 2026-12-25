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
PY = os.environ.get('CB_TEST_PYTHON') or sys.executable
sys.path.insert(0, HERE)
from env_paths import external_deps_available  # noqa: E402

# 39 个集成测试依赖本机掘金终端目录（GM_HOME / EMGM3_HOME）。
# 该目录不属于公开仓；干净环境下应记为 SKIP，而不是伪装成 PASS 或污染真实 FAIL。
EXTERNAL_MARKERS = [
    re.compile(r'ModuleNotFoundError: No module named '
               r"'(evolution|gm_atexit_guard|live_accounts|gm|preflight|runner|gm_.*)'"),
    re.compile(r'FileNotFoundError:.*(?:掘金|\.emgm3|GM_HOME|EMGM3_HOME|'
               r'live_accounts\.py|worker\.py)'),
    re.compile(r'No such file or directory:.*(?:掘金|\.emgm3|GM_HOME|EMGM3_HOME|'
               r'live_accounts\.py|worker\.py)'),
]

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
    REPO = os.path.dirname(HERE)
    extra_paths = [HERE, os.path.join(REPO, 'ops'),
                   os.path.join(HERE, 'archive', 'legacy_scripts')]
    env['PYTHONPATH'] = os.pathsep.join(extra_paths + [env.get('PYTHONPATH', '')])
    has_ext = external_deps_available()
    strict = os.environ.get('CB_TEST_STRICT') == '1'
    bad, skipped = [], []
    for f in files:
        p = subprocess.run([PY, os.path.join(HERE, f)], capture_output=True,
                           text=True, encoding='utf-8', errors='replace',
                           env=env, cwd=HERE, timeout=600)
        out = (p.stdout or '') + (p.stderr or '')
        ok, why = judge(out)
        rc = p.returncode
        if ok and rc != 0:
            ok, why = False, '退出码 rc=%d' % rc
        if not ok and not has_ext and any(m.search(out) for m in EXTERNAL_MARKERS):
            tag = 'SKIP' if not strict else 'FAIL'
            note = '  ← 外部掘金终端未安装（设置 GM_HOME / EMGM3_HOME 后可执行）'
            skipped.append(f)
            if strict:
                bad.append(f)
        elif ok:
            tag, note = 'PASS', ''
        else:
            tag, note = 'FAIL', '  ← %s' % why
            bad.append(f)
        print('%s  %-32s rc=%d%s' % (tag, f, rc, note))

    print('\n共 %d 个，通过 %d，跳过 %d，失败 %d' %
          (len(files), len(files) - len(bad) - len(skipped), len(skipped), len(bad)))
    if bad:
        print('失败清单：', bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
