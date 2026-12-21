# desk

研究、回测、执行质量与回归测试目录。

## 现役核心

- `audit_all.py`：静态审计，检查策略工程、账户清单、调度配置与关键路径。
- `_runtests.py`：测试总闸，逐个子进程运行顶层 `test_*.py`，检查汇总行、`Traceback` 与退出码。
- `health.py`：策略看板生成与冻结参数核对。
- `execution_quality_report.py`：收盘后扫描竞价审计日志，计算成交率、滑点与未成交原因。
- `shadow_v16_collect.py` / `shadow_v16_analyze.py`：理论仓 v1.6 预注册影子检验的采集与分析。
- `limit_anchor_ab_20261222.py`：v22.6 限价锚 A/B 的复现脚本，结果在 `../research/v24/limit_anchor_ab_20261222.json`。
- `build_cb2_second.py`：01 克隆账户工程生成器，自动注入 v22.6 限价 A/B 参数。
- `test_v222_cutover.py`：双账户同源与限价 A/B 断言。

## 研究与回测

`backtest_v*.py`、`research_v*.py`、`sweep_*.py`、`walkforward.py` 等为各阶段回测与研究脚本；`strategies/`、`design/`、`analysis/` 与 `research/` 保存对应的设计、结果与报告。旧版本脚本保持原样，便于复核历史结论。

## 数据与产物

顶层 `*.csv` 为研究用 ETF 与转债缓存；`*.json` 为脚本输出；`*.html` 为看板与历史报告。`validate_public_repo.py` 检查公开仓库结构、链接与脱敏。

## 归档

`archive/` 保存不再参与现役回归的旧测试、一次性补丁脚本、备份与历史报告，说明见 [archive/README.md](archive/README.md)。