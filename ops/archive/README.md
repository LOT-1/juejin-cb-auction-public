# ops/archive

本目录保存已停用的一次性脚本和改动前备份，供历史追溯，不参与日常调度与回归测试。

- 改动前快照：`*_before_*`、`*_pre_*`、`*_pre_hardening_*`、`*_pre_auditfix_*`
- 账户与接口探针：`probe_*.py`、`create_probe*.py`、`del_probe*.py`、`mx_mcp_probe.py`、`_cash_probe.py`
- 一次性补丁：`patch_*.py`、`fix_guards.py`
- 早期迁移与演练脚本：`clone_aggressive_v5.py`、`gen_star3.py`、`dry_run.py`、`dryrun_both.py`、`dump_accounts.py`
- 妙想接口临时响应：`research_mx_*.json`

当前运行以 `ops/` 顶层脚本和 `ops/live_accounts.py` 为准。