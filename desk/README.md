# 失效测试归档（v11 / v12 / v103 时代）

这些测试针对的是已经被删除或被替换的内部实现，留着会让人误以为"测试挂了"。

## 为什么失效

| 测试 | 调用的东西 | 现状 |
|---|---|---|
| test_cb_v11.py | `_vwap_signals` | v12 起改成低开信号，函数已删 |
| test_cb_v11_entry.py | `_entry_vwap` | v12 起改成竞价挂单，函数已删 |
| test_cb_v11_exit.py | `_exit_vwap` 的 VWAP 止损文案 | 现为 09:45 到点卖出 + -2.5% 止损 |
| test_cb_v11_metric.py | `_VWAP_CACHE` | 缓存结构已重写 |
| test_cb_v103.py | `_market_guard` | 大盘闸门已移除（弱市靠仓位与熔断控制） |
| test_cb_v12.py | `_gap_signals` | v14 起统一走 `_plan` + `_rank_cands` |
| test_pipeline.py | `algo(ctx)` / `risk_check(ctx)` | 现为掘金框架 `init` / `on_bar`，上下文按 bar 驱动 |

## 现在的对应覆盖

- 竞价计划、排序、限价、仓位：`../test_auction_check_20261210.py`、`../test_auction_e2e_20261210.py`
- 缓存字段与命中：`../test_cb_v13_cache.py`
- 状态/委托/成交聚合：`../test_audit_20261210.py`、`archive/test_auditfix_20261209.py`
- 加固回归：`../test_hardening_20261210.py`

需要复活某一条历史行为时，从 git/备份里取对应版本的 main.py，配上当时的测试，不要在现役代码上跑。
