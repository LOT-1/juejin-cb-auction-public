# coding=utf-8
"""Z 段：死代码与"写了没接线"的系统性扫描

v20.1 的教训：_rank_cands 定义完整、注释详尽、文件头还写着"生产在用"，
但整整一个字都没被调用过。靠人眼读注释是查不出来的，必须机械扫描。

做法：AST 解析出所有顶层函数与模块级常量，统计各自在全文里的引用次数
（排除定义行本身）。引用为 0 的即为死代码；引用为 1（只有定义）等同死代码。
"""
from __future__ import print_function

import ast
import io
import os
import re
import sys

SRC = r'C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py'


def main():
    with io.open(SRC, 'r', encoding='utf-8') as f:
        src = f.read()
    tree = ast.parse(src)

    funcs, consts = [], []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            funcs.append((node.name, node.lineno))
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id.isupper():
                    consts.append((t.id, node.lineno))

    print('顶层函数 %d 个，模块级常量 %d 个\n' % (len(funcs), len(consts)))

    dead_f, dead_c = [], []
    for name, ln in funcs:
        # 统计除定义行之外的引用（"name(" 或 "name)" 或作为对象传递）
        pat = re.compile(r'(?<![\w.])' + re.escape(name) + r'(?![\w])')
        hits = [m.start() for m in pat.finditer(src)]
        # 去掉定义那一行里的那一处
        line_start = src.rfind('\n', 0, src.find(name, 0)) + 1
        # 简化：直接用 ast 统计 Name/Attribute 引用
        used = 0
        for n2 in ast.walk(tree):
            if isinstance(n2, ast.Name) and n2.id == name and isinstance(n2.ctx, ast.Load):
                used += 1
        if used == 0:
            dead_f.append((name, ln))

    for name, ln in consts:
        used = 0
        for n2 in ast.walk(tree):
            if isinstance(n2, ast.Name) and n2.id == name and isinstance(n2.ctx, ast.Load):
                used += 1
        if used == 0:
            dead_c.append((name, ln))

    print('=== 从未被读取的函数（真·死代码）===')
    if dead_f:
        for name, ln in dead_f:
            print('  L%-6d %s' % (ln, name))
    else:
        print('  无')

    print('\n=== 从未被读取的常量 ===')
    if dead_c:
        for name, ln in dead_c:
            print('  L%-6d %s' % (ln, name))
    else:
        print('  无')

    print('\n=== 只被调用一次的函数（通常是入口，异常单薄则需复核）===')
    once = []
    for name, ln in funcs:
        used = 0
        for n2 in ast.walk(tree):
            if isinstance(n2, ast.Name) and n2.id == name and isinstance(n2.ctx, ast.Load):
                used += 1
        if used == 1:
            once.append((name, ln))
    for name, ln in once:
        print('  L%-6d %s' % (ln, name))

    # 关键：检查 A 段主链路上的函数是否真的排在线上
    print('\n=== 主链路口径核对 ===')
    checks = [
        ('_rank_cands 被调用', '_rank_cands(rows, uni)' in src),
        ('_sized_weights 被调用', '_sized_weights(' in src.replace('def _sized_weights(', '')),
        ('_unit_weight 被调用', '_unit_weight(' in src.replace('def _unit_weight(', '')),
        ('_tilt_weights 被调用', '_tilt_weights(' in src.replace('def _tilt_weights(', '')),
        ('_plan 被调用', '_plan(' in src.replace('def _plan(', '')),
        ('_mm_obi 被调用', '_mm_obi(' in src.replace('def _mm_obi(', '')),
    ]
    for label, ok in checks:
        print('  %-24s %s' % (label, 'OK' if ok else '未接线 ←'))


if __name__ == '__main__':
    main()