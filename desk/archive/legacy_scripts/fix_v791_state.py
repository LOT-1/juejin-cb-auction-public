# -*- coding: utf-8 -*-
"""1) live_accounts 版本闸升到 **ST-v79.1
2) 修 dp_state_01.json 的幽灵持仓 SZSE.002339，并按柜台真实成交价补记这笔交易
"""
import ast
import io
import json
import shutil

LA = r"C:\Users\user\掘金\live_accounts.py"
ST = r"C:\Users\user\掘金\logs\dp_state_01.json"

# ---- 1. 版本闸 ----
shutil.copy2(LA, LA + ".bak_20261212_v791")
s = io.open(LA, encoding="utf-8").read()
assert s.count("tag='**ST-v79'") == 1, "tag 命中数异常"
s = s.replace("tag='**ST-v79'", "tag='**ST-v79.1'", 1)
note = (
    "【v79.1 成交回报守卫】12-11 复盘：柜台委托显示 09:35:05 卖出 SZSE.002339 19200 股 @6.62，"
    "09:41:30 状态 3 全部成交，但账本没有这笔、持仓也没清。根因是 _poll_fills 用 _POS_EMPTY 的 n"
    "（整个账户连续读空次数）当放行条件——账户里只要还有别的票，计数永远是 0，任何一笔卖出成交都"
    "记不上账；当天 4 笔全是“按限价估算”。改成逐标的确认（_MISS 计数，同一标的连续两次读不到才落账）。"
)
s = s.replace("【v18.9 修掉空跑污染日程】", "【v79.1 成交回报守卫】", 0)  # 占位，不动 02
anchor = "隔日09:35兑现·日亏5%停手）"
assert s.count(anchor) == 1
s = s.replace(anchor, anchor[:-1] + "；" + note + "）", 1)
ast.parse(s)
io.open(LA, "w", encoding="utf-8", newline="\n").write(s)
print("live_accounts 已升到 v79.1，AST 通过，长度", len(s))

# ---- 2. 状态文件 ----
shutil.copy2(ST, ST + ".bak_20261212_phantom")
d = json.load(io.open(ST, encoding="utf-8"))
pos = d.get("positions") or {}
sym = "SZSE.002339"
print("修前 positions:", list(pos))
entry = pos.get(sym)
if entry:
    entry_px = float(entry.get("entry") or 0)
    exit_px = 6.62
    ret = round(exit_px / entry_px - 1.0, 6) if entry_px else 0.0
    trades = d.setdefault("trades", [])
    dup = [t for t in trades
           if t.get("symbol") == sym and t.get("date") == "2026-12-11"]
    if not dup:
        trades.append({
            "date": "2026-12-11", "symbol": sym,
            "module": str(entry.get("module") or "A"),
            "entry": entry_px, "exit": exit_px, "ret": ret,
            "reason": "隔日兑现（回报延迟·按柜台成交价补记）", "name": "",
        })
        print("补记交易: entry=%.4f exit=%.3f ret=%+.2f%%" % (entry_px, exit_px, ret * 100))
    else:
        print("已有该笔记录，跳过补记")
    pos.pop(sym, None)
    print("已移除幽灵持仓", sym)
else:
    print("状态里没有", sym, "，无需移除")

for k in ("pending", "pending_sell", "pending_meta"):
    m = d.get(k) or {}
    if sym in m:
        m.pop(sym, None)
        print("顺带清掉", k, "里的", sym)

io.open(ST, "w", encoding="utf-8", newline="\n").write(
    json.dumps(d, ensure_ascii=False, indent=1))
print("修后 positions:", list(d.get("positions") or {}), "trades 条数:", len(d.get("trades") or []))
