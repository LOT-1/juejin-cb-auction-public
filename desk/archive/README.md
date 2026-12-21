# desk/archive

本目录保存不再参与现役回归和调度的工作文件。移入这里只为让顶层目录对应现在运行的策略与测试；文件仍在 Git 历史中可查。

## 顶层归档测试

- `test_aggr_exec.py`、`test_steady_exec.py`、`test_v6_exec.py`：依赖已退役的 v4/v6 演练账户与接口。
- `test_auditfix_20261209.py`：针对旧版 01/02 策略，`MAX_W` 与成交回报接口均已变更。
- `test_aggr_exec.py` 等 4 个脚本在 v22.4 之前受 `gm.api` 的 `atexit` 钩子影响，退出码一度被强制改为 0；总闸现已同时检查 `Traceback` 和非零退出码。

## legacy_tests

2026-12-22 从 `desk/` 顶层移入的 13 个旧测试：`test_cb_v103.py`、`test_cb_v11*.py`、`test_cb_v12.py`、`test_pipeline.py`、`test_v161_median.py`、`test_v173_sizing.py`、`test_auction_dryrun.py`、`test_auction_e2e_20261210.py`、`test_audit_20261210.py`、`test_hardening_20261210.py`。它们针对已删除或已重构的模块，不在现役 35 个回归测试中。v11 / v12 / v103 的旧说明见 [legacy_tests_v11_v12_v103.md](legacy_tests_v11_v12_v103.md)。

## legacy_scripts

一次性补丁（`patch_*.py`）、同步脚本（`sync_doc_*.py`）、临时草图（`_ap*.py`、`_v8*.py` 等）和改动前备份（`*_pre_v*.py`、`*_backup.py`）。均不再被现役代码引用。

## reports

2026-12-09 前后的阶段性报告与快照，未在现役文档或脚本中引用。当前报告由 `desk/health.py`、`ops/sim_report.py` 及 `execution_quality_report.py` 生成。