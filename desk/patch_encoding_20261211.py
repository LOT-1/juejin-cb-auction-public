# -*- coding: utf-8 -*-
"""修 4 处子进程解码：中文 Windows 上 tasklist/netstat 是 GBK，
text=True 走 locale（本机被判成 utf-8）→ 解码抛异常 → stdout 变 None → 崩或误判。

影响：
  preflight.py:72  体检直接崩在 check_terminal
  runner.py:225    查不到进程时 return True（假装终端在跑），09:20 会跳过拉起
  reset_capital.py 重置本金日志可能截断
  preflight.py:151 py_compile 只看 returncode，但不该靠这个侥幸
"""
import io
import os
import shutil

D = r'C:\Users\user\掘金'

FIX = [
    ('preflight.py',
     '''        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
                             capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout''',
     '''        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
                             capture_output=True, text=True, timeout=15,
                             encoding="gbk", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout'''),
    ('preflight.py',
     '''        rc = subprocess.run([PYTHON, "-m", "py_compile", path],
                            capture_output=True, text=True).returncode''',
     '''        rc = subprocess.run([PYTHON, "-m", "py_compile", path],
                            capture_output=True, text=True,
                            encoding="utf-8", errors="replace").returncode'''),
    ('runner.py',
     '''        output = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout''',
     '''        output = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq emgm3.exe", "/NH"],
            capture_output=True, text=True, timeout=15,
            encoding="gbk", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout'''),
    ('reset_capital.py',
     '''        p = subprocess.run([PY, '-c', code], env=env, cwd=RESET_PROJECT,
                           capture_output=True, text=True, timeout=240)''',
     '''        p = subprocess.run([PY, '-c', code], env=env, cwd=RESET_PROJECT,
                           capture_output=True, text=True, timeout=240,
                           encoding='utf-8', errors='replace')'''),
]

done = {}
for name, old, new in FIX:
    p = os.path.join(D, name)
    s = io.open(p, encoding='utf-8').read()
    assert s.count(old) == 1, '%s 定位失败（%d 处）' % (name, s.count(old))
    if name not in done:
        shutil.copy2(p, p + '.bak_20261211_enc')
        done[name] = 1
    s = s.replace(old, new, 1)
    io.open(p, 'w', encoding='utf-8', newline='').write(s)
    print('已修 %s' % name)

print('\n备份：%s' % ', '.join('%s.bak_20261211_enc' % k for k in done))
