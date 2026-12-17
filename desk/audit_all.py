# -*- coding: utf-8 -*-
"""全线静态核验：代码常量 / 版本闸 / 守卫 / 目录卫生 / 状态文件。只读，不改任何生产文件。"""
import ast
import io
import json
import os
import sys

ROOT = r"C:\Users\user\掘金"
MAIN02 = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
MAIN01 = r"C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py"

rows = []


def ck(ok, name, detail=""):
    rows.append((bool(ok), name, detail))


def read(p):
    return io.open(p, encoding="utf-8").read()


def consts(path):
    """提取模块级常量，不执行文件。"""
    tree = ast.parse(read(path))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            t = node.targets[0]
            if isinstance(t, ast.Name):
                try:
                    expr = ast.Expression(body=node.value)
                    ast.fix_missing_locations(expr)
                    out[t.id] = eval(compile(expr, "<c>", "eval"), {"__builtins__": {}})  # noqa: S307
                except Exception:
                    out[t.id] = "<expr>"
    return out, tree, read(path)


# ---------- 02 转债盘 ----------
try:
    c2, t2, s2 = consts(MAIN02)
    ck(c2.get("TAG") == "***ST-v20.8", "02 TAG", str(c2.get("TAG")))
    exp = {
        # v20.7：09:24:56 抓竞价基准快照 → 09:25:01 起轮询定盘 open → 最迟 09:26:40 落 Plan B
        "SEND_AT": 9 * 3600 + 24 * 60 + 56,
        "AUC_SNAP_AT": 9 * 3600 + 25 * 60 + 1,
        "AUC_LANDED_DEADLINE": 9 * 3600 + 26 * 60 + 40,
        "AUC_LANDED_RATIO": 0.60,
        "SEND_LAST": 9 * 3600 + 31 * 60 + 30,
        # 12-14 实测：柜台不撮合 09:25 竞价，09:30 连续竞价才成交，撤单线必须挪到开盘后
        "CANCEL_AT": 9 * 3600 + 30 * 60 + 30,
        "PLAN_B_AT": 9 * 3600 + 31 * 60 + 30,
        "PLAN_B_CANCEL": 9 * 3600 + 34 * 60,
        "DONE_HM": 11 * 60 + 29,
        "EXIT_HM": 10 * 60 + 30,
        "LOOP_END": 14 * 60 + 55,
        "SR_END": 11 * 60 + 20,
        # v19.5：B 段开网 13:05 -> 09:35、门槛 5.5% -> 6.5%（bt_grid_allday2.py）
        "GRID_START": 9 * 60 + 35,
        "GRID_END": 14 * 60 + 40,
        "GRID_X": 0.065,
        "GRID_GAP_FLOOR": -0.004,
        # v20.7：做市（C 段）197 轮合计 -233.81 元、均 -5.39bp/轮（恒负）→ 关停；参数保留
        "MM_ON": False,
        "MM_W": 0.002,
        "MM_MAX": 10,
        "MM_ROUNDS": 150,
        "MM_SELL_TTL": 60,
        "MM_HOURLY": 30,
        "MM_PACE_SEC": 6,
        "MM_TTL": 60,
        "MM_SPREAD_CAP": 15.0,
        "MM_LIFT_TICK": 3,
        "MM_HOLD_MIN": 5,
        "MM_DAY_STOP": -250.0,
        "MM_START": 9 * 60 + 33,
        "MM_END": 14 * 60 + 48,
        # v19.9：结构层（热加载 / 单券熔断 / 波动闸 / 自适应仓位）
        "MM_VOL_CAP": 60.0,
        "MM_BAN_ROUNDS": 3,
        "MM_BAN_BP": -25.0,
        "MM_ADAPT": True,
        # v20.0：盘口失衡硬闸（I/M 段唯一单调有效的信号）
        "MM_OBI_MIN": 0.25,
        # v20.2：只数开关是 ORDERS（_sizing 的 n=min(...,ORDERS)），6→5
        "ORDERS": 5,
        "MAX_W_SINGLE": 0.45,
        "AUC_SOFT": -0.004,
    }
    bad = [k for k, v in exp.items() if c2.get(k) != v]
    ck(not bad, "02 时刻常量", "全部匹配" if not bad else "不符: " + ",".join(bad))
    ck(c2.get("SR_ON") is False and c2.get("SR_LIVE") is False,
       "02 SR 开关", "SR_ON=%s SR_LIVE=%s" % (c2.get("SR_ON"), c2.get("SR_LIVE")))
    ck(c2.get("GAP_HI") == -0.004, "02 跳空上沿", str(c2.get("GAP_HI")))
    ck(c2.get("MM_ON") is False and c2.get("MM_DAY_STOP") == -250.0
       and c2.get("MM_SELL_TTL") == 60 and c2.get("MM_PACE_SEC") == 6,
       "02 做市关停(v20.7)+预算参数保留", "MM_ON=%s DAY_STOP=%s SELL_TTL=%s PACE=%s" % (
           c2.get("MM_ON"), c2.get("MM_DAY_STOP"), c2.get("MM_SELL_TTL"), c2.get("MM_PACE_SEC")))
    has_reload = "def _mm_reload" in s2 and "_mm_reload()" in s2
    has_ban = "MM_BAN_ROUNDS" in s2 and "_MM_SYM" in s2
    has_vol = "MM_VOL_CAP" in s2 and "mm.setdefault('mid'" in s2
    has_adapt = "MM_ADAPT" in s2 and "_MM_HIST" in s2
    has_obi = "MM_OBI_MIN" in s2 and "def _mm_obi" in s2 and "order_book_imbalance" in s2
    ck(has_reload and has_ban and has_vol and has_adapt and has_obi, "02 v20.0 结构层",
       "热加载=%s 熔断=%s 波动闸=%s 自适应=%s 盘口闸=%s" % (has_reload, has_ban,
                                            has_vol, has_adapt, has_obi))
    # v20.1：复合打分必须真的被 _plan 调用。它从 v14.5 起就有定义却从未接线，
    # 生产一直在跑纯低开深度——只检查"函数存在"会再次放过这个 bug。
    has_score = "def _rank_cands" in s2 and "_rank_cands(rows, uni)" in s2
    ck(has_score, "02 v20.1 复合分接线", "函数=%s 调用=%s" % (
        "def _rank_cands" in s2, "_rank_cands(rows, uni)" in s2))
    # v20.2：分仓口径必须唯一。历史上 _sized_weights（核心N+卫星）从未接线，
    # 却让基于它做的整轮推演得出反向结论，v20.2 已删除。这里锁死不许回潮。
    import re as _re
    dead = [n for n in ('_sized_weights', '_unit_weight', '_tilt_weights') if ('def ' + n) in s2]
    # 常量要看"定义行"是否存在，不能按子串——注释里提到过也会误判
    dead += [c for c in ('MAX_ORDERS', 'MAX_SAT', 'W_SAT', 'MAX_NAMES')
             if _re.search(r'^' + c + r'\s*=', s2, _re.M)]
    one_path = ("w = min(MAX_EXPOSURE / len(picks), MAX_W_SINGLE)" in s2)
    ck(not dead and one_path, "02 v20.2 分仓口径唯一",
       "死代码=%s 唯一路径=%s" % (dead or '无', one_path))
    ck(c2.get("MAX_EXPOSURE") == 0.90, "02 敞口上限", str(c2.get("MAX_EXPOSURE")))
    ck(c2.get("ORDERS") == 5, "02 单数上限", str(c2.get("ORDERS")))
    # 空跑守卫：_manage_exits 里 state['algo']=True 必须在 DONE_HM 判断之内
    fn = None
    for n in ast.walk(t2):
        if isinstance(n, ast.FunctionDef) and n.name == "_manage_exits":
            fn = n
            break
    ck(fn is not None, "02 主循环存在", "_manage_exits")
    if fn is not None:
        seg = ast.get_source_segment(s2, fn) or ""
        guard = "if _hm() >= DONE_HM:" in seg
        ck(guard, "02 空跑守卫", "state['algo'] 受 DONE_HM 保护" if guard else "缺失，空跑会标完成")
    ck("'filled': bool(vol > 0)" in s2, "02 审计 filled 标记",
       "存在" if "'filled': bool(vol > 0)" in s2 else "缺失")
    # v20.6：撤单要去掉"按方向过滤"的死路——-mm 行没有 side，撤单改按该券未结 cl_ord_id。
    has_cid = ("def _open_cids" in s2 and "def _ord_cid" in s2
               and "def _cancel_sell(sym, state=None)" in s2
               and "'cid': _ord_cid(ret)" in s2)
    has_floor = "vol = max(10, _lot_volume(nav, MM_W * scale, bid))" in s2
    has_none = "if sv > 0 and bv <= 0:" in s2 and "return None" in s2
    has_iso = ("v20.6 成交回报异常（已隔离）" in s2 and "v20.6 状态对齐异常（已隔离）" in s2)
    ck(has_cid and has_floor and has_none and has_iso, "02 v20.6 撤单按cid+买腿1手+异常隔离",
       "cid=%s 1手=%s 方向None=%s 隔离=%s" % (has_cid, has_floor, has_none, has_iso))
    ck("def _has_open_sell(symbol, state=None)" in s2 and "_has_open_sell(sym, state)" in s2,
       "02 v20.6 _has_open_sell 双参", "存在" if "_has_open_sell(sym, state)" in s2 else "缺失")
    # v20.6b：跨日遗留的做市/网格库存并入 positions（exit_now），开盘第一轮就出
    ck("v20.6 跨日" in s2 and "e.get('exit_now')" in s2,
       "02 v20.6 跨日库存开盘即出", "存在" if "e.get('exit_now')" in s2 else "缺失")
    # v20.7：A 段空转根因修复——09:24:52 的盘口中价恒为昨收，gap 永远到不了 -0.4% 闸门。
    # 改成 09:25 定盘后取 open 算 gap；这里锁死四处关键接线，防止回退。
    has_open = ("ind[sym] = opens[sym] / pc - 1.0" in s2
                and "pxs[sym] = opens[sym]" in s2)
    has_poll = ("v20.7 定盘快照" in s2 and "_pre_open" in s2
                and "while _sec() < AUC_SNAP_AT:" in s2
                and "while _sec() < AUC_LANDED_DEADLINE:" in s2)
    no_auc_at = _re.search(r'^AUC_AT\s*=', s2, _re.M) is None
    ck(has_open and has_poll and no_auc_at, "02 v20.7 定盘后以 open 选券",
       "open算gap=%s 定盘轮询=%s 旧AUC_AT已删=%s" % (has_open, has_poll, no_auc_at))
    # v20.8：02 接上学习层（此前只有 01 消费 adaptive_params.json，02 只学不用）。
    # 锁四件事：读 evolution.load('02')、_adaptive_limits 只收紧、_sizing 与 _plan 都接了上限。
    has_adapt = all(k in s2 for k in (
        "ADAPT_CACHE = None", "def _adaptive():", "evolution.load('02')",
        "def _adaptive_limits():", "max_orders = min(max_orders, _mp)",
        "ADAPT_BASE_W = 0.18", "if _wr < 1.0:", "w = w * _wr", "v20.8 学习层"))
    ck(has_adapt, "02 v20.8 学习层接入（只收紧）",
       "全部接线在位" if has_adapt else "缺学习层接线")
except Exception as exc:  # noqa: BLE001
    ck(False, "02 代码解析", repr(exc))

# ---------- 01 股票盘：只核版本闸，不动内容 ----------
try:
    c1, _, _ = consts(MAIN01)
    ck(c1.get("TAG") == "**ST-v79.5", "01 TAG", str(c1.get("TAG")))
except Exception as exc:  # noqa: BLE001
    ck(False, "01 代码解析", repr(exc))

# ---------- live_accounts ----------
try:
    la_path = os.path.join(ROOT, "live_accounts.py")
    ast.parse(read(la_path))
    ck(True, "live_accounts 语法", "AST 通过")
    ns = {"__file__": la_path, "__name__": "live_accounts_probe"}
    exec(compile(read(la_path), la_path, "exec"), ns)  # noqa: S102
    accs = ns.get("ACCOUNTS") or ns.get("ACCOUNT") or []
    if isinstance(accs, dict):
        accs = list(accs.values())
    ck(len(accs) == 2, "账户数量", "%d 个" % len(accs))
    tags = {str(a.get("tag")) for a in accs}
    ck(tags == {"**ST-v79.5", "***ST-v20.8"}, "账户版本闸", " / ".join(sorted(tags)))
    req = ["name", "key", "id", "sid", "tag", "project", "state", "heartbeat", "log"]
    miss = [k for k in req if any(k not in a for a in accs)]
    ck(not miss, "账户字段完整", "齐全" if not miss else "缺 " + ",".join(miss))
    rs_ = read(os.path.join(ROOT, "runner.py"))
    ck('"timeout": 20400' in rs_ and "for _a in LIVE_ACCOUNTS" in rs_,
       "守护超时", "20400 秒，两账户共用")
except Exception as exc:  # noqa: BLE001
    ck(False, "live_accounts 解析", repr(exc))

# ---------- runner ----------
try:
    rp = os.path.join(ROOT, "runner.py")
    rs = read(rp)
    ast.parse(rs)
    cr, _, _ = consts(rp)
    ck(True, "runner 语法", "AST 通过")
    ck(cr.get("CONN_CHECK_SECONDS") == 300, "连接巡检间隔", str(cr.get("CONN_CHECK_SECONDS")))
    ck(cr.get("CHECK_SECONDS") == 20, "主循环间隔", str(cr.get("CHECK_SECONDS")))
    ck("gbk" in rs, "子进程解码", "gbk/replace" if "gbk" in rs else "仍可能 utf-8 崩")
    ck("ensure_terminal" in rs, "终端自愈入口", "存在")
    ck("MAX_ATTEMPTS" in cr, "重试上限", str(cr.get("MAX_ATTEMPTS")))
    # v6.1：心跳新鲜就不再按时刻表重复拉起；互斥退出不算异常
    ck("def mutex_busy" in rs and "_hb = heartbeat_age(name)" in rs
       and "mutex_busy(task, state.get(\"started\") or 0)" in rs,
       "runner v6.1 心跳去重+互斥不计异常", "存在")
    # 13:00 午后窗口交给 runner 自己（原 Windows 计划任务已禁用，两处一起拉会撞互斥）
    via_la = ns.get("ACCOUNTS") if ns else None
    _tt = [tuple(x) for a in (accs or []) if a.get("key") == "02"
           for x in (a.get("timetable") or [])]
    ck((13, 0, "algo") in _tt and (13, 10, "algo") in _tt,
       "02 午后拉起归 runner（13:00/13:10）", str(_tt))
except Exception as exc:  # noqa: BLE001
    ck(False, "runner 解析", repr(exc))

# ---------- preflight ----------
try:
    pp = os.path.join(ROOT, "preflight.py")
    ps = read(pp)
    ast.parse(ps)
    ck("gbk" in ps, "preflight 解码", "gbk/replace")
    ck("TAG" in ps and "tag=" in ps, "preflight 动态版本闸", "存在")
except Exception as exc:  # noqa: BLE001
    ck(False, "preflight 解析", repr(exc))

# ---------- 状态文件 ----------
for f, label in [("cb2_v14_state.json", "02"), ("dp_state_01.json", "01")]:
    p = os.path.join(ROOT, "logs", f)
    try:
        d = json.load(io.open(p, encoding="utf-8"))
        ck(True, "%s 状态可读" % label,
           "date=%s algo=%s pos=%d halt=%s" % (
               d.get("date"), d.get("algo"), len(d.get("positions") or {}), d.get("halt")))
    except Exception as exc:  # noqa: BLE001
        ck(False, "%s 状态可读" % label, repr(exc))

# ---------- 目录卫生 ----------
stale = []
for base, _, files in os.walk(ROOT):
    # logs / 备份 / desk（测试与补丁脚本会合法提到旧名字）不参与扫描
    if any(x in base for x in ("logs", "removed_tasks", "desk", ".bak")):
        continue
    for fn in files:
        if fn.lower().endswith((".py", ".cmd", ".bat", ".vbs", ".ps1")):
            p = os.path.join(base, fn)
            try:
                txt = read(p)
            except Exception:
                continue
            for bad in ("stock_tools", "new-chat-16", "chats\\2026-12-03"):
                if bad in txt:
                    stale.append("%s <- %s" % (fn, bad))
ck(not stale, "旧路径引用", "无" if not stale else "; ".join(stale[:5]))

# ---------- 未定义名字扫描（v79.4 事故：01 的 _sec NameError 溜过了所有检查） ----------
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import check_undefined
    b1 = check_undefined.check(MAIN01)
    b2 = check_undefined.check(MAIN02)
    ck(not b1, "01 未定义名字", "无" if not b1 else str(b1[:3]))
    ck(not b2, "02 未定义名字", "无" if not b2 else str(b2[:3]))
except Exception as exc:  # noqa: BLE001
    ck(False, "未定义名字扫描", repr(exc))

# ---------- 输出 ----------
ok = sum(1 for r in rows if r[0])
print("=" * 62)
for good, name, detail in rows:
    print("[%s] %-16s %s" % ("PASS" if good else "FAIL", name, detail))
print("=" * 62)
print("共 %d 项，通过 %d，失败 %d" % (len(rows), ok, len(rows) - ok))
sys.exit(0 if ok == len(rows) else 1)

