# Juejin Dual Paper-Trading System: Convertible-Bond Auction + Multi-Asset Core–Satellite

A backtest curve belongs to the past; account equity records only what traded. Keeping the two apart is where every design choice in this system begins.

This repository documents a two-account paper-trading system running on Eastmoney's Juejin quant terminal (`emgm3`). Each account starts with CNY 1 million but runs its own strategy: account 01 trades a multi-asset core–satellite portfolio (runtime v23.2 / TAG `**ST-v23.2`, research basis v23.2.1), while account 02 runs a convertible-bond opening-auction and T+0 grid engine (v21.7 engine, execution and learning layer v22.9). All orders go to simulated accounts; nothing here touches live trading. The repository holds strategy code, backtests, execution research, regression tests, audit records, and the directions that failed.

[Chinese](README.md) · [Operations manual (Chinese)](docs/OPERATIONS.md) · [Document index (Chinese)](docs/README.md) · [Changelog (Chinese)](docs/CHANGELOG.md) · [Theory repository](https://github.com/LOT-1/liquidity-role-anchor-theory)

## At a glance

| Account | Strategy role | Engine / tag | Execution | State file |
|---|---|---|---|---|
| 01 · `**ST` | Multi-asset core–satellite (independent) | v23.2 / TAG `**ST-v23.2` | Rebalance 09:35, 13:05; risk check 14:45 | `logs/etf01_state.json` |
| 02 · `***ST` | Convertible-bond auction + T+0 grid | v21.7 engine (exec v22.9) / TAG `***ST-v20.8` | Limit `floor(previous close)`; FAK slice flatten | `logs/cb2_v14_state.json` |

The two accounts are isolated in strategy logic, state files, ledgers, logs, heartbeats, and learning parameters. They do not share a universe, sizing rule, or exit logic.

Account 01 previously ran an A-share offense strategy (v79.5, Engine S4). Re-tested on the production basis over 8,642,798 panel rows from 2019 to 2026, it produced n=2,478, a mean net return of −0.6038% per trade, a 28.3% win rate, day-clustered t=−12.78, and negative results in every year; four paper trades averaged −0.7273%. In v22.2 it was temporarily merged into account 02's convertible-bond clone from 12-19 to 12-23. On 12-23 it returned to an independent multi-asset core–satellite strategy under the rule that the two accounts must run different strategies without asset-class restrictions; the old S4 is not restored.

## What this system believes

- **Real timestamps.** The opening auction prints at 09:25. Buying at that price after seeing it is hindsight. Every fill in a backtest must map to a quote that existed at the time.
- **Real fills.** Queue position at a limit-up board, size at the best bid, and FAK slicing all change what reaches the account. A return measured along a price path is an upper bound, not equity.
- **Keep the failures.** Rejected hypotheses and losing records stay in the repository. Knowing which road is closed spares the next run from paying tuition twice.
- **Separate governance.** Each strategy has its own clock, ledger, and learning layer. Profit in one account cannot excuse a broken rule in the other.

## Boundaries of time and knowledge

Many design choices here begin with a few plain questions: how do we know what a visible price means, how should we act under uncertainty, and how do we admit that we may be wrong? Hume showed that causal judgement rests on habit rather than logical necessity; Popper asked that a theory expose itself to refutation. That is why loss records and falsified directions stay in the repository. Keynes separated measurable risk from genuine uncertainty, and Hayek stressed that knowledge is dispersed across countless hands. Both strategies therefore put execution time ahead of net asset value: a signal counts only when it can become a fill.

Simone Weil treated attention as openness to reality, while Kahneman showed that attention has a limited capacity. A limit-up label competes for eyes after the close; buyers at the next open pay for organised attention. Soros's reflexivity and Shiller's narrative economics explain how prices feed back into fundamentals and flows, so a "good board" story is more than an after-the-fact label. Grossman and Stiglitz exposed the paradox of efficient markets; Kyle and Amihud bring the question back to fills and price impact. Limit prices, queue position and order slicing change returns directly and cannot be treated as mere execution detail.

Mandelbrot's fat tails and Taleb's fragility warn us: the larger the sample, the harder we must ask whether signals are independent; the prettier the return, the harder we must ask whether the account can survive until it is realised. Confucius taught that knowing what one does not know is knowledge; Wang Yangming joined knowing and acting; Aristotle placed practical wisdom in particular situations; Epictetus divided the world into what is up to us and what is not. The clocks, evidence thresholds, capacity limits and exit rules are engineering expressions of these old questions. Full discussion: [Intellectual Coordinates](https://github.com/LOT-1/liquidity-role-anchor-theory/blob/main/docs/思想坐标_价格时间与不确定性_20261224.md).

## Two strategies, two clocks

Account 01 harvests risk premia and trend over weeks to months; its enemies are allocation drift and tail drawdowns. Account 02 harvests liquidity and attention at the opening instant; its enemies are execution wedges and crowding. The first survives on risk budgeting, the second on execution discipline.

### 01: Multi-asset core–satellite v23.2 (research basis v23.2.1)

- **Core 20%:** dividend low-volatility ETF 512890 at 12%, 10-year treasury ETF 511260 at 5%, gold ETF 518880 at 3%. When gold closes below its 60-day moving average, its 3% sleeve moves to the treasury ETF. The core is not timed or stopped out; it is the portfolio floor.
- **Satellite 80%:** a 10-ETF validated pool of broad-index, sector, and cross-border funds (510500, 159915, 588000, 512880, 512480, 515030, 513050, 159920, 512690, 512010). Score = `0.4 × 20-day momentum percentile + 0.6 × 60-day momentum percentile`; require price above the 60-day MA, positive 60-day momentum and a positive latest 20-day return; hold top two; pairwise correlation cap 0.80; 85% single-name satellite cap; inverse-volatility weights over the latest 60 trading days; portfolio annualised volatility budget 30%; single-name capacity 50% of average daily turnover.
- **Risk controls:** CSI 300 below its 52-week MA compresses satellite exposure continuously; a 10% drawdown from the 60-day high triggers a hard zero; satellite holdings stop out below the 40-day MA; a 20-day gain above 25% realises half; risk check at 14:45, recheck at 13:05.
- **Asset classes:** the code applies no hard prefix filter for ETFs or stocks. The core covers dividend, treasury, and gold, while the satellite pool covers broad-index, sector, and cross-border equity ETFs. Any stock or ETF added to `UNIVERSE` follows the same momentum, correlation, and risk rules. It is fully independent of account 02's convertible-bond intraday engine.
- **Execution:** slices capped at 15% of NAV, 10 seconds apart; post-trade read-back with 1.5% tolerance; one widened-buffer repair pass if breached.

Evidence: `research_v52.json`, profile `01-cw0.20` on the 10-ETF pool, 1,919 trading days from 2019-01 to 2026-12: CAGR 25.34%, max drawdown −10.51%, Sharpe 1.63 (one-way cost 0.12%, corrected 2026-12-24 for the one-day lagged gold gate; historical backtest, not a forward guarantee). On the same basis the 14-ETF v23.0 pool delivered 23.24% / −13.33% / 1.47; v23.1 returns to the validated pool, dropping 510300 (benchmark), 510880 (same exposure as the core dividend leg), 513100 (cross-timezone QDII), and 512100 (weakest follow-through). See `research_v61.json`. v23.2 restores the missing entry confirmation (`ENTRY_UP=4`) and 60-day sizing window (the old code used all 320 days) and adds `WEIGHT_CAP=0.85`; under the corrected basis `research_v64.json` shows entry_up=0 at 24.20% / −12.16% / 1.53 versus entry_up=4 at 25.34% / −10.51% / 1.63. All 2023+ slices are time subsamples of the same full sample, not independent out-of-sample tests.

The 2026-12-24 research-basis correction also lags the dividend risk gate by one day, books gate-switch costs on the day they occur, and locks the sample to `RESEARCH_END` (`2026-12-18`). Live account 01 has `risk_ma=0`, so the main baseline is unaffected by the risk gate; research groups with `risk_ma=200` are rerun under the corrected basis. The evidence report in `research_v52_evidence.json` (schema `juejin-backtest-evidence-v1`) records input and code fingerprints, reproduces the baseline, and runs truncation and post-cutoff price-perturbation probes at three Friday cutoffs; baseline error is 0. The execution-timing audit in `research_v65.json` uses the same signals under signal-day close, next-day open, and next-day close fills: full-sample CAGR is 25.34% / 23.41% / 21.72%, and 2023+ is 18.78% / 15.97% / 13.18%. 25.34% is a close-to-close research ceiling; live account 01 rebalances at 09:35 and is closer to the next-open convention, so the execution gap must be checked against realised fills. See [docs/29回测证据报告与执行时点审计_20261224.md](docs/29回测证据报告与执行时点审计_20261224.md).

External-strategy research (2026-12-24): the ten most-liked TradingView strategies were first reconstructed and ported to A-share ETFs (`v66`, 2021-09-29 to 2026-12-18; all seven simplified rules lagged equal-weight buy-and-hold), then decomposed into components and overlaid on account 01's satellite-leg weight path (`v67`, 2019-04-12 to 2026-12-18, 1,866 days, next-open fills, 0.12% one-way). The satellite baseline earned 22.47% CAGR / −15.49% MDD / 1.45 Calmar; the PMax corridor earned 22.93% / −13.27% / 1.73, and all 16 parameter variants improved full-sample satellite Calmar. Yet the 20-day block bootstrap on the account gave a 90% CAGR-delta interval of [−0.72%, +1.35%] with `P(>0)=0.73`, so PMax remains only a B-level candidate for pre-registration; SuperTrend, HMA55, GoldenCross and ATR trailing stops were rejected, and production is unchanged. See [docs/30](docs/30TradingView点赞前十策略研究与ETF移植检验_20261224.md) and [docs/31](docs/31TradingView部件吸收与01卫星腿增量检验_20261224.md).

Institutional capability stack (2026-12-27): four tools cover portfolio risk, execution capacity, strategy decay and research governance, with a public ETF-snapshot review in `desk/research_v68_institutional.json`. On 1,468 days from 2020-11-17 to 2026-12-04, the equal-weight 10-ETF demonstration earned 22.65% annualised volatility, −47.40% max drawdown, −1.62% CAGR and 0.041 Sharpe; risk parity earned 21.87% / −45.82% / −1.93% / 0.020. Average pairwise correlation was 0.542, implying about 1.70 independent risk bets after correlation; a 15% volatility target maps to 69.1% gross exposure and 30.9% cash. Account 01's public snapshot over 1,909 days shows −4.99% current drawdown, −10.51% max drawdown, 0.199 rolling 120-day Sharpe, 0.527 correlation to the CSI 300 ETF, and no warning. The snapshot ends on 2026-12-04, before the 2026-12-18 research lock. The research gate passes a genuine signal family, fails a missing `n_trials` field, and fails a pure-noise family; capacity is marked `not_run` because the public snapshot lacks tick-level fills, and the deployment-machine demo on the old v9 daily proxy is methodological only. See [docs/33](docs/33机构级最小能力栈_组合风险执行容量与研究治理_20261227.md).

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

#### One trading day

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

## Evidence: the numbers and their limits

### 01 Multi-asset core–satellite (historical backtest)

2019-01 to 2026-12, 1,919 trading days, one-way cost 0.12%.

| Profile | CAGR | Max drawdown | Sharpe |
|---|---:|---:|---:|
| 01-cw0.10 | 27.1% | −12.1% | 1.58 |
| 01-cw0.15 | 26.2% | −11.3% | 1.60 |
| 01-cw0.20 (live) | 25.3% | −10.5% | 1.63 |
| 01-cw0.25 | 24.5% | −9.7% | 1.65 |
| 01-cw0.30 | 23.6% | −9.4% | 1.67 |
| Control: v23.0 14-ETF pool, cw0.20 | 23.2% | −13.3% | 1.47 |

These are historical backtests and exclude future live impact and tracking error. The table uses the 10-ETF validated pool; reruns are recorded in `research_v52.json` and `research_v61.json`. On 2026-12-24 the gold 60-day gate was lagged by one day to remove same-close look-ahead; live parameters and TAG are unchanged.

### 02 Convertible bonds: 99-day minute sample

2026-07-15 to 2026-12-08, 97 valid trading days, 4,603 candidate bond-days, 476 top-five trades. Fills at the first minute-bar open, exit at 10:30, two-way cost 10bp.

| Metric | v21.5 | v20.8 base composite |
|---|---:|---:|
| Mean daily path net return | 0.5520% | 0.5129% |
| Daily t | 3.74 | 3.37 |
| Daily win rate / max drawdown | 64.6% / −3.61% | — |
| Sharpe / cumulative return | 5.96 / +70.67% | — |
| Mean trade net return / win rate | +0.6263% / 59.5% | — |

This is a price-path result that assumes fills near the open; it is not account performance.

### 02 Convertible bonds: eight-year daily production basis

2019-01-02 to 2026-12-18, 558 bonds, 423,983 bond-days, 1,932 trading days; previous close 90–250 filter, close proxy, 10bp cost.

| Portfolio | Gross/day | Net/day | t | Sharpe | Max drawdown | Positive years |
|---|---:|---:|---:|---:|---:|---:|
| Base composite top five | 0.2618% | 0.1618% | 6.15 | 1.39 | −48.92% | 6/8 |
| Pure deep-gap top five | 0.3059% | 0.2059% | 7.44 | 1.84 | −48.05% | 8/8 |

Depth rank IC is 0.0288 (t=2.89); the mean of 2,000 random-selection placebos is 0.2135% (p=0.001). Returns are right-skewed: among 476 trades, the top 10% contributed 53.1% of positive returns.

### Execution and windows

- In the 107-day minute bridge, open-to-10:30 gross return is 0.6816%, open-to-close is 0.1816%, and the window term is +0.5001 percentage points (95% CI [0.1327, 0.8633]). Of the open-to-10:30 gross return, 76.7% is earned before 09:31.
- On 2026-12-17, four gap-down paper fills averaged 0.581% above the open (range 0.201%–0.798%); two gap-up fills printed below the open. Path returns measured from the open cannot be read as account returns.
- Exit geometry on the same 99-day sample: 10:30 has the best mean (0.5520%); 09:31 gives 0.3938% (Sharpe 9.96); a 0.75% take-profit gives 0.2838% (Sharpe 12.12); trailing stops are all negative. A weak-first-minute exit averages 0.5543%, indistinguishable from baseline (paired t=0.04), so it remains a shadow rule.

### 02 Paper ledger and learning layer (as of 2026-12-23)

- Sixteen valid trades (excluding 17 legacy market-making `orphan` trades): win rate 37.5%, profit factor 0.287, mean −0.703%, t=−1.67. Five auction trades on 12-23 summed to −12.73%; account NAV reached 979,314.99.
- The 2026 open-to-close daily proxy (225 days) averages +0.137% (t=1.00), with −0.208% over the last 15 days. None of the `mom5_prev`, `med_gap`, or `breadth` gates turned positive over the last 15 days, so no post-hoc gate has been written into production.
- Under v22.9 the learning layer tightens by t statistic: from 12-24, `risk_scalar=0.70`, `max_pos=4`, `max_w=0.126`, `mode=defensive`; the four-name equal-weight exposure cap falls from 79.2% to 63.0%. The learning layer only tightens during decay and restores risk under the original rule once rolling expectancy turns positive.

Evidence is B-level exploratory work, with no A-level preregistered confirmation yet. Full derivations and cross-market evidence live in [Liquidity Roles and Anchor Spreads](https://github.com/LOT-1/liquidity-role-anchor-theory). Theory v3.1.1's limit-up relay experiment covers 63,175 signals from 2022 to 2026: paper return +2.01%, T+1 executable −0.49% (fillable sample −0.69%). That version adds attention rent, institutional asymmetry, limits to arbitrage, and five rebuttals, and shows that the closing premium sits mostly in an overnight gap that cannot be traded. It is not a case for more short-term exposure. v3.2 tests whether low-position first boards, breakout boards, high turnover, volume expansion, and emotional peaks improve execution: across 55,578 fillable signals, first-board daily executable return averages −0.64%, a 60-day high averages −1.17%, and every turnover and volume-expansion bucket is negative. The fixed-threshold corner earns +0.32% daily (t=0.75); under rolling thresholds the event mean stays positive in all five years while the daily mean is negative in four (−0.09%, t=−0.37). The event-minus-day wedge is about +0.96pp, showing how event-weighted backtests manufacture positive returns when signal counts correlate with same-day returns. v3.3 classifies the signal-day OHLC into one-word boards, open-limit boards that break, and intraday seals. One-word boards show +6.16% paper and +0.66% executable returns across all signals (42.1% fillable), but −2.32% executable and −2.28% daily (t=−8.62) in the fillable sample; first-board one-word seals average −2.42% daily and are negative in all five years. The unfillable group averages +2.84%, and the fill-condition selection identity shows that the fillable group sits 2.989pp below the full sample, equal to the covariance between fillability and return divided by the fill rate. The positive full-sample mean comes from high-gap signals that cannot be bought at the open. v3.4 turns to continuous seal strength within intraday seals, combining low depth, open-to-close run, and amplitude into a 0–1 index. Across 55,544 intraday-sealed signals, fill rates for Q1 to Q5 are 95.48%, 93.93%, 94.34%, 93.00%, and 82.64%, and fillable daily returns are −0.63%, −0.74%, −0.42%, −0.72%, and −1.11%. Q5 minus Q1 is −0.477pp (t=−2.95); the first-board gap is −0.432pp (t=−2.54); Q5 is negative in all five years. With six state controls, strength predicts fill probability with a coefficient of −0.1047 (t=−14.89) but T+1 returns with −0.317% (t=−1.48). Strength is a strong predictor of fillability and a weak marginal predictor of returns. v3.5 widens the lens from one tactic to a comparative map: nine schools by source of advantage, a net-edge identity separating gross edge, fill probability and costs, and v43, which tests thirteen mechanical tactics on the same 5,210 A-shares over 1,200 trading days. First-board limit-up chasing returns −0.639% on day one (t=−8.93, negative in all five years), 20-day breakout −1.049% over five days (t=−8.58), and 20-day momentum top 5% −0.920% (t=−6.63). Low-volatility and low-turnover top 20% return +0.308% and +0.331% over five days, with excess returns of +0.153% and +0.177% (t=3.19, 4.08), yet both 10-day block bootstrap intervals cross zero and both turn negative in 2026; eight of thirteen tactics have negative main-horizon means. Evidence is B-level and does not justify raising risk budgets. v3.6 takes the defensive family down to definitions and costs. In v43 the low-volatility score `pstd20` is 0.887 correlated with price level; switching to return volatility `vol20` cuts the daily excess to +0.044% (t=0.85) and the weekly excess to +0.047% (t=0.38), both gone after 10bp one-way costs. The 20-day average turnover score `turn20` earns +0.199% daily (t=4.29) and +0.196% weekly (t=1.82), with 8.40% turnover per 5 days, a 116.5bp break-even one-way cost, and an estimated capacity of RMB 1.79 / 14.15 / 28.10bn at 5% ADV (weakest holding / 25th percentile / median). With turnover, amount, price, beta, momentum and extreme-return controls, `low_vol` has a coefficient of -0.167% (t=-1.01) and `low_turn20` +0.902% (t=6.50) in the Fama-MacBeth cross-section. Long-only low-turnover excess is concentrated in the smallest-amount quintile (+0.362% per 5 days), versus only +0.040% in the largest. Evidence is B-level and does not justify raising risk budgets. v3.7 tests pre-limit-up path and pullback tolerance across 1,200 trading days and 63,175 complete signals from 2022 to 2026. In the first-board fillable sample, mean MAE5 is −7.54% for underwater long candles, −6.62% for above-water short candles, −6.50% for above-water long candles, −7.22% for one-word boards, and −10.79% for open-limit boards that break; executable five-day net returns after 10bp total cost are −1.41%, −0.98%, −0.95%, −3.68%, and −4.39%. After pre-state controls, the above-water short coefficient is +0.32pp (t=1.50), turning to −0.04pp (t=−0.06) with sealing-day liquidity controls; broken-open-limit boards stay at −1.49pp (t=−3.87). First-board one-word fill rate is 52.02%: the full sample averages −3.23% MAE5, the fillable group −7.22% and the unfillable group +1.09%, with executable net return −3.68%. After two consecutive high-volume down days, post-event drift is +0.07% (clustered t=0.57); prior-low stop-loss yields −3.66% versus −3.68% with no stop. Evidence is B-level and does not justify raising risk budgets.

## Execution and governance: version by version

Turning a backtest into an account requires engineering that can correct itself. The changes below look small; each determines whether a point on the curve becomes a fill.

| Version | Change | Why it matters |
|---|---|---|
| v21.6 | Engine B stops opening after 14:40; quotes older than 30 seconds are skipped; only one module may order a given bond; carried inventory and pending-sell flags survive across days; missing entries are reconciled | Execution safety and ledger integrity come first |
| v21.7 | The 09:25 poll records `_changed`, the set of symbols whose `open` actually moved; only those enter selection. Plan B uses the same rule with live prices | Removes look-ahead from stale auction prints |
| v22.2 | Account 01 was temporarily merged into account 02's convertible-bond clone, then split back under the independent-strategy rule | Two accounts need separate governance; see `docs/13v22.8收盘强平与01多资产切换_20261223.md` |
| v22.4 | `ops/gm_atexit_guard.py` records and restores the real exit code; `_runtests.py` checks both `Traceback` and non-zero exit codes | The Juejin SDK's `atexit` handler overwrites exit codes with `os._exit(0)` |
| v22.6 | Five-day 3-second tick limit-anchor A/B: the first ask sits a median +0.299% above the open; with a limit at the open, filled names return −0.338% by 10:30 versus +0.386% for unfilled names; at `open+0.2%` the selection gap narrows to −0.008pp | The limit price itself screens names. Account 01 has left the convertible-bond engine; account 02 keeps the previous-close limit |
| v22.7 | `risk` calls `_force_flatten` when positions remain; carry-over marks `exit_now=True`; `carry_over` skips the auction and sells from 09:30; `runner` adds `catchup_due` and 1001 original-mode backoff retries | Overnight leftovers and sleep recovery stop relying on luck |
| v22.8 | `_sell(..., aggressive=True)` uses `OrderType_Limit_FAK`, slices by top-bid volume `cap = max(10, (min(bid_v, 500)//10)*10)`, prices at bid × 0.997, and retries every second; cancellation, orphan adoption, looping, and the 150-second timeout remain | Whole-size sells above top-bid size can sit unfilled forever in the simulator |
| v22.9 | Low-volatility upscaling in `evolution.py` requires sufficient trades, positive rolling expectancy, and profit factor ≥ 1; a rolling-return t statistic scales risk by 0.70 when expectancy is negative and t ≤ −1.5, otherwise 0.80; `risk` gets a 15-minute catch-up window capped at 14:59 | Risk should tighten on evidence, not widen during decay |
| v23.1 | Live satellite pool returns from 14 to the 10-ETF validated pool; `health.py` adds a frozen `UNIVERSE` check; `research_v52.json` is rerun on 10 names | Live and validated universes must match; redundant beta and cross-timezone QDII are removed |
| v23.2 | Adds `ENTRY_UP=4`, `VOL_WIN=60`, and `WEIGHT_CAP=0.85` to match `strategy_v51` / `backtest_v10.run2`; the `health.py` frozen check grows from 10 to 13 items | A score condition must also be an entry filter, and the sizing window must match the backtest |
| v23.2.1 | The gold 60-day gate is lagged by one day to remove same-close look-ahead; research scripts are rerun and documents aligned | Correct basis matters more than a prettier headline return |
| Research basis 12-24 | The dividend risk gate is lagged one day, gate-switch costs are booked on the switch day, the sample is locked to `2026-12-18`, and the evidence report and execution-timing audit are added | A backtest must survive truncation, perturbation, and next-open fills |

On the deployment machine, `desk/audit_all.py` passes 62/62 and `desk/_runtests.py` passes 43/43. The public snapshot is sanitised: broker tokens are replaced with `REDACTED_EMGM_TOKEN`; the Miaoxiang MCP key is read only from `EM_API_KEY`; account and project UUIDs use placeholders (`0000000N-0000-4000-8000-00000000000N`); user directories use `C:\Users\user`. Accounts, project directories, and private data are not included, so regression tests must be configured in a deployed environment.

## What has been falsified

The directions below failed under the current data and cost basis. Without new evidence, there is no reason to try them again.

- **Signals:** own time-series momentum (48 sets, |t| ≤ 1.23); cross-sectional momentum and reversal (40 sets, 37 significantly negative); order-book imbalance (0.049bp against 4.43bp cost); minute-level stock–bond linkage (non-overlapping t=1.1–1.5); informed versus uninformed sell separation (t<1.6); one-way market making (a steady −5 to −6bp); bonds gapping above 0.3% (10:00 average −29.4bp, t=−11.8); unconstrained limit-up chasing (−1.33%, t=−23); old account 01 S4 (−0.6038% per trade, negative every year).
- **Execution:** 09:30:05 market fallback (+12.1bp worse); 09:30 limit fallback (adverse selection); threshold tightened from −0.4% to −2.5% (monotonically worse); universe widened to 20/30 names (worse); over-ordering and cash truncation (orders freeze cash immediately); order time shifted from 09:24:52 to 09:24:58 (no difference); exit sweep from 09:31 to 14:57 (non-monotonic); holding past 10:30 (no extra return, larger drawdown); rank-tilted sizing (Spearman ρ=−0.04).
- **Overlays:** stepwise stop-loss ladders lower mean daily return; Engine B's claimed +62bp does not replicate (best cell +10.8bp, t=0.57); a five-minute delayed entry averages 0.0869%, a paired difference of −0.4651pp (t=−5.24).

Raw results and details live in `docs/`, `research/`, and the theory repository.

## Repository map

| Path | Contents |
|---|---|
| `strategy/` | Live strategies: `01_etf_core_sat_v23.2_main.py`, `02_cb_v20.8_main.py`; `01_cb2_second_v21.5_main.py` (retired clone) and `01_stock_v79.5_main.py` (old 01 archive) |
| `ops/` | Runtime runner, account registry, preflight, cache warm-up, market data, and learning layer; `ops/archive/` holds old probes and backups |
| `desk/` | Backtests, research, execution quality, dashboards, and regression tests; guide in [desk/README.md](desk/README.md); `desk/archive/` holds old tests and report snapshots |
| `research/` | Result JSON: v22 anchor spread and S4 falsification, v24 limit-anchor A/B |
| `docs/` | Operations manual, changelog, and topical research notes; index in [docs/README.md](docs/README.md) |
| `analysis/` | v19.x auction backtests `bt1`–`bt16` |
| `design/` | v16 to v18.7 design notes and early reports |
| `strategies/` | Event studies, ETF rotation, limit-up and Dragon-Tiger list research |
| `cb/` | Convertible-bond ledger engine, intraday scheduler, and research grid |
| `paper/` | Paper-account ledger, mirror, and reconciliation |
| `tools/` | Market snapshots, acceptance checks, Miaoxiang MCP client, and standalone health checks |
| `data/` | Derived CSV files for auction-error and gap research |

## Running and reproducing

Environment: Windows, Python 3.9, `pandas`, `pyarrow`, `requests`. Account-facing features require the Eastmoney Juejin quant terminal.

```bat
:: Public-repository checks: structure, docs index, links, syntax, JSON, sensitive data, and research guards; runnable in this snapshot
python desk\validate_public_repo.py

:: The checks below need the local Juejin terminal, .emgm3 projects, and ops\live_accounts.py; not in the public snapshot
python ops\preflight.py
python desk\audit_all.py
python desk\_runtests.py
```

## Key documents

| Topic | Document |
|---|---|
| Evidence and execution audit | [docs/29回测证据报告与执行时点审计_20261224.md](docs/29回测证据报告与执行时点审计_20261224.md): risk-gate lag, daily cost booking, input/code fingerprints, look-ahead probes, close versus next-open execution |
| External strategy intake | [docs/30](docs/30TradingView点赞前十策略研究与ETF移植检验_20261224.md), [docs/31](docs/31TradingView部件吸收与01卫星腿增量检验_20261224.md): TradingView top-10 rule reconstruction, ETF port test, component overlay test on the 01 satellite leg, and intake protocol |
| Repository cleanup and lessons | [docs/18仓库整理与经验沉淀_20261224.md](docs/18仓库整理与经验沉淀_20261224.md): separate governance, look-ahead audit, sync risks, and update checklist |
| Theory mapping v2.9 | [docs/19理论_v2.9执行边界与策略治理_20261224.md](docs/19理论_v2.9执行边界与策略治理_20261224.md): propositions 26–27, three governance rules, and both strategies |
| Theory mapping v3.0 | [docs/20理论_v3.0风险预算与v38宽基ETF_20261224.md](docs/20理论_v3.0风险预算与v38宽基ETF_20261224.md): propositions 28–30, v38 broad-ETF evidence, and budget audit |
| Theory mapping v3.1 | [docs/21理论_v3.1注意力溢价与T+1执行边界_20261224.md](docs/21理论_v3.1注意力溢价与T+1执行边界_20261224.md): proposition 31, v39 limit-up relay, and external literature |
| Theory mapping v3.1.1 | [docs/22理论_v3.1.1可见的价格与可取的收益_20261224.md](docs/22理论_v3.1.1可见的价格与可取的收益_20261224.md): attention rent, institutional asymmetry, and implications for accounts 01 and 02 |
| Theory mapping v3.6 | [docs/27理论_v3.6净优势的边界_20261224.md](docs/27理论_v3.6净优势的边界_20261224.md): sources, costs, and capacity of low-risk premia, v44 evidence, and H54–H58 |
| Theory mapping v3.7 | [docs/32理论_v3.7涨停前路径与回踩容忍_20261225.md](docs/32理论_v3.7涨停前路径与回踩容忍_20261225.md): pre-limit-up paths, pullback tolerance, fill selection, v45 evidence, and H59–H66 |
| Institutional stack v68 | [docs/33机构级最小能力栈_组合风险执行容量与研究治理_20261227.md](docs/33机构级最小能力栈_组合风险执行容量与研究治理_20261227.md): portfolio risk, execution capacity, research governance, decay monitoring, and public-snapshot review |
| Theory mapping v3.5 | [docs/26理论_v3.5流派理论与战法_20261224.md](docs/26理论_v3.5流派理论与战法_20261224.md): nine schools, tactic anatomy, v43 thirteen-tactic comparison, and H51–H56 |
| Theory mapping v3.4 | [docs/25理论_v3.4封板的强度与v42证据_20261224.md](docs/25理论_v3.4封板的强度与v42证据_20261224.md): continuous seal strength index, v42 fill-probability gradient, and H47–H50 |
| Theory mapping v3.3 | [docs/24理论_v3.3封板的形状与成交选择_20261224.md](docs/24理论_v3.3封板的形状与成交选择_20261224.md): Proposition 34 fill-condition selection identity, v41 seal types, and H44–H46 |
| Theory mapping v3.2 | [docs/23理论_v3.2情绪的地形与v40状态证据_20261224.md](docs/23理论_v3.2情绪的地形与v40状态证据_20261224.md): gap-chain identity, event-day wedge, and v40 state dimensions |
| Operations and log | [docs/OPERATIONS.md](docs/OPERATIONS.md), [docs/CHANGELOG.md](docs/CHANGELOG.md), [docs/README.md](docs/README.md) |
| Account 01 basis | [docs/17v23.2.1黄金闸口径修正与整理_20261224.md](docs/17v23.2.1黄金闸口径修正与整理_20261224.md), [docs/16v23.2入场确认与权重窗口对齐_20261223.md](docs/16v23.2入场确认与权重窗口对齐_20261223.md), [docs/15v23.1卫星池对齐验证集_20261223.md](docs/15v23.1卫星池对齐验证集_20261223.md) |
| Account 02 execution | [docs/14v22.9学习层证据分级与强平补窗_20261223.md](docs/14v22.9学习层证据分级与强平补窗_20261223.md), [docs/13v22.8收盘强平与01多资产切换_20261223.md](docs/13v22.8收盘强平与01多资产切换_20261223.md), [docs/12v22.7收盘强平与休眠恢复_20261222.md](docs/12v22.7收盘强平与休眠恢复_20261222.md), [docs/11v22.6执行限价锚AB_20261222.md](docs/11v22.6执行限价锚AB_20261222.md), [docs/10v22.4退出码真实性与测试总闸收口_20261222.md](docs/10v22.4退出码真实性与测试总闸收口_20261222.md) |
| Reruns and falsification | [docs/02转债_v1.6生产口径复算与退出几何_20261220.md](docs/02转债_v1.6生产口径复算与退出几何_20261220.md), [docs/掘金01_S4证伪与账户迁移_20261219.md](docs/掘金01_S4证伪与账户迁移_20261219.md) |

## Risk and licence

- Research code for simulated accounts only; nothing here is investment advice or a return promise.
- All performance figures come from historical backtests or a small paper-trading ledger. The eight-year daily panel and the 99-day minute sample are B-level exploratory evidence; the account 01 ETF backtest excludes live tracking error.
- Returns depend on microstructure assumptions and market regimes. Execution wedges, fees, liquidity, and one-sided markets remain real risks.
- The two accounts run different strategies but share the same A-share market; extreme one-sided moves can still draw both down together.
- Code is under the MIT License; documents and data are under CC BY 4.0. See [LICENSE.md](LICENSE.md).

A system matures when a drawdown still leaves an audit trail explaining every number and a rule for when to stop.