# Engine

**Date:** 25 October 2026 · **Phase 2.** Everything a pre-registered test needs except the signals
themselves: bars, alignment, indicators, regime, costs, trade simulation, event studies,
statistics and the trial registry. Each part states what it guarantees and how that is checked.

---

## 1. Bars and alignment

- **Bars** (`src/bars.py`): 15m, 1h, 4h and 1d bars are built from 1-minute klines, aligned to
  UTC like Binance's native klines and indexed by **close**. `tradable` is false for a bar without
  volume, and `minutes` exposes partial bars at a listing.
- **Checked against an independent source.** Binance's native daily klines were compared over
  159,287 symbol-days. OHLC match exactly on all but 18 days, which fall on dates shared by many
  symbols. Volume differs on 731 days, by a median of 0.04 %. The largest gaps cluster on
  2023-09-19 to 09-21, when the 1-minute archive holds up to 2.8× the native daily volume, and on
  2023-11-10 for BTCUSDT. That day, native volume is 12 % above the 1-minute sum, which makes the
  99-minute BTC stall in DATA.md §3 more likely to be missing 1-minute data than a halt. The
  simulator treats those minutes as untradable either way.
- **Alignment** (`asof`): joins across timeframes are as-of on the close. Test: a 15m bar closing
  at 10:15 sees the 4h bar that closed at 08:00, never the one still forming.

## 2. Indicators, regime and causality

- **Indicators** (`src/indicators.py`): EMA, Wilder's average, ATR and RSI, seeded at the first
  value and null until their lookback is filled.
- **R0** (`src/regime.py`): the pre-registered regime: 4h trend (close against a rising or
  falling EMA(200)) × 1d volatility tercile (ATR(14)/close within its trailing 365 days, at least
  180). Its warm-up excludes 141 of 740 universe symbol-months before the hold-out. 53 of them
  are in 2020, when every contract was young; the other 88 are coins in their first 180 days
  after listing, about one or two of the ten slots a month. Hypothesis tests therefore exclude the
  freshest listings, and the results speak only for assets with at least six months of history.
- **Future-invariance test** (`tests/causality.py`): it scrambles every bar after a random cut,
  recomputes and requires identical values up to the cut. Every indicator and R0 pass it. A
  feature that peeks one bar ahead makes it fail, which checks the checker.

## 3. Costs

`src/costs.py` prices every fill with Hyperliquid's own data (PROTOCOL §6). The source is the
archive's asset contexts: one row per coin and minute since 2023-05-20, with the mid, the funding
rate and the impact prices, kept per minute and aggregated to hours by `src.hyperliquid ctx`.
The archive lacks 2026-07-08, inside the hold-out, and 301 scattered hours before it (1.2 %).
Like `scan()`, `costs.hourly()` and `costs.at_minute()` serve nothing from the hold-out.

- **Fees:** taker, 0.045 % per side (base tier). The maker fee (0.015 %) waits for maker
  execution in phase 5.
- **Slippage:** half the spread between the impact bid and ask at the fill's minute, i.e. the
  average cost of a market order of 20,000 USDC on BTC and ETH and 6,000 USDC elsewhere. If that
  minute is missing, the hour's median stands in. The archive writes zero prices before a listing,
  after a delisting and when the book cannot fill the impact notional; those minutes are dropped.
  A minute stamped twice keeps its first snapshot. `at_minute` reads only the days that have fills.
- **Funding:** the settlements over the holding period. They are Hyperliquid's hourly rates when
  the coin was listed there for the whole trade, and Binance's otherwise. Binance stamps its
  settlements up to 47 ms after the hour, so they are rounded to it: a position opened at the
  instant of a settlement does not take part in it, on either venue. The validations of §8 ran
  before this rounding.
- **Symbol mapping** (`uv run python -m src.costs`): a Binance symbol takes a Hyperliquid coin
  only if their daily closes agree within 2 % (median ratio, at least 24 common closes). The
  plain ticker and the `k` and `1000` forms are tried with their price factors, and a same-ticker
  token with another price fails the check. Every member of the top 30 (H6) is tried, a superset
  of the top 10: 146 of 322 symbols map, all within 0.1 % of Binance's price. The 68 of the 105
  top-10 symbols that mapped on hourly prices, before H6, map to the same coins. From June 2023
  to the hold-out they cover 325 of 340 top-10 symbol-months, 312 of them listed for the whole
  month; the other 15 belong to 12 coins never listed on Hyperliquid.
- **Fallbacks:** an hour without Hyperliquid data uses the symbol's median slippage, and a symbol
  never listed uses the upper quartile of those medians, 5.5 bps over the 146 mapped symbols (3.6
  bps over the 68, when the validations of §8 ran). Before 2023-05-20 every fill uses them, with
  Binance's funding.

Measured slippage, median per fill in basis points (2026: January to March):

| | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|
| BTC | 2.13 | 0.16 | 0.05 | 0.07 |
| ETH | 2.22 | 0.30 | 0.18 | 0.24 |
| Mapped coins, median | 2.32 | 1.45 | 2.25 | 3.48 |
| Mapped coins, 90th percentile | 7.54 | 4.57 | 6.18 | 11.14 |

A market round trip on BTC costs about 9.2 bps, almost all of it fees; slippage matters on the
thinner coins. Funding averages about 9 % a year paid by longs on the median coin (15 % on BTC),
which counts for trades held over days.

**Why the minute and not the hour.** Fills are not spread at random: entries come right after a
bar's close, often after a large bar, and stops fire in fast minutes, when the book is thinner.
Over 52 days sampled before the hold-out (3.8 million coin-minutes), mean slippage in basis points
per fill:

| | Hour's median | First minute after an hour in its top decile of range | Minutes in the top 1 % of moves |
|---|---|---|---|
| BTC | 0.82 | 1.05 (hour's median: 0.93) | 1.90 (hour's median: 0.86) |
| ETH | 0.95 | 0.62 (0.45) | 1.45 (0.67) |
| Other mapped coins | 5.42 | 5.48 (4.32) | 8.98 (6.41) |

On BTC and ETH the difference is small next to the fees. On the other coins, the hour's median
would undercharge a trade that ends at its stop by about 3-4 bps.

## 4. Trade simulation

`src/backtest.py` walks each trade on 1-minute bars:

- **Entry** at the first traded open at or after the decision time.
- **Exit** at the first of the stop, the target or the time limit. A stop and a target in the same
  minute count as the stop. A stop crossed during untraded minutes fills at the next traded open,
  gap included. A target fills at its price, never better.
- **Costs:** taker fees on both sides, slippage at entry and at exit, and funding over the
  holding period.
- **Moving stops** (added 2026-12-24, FOUNDATIONS §6). A stop only moves in the trade's favour, and
  only on closed bars. A bar of the trailing timeframe counts from the minute after its close.
  - *ATR trail (X2):* the best price since the entry minus k·ATR(14). The bar in progress at the
    entry is left out of that best price, because its range may precede the entry.
  - *Swing trail (X6):* the last swing low confirmed since the entry (swing high for a short), in
    force from the close that confirmed it. Swings confirmed earlier do not move the stop: the
    initial one sets the risk.
  - *Breakeven (X7):* once a minute reaches the trigger, the stop is at the entry price from the
    next minute on. Costs are not added to that price, so such an exit loses them.

  A moved stop fills like a fixed one: at its price, or at the next traded open if price jumped it.
- **Partial exits (X8)** are legs of one trade, each with its share and its target. The stop never
  depends on what has been closed, so all legs share its path. A leg pays its share of the entry,
  its own exit, and funding only while it is open. A stop in the same minute as a target closes
  every open leg.
- **Size** is fixed risk: notional = risk / stop distance on a fixed equity, so that a stop-out costs
  the same fraction whatever the distance. A cap limits the total notional open at once. Trades
  that enter in the same minute share what is left of it pro rata, down to zero.
- **Daily returns** are booked at that size on the exit day; marking open trades to market becomes
  worth it once strategies hold for days.
- **Checks:** hand-computed paths for gaps, same-minute conflicts, shorts and the costs of partial
  exits; the future-invariance test on the trailing bars and on the exits themselves; and
  driftless synthetic prices, on which every policy must average zero (each mean is within three
  standard errors, which are below 0.04 of the initial risk).

`book` simulates a portfolio instead (H6), on daily bars and a fixed capital of 1. On each
rebalance day, every position on a traded bar is traded at the open to its target weight, paying
fees and slippage on the difference; a position on an untraded bar is kept. Positions are marked
at every daily close and pay funding on each day's opening notional. A symbol whose trading ends,
padded or not, is closed at its last traded close.

`src/carry.py` holds what every weekly book shares: its costs, the validation on random books, and
the registered tests, constraints and stability checks. `src/trend.py` (H7) adds only its weights
and its random signals, and `src/composite.py` (H8) its signals and score.

`src/setups.py` does the same for the single-trade strategies (H14-H16): the random entries matched to
each signal, the random books made from a shifted calendar of signals, and the registered tests. The
daily returns book each trade whole, on the day of its last exit.

## 5. Event studies

`src/events.py`:

- **Candidates:** every tradable universe bar of a timeframe, with its R0 cell and its forward
  returns in ATR units, from the first traded open after the close to the first traded open h
  bars later (HYPOTHESES.md horizons). Before the hold-out: 428,697 bars at 1h, 107,177 at 4h and
  17,864 at 1d, over 69 symbols, from 2020-07-12.
- **Baseline:** for each event, the mean forward return of its stratum (symbol × R0 cell). That is
  the exact expectation of a matched random entry (PROTOCOL §5), with no Monte Carlo noise. The
  stratum includes the event bars themselves, which pulls the effect slightly towards zero; this
  is conservative and negligible for sparse signals.
- **Inference:** the event-minus-baseline differences are bootstrapped by calendar month, jointly
  across assets (PROTOCOL §7). Stability is reported as the share of complete calendar years
  (2021 to 2025 before the hold-out) and of assets whose mean has the sign of the overall effect.
  The breakdown for BTC, ETH and the remaining assets (HYPOTHESES.md) gives each group's effect
  and interval, with no p-value.
- **Tests:** buying in an up-trending regime shows no effect, because the regime's drift is not
  mistaken for a signal. A planted effect of 0.5 ATR is recovered with p < 0.01.

## 6. Statistics

`src/stats.py`: calendar-block bootstrap, Benjamini-Hochberg FDR, Sharpe, Sortino, Calmar, maximum
drawdown, and the probabilistic and deflated Sharpe ratios.

**Calibration**, on synthetic events that share a monthly shock (70 months, 10 events each):

| Resampling | Rejections without an effect (nominal 5 %) |
|---|---|
| Calendar blocks (this engine) | 5.5 % over 200 seeds |
| Events as independent | 22 % over 100 seeds |

A planted effect of 0.5 standard deviations is detected in at least 45 of 50 seeds, with the true
value inside the 95 % interval in at least 42. The second row is why PROTOCOL §5 and §7 were
amended before any test.

**Few or uneven months.** The table above is the favourable case. Measured on 29 December 2026 over 2,000
histories without an effect, with a shared monthly shock and fat tails (standard error, 0.5 points):

| Blocks | Two-sided | One-sided | `block_t`, two-sided |
|---|---|---|---|
| 12 of 10 events | 7.4 % | 5.6 % | 4.4 % |
| 21 of 12 | 7.5 % | 6.8 % | 5.6 % |
| 36 of 10 | 6.5 % | 5.0 % | 5.3 % |
| 70 of 10 | 6.0 % | 4.9 % | 5.7 % |
| 120 of 10 | 4.8 % | 5.4 % | 4.8 % |
| 24, half of the events in 3 | 10.1 % | 10.2 % | 6.9 % |
| 60, half of the events in 6 | 8.8 % | 8.1 % | 7.4 % |

What does most harm is not a small number of blocks but a few of them that hold most of the events: the
bootstrap then gives up to twice the false alarms it promises, and `block_t` corrects only part of it.
A p-value just below its threshold on such a sample is weaker than it looks. The validation on random data
that each map and strategy passes before its test (PROTOCOL §10) measures this rate on its own
sample, and remains the check that counts.

**The test for new hypotheses,** `bootstrap_t`, written the same day (PROTOCOL §7). It is the wild cluster
bootstrap-t of Cameron, Gelbach and Miller (2008): each month keeps or changes its sign at random, and what is
compared is the mean over its own error. Two-sided, on 4,000 other histories of the same kind (standard error,
0.3 points), with an effect of 2.8 standard errors for the power:

| Blocks | False alarms, `bootstrap_t` | `bootstrap_test` | Power, `bootstrap_t` | `bootstrap_test` | The same, held to a real 5 % |
|---|---|---|---|---|---|
| 12 of 10 events | 4.9 % | 8.9 % | 74 % | 83 % | 74 % |
| 21 of 12 | 5.1 % | 7.1 % | 76 % | 81 % | 75 % |
| 36 of 10 | 5.0 % | 6.0 % | 77 % | 80 % | 77 % |
| 70 of 10 | 5.0 % | 5.3 % | 77 % | 79 % | 78 % |
| 120 of 10 | 4.6 % | 4.7 % | 78 % | 79 % | 80 % |
| 24, half of the events in 3 | 4.8 % | 10.7 % | 75 % | 84 % | 76 % |
| 60, half of the events in 6 | 5.4 % | 9.3 % | 74 % | 83 % | 75 % |

It costs up to 9 points of power, and almost all of them were false alarms: at the same real level both find the
same. One-sided it gives 4.2 to 5.1 %. With fewer than 6 blocks no p-value can be under 0.05.

**Sequential validation,** `sequential`: Wald's test of a rate of false alarms of 5 % against 7.5 %, each wrongly given
up 2 % of the time at most. Over 1,000 repetitions:

| Real rate of the test | Passes | Maps read, mean | Passes with 200 maps and a limit of 7.5 % |
|---|---|---|---|
| 5 % | 99 % | 750 | 96 % |
| 5.75 % | 81 % | 1,290 | 88 % |
| 6.25 % | 43 % | 1,470 | 81 % |
| 7.5 % | 2 % | 660 | 57 % |
| 10 % | 0 % | 240 | 15 % |

**Reproducibility.** A seed fixes every bootstrap result, whatever the order of the events: the
blocks are sorted before they are drawn. Until commit `068d0f6` they were drawn in the order of a
group-by that is not deterministic, so a run logged before it differs from a re-run by Monte Carlo
noise.

## 7. Trial registry and the hold-out

`research/trials.jsonl` is append-only and committed. Every run is stamped with its configuration
hash, the commit it ran on and whether the tree had uncommitted changes, the registry itself
excepted, so a logged result can always be traced to code in the history.
`scan(..., unseal_for="H1")` logs the access and refuses a second one for the same family.

## 8. Validation on real data

Both validations are logged in `research/trials.jsonl`. They ran on commit `da6b31f` with a clean
tree, and again on `254ce82`, once the bootstrap was reproducible from its seed (§6); the figures
below come from the second run. Effects, costs and exits are identical in both; intervals and
p-values differ by Monte Carlo noise. A first attempt on `7b9abf1` stopped with an error before
logging anything: a minute holding two Hyperliquid snapshots duplicated a fill. `da6b31f` fixes it.

**Random entries** (`backtest random`, 20,000 draws, seed 0): random universe members at random
1h closes, in a random direction, with stop and target at 2 ATR(1h) and a 24-hour limit. 19,990
trades completed; the rest ran past the data.

| Per trade | Mean |
|---|---|
| Gross | −0.04 bps (95 % interval −5.7 to +5.9, p = 0.99) |
| Costs | 12.5 bps: 9.0 of taker fees, 3.5 of slippage and funding |
| Net | −12.6 bps |

Gross is indistinguishable from zero and net is minus the costs, which is what PROTOCOL §6
requires of the cost model. Exits split into 8,641 targets, 8,595 stops and 2,754 time limits, as
symmetric brackets should. Net is negative in every year; costs peak in 2023 at 15.2 bps, when
Hyperliquid's books were thinnest.

**Random events** (`events random`, 5,000 random candidates per timeframe in a random direction,
seed 0): no effect at any of the nine horizons. The p-values range from 0.22 to 0.98, every
interval contains zero, and the shares of years and assets that share the effect's sign hover
around one half, as noise should. The BTC and ETH breakdowns contain zero too, with intervals
about three times wider than the pooled one, as their share of the events predicts.

**Exit policies** (`backtest exits`, 2026-12-24, commit `09062ff`, clean tree): the same kind of random
entries as above under each policy of FOUNDATIONS §6, with a 2-ATR(1h) initial stop (R) and a 72-hour
limit. The requirement was fixed beforehand: no gross mean different from zero at a false discovery
rate of 5 %, two-sided. Two seeds of 20,000 entries, about 19,960 completed in each. Means per trade
in basis points, with 95 % intervals:

| Policy | Gross, seed 0 | Gross, seed 1 | Costs | Net, seeds 0 and 1 |
|---|---|---|---|---|
| X5: target at 1 R | −1.9 (−6.9 to +3.0) | −0.8 (−6.7 to +5.0) | 13.0 | −14.9, −13.8 |
| X2: trail at 3 ATR | −2.8 (−10.9 to +4.9) | +0.8 (−7.7 to +9.0) | 13.4 | −16.3, −12.5 |
| X6: trail at 2-ATR swings | +0.7 (−9.4 to +10.7) | +5.7 (−8.4 to +23.1) | 13.7 | −13.2, −7.8 |
| X7: breakeven at 1 R, target at 2 R | −3.5 (−10.1 to +3.0) | +0.4 (−7.5 to +8.0) | 13.1 | −16.6, −12.7 |
| X8: half at 1 R, half at 2 R | −3.3 (−8.7 to +1.9) | −1.0 (−7.9 to +5.7) | 13.1 | −16.4, −14.0 |
| X2 + X7 + X8: half at 1 R, then breakeven and trail | −2.2 (−7.5 to +3.1) | −0.2 (−6.2 to +5.6) | 13.2 | −15.4, −13.3 |

No policy differs from zero before costs (p from 0.22 to 0.93), and every one loses about its costs
after them. The rows of one seed share their entries, so their deviations are not independent. The
intervals are 5 to 16 bps to each side: these runs would miss a bias of a few basis points, which is
what the synthetic prices are for. They validate the engine and rank nothing: managing the exit of a
random entry earns nothing, and what it does to a real signal is a separate, registered question.

## 9. Known limits

- Daily returns are booked at exit rather than marked to market.
- Hourly funding is the hour's last published estimate, which approximates the settled rate.
  Hours missing from the Hyperliquid archive add no funding.
- Slippage is the impact half-spread for 20,000 USDC (BTC, ETH) or 6,000 USDC (others). That is
  conservative for small orders and not valid for larger ones.
- Fills are priced at Binance's 1-minute prices plus Hyperliquid's slippage. Three gaps to live
  execution remain unmodelled: the price gap between the venues (a few bps, mostly the USDC/USDT
  rate; DATA.md §5), the latency between a bar's close and the order, and the book's changes
  within the minute. Phase 5 measures them on the recorded book.
- Before 2023-05-20, costs use each symbol's median Hyperliquid slippage (PROTOCOL §6), which the
  deeper books of 2024-2026 dominate: 0.09 bps on BTC, against 2.1 bps in 2023. Liquidity was
  thinner then, so net results for 2020-2023 are optimistic; the subperiod from 2023-05-20 is
  reported separately.
- Stops are triggered here by traded prices. Hyperliquid triggers them by its
  [mark price](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/take-profit-and-stop-loss-orders-tp-sl),
  so a wick on one venue may close a trade here and not there, or the opposite.
- A moved stop is in force from the first minute after the bar that moved it, with no latency.
- The cap on open notional works on a fixed equity, like the daily returns, and does not see margin
  requirements.
- Exit policy X3 (moving-average cross) is not programmed; maker execution comes with phase 5.
