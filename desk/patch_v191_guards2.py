# -*- coding: utf-8 -*-
import ast
import io

P = r"C:\Users\user\掘金\preflight.py"
s = io.open(P, encoding="utf-8").read()

start = s.index("    # v19.1 数值闸")
end = s.index('    try:\n        with open(os.path.join(BASE, "runner.py")')

new = '''    # v19.1 数值闸：常量在不在之外，还要守数值。2026-12-11 的 8 笔单全部在
    # 09:23:30 发出、09:25:01 被柜台撤掉（状态 5、成交 0），发送时点必须 >= 09:30:00。
    try:
        import ast as _ast

        def _num(node):
            if isinstance(node, _ast.Constant) and isinstance(node.value, (int, float)):
                return node.value
            if isinstance(node, _ast.BinOp):
                a, b = _num(node.left), _num(node.right)
                if isinstance(node.op, _ast.Add):
                    return a + b
                if isinstance(node.op, _ast.Sub):
                    return a - b
                if isinstance(node.op, _ast.Mult):
                    return a * b
                if isinstance(node.op, _ast.Div):
                    return a / b
            raise ValueError("non-const")

        with open(r"C:\\Users\\27939\\.emgm3\\projects\\00000001-0000-4000-8000-000000000001\\main.py",
                  "r", encoding="utf-8") as fh:
            _src = fh.read()
        _c2 = {}
        for _n in _ast.parse(_src).body:
            if isinstance(_n, _ast.Assign) and len(_n.targets) == 1:
                _t = _n.targets[0]
                if isinstance(_t, _ast.Name):
                    try:
                        _c2[_t.id] = _num(_n.value)
                    except Exception:
                        pass
        _bad = []
        if "SEND_AT" not in _c2:
            _bad.append("SEND_AT 未找到")
        elif _c2["SEND_AT"] < 9 * 3600 + 30 * 60:
            _bad.append("SEND_AT=%d 落在集合竞价内，会被柜台撤单" % _c2["SEND_AT"])
        if _c2.get("EXIT_HM") != 630:
            _bad.append("EXIT_HM 不是 10:30")
        if _c2.get("ORDERS") != 10:
            _bad.append("ORDERS 不是 10")
        if abs(float(_c2.get("OPEN_CAP", -1)) - 0.003) > 1e-9:
            _bad.append("OPEN_CAP 不是 0.003（限价失去开盘锚）")
        if _bad:
            say("WARN", "v19.1 数值闸", "；".join(_bad))
        else:
            say("OK", "v19.1 数值闸", "发送 09:30:05 / 出场 10:30 / 10 只 / 开盘锚 0.3% 全部在位")
    except Exception as exc:
        say("WARN", "v19.1 数值闸", "读不到 02 main.py：" + str(exc))

'''
s = s[:start] + new + s[end:]
ast.parse(s)
io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("preflight 数值闸改为 AST 求值")

F = r"C:\Users\user\掘金\desk\first_run_forensics.py"
t = io.open(F, encoding="utf-8").read()
t = t.replace('say("  落在 -6%~-0.4% 的：%d 只" % len(inb))',
              'say("  落在 -6pct 到 -0.4pct 的：%d 只" % len(inb))')
ast.parse(t)
io.open(F, "w", encoding="utf-8", newline="\n").write(t)
print("取证脚本格式串已修")
