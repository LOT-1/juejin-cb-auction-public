# Juejin Dual Paper-Trading System: Convertible-Bond Auction + Multi-Asset Core–Satellite

A two-account paper-trading system running on Eastmoney's Juejin quant terminal (`emgm3`). Each account starts with CNY 1 million and trades two independent strategies: account 01 runs a multi-asset core–satellite portfolio (runtime v23.2 / TAG `**ST-v23.2`, research basis v23.2.1), while account 02 runs a convertible-bond opening-auction and T+0 grid engine (v21.7 strategy, execution and learning layer v22.9). All orders go to simulated accounts; nothing here connects to live trading. The repository contains strategy code, backtests, execution research, regression tests, audit records, and documented failures.

[Chinese](README.md) · [Operations manual (Chinese)](docs/OPERATIONS.md) · [Document index (Chinese)](docs/README.md) · [Changelog (Chinese)](docs/CHANGELOG.md) · [Experience summary (Chinese)](docs/18仓库整理与经验沉淀_20261224.md) · [Theory v2.9 mapping (Chinese)](docs/19理论_v2.9执行边界与策略治理_20261224.md) · [Theory v3.0 and v38 mapping (Chinese)](docs/20理论_v3.0风险预算与v38宽基ETF_20261224.md) · [Theory v3.1 and v39 mapping (Chinese)](docs/21理论_v3.1注意力溢价与T+1执行边界_20261224.md) · [Theory v3.1.1 paper and brief mapping (Chinese)](docs/22理论_v3.1.1可见的价格与可取的收益_20261224.md) · [Theory repository](https://github.com/LOT-1/liquidity-role-anchor-theory)

## Current setup

| Account | Strategy role | Engine / tag | Execution | State file |
|---|---|---|---|---|
| 01 · `**ST` | Multi-asset core–satellite (independent) | v23.2 / TAG `**ST-v23.2` | Rebalance 09:35, 13:05; risk check 14:45 | `logs/etf01_state.json` |
| 02 · `***ST` | Convertible-bond auction + T+0 grid | v21.7 engine (exec v22.9) / TAG `***ST-v20.8` | Limit `floor(previous close)`; FAK slice flatten | `logs/cb2_v14_state.json` |

The two accounts are isolated in strategy logic, state files, ledgers, logs, heartbeats, and learning parameters. They do not share a universe, sizing rule, or exit logic.

Account 01 previously ran an A-share offense strategy (v79.5, Engine S4). Re-tested on the production basis over 8,642,798 panel rows from 2019 to 2026, it produced n=2,478, a mean net return of −0.6038% per trade, a 28.3% win rate, day-clustered t=−12.78, and negative results in every year; four paper trades averaged −0.7273%. In v22.2 it was temporarily merged into account 02's convertible-bond clone from 12-19 to 12-23. On 12-23 it was switched back to an independent multi-asset core–satellite strategy under the rule that the two accounts must run different strategies without asset-class restrictions; the old S4 is not restored.

## Strategies

### 01: Multi-asset core–satellite v23.2 (research basis v23.2.1)

- **Core 20%:** dividend low-volatility ETF 512890 at 12%, 10-year treasury ETF 511260 at 5%, gold ETF 518880 at 3%. When gold closes below its 60-day moving average, its 3% sleeve moves to the treasury ETF. The core is not timed or stopped out; it is the portfolio floor.
- **Satellite 80%:** a 10-ETF validated pool of broad-index, sector, and cross-border funds (510500, 159915, 588000, 512880, 512480, 515030, 513050, 159920, 512690, 512010). Score = `0.4 × 20-day momentum percentile + 0.6 × 60-day momentum percentile`; require price above the 60-day MA, positive 60-day momentum and a positive latest 20-day return; hold top two; pairwise correlation cap 0.80; 85% single-name satellite cap; inverse-volatility weights over the latest 60 trading days; portfolio annualised volatility budget 30%; single-name capacity 50% of average daily turnover.
- **Risk controls:** CSI 300 below its 52-week MA compresses satellite exposure continuously; a 10% drawdown from the 60-day high triggers a hard zero; satellite holdings stop out below the 40-day MA; a 20-day gain above 25% realises half; risk check at 14:45, recheck at 13:05.
- **Asset classes:** the code applies no hard prefix filter for ETFs or stocks; the core covers dividend, treasury, and gold, while the satellite pool covers broad-index, sector, and cross-border equity ETFs. Any stock or ETF added to `UNIVERSE` follows the same momentum, correlation, and risk rules. It is fully independent of account 02's convertible-bond intraday engine.
- **Execution:** slices capped at 15% of NAV, 10 seconds apart; post-trade read-back with 1.5% tolerance; one widened-buffer repair pass if breached.

Evidence: `research_v52.json`, profile `01-cw0.20` on the 10-ETF pool, 1,919 trading days from 2019-01 to 2026-12: CAGR 25.34%, max drawdown −10.51%, Sharpe 1.63 (one-way cost 0.12%, corrected 2026-12-24 for the one-day lagged gold gate; historical backtest, not a forward guarantee). On the same basis the 14-ETF v23.0 pool delivered 23.24% / −13.33% / 1.47; v23.1 returns to the validated pool, dropping 510300 (benchmark), 510880 (same exposure as the core dividend leg), 513100 (cross-timezone QDII), and 512100 (weakest follow-through). See `research_v61.json`. v23.2 restores the missing entry confirmation (`ENTRY_UP=4`) and 60-day sizing window (the old code used all 320 days) and adds `WEIGHT_CAP=0.85`; under the corrected basis `research_v64.json` shows entry_up=0 at 24.20% / −12.16% / 1.53 versus entry_up=4 at 25.34% / −10.51% / 1.63. All 2023+ slices are time subsamples of the same full sample, not independent out-of-sample tests.

### 02: Convertible-bond opening-auction engine v21.7

#### Engine A: opening-auction gap (main)

After the 09:25 auction print, select gap-down convertible bonds using the actual `open`, enter equal-weight, and close all positions by 10:30; limit is `floor(previous close)`.

- Universe: 20-day average turnover at least CNY 20 million; previous close 90–250; previous-day return at least −5%; previous-day range at most 20%.
- Gap: `gap = open / prev_close - 1` in [−6.0%, −0.2%].
- Base score: `f = 0.4·z(-gap) + 0.4·z(5-day momentum) + 0.2·z(20-day turnover)`.
- v21.5 risk neutralisation: regress `f` on `log(vol20%)` and its square, average momentum rank, and the bond's loadings on the first three within-pool PCA factors using ridge regression (λ=0.01), then take residual `r`; final score `e = 0.70·z(f) + 0.30·z(r)`, top five. Bonds without `vol20` fall back to the base score.
- Position size: equal weight `w = min(90% / n, 45%)`; five names at 18% each, four at 22.5% each, single-name cap 45%.

#### Engine B: dip grid

Runs from 09:35 to 14:40. Buys when price falls below previous close by 6.5%, skipping bonds that opened at or below −0.4%. Position size 20%, up to three trades, 10-minute holding period.

#### Engine C: market making (retired)

`MM_ON = False` since v20.7. A total of 197 paper rounds lost CNY 233.81 (−5.39bp per round), and 96 parameter sets tested on 3-second order books all had negative per-round expectation. Code is retained for audit.

#### Trading day

| Time | Action |
|---|---|
| 09:03 / 09:08 | `runner` starts; `cb_preheat` refreshes and validates the convertible-bond daily cache |
| 09:15 / 09:20 | Pre-market regime update; `preflight` checks |
| 09:22 | Auction process starts, loads learning parameters, and merges carried inventory |
| 09:24:56 | Capture pre-auction baseline snapshot |
| From 09:25:01 | Poll until at least 60% of symbols have a changed `open`; select and order from `open` |
| 09:26:40 | If the auction print is still missing, switch to Plan B (deadline 09:31:30) |
| 09:30:30 | Cancel unfilled orders |
| 10:30 | Sell all Engine A positions; unfilled sells retry for 90 seconds |
| 09:35–14:40 | Engine B runs in parallel |
| 14:56 | Risk check writes `risk=True/risk_at`; if positions remain, `_force_flatten` liquidates and records `risk_remaining` |
| 15:05–15:30 | Daily report, attribution, module statistics, dashboard, cache update, and learning-step update |

Account 01 rebalances at 09:35, 13:05, and 14:45, independently of the table above.

## Execution controls

- **Auction-print freshness (v21.7):** the 09:25 poll records the set of symbols whose `open` changed in the current round (`_changed`), and only those symbols enter selection. Plan B uses the same restriction with live prices.
- **Execution safety (v21.6):** Engine B stops opening positions after 14:40; quotes older than 30 seconds are skipped; only one module may order a given bond; carried inventory and pending-sell flags survive across days.
- **FAK slice flatten (v22.8):** when clearing carried positions on 12-23, whole-size sell orders at bid × 0.997 failed to fill in the simulator because they exceeded the top-bid size. `_sell(..., aggressive=True)` now uses `OrderType_Limit_FAK`, slices by top-bid volume `cap = max(10, (min(bid_v, 500)//10)*10)`, prices at bid × 0.997, and retries every second; `_force_flatten` keeps cancellation, orphan adoption, looping, and the 150-second timeout.
- **Close flatten and sleep recovery (v22.7):** `risk` calls `_force_flatten` when positions remain; cross-day inventory is marked `exit_now=True`; `carry_over` skips the auction and sells from 09:30; `runner` adds `catchup_due` and 1001 retries in the original mode; a weekday wake task was registered. See [the v22.8 note (Chinese)](docs/13v22.8收盘强平与01多资产切换_20261223.md).
- **Evidence-tiered risk sizing and close-flatten grace (v22.9):** low-volatility upscaling in `evolution.py` now requires sufficient trades, positive rolling expectancy, and profit factor ≥1; a one-sample t statistic of rolling trade returns is added, with negative expectancy and t ≤ −1.5 scaled by 0.70 and weaker negative expectancy by 0.80. From 12-24 account 02 moves from `0.88 / 4 / 0.1584 / normal` to `0.70 / 4 / 0.126 / defensive`. `runner.py` allows a 15-minute catch-up window for `risk` capped at 14:59, while other actions keep 8 minutes. See [the v22.9 note (Chinese)](docs/14v22.9学习层证据分级与强平补窗_20261223.md).
- **Entry confirmation and sizing window (v23.2):** the live `main.py` used `r20` only in the score, not as an entry filter, and `_weights` computed volatility/covariance over the full 320-day history. v23.2 adds `ENTRY_UP=4`, `VOL_WIN=60`, and `WEIGHT_CAP=0.85` to match `strategy_v51` / `backtest_v10.run2`; the `health.py` frozen check grows from 10 to 13 items, audit passes 62/62, tests pass 40/40. See [the v23.2 note (Chinese)](docs/16v23.2入场确认与权重窗口对齐_20261223.md) and [the v23.2.1 basis correction](docs/17v23.2.1黄金闸口径修正与整理_20261224.md). The live 01 `UNIVERSE` held 14 names while `strategy_v51.UNIVERSE`, `research_v52.py`, and `preflight.py` validated 10. `lab_v61_01_universe.py` reran both pools with identical full-open rules: 10 names 25.34% CAGR / −10.51% MDD / 1.63 Sharpe; 14 names 23.24% / −13.33% / 1.47. v23.1 restores the 10-name pool and adds `UNIVERSE` to the `health.py` frozen-parameter check; `research_v52.json` is regenerated on the 10-name pool. See [the v23.1 note (Chinese)](docs/15v23.1卫星池对齐验证集_20261223.md).
- **Exit codes (v22.4):** the Juejin SDK's `atexit` handler calls `os._exit(0)` and overwrites real exit codes. `ops/gm_atexit_guard.py` records and restores the real code; `desk/_runtests.py` checks both `Traceback` output and non-zero exit codes.
- **Limit-anchor research (v22.6, live A/B ended):** in five days of 3-second ticks (60 bonds, 32 candidate bond-days), the first ask at 09:30 is a median +0.299% above the open. With a limit at the open, filled names return −0.338% from open to 10:30 versus +0.386% for unfilled names, a selection gap of −0.724pp. At `open + 0.2%`, the groups return +0.112% and +0.119% (gap −0.008pp); at `open + 0.4%`, the gap returns to −0.416pp. On the 97-day minute proxy, `open + 0.2%` beats the previous-close anchor by +0.210% per day (t=5.65; positive on 78.4% of days). Account 01 has left the convertible-bond engine, so this limit is no longer used in production; account 02 keeps the previous-close limit. See [the v22.6 note (Chinese)](docs/11v22.6执行限价锚AB_20261222.md).

## Results

### 01 Multi-asset core–satellite (historical backtest)

2019-01 to 2026-12, 1,919 trading days, one-way cost 0.12%.

| Profile | CAGR | Max drawdown | Sharpe |
|---|---:|---:|---:|
| 01-cw0.10 | 27.1% | −12.1% | 1.58 |
| 01-cw0.15 | 26.2% | −11.3% | 1.60 |
| 01-cw0.20 (live) | 25.3% | −10.5% | 1.63 |
| 01-cw0.25 | 24.5% | −9.7% | 1.65 |
| 01-cw0.30 | 23.6% | −9.4% | 1.67 |
| Control: 14-ETF v23.0 pool, cw0.20 | 23.2% | −13.3% | 1.47 |

Historical backtest only; future implementation shortfall and tracking error are not deducted. The 2026-12-24 revision lagged the 60-day gold gate by one day to remove same-close look-ahead; live parameters and TAG are unchanged.

### 02 Convertible bonds: 99-day minute sample

2026-07-15 to 2026-12-08; 97 valid trading days, 4,603 candidate bond-days, 476 top-five trades. Entered at the first-minute bar open, exited at 10:30, 10bp round-trip cost.

| Metric | v21.5 | v20.8 base score |
|---|---:|---:|
| Mean daily net path return | 0.5520% | 0.5129% |
| Daily t-statistic | 3.74 | 3.37 |
| Daily win rate / max drawdown | 64.6% / −3.61% | — |
| Sharpe / compounded return | 5.96 / +70.67% | — |
| Mean net return per trade / win rate | +0.6263% / 59.5% | — |

Price-path results conditional on filling near the opening price, not account returns.

### 02 Convertible bonds: eight-year daily panel, production basis

2019-01-02 to 2026-12-18; 558 convertible bonds, 423,983 bond-days, 1,932 trading days; previous close 90–250 filter, close-to-close proxy, 10bp cost.

| Portfolio | Gross/day | Net/day | t | Sharpe | Max drawdown | Positive years |
|---|---:|---:|---:|---:|---:|---:|
| Base composite top five | 0.2618% | 0.1618% | 6.15 | 1.39 | −48.92% | 6/8 |
| Deep-gap only top five | 0.3059% | 0.2059% | 7.44 | 1.84 | −48.05% | 8/8 |

Deep-score rank IC is 0.0288 (t=2.89); 2,000 random-selection placebos average 0.2135% (p=0.001). Returns are right-skewed: the top 10% of 476 trades contribute 53.1% of positive return.

### Execution and window

- In a 107-day minute bridge sample, open-to-10:30 gross return is 0.6816%, open-to-close 0.1816%, a window term of +0.5001pp (95% CI [0.1327, 0.8633]); 76.7% of the open-to-10:30 gross return is realised before 09:31.
- The four gap-down paper fills on 2026-12-17 averaged 0.581% above the open (range 0.201%–0.798%); two gap-up fills printed below the open. Path returns measured from the open are not account returns.
- Exit geometry on the same 99-day sample: 10:30 has the best mean (0.5520%); 09:31 gives 0.3938% (Sharpe 9.96); a 0.75% take-profit gives 0.2838% (Sharpe 12.12); trailing stops are all negative. First-minute weak exit averages 0.5543%, not significantly different from baseline (paired t=0.04), shadow only.

### 02 Paper ledger and learning layer (through 2026-12-23)

- 16 valid trades after excluding 17 legacy market-making `orphan` exits: 37.5% win rate, profit factor 0.287, mean −0.703%, t=−1.67; the five auction trades on 12-23 summed to −12.73%, leaving NAV at 979,314.99.
- The 2026 daily open-to-close proxy (225 days) averages +0.137% per day (t=1.00) and −0.208% over the last 15 days; `mom5_prev`, `med_gap`, and `breadth` gates all fail to turn positive in that recent window, so no hindsight gate is promoted to production.
- v22.9 tightens sizing by t statistic: from 12-24, `risk_scalar=0.70`, `max_pos=4`, `max_w=0.126`, `mode=defensive`; the four-name equal-weight exposure cap falls from 79.2% to 63.0%. The learning layer only tightens until positive expectancy is re-established.

Evidence grade is B-level exploratory; no A-level pre-registered confirmatory evidence yet. Theory and cross-market tests: [Liquidity Role and Anchor Spread Theory](https://github.com/LOT-1/liquidity-role-anchor-theory). The v3.1.1 limit-up execution study covers 63,175 signals from 2022 to 2026: paper return +2.01%, T+1 executable return -0.49% (fill sample -0.69%). The revision adds attention rent, institutional asymmetry, arbitrage limits, and five counterarguments, indicating that the close-to-close premium sits in the unfillable overnight gap and does not justify higher short-term exposure.

## Falsified directions

These failed under the available data and cost model; do not retry without new evidence.

- Signals: own time-series momentum in convertible bonds (48 tests, |t|≤1.23); cross-sectional momentum and reversal (40 tests, 37 significantly negative); order-book imbalance direction (0.049bp versus 4.43bp cost); minute-level stock-bond linkage (non-overlapping t=1.1–1.5); informed versus uninformed sell-side separation (t<1.6); one-sided market making (constant −5 to −6bp); convertible bonds gapping above 0.3% (average −29.4bp by 10:00, t=−11.8); limit-up chasing without execution conditions (−1.33%, t=−23); old 01 S4 (−0.6038% per trade, negative every year).
- Execution: 09:30:05 market-order fallback (+12.1bp worse); 09:30 limit fallback (adverse selection); threshold tightened from −0.4% to −2.5% (monotonically worse); pool widened to 20/30 names (worse); overbooking and cash truncation (orders freeze cash at submission); order time 09:24:52 to 09:24:58 (no difference); exit time scan from 09:31 to 14:57 (non-monotone); holding past 10:30 (no extra return, larger drawdown); rank-tilted sizing (Spearman ρ=−0.04).
- Overlays: stop-loss ladders reduce mean daily return at every step; Engine B's claimed +62bp does not replicate (best cell +10.8bp, t=0.57); a five-minute delayed entry averages 0.0869% per day, a paired difference of −0.4651pp (t=−5.24).

Details and raw results are in `docs/`, `research/`, and the theory repository.

## Repository layout

| Path | Contents |
|---|---|
| `strategy/` | Live strategies: `01_etf_core_sat_v23.2_main.py`, `02_cb_v20.8_main.py`; archived `01_cb2_second_v21.5_main.py` (retired clone) and `01_stock_v79.5_main.py` (old 01) |
| `ops/` | Runtime control, account list, checks, preheat, market data, and learning layer; `ops/archive/` holds old probes and backups |
| `desk/` | Backtests, research, execution quality, dashboard, and regression tests; see [desk/README.md](desk/README.md); `desk/archive/` holds old tests, patch scripts, and report snapshots |
| `research/` | Research JSON: v22 anchor spread and S4 falsification, v24 limit-anchor A/B |
| `docs/` | Operations manual, changelog, and research notes; index in [docs/README.md](docs/README.md) |
| `analysis/` | v19.x auction backtests `bt1`–`bt16` |
| `design/` | v16 to v18.7 design records and early reports |
| `strategies/` | Event studies, ETF rotation, limit-up and dragon-tiger list research |
| `cb/` | Convertible-bond ledger engine, intraday scheduler, and research grids |
| `paper/` | Paper-account ledgers, mirrors, and reconciliation |
| `tools/` | Market snapshots, acceptance checks, Miaoxiang MCP client, and standalone health checks |
| `data/` | Derived CSV for auction error and gap research |

## Running and replication

Environment: Windows, Python 3.9, `pandas`, `pyarrow`, `requests`. Account-facing functions require the Eastmoney Juejin quant terminal.

```bat
:: Public-repository checks: structure, docs index, links, syntax, JSON, sensitive data, and research guards; runnable in this snapshot
python desk\validate_public_repo.py

:: The checks below need the local Juejin terminal, .emgm3 projects, and ops\live_accounts.py; not in the public snapshot
python ops\preflight.py
python desk\audit_all.py
python desk\_runtests.py
```

On the deployment machine, `desk/audit_all.py` passes 62/62 and `desk/_runtests.py` passes 40/40. The public snapshot is sanitised: broker tokens are replaced with `REDACTED_EMGM_TOKEN`; the Miaoxiang MCP key is read only from `EM_API_KEY`; account and project UUIDs use placeholders (`0000000N-0000-4000-8000-00000000000N`); user directories use `C:\Users\user`. Accounts, project directories, and private data are not included, so regression tests must be configured in a deployed environment.

## Literature and documents

- [docs/OPERATIONS.md](docs/OPERATIONS.md): architecture, trading-day flow, scheduled tasks, gates, and troubleshooting.
- [docs/CHANGELOG.md](docs/CHANGELOG.md): release-by-release record from v18 to v23.2.1 plus theory versions.
- [docs/README.md](docs/README.md): index of all research and notes.
- [docs/18仓库整理与经验沉淀_20261224.md](docs/18仓库整理与经验沉淀_20261224.md): repository cleanup and operating lessons, separate governance of the two strategies, look-ahead audit, sync risks, and update checklist.
- [docs/19理论_v2.9执行边界与策略治理_20261224.md](docs/19理论_v2.9执行边界与策略治理_20261224.md): theory v2.9 propositions 26–27, three governance rules, and mapping to the two strategies.
- [docs/20理论_v3.0风险预算与v38宽基ETF_20261224.md](docs/20理论_v3.0风险预算与v38宽基ETF_20261224.md): theory v3.0 propositions 28–30, v38 broad ETF evidence, budget audit, and mapping to the two strategies.
- [docs/21理论_v3.1注意力溢价与T+1执行边界_20261224.md](docs/21理论_v3.1注意力溢价与T+1执行边界_20261224.md): theory v3.1 proposition 31, v39 limit-up relay evidence, external literature, macro context, and mapping to the two strategies.
- [docs/14v22.9学习层证据分级与强平补窗_20261223.md](docs/14v22.9学习层证据分级与强平补窗_20261223.md): recent 02 decay and gate tests, t-tiered learning layer, and risk catch-up window.
- [docs/17v23.2.1黄金闸口径修正与整理_20261224.md](docs/17v23.2.1黄金闸口径修正与整理_20261224.md): one-day lagged gold gate, research reruns, and documentation alignment.
- [docs/16v23.2入场确认与权重窗口对齐_20261223.md](docs/16v23.2入场确认与权重窗口对齐_20261223.md): 01 entry confirmation ENTRY_UP=4, 60-day sizing window, and 85% single-name cap.
- [docs/15v23.1卫星池对齐验证集_20261223.md](docs/15v23.1卫星池对齐验证集_20261223.md): 01 live 14-ETF pool versus the 10-ETF validated pool, rerun evidence, and v23.1 cutover.
- [docs/13v22.8收盘强平与01多资产切换_20261223.md](docs/13v22.8收盘强平与01多资产切换_20261223.md): FAK slice flatten, carried-position cleanup, and 01 switch to core–satellite.
- [docs/12v22.7收盘强平与休眠恢复_20261222.md](docs/12v22.7收盘强平与休眠恢复_20261222.md): 12-22 overnight incident, close flatten, sleep catch-up, and wake task.
- [docs/11v22.6执行限价锚AB_20261222.md](docs/11v22.6执行限价锚AB_20261222.md): limit-anchor experiments, evidence, and rollback conditions.
- [docs/10v22.4退出码真实性与测试总闸收口_20261222.md](docs/10v22.4退出码真实性与测试总闸收口_20261222.md): exit-code guard and test-gate fixes.
- [docs/02转债_v1.6生产口径复算与退出几何_20261220.md](docs/02转债_v1.6生产口径复算与退出几何_20261220.md): eight-year production-basis replication and exit geometry.
- [docs/掘金01_S4证伪与账户迁移_20261219.md](docs/掘金01_S4证伪与账户迁移_20261219.md): old 01 falsification and migration.

## Risk and licence

- Research code for simulated accounts only; not investment advice or a return promise.
- All return figures come from historical backtests or limited paper ledgers; the eight-year daily panel and 99-day minute sample are B-level exploratory evidence; the 01 ETF backtest excludes implementation shortfall and tracking error.
- Strategies depend on microstructure assumptions and market regimes; execution wedge, fees, liquidity, and one-sided markets remain risks.
- The two accounts run different strategies but share the A-share market; extreme one-sided moves can still draw both down together.
- Code is MIT licensed; documents and data are CC BY 4.0. See [LICENSE.md](LICENSE.md).