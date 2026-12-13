# coding=utf-8
"""核心腿的两套实现，与 main.py 里的 `_core_risk_on()` / `_gold_on()` 一一对应。

第五十一版起，两个盘的核心不一样：
  01 进攻：红利 60 / 国债 25 / 黄金 15，只有黄金带 60 日闸（RISK_GATE_MA=0）
  02 稳健：红利 85 / 黄金 15，两条腿各带闸（红利 200 日线、黄金 60 日线）

以前把数字抄在这里，结果 main.py 改了、这里忘了，两边结论对不上。
现在统一从 strategy_v51 取，改策略只改那一个文件。
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.join(os.path.dirname(BASE), "desk")
if DESK not in sys.path:
    sys.path.insert(0, DESK)

import strategy_v51 as S        # noqa: E402


def gated_core(panel):
    """01 进攻盘的核心腿：三腿，只有黄金带 60 日闸。"""
    return S.core_ret(panel, parts=(0.60, 0.25, 0.15), risk_ma=0, gold_ma=S.GOLD_GATE_MA)


def steady_core(panel):
    """02 稳健盘的核心腿：红利 85 + 黄金 15，两道闸各管一条腿。"""
    return S.core_ret(panel, parts=(0.85, 0.00, 0.15), risk_ma=200, gold_ma=S.GOLD_GATE_MA)
