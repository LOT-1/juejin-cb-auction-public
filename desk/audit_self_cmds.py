# -*- coding: utf-8 -*-
"""解析自身轨迹，把所有真正执行过的 shell 命令抽出来，按是否写系统设置分类。"""
import io
import json
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
T = r'C:\Users\user\AppData\Local\workspace\User Data\Default\.workspace\workspace\workspace\sessions\REDACTED_SESSION\agents\REDACTED_AGENT\system\trajectory.jsonl'

cmds = []
raw_lines = 0
with io.open(T, encoding='utf-8', errors='ignore') as fh:
    for line in fh:
        raw_lines += 1
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        s = json.dumps(obj, ensure_ascii=False)
        # 只抓真正带 command 参数的工具调用
        def walk(x):
            if isinstance(x, dict):
                if x.get('name') in ('PowerShell', 'Bash', 'bash', 'powershell'):
                    inp = x.get('input') or x.get('arguments') or {}
                    if isinstance(inp, dict) and inp.get('command'):
                        cmds.append(inp['command'])
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(obj)

print('轨迹行数 %d，抽到 shell 命令 %d 条' % (raw_lines, len(cmds)))
uniq = []
seen = set()
for c in cmds:
    k = c.strip()[:400]
    if k in seen:
        continue
    seen.add(k)
    uniq.append(c)

WRITE = re.compile(r'(?i)(reg\s+add|reg\s+delete|Set-ItemProperty|New-ItemProperty|'
                   r'Remove-ItemProperty|bcdedit|powercfg\s|netsh\s|sc\.exe\s+config|'
                   r'Set-MpPreference|schtasks\s+/create|New-ItemProperty|'
                   r'HKCU:|HKLM:|HKEY_)')
HIT = [c for c in uniq if WRITE.search(c)]
print('去重后 %d 条，其中含系统写入关键词 %d 条' % (len(uniq), len(HIT)))
for i, c in enumerate(HIT, 1):
    print('--- HIT %d ---' % i)
    print(c[:700])
