# Paper trading: criteria

**Date:** 23 December 2026, written before the first observation was recorded.

Paper trading runs a portfolio forward on live public prices, with no keys and no orders. It
answers two questions that a backtest cannot: does the simulator describe the venue as it is now,
and does a strategy keep behaving as its backtest said? It is not a new test of profitability: a
few months are too short for that (§5). As D-02 requires, the rules are fixed here first. If one has
to change after observations exist, the change is dated and applies only to later observations.

## 1. Portfolios

- **Control (this document's first portfolio).** A random book with H6's calendar, universe,
  eligibility, sizes and costs (HYPOTHESES.md, H6). Sides come from a fixed seed and an AR(1) score
  per symbol with coefficient 0.672, the one that makes random books change side as often as H6's
  signal. It has no edge by construction, so it tests the machinery and never a hypothesis. It is
  not a strategy trial.
- **Strategies.** A strategy enters only after it is confirmed under PROTOCOL, hold-out included,
  through its own dated entry here. H6.b and H8 were rejected, so no strategy is eligible today.
- **Observed.** H8, rejected, runs from 24 December 2026 as a declared exception to this rule and to
  §3. It is observation only (§8).

## 2. What is recorded

One observation per UTC day, by the first run of that day, in an append-only log:

- **Prices and slippage** are Hyperliquid's mid and half its impact spread, read at that moment and
  stamped with the exchange's clock. The account trades at them and is marked to them.
- **Funding** is the sum of the hourly rates Hyperliquid settled since the previous observation.
- **Rebalances** are due on Thursdays at 00:00 UTC. The first run at or after that time trades, at
  the prices it sees. Universe and ATR come from Binance daily bars closed by the due time, as in
  H6, and members without a live Hyperliquid market are excluded (FOUNDATIONS §7).

**Gaps.** The process may be off for hours or weeks.

- A day without a run stays without a mark. Its prices can be downloaded later, but the process did
  not see them, so they are never filled in. The next observation books the whole move at once and
  lists the missing days.
- A late rebalance trades late, at the prices of that moment, and its delay is recorded. If several
  were missed, only the latest is traded and the others are listed as skipped.
- Funding is the exception, because it is a payment and not a price: a real account would have been
  charged while the process was off. Settlements absent from the venue's history are counted.
- An observation is **on time** if it is made within one hour of 00:00 UTC. A week is **clean** if
  its rebalance and all its daily marks are on time and none is missing.

## 3. Does the simulator hold? (control)

Evaluated once, on the clean weeks only, when there are 8 of them. The control's recorded weights are
replayed through `backtest.book` on Binance daily bars and the archive's costs for the same days,
once these are published.

| Check | Required | Why this figure |
|---|---|---|
| Correlation of daily gross returns, paper against backtest | at least 0.95 | Marks up to an hour late cost about 0.04 |
| Mean weekly difference in gross return | within 2 standard errors of zero | A bias, unlike noise, accumulates |
| Slippage per unit traded | at most 1.25 times the backtest's | More would add over 10 % to the cost of a round trip in most coins |
| Funding, summed over days | within 10 % of the backtest's total absolute funding | Both read the same venue |
| Clean weeks | at least 2 in 3 of all weeks since the timer started | Otherwise the setup does not represent execution at 00:00 |

The control passes on these checks alone, never on its profit. Its net return should be minus its
costs, within the spread of random books. A failed check is explained and fixed before any strategy
enters, and the fix restarts the count. The tolerances are engineering limits, not significance
levels.

## 4. Real change or bad luck?

A losing stretch is expected from any strategy. What matters is whether the backtest itself produces
stretches as bad, and whether the conditions it assumed still hold.

**Step 1: is the simulator right?** A discrepancy under §3 is a bug until shown otherwise, and it is
settled before anything else is read.

**Step 2: is the drawdown unusual?** The maximum drawdown since the start is compared, every 30 days
up to 360, with the distribution of maximum drawdowns over the same number of days in the backtest:

- for the control, random books on the research period since 2023-05-20, when Hyperliquid's costs are
  measured, restricted to coins listed there;
- for a strategy, paths of its own net daily returns, resampled by calendar month.

Looking twelve times gives chance twelve opportunities. The limits therefore share one tail
probability, set so that 5 % of the reference paths cross any of the twelve within the year, not 5 %
at each look. Between reviews nothing is decided. The return since the start and its percentile are
reported beside it.

**Step 3: have the conditions changed?** Three quantities are compared with their distribution over
windows of the same length in the same reference, and each has changed if it falls outside its central
98 %:

- **costs:** fees and slippage per unit traded;
- **liquidity:** the median half impact spread of the coins held;
- **funding:** what the book pays or collects per day.

**Step 4: decide.**

| | Conditions unchanged | Conditions changed |
|---|---|---|
| **Drawdown within its limit** | Bad luck is enough to explain it. Continue, and change nothing | Re-run the backtest with the current costs. Stop if its net mean is no longer positive |
| **Drawdown beyond its limit** | Stop. The edge has gone or never existed | Stop. The cause is identified and written down |

- **Stop** means that the portfolio is closed and the outcome is published. Returning requires a new
  pre-registered variant, never an adjusted parameter.
- The rule cuts both ways. A strategy is not stopped for losses inside its limits, nor kept beyond
  them because the loss has a good story.
- For the control, crossing a limit means a defect to look for, since it has no edge to lose.

## 5. When a strategy passes, and what that proves

After at least 26 clean weeks, a strategy passes if the checks of §3 hold for it, no drawdown limit
was crossed, its costs have not risen beyond step 3's range, and its net return is above the 5th
percentile of its backtest over the same length.

That is evidence of consistency, not of profitability. Over half a year, a strategy with a true
annual Sharpe ratio of 1 has a t-statistic of about 0.7, and still loses money about one time in
four. The evidence that an edge exists stays with the pre-registered test and its hold-out. In the
same way, the limits of step 2 catch a breakdown, not a slow fade.

## 6. Implementation

`src/paper.py`. The control's log, `data/paper/control.jsonl`, is its only state: the account is recomputed from
it with `backtest.book`, treating the time between two observations as one bar. Repeating a run within
a UTC day changes nothing, and a run that fails records nothing. The next one starts over with the
prices of its own time. The log cannot be regenerated, so it needs a backup.

Differences from the backtest that are known in advance:

- **Fewer coins.** The backtest trades every member of the top 30 and prices those without a
  Hyperliquid market with fallbacks. Here they cannot be traded. In the first observation, 8 of 30
  were not listed. A strategy's reference must therefore exclude them as well.
- **Slippage** is that of an order of the impact notional (20,000 USDC on BTC and ETH, 6,000 USDC
  elsewhere), as in the backtest. No order is sent, so fills, latency and market impact are not tested.
- **Funding** is charged on the notional at the previous observation, as the backtest does with the
  day's open. Over a long gap that is less exact.
- **Ranking a month late** misses contracts that Binance removed from its listing in the meantime.

**The comparison of §3** is `src/compare.py`, written on 23 December 2026, before any week had ended.
It only counts until there are 8 clean weeks, and it is logged as `PAPER.control_comparison`, once.
Where §3 leaves room, it reads it as follows:

- A week runs from one rebalance to the next, so it needs 8 marks on time: the last one closes its
  seventh day. It must trade the rebalance due at its start.
- Weeks count from the rebalance of 24 December 2026, the first since the timer started. A fix moves
  that date in the code.
- The first 8 clean weeks are used, whenever the command is run, and the share of clean weeks is taken
  up to the end of the eighth.
- The funding check compares the totals of both books. The backtest's total absolute funding adds the
  absolute value of the whole book's funding each day, which is stricter than adding it by position.
- The replay starts at the first observation, so that each clean week inherits the positions recorded
  before it. A late rebalance trades there at the open of its day, outside the clean weeks.

It refuses to run while an archive is missing or cut short (a coin held without its daily bar, or
without its 24 hours of costs), and lists the files. They come from
`src.binance klines/1d --symbols ...`, `src.binance fundingRate --symbols ...` and
`src.hyperliquid ctx --first 2026-12-23 --last ...`, which needs the AWS CLI.

**Added on 29 December 2026, before any clean week was compared.** The archive of Hyperliquid lost the
last hours of 12 of the 16 days from 15 to 30 September 2026, 52 % of the hours ([DATA.md](DATA.md) §4).
The replay adds up the hours it finds, so with steady rates the funding check would fail as soon as 9 % of
them were missing, and the only evaluation would be spent on a fault of the files. Nothing in the checks
changes. If the days needed are cut short too, how to fill them is written here before computing anything.

**How they are filled, written the same day,** with one week of the count still open and nothing compared:

1. The days that ended early are downloaded again (`src.hyperliquid ctx --again`), in case the archive
   completed them.
2. The hours still missing take the funding that the venue's public API says it settled at the end of
   each. They get no price and no slippage: a rebalance in a lost minute pays the median of its coin, as
   in the backtest. On 1,050 hours of five coins in February 2026, removed on purpose, the API returned
   all of them, with a correlation of 0.99996 with the archive and totals within 2 % in each coin.
3. The result says what share of the hours was filled, and the rates used are kept in `data/paper/`. In
   those hours both books read the same API, so the funding check still tests how they add it up, but not
   where it comes from.
4. A day that the archive has not published 30 days after the eighth week counts as a day without hours.
5. A week in which a coin held is withdrawn from the venue is not clean. The paper account closes it that
   day and the replay on Thursday, which says nothing about the simulator. It counts against the share of
   clean weeks, like any other week lost.

If something is still missing after this, nothing is computed. No tolerance changes.

## 7. Drawdown limits of the control

Computed on 23 December 2026 with commit `a3d8752` and logged as `PAPER.control_reference`, by the
rule of §4: one random 360-day stretch from each of 2,000 random books, on the 1,041 days between
2023-05-25 and the hold-out, with an average of 25.6 coins. Drawdowns are fractions of the capital,
at a gross notional of 1. `status` prints the limit of the latest review.

| Days since the start | Median drawdown | Limit |
|---|---|---|
| 30 | 3.3 % | 12.1 % |
| 60 | 5.4 % | 16.9 % |
| 90 | 6.9 % | 20.5 % |
| 120 | 8.4 % | 23.2 % |
| 150 | 9.6 % | 26.6 % |
| 180 | 10.7 % | 29.2 % |
| 210 | 11.6 % | 30.5 % |
| 240 | 12.4 % | 33.0 % |
| 270 | 13.1 % | 36.0 % |
| 300 | 13.8 % | 36.6 % |
| 330 | 14.7 % | 37.5 % |
| 360 | 15.3 % | 39.3 % |

Each limit leaves 1.35 % of the paths beyond it, which makes 5 % over the twelve reviews. The
random books return −0.66 bps a day net and −0.02 gross, so they lose their costs.

The limits are wide. A book without any edge falls 15 % in a median year, so a loss of that size says
nothing by itself. The stretches overlap in calendar time, since the period holds fewer than three
separate years: the books differ in their sides, not in the market they lived through. A market unlike
that of 2023-2026 could cross a limit without a defect, which is why step 3 is read beside it.

## 8. H8 under observation (exception)

**Date:** 24 December 2026, written before H8's first observation was recorded.

**What it is an exception to.** §1 admits a strategy only once it is confirmed, and §3 only after the
control passes. H8 meets neither condition: it was rejected before the hold-out
([RESULTS.md](RESULTS.md)), and the control has no clean week yet. It enters anyway, as a second
portfolio, to keep a record of its behaviour on live prices from a date fixed in advance.

**What it cannot do.**

- H8 stays rejected. Nothing seen here confirms it, changes its verdict, opens its hold-out or
  supports a variant of it.
- It does not count for §5, however many clean weeks it has, and never leads to capital.
- §3 is not evaluated for it. If the control fails, H8's record carries the same defect and is read
  with it.
- The control does not change: neither its rules, nor its log, nor the date from which its weeks count.

**Rules.** Those of HYPOTHESES.md, H8, as coded in `src/composite.py`: the three signals, their
summed ranks, the sides and the sizes. As for the control, coins without a live Hyperliquid market
are excluded, and the ranks are computed among those that remain, as in the tradable-only result of
RESULTS.md. Everything in §2 applies: calendar, prices, costs, funding and gaps. Its first
observation trades the rebalance of 24 December, with the delay that the log records. The first that
the timer can trade on schedule is that of 31 December 2026 at 00:00 UTC.

**Log.** `data/paper/h8.jsonl`, with the format and guarantees of §6. `src.paper update` records the
control first and H8 second, each under its own lock. A failure of H8 leaves the control's
observation as it is, is printed, and makes the command exit with an error.

**Drawdown limits,** by the rule of §4 for a strategy. The reference is H8's own net daily returns on
the coins listed on Hyperliquid, from 2023-05-20 to the hold-out. Each of 2,000 paths joins calendar
months drawn at random with replacement, up to 360 days, with seed 1. The twelve limits share one
tail probability, set so that 5 % of the paths cross any of them. They are computed, logged as
`PAPER.h8_reference` and added here before the first observation.

- Crossing a limit stops the observation, and the outcome is published. Staying within them proves
  nothing about profitability.
- They assume that H8 keeps the mean return of its backtest, which is probably optimistic, and
  drawing months separately breaks up declines that last several months. Both make them tighter
  than the truth, so a crossing is weaker evidence of a breakdown than it looks.
- They cover 360 days. Going on after that needs another dated entry.

**The limits,** computed on 24 December 2026 with commit `d7054d2`, before the first observation,
on the 1,041 days between 2023-05-25 and the hold-out, with an average of 25.3 coins.
Drawdowns are fractions of the capital, at a gross notional of 1.

| Days since the start | Median drawdown | Limit |
|---|---|---|
| 30 | 3.4 % | 10.6 % |
| 60 | 4.7 % | 12.6 % |
| 90 | 5.6 % | 14.9 % |
| 120 | 6.2 % | 17.2 % |
| 150 | 7.1 % | 19.5 % |
| 180 | 7.9 % | 21.3 % |
| 210 | 8.4 % | 22.4 % |
| 240 | 8.9 % | 24.1 % |
| 270 | 9.5 % | 25.6 % |
| 300 | 10.1 % | 26.6 % |
| 330 | 10.4 % | 27.3 % |
| 360 | 10.9 % | 27.3 % |

Each limit leaves 1.5 % of the paths beyond it. The reference returns +6.08 bps a day
net, the figure of RESULTS.md. Its own maximum drawdown over the whole period is 18.0 %, and none of
its 682 overlapping 360-day stretches crosses a limit. The effect of breaking up long declines
is therefore not visible in this sample, which holds fewer than three separate years.

## 9. The crowded-accounts signal, live

**Written on 25 December 2026, before the first hour was recorded.** This is a record of data, not a portfolio: no
position, no gain and no order. H18 ([RESULTS.md](RESULTS.md)) found that price moves against the accounts of a coin
in the four hours after they lean to one side. The gain after costs is too small to be confirmed soon, so no
strategy was registered, and nothing recorded here changes that.

**The question** is whether the signal could be traded at the hours that H18 assumed. The archive stamps each ratio of
long to short accounts and does not say when it was published. H18 read, at each hourly close, the one stamped five
minutes before.

**What is recorded,** every hour, by `src/crowd.py`, in `data/paper/crowd.jsonl`:

- for the ten most liquid coins of the month, the universe of H18: the ratio stamped five minutes before the close, and
  between which two questions, five seconds apart, it appeared;
- the signal of H18 at that close, computed by the code of `src/positioning.py`, with the same threshold and window;
- the ratios of the hours in which the computer was off, while the exchange still serves them (30 days). They
  complete the signal and say nothing about the delay.

**What is decided with it.** After at least 14 days and 200 hours watched from their stamp on:

- If at least 99 % of the ratios appear within five minutes of their stamp, the clock of H18 is confirmed.
- Otherwise H18 assumed data that were not there yet. It is said so in RESULTS.md, and any strategy built on the signal
  must use the delay measured here.
- The live ratios are compared with those of the archive of the same days. If they differ, the archive was revised, and the
  signals that change are counted.

**What it cannot do.** It does not show a gain, however many signals it collects: that would take years (RESULTS.md,
H18). No other threshold, window or coin is chosen from it.

## 10. Candidates

PROTOCOL §35, of 27 December 2026, lets a strategy that the data cannot judge be watched here without being confirmed.
Its conditions, limits and end are fixed there. None is being watched yet. Like H8 (§8), a candidate never counts for §5.
