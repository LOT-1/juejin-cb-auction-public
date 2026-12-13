# -*- coding: utf-8 -*-
"""把三个测试的版本断言升到 v18.6，并给做市测试补一条"生产默认关闭"的断言。"""
import io
import re

D = r'C:\Users\user\掘金\desk'

# 1) test_v180_sizing.py：版本集合加上 v18.6
p = D + r'\test_v180_sizing.py'
s = io.open(p, encoding='utf-8').read()
s = s.replace(
    "mod.TAG in ('***ST-v18.0', '***ST-v18.1', '***ST-v18.2', '***ST-v18.5')",
    "mod.TAG in ('***ST-v18.0', '***ST-v18.1', '***ST-v18.2', '***ST-v18.5', '***ST-v18.6')")
io.open(p, 'w', encoding='utf-8', newline='').write(s)

# 2) test_v181_grid.py / test_v184_mm.py：直接换版本号
for name in ('test_v181_grid.py', 'test_v184_mm.py'):
    p = D + '\\' + name
    s = io.open(p, encoding='utf-8').read()
    s = s.replace("mod.TAG == '***ST-v18.5'", "mod.TAG == '***ST-v18.6'")
    s = re.sub(r"版本号 v18\.[34]", "版本号 v18.6", s)
    io.open(p, 'w', encoding='utf-8', newline='').write(s)

# 3) test_v184_mm.py：加一条生产默认关闭的断言（防止有人手滑把 MM_ON 改回 True）
p = D + r'\test_v184_mm.py'
s = io.open(p, encoding='utf-8').read()
anchor = "check('版本号 v18.6', mod.TAG == '***ST-v18.6', mod.TAG)"
assert anchor in s
add = anchor + "\n# v18.6：真 3 秒盘口实测做市净 -7.58bp/轮，生产默认必须是关的\ncheck('生产默认关闭做市', mod.MM_ON is False, mod.MM_ON)"
s = s.replace(anchor, add, 1)
io.open(p, 'w', encoding='utf-8', newline='').write(s)
print('三个测试已升级')
