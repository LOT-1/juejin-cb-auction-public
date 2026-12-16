# -*- coding: utf-8 -*-
"""静态扫描: 找出 main.py 里引用但从未定义的全局名字.

为什么需要它: 两套策略都是 `from gm.api import *`, pyflakes 遇到星号导入
会放弃"未定义名字"检查 —— 12-15/12-16 的 `_sec` NameError 就是这样溜进
生产的(09:35 一开盘就崩、algo 标记还是昨天的 True, 一天没再拉起)。

做法: symtable 拿模块顶层已定义的名字 + dir(gm.api) 里导出的名字 + builtins,
再扫每个函数作用域里被"引用且当作全局"的名字, 不在集合里的就报出来。
"""
import builtins
import symtable
import sys


def check(path):
    with open(path, 'r', encoding='utf-8') as fh:
        src = fh.read()
    top = symtable.symtable(src, path, 'exec')
    defined = set(dir(builtins)) | {'__file__', '__name__', '__doc__', '__package__'}
    try:
        import gm.api as _gm
        defined |= set(dir(_gm))
    except Exception:
        pass
    # 模块顶层的所有名字(含 import / def / class / 赋值 / for 里的)
    for sym in top.get_symbols():
        defined.add(sym.get_name())

    bad = []

    def walk(table, prefix):
        for sym in table.get_symbols():
            if sym.is_referenced() and sym.is_global() and not sym.is_assigned():
                name = sym.get_name()
                if name not in defined:
                    bad.append((prefix + name, table.get_name(), table.get_lineno()))
        for child in table.get_children():
            walk(child, prefix)

    walk(top, '')
    return sorted(set(bad))


if __name__ == '__main__':
    rc = 0
    for p in sys.argv[1:]:
        hits = check(p)
        print('==', p, '未定义引用', len(hits))
        for name, scope, line in hits:
            print('   ! {}  (作用域 {} @ line {})'.format(name, scope, line))
            rc = 1
    sys.exit(rc)