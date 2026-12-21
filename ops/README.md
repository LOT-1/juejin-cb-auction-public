# ops

系统运行时脚本。除明确标出的离线工具外，均需配合东方财富掘金量化终端使用。

| 文件 | 作用 |
|---|---|
| `live_accounts.py` | 双账户清单、工程路径、TAG 与调度配置；`runner.py` 每 20 秒热加载 |
| `runner.py` / `worker.py` | 交易日总控与单账户执行器；`runner_guard.py` 守护与自愈 |
| `preflight.py` | 盘前体检：环境、策略参数、缓存新鲜度、账户与预热记录；退出码等于 FAIL 项数 |
| `cb_preheat.py` | 转债日线与候选池预热，生成盘前校验文件 |
| `gm_atexit_guard.py` | 保留掘金 SDK 退出回调，同时恢复真实退出码与异常输出 |
| `evolution.py` | 收盘后按账户更新次日学习层参数 |
| `sim_report.py` | 仿真日报与净值曲线 |
| `hot_money.py` / `mx_mcp_probe.py` | 龙虎榜与妙想 MCP 数据接口 |
| `account_link.py` / `cutover_01_to_cb2.py` | 账户绑定与 01 迁移工具 |

历史探针、备份文件和一次性补丁保存在 `archive/`，不参与日常调度。

公开版本路径与账户标识已脱敏；换机运行前需在 `live_accounts.py` 与本目录脚本中填写本机路径。