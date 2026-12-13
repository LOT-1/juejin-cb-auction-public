# -*- coding: utf-8 -*-
"""确认两个仿真账户当前的有效 account_id 与资金"""
from gm.api import *

set_token("REDACTED_EMGM_TOKEN")

for name, acc in [
    ("**ST", "00000006-0000-4000-8000-000000000006"),
    ("***ST", "00000007-0000-4000-8000-000000000007"),
]:
    try:
        cash = get_cash(account_id=acc)
        print(name, acc, "| nav=", cash.get("nav"), "| available=", cash.get("available"))
        pos = get_position(account_id=acc)
        print("   持仓:", [(p["symbol"], p["volume"]) for p in pos] if pos else [])
    except Exception as exc:
        print(name, acc, "| 查询失败:", exc)
