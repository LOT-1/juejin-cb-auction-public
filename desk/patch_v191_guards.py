# -*- coding: utf-8 -*-
"""全面升级：1) 体检增加 v19.1 数值闸；2) 修取证脚本两处 bug 并加状态码判读。"""
import ast
import io

P = r"C:\Users\user\掘金\preflight.py"
s = io.open(P, encoding="utf-8").read()

anchor = ('            say("OK", "策略配置 %s" % label, '
          '"版本闸 %s 一致，关键常量都在" % tag)\n')
assert s.count(anchor) == 1

block = anchor + '''    # v19.1 数值闸：常量在不在之外，还要守数值。2026-12-11 的 8 笔单全部在
    # 09:23:30 发出、09:25:01 被柜台撤掉（状态 5、成交 0），所以发送时点必须 >= 09:30:00。
    try:
        with open(r"C:\\Users\\27939\\.emgm3\\projects\\00000001-0000-4000-8000-000000000001\\main.py",
                  "r", encoding="utf-8") as fh:
            _c2 = fh.read()
        _bad = []
        _m = re.search(r"^SEND_AT = (\\d+)", _c2, re.M)
        if not _m:
            _bad.append("SEND_AT 未找到")
        elif int(_m.group(1)) < 9 * 3600 + 30 * 60:
            _bad.append("SEND_AT=" + _m.group(1) + " 落在集合竞价内，会被柜台撤单")
        _m = re.search(r"^EXIT_HM = (\\d+) \\* 60 \\+ (\\d+)", _c2, re.M)
        if not _m:
            _bad.append("EXIT_HM 未找到")
        elif int(_m.group(1)) * 60 + int(_m.group(2)) != 630:
            _bad.append("EXIT_HM 不是 10:30")
        _m = re.search(r"^ORDERS = (\\d+)", _c2, re.M)
        if not _m or int(_m.group(1)) != 10:
            _bad.append("ORDERS 不是 10")
        _m = re.search(r"^OPEN_CAP = ([0-9.]+)", _c2, re.M)
        if not _m or abs(float(_m.group(1)) - 0.003) > 1e-9:
            _bad.append("OPEN_CAP 不是 0.003（限价失去开盘锚）")
        if _bad:
            say("WARN", "v19.1 数值闸", "；".join(_bad))
        else:
            say("OK", "v19.1 数值闸", "发送 09:30:05 / 出场 10:30 / 10 只 / 开盘锚 0.3% 全部在位")
    except Exception as exc:
        say("WARN", "v19.1 数值闸", "读不到 02 main.py：" + str(exc))
'''
s = s.replace(anchor, block, 1)
ast.parse(s)
io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("preflight.py 已加 v19.1 数值闸")

# ---- 取证脚本修正 ----
F = r"C:\Users\user\掘金\desk\first_run_forensics.py"
t = io.open(F, encoding="utf-8").read()
t = t.replace('say("  落在 [-6%, -0.4%] 的：%d 只" % len(inb))',
              'say("  落在 -6%~-0.4% 的：%d 只" % len(inb))')
t = t.replace('t.get("sym"), float(t.get("entry") or 0),',
              '(t.get("sym") or t.get("symbol") or "-"), float(t.get("entry") or 0),')
t = t.replace('''        st = Counter(str(pick(o, "status", "order_status", "ord_status")) for o in orders)
        say("  委托 %d 笔，状态分布：%s" % (len(orders), dict(st)))''',
              '''        st = Counter(str(pick(o, "status", "order_status", "ord_status")) for o in orders)
        MEAN = {"1": "未报", "2": "待报", "3": "已成交", "4": "已报待撤",
                "5": "已撤", "6": "部撤", "7": "部成", "8": "废单", "9": "部成",
                "10": "已成交"}
        say("  委托 %d 笔，状态分布：%s" % (len(orders), dict(st)))
        say("  状态判读：%s" % "，".join(
            "%s=%s×%d" % (k, MEAN.get(k, "未知"), v) for k, v in st.items()))''')
t = t.replace('''    if n_ord and not n_fill:
        say("  下一步：看状态字段。Canceled = 时点/价格问题；Rejected = 资金/参数问题")''',
              '''    if n_ord and not n_fill:
        stat = Counter(str(pick(o, "status", "order_status")) for o in orders)
        if set(stat) == {"5"}:
            say("  8 笔全为状态 5（已撤）→ 不是参数错，是委托没活到连续竞价。")
            say("  查 created_at 与 updated_at：若 updated_at 落在 09:25:01，即竞价结束被清。")
        elif "8" in stat:
            say("  出现废单（8）→ 价格越界或数量不合法，需看 properties/remark。")''')
ast.parse(t)
io.open(F, "w", encoding="utf-8", newline="\n").write(t)
print("first_run_forensics.py 已修正")
