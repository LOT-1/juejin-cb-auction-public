# -*- coding: utf-8 -*-
"""把首跑取证接入每日任务链（15:07，日报之后、看板之前）。"""
import ast
import io

R = r"C:\Users\user\掘金\runner.py"
s = io.open(R, encoding="utf-8").read()

old = 'PREFLIGHT = os.path.join(BASE, "preflight.py")'
assert s.count(old) == 1
s = s.replace(old, old + '\nFORENSICS = os.path.join(BASE, "desk", "first_run_forensics.py")'
                        '   # 02 委托/成交取证：首跑必看', 1)

old2 = '    (15, 5, "report", [REPORT]),         # 收盘日报：账户、净值、健康灯'
assert s.count(old2) == 1
s = s.replace(old2, old2 + '\n'
              '    (15, 7, "forensics", [FORENSICS]),  # 02 取证：委托状态/成交/开盘锚', 1)

ast.parse(s)
io.open(R, "w", encoding="utf-8", newline="\n").write(s)
print("runner.py 已接入 forensics（15:07）")

# 校验 DAILY_JOBS 形状
node = [n for n in ast.parse(s).body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "DAILY_JOBS"][0]
val = eval(compile(ast.Expression(node.value), "<j>", "eval"),
           {k: "" for k in ("PREFLIGHT", "REPORT", "MODSTAT", "HEALTH",
                            "CB_CACHE", "EVOLUTION", "FORENSICS")})
print("DAILY_JOBS 共 %d 项：" % len(val))
for h, m, name, args in val:
    print("  %02d:%02d  %-10s %s" % (h, m, name, args[0].split("\\")[-1]))
