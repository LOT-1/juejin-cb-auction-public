# -*- coding: utf-8 -*-
"""全线静态核验：代码常量 / 版本闸 / 守卫 / 目录卫生 / 状态文件。只读，不改任何生产文件。"""
import ast
import io
import json
import os
import re
import sys

ROOT = r"C:\Users\user\掘金"
_LA_PATH = os.path.join(ROOT, "live_accounts.py")
_LA_NS = {"__file__": _LA_PATH, "__name__": "audit_live_accounts"}
try:
    exec(compile(io.open(_LA_PATH, encoding="utf-8").read(), _LA_PATH, "exec"), _LA_NS)  # noqa: S102
except Exception:
    _LA_NS = {}
_LA_ACCOUNTS = _LA_NS.get("ACCOUNTS") or []
_LA_BY_KEY = {str(a.get("key")): a for a in _LA_ACCOUNTS}
_MAIN01_DEFAULT = r"C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py"
_MAIN02_DEFAULT = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
MAIN01 = os.path.join((_LA_BY_KEY.get("01") or {}).get("project", ""), "main.py") \
    if (_LA_BY_KEY.get("01") or {}).get("project") else _MAIN01_DEFAULT
MAIN02 = os.path.join((_LA_BY_KEY.get("02") or {}).get("project", ""), "main.py") \
    if (_LA_BY_KEY.get("02") or {}).get("project") else _MAIN02_DEFAULT
_TAG01_EXPECT = (_LA_BY_KEY.get("01") or {}).get("tag", "**ST-v79.5")
_TAG02_EXPECT = (_LA_BY_KEY.get("02") or {}).get("tag", "***ST-v20.8")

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
    ck(c2.get("TAG") == _TAG02_EXPECT, "02 TAG", str(c2.get("TAG")))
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
        "AUC_SOFT": -0.002,   # v20.9（12-18）：-0.4% → -0.2%
    }
    bad = [k for k, v in exp.items() if c2.get(k) != v]
    ck(not bad, "02 时刻常量", "全部匹配" if not bad else "不符: " + ",".join(bad))
    ck(c2.get("SR_ON") is False and c2.get("SR_LIVE") is False,
       "02 SR 开关", "SR_ON=%s SR_LIVE=%s" % (c2.get("SR_ON"), c2.get("SR_LIVE")))
    ck(c2.get("GAP_HI") == -0.002, "02 跳空上沿(v20.9: -0.2%)", str(c2.get("GAP_HI")))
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
    # v21.3：出场对账补漏（12-17 四笔竞价仓 10:30 全卖、trades 只记 1 笔的根因）。
    # 锁四处接线：① 90 秒等待委托仍在柜台时不清 pending_sell；② 确认空仓后不再提前 return；
    # ③ _fresh_state 跨日补记（按限价、写上一交易日）；④ _record_trade 支持 day、出场记账传 cid。
    has_v213 = all(k in s2 for k in (
        "_SELL_HOLD_LOG", "继续等待不重复挂", "清旧标记稍后重挂",
        "v21.3 跨日补记",
        "def _record_trade(state, symbol, entry, exit_px, reason, commission=0.0, day=None):",
        "_counter_sell_fill(sym, mark.get('cid'))"))
    _sync_seg = ""
    for _n in ast.walk(t2):
        if isinstance(_n, ast.FunctionDef) and _n.name == "_sync":
            _sync_seg = ast.get_source_segment(s2, _n) or ""
            break
    _empty_no_ret = ("保留本地记录" in _sync_seg and "这里绝不能 return" in _sync_seg)
    ck(has_v213 and _empty_no_ret, "02 v21.3 出场对账（空仓清算+等待不清标记）",
       "全部接线在位" if (has_v213 and _empty_no_ret) else "缺 v21.3 接线")
    # v21.4：早盘数据时序——陈旧日线守卫（不拿滞后 pre_close 交易、冷却重试）+ 网格空池静默
    _dc_seg = ""
    for _n in ast.walk(t2):
        if isinstance(_n, ast.FunctionDef) and _n.name == "_daily_cache":
            _dc_seg = ast.get_source_segment(s2, _n) or ""
            break
    _snap_seg = ""
    for _n in ast.walk(t2):
        if isinstance(_n, ast.FunctionDef) and _n.name == "_snapshot":
            _snap_seg = ast.get_source_segment(s2, _n) or ""
            break
    has_v214 = all(k in s2 for k in (
        "_DAILY_STALE = {'ts': 0.0, 'log': 0.0, 'dd': ''}", "DAILY_RETRY_SEC = 240",
        "v21.4 日线数据滞后", "elif not ents:", "v21.4：日线还没到上一交易日"))
    _dc_guard = all(k in _dc_seg for k in (
        "if data_date < want:", "_DAILY_STALE['ts'] = time.time()",
        "_DAILY_STALE['dd'] = data_date", "return {}", "if (not force) and _DAILY_STALE['ts'] > 0"))
    _snap_guard = ("if not syms:" in _snap_seg and "return {}" in _snap_seg
                   and "v21.4" in _snap_seg)
    ck(has_v214 and _dc_guard and _snap_guard, "02 v21.4 陈旧日线守卫+空池短路",
       "守卫在位" if (has_v214 and _dc_guard and _snap_guard) else "缺 v21.4 守卫")
    # v21.5：RRST 启发打分风险中性化。锁死：常量、纯 Python 打分（脊回归/样本 z/秩）、
    # _daily_cache 拉 48 根并写 vol20+fac（version 16）、_universe 透传、_plan 经 _rank_cands 接线。
    _rank_seg = ""
    for _n in ast.walk(t2):
        if isinstance(_n, ast.FunctionDef) and _n.name == "_rank_cands":
            _rank_seg = ast.get_source_segment(s2, _n) or ""
            break
    has_v215 = all(k in s2 for k in (
        "RRST_ON = True", "RRST_GAMMA = 0.30", "RRST_LH = 40", "RRST_K = 3",
        "RRST_LAMBDA = 0.01", "DAILY_VERSION = 16", "DAILY_BARS = 48",
        "def _pca_loadings", "def _zrow_sample", "def _avg_ranks",
        "def _ridge_solve", "def _rrst_neutral", "def _rank_cands"))
    _rank_wired = ("_rrst_neutral(f, rows, uni)" in _rank_seg
                   and "_rank_cands(rows, uni)" in s2)
    _dc_v215 = all(k in _dc_seg for k in (
        "ret_of = {}", "count=DAILY_BARS", "'vol20': float(vol20)",
        "_facs = _pca_loadings(ret_of)", "'version': DAILY_VERSION"))
    _univ_v215 = ("'vol20': float(r.get('vol20') or 0.0)" in s2
                  and "'fac': list(r.get('fac') or [])" in s2)
    ck(has_v215 and _rank_wired and _dc_v215 and _univ_v215,
       "02 v21.5 RRST打分中性化（vol20+fac+残差化）",
       "常量/函数=%s 接线=%s 缓存=%s 透传=%s" % (has_v215, _rank_wired, _dc_v215, _univ_v215))
    # v21.5 研究证据：干净口径回测脚本在位（采纳残差化 + 否决双头分档 + 块自助）
    _btp = os.path.join(ROOT, "desk", "bt_rrst_style.py")
    _bts = read(_btp) if os.path.isfile(_btp) else ""
    _bt_ok = all(k in _bts for k in (
        "def run_variant", "def two_head_rejected", "def paired", "γ=0.30 Lh=40 k=3 ★",
        "B_BOOT = 2000", "_pca_loadings_np", "mirror_rank_cands"))
    ck(_bt_ok, "v21.5 回测脚本在位", ("%d 字节" % len(_bts)) if _bt_ok else "缺 bt_rrst_style.py 关键段")
    # v21.6：执行安全与跨日账实——网格收盘线、陈旧行情、在管券排除、跨日保留 pending、
    # 14:56 巡检写 risk 标记、_manage_exits 14:40 后仍清网格旧仓。
    _fresh_seg = ""
    _grid_seg = ""
    _mi_seg = ""
    _init_seg = ""
    for _n in ast.walk(t2):
        if isinstance(_n, ast.FunctionDef) and _n.name == "_fresh_state":
            _fresh_seg = ast.get_source_segment(s2, _n) or ""
        elif isinstance(_n, ast.FunctionDef) and _n.name == "_grid_cycle":
            _grid_seg = ast.get_source_segment(s2, _n) or ""
        elif isinstance(_n, ast.FunctionDef) and _n.name == "_manage_exits":
            _mi_seg = ast.get_source_segment(s2, _n) or ""
        elif isinstance(_n, ast.FunctionDef) and _n.name == "init":
            _init_seg = ast.get_source_segment(s2, _n) or ""
    _v216_ok = all(k in s2 for k in (
        "STALE_QUOTE_SEC = 30", "v21.6 网格入场跳过", "v21.6 跨日补记",
        "v21.6 跨日保留", "keep_pend", "grid_manage = bool(GRID_ON)"))
    _v216_guard = (
        "if _hm() >= GRID_END and not ents:" in _grid_seg
        and "if _hm() >= GRID_END:" in _grid_seg
        and "age > STALE_QUOTE_SEC" in _grid_seg
        and "state.get('pending_sell') or {}" in _grid_seg
        and "grid_manage and _hm() >= GRID_START" in _mi_seg
        and "keep_pend" in _fresh_seg and "跨日补记" in _fresh_seg
        and "risk_positions" in _init_seg and "'risk'] = True" in _init_seg)
    ck(_v216_ok and _v216_guard, "02 v21.6 网格收盘线+陈旧守卫+跨日账+巡检标记",
       "接线全部在位" if (_v216_ok and _v216_guard) else "缺 v21.6 接线")
    _v227_ok = all(k in s2 for k in (
        "def _force_flatten", "v22.7 收盘强平", "['exit_now'] = True",
        "risk_remaining", "aggressive=True", "carry_over", "skipped': 'carry_over'"))
    _v227_wire = ("_force_flatten(_state_risk" in _init_seg
                  and "'exit_now'] = True" in _fresh_seg
                  and "carry_over" in _fresh_seg
                  and "risk_remaining" in _init_seg)
    ck(_v227_ok and _v227_wire, "02 v22.7 收盘强平+跨日开盘即出",
       "接线全部在位" if (_v227_ok and _v227_wire) else "缺 v22.7 接线")
except Exception as exc:  # noqa: BLE001
    ck(False, "02 代码解析", repr(exc))

# ---------- 01 账户：v23.2 独立多资产核心–卫星，卫星池 10 只验证池 + 60 日权重窗 ----------
try:
    c1, _, _ = consts(MAIN01)
    ck(c1.get("TAG") == _TAG01_EXPECT, "01 TAG", str(c1.get("TAG")))
    _s1 = read(MAIN01)
    _acct1 = (_LA_BY_KEY.get("01") or {})
    if _acct1.get("engine") == "etf_core":
        ck(all(k in _s1 for k in ("RISK_ASSET", "CORE_PARTS", "SAT_W", "def _targets(",
                                   "def risk_check(", "HOLD_NUM", "GOLD_GATE_MA")),
           "01 多资产核心–卫星 v23.2", "核心/卫星/风控接线在位")
        ck(c1.get("VOL_WIN") == 60, "01 权重窗口 VOL_WIN=60", str(c1.get("VOL_WIN")))
        ck(c1.get("ENTRY_UP") == 4 and abs((c1.get("WEIGHT_CAP") or 0) - 0.85) < 1e-12,
           "01 入场确认与单只上限", "%s / %s" % (c1.get("ENTRY_UP"), c1.get("WEIGHT_CAP")))
        ck("r = r.iloc[-VOL_WIN:]" in _s1 and "rets = rets.iloc[-VOL_WIN:]" in _s1,
           "01 权重 60 日切片接线", "波动与协方差均切片")
        ck("and r60 > 0 and r20 > 0" in _s1 and "w[s] = min(w[s], WEIGHT_CAP)" in _s1,
           "01 入场确认与权重上限接线", "r20>0 + cap 0.85")
        _mu = re.search(r"^UNIVERSE\s*=\s*(\[[^\]]*\])", _s1, re.M | re.S)
        _ulist = ast.literal_eval(_mu.group(1)) if _mu else []
        ck(_ulist == ["SHSE.510500", "SZSE.159915", "SHSE.588000", "SHSE.512880",
                      "SHSE.512480", "SHSE.515030", "SHSE.513050", "SZSE.159920",
                      "SHSE.512690", "SHSE.512010"],
           "01 卫星池=10只验证池", " / ".join(_ulist))
        ck("cb2_second_20261219" not in _acct1.get("project", ""),
           "01 独立工程", _acct1.get("project", ""))
    else:
        ck(all(k in _s1 for k in ("def _force_flatten", "v22.7 收盘强平",
                                   "['exit_now'] = True", "risk_remaining")),
           "01 克隆机 v22.7 同步", "收盘强平与跨日处置已同步")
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
    ck(tags == {_TAG01_EXPECT, _TAG02_EXPECT}, "账户版本闸", " / ".join(sorted(tags)))
    req = ["name", "key", "id", "sid", "tag", "project", "state", "heartbeat", "log"]
    miss = [k for k in req if any(k not in a for a in accs)]
    ck(not miss, "账户字段完整", "齐全" if not miss else "缺 " + ",".join(miss))
    rs_ = read(os.path.join(ROOT, "runner.py"))
    ck('"timeout": 20400' in rs_ and "def make_tasks(accounts)" in rs_
       and "TASKS = make_tasks(LIVE_ACCOUNTS)" in rs_,
       "守护超时", "20400 秒，由 make_tasks 统一构建并支持热更新")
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
    # v21.4：09:08 盘前预热（cb_preheat），排在 preopen 之后、preflight 之前
    _dj = rs[rs.find("DAILY_JOBS = ["):rs.find("JOB_GRACE_MINUTES")]
    ck('(9, 8, "cb_preheat", [PREHEAT])' in _dj and "PREHEAT = os.path.join(BASE" in rs
       and -1 < _dj.find('"cb_preheat"') < _dj.find('"preflight"') < _dj.find('"cb_cache"'),
       "runner v21.4 09:08 cb_preheat 预热任务", "cb_preheat→preopen(09:15)→preflight 顺序在位")
    # v6.1：心跳新鲜就不再按时刻表重复拉起；互斥退出不算异常
    ck("def mutex_busy" in rs and "_hb = heartbeat_age(name)" in rs
       and 'mutex_busy(exit_task, state.get("started") or 0)' in rs,
       "runner v6.1 心跳去重+互斥不计异常", "存在")
    # 13:00 午后窗口交给 runner 自己（原 Windows 计划任务已禁用，两处一起拉会撞互斥）
    via_la = ns.get("ACCOUNTS") if ns else None
    _tt = [tuple(x) for a in (accs or []) if a.get("key") == "02"
           for x in (a.get("timetable") or [])]
    ck((13, 0, "algo") in _tt and (13, 10, "algo") in _tt,
       "02 午后拉起归 runner（13:00/13:10）", str(_tt))
    # v21.6：risk 巡检挪到 14:56（14:55 主循环退出后，避开单实例互斥锁）
    _timetable = [tuple(x) for x in (cr.get("TIMETABLE") or [])]
    _template = read(os.path.join(ROOT, "live_accounts_cb2.py"))
    ck((14, 56, "risk") in _timetable and (14, 45, "risk") not in _timetable
       and (14, 56, "risk") in _tt and (14, 45, "risk") not in _tt
       and "(14, 45, 'risk')" not in _template,
       "runner v21.6 收盘巡检 14:56", "默认=%s 02=%s" % (_timetable, _tt))
    ck("def catchup_due(" in rs and "catchup_due(now, task, st)" in rs
       and "终端已重启，15秒后重试" in rs and "restart_modes" in rs,
       "runner v22.7 休眠补拉起+1001 原地重试", "存在")
except Exception as exc:  # noqa: BLE001
    ck(False, "runner 解析", repr(exc))

# ---------- v22.7 交易时段唤醒任务 ----------
try:
    _wk = os.path.join(ROOT, "logs", "task_掘金仿真-交易时段唤醒.xml")
    _wtxt = io.open(_wk, encoding="utf-16").read() if os.path.exists(_wk) else ""
    ck("<WakeToRun>true</WakeToRun>" in _wtxt and "PT10M" in _wtxt,
       "v22.7 交易时段唤醒任务", "每10分钟唤醒，覆盖 09:00-16:00" if _wtxt else "缺 XML")
except Exception as exc:  # noqa: BLE001
    ck(False, "v22.7 交易时段唤醒任务", repr(exc))

# ---------- auction_check / runner_guard（v21.6 双账户动态） ----------
try:
    _ac = read(os.path.join(ROOT, "auction_check.py"))
    _rg = read(os.path.join(ROOT, "runner_guard.py"))
    _ac_ok = all(k in _ac for k in (
        "def accounts():", "getattr(live_accounts, 'ACCOUNTS', None)",
        "def once_per_day(day=None, marker_dir=None, key=None):"))
    _rg_ok = ("for acct in auction_check.accounts()" in _rg
              and "auction_check.once_per_day(key=key)" in _rg)
    ck(_ac_ok and _rg_ok, "auction_check v21.6 双账户动态自检",
       "动态账户=%s 逐账户 marker=%s" % (_ac_ok, _rg_ok))
except Exception as exc:  # noqa: BLE001
    ck(False, "auction_check 解析", repr(exc))

# ---------- cb_preheat（v21.4 盘前预热）----------
try:
    _php = os.path.join(ROOT, "cb_preheat.py")
    _ps2 = read(_php)
    ast.parse(_ps2)
    ck(all(k in _ps2 for k in ("refresh_cb_daily.refresh(quiet=True)", "mod._daily_cache(force=True)",
                               "_ensure_terminal", "NOTE 数据源尚未发布", "CB2_LOG_DIR")),
       "cb_preheat 盘前预热脚本", "刷新+重建+校验在位")
except Exception as exc:  # noqa: BLE001
    ck(False, "cb_preheat 解析", repr(exc))

# ---------- preflight ----------
try:
    pp = os.path.join(ROOT, "preflight.py")
    ps = read(pp)
    ast.parse(ps)
    ck("gbk" in ps, "preflight 解码", "gbk/replace")
    ck("TAG" in ps and "live_accounts" in ps, "preflight 动态版本闸", "存在")
except Exception as exc:  # noqa: BLE001
    ck(False, "preflight 解析", repr(exc))

# ---------- 状态文件（v22.2：路径从 live_accounts 取，01 切换后自动查 cb2b 状态） ----------
_states = [(a.get("state"), a.get("key") or a.get("name")) for a in _LA_ACCOUNTS] or [
    (os.path.join(ROOT, "logs", "dp_state_01.json"), "01"),
    (os.path.join(ROOT, "logs", "cb2_v14_state.json"), "02")]
for p, label in _states:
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

# ---------- v22.3 克隆心跳与热更新 ----------
try:
    _la_src = read(os.path.join(ROOT, "live_accounts.py"))
    _ns = {"__file__": os.path.join(ROOT, "live_accounts.py")}
    exec(compile(_la_src, "live_accounts.py", "exec"), _ns)
    _fb = {a["name"]: a.get("fast_beat", "") for a in _ns["ACCOUNTS"]}
    _e1 = {a["name"]: a.get("engine") for a in _ns["ACCOUNTS"]}
    _ok1 = (_fb.get("**ST", "").endswith("fast_beat_02b.txt")
            if _e1.get("**ST") == "cb2" else _fb.get("**ST", "").endswith("fast_beat_01.txt"))
    ck(_ok1 and _fb.get("***ST", "").endswith("fast_beat_02.txt"),
       "账户快速心跳路径",
       "01→%s，02→%s" % (os.path.basename(_fb.get("**ST", "")),
                         os.path.basename(_fb.get("***ST", ""))))
except Exception as exc:  # noqa: BLE001
    ck(False, "克隆快速心跳路径", repr(exc))

try:
    _runner_src = read(os.path.join(ROOT, "runner.py"))
    ck("reload_live_accounts_if_changed" in _runner_src
       and "fast_beat_path_mismatches" in _runner_src
       and "load_live_accounts" in _runner_src,
       "账户清单热更新", "mtime 变更自动重载 TASKS，在跑进程用启动时 task 配置收尾")
except Exception as exc:  # noqa: BLE001
    ck(False, "账户清单热更新", repr(exc))

# ---------- v22.4 退出码真实性（gm.api atexit os._exit(0) 屏蔽） ----------
try:
    _guard_src = read(os.path.join(ROOT, "gm_atexit_guard.py"))
    _guard_files = ["worker.py", "preflight.py", "cb_preheat.py",
                    "cutover_01_to_cb2.py", "runner.py", "account_link.py"]
    _guard_missing = [fn for fn in _guard_files
                      if "install_exit_code_guard" not in read(os.path.join(ROOT, fn))]
    ck("_REAL_OS_EXIT" in _guard_src and "atexit.register(_final_exit)" in _guard_src
       and not _guard_missing,
       "gm 退出码护栏",
       "6/6 脚本接入；atexit 回调保留 sys.exit/未捕获异常的真实退出码"
       if not _guard_missing else "缺：" + ",".join(_guard_missing))
except Exception as exc:  # noqa: BLE001
    ck(False, "gm 退出码护栏", repr(exc))

try:
    _pf_src = read(os.path.join(ROOT, "preflight.py"))
    _cbp_src = read(os.path.join(ROOT, "cb_preheat.py"))
    _wk_src = read(os.path.join(ROOT, "worker.py"))
    _rt_src = read(os.path.join(ROOT, "desk", "_runtests.py"))
    ck("sys.exit(main())" in _pf_src and "sys.exit(main())" in _cbp_src
       and "sys.exit(code)" in _wk_src
       and "Traceback" in _rt_src and "rc != 0" in _rt_src,
       "退出码契约", "preflight/cb_preheat/worker/测试总闸均保留真实退出码")
except Exception as exc:  # noqa: BLE001
    ck(False, "退出码契约", repr(exc))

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

