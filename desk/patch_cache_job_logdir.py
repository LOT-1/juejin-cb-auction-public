# -*- coding: utf-8 -*-
"""修 cb_cache_job 的日志目录：BASE 是迁移前旧工作区，手动跑会把缓存写到那里。"""
import ast
import io

J = r"C:\Users\user\掘金\cb_cache_job.py"
s = io.open(J, encoding="utf-8").read()

old = 'sys.path.insert(0, BASE)\nsys.path.insert(0, PROJECT)'
assert s.count(old) == 1
new = ('sys.path.insert(0, BASE)\n'
       'sys.path.insert(0, PROJECT)\n'
       '\n'
       '# 策略里的 BASE 指向迁移前的旧工作区（仅用于 sys.path），LOG_DIR 默认会落到\n'
       '# 那里。手动跑本任务时必须显式指定生产日志目录，否则缓存写错地方，\n'
       '# 生产缓存永远停在 T-1，次日 09:22 还要重建。\n'
       'os.environ.setdefault("CB2_LOG_DIR", r"C:\\Users\\27939\\掘金\\logs")')
s = s.replace(old, new, 1)
ast.parse(s)
io.open(J, "w", encoding="utf-8", newline="\n").write(s)
print("cb_cache_job.py 已显式指定生产日志目录")
