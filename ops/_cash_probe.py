# -*- coding: utf-8 -*-
from gm.api import set_token, get_cash
set_token("REDACTED_EMGM_TOKEN")
for name, aid in (("01进攻","00000008-0000-4000-8000-000000000008"),
                  ("02稳健","00000005-0000-4000-8000-000000000005")):
    c = get_cash(account_id=aid) or {}
    print(name, "nav=", c.get("nav"), "avail=", c.get("available"))
