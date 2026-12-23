# 运维手册 · v22.9 / 01 多资产 v23.0 / 02 转债 v21.7

适用于部署、每日开盘前检查与故障排查。

---

## 1. 系统组成

| 账户 | key | 本金 | 当前版本 | 角色 |
|---|---|---:|---|---|
| `***ST` | 02 | 100 万 | 代码 v21.7 / 执行 v22.9 / TAG `***ST-v20.8` | 可转债日内竞价：A 段竞价低开承接（主）+ B 段深跌触价网；C 段做市已关停；限价 `floor(昨收)`；FAK 切片强平 |
| `**ST` | 01 | 100 万 | v23.0 / TAG `**ST-v23.0` | 多资产核心–卫星：核心 20%（红利低波 12 / 国债 5 / 黄金 3）+ 卫星 80%（14 只宽基、行业、跨境 ETF）；09:35、13:05 调仓，14:45 风控巡检；状态 `logs/etf01_state.json` |

> 2026-12-19 至 12-23，01 曾临时并入 02 转债克隆机；12-23 起切回独立的多资产核心–卫星 v23.0，02 保持转债引擎。两账户策略、状态、账本、日志、心跳与学习层相互隔离。v22.8 起转债 aggressive 卖单改用 FAK 按买一挂量切片；v22.7 起 `risk` 有持仓时调用 `_force_flatten`，跨日旧仓 `exit_now=True`、`carry_over` 当日竞价停买。v22.9 起 `evolution.py` 的低波动加权只在滚动期望为正且样本达标时生效，负期望按 t 统计量分级收缩（02 于 12-24 起为 defensive / 0.70）；`runner.py` 对 `risk` 给 15 分钟补做窗并封顶 14:59。

**运行时的目录关系**（与公开仓库的目录名不同，别混）：

| 运行时 | 公开仓库 | 作用 |
|---|---|---|
| 掘金工程目录 `...\.emgm3\projects\<sid>\main.py` | `strategy\01_etf_core_sat_v23.0_main.py`、`strategy\02_cb_v20.8_main.py`（`01_cb2_second_v21.5_main.py`、`01_stock_v79.5_main.py` 留档） | 两个现役策略主文件（worker 按 TAG 校验后拉起） |
| `掘金\runner.py`、`worker.py`、`live_accounts.py` 等 | `ops\` | 主控、守护、账户清单、体检、行情直连 |
| `掘金\desk\` | `desk\` | 研究、回测、回归测试、看板、产出 |
| `掘金\preflight.py` | `tools\preflight.py`（`ops\preflight.py` 同源） | 开盘前体检 |

`ops/live_accounts.py` 是**唯一的账户清单**：账户 ID、策略 ID、工程目录、版本 TAG、时刻表都在这里。改账户只改这一个文件。

---

## 2. 一个交易日怎么跑（02 转债 v21.7 + 01 多资产 v23.0）

1. **08:50** 开机脚本拉起 `runner.py`（若这个点已开机）；否则 **09:20** 计划任务拉起。
2. **09:03** runner 起跑；**09:08** `cb_preheat` 预热 02 转债日线并校验缓存版本、数据日与覆盖。
3. **09:15 / 09:20** 妙想盘前 regime（`preopen`）→ 自动体检 `preflight`（含缓存版本闸与预热记录）。
4. **09:22** 拉起 auction 进程：读取学习层参数（`evolution.load(key)`：最多只数 / 单票等比缩放 / 模块缩放，只收紧不放宽）；并入跨日遗留库存。
   - 09:24:56 抓竞价基准快照；
   - 09:25:01 起轮询，直到 ≥60% 标的的 `open` 相对基准变化（定盘价已推送）；
   - v21.7：只让本轮 `open` 确实变化的标的进入选券（剔除仍带昨日 open 的未刷新标的），Plan B 同理只认实时价已跳空的集合；日志打印保留/剔除数量；
   - 用 `gap = open / 昨收 − 1` 选券：池子为 20 日均额 ≥ 2000 万、昨收 90–250、昨日涨幅 ≥ −5%、昨日振幅 ≤ 20%，`gap ∈ [−6.0%, −0.2%]`；
   - v21.5 打分：基础分 `f = 0.4·z(−gap) + 0.4·z(mom5) + 0.2·z(amt20)`，再用岭回归（λ=0.01）对波动率、动量秩和池内 PCA 前 3 因子载荷取残差 `r`，按 `e = 0.70·z(f) + 0.30·z(r)` 排序取前 5；
   - 仓位 `w = min(90% / n, 45%)`（5 只各 18%、4 只各 22.5%）；02 限价 = `floor(昨收)`，逐只报单；
   - 09:26:40 仍未等到定盘价 → 落回 Plan B（09:31:30 现场定价）。
5. **09:30:30** 撤掉未成交的竞价单；已成交的进入持仓（连续竞价后按开盘价附近撮合）。
6. **09:35–14:40** B 段触价网并行：跌破昨收 −6.5% 才接，跳过开盘已低开 ≤ −0.4% 的券；单笔 20%、最多 3 笔、持 10 分钟；14:40 后禁止新开仓。
7. **10:30** A 段持仓全部卖出（`EXIT_HM = 10:30`；卖单 90 秒未成交自动重试）。
8. **13:00 / 13:10** 02 转债 `algo` 补做窗口；**13:05** 01 ETF 调仓复核；**14:45** 01 风控巡检；**14:56** 02 `risk` 巡检（避开主循环互斥锁，早于 15:05 日报）。`risk` 错过原时刻后可在 15 分钟内补做（01 最晚 14:59，02 最晚 14:59），其他动作仍只补 8 分钟。
9. **14:55** 主循环退出并释放单实例锁。
10. **15:05–15:30** 仿真日报 → 首跑取证 → 模块胜率 → **15:12 双账户执行质量报告** → 策略看板 → 转债日线缓存 → `evolution.py` 按账户分别重算次日学习层参数。
11. **15:40** v1.6 影子检验采集器 `desk\shadow_v16_collect.py`（计划任务 `JuejinShadowV16Collector`）：抓取全池 1 分钟线并复算 V0/V1/V2/V3，写 `research\shadow_v16\daily.csv` 与 `raw\`；停止条件为 40 个有效交易日且候选券日 ≥ 600。窗口未达标时 `desk\shadow_v16_analyze.py` 只输出 `status=incomplete`（`--interim` 仅调试）；达标后一次性计算主终点。不交易、不改生产。

> C 段做市已于 v20.7 关停：`MM_ON = False`。197 轮仿真平均 −5.39bp/轮，96 组 tick 参数单轮期望恒负。

---

## 3. 计划任务（作者机器上的配置，供移植参考）

| 时间 | 任务 | 入口 |
|---|---|---|
| 工作日 09:03 | 掘金仿真-开盘前拉起 | `ops\runner.py` |
| 每天 09:25 | 守护看门狗 | `ops\runner_guard.py` |
| 每天 09:35 | 盘中脉搏 | `ops\pulse.py` |
| 工作日 15:12 | 纸面账户日更 | `paper\ledger.py --update` |
| 每天 15:12（runner 内置） | 收盘执行质量报告 | `desk\execution_quality_report.py` |
| 每天 15:20 | 策略看板 | `desk\health.py` |
| 每天 15:05 | 仿真日报 | `ops\sim_report.py`（按需启用） |
| 每天 15:40 | v1.6 影子检验采集 | `desk\shadow_v16_collect.py` |

开机启动脚本在 `%APPDATA%\...\Startup\` 下，工作日 08:50–15:30 登录时静默拉起 `runner.py`。

守护逻辑：runner 每 20 秒巡检两个账户的心跳文件（`logs\heartbeat_01.txt` / `heartbeat_02.txt`）；心跳超过 90 秒未更新，`runner_guard.py` 强杀并重启；策略进程盘中异常退出，runner 会立即排一次重启。v21.7 起，若日志尾部出现认证服务不可用（错误码 1025），该次退出不计入当天 3 次重启配额，改为 15/30/60/120/300 秒退避重试。v22.3 起，主循环每 20 秒检查 `live_accounts.py` 的修改时间与大小，变化即热更新 `TASKS` 与 `LIVE_BY_NAME`；克隆账户快速心跳必须与 `fast_beat_02<b>.txt` 规则一致，启动/重载时自检并由 `preflight.py` 复核。v22.4 起，`ops\gm_atexit_guard.py` 解除掘金 SDK 的 `atexit os._exit(0)` 对退出码的屏蔽，`preflight/cb_preheat/cutover/worker/runner/account_link` 的失败退出码与 runner 的 1001 重试分支恢复可观测。v22.7 起，`runner` 在交易时段用 `catchup_due()` 补拉过期 `algo`，1001 连败按 10/20/40 秒退避并在重启终端后按原模式重试；计划任务 `掘金仿真-交易时段唤醒` 每 10 分钟尝试唤醒，AC 空闲待机超时禁用。v22.9 起 `due_task()` 对 `risk` 模式使用 15 分钟补做窗且不越过 14:59，防止休眠恢复晚了十几分钟就把强平拖到次日。

---

## 4. 门禁与自检

| 工具 | 做什么 | 通过标准 |
|---|---|---|
| `ops\preflight.py` | 开盘前体检：终端进程、端口、账户净值、版本 TAG、数值闸（发送时点、`EXIT_HM=10:30`、`ORDERS=5`、`MM_ON=False`、`AUC_SNAP_AT`、`AUC_LANDED_DEADLINE` 等） | 退出码 = `[FAIL]` 条数，0 为全绿 |
| `desk\audit_all.py` | 结构审计：策略常量、版本闸、死代码接线、学习层门禁、v21.3–v22.9 执行安全、运维接线与退出码护栏 | 57/57 |
| `desk\_runtests.py` | 单元测试总入口（假时钟模拟整个交易日；含 v21.x、v22.2 切换、v22.3 运维、v22.4 退出码、v22.6 限价 A/B、v22.7 收盘强平、v22.8 FAK 与 v22.9 学习层/补窗测试；识别 Traceback 与非零退出码；历史失效脚本已移入 `desk/archive/`）。公开快照不含 `.emgm3` 工程目录，需在部署机运行 | 部署机 38/38 |
| `desk\test_v229_evolution.py` | v22.9 学习层专项：低波动条件、t 分级收缩、defensive 模式 | 16/16 |
| `desk\test_v229_runner_risk.py` | v22.9 调度专项：risk 15 分钟补做窗、14:59 封顶、非 risk 仍 8 分钟 | 14/14 |
| `desk\test_v224_exitcode.py` | v22.4 专项：退出码守卫（7/1/0）、幂等、6 个脚本接入、测试总闸判据 | 11/11 |
| `desk\test_v223_ops.py` | v22.3 专项：克隆快速心跳、清单热更新、冻结参数 AST 核对、看板自检、执行质量报告 | 14/14 |
| `desk\test_v222_cutover.py` | v22.2 账户迁移与双转债账户隔离测试 | 38/38 |
| `desk\check_undefined.py` | 未定义名字扫描（symtable + `dir(gm.api)`，补 pyflakes 对 `from gm.api import *` 失明的洞） | 0 条 |
| `desk\scan_dead_code.py` | AST 死代码扫描 | 人工看 |
| `desk\verify_v207_auction.py` | 回测复核 A 段主引擎 | 输出日均、t、胜率、回撤、逐月 |
| `desk\validate_public_repo.py` | 公开仓质量门禁：必需文件、禁用残留、README 关键口径、Markdown 相对链接、Python 语法、JSON/JSONL、疑似敏感信息与非占位 UUID | 输出 `PUBLIC VALIDATION OK`，退出码 0 |

版本闸：worker 启动前读工程目录 `main.py` 的 `TAG`，与 `live_accounts.py` 的 `tag=` 不一致就拒绝启动，防止两个不同版本的进程同时挂在一个账户上。

---

## 5. 常用命令

```bat
:: 开盘前体检（每天最重要的一条，0 失败才放心）
python ops\preflight.py

:: 静态审计 / 回归测试 / 切换测试 / 公开仓质量门禁
python desk\audit_all.py
python desk\_runtests.py
python desk\test_v222_cutover.py
python desk\validate_public_repo.py

:: 打开策略看板
python desk\health.py --open

:: 手动跑一次主控（一般不需要，计划任务会做）
python ops\runner.py

:: 手动更新转债日线缓存（收盘后任务失败时）
python ops\cb_cache_job.py
```

---

## 6. 故障排查

| 症状 | 先查什么 |
|---|---|
| 体检报"终端进程没在跑" | 打开掘金量化终端（`emgm3.exe`） |
| 体检报"7001 没监听" | 终端没登录成功，看终端是否停在登录页 |
| 体检报"账户读不到净值" | 终端在线后再跑一次；仍失败看 `ops\account_link.py` 的 login 日志 |
| 到点没跑 | `logs\runner.log` 看最后一条；若怀疑主循环异常被隔离，查 `logs\runner_errors.log` 的 traceback；确认 `live_accounts.py` 的 tag 与 `main.py` 的 `TAG` 一致 |
| 看板不更新/任务报 `ValueError: unsupported format character` | 检查 `desk\health.py` 的 HTML 模板 `%` 是否全部转义为 `%%`；修复后手动运行一次重建 `策略看板.html` |
| 盘中卡住 | 看 `logs\heartbeat_01.txt` / `heartbeat_02.txt` 的更新时间；超 90 秒看门狗会强杀重启 |
| 02 不报单（`mode=empty`） | 看 `logs\cb_auction_audit.jsonl`：定盘后快照的 `open` 是否有 ≥60% 相对 09:24:56 变化；没等到会落 Plan B |
| 日志出现“无法连接到认证服务”/1025 | runner v21.7 会自动退避重试且不扣配额；若持续超过 30 分钟仍失败，检查终端账号登录状态 |
| 数据停在昨天 | 跑一次 `ops\cb_cache_job.py` 重建日线缓存 |
| 01 不再按 ETF 策略下单或仍走转债 | 查 `live_accounts.py`：01 的 `engine` 应为 `etf_core`、`tag='**ST-v23.0'`、`state=logs\etf01_state.json`；看 `logs/starstarST.log` |
| 状态文件残留"今日已完成" | 非交易时段正常；盘前仍报，把对应 state json 的日期字段清掉 |

---

## 7. 公开版的脱敏与路径约定

- 柜台令牌统一为 `REDACTED_EMGM_TOKEN`；妙想 MCP 密钥只从环境变量 `EM_API_KEY` 读取，不入库、不打印。
- 账户与工程 UUID 统一为稳定占位 UUID（`0000000N-0000-4000-8000-00000000000N`），文件间交叉引用保持对应；真实账户与工程映射只在本地 `ops/live_accounts.py` 中维护。
- 本机用户目录统一写作 `C:\Users\user`；研究数据目录统一写作 `C:\Users\user\quant_data\...`。换机器运行时先改各脚本开头的路径常量。
- 原始行情、日志、状态文件、备份、`__pycache__` 不入库。

---

## 8. 已知边界与存疑

- **样本内、窗口短**：主引擎 99 日数字覆盖 2026-07-15 → 12-08 的单一市场状态；八年日线为收盘代理、不含 RRST 与 10:30 窗口，均属 B 级探索性证据。
- **执行楔子**：2026-12-17 仿真四笔低开订单成交价平均高于开盘价 0.581%，而 99 日路径笔均为 0.6263%；账户收益必须用逐笔成交价对账，不能拿路径回测替代。
- **首分钟耗散**：开盘到 10:30 毛收益的 76.7% 在 09:31 前完成；09:31 后入场日均仅 0.068%（t=0.53），延迟 5 分钟配对差 −0.4651 个百分点（t=−5.24）。
- **B 段网格**：声称的 +62bp 复现不出来，最好格子 +10.8bp（t=0.57），扣成本前约等于零；保留代码但不作为收益来源。
- **A 级证据为空**：当前全部为 B 级探索性证据；2026-12-21 起按预注册做 40 个交易日影子检验，不得因前 10 日结果改规则。
- **仿真非实盘**：所有订单只落在仿真柜台；不构成投资建议，不承诺收益。