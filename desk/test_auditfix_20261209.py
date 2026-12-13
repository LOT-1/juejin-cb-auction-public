# coding=utf-8
"""审计修复的离线单测：不启动策略、不报单。"""
import importlib.util
import os
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_01_trim():
    path = r"C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py"
    m = load(path, "audit_01")
    m._log = lambda *a, **k: None
    calls = []
    m._positions = lambda: {
        "SHSE.002456": {"volume": 50200, "available": 50200,
                        "market_value": 319272.0, "price": 6.36,
                        "created_at": "2026-12-09 09:46:36"},
    }
    m._nav = lambda: 980000.0
    m._today = lambda: "2026-12-10"
    m._hm = lambda: 9 * 60 + 35
    m._created_date = lambda p: "2026-12-09"
    m._best_bid = lambda sym, pos=None: 6.36
    m._px = lambda sym, pos=None: 6.36
    m._save = lambda **k: None
    def fake_order(**kw):
        calls.append(kw)
    m.order_target_volume = fake_order
    state = {"positions": {"SHSE.002456": {"entry": 6.3353, "date": "2026-12-09",
                                           "module": "A", "ts": 1.0}},
             "pending_sell": {}, "trim": {}}
    m._trim_overweight(state, {})
    assert calls, "应提交一笔存量压缩卖单"
    assert calls[0]["volume"] == 21600, calls[0]["volume"]
    assert calls[0]["symbol"] == "SHSE.002456"
    # 今日新仓不碰
    state2 = {"positions": {"SHSE.002456": {"entry": 6.3353, "date": "2026-12-10",
                                            "module": "A", "ts": 1.0}},
              "pending_sell": {}, "trim": {}}
    calls.clear()
    m._trim_overweight(state2, {})
    assert not calls, "今日新仓不能被压缩卖出"
    print("01 trim test OK target=21600")


def test_01_fill_only():
    path = r"C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py"
    m = load(path, "audit_01_fill")
    m._log = lambda *a, **k: None
    m._today = lambda: "2026-12-09"
    m._save = lambda **k: None
    reports = [{
        "account_id": m.ACCOUNT_ID, "exec_type": "Trade", "side": 2,
        "volume": 72000, "price": 6.31, "symbol": "SHSE.603169",
        "created_at": "2026-12-09 09:35:00", "exec_id": "y1",
    }]
    m.get_execution_reports = lambda: reports
    m._positions = lambda: {}                    # 已清零
    m._API_POS_FAIL = False
    m._POS_EMPTY = {'n': 2, 'since': 0.0}        # 连续两次读空才落账（12-10 加固）
    state = {"positions": {"SHSE.603169": {"entry": 6.5895, "module": "A", "ts": 1.0}},
             "pending_sell": {"SHSE.603169": {"reason": "隔日兑现", "px": 6.31, "ts": 1.0}},
             "trades": [], "seen_exec": {}}
    m._poll_fills(state)
    assert len(state["trades"]) == 1, state["trades"]
    assert abs(state["trades"][0]["ret"] - (6.31 / 6.5895 - 1.0)) < 1e-9
    m._poll_fills(state)
    assert len(state["trades"]) == 1
    print("01 fill-only test OK")


def test_01_exit_prev_overweight():
    path = r"C:\Users\user\.emgm3\projects\00000002-0000-4000-8000-000000000002\main.py"
    m = load(path, "audit_01_exit")
    m._log = lambda *a, **k: None
    sold = []
    m._positions = lambda: {
        "SHSE.603169": {"volume": 72000, "available": 72000,
                        "market_value": 439920.0, "price": 6.11,
                        "created_at": "2026-12-09 09:46:36"},
        "SZSE.002456": {"volume": 50200, "available": 50200,
                        "market_value": 319272.0, "price": 6.36,
                        "created_at": "2026-12-09 09:46:36"},
    }
    m._nav = lambda: 980000.0
    m._today = lambda: "2026-12-10"
    m._created_date = lambda p: "2026-12-09"
    m._px = lambda sym, pos=None: float(pos.get("price") or 0)
    m._save = lambda **k: None
    def fake_sell(sym, pos, reason, px=None, state=None):
        sold.append(sym)
        return True
    m._sell = fake_sell
    state = {"positions": {
        "SHSE.603169": {"entry": 6.5895, "date": "2026-12-09", "module": "A"},
        "SZSE.002456": {"entry": 6.3353, "date": "2026-12-09", "module": "A"},
    }}
    m._exit_prev(state, {})
    assert "SHSE.603169" in sold, sold
    assert "SZSE.002456" not in sold, sold
    print("01 exit-prev overweight test OK")


def test_02_fill_only():
    path = r"C:\Users\user\.emgm3\projects\00000001-0000-4000-8000-000000000001\main.py"
    m = load(path, "audit_02")
    m._log = lambda *a, **k: None
    m._today = lambda: "2026-12-09"
    m._save = lambda data, path=None: None
    reports = [{
        "account_id": m.ACCOUNT_ID, "exec_type": "Trade", "side": 2,
        "volume": 340, "price": 144.0, "symbol": "SHSE.118007",
        "created_at": "2026-12-09 13:05:00", "exec_id": "x1",
    }]
    m.get_execution_reports = lambda: reports
    m._positions = lambda: {}                    # 已清零
    m._API_POS_FAIL = False
    m._POS_EMPTY = {'n': 2, 'since': 0.0}        # 连续两次读空才落账（12-10 加固）
    state = {"positions": {"SHSE.118007": {"entry": 145.086, "date": "2026-12-09",
                                            "kind": "gap_down", "ts": 1.0}},
             "pending_sell": {"SHSE.118007": {"reason": "旧仓切换", "px": 143.449,
                                               "ts": 1.0}},
             "trades": [], "seen_exec": {}}
    m._poll_fills(state)
    assert len(state["trades"]) == 1, state["trades"]
    assert abs(state["trades"][0]["exit"] - 144.0) < 1e-9
    # 重复回报不能重复记账
    m._poll_fills(state)
    assert len(state["trades"]) == 1
    # 没有成交回报时，持仓消失不能造交易
    m._positions = lambda: {}
    m._API_POS_FAIL = False
    m._created_date = lambda p: "2026-12-09"
    state2 = {"positions": {"SHSE.118007": {"entry": 145.086, "ts": 1.0}},
              "pending": {}, "pending_sell": {"SHSE.118007": {"reason": "旧仓切换",
                                                               "px": 143.449, "ts": 1.0}},
              "entry_meta": {}, "trades": []}
    m._sync(state2)
    assert not state2["trades"], "无成交回报不能记交易"
    print("02 fill-only test OK")


def test_runner_session():
    path = r"C:\Users\user\掘金\runner.py"
    r = load(path, "audit_runner")
    for hh, mm, expect in [(9, 35, True), (11, 29, True), (11, 31, False),
                           (12, 30, False), (13, 5, True), (15, 1, False)]:
        now = datetime(2026, 12, 10, hh, mm)
        got = r.in_session(now)
        assert got == expect, (hh, mm, got, expect)
    assert r.in_lunch(datetime(2026, 12, 10, 12, 0)) is True
    print("runner session test OK")


if __name__ == "__main__":
    test_01_trim()
    test_01_fill_only()
    test_01_exit_prev_overweight()
    test_02_fill_only()
    test_runner_session()
    print("ALL AUDIT FIX TESTS PASSED")
