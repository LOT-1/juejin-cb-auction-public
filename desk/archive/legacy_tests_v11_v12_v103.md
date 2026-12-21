# 失效测试归档：v11 / v12 / v103 时期

以下文件针对已经删除的旧版竞价模块（v11、v12、v103），入口或断言均不再适用于当前策略。保留在这里仅作历史参考，不进入 `desk/_runtests.py`。

- `test_cb_v11.py`、`test_cb_v11_entry.py`、`test_cb_v11_exit.py`、`test_cb_v11_metric.py`：v11 入场、出场与指标计算。
- `test_cb_v12.py`：v12 竞价模块。
- `test_cb_v103.py`：v103 模块。
- `test_pipeline.py`：旧版端到端流水线。

这些测试已在 2026-12-22 移入 `legacy_tests/`。当时替代它们的测试后来也因入场与仓位接口多次变更而更替，当前覆盖以 `desk/test_v2*.py` 与 `desk/test_v1*.py` 顶层现役文件为准。历史记录仅用于解释当初为何停用这些模块，不应作为当前行为依据。