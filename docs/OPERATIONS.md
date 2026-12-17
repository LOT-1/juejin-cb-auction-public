# 运维手册 · v20.8 / v79.5

面向要在一台新机器上把这套仿真盘跑起来、或者每天早晨确认它不会出错的人。

---

## 1. 系统组成

| 账户 | key | 本金 | 当前版本 | 角色 |
|---|---|---|---:|---|
| `**ST` | 01 | 100 万 | `**ST-v79.5` | A 股进攻盘：2–3 板打板主引擎 + 弱转强 + 首板主线补位；最多 4 只、单只 18%；09:35–14:55 盘中扫描 |
| `***ST` | 02 | 100 万 | `***ST-v20.8` | 可转债：A 段竞价低开承接（主）+ B 段深跌触价网；C 段做市已关停；v20.8 起接入学习层 |

**运行时的目录关系**（与公开仓库的目录名不同，别混）：

| 运行时 | 公开仓库 | 作用 |
|---|---|---|
| 掘金工程目录 `...\.emgm3\projects\<sid>\main.py` | `strategy\01_stock_v79.5_main.py`、`strategy\02_cb_v20.8_main.py` | 两个策略主文件（worker 按 TAG 校验后拉起） |
| `掘金\runner.py`、`worker.py`、`live_accounts.py` 等 | `ops\` | 主控、守护、账户清单、体检、行情直连 |
| `掘金\desk\` | `desk\` | 研究、回测、回归测试、看板、产出 |
| `掘金\preflight.py` | `tools\preflight.py`（`ops\preflight.py` 同源） | 开盘前体检 |

`live_accounts.py` 是**唯一的账户清单**：账户 ID、策略 ID、版本 tag、时刻表都在这里。改账户只改这一个文件。

---

## 2. 一个交易日怎么跑（02 账户 v20.8 口径）

1. **08:50** 开机脚本拉起 `runner.py`（若这个点已开机）；否则 **09:20** 计划任务拉起。
2. **09:05** `mx_preopen.py` 生成妙想盘前条（`research\mx_*_latest.json`）。
3. **09:20** runner 体检、刷新龙虎榜席位信号。
4. **09:22** 拉起 02 进程（`auction` 模式）：启动时读学习层参数（`evolution.load('02')`：最多只数 / 单票等比缩放 / 模块缩放，只收紧不放宽）；
   - 09:24:56 抓竞价基准快照（此刻 `open` 仍是昨日值）；
   - 09:25:01 起轮询，直到 ≥60% 标的的 `open` 相对基准变化（定盘价已推送）；
   - 用 `gap = open / 昨收 − 1` 选券（池子：20 日均额 ≥ 2000 万、昨收 90–250、昨日涨幅 ≥ −5%、gap ∈ [−6%, −0.4%]；复合分 `0.4·z(−gap)+0.4·z(mom5)+0.2·z(amt20)`；取前 5 只、单只 18%、合计 90% 敞口、单票上限 45%）；
   - 限价 = 昨收（`AUC_LIM_PREM = 0.000`），逐只报单；
   - 09:26:40 仍未等到定盘价 → 落回 Plan B（09:31:30 现场定价）。
5. **09:30:30** 02 撤所有未成交的竞价单；已成交的进入持仓（柜台在 09:30 连续竞价后按开盘价附近撮合）。
6. **09:35** 01 起跑，盘中每 10 秒一轮扫描（09:35–14:55）；02 的 **B 段触价网**（跌破昨收 −6.5% 才接，跳过开盘已低开 ≤ −0.4% 的券）同时开启，直到 14:40。
7. **10:30** 02 的 A 段持仓全部卖出（`EXIT_HM = 10:30`）。
8. **13:00 / 13:10** 02 有两个 `algo` 补做窗口；**14:45** `risk` 巡检；**14:55** 两账户退出。
9. **15:05** 仿真日报；**15:07** 首跑取证（`desk\first_run_forensics.py`）；**15:20** 策略看板（`desk\health.py`）；**15:25** 转债日线缓存（`cb_cache_job.py`）；**15:30** `evolution.py` 重算次日学习层参数（`research\adaptive_params.json`，`valid_from` 次日）。

> C 段做市（09:33–14:48）已于 v20.7 关停：`MM_ON = False`。197 轮实盘平均 −5.39bp/轮，96 组 tick 参数单轮期望恒负。

runner 的默认时刻表是 01 的 `(09:35 algo, 13:05 algo, 14:45 risk)`；02 用自己的 `timetable`：`(09:22 auction, 09:35 algo, 10:30 algo, 13:00 algo, 13:10 algo, 14:45 risk)`。

---

## 3. 计划任务（作者机器上的配置，供移植参考）

| 时间 | 任务 | 入口 |
|---|---|---|
| 工作日 09:20 | 掘金仿真-开盘前拉起 | `runner.py` |
| 每天 09:25 | 守护看门狗 | `runner_guard.py` |
| 每天 09:35 | 盘中脉搏 | `pulse.py` |
| 工作日 15:12 | 纸面账户日更 | `paper\ledger.py --update` |
| 每天 15:20 | 策略看板 | `desk\health.py` |

开机启动脚本在 `%APPDATA%\...\Startup\` 下，工作日 08:50–15:30 登录时静默拉起 `runner.py`。旧任务（QuantPreopen、掘金02-午后拉起 等）已删除或禁用：02 的午后窗口由 runner 统一管理。

守护逻辑：runner 每 20 秒巡检两个账户的心跳文件（`logs\heartbeat_01.txt` / `heartbeat_02.txt`）；心跳超过 90 秒未更新，`runner_guard.py` 强杀并重启；策略进程盘中异常退出，runner 会立即排一次重启。

---

## 4. 门禁与自检

| 工具 | 做什么 | 通过标准 |
|---|---|---|
| `preflight.py` | 开盘前体检：终端进程、端口、账户净值、版本 tag、数值闸（发送时点、`EXIT_HM=10:30`、`ORDERS=5`、`MM_ON=False`、`AUC_SNAP_AT`、`AUC_LANDED_DEADLINE` 等） | 退出码 = `[FAIL]` 条数，0 为全绿 |
| `desk\audit_all.py` | 结构审计：策略常量、版本闸、死代码接线、02/v20.8 学习层门禁 | 39/39 |
| `desk\_runtests.py` | 单元测试总入口（假时钟模拟整个交易日；含 `test_v208_adaptive.py` 36 项、`test_v208_ops.py`） | 30/30 |
| `desk\check_undefined.py` | 未定义名字扫描（symtable + `dir(gm.api)`，补 pyflakes 对 `from gm.api import *` 失明的洞） | 0 条 |
| `desk\scan_dead_code.py` | AST 死代码扫描（v20.1 靠它发现 `_rank_cands` 从未被调用） | 人工看 |
| `desk\verify_v207_auction.py` | 回测复核 A 段主引擎 | 输出日均、t、胜率、回撤、逐月 |

版本闸：worker 启动前读工程目录 `main.py` 的 `TAG`，与 `live_accounts.py` 的 `tag=` 不一致就拒绝启动，防止两个不同版本的进程同时挂在一个账户上。

---

## 5. 常用命令

```bat
:: 开盘前体检（每天最重要的一条，0 失败才放心）
python ops\preflight.py

:: 静态审计 / 回归测试
python desk\audit_all.py
python desk\_runtests.py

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
| 体检报"账户读不到净值" | 终端在线后再跑一次；仍失败看 `account_link.py` 的 login 日志 |
| 到点没跑 | `logs\runner.log` 看最后一条；确认 `live_accounts.py` 的 tag 与 `main.py` 的 `TAG` 一致 |
| 盘中卡住 | 看 `logs\heartbeat_01.txt` / `heartbeat_02.txt` 的更新时间；超 90 秒看门狗会强杀重启 |
| 02 不报单（`mode=empty`） | 看 `logs\cb_auction_audit.jsonl`：定盘后快照的 `open` 是否有 ≥60% 相对 09:24:56 变化；没等到会落 Plan B |
| 数据停在昨天 | 跑一次 `ops\cb_cache_job.py` 重建日线缓存 |
| 状态文件残留"今日已完成" | 非交易时段正常；盘前仍报，把对应 state json 的日期字段清掉 |

---

## 7. 已知边界与存疑

- **样本内、窗口短**：主引擎数字来自 2026-07-01 → 12-08 的 100 个有效交易日。12 月前六日日均 +0.175%，离零很近。
- **成交率**：2026-12-17 首日挂单 4 只成交 4 只（限价 = 昨收，09:30:40 确认）；样本仅一天，不能外推。
- **网格 +62bp 复现不出来**：同一份分钟线任何口径都到不了，最好格子 +10.8bp（t=0.57）。该数已被撤回引用，网格 `GRID_ON = True` 维持原样。
- **`live_accounts.py` 里的策略文字描述**可能落后于版本号（以 `main.py` 文件头为准）。
- **`evolution.py` 净值断层处理**（`_nav_stats` 遇到相邻两日 >20% 跳变即切断）已随 v20.8 入仓。

---

## 8. 脱敏与目录对照

| 占位符 / 处理 | 原含义 |
|---|---|
| `REDACTED_EMGM_TOKEN` | 本机掘金柜台 `127.0.0.1:7002` 的 Bearer 令牌 |
| `EM_API_KEY`（环境变量） | 东方财富妙想 MCP 密钥；不入库，`mx_*` 运行时读取 |
| `0000000N-...-00000000000N` | 账户 / 工程 UUID，按首次出现顺序稳定替换 |
| `C:\Users\user\...` | 原作者的本机用户目录 |

- 原本把柜台令牌写成明文常量的文件已全部替换为 `REDACTED_EMGM_TOKEN`；直接运行 `ops/` / `desk/` 会带着占位符去请求柜台而被拒。要跑通，换成自己的令牌，或统一改成读环境变量。
- 已扫描确认：无邮箱，无真实手机号 / 证件号 / 营业部 / 资金账号 / 股东代码 / Cookie。
- 所有 `.py` 已逐个 `compile()` 通过。

**未收录**：原始行情数据（`data_cb`、`data_cb2`、`data_lhb`、分钟线 parquet）、`logs/`、`*.bak_*`、`__pycache__`、`_迁移备份/`、界面截图。`data/` 只保留三份由 tick 派生的 CSV（约 93KB）。

---

## 9. 移植到另一台机器

1. Windows + Python 3.9，装 `pandas`、`pyarrow`、`requests`，安装并登录东方财富掘金量化终端。
2. 把 `strategy\*.py` 放进掘金工程目录（`...\.emgm3\projects\<sid>\main.py`），按自己的账户改 `TAG` 与 `ACCOUNT_ID`。
3. 改 `ops\live_accounts.py`：`PROJECTS`、两个账户的 `id` / `sid` / `tag`。
4. 改各脚本开头的绝对路径常量（`BASE`、`LOGS`、缓存目录）。
5. 把 `REDACTED_EMGM_TOKEN` 换成自己的柜台上令牌；设置环境变量 `EM_API_KEY` 为妙想 MCP 密钥。
6. 跑 `python ops\preflight.py`，0 失败后再交给计划任务。