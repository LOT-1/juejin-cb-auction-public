# desk 目录导览

研究、回测、执行质量与回归测试目录。该文件由平台源目录同步到公开仓与私有仓；修改脚本名称或同步清单时，请一并更新本导览。

## 现役核心

- `audit_all.py`：静态审计，检查策略工程、账户清单、调度配置与关键路径。
- `_runtests.py`：测试总闸，逐个子进程运行顶层 `test_*.py`，检查汇总行、`Traceback` 与退出码。
- `health.py`：策略看板生成与冻结参数核对。
- `strategy_v51.py`：01 多资产核心–卫星研究库；`core_ret()` 的黄金 60 日闸与红利风险闸均滞后 1 日，闸门成本按切换日计提，`RESEARCH_END` 锁定 `2026-12-18`；`PROFILES` 中 01/02 字段为历史研究占位，不供现役配置读取。
- `research_v52.py`：01 核心占比与现役验证池复算；结果写入 `research_v52.json`。
- `backtest_evidence.py`：生成 `research_v52_evidence.json`，记录输入/代码指纹、基线复核与截断/扰动前视抽检。
- `lab_v61_01_universe.py`：10 只现役验证池与 14 只候选池对照。
- `lab_v62_01_regime.py`：急跌闸门与 `e_floor` 网格。
- `lab_v63_01_band.py`：`graded_band` 与 `e_floor` 组合检验；其中 `oos` 为同源时间子样本，不是独立样本外。
- `lab_v64_entry_up.py`：`ENTRY_UP` 分档与 60 日权重窗口对齐。
- `lab_v65_01_execution_price.py`：01 收盘、次日开盘、次日收盘三种成交假设的敏感性审计，结果写入 `research_v65.json`；`research_v65.py` 为历史仓位结构实验，输出 `research_v65_legacy.json`。
- `lab_v66_tv_top10.py`：TradingView 点赞前十策略的 A 股 ETF 简化移植，结果写入 `research_v66_tv.json`；`research_v66.json` 为历史研究输出，两者不可混用。
- `lab_v67_tv_components.py`：把 TradingView 高赞策略拆成过滤/止损部件，在 01 卫星腿权重路径上做增量检验与 PMax 参数网格，结果写入 `research_v67_tv_components.json`。
- `institutional_risk.py`：组合层风险模型；风险平价、风险贡献、目标波动与压力测试。
- `institutional_capacity.py`：成交流水质量、平方根冲击校准与容量曲线；公开快照缺少逐笔成交时不生成实盘结论。
- `institutional_monitor.py`：策略衰减监控；滚动 Sharpe、回撤、CUSUM 与基准相关预警。
- `institutional_gate.py`：研究治理门控；PBO、DSR、按日聚类 t、块状 bootstrap 与试验账本校验。
- `lab_v68_institutional.py`：用公开 ETF 日线复核组合风险与 01 衰减监控，结果写入 `research_v68_institutional.json`；容量在公开快照中标记为 `not_run`。
- `test_v222_cutover.py`、`test_v223_ops.py`、`test_v224_exitcode.py`、`test_v227_safety.py`、`test_v232_sizing.py`、`test_v233_gold_lag.py`、`test_v234_evidence.py`、`test_v235_institutional.py`：双账户隔离、运维安全、退出码、仓位、黄金闸、证据报告与机构能力回归测试。
- `execution_quality_report.py`：收盘后扫描竞价审计日志，计算成交率、滑点与未成交原因。
- `zzshare_source.py`：zzshare 事件、情绪、板块与财务 PIT 适配层；`pull` 按日写入本地快照，`audit` 对比现有面板；`test_zzshare_source.py` 为离线回归。
- `shadow_v16_collect.py` / `shadow_v16_analyze.py`：理论仓 v1.6 预注册影子检验的采集与分析。
- `limit_anchor_ab_20261222.py`：v22.6 限价锚 A/B 的复现脚本，结果在 `../research/v24/limit_anchor_ab_20261222.json`。
- `build_cb2_second.py`：01 克隆账户工程生成器，自动注入 v22.6 限价 A/B 参数。
- `validate_public_repo.py`：公开仓质量门禁，仅存在于公开仓；检查结构、文档索引、关键数字、链接、Python/JSON、敏感残留与黄金闸静态护栏。

## 研究与回测

`backtest_v*.py`、`research_v*.py`、`sweep_*.py`、`walkforward.py`、`lab_v*.py` 为各阶段回测与研究脚本；对应的设计、结果与报告保存在仓库的 `research/`、`strategies/`、`design/`、`analysis/` 目录。旧版本脚本保持原样，便于复核历史结论，不应在整理目录时随意移动或重命名。

## 数据与产物

顶层 `*.csv` 为研究用 ETF 与转债缓存；`*.json` 为脚本输出；`*.html` 为看板与历史报告。公开仓不包含原始分钟、逐笔与账户数据，只保留派生结果、脱敏样本与复现脚本。

## 归档

`archive/` 保存不再参与现役回归的旧测试、一次性补丁脚本、备份与历史报告，说明见 [archive/README.md](archive/README.md)。

## 维护规则

- 平台源目录 `C:\Users\user\掘金\desk`（部署机）是源；新增或改名被仓库引用的文件时，必须同步更新 `sync_v232_repos.py` 的 `COPIES`。
- 修改研究口径后，先跑受影响的研究脚本，再跑 `_runtests.py`、`audit_all.py` 与公开仓 `validate_public_repo.py`。
- 仓库中根 README、README_EN 不由同步脚本复制，需两边核对；文档改动同步更新 `docs/README.md` 索引。