# Juejin Convertible-Bond Auction: Dual Paper-Trading System

A two-account convertible-bond intraday paper-trading system running on Eastmoney's Juejin quant terminal (`emgm3`). Each account starts with CNY 1 million and runs the same v21.7 engine. All orders go to a simulated account; nothing here connects to live trading. The repository contains strategy code, backtests, execution research, regression tests, audit records, and documented failures for review and replication.

[中文](README.md) · [Operations manual (Chinese)](docs/OPERATIONS.md) · [Document index (Chinese)](docs/README.md) · [Changelog (Chinese)](docs/CHANGELOG.md) · [Theory repository](https://github.com/LOT-1/liquidity-role-anchor-theory)

## Current setup

| Account | Role | Engine / tag | Limit rule | State file |
|---|---|---|---|---|
| 02 · `***ST` | Convertible bonds No. 1, control | v21.7 (exec v22.7) / TAG `***ST-v20.8` | `floor(previous close)` | `logs/cb2_v14_state.json` |
| 01 · `**ST` | Convertible bonds No. 2, migrated in v22.2 | v21.7 (exec v22.7) / TAG `**ST-v21.5` | `floor(min(previous close, open × 1.002))`, v22.6 execution A/B | `logs/cb2b_v14_state.json` |

Both accounts share security selection, position sizing, and exit logic. Account state, ledgers, logs, heartbeats, and learning parameters are isolated.

Account 01 previously ran an A-share offense strategy (v79.5, Engine S4). Re-tested on the production basis over 8,642,798 panel rows from 2019 to 2026, it produced n=2,478, a mean net return of −0.6038% per trade, a 28.3% win rate, day-clustered t=−12.78, and negative results in every year; four paper trades averaged −0.7273%. The old strategy stopped opening positions in v22.2 and was switched to a second convertible-bond auction account after liquidation on 2026-12-21.

## Strategy

### Engine A: opening-auction gap (main)

After the 09:25 auction print, select gap-down convertible bonds using the actual `open`, enter equal-weight, and close all positions by 10:30. Account 02 uses the previous close as its limit; account 01 uses `floor(min(previous close, open × 1.002))` as the v22.6 execution A/B group.

- Universe: 20-day average turnover at least CNY 20 million; previous close 90–250; previous-day return at least −5%; previous-day range at most 20%.
- Gap: `gap = open / prev_close - 1` in [−6.0%, −0.2%].
- Base score: `f = 0.4·z(-gap) + 0.4·z(5-day momentum) + 0.2·z(20-day turnover)`.
- v21.5 risk neutralisation: regress `f` on `log(vol20%)` and its square, average momentum rank, and the bond's loadings on the first three within-pool PCA factors using ridge regression (λ=0.01), then take residual `r`; final score `e = 0.70·z(f) + 0.30·z(r)`, top five. Bonds without `vol20` fall back to the base score.
- Position size: equal weight `w = min(90% / n, 45%)`; five names at 18% each, four at 22.5% each, single-name cap 45%.

### Engine B: dip grid

Runs from 09:35 to 14:40. Buys when price falls below previous close by 6.5%, skipping bonds that opened at or below −0.4%. Position size 20%, up to three trades, 10-minute holding period.

### Engine C: market making (retired)

`MM_ON = False` since v20.7. A total of 197 paper rounds lost CNY 233.81 (−5.39bp per round), and 96 parameter sets tested on 3-second order books all had negative per-round expectation. Code is retained for audit.

### Trading day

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

## Execution controls

- **Auction-print freshness (v21.7):** the 09:25 poll records the set of symbols whose `open` changed in the current round (`_changed`), and only those symbols enter selection. Plan B uses the same restriction with live prices. The earlier code only checked the share of changed symbols; on 12-21 three selected bonds still carried the prior session's `open`, and one misclassified gap-up bond failed to fill.
- **Execution safety (v21.6):** Engine B stops opening positions after 14:40; quotes older than 30 seconds are skipped; only one module may order a given bond; carried inventory and pending-sell flags survive across days, with missing ledger entries reconciled.
- **Close flatten and sleep recovery (v22.7):** on 2026-12-22 the host was put to sleep twice by an external `Application API` call, so the 10:30 exit never ran and the 14:56 `risk` task only wrote flags. Both accounts carried five convertible bonds overnight. `risk` now calls `_force_flatten` (cancel open orders, adopt orphan positions, sell at bid minus 0.3%, record `risk_remaining`); cross-day positions get `exit_now=True`, `carry_over` skips the auction and sells at 09:30; `runner` adds `catchup_due` and 1001 retries in the original mode; a weekday wake task was registered. See [the v22.7 note (Chinese)](docs/12v22.7收盘强平与休眠恢复_20261222.md).
- **Exit codes (v22.4):** the Juejin SDK's `atexit` handler calls `os._exit(0)` and overwrites real exit codes. `ops/gm_atexit_guard.py` records and restores the real code; `desk/_runtests.py` checks both `Traceback` output and non-zero exit codes.
- **Limit-anchor A/B (v22.6):** the simulator does not match 09:25 auction orders; they fill in continuous trading from 09:30. The exchange ask sets the fill price, while the limit cap determines which orders participate. In five days of 3-second ticks (60 bonds, 32 candidate bond-days), the first ask at 09:30 is a median +0.299% above the open. With a limit at the open, filled names return −0.338% from open to 10:30 versus +0.386% for unfilled names, a selection gap of −0.724pp. At `open + 0.2%`, the groups return +0.112% and +0.119% (gap −0.008pp); at `open + 0.4%`, the gap returns to −0.416pp. On the 97-day minute proxy, `open + 0.2%` beats the previous-close anchor by +0.210% per day in a paired comparison (t=5.65; positive on 78.4% of days). Account 01 runs the new limit; account 02 remains the previous-close control. The evaluation window is 20 trading days or 60 fills; rollback conditions are in [the v22.6 note (Chinese)](docs/11v22.6执行限价锚AB_20261222.md).

## Results

### 99-day minute sample

2026-07-15 to 2026-12-08; 97 valid trading days, 4,603 candidate bond-days, 476 top-five trades. Entered at the first-minute bar open, exited at 10:30, 10bp round-trip cost.

| Metric | v21.5 | v20.8 base score |
|---|---:|---:|
| Mean daily net path return | 0.5520% | 0.5129% |
| Daily t-statistic | 3.74 | 3.37 |
| Daily win rate / max drawdown | 64.6% / −3.61% | — |
| Sharpe / compounded return | 5.96 / +70.67% | — |
| Mean net return per trade / win rate | +0.6263% / 59.5% | — |

These are price-path results conditional on filling near the opening price, not account returns.

### Eight-year daily panel, production basis

2019-01-02 to 2026-12-18; 558 convertible bonds, 423,983 bond-days, 1,932 trading days; previous close 90–250 filter, close-to-close proxy, 10bp cost.

| Portfolio | Gross/day | Net/day | t | Sharpe | Max drawdown | Positive net years |
|---|---:|---:|---:|---:|---:|---:|
| Base score top 5 | 0.2618% | 0.1618% | 6.15 | 1.39 | −48.92% | 6/8 |
| Deepest-gap top 5 | 0.3059% | 0.2059% | 7.44 | 1.84 | −48.05% | 8/8 |

Depth rank IC is 0.0288 (t=2.89); 2,000 random-selection placebos average 0.2135% (p=0.001). Returns are right-skewed: in the 476-trade sample, the top 10% of trades account for 53.1% of positive returns.

### Execution and holding window

- In the 107-day minute bridge, open-to-10:30 gross return is 0.6816% versus 0.1816% open-to-close; the window term is +0.5001pp (95% CI [0.1327, 0.8633]). 76.7% of the open-to-10:30 gross return occurs before 09:31.
- On 2026-12-17, four gap-down paper fills averaged 0.581% above the open (range 0.201%–0.798%); two gap-up fills were below the open. Open-price path returns therefore overstate account returns.
- Exit geometry on the same 99-day sample: 10:30 has the highest mean (0.5520%); 09:31 gives 0.3938% (Sharpe 9.96); a 0.75% take-profit gives 0.2838% (Sharpe 12.12); trailing stops are all negative. Selling after a weak first minute gives 0.5543%, but the paired difference is insignificant (t=0.04), so it remains a shadow rule.

All results are Grade-B exploratory evidence; no Grade-A pre-registered confirmation exists. Full theory and cross-market evidence are in the [Liquidity-Role and Anchor-Spread Theory repository](https://github.com/LOT-1/liquidity-role-anchor-theory).

## Falsified directions

The following directions failed under the available data and cost assumptions and should not be retried without new evidence.

- Signals: own-bond time-series momentum (48 variants, |t|≤1.23); cross-sectional momentum and reversal (40 variants, 37 significantly negative); order-book imbalance (0.049bp versus 4.43bp cost); minute-level stock-bond linkage (non-overlapping t=1.1–1.5); informed versus uninformed selling (t<1.6); one-sided market making (−5 to −6bp); bonds opening above +0.3% (mean −29.4bp at 10:00, t=−11.8); unconditional limit-up chasing (−1.33%, t=−23); old account-01 S4 (−0.6038% per trade, negative every year).
- Execution: 09:30:05 market-order fallback (+12.1bp worse); 09:30 limit fallback (adverse selection); tightening the gap threshold from −0.4% to −2.5% (monotonically worse); expanding the pool to 20/30 names (worse); overdraft and cash truncation (cash is frozen at order submission); moving order submission from 09:24:52 to 09:24:58 (no effect); exit-time scan from 09:31 to 14:57 (non-monotone); holding past 10:30 (no extra return, larger drawdown); rank-tilted sizing (Spearman ρ=−0.04).
- Overlays: stop-loss ladders reduce mean daily return at every step; Engine B's claimed +62bp does not replicate (best cell +10.8bp, t=0.57); a five-minute delayed entry yields 0.0869%/day, paired difference −0.4651pp (t=−5.24).

Details and raw results are under `docs/`, `research/`, and the theory repository.

## Repository layout

| Path | Contents |
|---|---|
| `strategy/` | Live strategy files `02_cb_v20.8_main.py` and `01_cb2_second_v21.5_main.py`, plus archived old account-01 `01_stock_v79.5_main.py` |
| `ops/` | Runtime control, account manifest, preflight, cache warm-up, market data, and learning loop; `ops/archive/` holds old probes and backups |
| `desk/` | Backtests, research, execution quality, dashboards, and regression tests; `desk/archive/` holds retired tests, patch scripts, and report snapshots |
| `research/` | Result JSON: v22 anchor-spread and S4 falsification, v24 limit-anchor A/B |
| `docs/` | Operations manual, changelog, and research notes; index in [docs/README.md](docs/README.md) |
| `analysis/` | v19.x auction backtests `bt1`–`bt16` |
| `design/` | v16 to v18.7 design notes and early reports |
| `strategies/` | Event studies, ETF rotation, limit-up and dragon-tiger research |
| `cb/` | Convertible-bond ledger engine, intraday scheduler, and research grids |
| `paper/` | Paper-account ledger, mirror, and reconciliation |
| `tools/` | Auction snapshots, acceptance checks, Miaoxiang MCP client, and standalone preflight |
| `data/` | Derived auction-error and gap CSVs |

## Reproducing

Environment: Windows, Python 3.9, `pandas`, `pyarrow`, `requests`. Account-connected functions require the Eastmoney Juejin terminal.

```bat
:: Public-repository checks: structure, links, syntax, JSON, and sensitive data; runnable in this snapshot
python desk\validate_public_repo.py

:: The checks below require the Juejin terminal, .emgm3 project directories, and a configured ops\live_accounts.py
python ops\preflight.py
python desk\audit_all.py
python desk\_runtests.py
```

On the deployment machine, `desk/audit_all.py` passes 56/56 and `desk/_runtests.py` passes 36/36. The public snapshot is sanitised: broker tokens are replaced with `REDACTED_EMGM_TOKEN`; the Miaoxiang MCP key is read only from `EM_API_KEY`; account and project UUIDs use placeholders (`0000000N-0000-4000-8000-00000000000N`); user directories use `C:\Users\user`. Accounts, project directories, and private data are not included, so regression tests must be configured in a deployed environment.

## Documentation

- [docs/OPERATIONS.md](docs/OPERATIONS.md): system layout, daily schedule, scheduled tasks, gates, and troubleshooting.
- [docs/CHANGELOG.md](docs/CHANGELOG.md): version-by-version record from v18 to v22.7 and theory releases.
- [docs/README.md](docs/README.md): index of all research notes and reports.
- [docs/12v22.7收盘强平与休眠恢复_20261222.md](docs/12v22.7收盘强平与休眠恢复_20261222.md): the 12-22 overnight incident, close flatten, sleep catch-up, and wake task.
- [docs/11v22.6执行限价锚AB_20261222.md](docs/11v22.6执行限价锚AB_20261222.md): v22.6 limit-anchor design, evidence, and rollback conditions.
- [docs/10v22.4退出码真实性与测试总闸收口_20261222.md](docs/10v22.4退出码真实性与测试总闸收口_20261222.md): exit-code guard and test-gate fixes.
- [docs/02转债_v1.6生产口径复算与退出几何_20261220.md](docs/02转债_v1.6生产口径复算与退出几何_20261220.md): eight-year production-basis recomputation and exit geometry.
- [docs/掘金01_S4证伪与账户迁移_20261219.md](docs/掘金01_S4证伪与账户迁移_20261219.md): old account-01 falsification and migration.

## Risk and licence

- Research and paper-trading code only; not investment advice and not a return promise.
- All return figures come from historical backtests or limited paper samples. The eight-year daily panel and 99-day minute sample are Grade-B exploratory evidence.
- The strategy depends on a microstructure assumption; execution wedges can consume most of the path return. Fee, liquidity, and one-sided market risks remain.
- Both accounts run the same engine; they add independent fills, not independent strategies.
- Code is licensed under MIT; documents and data under CC BY 4.0. See [LICENSE.md](LICENSE.md).