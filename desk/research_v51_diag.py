# coding=utf-8
"""诊断：v51 这轮扫出来的 24% 与 v50 记录的 19.3% 差在哪，逐个开关拆开看。

怀疑是某一项在旧 harness 里根本没开。不查清楚就照着 24% 去改代码，是拿一个
配置错误当收益。
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from backtest_v3 import load_panel
from backtest_v10 import run2
from backtest_v26 import LIVE, blend_multi
from backtest_v37 import stats
from backtest_v2 import COST
import strategy_v51 as S


def go(panel, core, core_w, **kw):
    name = kw.pop("_name", "-")
    p = dict(S.sat_params("01进攻"))
    p.update(kw)
    r = run2(panel, list(S.UNIVERSE), **p)
    acct = blend_multi([core, r["_ret"]], [core_w, 1.0 - core_w], COST)
    s = stats(acct)
    print("%-30s 年化 %6.2f%%  回撤 %7.2f%%  夏普 %5.2f  调仓 %4d"
          % (name, s["cagr"] * 100, s["mdd"] * 100,
             s["sharpe"], r["trades"]))
    return s


def main():
    panel = load_panel(list(S.UNIVERSE) + [S.BENCH, S.RISK, S.BOND, S.GOLD])
    c01 = S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)
    print("核心腿本身：年化 %.2f%% 回撤 %.2f%%" % (
        stats(c01)["cagr"] * 100, stats(c01)["mdd"] * 100))

    go(panel, c01, 0.20, _name="全开（v51 现役）")
    go(panel, c01, 0.20, heat_look=None, _name="关过热兑现")
    go(panel, c01, 0.20, entry_up=0, _name="关入场 4 周")
    go(panel, c01, 0.20, deadband=0.0, _name="关 5% 死区")
    go(panel, c01, 0.20, heat_look=None, entry_up=0, deadband=0.0,
       _name="全关（= v50 的 ev 口径）")
    go(panel, c01, 0.20, stop_ma=None, _name="再关止损（旧版最松）")

    r = run2(panel, list(S.UNIVERSE), **dict(LIVE, target_vol=0.30))
    print("\n旧 LIVE(target_vol=0.30) 纯卫星：年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 调仓 %d"
          % (r["cagr"] * 100, r["mdd"] * 100, r["sharpe"], r["trades"]))
    r2 = run2(panel, list(S.UNIVERSE), **S.sat_params("01进攻"))
    print("新 sat_params 纯卫星：       年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 调仓 %d"
          % (r2["cagr"] * 100, r2["mdd"] * 100, r2["sharpe"], r2["trades"]))


if __name__ == "__main__":
    main()

