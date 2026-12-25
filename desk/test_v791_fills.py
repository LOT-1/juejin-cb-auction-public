# coding=utf-8
"""v79.1 成交回报守卫：静态断言 + 状态修复断言。"""
from env_paths import GM_HOME, EMGM3_HOME
import ast
import io
import json
import os

MAIN = EMGM3_HOME + r"\projects\00000002-0000-4000-8000-000000000002\main.py"
LA = GM_HOME + r"\live_accounts.py"
ST = GM_HOME + r"\logs\dp_state_01.json"

rows = []


def ck(ok, name, detail=""):
    rows.append((bool(ok), name, detail))


s = io.open(MAIN, encoding="utf-8").read()
tree = ast.parse(s)

ck("_MISS = {}" in s, "逐标的计数已定义", "_MISS")
ck("TAG = '**ST-v79.5'" in s, "01 TAG", "**ST-v79.5")
ck("order_frozen" in s, "冻结资金纳入敞口", "order_frozen")
ck("avail * 0.98" in s, "可用资金硬闸", "need <= available*0.98")
ck("可用资金 {:.0f} 不足" in s, "资金不足日志", "跳过")

fn = None
for n in ast.walk(tree):
    if isinstance(n, ast.FunctionDef) and n.name == "_poll_fills":
        fn = n
        break
ck(fn is not None, "_poll_fills 存在", "")
seg = ast.get_source_segment(s, fn) or "" if fn else ""
ck("_MISS.get(sym, 0) < 2" in seg, "逐标的二次确认", "同一标的连续两次读不到")
ck("_POS_EMPTY['n'] < 2" not in seg, "整户守卫已移除", "不再要求账户全空")
ck("_MISS.pop(sym, None)" in seg, "落账后清计数", "")

la = io.open(LA, encoding="utf-8").read()
ast.parse(la)
ck(("tag='**ST-v23.2'" in la) and ("etf_core_sat_20261223" in la),
   "版本闸一致", "live_accounts 同步（01 现役 ETF 核心卫星 v23.0）")

d = json.load(io.open(ST, encoding="utf-8"))
ck("SZSE.002339" not in (d.get("positions") or {}), "幽灵持仓已清", "positions 为空")
tr = [t for t in (d.get("trades") or []) if t.get("symbol") == "SZSE.002339"]
ck(len(tr) == 1, "002339 已补记", "%d 笔" % len(tr))
if tr:
    ck(abs(float(tr[0].get("exit")) - 6.62) < 1e-9, "补记价=柜台成交价", "6.620")
    ck(abs(float(tr[0].get("ret")) + 0.0603) < 0.001, "补记收益率", "%+.2f%%" % (float(tr[0]["ret"]) * 100))

ok = sum(1 for r in rows if r[0])
for good, name, detail in rows:
    print("%s  %-18s %s" % ("OK  " if good else "FAIL", name, detail))
print("\n通过 %d，失败 %d" % (ok, len(rows) - ok))
