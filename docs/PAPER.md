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
  through its own dated entry here. H6 has not run, so no strategy is eligible today.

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

`src/paper.py`. The log, `data/paper/control.jsonl`, is the only state: the account is recomputed from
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
- **The comparison of §3 has no code yet.** It needs clean weeks and the archives that cover them.
