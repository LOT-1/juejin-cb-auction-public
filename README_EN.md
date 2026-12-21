# Juejin Convertible-Bond Auction · Dual Paper-Trading Desk

**A two-account paper-trading system on Eastmoney's Juejin quant terminal, built around one surviving early-session edge — the convertible-bond opening-auction gap — and a long record of the ones that did not survive.**

[中文](README.md) · [Operations manual (Chinese)](docs/OPERATIONS.md) · [Changelog](docs/CHANGELOG.md) · [Theory repo: Anchor-Spread Theory](https://github.com/LOT-1/liquidity-role-anchor-theory)

Every order goes to a simulated account. Nothing in this repository touches real money. It is a research and reproduction archive, not investment advice and not a return promise.

---

## At a glance (2026-12-21)

| Account | Book | Current engine | Version / TAG | State file |
|---|---|---|---|---|
| 02 · `***ST` | Convertible bonds No. 1 · ¥1M simulated | v21.7 CB auction (Engine A main + Engine B dip grid) | code v21.7 / TAG `***ST-v20.8` | `logs/cb2_v14_state.json` |
| 01 · `**ST` | Convertible bonds No. 2 · ¥1M simulated (v22.2 migration) | Independent clone of the same source; separate ledger, log and heartbeat; v22.6 execution A/B: limit = min(prev close, open×1.002) | code v21.7 / TAG `**ST-v21.5` | `logs/cb2b_v14_state.json` |

> **v22.2 migration:** the old 01 A-share offence book (v79.5, main engine S4) was re-tested on the production basis over 8,642,798 panel rows (2019–2026): n=2,478, net mean −0.6038%/trade, win rate 28.3%, day-clustered t=−12.78, negative in every year from 2019 to 2026; four paper trades averaged −0.7273%. Old 01 therefore stops opening positions and is switched to a second CB auction account at 10:10 / 13:20 on 2026-12-21 after liquidation. Until then it only liquidates under the old manifest.

**Strategy family**

- **Engine A (main, shared selection/sizing/exit by 01 / 02):** after the 09:25 auction print lands, select gap-down convertible bonds from the real `open`, be flat by 10:30; 02 keeps limit = previous close, while 01 uses limit = `min(prev close, open×1.002)` as a v22.6 execution A/B.
- **Engine B (dip grid, parallel):** 09:35–14:40, only buys when price falls below previous close −6.5%, skips bonds that opened ≤ −0.4%; 20% per trade, max 3 trades, 10-minute hold.
- **Engine C (market making, retired):** `MM_ON = False` since v20.7. 197 live paper rounds lost ¥233.81 in total (−5.39bp/round); 96 parameter sets on 3-second order books all had negative per-round expectation. Code kept for reference.

---

## Core boundary: price-path return ≠ account return

- Clean 99-day minute sample (2026-07-15 → 12-08; 97 valid days, 4,603 candidate bond-days, 476 top-5 trades), entered at the first-minute bar open, exited at 10:30, 10bp cost: daily net path return **+0.5520%** (t=3.74, Sharpe 5.96, max drawdown −3.61%, daily win rate 64.6%), **+0.6263%** per trade.
- In the 2026-12-17 live paper session, however, four gap-down orders filled at prices averaging **0.581% above the open** (range 0.201%–0.798%); two gap-up orders filled below the open. The 0.6263% path mean is close to being consumed by the execution wedge before any other cost.
- 107-day minute bridge: 10:30 gross 0.6816% vs close 0.1816%, window term +0.5001pp (95% CI [0.1327, 0.8633]). **76.7%** of open-to-10:30 gross return is earned before 09:31; entering five minutes late yields only 0.0869%/day (t=0.73).
- Implication: the limit cap selects **which orders participate and therefore which sample fills**, not the final fill price; cancelling unfilled orders at 09:30:30, exiting at 10:30 and reconciling actual fills are part of the strategy, not implementation details. From v22.6, 01 runs a `min(prev close, open×1.002)` A/B while 02 stays on previous close as the control.

The theory behind this boundary — executable-return identity, anchor-spread decomposition, break-even fill threshold, liquidity-role information-timing constraint, inventory compensation and state-dependent depth elasticity — is in [Anchor-Spread Theory](https://github.com/LOT-1/liquidity-role-anchor-theory): a 70-page long paper (Propositions 1–23) and a standalone 24-page submission article (6 propositions, 42 references).

---

## Engine A: one trade end to end

**Selection (after the real 09:25 auction print lands)**

- Universe: 20-day average turnover ≥ ¥20M; previous close ¥90–250; previous-day return ≥ −5%; previous-day range ≤ 20%.
- Gap: `gap = open / prev_close − 1` in **[−6.0%, −0.2%]**.
- Base score: `f = 0.4·z(−gap) + 0.4·z(5-day momentum) + 0.2·z(20-day turnover)`.
- v21.5 risk neutralisation: ridge regression (λ=0.01) of `f` on `X = [log(vol20%) and its square, mom5 average rank, top-3 within-pool PCA loadings]`, take residual `r`; final score `e = 0.70·z(f) + 0.30·z(r)`, top 5; bonds missing `vol20` fall back to the base score.
- Sizing: equal weight `w = min(90% / n, 45%)` (18% each for 5 names, 22.5% each for 4, single-name cap 45%).
- Order: sent as soon as the auction print lands; 02 **limit = previous close**, 01 (v22.6 A/B) **limit = `floor(min(prev close, open×1.002))`**.

**A day in account 02 (v21.7)**

| Time | Event |
|---|---|
| 09:03 | runner starts; 09:08 `cb_preheat` preheats and validates the CB daily cache |
| 09:15 / 09:20 | Miaoxiang pre-open regime → `preflight` (cache version gate and preheat record) |
| 09:22 | auction process starts; loads learning-layer parameters; merges overnight inventory |
| 09:24:56 | baseline quote snapshot |
| 09:25:01 → | poll until ≥60% of symbols show a fresh `open` vs baseline (auction print), then select and order from `open` |
| 09:26:40 | if still not landed: Plan B (deadline 09:31:30); 09:30:30 cancel unfilled orders |
| 10:30 | sell the whole Engine A basket (sell orders retry after 90s if unfilled) |
| 09:35–14:40 | Engine B dip grid runs in parallel |
| 14:55 | main loop exits and releases the single-instance lock |
| 14:56 | risk check writes `risk=True/risk_at` (before the 15:05 report) |
| 15:05–15:30 | report → attribution → module stats → execution quality (15:12) → dashboard → CB cache → per-account evolution |

> Historical root cause: before v20.7 the gap was computed from the 09:24:52 order book. At that moment every quote still sits at yesterday's close, so the gap could never pass the gate and Engine A produced zero candidates for three consecutive sessions. The fix was to wait for the real auction print and compute from `open`.

**v21.6 execution safety and ledger reconciliation (no signal, threshold or sizing change)**

- No new grid entries after 14:40; skip stale quotes older than 30 seconds; prevent multiple modules from competing on the same bond.
- Carry overnight grid/market-making inventory and pending-sell marks across days and backfill missed ledger entries; risk check moved from 14:45 to 14:56 to avoid the main-loop lock.
- `auction_check` and `runner_guard` inspect both 01 / 02 CB accounts dynamically from `ops/live_accounts.py`.
- Static audit 52/52, full regression 35/35, v22.4 exit-code tests 11/11, v22.3 ops tests 14/14 (as of 2026-12-22).

**v21.7 auction-print freshness filter (after close 2026-12-21; bug fix, no signal/threshold/sizing change)**

- **Defect:** the 09:25 poll only checked that enough symbols showed a changed `open` versus 09:24:56, then passed every `uni` quote into `_plan`. On 12-21, 3 of 5 selected bonds still carried the previous session's `open`; one actually opened about 1.2% higher, was treated as a gap-down from the stale open, and its limit of 178.472 missed the true open of 180.66. The threshold proved "enough prints landed", not "every quote refreshed".
- **Fix:** record the set `_changed` of symbols whose `open` truly changed and restrict normal-path selection to it; Plan B records the live-price gap set `_planb_ok` and filters likewise; logs report kept/dropped counts.
- **Daemon resilience:** when the auth service is temporarily unavailable (status 1025), runner no longer consumes the day's three `restart_count` attempts; it retries with a 15/30/60/120/300 s backoff, cleared at 13:00 with the normal counters.
- **Shadow-test collector:** `desk/shadow_v16_collect.py` runs daily at 15:40 under the unchanged v1.6 preregistration, fetches 1-minute bars for all 243 candidates and recomputes V0/V1/V2/V3. 12-21 is recorded invalid because of the v21.6 defect, extending the window by one day; stopping requires 40 valid days and at least 600 candidate-bond days (see `research/v30/AMENDMENT_01_20261221.md`). The first formal run succeeded on 12-21 15:40 (243/243 fetched). The analyzer `desk/shadow_v16_analyze.py` implements the preregistered §3 primary endpoint and returns `status=incomplete` without peeking until the sample is ready. Neither changes production.
- **After-close review:** fixed the HTML `%` escaping bug in `desk/health.py`; hardened `ops/runner.py` with safe logging and a main-loop self-heal guard; recorded the old 01 worker observation and the 13:00 silent daemon loss; 01 starts the CB No. 2 clone from the next trading day.
- Audit detail: [docs/08v21.7定盘新鲜度与影子采集_20261221.md](docs/08v21.7定盘新鲜度与影子采集_20261221.md).

**v22.3 operational self-healing, clone heartbeat closure and truthful dashboard (pre-open 2026-12-22; no signal/threshold/sizing change)**

- `ops/runner.py` hot-reloads `live_accounts.py` every 20 s (mtime/size); it rebuilds `TASKS` and `LIVE_BY_NAME` in place and keeps each running worker's startup task snapshot for exit accounting, so later account switches no longer require a manual runner restart.
- `preflight.py` and `desk/audit_all.py` now verify the clone fast-heartbeat path (`fast_beat_02b.txt` for 01, `fast_beat_02.txt` for 02) and the hot-reload hooks.
- `desk/health.py` replaces the stale 01 `FROZEN` constants with the 17 v21.5 production parameters and checks both live `main.py` files read-only via AST; the dashboard shows frozen-parameter and heartbeat status and fixes a duplicate `class` attribute.
- `desk/execution_quality_report.py` is scheduled daily at 15:12 as `exec_quality`, automatically scanning `cb_auction_audit.jsonl` plus `cb_auction_audit_*.jsonl` (including clone audit `cb_auction_audit_b.jsonl`).
- Static audit 50/50, full regression 38/38, `desk/test_v223_ops.py` 14/14. Strategy code, account list and production state are unchanged. Detail: [docs/09v22.3运维自愈与看板真实性升级_20261222.md](docs/09v22.3运维自愈与看板真实性升级_20261222.md).

**v22.4 exit-code truthfulness and test-gate closure (pre-open 2026-12-22; no signal/threshold/sizing change)**

- **Root cause:** `gm.api` registers an `atexit` handler `exit_handler()` that calls `os._exit(0)`, rewriting every explicit `sys.exit(n)` and uncaught-exception exit code to zero. `preflight.py` printed "4 failures" yet returned 0, and `worker.py` error code 1001 never reached the runner.
- **Guard:** new `ops/gm_atexit_guard.py`. It lets the SDK register its own handler first, wraps `sys.exit` and `sys.excepthook` to record the real code, then registers its own `atexit` callback afterwards (LIFO runs first) to flush stdout/stderr and call `os._exit(real_code)`. Wired into `preflight.py`, `cb_preheat.py`, `cutover_01_to_cb2.py`, `worker.py`, `runner.py` and `account_link.py`.
- **Measured:** guard unit checks return 7 / 1 / 0 for `sys.exit(7)` / uncaught exception / normal exit; off-hours `preflight.py` returns 4 matching its 4 FAIL rows; `account_link.py` with no terminal returns 1.
- **Test gate:** `desk/_runtests.py` now fails on `Traceback (most recent call last)` or a non-zero child exit code. This exposed four historical scripts that had been false-passing (three manual drills for retired v4/v6 accounts and one 12-09 unit test against an old main.py); they were moved to `desk/archive/` with an explanation. Active regression files go from 38 to 35, with new `desk/test_v224_exitcode.py` 11/11. Every remaining test now returns rc=0 without Traceback.
- **Verification:** static audit 52/52 (two new checks), full regression 35/35; strategy code, account manifest and production state unchanged. Detail: [docs/10v22.4退出码真实性与测试总闸收口_20261222.md](docs/10v22.4退出码真实性与测试总闸收口_20261222.md).

**v22.6 execution-limit A/B (pre-open 2026-12-22; only 01 limit changes, 02 untouched)**

- **Problem:** the simulator does not match 09:25 auction orders; they fill in continuous trading from 09:30. The exchange's ask sets the fill price, but the limit cap determines which orders get filled. A previous-close limit on gap-down bonds is far above the open and admits an overly wide participation set.
- **Evidence:** in 5 days of 3-second ticks (60 bonds, 32 candidate bond-days), the first 09:30 ask sits a median **+0.299%** above the open. A limit at `open` fills only when price dips, so filled names earn −0.338% open→10:30 versus +0.386% for unfilled names (selection gap −0.724pp). A limit at `open+0.2%` fills 62.5% and makes the two groups nearly identical (+0.112% vs +0.119%, gap −0.008pp). At `open+0.4%` the selection gap turns negative again (−0.416pp). On the 97-day minute proxy (RRST top5, 2bp cost), `open+0.2%` beats the previous-close anchor by **+0.210%/day (paired t=5.65; positive on 78.4% of days)**.
- **Deployment:** 01 uses `floor(min(prev close, open×1.002))`; 02 keeps `floor(prev close)` as a same-source control; selection, sizing, exits and the 09:30:30 cancel time are unchanged. Full code, tests, script and evidence: [docs/11v22.6执行限价锚AB_20261222.md](docs/11v22.6执行限价锚AB_20261222.md), `desk/limit_anchor_ab_20261222.py`, `research/v24/limit_anchor_ab_20261222.json`.
- **Evaluation and rollback:** compare 01/02 paired fills after at least 20 trading days or 60 fills; roll 01 back if its fill rate stays below 40% for 5 consecutive days or it trails 02 by more than 0.30%/day over 10 consecutive days. Short-sample Grade-B exploratory evidence; not a return promise.

---

## Evidence

**1) Clean 99-day minute sample (v21.5, 10bp cost included)**

| Metric | Value |
|---|---:|
| Sample | 2026-07-15 → 12-08 · 97 valid days · 4,603 candidate bond-days · 476 top-5 trades |
| Daily net path return | **+0.5520%** (v20.8 base score: +0.5129%) |
| Daily t-stat | 3.74 (v20.8: 3.37) |
| Daily win rate / max drawdown | 64.6% / −3.61% |
| Sharpe / compounded return | 5.96 / +70.67% |
| Per-trade net return / win rate | +0.6263% / 59.5% |

These are in-sample **price-path** results; they assume fills near the auction open, not account results and not a forecast.

**2) Eight-year production-basis daily recomputation (v30; 2019-01-02 → 2026-12-18; 558 bonds, 423,983 bond-days, 1,932 trading days; 10bp cost, close-anchored proxy)**

| Portfolio | Gross/day | Net path/day | t | Sharpe | Max DD | Positive years |
|---|---:|---:|---:|---:|---:|---:|
| Base composite top 5 | 0.2618% | 0.1618% | 6.15 | 1.39 | −48.92% | 6/8 |
| Pure deep-gap top 5 | 0.3059% | 0.2059% | 7.44 | 1.84 | −48.05% | 8/8 |
| Candidate-band equal weight | 0.2089% | — | — | — | — | — |

- Full-sample depth rank IC 0.0288 (t=2.89); 2,000 random-selection placebos average 0.2135% (sd 0.0161%, p=0.001).
- Production-basis fix: v29 filtered ¥90–250 using the open; v30 uses `pre_close`, matching production `_universe`.
- Returns are right-skewed: the top 10% of the 476 trades contribute 53.1% of positive P&L; the bottom 5% account for 39.1% of negative P&L.

**3) Weights and exit geometry (same 99-day sample)**

- Weights × RRST: 0.60/0.30/0.10 without RRST 0.5256%, with production RRST 0.4733%; production 0.40/0.40/0.20 0.5520%; 0.50/0.30/0.20 0.5535% (paired t=0.04, not significant, shadow candidate only).
- Exit timing: fixed 10:30 is best (0.5520%, drawdown −3.61%); 09:31 0.3938% (Sharpe 9.96, drawdown −2.09%); 0.75% take-profit 0.2838% (Sharpe 12.12, drawdown −1.21%); trailing stops all negative.
- First-minute weak-exit rule (sell if first minute < −0.5%): 0.5543% (t=4.16), drawdown −2.02%, but paired difference +0.0022pp, t=0.04 — shadow rule only.

**4) State dependence and stress (theory v2.1, 1,808 eight-year trading days)**

- Per 1 SD rise in the stress index: pure deep-gap excess over candidate band +0.2086pp (t=3.73), base +0.2163pp (t=3.42), rank IC +0.0402 (t=2.66), candidate-band mean −0.0779pp (t=−1.46).
- Q4–Q0 stress quintile: pure deep-gap +0.2922pp (t=3.47), base +0.1991pp (t=2.19), candidate band −0.0988pp (t=−1.12); annual high-minus-low positive in 6/8 years for pure depth.
- Interpretation: stress raises the **slope** (depth-group premium relative to the candidate band), not necessarily the **level** of the candidate band.

**5) Fundamental revision vs liquidity discount: level–slope separation (theory v2.2, eight-year daily proxy)**

- Proposition 24 (Grade-C linear-projection identity): \(\beta_A^{\mathrm{raw}}=\beta_A+\beta_u\mathrm{Cov}(A,u)/\mathrm{Var}(A)\); when \(\beta_u>0\) and \(\mathrm{Cov}(A,u)<0\), omitting \(u\) biases the \(A\) coefficient downward, so the coefficient rises after controlling for \(u\).
- Controlling for the underlying stock's opening-gap proxy \(u\), the \(A\) coefficient rises from 0.1309 (t=2.08) to 0.2996 (t=4.86), paired difference +0.1687 (t=5.12, same sign in 7/7 years); within the candidate band, corr(A,u) = −0.3928. The original H25 strong form ("coefficient falls") is rejected and replaced by H25a (level effect) and H25b (conditional slope and relative selection).
- Across \(u\) quintiles: Q0–Q4 gross-return difference is −0.2779pp (t=−6.62), while the excess-over-band difference is only +0.0237pp (t=1.57). Fundamental revision mainly shifts the level; the liquidity discount drives the cross-sectional slope. All results are close-anchored Grade-B exploratory evidence.

**6) Full-sample replication and survivorship correction (theory v2.3, 985 CBs × 900 stocks)**

- The v33 558-bond panel missed 427 bonds delisted during 2019–2025 and had only 9 valid regression days in 2019. v34 adds them: 985 CBs, 900 stocks, 746,436 bond-days, 87,406 Fama–MacBeth bond-days and 1,696 trading days (87 valid days in 2019).
- Raw \(A\) coefficient is 0.0418 (t=0.98); after controlling for the stock opening-gap proxy \(u\) it rises to 0.2068 (t=4.80), paired difference +0.1649 (t=9.21, same sign in 8/8 years); \(u\) coefficient +0.1517 (t=11.50), corr(A,u)=−0.3856.
- Q0–Q4 gross-return difference −0.2931pp (t=−6.04, negative in 8/8 years); excess-over-band differences: Q0–Q4 +0.0434 (t=1.73), Q0–Q2 −0.0379 (t=−1.66), Q2–Q4 +0.0813 (t=4.20), an inverted-U pattern. H25a is strengthened; H25b's "all groups equal" is rejected and narrowed to "low-u excess not lower than high-u, but non-monotonic across groups". All Grade-B exploratory evidence.

**7) Disagreement anchor and boundary of the conditional slope (theory v2.4, same 985-bond full sample)**

- Rewrites the stock opening gap \(u\) as stock–bond anchor disagreement \(D=g_S-g_C=A+u\) and absolute disagreement \(B=|D|\); \((A,u)\leftrightarrow(A,D)\) is explicitly a coordinate change, not a new numbered proposition, and motivates boundary hypotheses H30a/H30b/H30c.
- Controlling for \(A\), the \(B\) coefficient is −0.1552 (NW t=−8.18, \(R^2=0.1394\)), −0.1451 (t=−7.28) with controls, and −0.2628 (t=−3.05) when \(A,u,B\) and characteristics enter jointly (\(R^2\) rises from 0.3717 to 0.4024).
- Across \(B\) quintiles, Q4 top-5 gross return is −0.0073%, candidate band −0.0299%, excess 0.0226% (t=1.09); Q4–Q0 gross difference −0.2941pp (t=−6.97, negative in 8/8 years), excess difference −0.0472pp (t=−2.03, negative in 6/8 years). Within-group \(A\) slopes Q0–Q4 are 0.0557, 0.2304, 0.4460, 0.3685, −0.0308: significant in Q2/Q3 and zero in Q4.
- Verdict: H30a is supported at Grade B; H30b is an exploratory boundary chosen after observing the groups and needs independent replication; H30c is partially supported (top-3/5/10 Q4 excess 0.0077%/0.0226%/0.0181%, narrower but not strictly zero). All close-anchored Grade-B exploratory evidence; H25 is not replaced and production is unchanged.

---

## What has been falsified (do not retry without new evidence)

**Signals**

- CB own time-series momentum (48 combinations, |t| ≤ 1.23); cross-sectional momentum/reversal (40 combinations, 37 significantly negative).
- Order-book imbalance as direction (0.049bp vs 4.43bp cost); stock-bond minute linkage (non-overlapping t=1.1–1.5).
- Informed/uninformed sell-flow separation (5 cases, t<1.6); liquidity tiers (mid-liquidity t=2.4, net −3.82bp).
- One-sided market making (constant −5 to −6bp, independent of spread); high-open >0.3% bonds (10:00 mean −29.4bp, t=−11.8).
- Unconditional limit-up chasing (−1.33%, t=−23); old 01 S4 (−0.6038%/trade, negative every year).

**Execution**

- 09:30:05 market-order fallback (+12.1bp worse); 09:30 limit fallback (adverse selection).
- Limit raised to 1.002 (only adds zero-expectation shallow-gap fills); threshold tightened from −0.4% to −2.5% (monotonically worse).
- Pool expanded to 20/30 names (worse); overbooking/cash truncation (mechanism does not exist: orders freeze cash).
- Order time 09:24:52 → 09:24:58 (no difference); exit time 09:31 → 14:57 (12-step scan, non-monotonic).
- Holding past 10:30 (no more return, larger drawdown); rank-tilted sizing (Spearman ρ=−0.04, noise amplification); entry threshold −0.7% (worse under the true equal-weight formula).

**Overlays**

- Stop-loss ladder: every level lowers the daily mean; sell-leg timeout, wider spread, queue priority: none rescues market making.
- Engine B grid's claimed +62bp does not reproduce: best cell +10.8bp (t=0.57), roughly zero before cost.
- Five-minute delayed entry (v31): 0.0869%/day, paired difference −0.4651pp (t=−5.24).

---

## Repository map

> The public snapshot contains 1,018 files, about 22.4 MB; raw market data, logs, backups and `__pycache__` are excluded.

| Path | Contents |
|---|---|
| `strategy/` | Main strategy files: `02_cb_v20.8_main.py` (02 live v21.6), `01_cb2_second_v21.5_main.py` (01 CB No. 2 v21.6), `01_stock_v79.5_main.py` (old 01, falsified, kept for record) |
| `ops/` | Runner, worker, `live_accounts.py`, preflight, live feed, evolution, account and cache tools |
| `desk/` | Research, backtests, diagnostics, regression tests, dashboards and outputs; `validate_public_repo.py` is the public-repo quality gate |
| `research/` | Intermediate results and v22 anchor-spread / factor / S4 falsification JSON |
| `docs/` | Research reports, [OPERATIONS.md](docs/OPERATIONS.md), [CHANGELOG.md](docs/CHANGELOG.md), theory-stage archive |
| `analysis/` | v19.x auction backtests `bt1`–`bt16` |
| `design/` | v16 → v18.7 design notes and HTML review dashboards |
| `strategies/` | Event studies, ETF rotation, limit-up and dragon-tiger research scripts |
| `cb/` | CB ledger engine, intraday scheduler, research grid |
| `paper/` | Paper-account ledger, mirror and reconciliation |
| `tools/` | `auction_snap.py`, `accept_02.py`, Miaoxiang MCP client, standalone preflight |
| `data/` | Derived CSV for auction-error / gap studies |

---

## Run and reproduce

Environment: Windows + Python 3.9, `pandas`, `pyarrow`, `requests`; account-facing parts require the Eastmoney Juejin quant terminal (`emgm3`).

```bat
:: Pre-open check: exit code = number of FAILs, 0 means all green
python ops\preflight.py

:: Static audit + regression tests (fill in your own account/project paths first)
python desk\audit_all.py
python desk\_runtests.py

:: Public-repo quality gate: layout, links, syntax, JSON and suspected sensitive residue
python desk\validate_public_repo.py
```

**Public sanitisation**

- Terminal token is replaced by `REDACTED_EMGM_TOKEN`; the Miaoxiang MCP key is read only from the `EM_API_KEY` environment variable and never stored.
- Account and project UUIDs are replaced by stable placeholder UUIDs (`0000000N-0000-4000-8000-00000000000N`) with cross-references preserved.
- Local user paths use `C:\Users\user` and research data paths use `C:\Users\user\quant_data\...`; adjust the path constants at the top of each script before running elsewhere.
- No real account numbers, phone numbers, emails, ID numbers, brokerage seats, shareholder codes, API keys or session identifiers are included.
- `desk/validate_public_repo.py` scans for the residues above, non-placeholder UUIDs, relative Markdown links, Python syntax and JSON validity; run it before shipping a public snapshot.

---

## Documents

- [README.md](README.md): Chinese main README.
- [docs/OPERATIONS.md](docs/OPERATIONS.md): daily timetable, preflight gates, troubleshooting, sanitisation notes.
- [docs/CHANGELOG.md](docs/CHANGELOG.md): version-by-version record from v18 to v22.2 / theory v2.4.
- [docs/02转债_v1.6生产口径复算与退出几何_20261220.md](docs/02转债_v1.6生产口径复算与退出几何_20261220.md): eight-year production-basis recomputation and exit geometry.
- [docs/掘金01_S4证伪与账户迁移_20261219.md](docs/掘金01_S4证伪与账户迁移_20261219.md): old 01 falsification and migration.
- [docs/03理论_v2.1状态依赖与v31v32实证_20261220.md](docs/03理论_v2.1状态依赖与v31v32实证_20261220.md): theory v2.1 and v31/v32 evidence.
- [docs/05理论_v2.2基本面修正与折价分割_20261220.md](docs/05理论_v2.2基本面修正与折价分割_20261220.md): theory v2.2, Proposition 24, H25a/H25b and the v33 eight-year daily-proxy test.
- [docs/06理论_v2.3全样本复核与生存者偏差校正_20261220.md](docs/06理论_v2.3全样本复核与生存者偏差校正_20261220.md): theory v2.3, v34 985-bond full-sample replication and the narrowed H25b.
- [docs/07理论_v2.4分歧锚与条件斜率边界_20261221.md](docs/07理论_v2.4分歧锚与条件斜率边界_20261221.md): theory v2.4, absolute stock–bond disagreement H30 test and the conditional-slope boundary.

---

## Risk and disclaimer

- This is **paper-trading** code for research and validation. It is not investment advice.
- All returns come from historical backtests or paper ledgers with limited samples; both the eight-year daily panel and the 99-day minute sample are Grade-B exploratory evidence. No Grade-A pre-registered confirmatory evidence exists.
- The strategy depends on a microstructure assumption: a limit order at previous close fills near the auction open once continuous trading starts. Four fills on the first paper session support it, but one day proves little; the 0.581% average adverse wedge across four gap-down orders warns that execution cost can consume most of the path return.
- Fees are existential. At the old 1‰ one-way commission the edge is gone; the system assumes the negotiated 0.1‰ one-way rate.
- Both accounts run the same engine, which adds independent fill samples but does not remove strategy homogeneity or one-directional market risk.