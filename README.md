# Juejin Dual Paper-Trading Desk

**A two-account paper-trading system on Eastmoney's Juejin quant terminal, built around one surviving edge and a long record of the ones that did not survive.**

[中文版](README_zh.md) · [Operations manual (中文)](docs/OPERATIONS.md) · [Changelog](docs/CHANGELOG.md)

Every order goes to a simulated account. Nothing in this repository touches real money.

---

## At a glance

| Account | Book | Strategy | Version |
|---|---|---|---|
| 01 · `**ST` | A-shares, offence | Multi-engine: 2–3 board continuation (main), weak-to-strong reversal, first-board sector fill-in | v79.5 |
| 02 · `***ST` | Convertible bonds | **A.** Auction gap (main) · **B.** Dip-trigger grid · **C.** Market making (retired in v20.7) | v20.8 |

**Headline — account 02, engine A (v20.7 backtest)**

| Metric | Value |
|---|---:|
| Sample | 2026-07-01 → 2026-12-08 · 317 convertible bonds · 100 effective trading days |
| Days with signals | 98 / 100 |
| Average picks per day | 4.4 |
| Daily portfolio return, net | **+1.1293%** |
| Daily t-statistic | **6.83** |
| Daily win rate | 78.0% |
| Max drawdown | −2.03% |
| Average per-trade net return | +27.6 bp |

Costs: 2 bp commission + 8 bp slippage per trade. "Net" means after both.

What that number does not say, and should:

- It is in-sample, on a single five-month window of one regime.
- December 2026 was close to flat: +0.175% per day over the first six sessions. The edge is not a constant.
- Compounding +1.13% over 244 sessions arithmetically reads +1449% a year. That is a calculation, not a forecast.
- It assumes the order fills at about the auction open. Live fill rates are the first thing to verify with the paper account.
- It is a paper-trading system. Not investment advice.

---

## The main engine

**Idea.** After the 09:25 auction prints, convertible bonds that opened meaningfully below yesterday's close tend to recover into mid-morning. Buy the gap-down basket with a limit at yesterday's close; be flat by 10:30.

**Selection (after the auction print lands)**

- Universe: 20-day average turnover ≥ ¥20M; previous close ¥90–250; previous-day return ≥ −5% (no falling knives).
- Gap: `open / prev_close − 1` between −6.0% and −0.4%.
- Score: `0.4·z(−gap) + 0.4·z(5-day momentum) + 0.2·z(20-day turnover)`; take the top 5.
- Sizing: equal weight, 90% of NAV in total, ≤18% per name, single-name cap 45%.
- Entry: limit price = previous close, sent as soon as the auction price has landed.

**A day in account 02 (v20.8)**

| Time | Event |
|---|---|
| 09:22 | account process starts; loads learning-layer parameters (v20.8) |
| 09:24:56 | baseline quote snapshot |
| 09:25:01 → | poll until ≥60% of quotes carry a fresh `open` (the auction print); compute gap from `open` |
| 09:26:40 | if the print never lands: fall back to Plan B at 09:31:30 |
| 09:30:30 | cancel unfilled orders; continuous trading from 09:30 fills the limit orders near the open |
| 10:30 | sell the whole basket |
| 09:35–14:40 | engine B (dip grid) runs alongside |
| 14:55 | process exits |

Until v20.7 the entry price was read from the 09:24:52 order book. At that moment every quote still sits at yesterday's close, so the computed gap could never reach −0.4% and engine A silently produced **zero candidates for three consecutive sessions**. The fix: wait for the real auction print and compute the gap from `open`. The full root-cause note is in [docs/CHANGELOG.md](docs/CHANGELOG.md).

---

## v20.8: joining the daily learning loop, and the first live session

- **Learning layer (v20.8).** Until now only account 01 read `research/adaptive_params.json`; 02 never consumed it. From v20.8, account 02 loads `evolution.load('02')` at start: `max_pos` caps the number of names, `max_w` scales per-name weight by the ratio `max_w / 0.18` (a ratio, not a hard cap — sparse days keep their 45% / 30% fill-up), and `module_scale['auction'] < 1` tightens further. Tightening only; no parameters, stale or corrupt file → base parameters. Current: 01 normal / 4 names / 18%; 02 normal / 5 names / 18%.
- **Fixed the learning baseline.** `evolution.py` still carried 02's old market-making baseline (10 names / 8.5% / −1.5%) and counted 17 orphan liquidation trades as strategy P&L. The baseline now matches production (5 / 18% / −6%) and `orphan` trades are excluded.
- **First live session (2026-12-17).** At 09:25:03 the auction print landed (164 of 242 `open` prices moved vs. the pre-auction baseline; threshold 145) → four gap-down bonds at 22.5% target each: SHSE.110084 @118.996 (−1.68%), SHSE.113066 @126.990 (−0.66%), SHSE.113652 @117.740 (−0.91%), SZSE.123216 @104.600 (−0.57%). 4 of 4 orders filled at 09:30:40, sold at 10:30, flat before 10:35. NAV 994,416 → 997,385 (+0.30%).
- **Pre-open feed fix.** With the local Clash system proxy on, the Miaoxiang endpoint failed with a TLS EOF; `mx_mcp.py` now uses a direct Session (`trust_env=False`).

---

## Design choices that were tested, not assumed

**Why exit at 10:30.** A ladder over 100 days (314 bonds) gives a daily mean of +0.51% at 09:31, +0.93% at 10:00, +1.12% at 10:30, +1.14% at 11:00. Measured against the equal-weighted candidate pool, the incremental excess return is +0.229% (t = 2.64) for 09:31→09:45, +0.223% (3.22) to 10:00, +0.284% (3.81) to 10:30, and then +0.004% (0.08) and +0.003% (0.06). The edge is earned by 10:30; holding longer only adds variance.

**Stop-losses hurt.** With the exit fixed at 10:30 across 98 days (441 trades), every stop level lowers the mean: no stop +1.152%, −2.0% stop +0.824%, −1.0% +0.616%, −0.4% +0.456%. Only a −6% disaster stop (single-name tail risk) and a 2.5% daily loss circuit breaker remain.

**Market making was structurally negative.** 1.34M order-book snapshots (3-second, 5 levels) and 96 parameter sets all gave a negative per-round expectation; 197 live rounds averaged −5.39 bp per round. Engine C is switched off (`MM_ON = False`), the code is kept for reference.

---

## What has been falsified

Everything below was implemented and measured net-negative. Do not re-try it without new evidence.

**Signals**

- Convertible-bond own time-series momentum (48 combinations, |t| ≤ 1.23)
- Cross-sectional momentum / reversal (40 combinations; 37 significantly negative)
- Order-book imbalance as direction (0.049 bp vs 4.43 bp cost)
- Stock-bond minute-level linkage (non-overlapping t = 1.1–1.5)
- Informed / uninformed sell-flow separation (5 cases, t < 1.6)
- Liquidity tiers (mid tier t = 2.4, but net −3.82 bp)
- One-sided market making (constant −5 to −6 bp, independent of spread)
- High-open bonds (+0.3%): −29.4 bp by 10:00 (t = −11.8)
- Board-chasing without execution constraints (executable −1.33%, t = −23)

**Execution**

- 09:30:05 market fallback (+12.1 bp worse); 09:30 limit fallback (adverse selection)
- Raising the limit to 1.002 (same return, more zero-edge shallow-gap fills)
- Tightening the gap threshold from −0.4% to −2.5% (monotonically worse)
- Enlarging the pool to 20/30 names (worse)
- Over-subscription / cash truncation (does not exist: cash is frozen at order entry)
- Moving the order time from 09:24:52 to 09:24:58 (no difference)
- Moving the exit from 09:31 to 14:57 (12 settings, non-monotonic)
- Holding past 10:30, including across lunch (no extra return, larger drawdown)
- Rank-weighted sizing (Spearman ρ = −0.04; noise amplification)
- A −0.7% entry threshold (worse once the real equal-weight formula is used)

**Overlays**

- Stop-loss ladders: every level lowers the daily mean
- Sell legs with a time-out, wider spreads, queue-jumping: none rescues market making
- Grid engine B's claimed +62 bp does not reproduce: best cell +10.8 bp (t = 0.57), i.e. roughly zero before costs

---

## Repository map

977 files, ~22 MB.

| Path | Files | What is inside |
|---|---:|---|
| `strategy/` | 2 | Production strategy files: `01_stock_v79.5_main.py`, `02_cb_v20.8_main.py` |
| `ops/` | 72 | Runtime: `runner.py`, `worker.py`, `live_accounts.py`, `preflight.py`, `live_feed.py`, `hot_money.py`, account utilities |
| `desk/` | 713 | Research, backtests, diagnostics, regression tests, and their outputs |
| `analysis/` | 15 | Auction backtests `bt1`–`bt16` behind the v19.x research reports |
| `docs/` | 17 | 15 research reports + [OPERATIONS.md](docs/OPERATIONS.md) + [CHANGELOG.md](docs/CHANGELOG.md) |
| `design/` | 26 | Iteration notes from v16 to v18.7 and HTML review boards |
| `strategies/` | 40 | Research strategies and screens (event studies, ETF rotation, limit-up studies) |
| `cb/` | 20 | Convertible-bond ledger engine, intraday runners, research grids |
| `paper/` | 10 | Paper-account ledger, mirror and reconciliation |
| `research/` | 49 | Intermediate backtest outputs (text, CSV, JSON) |
| `tools/` | 7 | `auction_snap.py`, `accept_02.py`, `mx_*` MCP clients, standalone preflight |
| `data/` | 3 | Three derived CSVs (auction error / gap studies, ~93 KB) |

---

## Run it / reproduce it

Requirements: Windows, Python 3.9, `pandas`, `pyarrow`, `requests`, and the Eastmoney Juejin quant terminal (for anything that talks to an account).

```bat
:: Pre-open health check — exit code = number of failed checks; 0 means all green
python ops\preflight.py

:: Static audit and regression suite
python desk\audit_all.py
python desk\_runtests.py

:: Reproduce the v20.7 headline backtest
:: (needs cb_min_all.parquet — 2026-07-01..12-08 minute bars for 317 bonds — not included)
python desk\verify_v207_auction.py
```

Notes:

- Absolute paths in the scripts point to the author's machine (`C:\Users\user\...` after sanitising). Edit the constants at the top of a script before running it elsewhere.
- The terminal token is replaced with `REDACTED_EMGM_TOKEN`; the Miaoxiang MCP key is never stored — `mx_*` reads it from the `EM_API_KEY` environment variable. Running `ops/` against a terminal requires your own token.
- `desk\audit_all.py`: 39/39 checks; `desk\_runtests.py`: 30 test files (incl. `test_v208_adaptive.py`, 36 checks, and `test_v208_ops.py`).
- Raw market data, logs, backups and `__pycache__` are not tracked.

---

## Documentation

- [README_zh.md](README_zh.md) — the Chinese version of this page.
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — daily schedule, checks, troubleshooting, sanitisation notes (Chinese).
- [docs/CHANGELOG.md](docs/CHANGELOG.md) — the full version-by-version record from v18 to v20.8, with the evidence behind every fix.
- `docs/*.md` — 15 research reports from the v19.x cycle: auction-entry root cause, exit redesign, cost measurement, falsification rounds.
- `design/*.md` — earlier iteration notes (v16 → v18.7).

---

## Sanitisation

This is a cleaned copy; the author's working directory was not modified.

- Terminal token → `REDACTED_EMGM_TOKEN`; Miaoxiang MCP key is not in the repo (`mx_*` reads `EM_API_KEY` from the environment).
- Account and project UUIDs → stable pseudonymous UUIDs (`0000000N-0000-4000-8000-00000000000N`), so cross-references still line up.
- Local user directory → `C:\Users\user`.
- No e-mail addresses, phone numbers, ID numbers, broker branch or shareholder IDs remain.

---

## Disclaimer

- This is **simulation** code for research and verification. It is not investment advice.
- All performance figures are historical backtests or paper-account results, on small samples.
- The strategy relies on a micro-structure assumption: that a limit order at yesterday's close fills near the auction open once continuous trading begins. The first live session on 2026-12-17 supports it (4 of 4 orders filled), but one session proves little.
- Fees matter. Under the old default commission (1‰ per side on Shenzhen convertible bonds) the edge disappears; the system assumes the negotiated rate of 0.1‰ per side.