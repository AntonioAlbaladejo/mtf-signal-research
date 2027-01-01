# Research protocol

**Date:** 17 October 2026.

These rules take precedence over every other decision in the project. They exist because, with
enough combinations of indicators, parameters, timeframes and assets, **something always looks good
in a backtest**. The best of a thousand noise series looks like a strategy. More data does not fix
that; counting the trials and fixing the rules before looking does.

**Amended 2026-10-19, before any hypothesis was tested:** §5 and §7 replace a null of 1,000
independent random draws with a matched baseline plus a calendar-block bootstrap, and §6 fixes the
cost model. **Amended 2026-10-25, before any hypothesis was tested:** §6 prices slippage at the
minute of each fill instead of at the hour's median, because fills cluster after fast moves, when
the book is thinner. **Amended 2026-10-29, before any trend hypothesis was tested:** §5 matches
the baseline of hypotheses about trend itself without the trend component of R0, which is a rival
trend signal there, and tests the full R0 match as a separate family. **Amended 2026-11-02, before
any portfolio strategy was tested:** §7 replaces the rule on assets for portfolio strategies, whose
per-asset results mostly reflect market direction, with a leave-one-asset-out check and a check on
each liquidity half of the universe. **Amended 2026-12-23, before any index hypothesis was
registered:** for equity indices only, [INDICES.md](INDICES.md) replaces the hold-out of §3, the
execution delay of §4, the costs of §6, the stability rules of §7 and the annualisation of §8.
Nothing changes for crypto. **Amended 2026-12-24, before any single-trade strategy was registered:**
for strategies made of separate trades whose rules include their own trend filter, §5 matches the
baseline on that filter instead of R0, with the same position management, and §7 counts only the
assets with at least 20 signals. **Amended 2026-12-25, before any level map was registered or
measured:** §10 adds the rules for exploratory maps, for changes made before and after a result, for
one trial count across markets and for stopping early. No earlier verdict changes. **Amended
2026-12-25, before any two-venue position was registered:** §6 and §7 add the rules for holding the
same coin on two venues in opposite directions. Nothing changes for other strategies. **Amended
2026-12-25, before any strategy on stock perpetuals was registered and before its power was
computed:** §11 adds the rules for perpetuals on US stocks held while the stock market is closed. **Amended
2026-12-25, before any strategy on weekend gaps was registered and before its power was computed with
these rules:** §12 adds the rules for currency positions held once a week after the reopening. **Amended
2026-12-25, before any strategy on low closes was registered and before its power was computed with
these rules:** §13 adds the rules for stock indices bought at a low close and held for one night. **Amended
2026-12-26, before the power of any of its cells was computed:** §16 adds the rules of a map of effects in every market and the
limits of its validation. §17 to §28 add the rules of later maps and strategies, each before its power was computed. **Amended 2026-12-27:** §35 adds
candidates, strategies watched live without being confirmed, and limits new ideas to those that a small account could trade today. No earlier verdict changes.

---

## 1. Pre-registration

No test runs without a prior entry in [HYPOTHESES.md](HYPOTHESES.md) that states the exact
definition, the null hypothesis, the metric and the decision criterion. That entry is committed
**before** the test runs. Because the repository is public, the commit timestamp is the evidence.

If anything in a definition has to change after the data has been seen, a **new variant** is created
(H1.b, and so on), and it counts as one more trial. The original entry is never edited.

## 2. Trial registry

Every run, including failed and discarded ones, is appended to an append-only registry
(`research/trials`, created in phase 2) with:

- the hypothesis or variant id and the configuration hash;
- the data window, universe and timeframe;
- the number of events or trades, the primary metric and its confidence interval;
- whether the run touched the hold-out.

The total number of trials feeds the **Deflated Sharpe Ratio** and the multiple-testing correction.
A trial that goes unregistered inflates every result.

## 3. Sealed hold-out

- The **most recent 6 months** at the moment the research dataset is frozen (end of phase 1) are
  sealed.
- The data loader **refuses** to serve sealed dates unless called with `unseal_for=<hypothesis>`.
  Every such access is logged in the trial registry, and a second one by the same family is
  refused.
- Each hypothesis family touches the hold-out **once**, at the end, to confirm or reject.
- Everything published after the freeze is, by construction, forward data.
- **Structural reads are allowed.** Universe construction and data-quality checks may read sealed
  dates, because they use only volumes, timestamps and bar consistency, never returns or signals.

## 4. Causality (no look-ahead)

**Time convention:** every bar is indexed by its **close**. An event detected at the close of bar
*t* trades at the **open of bar *t+1***. Forward returns are measured from that open.

- **Multi-timeframe alignment:** a 4h bar that opens at 08:00 becomes available at 12:00. Joins
  across timeframes are *as-of* joins on the close time. Using the still-forming 4h bar at 10:15 is
  the most common bug in these backtests.
- **Pivot confirmation:** a swing high or low exists only from the moment it is confirmed (k bars
  later, or once price reverses by k·ATR). Every pivot stores its `confirmed_at`, and no signal may
  use it earlier. The classic ZigZag repaints; using it without this correction is forbidden.
- **Future-invariance test,** mandatory for every feature and signal: alter the data after *t*,
  recompute, and check that every value up to *t* is unchanged.
- **Point-in-time universe:** use the liquidity ranking as it stood on each date, never today's.

## 5. Null hypotheses

No result is read in isolation. Every signal is compared with:

1. **Matched baseline:** what a random entry would earn with the same asset, timeframe, regime
   (R0, see HYPOTHESES.md), direction and holding period. It is computed exactly, as the mean over
   every eligible bar of that stratum, which is the limit of repeating matched random draws. The
   effect under test is the mean difference between each event and its baseline. Its uncertainty
   comes from §7, not from the spread of random draws.

   **Hypotheses about trend itself** (family B) are the exception. The trend component of R0 is a
   trend signal, so matching on it would remove part of what is being tested. Their primary
   baseline matches on asset, timeframe, R0 volatility tercile, direction and holding period. The
   full R0 match is tested as a separate family, which asks what the signal adds to the regime.

   **Single-trade strategies with their own trend filter** (H14 onwards) are the other exception.
   Their baseline is a random entry with the same asset, direction, trend filter, stop distance in
   ATRs and position management, at any time of the research period at which the asset is in the
   universe. The comparison thus isolates the entry from the filter and from the exits. Path-dependent
   exits have no closed form, so the mean is taken over 100 entries evenly spaced in the stratum.
   The baseline is never restricted to dates near the signal: a random entry placed shortly before
   a signal is conditioned on the price move that produced it.
2. **Unconditional baseline:** the distribution of returns over all bars, plus buy-and-hold.
3. **For hypotheses about levels** (Fibonacci, support/resistance): **arbitrary neighbouring
   levels**. A level working is not enough; it must work better than the levels next to it.

## 6. Costs and simulation

- Results are always reported **gross and net**. Decisions are made on net results.
- **Costs are Hyperliquid's** (FOUNDATIONS D-04):
  - base-tier maker and taker fees;
  - slippage equal to half the spread between Hyperliquid's impact bid and ask prices for that
    symbol at the minute of the fill (the hour's median if that minute is missing), i.e. the
    average fill of a market order of 20,000 USDC on BTC and ETH, 6,000 USDC elsewhere;
  - Hyperliquid's hourly funding.

  Where Hyperliquid has no data (before 2023-05-20, or for a symbol not yet listed), a cost level
  coherent with current conditions is used instead: the symbol's median Hyperliquid slippage, the
  upper quartile across symbols for a symbol never listed, and Binance funding. Results are also
  reported from 2023-05-20 on, where costs are measured for every symbol listed on Hyperliquid.
- **Intrabar ambiguity:** if both the SL and the TP fall inside the same bar, resolve it with
  1-minute data. If it is still ambiguous, assume the **worst case**.
- **Zero-volume bars are untradable.** The archive pads exchange outages with flat zero-volume bars
  (DATA.md §3). No order fills in them, and they do not trigger stops. A position held through one
  is exposed to the jump at the next traded bar.
- **The same coin on two venues in opposite directions** pays the costs of both: each venue's taker
  fee, slippage and funding at its own settlements, and the change in the price gap between them.
  Without order-book history for Binance, its slippage is taken to be Hyperliquid's at the same
  minute, which should overstate it. Returns are over all the capital held on both venues, idle or
  not, and in excess of the 3-month Treasury bill.
- **Cost-model sanity check:** a random-entry strategy must return ≈ −costs. If it returns
  anything else, the cost model is wrong.

## 7. Statistics

- Effects are measured in **volatility units** (return divided by ATR or rolling σ), so that assets
  and periods are comparable.
- **Significance and confidence intervals** come from a **block bootstrap** of the
  event-minus-baseline differences, resampling whole calendar months jointly across assets.
  Events cluster in time and across correlated assets. Treating them as independent, as
  independent random draws do, understates the uncertainty and manufactures discoveries.
- **The bootstrap is itself validated.** On synthetic data without an effect, its p-values must be
  uniform; on synthetic data with a planted effect, it must recover it.
- **From H40 onwards the test is `stats.bootstrap_t`** (added on 29 December 2026). The percentile
  bootstrap used until then rejects up to twice too often when a few months hold most of the events
  ([ENGINE.md](ENGINE.md) §6). The blocks do not change, and power is computed with the same test. No
  entry registered before is touched, H38 included, no past result is computed again and no closed
  idea is reopened: the old test erred towards finding too much, and what it did not find stays so.
- **Multiple comparisons:** the false discovery rate is controlled within each family
  (Benjamini-Hochberg, q = 0.05).
- **Stability:** the sign of the effect must hold in at least 2/3 of the complete years and in at
  least 2/3 of the assets.

  **Portfolio strategies,** which hold one long-short book across assets, are the exception for
  assets. Each leg carries market direction that cancels only across the book, so the contribution
  of one asset mostly reflects the side it held and where the market went, not the signal. They
  keep the rule on years and replace the rule on assets with two checks. The mean net daily return
  must stay positive when the strategy is re-run without each asset in turn, removed from the
  universe with no replacement, so that no single asset carries the result. It must also be
  positive when the strategy runs separately on the more liquid and on the less liquid half of the
  point-in-time universe, each half forming its own positions, so that the result does not rest
  on the assets whose costs are least certain.

  **Single-trade strategies** (H14 onwards) keep both rules, but only assets with at least 20
  signals count for the one on assets. Most of the others have one to five trades, whose sign is
  close to a coin toss.
  **Positions in the same coin on two venues** carry almost no market direction. Their samples are too
  short for a rule on complete years, so at least 2/3 of the complete calendar quarters must be
  positive instead. For assets they follow the rule of portfolio strategies.
- **From H40 onwards every result also shows whether the effect is fading** (added on 30 December
  2026). The rule on years counts signs, so it accepts an effect that shrinks every year as long as it
  stays above zero. A published intraday strategy gains in each of its ten test years while its yearly
  Sharpe ratio falls from about 10-15 until 2019 to under 5 from 2021
  ([Merchant, Levy and Balestriero, 2026](https://arxiv.org/abs/2612.41421), read from Figure 4).
  - **What is shown,** for each cell of a map and for each strategy: the mean effect in the first and in
    the last third of the complete years, each with its 95 % interval, and the mean cost of the same
    trades in the same years. Then, whether the last third covers its own cost. Each third has the whole
    part of a third of the years. With fewer than six complete years, complete quarters are used.
  - **It decides nothing.** No criterion changes, and no hold-out is opened for it. A third of the data
    gives an interval about 1.7 times wider, so a smaller last third is not by itself proof of fading.
  - No entry registered before is touched, H38 included, and no past result is computed again.
- **Validation:** walk-forward for anything with fitted parameters; purged, embargoed
  cross-validation for ML (phase 4).

## 8. Metrics

- **Primary:** Sharpe ratio of daily returns net of costs, annualised with √365.
- **Acceptance gate:** Deflated Sharpe Ratio above 0.95, computed with the actual number of trials.
- **Hard constraints:** maximum drawdown and a minimum number of trades, set per hypothesis.
- **Secondary:** Sortino, Calmar, turnover, average exposure.
- **Horizons and strategies are always compared at equal risk,** with position size set to a
  volatility target. Otherwise, whichever uses the most leverage wins.

## 9. Retraction and stopping rule

- A result that no longer holds when re-measured is **retracted in writing**, with the date and the
  reason. It is never silently deleted.
- If no hypothesis beats its null net of costs by the end of phase 3, that is the project's result
  for that phase. It is documented, and the decision to continue is made then.

## 10. Exploratory maps and the strategies built on them

**A map measures; a strategy trades.** A map asks where price behaves differently from a control,
over a grid of definitions, markets, timeframes and horizons. It has no position management and
no equity curve, and its verdict is never "this makes money". It follows every rule above, plus these:

- **One map, one family.** The whole grid is pre-registered in a single entry before any real level
  is measured: level types, controls, markets, timeframes, horizons, metrics, stability rules and the
  smallest effect that would cover costs. Each cell needs a reason to be there.
- **False discoveries are controlled over all the cells at once** (Benjamini-Hochberg, q = 0.05), not
  per level type or per market. Tests are two-sided: a level that price breaks through counts as much
  as one where it bounces. Every cell is published, including the empty and the contrary ones.
- **Controls are comparable levels** (§5): displaced levels at the same distance from price, with the
  same volatility and background trend. The test is validated on random levels first, and cells
  without power are removed before registration, not after.
- **Three separate answers per cell:** whether the reaction differs from the control, whether it is
  stable, and whether it exceeds costs. Only a cell with all three can feed a strategy.

**From map to strategy.** A map selects, so the data it used can no longer confirm what it selected.
A strategy built on a map is tested only on markets or periods the map did not use. Each new market
gets its own hold-out, sealed before any return is read.

**Before and after a result:**

- **Before registration,** a definition may be adjusted freely while looking only at counts, costs,
  power and examples drawn without the bars that follow. Never at later returns.
- **After a result has been seen,** every adjustment is a new trial. It is registered, it raises the
  bar, and it is confirmed on data not used to choose it.

**One count for every market.** The number of strategy trials (§2, §8) never restarts with a new
market, dataset or batch. The cells of a map are not strategies: the control over the whole grid
accounts for them, and the number of cells is reported next to every strategy built on the map.

**Stopping early.** If it is clear that something cannot work (no power, costs above the plausible
effect, unreliable data), it stops, the reason is written down and the rest goes on. A stop is
recorded like any other outcome.

## 11. Perpetuals on US stocks while the market is closed

This market has existed since 2026, so it has no complete year. These rules replace §3, §6 and §7
where they differ, for this market only. The data and the costs are in [DATA.md](DATA.md) §13.

- **The unit is one closure:** three days or more without a session, from the last real price
  until it returns. A strategy holds one book per closure and has one return for each. The bootstrap
  resamples whole closures, and the Sharpe ratio and its deflation use one observation per closure.
- **Hold-out:** everything from the closure that begins on 2 October 2026. It is counted apart from
  the other markets, and each family opens it once.
- **Only what could be traded counts.** A stock enters if, before the closure, its contract was listed on
  Hyperliquid, at the reduced fee, and if its real price returns on the eve of the next
  session at 20:05 in New York. Signals and returns come from Binance's prices of the same stock.
- **The signal and the entry never share a price.** At least one hour separates them, and each price
  is the average traded over five minutes, not the last trade.
- **Costs, each way:** Hyperliquid's reduced taker fee and 1.5 times the slippage of a 5,000 USD
  market order, measured on its books while the stock market is closed. The margin is there because
  the books have been sampled on few days. Results are also given with 3 times the slippage.
- **Stability:** no rule on years. At least 2/3 of the closures must be positive after costs. The mean
  must stay positive without each stock in turn, without each sector in turn, and in the more
  liquid and the less liquid half of the stocks, each forming its own book.
- **Maximum drawdown** depends on the volatility of the book, so that it does not depend on its size:
  at most the standard deviation of one closure's return times the square root of the number of
  closures. That is the typical size of the whole path of a book without any gain.
- **Power decides registration.** With a third of the move returned, a test with every criterion has to
  pass at least half of the time at the costs above. The figure for a fifth is published with it.
- **Simulated noise must be as large as the real one.** Pairing the moves of one closure with what
  followed another hides the result, but also the fact that a stock with news keeps moving. The
  simulated returns are therefore scaled until their squares, weighted as the book, match the real ones, after
  subtracting what the assumed return itself adds. Squares do not tell a return from a continuation.
  This point was added on the same day, after the first power figures, which it lowers.

**Added on 29 December 2026, before opening any price of the weekends it adds: fourteen earlier closures.** A public copy of
Hyperliquid's history ([Hydromancer Reservoir](https://huggingface.co/datasets/Hydromancer/hyperliquid-reservoir), CC BY 4.0) holds one
picture of each order book per minute since 15 December 2025, with 20 levels a side. It covers the closures from 19 December 2025 to 20
March 2026, which Binance's archive does not serve with 10 stocks. The question is the same: does the test have enough power?

- **What was known when this was written.** The first power, 46 %, and that more closures would raise it (DATA §13). Of these fourteen, the
  number of stocks listed, 10 to 23; which minutes have trades; and, for one of them, that the copy matches the venue's own candles and
  is 31 bp away from Binance in the median stock. No move from one instant to another had been computed.
- **Prices of the fourteen:** the middle between the best bid and ask, averaged over five pictures: the five minutes that end at the
  reference and at the signal, and the five that begin at the entry and at the exit. Few stocks traded in those exact minutes, and a
  trade is not needed to know the price of a book. The 27 later closures keep Binance's prices.
- **Costs of all 41:** the same fee and the same 1.5 times the slippage of a 5,000 USD order, now measured on the books of each closure, as
  the mean of its entry and its exit. It replaces three samples of one holiday. An order that does not fit in the 20 levels pays the
  highest cost measured in that closure. The margin of 1.5 stays, although its reason is weaker now, because lowering it would help.
- **Unchanged:** the rule, the hours, the cap, at least 10 stocks, the criteria, the correction of the noise and the sealed period. The list of
  stocks, their fee and their hours are those of December 2026; whether each already had them a year before is not published.
- **Two rules newer than the first figure apply, and both make it harder:** the next strategy is number 10 (a z of 3.22), and its test is
  `bootstrap_t` over closures (§7).
- **What decides:** 50 % with a third of the move returned, as before. If it is reached, registering the test is proposed to the owner of
  the project. If not, the idea is closed with that figure. No gain, side or relation between a move and what followed it is read.
- **Answer, the same day: closed.** The power is 0 %, because slippage at those weekends was more than three times the one assumed (DATA §13).

## 12. Weekend gaps in currencies

A strategy that trades once a week, for eight hours, in the seven currencies of [DATA.md](DATA.md) §8. These rules
replace §5, §6 and §7 where they differ, for this strategy only. The data and the costs are in DATA §14.

- **The unit is one weekend.** The book has one return for each weekend with some position, and the Sharpe ratio and its
  deflation use one observation for each. The bootstrap resamples them by whole months.
- **Rule, fixed before any gain is read.** The gap goes from the last price before 17:00 on Friday to the first from
  18:05 on Sunday, in New York. If it is over 20 bp, the position is against it, in proportion to its size, in full from 60 bp
  on. It opens at the first price from 19:00 and closes at the first from 3:00 on Monday. Each currency has a seventh of the capital.
- **The signal and the entry never share a price.** A weekend without prices in the last hour of Friday or in the 25 minutes
  after 18:05 is skipped. An order without a price until 20:00 is cancelled. An exit is never dropped: it waits for a price.
- **The gap is measured between mid prices.** The data are bid prices, and the bid also moves when the spread changes. The
  average change between Friday at 17:00 and Sunday at 18:05 is removed for each currency.
- **Costs:** 1.5 times the sum of two commissions and one spread, measured on Sunday from 19:00 by currency and period, on the
  weekends with a large gap if it is wider on them. A position held at 17:00 pays a night of financing. Results are also given with twice those costs.
- **Null:** a mean of zero after costs. Positions go either way against the dollar and last eight hours, so there is no
  market direction or holding premium to match.
- **Every criterion must be met:** a Deflated Sharpe Ratio above 0.95 with the number of trials of every market; a one-sided
  p below 0.05 in the bootstrap; at least 2/3 of the complete years positive; a positive mean from 2013 on, without each
  currency in turn, and without the three best weekends.
- **Maximum drawdown:** as in §11, at most the standard deviation of one weekend's return times the square root of their number.
- **Hold-out:** that of DATA §8, from August 2023 to May 2026, opened once and only if every criterion is met.
- **Power decides registration.** With a third of the gap returned after the entry, a test with every criterion has to pass at least half
  of the time at the costs above. The figures for 28 % and 20 %, and for a smaller return since 2013, are published with it.
- **Simulated noise is the real one with its sign lost.** What followed each gap is kept next to it, with one random sign for all
  the currencies of a weekend. The size of the noise after large gaps is therefore the real one, unlike when weekends are paired at random (§11).

## 13. Stock indices bought at a low close

A long-only strategy that holds an index from one close to the next. These rules replace §5, §6 and §7 where they
differ, for this strategy only. The data are those of [DATA.md](DATA.md) §8, the costs are in DATA §15, and
`src.closes` holds the rule.

- **Rule, fixed before any figure.** Five minutes before the close of its exchange, an index is bought if its price is in the
  lowest 20 % of the range of the session so far. It trades at the first price quoted from four minutes before the close, and
  sells at the same time of the next session unless the signal repeats. No shorts.
- **The signal and the trade never share a price.** A session without prices in those minutes, such as a half day, makes no
  decision, and a position waits for the next one.
- **Eight indices, five bets:** United States (S&P 500, Nasdaq 100), Europe (DAX, CAC 40, FTSE 100), Japan, Hong Kong and
  Australia. The indices of a group that give a signal on the same date share its size.
- **Size:** 40 % of the capital per group at a daily volatility of 1 %, more or less in inverse proportion, and at most
  60 %. The volatility is that of the last 20 nights and ends at the previous session. The whole book never exceeds three times the capital.
- **Nights around an expiry are left out until 2018,** by calendar: the one before and the one after the expiry day, monthly in Paris
  and Hong Kong and quarterly elsewhere. The source has false steps there (DATA §8). They count neither in the volatility nor in the comparison.
- **The unit is one date,** the sum of every index on its local date. The bootstrap resamples whole months.
- **Two nulls:** a mean of zero after costs, and the exact expectation of an entry on a random night: the same positions, each
  earning the mean of all the nights of its index. Stock indices rise, and that is not to be rewarded.
- **The costs that decide are those of futures,** each year with the smallest contract then listed: its fees at today's
  tariff, plus 1.5 times the larger of one tick and the spread measured before the close. A contract gives no cost to the years before it was
  listed. Contracts for difference are published next to it. Futures decide because they existed in every year, their price already includes
  the financing, and a night of a contract for difference pays a charge on top of a wider commission. What they need is more
  capital, which is reported apart.
- **Every criterion must be met:** a Deflated Sharpe Ratio above 0.95 as strategy number 10 (z of 3.22) and a one-sided
  p below 0.05 in the bootstrap, each against both nulls; at least 2/3 of the years 2011 to 2022 positive; and a positive mean without
  each index in turn, since 2016, and without the three best months.
- **Maximum drawdown:** as in §11 and §12, at most the standard deviation of one date's return times the square root of their number.
- **Assumed effect: 10 bp per trade over holding the index,** before costs. The published figure is about 20 bp per trade for the lowest
  10 % of the range in 2013-2026, some 17 over holding. It is lowered twice:
  - *Wider threshold.* If the effect falls in a straight line from the low to the middle of the range, the lowest 20 % earns 15 bp. If it
    exists only in the lowest 10 %, about 8.5. The middle is 12.
  - *Another instrument.* The published figure comes from country funds, more volatile than these indices, many of them listed in New York while
    their market is closed, so part of it may be a late price. Its signal uses the close itself. A fifth less leaves 10.
  - The larger figures from before 2013 are not used, not even for 2011 and 2012.
- **Power decides registration.** With 10 bp and the costs of futures, a test with every criterion has to pass at least half of the
  time. If not, nothing is registered, and neither the threshold nor the costs are changed. The figures for 7, 13 and 17 bp, for
  contracts for difference and for twice the costs are published with it.
- **Simulated nights are the real ones without their mean and with one random sign per date,** common to every index. A night earns 3 bp on average, and one
  after a signal 10 more than that, in proportion to the volatility known beforehand.
- **What was known when this was written:** a rough earlier calculation with five indices, fewer criteria and assumed costs, which gave 73 % at 13 bp and
  23 % at 10 bp with futures, and 24 % and 2 % with contracts for difference. The choice of futures is therefore not blind, and is argued above.

## 14. An exception: one test of a strategy on Japanese payment days

Decided on 25 December 2026 and written on 26 December, before any price of a payment day after 2014 was read.

- **The rule that is set aside.** H22 fixed beforehand that a strategy would follow only if its power reached 50 % at two thirds of the effect measured in
  2003-2014. It reached 25 %, and the line was closed. One strategy is tested all the same. Every other rule stays in force.
- **Why.** That power subtracted what the dollar does on the other days and then subtracted the costs too. A strategy earns the whole move of a payment day and
  pays its costs once. The effect over the other days was 7.8 bp and the whole move 10.9 bp. With two thirds of the second, the same calculation gives 87 %.
- **This was decided after seeing the map.** The flaw in the rule was noticed because the result fell short of it. Had the map passed, nobody would have looked.
  The verdict of H22 does not change, and any result of the strategy is reported next to this paragraph.
- **What keeps the test honest.** The payment days from 2015 on have not been read. The hours, the calendar and the market are those of H22, without any change. The strategy
  counts as trial number 10 of every market.
- **What is asked in exchange.** Of the 10.9 bp, 3.1 were earned on any other day. The strategy must therefore also beat the other days of the same years, before
  costs, and not only zero after costs. If the other days no longer rise, the power falls back to about 25 %.
- **It is no precedent.** It covers one strategy and one run. If it fails, the line is closed with no variants: no other hours, days, filters or currencies. A rule
  that proves too strict in another line is corrected for the next line, not for the one whose result showed it.

## 15. A reversal system on three timeframes

A map (§10) of a complete rule: price turns at a level of the large timeframe, the middle one changes its structure, and
the small one gives the entry after a retracement. H14 bought pullbacks within a trend. This rule trades the turn itself, so it is
another question and not a variant. `src.reversal` holds the rule. Longs are described; shorts are the mirror image.

**These definitions were written on 26 December 2026, before any signal was counted.** Traders describe such rules without
numbers. Each gap below has one definition, taken from the usual practice or from the literature, and no alternatives are tried.

| Style | Large | Middle | Small |
|---|---|---|---|
| `day` | 1 day | 1 hour | 5 minutes |
| `swing` | 1 week | 1 day | 1 hour |

1. **Zone** (large). A level is the price of a confirmed swing of 2 ATR(14), high or low, that has another within half an ATR, both within the last 250
   bars. The zone reaches half an ATR to each side of the level. Two touches are the least that practice accepts, and a broken
   resistance counts as support. Lo, Mamaysky and Wang (2000) accept two tops within 1.5 % of their mean, which is about half of a stock's daily range.
2. **Arrival** (large). The close of three bars ago was above the zone, and one of the last three bars has entered it.
3. **Slowdown** (large). The body of a bar over its range, averaged over the last three bars, is below its average over the ten before them.
4. **Not broken** (large). The zone is lost once a bar closes below it and the next one closes lower still.
5. **Life of the idea.** Points 1 to 4 give a direction for the next three bars of the large timeframe. The entry has to come within them.
6. **Change of structure** (middle). The structure turns up with a close above both the last swing high and the EMA of 50, and down with one below both the last
   swing low and that average. It keeps its direction until it turns. Only a turn from down to up counts. Here a swing is Williams' (1995) fractal: a high above
   those of the two bars before and the two after, known when the second has closed.
7. **Impulse** (middle). It runs from the lowest low since the structure had turned down to the highest high reached, once two bars have closed after that one.
8. **Retracement.** At least 1/3 of the impulse. Beyond 3/4 the idea is dropped.
9. **Entry** (small). After the retracement, a bar closes above the EMA of 50 with the one before not above it, and the next bar closes higher still.
   The order is filled at the first price after that close. There is one entry per impulse.
10. **Pivots.** There is no entry if a pivot of the previous large bar (P, R1 or R2 for a long) lies between the price and the end of the impulse.
11. **Stop.** At 0.618 of the impulse if the retracement has not reached it, and at 0.75 if it has.
12. **Two exits,** on the same entries:
    - `whole`: everything at the end of the impulse.
    - `parts`: half there; a quarter at 1.618 times the impulse, measured from the end of the retracement; and a quarter
      at the first small bar that closes below its EMA of 50 after the first half was closed. The stop does not move.
    - A position still open after 20 large bars is closed. This is only a technical limit.

**Markets and periods.** Crypto, the point-in-time top 10, until 31 December 2022. The seven currencies, gold, silver and
eight indices of [DATA.md](DATA.md) §8, until 31 December 2014. Everything later stays unread, to confirm whatever this map
selects. Oil is left out: its series jumps between expiries without saying when (DATA §8).

**Changed once, on the same day,** after looking at counts, costs and six examples cut at the signal, and before any return. Points 6 and 7 first took every close above
the last swing high and the average, and measured the impulse from the lowest low since that swing. The examples showed that most of those breaks came when the
middle timeframe had already turned, so they were continuations with a fragment of the impulse, and not the change of structure the rule describes.

**Before registration** only counts, costs, power and examples cut at the signal are looked at. The detector and the exits are validated on
series that keep the size of every real minute and draw its sign at random. Nothing can be predicted in them, so both exits must earn zero before costs.

## 16. A map of effects in every market

Written on 26 December 2026, before the power of any cell was computed. Until now an idea was closed when it could not be confirmed as a strategy. This map asks
less: does the effect exist, is it stable, does it pay its costs? It follows §10. Two entries are registered, each with its own correction: **prices** (trend, levels, setups,
figures and gaps) and **dates** (hours, months, carry and positions). `src.cells` holds the list of cells, their data and their power.

**What is read.** One cut for each kind of data, fixed here. Everything after it is left for the strategies, and no hold-out is opened.

| Data | The map reads | Left unread by it | Share left |
|---|---|---|---|
| Currencies by the minute (DATA §8) | 2003-2014 | 2015 to February 2023 | 40 % |
| Indices by the minute | 2011-2014 | The same | 67 % |
| Gold and silver by the minute | 2010-2014 | The same | 62 % |
| Crypto, point-in-time top 10 | 2020-2022 | 2023 to March 2026 | 52 % |
| Daily currencies, bonds, stocks and energy (DATA §12) | March 1973 to 1997 | 1998 to February 2023 | 50 % |
| US stocks (INDICES §2) | July 1926 to 1974 | 1975 to March 2026 | 51 % |

The currencies are the exception to leaving at least half: H17, H22 and H24 have already read up to 2014, so an earlier cut would protect little.

**What earlier work has read of those data.** "Unread by the map" is not the same as never read:

| Test | Read |
|---|---|
| H17 | Moves of 4 and 24 hours after touching a level: crypto until March 2026, currencies until 2014 |
| H1 to H8, H14 to H16, H18, H19 | Crypto before its hold-out. For crypto, the years after 2022 are unread only by the new definitions |
| H20 | US stocks, the 10-year note and VIX futures, 1997 to February 2023, around rebalancing dates |
| H21 | Currencies from Sunday to Monday, 2003 to February 2023 |
| H22 | USDJPY from 3:00 to 12:00 in Tokyo, 2003-2014 |
| H24 | A reversal system: crypto until 2022, and currencies, indices, gold and silver until 2014 |

**One yardstick:**

- **Effect:** the mean of the events less that of a comparable control, before costs, in units of volatility known beforehand and in basis points. Setups, figures and
  plays are measured in R, what is risked between the entry and the stop, with one exit fixed in advance, against random entries in the same market and direction with the same stop,
  objective and time limit. The exit is therefore on both sides, and what is measured is the entry.
- **Control:** for levels, displaced levels (§5). For dates, the other days of the same year. For a position that is always held, the average position of the same market. For two opposite
  positions on the same day, zero.
- **Interval:** bootstrap by calendar months, all markets together, 10,000 resamples. Cells about dates also need the p-value of random dates, as in H22, and the larger one counts.
- **Discovery:** two-sided, Benjamini-Hochberg at 0.05 over all the cells of the entry.
- **Stability:** the same sign in at least 2/3 of the complete years, or of the half-years if there are fewer than six, and in 2/3 of the markets with 20 events or more.
- **Costs:** the round trip of each market (DATA §8, §11, §12; Hyperliquid in crypto). It pays if the effect and the plain mean of the events are both larger.
- **Answers:** `effect and pays`, `effect that does not pay`, `nothing seen` (always with the largest effect that the interval admits) or `cannot be known`.

**Definitions.** One for each cell, taken from the literature or from code that already exists. No alternative is tried.

**Power decides what is registered.** A cell enters if it would find a realistic effect at least 80 % of the time, at the strictest level of its entry: 0.05 / 40 in prices and 0.05 / 12 in
dates, two-sided. Those numbers of cells are maximums, fixed now. A cell that does not reach it is not run. It is published as `cannot be known`, with the years it would need.
Neither the size assumed, nor the cut, nor the definition is changed afterwards to make a cell enter.

**How many cells fit.** With 40 cells the smallest effect that can be found is 5 % larger than with 20, and with 100, 12 % larger. The bar rises slowly; what each cell adds
is another chance of a false discovery to explain. Prices have 40 places: 16 for trend, levels, setups and gaps, and **24 for classical figures and one discretionary play**, six
definitions in four groups (crypto, currencies, indices, metals). If more qualify, those with the least power are left out.

**Realistic effect,** by this order:

1. Two thirds of the published figure, before costs.
2. In setups, figures and plays, 0.2 R, a third of what users of such rules report (DATA §18).
3. Without either, twice the cost of a round trip, as in H17.

| Cell | Definition | Published | Assumed |
|---|---|---|---|
| `trend` | Sign of the excess return of the last 252 sessions, decided at the end of the month, held for the next one from a session later, at equal risk. Nineteen markets together, and each class apart | Sharpe ratio of 0.4 per market (§12 of DATA) | 0.27 per market |
| `level` | `swing` and `channel` of H17, 4 bars of 1h, in indices and in metals | None | Twice the cost |
| `pullback`, `retest`, `trap` | H14 to H16 as they were, in currencies, indices and metals | None | 0.2 R |
| Figures and play | §17; the cells with power are in DATA §20 | None | 0.2 R |
| `weekend_gap` | H21 as it was, in gold and silver | A third of the gap (§12) | A third |
| `opening_gap` | Indices: from the last price of a session to the first of the next. If it is over a quarter of the ATR(14, 1d), against it, from 5 minutes after the opening to 5 before the close | None | Twice the cost |
| `low_close` | §13 as it was, in indices | 17 bp a night over holding | 10 bp (§13) |
| `turn` | US stocks: last session of the month and first three of the next, against the other days | About 41 bp over any other four days (Lakonishok and Smidt, 1897-1986) | 27 bp |
| `half_hour` | Sign of the return from the previous close to 30 minutes before the close, held until the close. Seventeen markets together | Sharpe ratio of 1.73 in indices, 1.42 in commodities, 0.87 in currencies ([Baltussen and others](https://www3.nd.edu/~zda/intramom.pdf), Table 6) | Two thirds |
| `hours_currencies` | EURUSD, GBPUSD, USDCHF: against the European currency from 2:00 to 8:00 in New York, for it from 8:00 to 16:00 | 7.3, 6.5 and 7.3 bp a day, both parts (Breedon and Ranaldo) | Two thirds |
| `hours_gold` | Against gold from 2:00 to 11:00 in New York, for it until 2:00 | 8.9 bp a day, 2013-2018 | 5.9 bp |
| `month_end_bonds` | §11 of DATA: three sessions before the last of the month to the last, four countries | Sharpe ratio of 0.88 | 0.59 per country |
| `carry` | Currencies and bonds, weights by rank as in DATA §12 | 0.68 and 0.52 | 0.45 and 0.35 |
| `bitcoin_hours` | Bitcoin from 21:00 to 23:00 UTC | 33 % a year ([Quantpedia](https://quantpedia.com/are-there-seasonal-intraday-or-overnight-anomalies-in-bitcoin/), 2015-2022) | 6 bp a day |
| `summer` | US stocks, November to April less May to October | 11 points a year (Bouman and Jacobsen, 1970-1998) | 7.3 points |
| `night` | Indices, from close to opening less from opening to close | 1 to 2 bp a night (recalled, not checked) | 2 bp |
| `positions` | Against the extreme positions of speculators in the weekly report of the CFTC | Contradictory | A Sharpe ratio of 0.4, generous |

The turn of the month was recalled as 0.47 % against 0.06 %. What was checked is that those four days account for the whole gain of the index in 1897-1986, which agrees with it.

**Two changes that the new markets force on H14 to H16,** and no more:

- These data have no volume, and the zone of the impulse is where most volume traded. Each quoted minute counts as one unit instead, so it is where price spent most time.
- Stops under 0.8 % were skipped because a round trip costs about 0.1 % in crypto. The same rule here is eight times the round trip of each market.

**False steps of the indices.** Until 2018 the quotes jump at each expiry (DATA §8). An event whose window crosses one, by calendar (`src.closes.expiries`), is dropped.

**Figures and play.** The counts choose one timeframe for all of them, 4h if at least half of the 24 cells have power there, and 1h if not. A definition without power in any group alone becomes
one cell with all the groups together. If that is not enough either, it cannot be known.

**Validation before each run.** At least 200 maps without any effect, on random dates, levels or signs. At most 12 % of false alarms at 5 % in the worst cell. For all the cells
together and for the share of maps with a discovery, the limit is 5 % plus 1.64 standard errors of a 5 % share with that number of maps: 7.5 % with 200 and 5.8 % with 2,000. A fixed 6 %, used until now, rejects a correct
test one time in four with 200 maps. This applies from here on. It does not reopen H23.

**From H40 onwards the number of maps is not fixed** (added on 29 December 2026). With 200 maps and a limit of 7.5 %, a test that really gives 7.5 % of false alarms passes 57 % of the time. Maps are now drawn until `stats.sequential` decides between 5 % and 7.5 %, with at most 6,000:

- It runs twice on the same maps: on whether each map has any discovery, and on whether one of its cells has p below 0.05, taking the cells in turn, one per map. With a single cell both are the same, and it runs once.
- **It passes if both do.** Without a decision after 6,000 maps it does not pass.
- The worst cell keeps its limit of 12 %, over all the maps read and never fewer than 200.
- The order of the maps is fixed by the seed, and the validation is logged once, as until now.

## 17. Classical figures and one discretionary play

Written on 26 December 2026, **before any signal was counted.** These are the six definitions that §16 left open, and `src.figures` holds them. Shapes come from Lo, Mamaysky and Wang (2000), and what they do
not say (when a figure is confirmed, and for how long it waits) from [Chang and Osler](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr4.pdf) (1995, published in 1999). Where neither says anything, the usual practice of
chartists is written down once. No alternative is tried. Longs are described; shorts are the mirror image.

**Common to the five figures,** all on one timeframe:

- **Points:** swings of 2 ATR(14), as in H2, used once they are confirmed. E1 to E5 are the last five in a row.
- **Alike:** two prices are alike if they are at most 1 ATR apart. Lo, Mamaysky and Wang accept 1.5 % on each side of the mean, about half of a stock's daily range (§15). A percentage would mean something else in each market.
- **Signal:** the first close beyond the line, once the last point is confirmed. The entry is the first price after it.
- **Waiting time:** as long as the figure lasted, counted from its last point (Chang and Osler). A figure is dropped before if price reaches its stop, or if a bar closes beyond the opposite line where there is one.
- **Stop:** a quarter of an ATR beyond the last low, or beyond the lowest one in `double`. **Objective:** the height of the figure, from the line where it breaks.
- **Limit:** 60 bars. One signal per figure, bar and side: the one with the closest stop.

| Figure | Shape, for a long | Line | Height |
|---|---|---|---|
| `head_shoulders` | E1, E3 and E5 are lows. E3 is the lowest. E1 is like E5, and E2 like E4 | Through E2 and E4 | From the head to the line |
| `double` | Two consecutive lows that are alike, more than 22 bars apart. If the one before is also alike, it is a triple bottom, the same cell | The highest high between them | From the lowest low to the line |
| `triangle` | Five swings with falling highs and rising lows | Through the last two highs, before the lines meet | Between E1 and E2 |
| `wedge` | Four swings. Both lines fall, and the distance between them at the last swing is under 3/4 of that at the first | Through both highs, before the lines meet | The objective is the highest high of the wedge, where it starts |
| `flag` | A pole of at least 3 ATR from the last swing low. Then four swings of 1 ATR, the first at the end of the pole. The upper line does not rise, the lines do not open (same 3/4), at most half of the pole is given back, and it breaks within 15 bars | Through both highs | The length of the pole |

- **Flags use smaller swings** because practice wants them shorter than three weeks of daily bars, and four swings of 2 ATR seldom fit in 15 bars.
- **Channels** have no cell of their own. A small one after a pole is a flag, and touches of the sides of a large one are `level channel` (§16).
- Chang and Osler also ask for an earlier trend and for shoulders at similar distances in time. Lo, Mamaysky and Wang do not, and their shape is the one used.
- **Kept as description, not as cells:** the slope of the neckline, whether a `double` has two or three lows, and how far along its triangle a break comes.

**The play** (`play`) uses the daily and the 1h charts whatever the timeframe of the figures:

1. **Impulse:** from a confirmed daily swing low, not lost since, to the highest high after it, at least 3 ATR(1d). If several lows fit all the points, the latest.
2. **Base:** inside the impulse, a sideways stretch of at least 5 days that price left upwards, as in H17 (`src.levels.bases`).
3. **Retracement:** its lowest low gives back between 1/3 and 2/3 of the impulse, reaches the ceiling of the base and does not lose its floor.
4. **Slowdown:** from the top to that low, price moves at half the speed of the impulse or less.
5. **Entry:** on 1h swings of 2 ATR, a high and then a higher low after that lowest low, and a close above that high.
6. **Stop:** a quarter of an ATR(1d) below the floor of the base. **Objective:** the top of the impulse, at least twice the risk away. **Limit:** 60 days. One signal per impulse and base.

**Changed once, on the same day,** after its counts and before any return. Point 1 took only the last confirmed daily low. The base usually leaves one of its own, and so does a slow retracement, so the
impulse was measured from the middle of the move, and points 2 and 4 excluded what they describe. It gave one signal in every market together, and gives 37 now. Neither is near the 828 that its power needs,
so the change does not make it enter the map (§16).

**For all six:**

- A stop closer than eight round trips is skipped, as in §16 (0.8 % in crypto).
- **Indices:** a signal is dropped if a session of expiry lies between the first point of the figure and the limit of the trade, or next to either. The calendar is known beforehand. Paris and Hong Kong expire every month, so they will give few or none.
- A signal whose limit falls after the end of the map's data is dropped.

**Before registration** only counts, costs, power and examples cut at the signal are looked at. The detectors and the exit are validated on series that keep the size of every real minute and draw its sign at random (§15).

## 18. The forecasts of a public market commentator

**Question:** does a commentator who publishes technical analysis of crypto call the market better than the same bets placed on ordinary days? This section fixes how forecasts are written down. The test is registered apart,
before any price is opened. The transcripts and the quotes stay private; only counts and aggregate results are published.

**Sample.** About 300 videos on the market, from 2021 to March 2026: a random order within each year, drawn from the titles before anything was read. Videos with fewer than 15 technical words per 1,000, or without a
transcript, are skipped and the next one takes their place. Four videos used to rehearse the method are out. Videos published from now on are written down in the same way before their terms end, and kept apart.

**No price is opened until the list is complete.** Whoever reads may remember what the market did. So the literal quote decides, never what happened later, and a doubt about the direction is written as `ambiguous`.

**What counts as a forecast.** A sentence about the future price of a named asset, with a direction, a level or a range, that he presents as what he expects. Each entry has the video, minute, literal quote, asset, kind,
level, term, where the term comes from, and how sure he sounds.

| Kind | It is right if |
|---|---|
| `up`, `down` | At the end of the term, price is above or below the first price after publication |
| `touch` | Price trades at the level within the term |
| `break_up`, `break_down` | A daily close (UTC) beyond the level within the term |
| `hold_above`, `hold_below` | No daily close beyond the level within the term |
| `range` | Every daily close of the term lies between both levels. If he gives none, they are the high and the low of the days before publication, as many as the term has |
| `first` | Price trades at the first level before the second, within the term. If it trades at neither, it is wrong |
| `ambiguous` | Never scored, only counted |

**Terms.** His own if he gives a date or a number. Otherwise the phrase fixes it:

| Phrase | Term |
|---|---|
| Today, next hours | 1 day |
| This week, next days | 7 days |
| Next weeks, short term | 28 days |
| Next months, medium term | 91 days |
| Next years, long term | 365 days |
| This month, this year, a named month | The end of it |
| "Three or four weeks" | The longer one |
| None | 28 days, marked `none` |

A phrase counts if it goes with the forecast, even if it comes a few sentences away. The timeframe of a chart is not a term. Entries marked `none` are reported apart and are not part of the main question, because the term is ours.

**Conditions.** "If it breaks X, it goes to Y" is one forecast with a condition: a daily close beyond X, unless he asks only for a touch. It has the same term to happen as the forecast, which starts at that close
with a term of its own. If the condition is not met it is void: neither right nor wrong. When he gives both branches, both are written, each with its condition. A condition without a level that can be
checked is `ambiguous`.

**What is left out:**

- Descriptions of the past, lessons and invented examples, and other people's opinions unless he adopts them.
- Mere possibilities ("it could go up or down") with no preference, and levels to watch with nothing expected at them.
- Plans for a trade ("I would buy here"), unless he also says what price will do.
- "If it breaks, it is bullish", with no direction or level that follows for price.

**One claim, one entry.** A direction and its objective are one forecast, the objective. A claim repeated in the same video is written once, with its most concrete quote. A path of several steps gives one entry
per step only if each has its own level or term.

**How sure:** `high` ("it will", "no doubt"), `medium` ("I think", "I expect", "most likely") or `low` ("I lean towards", "it might, and I prefer it").

**Levels** are written as said, in full units (45 thousand is 45,000). A figure garbled by the transcript is corrected only if the same video makes it clear, never from memory. If not, the entry is `ambiguous`.
A price area is written with both ends: a `touch` needs the near one, and a break the far one. A level that price has already passed at publication makes the entry void.

**Levels named without a number** (added on 2026-12-26, with 130 videos read and no price opened). They were written down by name and mean the following:

| As he says it | Level |
|---|---|
| A moving average of N days or weeks | The simple mean of the last N closes, in UTC days or in weeks that end on Sunday. It moves: each day uses the closes known when it starts |
| The all-time high | The highest price before publication |
| The high or the low of a year | That of the year up to publication |
| The recent or previous low | The lowest price of the 91 days before publication |
| A rise or a fall in per cent | From the first price after publication. From the highest price before it if he measures from the high or calls it a pullback |

If the market has no public price for the asset, or not enough history for the average, the entry is counted and not scored.

**Agreement.** Twenty videos of the sample, drawn at random with a fixed seed, are read again without seeing the first list. Two entries agree if they share the asset, the direction, the kind and the condition, their levels are
within 2 % and their terms are the same. Agreement is twice the shared entries over the total of both lists. It is also given for asset and direction alone. If this second figure is under two thirds, the
rules are not precise enough: they are rewritten and the videos are read again, before any price is opened.

**Freezing.** When the list is complete, its counts and its SHA-256 hash are committed here. Only then can the test be registered.

**List closed on 2026-12-28,** with no price opened. It has 635 forecasts from 273 of the 300 videos read; the other 27 forecast nothing that can be checked.

| | Forecasts |
|---|---|
| Main question: with a term, and not ambiguous | 185, from 123 videos |
| No term given (28 days by the rule), and not ambiguous | 351 |
| Ambiguous: counted, not scored | 99 |
| **Total** | **635** |

By kind, 212 touch a level, 142 go down, 110 go up, 56 break or hold a level, 15 are ranges and one is about which level comes first. 298 are about Bitcoin, and 52 carry a condition. SHA-256 of the list:
`f8a9a6b3d5c5f7ad40aef4ffa638503abeb104205797dfe05f290d28792ef278`.

The two readings agree on asset and direction in 83 % of the entries, above the minimum of two thirds, and on everything in 65 % (44 and 48 entries). Two limits: the twenty videos were drawn from the first 82, not
from the whole sample, and both readings are by the same reader. The figure shows that the rules are clear, not that anyone else would write the same list. The reader may also remember what price did on some of those dates,
which is why each entry keeps its literal quote and its minute.

**Outcome, 28 December 2026.** The validation passed and H37 ran once: 50.8 % of 128 forecasts came true, against 51.4 % for the same bets on days of similar volatility ([RESULTS.md](RESULTS.md)). The line is closed.

## 19. Shares of blank-check companies below the cash held for them

A blank-check company (SPAC) keeps about 10 dollars a share in Treasury bills until it buys a business or dissolves. Before either, and
whenever it asks for more time, a shareholder can take that share of the cash instead. A share bought for less earns the difference
if it is held until then. These rules replace §5, §6 and §7 where they differ, for this strategy only. The data are those of
DATA §21, read by `src.spacs`. Written before any price was compared with the cash held.

- **What is bought.** The ordinary share, not the unit, the warrant or the right, from the day after its first price until the merger closes, the company
  leaves its exchange or the listing passes 36 months.
- **Cash per share, as known on the day:** the last balance already filed with the SEC. It is the value of the shares that can be
  redeemed divided by their number; failing that, from September 2021, the trust divided by those shares; failing that, the redemption price
  stated in the filing. Figures outside 9.70 to 12.50 dollars are not used. Interest earned since that balance is not counted.
- **Term:** 24 months from the listing, and never less than 6 months ahead. The real deadline of each company is in its text and is
  not read.
- **Two corrections after a first look at prices, both of fact:** the date above said April 2021, but companies counted every public share as redeemable only from
  their balances of September 2021, and before that the division gives 11 dollars and more. And no figure may exceed 10.35 dollars at the listing, growing 6 % a year. Both remove
  false signals.
- **Signal, fixed before any figure:** the price is at least 0.5 % below that cash, and the difference divided by the term is at least 2 %
  a year. The cash earns about the bill, so that is the excess over bills on paper.
- **Book:** the positions of a month are the companies with a signal in it. A position stays until its term ends. Equal parts,
  at most 5 % of the capital each, and the rest in bills. The unit is one month.
- **Null:** the 3-month Treasury bill.
- **Assumed effect:** two thirds of the difference, spread over the term, less 21 % of the bill rate for the taxes that a
  company pays on its interest, less the cost of one purchase. The third that is lost stands for prices that are only noise and for
  redemptions that come late. A rise on the announcement of a merger is not counted, nor is a fund that loses money.
- **Cost of a purchase:** half of the spread, estimated from the reversal of prices on consecutive days (Roll) and never under 2 cents, plus half a
  cent of commission. A redemption is taken as free, which is not checked.
- **Noise:** the real monthly changes of the prices of those positions, less their mean, with one random sign per month common to every company.
- **Every criterion must be met:** a Deflated Sharpe Ratio above 0.95 as strategy number 10 (z of 3.22) and a one-sided p below 0.05 in the
  bootstrap by quarters, both over bills; at least 2/3 of the years with positions positive; a positive mean without the three best
  months and without the best year; and a maximum drawdown of at most the standard deviation of a month times the square root of the number of months.
- **Power decides.** With the assumed effect, a test with every criterion has to pass at least half of the time. If not, nothing is
  registered, and neither the thresholds nor the costs are changed.
- **Sealed: from 1 January 2024.** After that date only structure is read: how many companies and days have a price. The signals, the noise
  and the costs use 2011 to 2023.
- **Outcome, 26 December 2026: not registered.** The power is 3 %, and 41 % in the most favourable case examined (DATA §21).

## 20. Shares bought by their own insiders

Officers and directors must declare within two business days what they buy of their own company. The question is whether those shares rise more than similar ones after the
declaration is public. It is a map (§10), not a strategy. `src.stocks` holds the prices, and `src.insiders` the purchases, the controls, the costs and the power. **Written on 26 December
2026, after looking at counts, costs and shares that no insider bought, and before the noise, the gain or the power of the purchases was computed.**

- **Purchase.** Form 4, not an amendment, with trades of code P (open market) that acquire shares outright, by an officer or a director. All of one form add up to 10,000 dollars or more, at
  a mean price of 2 dollars or more, declared within three weekdays of the trade. The same trade declared by two people, such as a fund and its director, counts once.
- **Four cells:** two signals by two terms, 30 and 91 days.
  - `any`: the first purchase of a company after more than 30 days without one.
  - `together`: the day on which a second person has bought within 30 days, after more than 30 days without that situation.
- **Entry:** the first close at least one session after the day of the form, if there is one within 10 days. A form can arrive in the evening, after the close.
- **Exit:** the first close at or after the end of the term, within 14 days. **A share without one is closed at its last price before the end of the term,** and with no price at
  all after the entry it counts as no gain. A purchase by another company usually ends near that price; a failure can end lower, so the map also gives its result with a loss of
  everything for shares that stop below 1 dollar.
- **Gain:** without dividends, corrected for splits, and at most 100 %, for purchases and controls alike.
- **First control:** the mean of the shares with a price on the same session and in the same fifth of the gain of the last three months, third of price and fifth of size, or without a known
  size. None has had a purchase in the last 91 days. At least five are needed.
- **Second control:** a price exists only on days with a fail to deliver. Shares that have one nearly every day do much worse later, and those that insiders buy have fewer. So the mean gain over the
  first control of the other shares of that month with a price as often (five groups) and as recent (three groups) is also taken away.
- **What the controls leave** in shares that nobody bought, weighted like the purchases, is 2.5 bp in one month and 5.8 bp in three (DATA §22). The null is that figure, not zero.
- **Test:** two-sided bootstrap of the mean, by calendar months for 30 days and by quarters for 91, Benjamini-Hochberg over the cells registered. Stability as in §16, by years.
- **Assumed effect:** two thirds of 42 bp a month, 28 bp in one month and 84 bp in three. Jeng, Metrick and Zeckhauser find 50 to 67 bp a month over six months in
  [the revision of their paper that was read](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2014/04/9919.pdf), and about 40 in the
  [first one](https://www.nber.org/papers/w6913). A quarter comes in the first five days, before a follower can buy. Without it, their
  300 bp in six months leave 39 a month. Their portfolio weights each purchase by its dollars and starts at the trade, in 1975-1996. Most of what is left comes in the first month, so 28 bp may be low for that term; it
  is not raised.
- **Costs:** the round trip of each group of price and size, the larger of two estimates of the spread, plus one cent a share of commission. An effect pays if it is above their mean over the purchases of the cell.
- **Power decides.** A cell is registered if it finds the assumed effect at least 80 % of the time at 0.05 / 4, two-sided. If none does, the idea is closed. Nothing above changes afterwards to make one enter.
- **What is read.** The map: purchases from October 2009 and prices until the end of 2016. **2017 to 2023 is left for a strategy,** and `load()` does not give it unless asked. **From 1 January 2024
  it is sealed:** `load()` refuses. After each cut only counts are read.
- **Outcome, 26 December 2026:** the two cells of 91 days have a power of 95 % (`any`) and 86 % (`together`) and go to registration. Those of 30 days have 72 % and 28 % and are not run (DATA §22).
- **Later that day:** the validation on random shares failed, with 9.5 % of false alarms against a limit of 7.5 %. The map was neither registered nor run ([RESULTS.md](RESULTS.md), H26).

## 21. Published effects in stocks, after their publication

Seven signals are said to separate shares that do well from shares that do badly. The question is whether anything is left of them **after they were published**, for someone who only buys the good group. It is a map (§10),
not a strategy. `src.factors` holds the data, the costs and the power. **Written on 26 December 2026, before the power, the costs of the book or any mean of these portfolios was computed.** An earlier look
measured only their noise, without mean or sign, up to 2023.

- **Data.** Monthly portfolios by size and signal of the [French library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), US stocks, weighted by market value, with the companies that disappeared. Its
  licence does not allow redistribution, so neither the files nor any series from them is published.
- **Gain of a signal in a month:** the return of the good group less the mean of all the groups of its size, averaged over the three largest fifths of size. Nothing is sold short.
- **Each signal counts from the January after its publication:**

| Signal | Good group | Published by | Sample of the study | Counts from |
|---|---|---|---|---|
| `value` | High book value over price | [Fama and French, June 1992](https://doi.org/10.2307/2329112) | July 1963 to 1990 | 1993 |
| `momentum` | High return of the last year without the last month | [Jegadeesh and Titman, March 1993](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x) | 1965 to 1989 | 1994 |
| `accruals` | Profits that are cash | [Sloan, July 1996](https://doi.org/10.2308/tar-9608042309) | July 1963 to 1991 | 1997 |
| `volatility` | Low variance of daily returns | [Ang and others, February 2006](https://doi.org/10.1111/j.1540-6261.2006.00836.x) | July 1963 to 2000 | 2007 |
| `issuance` | Buys back its own shares | [Pontiff and Woodgate, April 2008](https://doi.org/10.1111/j.1540-6261.2008.01335.x) | 1970 to 2003 | 2009 |
| `investment` | Low growth of assets | [Cooper, Gulen and Schill, August 2008](https://doi.org/10.1111/j.1540-6261.2008.01370.x) | July 1968 to June 2003 | 2009 |
| `profitability` | High profit over book value | [Novy-Marx, April 2013](https://doi.org/10.1016/j.jfineco.2013.01.003) | July 1963 to 2010 | 2014 |

  The definitions are those of the library, close to those of the studies but not equal. Its profitability is the one of Fama and French (2015), and its volatility is total, not idiosyncratic.
- **Main cell, `together`:** the mean of the signals that count in each month, each weighted by the inverse of the deviation of its gain from July 1963 to the December before it starts to count. The weights never change afterwards. It starts in
  January 1994, the first month with two signals.
- **Other cells:** each signal alone, only if it has power. At most four cells in all, those with the most power, and the main one always goes first.
- **Test:** two-sided bootstrap of the mean, by calendar months and by quarters; the larger p-value counts. Benjamini-Hochberg over the cells registered.
- **Stability:** positive in two thirds of the complete years. In `together`, also in two thirds of the signals, each over its own months.
- **Assumed effect:** two thirds (§16) of the mean gain of the signal in the library **during the sample of its own study**, which ends before the signal counts. The figures of large companies in Fama and French (2008) are given next to it as a check and
  decide nothing. Power is also given with 42 %, since [McLean and Pontiff](https://doi.org/10.1111/jofi.12365) find 58 % less after publication.
- **Costs.** There are two ways to own the good group, and the dearer one decides.
  - *Buying the shares:* the monthly turnover of each side in [Novy-Marx and Velikov](https://doi.org/10.1093/rfs/hhv063) (Table 3) times 26 bp, the highest round trip of companies over 2 billion in DATA §22. The turnover of the control is taken as zero.
  - *Buying a fund:* the same trading, which a fund also pays and its fee does not include, plus the fee of a fund of one signal over that of an ordinary one.
- **It pays** if the gain is above that cost. **It must also beat the whole market:** three sizes in equal parts are not the market, so the mean of the good groups less the return of all US shares weighted by value, after
  costs, has to be positive. No significance is asked there, because the difference in size adds noise that has nothing to do with the signals.
- **Power decides.** A cell is registered if it finds the assumed effect at least 80 % of the time at 0.05 / 4, two-sided. If `together` does not, the idea is closed. Nothing above changes afterwards to make it enter.
- **What is read.** The United States until December 2023. **From January 2024 it is sealed,** and so is everything outside the United States: Europe, Japan and Asia Pacific without Japan, kept for a strategy. The code refuses both.

**The strategy that would follow,** fixed here only to know its power. Four signals exist outside the United States: `value`, `momentum`, `investment` and `profitability`. One book with the twelve pairs of region and signal, 1991-2023, built in the
same way. Weights by the inverse of the deviation of the months before each January, and equal until there are 36. Costs with twice the round trip, since none was measured there. It has to meet all of these:

- deflated Sharpe ratio above 0.95 as trial 10, and bootstrap p-value below 0.05, after costs;
- positive in two thirds of the years, without each region, without each signal, without its three best months and with costs and a half;
- positive over an ordinary fund of the same three regions;
- positive in the months after the publication of each signal, because earlier ones cannot be earned any more;
- a drawdown no larger than its deviation times the square root of its months.

**Those regions are the first hold-out of [INDICES.md](INDICES.md) §4,** opened once per family. What is read here is only the noise of differences between portfolios, with the mean taken away before anything else is computed. That goes beyond the structural reads
allowed there, and is written down as an exception. The strategy would be the single opening of this family.

**Outcome, 26 December 2026:** `together` has a power of 84 % and goes to registration, alone. The seven signals by themselves have between 0 and 39 % and are not run (DATA §23).

**Validation,** fixed on 26 December 2026 before it ran. The good group of each signal is replaced with one drawn at random, the same in the three sizes, after taking away the mean of each group so that no effect is left. 2,000 maps for
each of two draws, with 2,000 resamples, and both have to pass:

- **A new group every quarter:** at most 5.8 % of the maps with p below 0.05 (§16). With one cell, this is also the share of maps with a discovery.
- **A new group every year, in July:** at most 12 %, the limit of §16 for the worst cell. It checks whether gains depend on each other beyond a quarter.

The reason for two limits is the lesson of H26: all the maps share one history, and with it one luck. It was measured before running, on 300 false histories where the sign of each quarter is random. A correct test rejects 4.8 % of the time with
yearly groups, but between 2.1 and 8.9 % depending on the history, and it would fail a limit of 5.8 % in 27 % of them. With quarterly groups it would fail in 1 %. The number of combinations is not the problem: there are 151 choices of a group in each map,
among 5 or 7.

**Later that day:** the validation passed and the map ran once. Nothing was seen at the level required, so the strategy above is closed without being registered ([RESULTS.md](RESULTS.md), H27).

## 22. Groups of stocks that rise in the same month every year

[Keloharju, Linnainmaa and Nyberg](https://www.aqr.com/-/media/AQR/Documents/AQR-Insight-Award/2015/AllSeasons20141219pdf.pdf) find that portfolios of US stocks repeat: those that did best in a calendar month during 20 years do best again in that month.
They measured July 1963 to 2011. The question is whether it holds **in the years they did not measure**, before and after. It is a map (§10), not a strategy. **Written on 26 December 2026, before the power or any mean gain of these
portfolios was computed.** An earlier look measured only their noise and their turnover.

- **Data.** 57 US portfolios of the French library, monthly and weighted by market value: 17 industries, and tenths by size, value (book over price), dividend yield and return of the last year without the last month (`momentum`). The study had 58, with
  one of companies without dividends. The licence does not allow redistribution, so no file and no series is published.
- **What is read.** Gains of 1938-1962 and 2012-2023, 37 complete years. The first year is the first one in which every portfolio has ten earlier values of each month. The years of the study serve only as past for the signal and to fix the assumed effect.
  From January 2024, and everything outside the United States, stays sealed by code. This goes past the cut of §16 for US stocks (1974). It is another family with another question, only differences between portfolios are read, and the level of
  the market is never printed.
- **Relative return:** that of a portfolio less the mean of all those in its cell, in the same month.
- **Signal:** the mean relative return of a portfolio in the same calendar month of the 20 years before, or of as many as there are, ten at least. It is known a year ahead, so a delay in trading changes nothing.
- **Book:** each month, the six portfolios with the highest signal, in equal parts. Nothing is sold short.
- **Plain gain:** the relative return of the book.
- **Seasonal gain, the one that is tested:** the plain gain less what those same six portfolios gained, on average, in the other months **of the same year**. A portfolio that is good in every month then adds nothing. It is the control of §16 for dates.
  If the effect is real, the other months lack it, which inflates the figure by a tenth at most.

| Cell | Portfolios | Months | Published, between the best six and the worst six |
|---|---|---|---|
| `all` | 57 | All | 130 bp a month |
| `no_january` | 57 | February to December, in the control as well | 90 bp |
| `tradable` | 44: without `momentum` or the three tenths of smallest size | All | None |

Industries alone are left out: the earlier look gave them 35 % of power.

- **Assumed effect:** the smallest figure available decides.
  1. Two thirds (§16) of half of the published figure: 43 bp in `all` and 30 in `no_january`. **That buying the best gives half of the difference is an assumption.** The study does not separate the two sides.
  2. Two thirds of the seasonal gain of the cell in July 1963 to 2011, the years of the study, measured here with this same rule.
  3. In `tradable`, which has no published figure, twice its cost (§16) in place of the first.
- **Power:** the share of the time that a cell finds that effect at 0.05 / 3, two-sided. A cell is registered with 80 % or more. If `all` does not reach it, the idea is closed. Nothing above changes afterwards to make a cell enter.
- **Test, two-sided, the larger p-value of two:**
  - bootstrap of the seasonal gain by whole years, 10,000 resamples;
  - **shuffled calendars:** the months of each year change places at random, the same for all the portfolios, and signal, book and gain are computed again, 10,000 times. Everything else in the data stays. In `no_january`, January does not move.

  Benjamini-Hochberg at 0.05 over the registered cells. The error used for the power is the larger of the two methods. For the bootstrap it is the mean over shuffled calendars, so that the real gains are not read.
- **Answers,** all of them needed:
  1. **It exists:** a discovery with a positive gain.
  2. **It is stable:** a positive seasonal gain in two thirds of the years (25 of 37), in 1938-1962 and in 2012-2023.
  3. **It is the month:** the plain gain is above that of a book chosen with the other months of the same 20 years, leaving out the last eleven months as in the study. No significance is asked.
  4. **It pays:** the seasonal gain and the plain gain are both above the cost.
- **Costs.** The share of the book replaced each month, measured, times the round trip of what is bought, plus the fee of §21. Round trips are the highest of each range in DATA §22: 270 bp in the smallest tenth, 115 in the second, 85 in the third and
  26 in the rest. A `momentum` portfolio also replaces 34.5 % of its shares every month inside. The control is taken as free. These are costs of today; those of 1938-1962 were far higher, so the answer is about earning it now.
- **Validation,** before registration: 2,000 shuffled calendars go through the whole test, each against others drawn apart. At most 5.8 % may have p below 0.05 in any cell, and at most 5.8 % any discovery (§16). The bootstrap alone may reach 12 %. If it
  fails, it stops.
- **Described, deciding nothing:** without the three best months, without the size portfolios, by decade, the book of the other months, and the gain in 2012-2023 against its cost.

**No strategy follows from this map by itself.** The clean years are spent on it. If `tradable` gives every answer, the next step is to compute the power of a test outside the United States, without opening those regions. If not, they stay closed to this idea.

**Outcome, 26 December 2026:** `all` had 82 % of power, `tradable` 78 % and `no_january` 30 % (DATA §25), so only `all` was registered. The validation passed and the map ran once: an effect that does not pay ([RESULTS.md](RESULTS.md), H28).
The regions outside the United States stay closed to this idea.

## 23. Volatility paid in advance against the volatility that follows

An option is insurance against large moves. The question is whether the volatility that its buyer pays for one month is above the one that then happens, in gold, silver, oil, long US Treasury bonds and
five large stocks. It is a map (§10), not a strategy. **Written on 26 December 2026, after looking at counts, dates of the files and made-up series, and before the final noise, the bias or the power of any cell was
computed.** An earlier look had printed the noise of a rougher version of this measure, with a power between 67 and 86 % for an advantage of 7 %. It printed no mean.

- **Data.** The volatility indices of Cboe for the nine options, one dated copy that is not redistributed, and the closes of the nine shares and funds in the files of fails to deliver (DATA §22).
- **What is read.** Funds (GLD, SLV, USO, TLT) until the end of 2020, and stocks (AAPL, AMZN, GOOG, GS, IBM) until the end of 2016, the cut of §20. What comes later is not opened: the code drops it before any
  calculation, and a test checks it. The copy of the indices reaches the day of the download, because Cboe serves whole files.
- **A sale:** every session. Insured volatility is the close of the index that day. Realised volatility is that of the closes of the next 21 sessions, 252 a year, without taking away the mean. A change over several sessions
  without a price is spread evenly over them. A sale needs a price in the five sessions up to its start and to its end, and in half of those between.
- **Ratio:** realised variance over insured variance. **If the insurance is fairly priced its mean is one.** That is the null, and nothing is matched to other days: the price itself is the control.
- **Advantage of a market:** `1 - sqrt(mean of the ratio)`, in parts of the insured volatility.
  - The plain mean of 1 less realised over insured volatility is **positive with a fair price**, because a root is concave: 1 to 7 % on made-up series.
  - Two corrections were compared on five kinds of made-up series whose price is fair by construction: volatility that changes slowly, at a usual pace and wildly, jumps in each market, and shocks to all of them once in
    five years. A correction is accepted if what it leaves is under 0.5 % in every one. Assuming that the ratio is lognormal leaves up to 2.0 % and is rejected. The root after the mean leaves 0.2 % at most.
  - It costs precision: one very bad month weighs more than in the plain mean. That is part of the question.

| Cell | Markets | Weights |
|---|---|---|
| `commodities` | GLD, SLV, USO | Equal |
| `bond` | TLT | |
| `stocks` | AAPL, AMZN, GOOG, GS, IBM | Equal |
| `all` | The three above | Equal by class |

- **Error:** bootstrap of blocks of sessions, the same ones for every market, 4,000 resamples, everything computed again in each. The larger of blocks of 63 and of 252 sessions.
- **Threshold.** The advantage over its error must exceed what a fair price exceeds with a chance of 0.05 / 4, on both sides, **in the worst of the five kinds of made-up series**, 2,000 of each with the same coverage as the data. A few years without a
  shock look like an advantage, and the bootstrap cannot see the shock that did not come. It is never below the normal 2.50.
- **Assumed advantage,** in the same unit: two thirds of the published figure (§16), from the mean realised and insured variances of each study.

| Class | Published | Source | Assumed |
|---|---|---|---|
| Commodities | Oil 10.7 %, gold 12.2 %, silver 5.1 %; mean 9.3 % | [Prokopczuk, Symeonidis and Wese Simen](https://centaur.reading.ac.uk/70494/1/Variance%20risk%20in%20Commodity%20Markets%20MArch%202017.pdf), Table 1: 60 days, 1989-2011 | 6.2 % |
| Bond | 16.1 %, 30-year futures | [Mueller, Vedolin and Yen](https://www.fmg.ac.uk/sites/default/files/publications/DP699.pdf), Table 1: one month, 1991-2010 | 10.7 % less the bias of the plain measure in TLT |
| Stocks | 1.5 %, mean of 35 | [Carr and Wu](https://econwpa.ub.uni-muenchen.de/econ-wp/fin/papers/0409/0409015.pdf), Table 4: 30 days, 1996-2003 | 1.0 % |
| `all` | | | The mean of the three |

  The bond carries a deduction because that study adds up changes from 7:25 to 14:00 only, so its realised volatility lacks the night and its advantage is too large. By how much is not known. For the five stocks alone only AMZN and IBM
  are in the study, 7.3 and 4.6 %. The mean of the 35 is used, because Cboe chose its five once they were already very large.
- **Costs,** in parts of the insured volatility: selling a call and a put at the money and one month long, hedging every day at the close, and letting them expire. At the money the price of both is proportional to the volatility,
  so a cost over that price is a cost in this unit.
  - Half the effective spread of an option, 2.75 cents a share, and 4.05 with the quoted one ([Muravyev and Pearson](https://www.cxoadvisory.com/?p=26967), 37 stocks and 2 funds, 2003-2006, from a summary).
  - A commission of 65 cents per contract of 100 shares ([Interactive Brokers](https://www.interactivebrokers.com/en/pricing/commissions-options.php)).
  - Half a cent for each share traded in the hedge, whose number follows from the formula of Black and Scholes. The index adds up options far from the money, whose spreads are larger, so this is a **lower limit**.
- **Answers,** all of them needed: it exists (over the threshold, with a positive sign); it is stable (positive in two thirds of the complete years, and of the markets in cells with several); it pays (above its cost).
- **Power decides.** A cell is registered if it finds the assumed advantage at least 80 % of the time. If none does, the idea is closed, and the map is published as `cannot be known` with the years it would need. Nothing above
  changes afterwards to make a cell enter.

**Outcome, 26 December 2026:** no cell reaches 80 % of power. With the threshold of the rules all four have 0 %, and with the normal one, 13 % at most (DATA §26). Nothing was registered or run, and the idea is closed. The four cells are published as
`cannot be known`. With 2,000 made-up series of each kind, the root after the mean leaves 0.5 % at most, not the 0.2 % written above, and the lognormal correction up to 2.3 %. The choice does not change.

## 24. Classical effects in the years before they were studied

Trend, momentum, value, carry and return by calendar month were found in data that start between 1972 and 1985. The question is whether they were already there **before 1972**, in stock indices, bonds, commodities and currencies. It is a map (§10), not a strategy.
**Written on 27 December 2026, before the final costs and power of any cell.** An earlier look computed the noise, the correlation between two sources and a first power of every cell, and printed no mean.

**This is not a blind test.** The authors of the data have published what these portfolios earned in most of those years. What had been seen when these rules were written:

- means of the whole history, 1800-2016, of trend and carry with all the classes together;
- by accident, the row of stock indices in the table of the years outside the first studies (draft of January 2019, Table IV): all five signals positive and significant;
- two sentences of the same draft: momentum in commodities and value in currencies are weak in those years. The commodities of the draft were spot prices, which the final data do not use.

What the map adds is a stricter threshold, a second source, stability by decade and the costs of today. A positive result **confirms a published one**; it does not discover it.

- **Data.** Monthly gains of finished portfolios by [Baltussen, Swinkels and van Vliet](https://doi.org/10.1016/j.jfineco.2021.06.030), 1800-2016, each scaled to a volatility near 10 % a year. The prices of each market are not in the file. A second source,
  [Ilmanen, Israel, Lee, Moskowitz and Thapar](https://www.aqr.com/Insights/Datasets/Century-of-Factor-Premia-Monthly) (AQR), from 1926, serves only to compare.
- **What is read.** Until December 1971. From January 1972 both files are closed by code, with a test. The one use of later years is the published Sharpe ratio behind the assumed effect. Currencies stop in 1939, before the fixed exchange rates.
- **Candidate cells: 25,** five signals by four classes, and each signal with the classes together. The level is 0.05 / 25, two-sided, however many are registered. The sixth signal of the study, low beta, is left out.

**What leaves before the power, because of its data:**

- **Bonds, all five cells.** Before 1950 the two sources have nothing in common: correlations of 0.04 to 0.05 in 1927-1949 with the same definition of carry and almost the same of momentum, against 0.24 to 0.50 in 1950-1971. It is not two bad months: by ranks they are 0.11 to 0.15.
  Two single months, September 1912 and January 1946, are 13 to 35 typical deviations wide, and the wider of the two carries 11 to 29 % of the variance of 1800-1971. Neither is extreme in the other source. Both take most of their old bonds from one vendor, which fills missing yields with old ones,
  uses whatever maturity was nearest to ten years until 1960 and, before 1920, single bonds. 150 of the 172 years cannot be trusted, and the other 22 are too few.
- **The classes together, as published,** contain those bonds, and currencies after 1939. `all` is built here instead: stock indices plus commodities, the two classes that a second source supports, over the root of two, from the first month in which both exist (1878).

**What was found about the other doubts:**

- **Averages of a month.** The final study says that old prices are often the mean of the highest and the lowest of a month. In a made-up price without any trend, monthly averages give a trend rule a Sharpe ratio of 0.19. Skipping the last month, as the study does in
  trend and momentum, leaves about 0.02. In a rule that buys what fell, they take away about 0.1. So they do not inflate trend or momentum, and they work against value. Each signal is taken as it is.
- **Spot prices of commodities.** None in the gains: the final study uses only futures, from the annual reports of the Chicago Board of Trade since 1877. Spot prices enter only the signal of value. AQR takes the same years from the same reports, so in commodities the
  two sources check the calculation more than the prices.
- **Calendar months.** The study warns that dividends and coupons of unknown date were placed at the end of quarters or years, which by itself makes some months repeat.

**Assumed effect:** two thirds (§16) of the smaller of two published Sharpe ratios: Table II of the draft (1981-2011, the same years for all) and Table 2 of the final study (the years of each first study). It is turned into a gain with the volatility of the cell. A cell with no positive figure in both does not enter.

| | Trend | Momentum | Value | Carry | Calendar month |
|---|---|---|---|---|---|
| Stock indices | 0.62 | 0.61 | 0.19 | 0.87 | 0.32 |
| Commodities | 0.88 | 0.62 | 0.16 | 0.44 | 0.30 |
| Currencies | 0.43 | 0.23 | 0.32 | 0.53 | none (0.00) |
| `all` | | | | | |

In `all` it is the sum of the first two rows over the root of `2 + 2r`, with `r` their correlation until 1971, and never above the published figure with four classes (1.04, 0.78, 0.40, 1.07 and 0.38).

- **Error:** bootstrap of whole years of the mean monthly gain, with the mean taken away, 10,000 resamples.
- **Power decides.** A cell is registered with 80 % or more. Nothing above changes afterwards to make a cell enter.

**Answers,** all of them needed:

1. **It exists:** bootstrap by whole years, Benjamini-Hochberg at 0.05 over the 25 candidates (those not registered count as p = 1), and a positive gain.
2. **It is stable:** positive in two thirds of the complete decades, and in 1875-1971.
3. **The source is reliable:** a monthly correlation of 0.3 or more with the same portfolio of AQR in 1927-1971, in 1927-1949 and in 1950-1971. For `all`, AQR's two classes are added at equal volatility. AQR has no trend and no calendar month, and no currencies before 1974: those cells are
   `not confirmed`, which is not a yes. **The 0.3 was chosen after seeing these correlations.** Value in stock indices was known to fail (0.14 to 0.16) and carry to be close (0.30 to 0.43).
4. **It would pay the costs of today:** a mean gain above the cost.

- **Costs,** at 10 % of volatility: what is traded in a year times the one-way cost since 2003 of DATA §12 (6 bp in stock indices, 10 in commodities), plus one more cost for each roll, four and twelve a year, on all that is held. The size held and what is traded come from made-up
  markets that follow the construction of the study: 14 indices with 18 % of volatility and 20 commodities with 28 %, monthly rebalancing, and correlations between markets of 0, 0.3 and 0.6, of which **the dearest counts**. For carry, and for value in indices, what is traded comes from
  [Koijen, Moskowitz, Pedersen and Vrugt](https://research-api.cbs.dk/ws/files/57294842/lasse_heje_pedersen_et_al_carry_acceptedmanuscript.pdf), Table 9 (6.2, 3.6 and 0.9 times a year). Nobody could trade at these costs before 1972, so the answer is about today.
- **Trend may be only holding what rises.** Without the prices of each market, the average position cannot be taken away. It can be bounded for 1927-1971 with the market series of AQR: the part of the Sharpe ratio of trend that comes from a constant position is at most its correlation with the market
  times the ratio of the market, for which 0.4 is assumed, as in DATA §12. Before 1927 it cannot be known. The map publishes the gain of trend next to this warning.
- **Validation,** before registration of the result: 2,000 maps in which each whole year keeps or changes its sign at random, the same for every cell. §16 gives the limits: at most 12 % of p-values below 0.05 in the worst cell, and 5.8 % over all the cells and of maps with a discovery. If it fails, it stops.
- **Described, deciding nothing:** without the three best years, without the two world wars, since 1875, since 1920, and each decade.

**No strategy follows from this map by itself.** Years from 1972 on stay closed for the portfolio that could be built with what holds.

**Outcome of the preparation, 27 December 2026:** eight cells have 80 % of power or more and can be registered (DATA §27): `trend`, `momentum` and `carry` in stock indices and in `all`, and `trend` and `momentum` in commodities. The three cells of trend cannot be confirmed by a second source, so they cannot
give every answer. No gain was read. One correction to the text above: AQR starts in 1926, so it says nothing about September 1912; only January 1946 can be compared. That bonds leave does not depend on it.

**Outcome, 27 December 2026:** validated, registered as H29 and run once. All eight cells exist and are stable; momentum and carry give every answer, and trend all but the source ([RESULTS.md](RESULTS.md)). What can enter the study of a portfolio is trend, momentum and carry. Value and the
calendar month cannot, because nothing could be known about them.

## 25. One book of trend, momentum and carry: the rule, before its money, costs and power

The three signals that held before 1972 (H29), in one book of the 19 markets of [DATA.md](DATA.md) §12. **Written on 27 December 2026 with no price opened for it, and before any figure of its size, cost or power.** Those figures wait until the list of §18 is closed. They will be published in DATA. No gain is computed in that step.

**What was known when this was written:**

- A book of trend and carry in the same markets met every criterion 48.7 % of the time, with 50 % required, and asked for about 500,000 dollars (DATA §12). **A piece is added after knowing that it fell short.** What makes this acceptable is that only its power had been seen, never a gain, and that
  the pieces were chosen by H29 in other years. It is still a second attempt at the same data, and any result has to say so.
- H29 confirmed published results. It could say nothing about bonds or currencies, which are 13 of the 19 markets. There the case rests on the published studies alone.
- Trend has no second source, and carry since 1920 did not cover the costs of today.

**Are trend and momentum two things?** Only in part. Monthly correlations of the finished portfolios until December 1971 (`centuries.load()`):

| | Trend and momentum | Trend and carry | Momentum and carry |
|---|---|---|---|
| Stock indices, since 1800 | 0.56 | 0.05 | 0.07 |
| Commodities, since 1878 | 0.41 | 0.25 | 0.39 |
| Both, since 1878 | 0.48 | 0.13 | 0.26 |

In the second source, 1926-1971, momentum and carry give -0.31, 0.34 and 0.00. With few markets trend and momentum should be closer still. They stay as two pieces, and the power uses their real positions, so what they share is not counted as diversification.

**The rule.** The signals are those of the study by Baltussen, Swinkels and van Vliet. Everything else is that of DATA §12, so that only the pieces change.

- **Trend:** the sign of the return over cash from 252 to 21 sessions before the decision, in each market.
- **Momentum:** the same return, ranked inside each class.
- **Carry:** ranked inside each class. Currencies by their short rate, bonds by the yield less the short rate, and energy by the price of the nearest contract over the next one, by the year. **Stock indices have no carry here,** because their dividends are missing.
- **Ranks:** the rank less its average, divided by the volatility of the market. A class needs two markets. The dollar is one more currency, with no return and no carry of its own.
- **Sizes:** volatility of each market over 63 sessions, never below 1 %. Each class at equal volatility inside its piece, each piece at equal volatility inside the book, one third each, and the book at 10 % a year, all with the last 252 sessions.
- **Dates and costs:** decided at the last close of the month and traded in each market at its next own session, with the costs and rolls of DATA §12. Research from 1993 to 17 February 2023; the sealed period stays closed.

**First, the money.** Error of whole contracts, as a share of the volatility of the book, for accounts from 10,000 to 1,000,000 dollars, with average holdings since 2013 and the prices of the last research session. An account is large enough if the error is 20 % or less. Two books, fixed here:

- **Whole:** the 19 markets.
- **Small:** the 13 with a micro contract. Euro (12,500), pound (6,250), yen (1,250,000), Canadian dollar (10,000), franc (12,500) and Australian dollar (10,000), from the [CME](https://cmegroup.com/markets/fx/g10.html); the [US ten-year note](https://www.cmegroup.com/articles/2024/understanding-micro-treasury-futures.html) (10,000 of
  face value, of the longer "ultra" note, which moves more than the bond of DATA §12); the S&P 500; the Nikkei, at [10 yen a point](https://www.jpx.co.jp/english/derivatives/products/domestic/225micro-futures/01.html); and crude oil, [heating oil and gasoline](https://www.cmegroup.com/notices/ser/2022/06/SER-8996.html)
  (4,200 gallons) and [gas](https://www.cmegroup.com/articles/faqs/micro-henry-hub-natural-gas-futures-and-options-frequently-asked-questions.html) (1,000 MMBtu). With one bond, it has no momentum or carry in bonds. Sizes come from search extracts of those pages and are checked again before the table.

**Then, the power,** with the criteria of DATA §12 unchanged, the drawdown limit of 30 % included, "without each piece" now meaning these three, and as the next strategy trial (number 10 today, a z of 3.22). Real sizes and dates, one random side per month common to all the markets, and a planted gain. Two cases of the true effect, as yearly Sharpe ratios before costs:

- **By piece:** the smaller of two thirds of the published figure for the four classes and what H29 measured in both classes together: **0.69 trend, 0.52 momentum, 0.57 carry.**
- **By class, for the markets held here.** The published figures come from more markets than these, and two stock indices cannot give the momentum of eighteen. The smaller of two thirds of the published figure and what H29 measured in that class:

| | Trend | Momentum | Carry |
|---|---|---|---|
| Stock indices | 0.41 | 0.41 | none held |
| Bonds | 0.34 | 0.10 | 0.31 |
| Energy, with the figures of commodities | 0.52 | 0.41 | 0.29 |
| Currencies | 0.29 | 0.15 | 0.35 |

Each is then multiplied by its breadth. For ranks, the root of `(n - 1) / (N - 1)`; for trend, the root of `n (1 + (N - 1) r) / (N (1 + (n - 1) r))`. `n` is the number of markets held here in each year, the dollar included in ranks; `N` the largest number in the first study of each cell (9, 13, 24 and 10 in trend;
18, 10, 27 and 10 in momentum; 10, 24 and 20 in carry, without stock indices); and `r` the average monthly correlation of the markets of the class held here. No factor is above 1, and no piece may exceed its figure of the first case.

**What decides,** fixed here: the whole book, normal costs, **the lower of the two cases.** With 50 % or more, the owner of the project is asked whether to register it, next to the table of capital. Below that, the line is closed and nothing is changed to rescue it. The small book, double costs, two costs per roll and
half of the published effect are published too, and decide nothing. If only the first case reaches 50 %, that is said, and the line is closed all the same.

## 26. Following the trend of each stock sector

[Zarattini and Antonacci](https://concretumgroup.com/wp-content/uploads/2026/02/A-Century-of-Profitable-Industry-Trends.pdf) buy a sector of the US market when it breaks above its range of 20 days and sell it when it falls below its range of 40, from 1926 to 2024. The question is whether that
earns more than **always holding the same average amount of each sector**. It is a map (§10), not a strategy. **Written on 27 December 2026, before the final noise, costs and power, and without computing any gain of the rule or its sign.** An earlier look measured only the noise, the exposure and the turnover of a similar rule.

**This is not a blind test.** The authors chose the rule looking at 1926-2024 and published what it earned. What had been seen when this was written, all of it before costs: a Sharpe ratio of 1.39 against 0.63 of the market, and 1.37 without debt; every one of the 48 sectors positive; less profit in the last 30 years; 0.71 in 2005-2024,
against 0.59 of an S&P 500 fund; and the months of its version with funds in 2005-2024. A positive map **confirms a published result** against a fairer reference and with a harder execution. It does not discover it.

**The rule, one version, with no parameter tried:**

- **Price** of a sector: its accumulated daily return with dividends. There is no high or low of the day.
- **Upper band:** the lower of two, the highest close of 20 days, and the exponential average of 20 days plus 2 x 1.4 x the mean absolute daily change of the price over 20 days. The 1.4 is the authors' substitute for the missing range of the day.
- **Lower band:** the higher of two, the lowest close of 40 days, and the average of 40 days less 2 x 1.4 x the mean absolute change over 40.
- **In** when the close reaches the upper band of the day before. **Out** when the close falls below the stop, which starts at the lower band of the day of entry, follows it and never goes down. Nothing is sold short, and what is not invested earns the short rate.
- **Size:** 1.5 % divided by the number of sectors and by the daily volatility of the sector over 14 days.
- **Limit: 100 % of the money, with no debt.** The authors also publish 200 % as their main case. The limit of 100 % is the one that funds allow without borrowing, and its Sharpe ratio is almost the same.
- **Small changes are not traded:** a position that stays open is resized only when its size is more than 10 % away from the target. It is the authors' own example, in their section on costs. They also say that it earned more in 2005-2024, so this choice is not neutral, but its reason is the number of orders.
- **Execution, harder than theirs:** decided with the close of day *t* and traded at the close of *t + 1*. In the study the size "at the close of day *t*" seems to earn from *t + 1* on, that is, trading at the very price that gives the signal.
- A sector needs 60 sessions of history before its first signal.

**Data.** 49 and 12 sectors of the French library, daily, weighted by market value, since July 1926, and its short rate. The study used the version with 48. The licence does not allow redistribution, so no file and no series is published.

**What is read.** The map stops in **December 1999**. **2000-2023 is kept for a strategy,** and there the code only returns gains of positions moved at random in time, to know the noise; exposure, turnover and costs do not need gains. **From January 2024 it is closed.** All of it by code, with tests.

**Gain tested:** each day, the sum over the sectors of the position less its average over the period, times the return over the short rate. The reference is thus the average amount of each sector in the same period, always held.

- **Which side does that favour?** Slightly the reference. Positions grow after rises, so the average already contains part of what rose. Over the whole period the effect should be close to zero, and it is measured on made-up markets. **With the average of the same year it would be large,** because a year that rises has a high average
  exposure: the reference would know the year in advance. So the whole period decides, and the same year is described.
- **What it does not separate:** being out in volatile years is part of the rule's size, not of its trend. Always holding each sector with the same size rule is described next to it.

| Cell | Sectors | Years |
|---|---|---|
| `49` | 49 | 1927-1999 |
| `12` | 12 | 1927-1999 |
| `49 late` | 49 | 1963-1999 |
| `12 late` | 12 | 1963-1999 |

The late ones exist because of stale prices: before 1963 many shares did not trade every day. They repeat years of the first two, so they are not independent evidence.

**Assumed effect: the smaller of two.**

1. **Two thirds (§16) of what was published over this reference: 2.3 % a year.** The published advantage of 10.9 % (6.7 % without debt) is over a market position with the same beta, and does not answer this question. Table 4 of the study does: with no debt, a Sharpe ratio of 1.37 with a volatility of 9.2 % is 12.6 % a year over the short rate; 77 % of average
   exposure to equal parts of all the sectors (0.70 with 17.0 %) is 9.2 %. The difference is 3.4 %.
2. **A Sharpe ratio of 0.5** of the gain tested, with its volatility measured on displaced positions.

**Power:** a cell is registered if it finds that effect at least 80 % of the time at 0.05 / 4, two-sided. The error is the larger of the two methods of the test, both on displaced positions. Nothing above changes afterwards to make a cell enter. If neither `49` nor `12` enters, the idea is closed.

**Test, two-sided, the larger p-value of two:** bootstrap by calendar months, 10,000 resamples; and **displaced positions,** the whole table of positions moved by the same number of sessions in every sector, end to end, for every shift of 252 sessions or more in both directions. Benjamini-Hochberg at 0.05 over the four candidates, where those not registered count as p = 1.

**Answers,** all of them needed:

1. **It exists:** a discovery with a positive gain.
2. **It is stable:** positive in two thirds of the years and of the sectors, and in 1963-1999.
3. **It is not a mirage of stale prices:** trading one more day later (*t + 2*), the gain is still positive and keeps at least half.
4. **It pays the costs of today:** the gain is above what is traded in a year times the cost of one side.

- **Costs, of European funds on US sectors:** half the spread plus the commission. The spread is the average quoted for orders of 25,000 euros in June 2026 on [Borsa Italiana](https://www.borsaitaliana.it/etf/statistiche/statistichedettaglio/statistichedettagliogiugno2026.pdf) for the eleven funds of US sectors: 15.9 bp, from 9.3 to 22.2.
  The [commission](https://www.interactivebrokers.ie/en/pricing/commissions-stocks-europe.php) is 5 bp, with a minimum of 1.25 euros per order. **One side: 13 bp.** The reference is taken as free. The yearly fee of the funds is paid by both sides alike and is published apart. No fund exists for most of the 49 sectors, so in those cells the answer is a guide.
- **Validation,** before registration: 2,000 maps in which the direction of the market is made unpredictable, keeping its volatility and what sectors share. Each day keeps or changes the sign of its returns around their average, the same for every sector, and the rule, the reference and the test run again. At most 5.8 % may have p below 0.05 in any cell, and at most
  5.8 % of the maps any discovery (§16). The bootstrap alone may reach 12 %. If it fails, it stops. Displaced positions are not used for this, because all of them share one history (§21).
- **Described, deciding nothing:** decades; without the three best years; the reference of the same year; the same size with no signal; costs of 1.5 times.

**The strategy that would follow,** fixed here to know its power: `12` in 2000-2023, because eleven sectors have a fund and 49 do not. Net gain over the same reference. It has to meet all of these:

- deflated Sharpe ratio above 0.95 as trial 10, and bootstrap p-value by months below 0.05;
- positive in two thirds of the years, in 2000-2011 and in 2012-2023, without each sector, without its three best months, with costs of 1.5 times and trading one more day later;
- a drawdown of the whole book of 30 % at most.

**Assumed effect for it: the smaller of the one of the map and 1.3 % a year,** which is the published 3.4 % times 4.0 / 10.9, the share of the published advantage that was left in 2005-2024. With less than 50 % of power it is not registered, whatever the map says. The power with the effect of the map is published too, and decides nothing.

**Outcome of the preparation, 27 December 2026: closed without registering.** No cell reaches 80 %: `49` has 63 %, `12` 65 %, and the late ones 41 and 49 % ([DATA.md](DATA.md) §28). The strategy that would have followed has 0 %, because the effect that decides is below its costs. **No gain was read, so this does not say that the rule fails:
it says that these data cannot tell, at the size that is reasonable to expect.** One correction to the text above, found later: the published ratios do not take away the short rate, so the published difference is 2.7 % a year and not 3.4 %. It lowers the power further and does not change the outcome. 2000-2023 was read only for noise, and 2024 on was not opened.

## 27. Two classes of shares of the same company

Some companies have two classes of ordinary shares that receive the same from the company and differ only in votes. When their prices separate, does the cheap one gain on the dear one over the next days? It is a map (§10), not a strategy. `src.classes` holds the list, the prices, the costs and the power. **Written on 27 December 2026,
before the final noise, costs and power, and without computing the gain of the cheap class or its sign.** An earlier look at 27 pairs, some of them wrong, measured counts and the size of later moves without sign.

**This is not a blind test.** [Schultz and Shive](https://ideas.repec.org/a/eee/jfinec/v98y2010i3p524-549.html) report profits after costs in 1993-2006. Only the abstract could be read, not the figure for each trade. The map reads later years.

**The list,** closed before any later move was looked at. A pair enters if all of this holds:

1. Two classes of ordinary shares of a company that files with the SEC as a domestic one, with 100 sessions or more, before 2017, on which both have a price in the files of fails to deliver (DATA §22). Depositary receipts, preferred shares, notes and warrants are out, and so are two shares that follow different parts of a company.
2. **Its own documents say that both receive the same dividends and the same in a liquidation.** If one can be paid more than the other, the pair is out, even if that never happened. If the documents read are silent on the liquidation, equal dividends paid and a conversion of one share for one are enough.
3. One pair for each company: the two classes with the most sessions in common.

Whether one class converts into the other is written down, and is not required. A pair is not cut at any date because of what happened later, such as an offer that pays one class more: a holder would not have known.

*In:* 21st Century Fox (before, News Corporation), Alphabet, Baldwin & Lyons, Berkshire Hathaway, Blackhawk, Blockbuster, Brown-Forman, CBS, Central Garden, Comcast, Discovery, Farmer Mac, Gray Television, HEICO, Hubbell, IDT, Lennar, Liberty Broadband, Liberty Global, Liberty Interactive, Liberty Media, McCormick,
Molex, Molson Coors, News Corp (new), Radio One, Reading, Rush, Seneca Foods, SunPower, Tecumseh, Tronox (added with the correction below), Under Armour, Viacom, Wiley, Zillow. *Out,* with the reason of each: DATA §29.

**The rule, one version:**

- **Separation:** the logarithm of the price of one class over the other, less its median over the 60 previous sessions on which both have a price. Those 60 must fit in 365 days. The session itself is not in the median.
- **Fresh session:** each class has another price in the 7 days before, and both differ from it. A class that did not trade repeats its price, and its separation is false.
- **Signal:** a fresh session with a separation of more than 2 % and at most 25 %, and both prices of 2 dollars or more. Larger ones are splits, errors or events.
- **Entry:** the next fresh session, never the one of the signal, within 7 days. Without one there is no case.
- **Exit:** the first session with both prices at or after 5 or 20 sessions of the market from the entry, and at most 10 sessions late. **Without one, the last session with both prices after the entry and before that; with none, the gain is zero.** Exits do not have to be fresh, because that is not known beforehand. These cases are counted.
- **Gain:** the change of the logarithm between entry and exit, positive if the cheap class gains on the dear one, limited to 25 % either way. The dividends of both are the same and cancel out.
- A pair does not open another case in the same cell until the previous one ends.

**Two cells:** 5 and 20 sessions. The threshold is one, so four are not needed.

**What is read.** The map: until the end of 2016. **2017-2023 is left for a strategy,** and `load()` does not give it unless asked. **From 1 January 2024 it is sealed:** `load()` refuses.

**Three answers and two checks,** all needed:

1. **It exists:** two-sided, Benjamini-Hochberg at 0.05 over the two cells, where one not registered counts as p = 1. The p-value is the largest of three: bootstrap by calendar months, bootstrap by companies, 10,000 resamples each, and **displaced signals:** in each pair all the entries, with their sides, are moved along its own sessions by the same
   random number, at least 20, end to end, 10,000 times.
2. **It is stable:** positive in two thirds of the years and of the companies with five cases or more.
3. **It pays:** the mean is above the cost.
4. **It does not come from stale prices:** entering one fresh session later, the mean is still positive.
5. **It does not come from three companies:** without the three that add most, the mean is still positive.

**Costs, fixed before computing them.** Changing the dear class for the cheap one is a sale and a purchase, half of the spread of each: the mean of both spreads, plus the commission. Whoever starts with neither pays twice that, and it is published too. The spread of a class is what was quoted: the SEC published
[the average relative spread of each share and day of 2013](https://www.sec.gov/data-research/sec-markets-data/spreads-depth-individual-security), weighted by time, and the median of the year is used. A class without it gets the larger of the two estimates of §20. Those estimates are published for all. Commission of half a cent a share and side, and apart, with a minimum of one dollar an order for small amounts.
The cost of a cell is the mean over its cases.

**Assumed effect:** without a published figure that could be read, twice the cost (§16). It is not raised or lowered afterwards. A cell is registered if it finds that effect at least 80 % of the time at 0.05 / 2, two-sided, with the largest of the three errors: months, companies and displaced signals. If none does, the idea is closed.

**Validation before the run:** 1,000 maps with made-up prices, on the same pairs and the same days with a price. The relation between both prices is a walk without return to any level, with the daily noise of each pair and wide tails, and the class with fewer prices does not trade on 30 % of the days, at random, and repeats its last price. There is nothing to gain. At most
6.1 % of the maps may have p below 0.05 in each cell, and at most 6.1 % any discovery (§16). If it fails, it stops.

**A correction before registering, 27 December 2026,** after a first table of costs and power, and without having read any gain. The fresh session does not do its work in shares that barely trade: of the 59 sessions of 2013 on which a class had no valid trade, 40 counted as fresh, because the price of the file can move without one. So **a pair is left out of the
cases if one of its classes had no valid trade on more than 10 % of the days of 2013,** by the same file of the SEC. Pairs without that file stay under the rules above. With the first version both cells had the power required (100 and 97 %). This change takes away cases and lowers the mean cost, and with it the assumed effect: it can only
make it harder to enter. The final power is computed after publishing it. The power with other measures of the cost is published next to it and decides nothing.

**Outcome of the preparation, 27 December 2026.** `5 sessions` has a power of 100 % and goes to registration. `20 sessions` has 63 % and **cannot be known**; it is not run. The assumed effect is high, 78 bp, because the cost of eight companies is an estimate that looks too large. What the map can really see is an effect of 34 bp, against a mean cost of 39
([DATA.md](DATA.md) §29). No gain was read, nor its sign, and nothing after 2016.

**Outcome, 27 December 2026.** H30 ([RESULTS.md](RESULTS.md)): 14.4 bp, p = 0.18, below its cost. No discovery and no strategy. Closed without variants, and 2017 onwards stays unread for this idea.

## 28. Choosing countries every month, by past gain and by book value

[Asness, Moskowitz and Pedersen](https://pages.stern.nyu.edu/~lpederse/papers/ValMomEverywhere.pdf) sort stock indices of 18 countries every month by what they gained in the last year and by their book value over price. The question is whether the countries that rose most and the cheapest ones, half and half, **earn more than the same amount in every country, in the
years that the study did not see**. It is a map (§10), not a strategy. **Written on 27 December 2026, before the final noise, costs and power, and without computing any gain of the rule or its sign.** An earlier draft measured only noise, and it chose the cell by its power. That draft had two mistakes, found before writing this: it read
returns in local currency as if they were in dollars, and it used each ratio a year late.

**This is not a blind test.** What had been seen when this was written: Table I of the study, January 1978 to July 2011, where the thirds by past gain earned 2.3, 5.8 and 11.0 % a year, and by book value 3.1, 6.6 and 9.1 %; and an article ([Estrada, 2026](https://blog.iese.edu/jestrada/files/2026/03/FEL-05010050.pdf)) that gives 13.1 % a year to a similar rule against
10.3 % of the world index in 1970-2024, before costs, without separating the recent years.

**Data.** Country portfolios of the French library, monthly: the return of the whole market of each country, with dividends, weighted by company size, in dollars and in local currency, and its yearly book value over price. Twenty countries. Malaysia is out because it ends in 2001. The United States and Portugal are in the study and not in this file. The licence does not allow
redistribution, so no file and no series is published.

**The date of each ratio.** The library forms its portfolios at the end of December and follows them for the next twelve months, so the row of a year holds the prices of **December of the year before**. The quality report checks it: the ratio of a row should fall when the market rose in the year before the label, not in the year of the label. The row of a year is used from July of that same
year until June of the next, six months after its price, so that the accounts were public.

**The rule, one version, with no parameter tried:**

- **Past gain:** the return of the twelve months before the one held, without the last of them, in dollars.
- **Book value over price:** the last row allowed by the paragraph above.
- **Countries of a month:** those with both signals.
- **Third:** a third of those countries, rounded to the nearest whole number (7 of 20), at equal weight, chosen at the end of a month and held for the next one.
- **Book:** half in the third by past gain and half in the third by book value.
- **Reference:** the same amount in every country of that month.
- **Gain tested:** the return of the book less that of the reference, in dollars, by month.

**What is read.** One cell decides: **half and half, August 2011 to December 2020**, 113 months. **From January 2021 it is closed,** by code and with a test. Each signal alone, in the same months, is described without a verdict.

January 1978 to July 2011 only checks that the rule is a good copy, and it is not evidence. Published, over the mean of the three thirds: 4.6 points a year by past gain and 2.8 by book value. The copy is called good if each signal earns at least half of its figure. If not, it is said next to the result, and nothing in the rule is changed.

**Assumed effect:** two thirds (§16) of the mean of both figures, 3.7 points: **2.5 points a year**. The cell is registered if it finds it at least 80 % of the time at 0.05, two-sided. The error is the larger of the two of the test. If it does not reach it, the idea is closed. Nothing above changes afterwards to make it enter.

**Test, two-sided, the larger p-value of two,** 10,000 times each, seed 0:

- Bootstrap by calendar months.
- **Exchanged countries:** the whole table of positions is given to the countries in a random order, the same one in every month. It keeps the turnover, the number of countries and the calendar of the book, and breaks its link with what each country earned.

**Answers,** all of them needed:

1. **It exists:** p of 0.05 or less, with a positive gain.
2. **It is stable:** positive in two thirds of the complete years, 2012 to 2020, that is, in six of nine.
3. **It does not come from one place or moment:** positive without each country in turn, without its three best months, and carried out one month later.
4. **It pays the costs of today:** the gain is above the yearly cost.

**Costs, of European funds of one country.** One side: half the spread plus a commission of 5 bp (§26). The spread is the average quoted for orders of 25,000 euros in June 2026 on Borsa Italiana, the cheapest fund of each country. A country without a figure there pays 20 bp, about twice the dearest one measured. What is traded in a year includes returning to equal weights. The yearly fee is
that of the funds held, less the mean fee of all the countries; without a figure, 0.50 %. The reference is taken as free of trading costs, which is against the book. Countries without a fund are listed and stay in the map: it measures whether the effect exists.

**Validation,** after registering and before the run: 2,000 random books on the same months, with signals that know nothing. One changes every month and the other every July, each as persistent as needed to replace the same share of its third as the real one. At most 5.8 % may have p below 0.05, and at most 12 % with the bootstrap alone (§16). If it fails, it stops.

**Described, deciding nothing:** each signal alone; in local currency; each half of the period; each year; only the countries with a fund; 1978 to July 2011.

**What follows.** No strategy from this map alone: only 2021 onwards would be left to test it, five years. If it gives every answer, value and momentum in countries can enter a later study of a portfolio (§25). If not, the idea is closed without variants.

**Outcome of the preparation, 27 December 2026.** `half` has a power of 86 % and goes to registration ([DATA.md](DATA.md) §30). The date of the ratios is confirmed: their change has a correlation of -0.93 with the market of the year before the label, and of 0.02 with that of the label. No gain was read, nor its sign, and nothing from 2021 on.

**Outcome, 27 December 2026.** H31 ([RESULTS.md](RESULTS.md)): -0.3 points a year (-1.9 to 1.3), p = 0.71. No discovery and no strategy. The copy of the study is good: 3.2 points by each signal in 1978-2011. Closed without variants, and 2021 onwards stays unread for this idea.

## 29. Chart signals on daily closes of stock sectors

Chartists buy a new high, sell a new low, follow the 200-day average and trade figures that a price completes. The question is whether a sector of the US market, after one of those signals, **does better or worse than the other sectors in the same days**. It is a map (§10), not a strategy. **Written on 27 December 2026, before the final counts, noise
and power, and without computing any gain of a signal or its sign.** An earlier draft measured only counts and noise, with other swings for the figures.

**This is not a blind test, and it does not reopen §26.** The study cited there published that buying sectors at their highs earned money in these same years. §26 asked about a whole system, with entries, exits and sizes, against its own average exposure. This one asks what happens after each signal, against the other sectors, with no position to manage.
The high of 60 sessions is the closest to that system, so a positive answer there would be partly known beforehand.

**Data.** The 49 sectors of §26, daily, July 1926 to **December 1999**, through `sectors.load`. The same reserve holds: 2000-2023 for a strategy, and 2024 on closed. The price of a sector is its accumulated return **with dividends**, so its highs come a little earlier than on a chart without them. **There is no high or low of the day:** levels and figures are those of closes, and
candles cannot be studied.

**The signals, one definition each, with no alternative tried.** All need the last 252 sessions complete, and all are known at the close of day *t*:

| Cell | Signal at the close of *t* | Side |
|---|---|---|
| `high 252` | Above the highest close of the 252 sessions before | For |
| `low 252` | Below the lowest close of the 252 before | Against |
| `high 60` | Above the highest close of the 60 before | For |
| `low 60` | Below the lowest close of the 60 before | Against |
| `average up` | Above its average of 200 sessions, and not above it the day before | For |
| `average down` | Below its average of 200, and not below it the day before | Against |
| `double` | Double or triple bottom, or top, of §17 | That of the figure |
| `head_shoulders` | Head and shoulders of §17, in both directions | That of the figure |

- **First signal only:** it counts if the same condition, on the same side, was not met in the 60 sessions before (`high 252`, `low 252`) or in the 20 before (the rest).
- **Figures** use the detectors of §17 as they are, on closes: the close stands for the high and the low, and the ATR(14) is 1.4 times the mean absolute change of 14 sessions, the substitute of §26. Swings are of 2 ATR. The stop and the objective only decide whether the figure is valid, not when it ends.
- **Horizons:** 5 and 20 sessions, from the close of *t + 1*. Sixteen cells.

**Gain of a signal:** the return of the sector over the horizon less the mean return of the other sectors in the same sessions, times the side. Positive means that the chart was right. It is averaged over the signals, in basis points, because costs are in basis points. Signals whose horizon is incomplete are dropped.

**One more cell, `near`, the only one with a published figure.** [Hong, Jordan and Liu](https://ideas.repec.org/a/eee/pacfin/v32y2015icp111-130.html) sort industries by how close they are to their high of the year. **The paper could not be read,** only its abstract and a [summary](https://www.cxoadvisory.com/technical-trading/the-industry-52-week-high-effect/): 0.60 % a month,
taken here as the six industries nearest to their high less the six farthest, of 20, held for six months, July 1963 to 2009. Whether they skip a month is not known.

- **Rule:** at the last close of each month, price over the highest close of the last 252 sessions. The nearest third of the sectors, at equal weight, traded at the close of the next session and kept for six months. The book is the mean of the last six thirds, and each returns to equal weights every month.
- **Gain:** that book less the same amount in every sector, by month. A sector without a price on a day counts as the mean of the rest.
- **What decides: 1928-1962,** 420 months that the study did not use. July 1963 to 1999 only checks the copy and is no evidence. The copy is called good if it earns at least half of the published figure for this side, 15 bp a month. If not, it is said, and nothing changes.

**Is it only momentum?** A sector at a high has already risen, and sectors that rose tend to go on rising. So there is a second comparison, against **the five cases most alike in what they had gained over the other sectors in the last 20, 60 and 252 sessions**.

- **A case** is another sector on any session of the same year, on which the condition of the signal, on the same side, was not met in the sessions of the first rule above, that day included. Alike: the smallest distance, each gain divided by its dispersion among those cases. The gain of a case is also measured over the other sectors of its own days, so the days need not be the same.
- **In `near`,** the same book built with the part of the closeness that the three past gains do not explain, by a regression among the sectors at the end of each month.
- What difference in past gains is left is published.

*Changed once, on the same day, after the counts and before the noise, the power or any gain.* The first version took the five sectors most alike on the same day. With 49 sectors nobody alike was left without the signal: those at a high of 252 sessions had gained 3.3 points more than the rest in the year, and 7.8 more than their supposed equals. It could not answer the question.

**Assumed effect** (§16): in `near`, two thirds of half of the published figure, since only one of its two sides is bought: **20 bp a month**. In the rest, twice the cost: **52 bp**. In 5 sessions that is a lot to ask of a sector, so the power to see just the cost, 26 bp, is published too, and decides nothing.

**Power:** a cell is registered if it finds that effect at least 80 % of the time at 0.05 / 17, two-sided, against the other sectors. The error is the largest of those of the test. It is computed from gains less their mean, which is not printed, and from displaced signals. Nothing above changes afterwards to make a cell enter. If none enters, the idea is closed.

**Test, two-sided, the largest p-value,** 10,000 resamples:

- Bootstrap by calendar months, all sectors together, and the same by quarters, because 20 sessions cross from one month to the next.
- **Displaced signals:** the whole table of signals moved by the same number of sessions in every sector, end to end, for every shift of 252 or more in both directions. The gain is compared with the mean of the displaced ones, so that a sector that always did better and gives more signals does not pass for an effect.
- In `near`, bootstrap by months, and **exchanged sectors** as in §28.
- Benjamini-Hochberg at 0.05 over the seventeen candidates, where those not registered count as p = 1.

**Answers,** all of them needed for an effect that could feed a strategy:

1. **It exists:** a discovery. A negative one says that the chart is wrong, and the rest is then asked of that side.
2. **It is stable:** the same sign in two thirds of the complete years and of the sectors with 20 signals or more.
3. **It is not a mirage of stale prices:** before 1963 many shares did not trade every day, and that creates false continuity. Entering one more day later, it keeps the sign and at least half of the gain. In 1963-1999 alone, too. In `near`, whose years are all old, only the first is asked, and that caution goes with its result.
4. **It is not only momentum:** in the second comparison it keeps the sign, with p below 0.05 in the bootstraps by months, quarters and years, since the cases compared come from the whole year (in `near`, in the test of the cell). It is one more condition on a discovery, so it is not corrected again. A cell with little power here can exist and still not be told apart from momentum.
5. **It pays the costs of today:** above **26 bp** for a round trip (§26). In `near`, above what is traded in a month times 13 bp.

**Validation,** before registration, on the registered cells: 2,000 maps in which each session keeps or changes the side of its returns around their average, the same for every sector, as in §26 but in logarithms, because one sector once rose more than 100 % in a day and that has no mirror image. The detectors and the test run again. At most 5.8 % may have p below 0.05 in any cell, and at most 5.8 % of the maps any discovery. The bootstraps alone may reach 12 %. If it fails, it stops.

**Described, deciding nothing:** decades, each side of the figures, the result without its three best years, 12 sectors instead of 49, costs of 1.5 times, and without paper and business services, whose prices jump by more than half in a day in 1929-1935 (DATA §31).

**A strategy** would be trial 10, on 2000-2023, with its rules, power and criteria written before reading anything there.

**The strategy after H32,** written on 27 December 2026 with its result known, and before computing any power. One cell met every answer, `low 60` at 20 sessions, with 26.7 bp for each signal.

- **Rule:** the 12 sectors, 2000-2023. After a `low 60`, a twelfth of the money is against that sector and for the other eleven, at equal parts, for 20 sessions from the second one after the signal. No other choice.
- **Cost:** 26 bp for each signal, half on the first session and half on the last. It is the least it can be: it leaves out what the other side costs, a fund of the others or the loan of the shares.
- **Assumed effect: two thirds of the map, 17.8 bp,** because the cell was the best of fourteen and the strategy uses other years. The power with the whole effect, 26.7 bp, and with the top of its interval, 39.2 bp, is published and decides nothing.
- **Criteria:** those of the strategy of §26, with the drawdown of this book alone, which has no market in it.
- **Noise:** real signals of 2000-2023 moved by 252 sessions or more, with the effect planted. No gain of the rule in those years can be computed by the code. **Below 50 % it is not registered.**

**Outcome of the preparation, 27 December 2026: fourteen cells of seventeen have power** ([DATA.md](DATA.md) §31). Out: `low 252` at 20 sessions (73 %), `head_shoulders` at 20 (51 %) and `near` (24 %), the only one with a published figure. No gain was read.

**Outcome, 27 December 2026: one discovery, `low 60` at 20 sessions, and no strategy** ([RESULTS.md](RESULTS.md), H32). It earns 26.7 bp and costs 26. The power of its strategy is 0 %, also with the top of the interval, so it is not registered. The idea is closed.

## 30. A model that only sees the drawing of the price

**Written on 27 December 2026, before any result of §29, so that nothing learnt there can shape it.** The question is whether the shape of the last 60 closes says anything about what comes next: the machine version of an eye trained on charts. If it finds nothing with little noise, most figures of that length are answered at once in these data. It is a map (§10).

**Not blind either.** [Jiang, Kelly and Xiu](https://economics.yale.edu/research/re-imagining-price-trends) published that a network that looks at charts of single stocks earns money, mostly in the first week, and that a simple version comes close if the price is always put on the same scale. No study with sectors was found.

**The rules:**

1. **Input:** the last 60 accumulated closes of each sector, taken to 0 at their lowest and 1 at their highest. Nothing else: no date, no name, no volatility.
2. **Target:** whether the sector does better than the median of the others in the next 20 sessions, entering one day later.
3. **One model:** a penalised regression on those 60 values and on 500 fixed nonlinear combinations of them, drawn at random with a seed. The penalty is chosen only inside the years of learning.
4. **Learning:** from everything before, again every year, leaving 21 sessions in between. First forecast, January 1937.
5. **Book:** every 20 sessions, the third of the sectors with the best score, at equal weight, against every sector at equal weight.
6. **Two cells,** 49 and 12 sectors, and **two questions:** whether it earns, and whether anything is left after taking away the gains of the last 20, 60 and 250 sessions.

The reserve is that of §29: the map reads until December 1999. What these rules leave open (the form of the combinations, the grid of penalties, the assumed effect, the test and its validation) is written here before any gain of the model is computed, and after measuring on made-up prices how much it is able to learn.

### What the rules left open

Written on 27 December 2026, after measuring what the model learns from planted shapes (DATA §32) and before its turnover, its noise, its validation or any gain. The result of §29 was known by then. The six rules have not been touched, and these choices were in the code before the planted shapes were measured, which changed none of them.

- **Combinations:** 500 of the form max(0, w·(x − ½) + b), with normal w and b drawn once with seed 30, of deviations 1/√60 and 1/√12, so that both parts have a similar size. A sector needs 60 sessions in a row with a price.
- **Target:** half above or below zero. A sector whose next 20 sessions are not complete counts as zero.
- **Penalty:** six values, from 0.001 to 100 times the variance of a standardised input. Each year uses the one whose forecasts, made with only the past, had the least squared error over all the earlier years since 1932, leaving out the last 21 sessions of each. Inputs are standardised with the years of learning.
- **Learning:** every session and sector, equal weight. The last one learnt from is the 22nd before the first of the year, whose horizon ends the session before that one. Each cell learns only from its own sectors.
- **Book:** decided at a close, bought at the next one, so it earns from two sessions later (§29). 16 sectors of 49 and 4 of 12. A sector that loses its price earns the mean.
- **Without momentum:** at each decision, a regression among the sectors of the score on the gains of the last 20, 60 and 250 sessions, and the same book with what is left.

**Costs:** what the book really buys and sells in each period, times 13 bp (§26). The reference trades for free.

**Assumed effect: just the cost.** There is no published figure for sectors. §16 would then assume twice the cost; this asks for more power, because an effect below that size could not feed a strategy and one above it would be seen even more often. **Power:** a cell is registered if it finds it at least 80 % of the time at 0.05 / 2, two-sided. That is the gain of the model, not that of someone who knew the shape: DATA §32 says how far apart they are.

**Test, two-sided, the largest p-value,** 10,000 resamples:

- Bootstrap by periods of 20 sessions, and by three periods together.
- **Displaced books:** the whole table of positions moved by the same number of periods, end to end, for every shift of 13 or more both ways.
- Benjamini-Hochberg at 0.05 over the two cells, where one not registered counts as p = 1.

**Answers,** all of them needed for an effect that could feed a strategy:

1. **It exists:** a discovery. If it is negative, the model learnt something that later turned around, and it feeds nothing.
2. **It is stable:** the same sign in two thirds of the 63 years.
3. **It is not a mirage of stale prices:** entering one more day later, and in 1963-1999 alone, it keeps the sign and at least half of the gain.
4. **It is not only momentum:** the book without momentum keeps the sign, with p below 0.05 in the same test.
5. **It pays:** above its own cost.

**Validation,** before registration, on both cells: 2,000 maps in which the windows are the real ones and each block of about a year of sessions receives the future of another one, all sectors together. No block keeps its own, so every window is at least 250 sessions away from the future it gets. The model learns again in each. Limits of §16: at most 5.8 % with p below 0.05 in either cell, with momentum or without it, at most 5.8 % of the maps with a discovery, and at most 12 % for the bootstraps alone. If it fails, it stops.

**Described, deciding nothing:** decades, the result without its three best years and without each sector, costs of 1.5 times, and the penalties chosen.

**Outcome of the preparation, 27 December 2026: the validation passed and both cells have power,** 88 % with 49 sectors and 82 % with 12 ([DATA.md](DATA.md) §32). No gain was read.

**Outcome of the map, 27 December 2026: both cells are discoveries, and neither is more than momentum** ([RESULTS.md](RESULTS.md), H33). The model earns 15.0 and 17.2 bp a period, and 5.2 and 4.0 without the past gains, with p of 0.10 and 0.29. The idea is closed and no strategy follows.

## 31. Choosing maturities inside the government debt of each country

Pension funds, insurers and banks need bonds of given maturities and may pay too much for them. Whoever does not need them could buy one maturity and sell another with the same exposure to interest rates, so that it is not a bet on whether rates rise or fall. The question is whether, inside one country, **the maturities that pay most if
nothing changes (carry), and those that did best in the last year (momentum), earn more than the others**. It is a map (§10), not a strategy. **Written on 27 December 2026, before the final noise, costs and power, and without computing any gain of the rule or its sign.** An earlier draft measured only noise and chose the two cells by their power.

**This is not a blind test.** What had been seen when this was written:

- [Koijen, Moskowitz, Pedersen and Vrugt](https://research-api.cbs.dk/ws/files/57294842/lasse_heje_pedersen_et_al_carry_acceptedmanuscript.pdf): carry between maturities in the United States, a Sharpe ratio of 0.68 before costs, 1971-2012.
- Durham (Federal Reserve Bank of New York): momentum between maturities, 0.46 on average in the United States, 1985-2013. It is not found in the United Kingdom, and in Japan it is weak and irregular.
- Brooks and Moskowitz use the same curves, 1971-2016, to compare countries with one another. Here the comparison is inside each country.

**It does not reopen the ideas on bonds of §11 and §12 of DATA.md.** Those bought or sold the ten-year bond of each country, at month ends or by trend and carry. Here the ten-year bond has no part, and no position gains if all the rates of a country move alike.

**Data.** Curves of government yields at the last session of each month: the United Kingdom (Bank of England, 1979), Germany (Bundesbank, September 1972) and Japan (Ministry of Finance, September 1974). A curve may be at most 5 days older than the end of its month. Files and conditions are in DATA §33.

- **Short rate:** three months. Deposits in pounds and yen at the end of the month (from late 1979), and the interbank average of the month in Germany, known when it ends. A country has no months before its short rate. A rate that is missing is the last one known, for two months at most.
- **Japan is quoted at par,** as bonds with coupons. Its gain is that of a bond bought at par and sold a month later, not that of a zero-coupon bond.
- **Interpolation.** A bond of 5 years has 4 years and 11 months a month later. The Bundesbank publishes the parameters of its curve, which give that yield exactly. In the other two it is a cubic through the four nearest published maturities. A straight line would invent up to 19 bp of price in a month.

**What is read.** Until December 1999. **From January 2000 it is closed,** by code and with a test. The United States (Federal Reserve, August 1971 to 1999) only checks that carry is a good copy of the published one: it is called good with a Sharpe ratio of 0.34 or more, half of the published figure. If not, it is said next to the result, and nothing changes.

**The rule, one version, with no parameter tried:**

- **Maturities:** 2, 3, 5, 7 and 9 years.
- **Carry:** what each one earns over the short rate in the next month if the curve stays as it is.
- **Momentum:** its mean monthly gain in the last twelve months without the last of them.
- **Weights:** those that add up the most signal, with each weight between -1 and 1 and no duration in all.
- **Size:** each country at 5 % of volatility a year, by what the positions of today would have done in the previous 36 months, 12 at least.
- **Countries:** the sum of those present in the month. One that enters adds its risk and does not take it from the others.
- **Moment:** decided at the end of a month and held for the next one, at the prices of the same curve, because Germany has no other in the month. Answer 3 covers this.

**Two cells can be registered:** `carry`, and `half`, the mean of the positions of carry and momentum. Momentum alone is described without a verdict.

**Assumed effect,** two thirds of what is published (§16): a Sharpe ratio per country of 0.45 in carry and 0.31 in momentum. In `half`, 0.76 over the root of `2 + 2r`, with `r` the measured correlation of both. A cell is registered if it finds it at least 80 % of the time at 0.05 / 2, two-sided. The error is the larger of two bootstraps, by
months and by whole years. If no cell reaches it, the idea is closed. Nothing above changes afterwards to make one enter.

**Test, two-sided, the larger p-value of two:** bootstrap by months and by whole years, 10,000 times each, seed 0.

**Answers,** all of them needed:

1. **It exists:** p of 0.025 or less, with a positive gain.
2. **It is stable:** positive in two thirds of the complete years and in two of the three countries.
3. **It holds when decided a month later:** the same sign and at least half of the gain. These curves are smooth fits. If a maturity looks high by mistake and is corrected in the next month, carry earns something that nobody could have collected.
4. **It is more than a fixed position.** The gain is split in two: that of the average positions of each country, always held, and that of what changes around them. The part that changes is positive and at least half of the total. Both are published.
5. **It pays its costs:** the gain is above the cost of each period. One side is the larger of the two tables of DATA §11 and §12 for that year (6 bp until 1992, about 2 bp later). It pays for what changes hands and for four changes of contract a year on all that is held. The cost at the prices of 2003 is described.

**Validation,** before the run: 2,000 maps in which each whole year keeps or changes its sign at random, the same for both cells. The limits are those of §16: at most 12 % of p-values below 0.05 in the worst cell, and 5.8 % over both cells and of maps with a discovery. If it fails, it stops.

**A second check, on invented curves:** each real curve is taken as true, its next move is worth nothing on average, and an error is added to every maturity. The carry that appears is false. It is published for errors of 1, 3 and 5 bp, gone in a month or lasting, decided on time and a month late.

**Described, deciding nothing:** momentum alone, each country, each decade, without the three best years, without Japan before 1986, and with costs one and a half times higher.

**What follows.** No strategy from this map alone. One would need countries with futures on several maturities, the years from 2000 on, and its own power. If the cells fail, the idea is closed without other maturities, windows or countries.

**Outcome of the preparation, 27 December 2026.** `half` has a power of 87 % and goes to registration. `carry` stays at 77 % and is not registered ([DATA.md](DATA.md) §33). The assumed effect of `half`, 465 bp a year, is below the cost of its time, 497, so the fifth answer would be met about 41 % of the time even if the effect is there. No gain was read, nor its sign, and nothing from 2000 on.

**Outcome of the map, 27 December 2026.** H34 ([RESULTS.md](RESULTS.md)): 244 bp a year (-31 to 513), p = 0.080, against a cost of 497. No discovery and no strategy. The copy of the study is not good: carry in the United States has a Sharpe ratio of 0.25, under the 0.34 required. Closed without other maturities, windows or countries, and 2000 onwards stays unread for this idea.

## 32. The payment cycle at the end of the month in US stocks

[Etula, Rinne, Suominen and Vaittinen](https://acris.aalto.fi/ws/portalfiles/portal/40965155/hhz054.pdf) (Review of Financial Studies, 2020) say that pensions, wages and bills fall due at the end of the month. Those who have to pay them sell stocks some days
before, which pushes prices down, and prices recover afterwards. The question is whether it happened **in the years before their sample**. It is a map (§10), not a strategy. **Written on 27 December 2026, before the final noise and power were computed.** An
earlier look measured the noise only, with the mean removed and the sign hidden.

**It is not blind.** Ariel (1963-1981) and Lakonishok and Smidt (1897-1986) had already published that US stocks rise in the last session of a month and the first ones of the next. What nobody is known to have measured in these years is the part before the
end of the month: the fall and the recovery until T-1. That is the cell `before`. If only `cycle` came out, it would add little to what is known.

- **Data.** Daily excess return of the US stock market over the bill, weighted by value, from the French library, in the frozen copy of DATA §7. Nothing is downloaded.
- **What is read.** Months of January 1927 to November 1979. December 1979 would need sessions of 1980. This goes past the cut of §16 for US stocks (1974), for another question. The study starts in 1980.
- **1980-2013 only checks the copy of the rule,** when the map runs, and decides nothing. Published, July 1995 to 2013: -17 bp from T-8 to T-4 and +77 from T-3 to T+3. The copy is called good if both are within 10 bp. 2014 onwards and the other regions stay sealed by code.
- **Calendar.** T is the last session of a month. Windows are counted in sessions and are those of the study. A Saturday was a session until May 1952 and counts as one. The calendar of sessions is taken as known in advance, which was true except for closures
  decided at short notice, such as March 1933. A closure moves no window: the next session is the next one there was.

| Cell | Mean day of | less mean day of | Published | Assumed, two thirds (§16) |
|---|---|---|---|---|
| `cycle` | T-3 to T+3 | T-8 to T-4 | 77/7 + 17/5 = 14.4 bp a day | 9.6 |
| `before` | T-3 to T-1 | T-8 to T-4 | 25/3 + 37/5 = 15.7 bp a day, both less the average day | 10.5 |

- **Power** at 0.05 / 2, two-sided. A cell is registered with 80 % or more. If neither reaches it, the idea is closed. The power with a half and with a third of the published figure is published too and decides nothing.
- **Test,** each month with the same weight, the largest p-value of three:
  - bootstrap by months, 10,000 resamples;
  - bootstrap by whole years;
  - **random dates** (§16): T moves back between 0 and 20 sessions, at random in each month, 10,000 times.

  The error used for the power is the largest of the three. Benjamini-Hochberg at 0.05 over the registered cells.
- **Answers,** all of them needed:
  1. **It exists:** a discovery with a positive difference.
  2. **It is stable:** positive in two thirds of the 53 years, in 1927-1952 and in 1953-1979.
  3. **Both parts are there:** the mean day of the fall is below the other days, and the mean day of the rise is above them. The other days are those from T+4 to nine sessions before the next T. No significance is asked.
  4. **It pays:** what the days of the rise gain over as many average days of 1927-1979 is more than a round trip, 3.1 bp (DATA §15, contracts for difference, the dearer of the two). That is seven days in `cycle` and three in `before`. The cost is today's. At the
     commissions of those years nobody could have earned it, so the answer is about its size.
- **Validation,** before registration, 2,000 maps of each kind through the whole test:
  - **random signs:** the real months without their mean, with a random sign by year;
  - **made-up markets:** stretches of 63 real sessions, taken at random and laid one after another on the real calendar. They keep the link between one day and the next and the calm and nervous periods, and lose the calendar. In those years prices followed the
    day before, because many stocks did not trade daily. This checks that such a link does not invent the effect: the mean gain over those markets must stay within 0.5 bp a day of zero.

  Limits of §16, for each kind: at most 12 % of false alarms at 5 % in the worst cell, and at most 5.8 % over all the cells and in the share of maps with a discovery. If it fails, it stops.

**Described, deciding nothing:** the first days alone (T to T+3 against the other days), months that end on a Friday, months with sessions on Saturday, decades, the difference in units of the volatility of the 63 sessions before T-8, and the windows moved with the
time to deliver a sale.

**Time to deliver.** With a sale paid *n* sessions later, the last sale that brings the cash by T is that of T-*n*. The study has *n* = 3 and the fall ends at T-4. The moved windows are T-*n*-5 to T-*n*-1 for the fall, and from T-*n* for the rise.

| Years | n | Source |
|---|---|---|
| Until 1932 | 1 | [SEC, 1993](https://www.finra.org/rules-guidance/notices/93-77): the New York exchange paid the next day in the 1920s. The end, 1933, is from [a secondary source](https://www.moneyness.ca/2017/09/the-siren-call-of-t0-or-real-time.html) |
| 1933-1952 | 2 | The same secondary source, and the SEC for the American exchange, two days before 1953 |
| 1953-1961 | 3 | SEC, for the American exchange |
| 1962-1967 | 4 | SEC, for the American exchange, and for the whole market just before 1968 |
| 1968-1979 | 5 | SEC |

The sources do not agree: [another](https://jasonzweig.com/why-wait-three-days-to-get-your-cash-after-you-trade/) puts the second day in 1938 and the third in 1946. The changes are placed at the start of a year because no month was found. This is why it only describes.

**What it cannot say.** Whether the effect is alive. A positive result says that it existed before anyone published it. If the cells fail, the idea is closed without other windows or markets.

**Outcome of the preparation, 27 December 2026.** `cycle` has a power of 95 % and `before` of 87 %, so both go to registration ([DATA.md](DATA.md) §34). If the assumed effect is there, every answer would be met 72 % and 62 % of the time; stability is the hardest. No gain was read, nor its sign, and the validation has not been run.

**What a strategy would need, written on 27 December 2026 after H35 and before its power was computed.** Bought from T-3 to T+3 with futures and out the other days, against holding the same amount every day. It could only be tested in what stays sealed: the United States since 2014, and Europe, Japan and Asia Pacific since 1990. Nothing of that is opened.

- **Noise:** the months of 1980-2013 in the United States, without their mean, for every market and year. For the regions, a correlation of 0.6 between markets, and 0.3 as a favourable case. Both are assumptions.
- **Gain:** two thirds and one third of the published 48 bp a month over average days. **The lower one decides,** because in the maps of this project what was left after a study was published was 41 % at most.
- **Costs:** 2.8 bp a round trip in the United States and twice that abroad.
- **Bar:** only the Deflated Sharpe Ratio, as strategy number 10 (a z of 3.22). The other criteria can only lower the chance. If this ceiling is below 50 %, no strategy is proposed.

**Outcome, 27 December 2026.** H35 ran: `cycle` meets the four answers and `before` none ([RESULTS.md](RESULTS.md)). The strategy has a ceiling of 1 % to 2 % in the case that decides, with all that is sealed, and of 44 % in the most favourable one. No strategy is proposed and nothing sealed was opened.

## 33. Auctions of Japanese government debt

The state says in advance when it will sell debt. The dealers who must bid may sell some days before to make room, which would push prices down, and prices would recover once the new debt is placed. The question is whether **Japanese government bonds fall in the days before each auction and recover after it**. It is a map (§10), not a strategy.
**Written on 27 December 2026, before the final noise, costs and power, and without computing any gain around an auction or its sign.**

**What had been seen when this was written:**

- [Lou, Yan and Zhang](https://www.fmg.ac.uk/sites/default/files/publications/DP684.pdf) (2013): in the United States, January 1980 to June 2008, the gain of the five days after an auction less that of the five days before is 8.9 bp in the two-year note (332 auctions), 22.5 in the five-year (210) and 23.8 in the ten-year (132, t = 1.78, weak).
- Beetsma and others: little or nothing in Germany, more in Italy. A short search found no study of Japan, which does not prove that there is none.
- A draft of the noise, with the mean removed, for **four possible ends of the sample** (2015, 2017, 2020 and 2022). December 2020 was chosen with their power in view, 80 %, 88 %, 94 % and 93 %. No gain was seen.
- The calendar of auctions, and the share of the effect that random dates would still contain, which uses dates only.

**What it reads that others left closed.** The cut of §16 for bonds is 1997, and §31 closed the Japanese curve from January 2000. Both are passed here, for another question. It also reads days at the end of the month that the study of §11 of DATA.md left unread in Japan. Whoever comes back to those ideas has to count this reading. **From January 2021 everything is closed,** by code and with a test.

**Data.** Dates of the auctions from the list of the Ministry of Finance, and its daily yields by maturity, taken at 15:00 (files and conditions in DATA §35). Only the dates of the list are used, never its prices.

**One cell, `japan`.** Auctions of bonds of 5, 10, 20 and 30 years, April 1989 to December 2020, each with the yield of its own maturity and the same weight.

- **Daily gain:** a bond bought at par at the yield of a session and valued at that of the next. Interest and financing are left out: they are nearly the same on both sides of the difference.
- **Gain of an auction:** the five sessions after it less the five before. The day of the auction counts as before, as in the study.
- **Unit:** divided by the standard deviation of the daily gain in the 63 sessions that end before the first of the ten, times the square root of 10. An auction without that history, without a yield on its day, or whose window leaves the data is dropped and counted.
- **Assumed effect: 0.12.** In that unit the published figures are 8.89 / 16.24, 22.54 / 34.48 and 23.84 / 49.75, each over the square root of 10: 0.17, 0.21 and 0.15, with a mean of 0.18. Two thirds are 0.12 (§16). The power with a half, 0.09, and a third, 0.06, is published too and decides nothing.
- **Level:** 0.05, two-sided, for a single cell.

**Test,** the largest p-value of three:

- bootstrap by months, 10,000 resamples, all maturities together;
- bootstrap by whole years, the same;
- **random dates that respect the time of the month:** each auction moves to a random month of its own year, at the session of the month of another auction of the same maturity, drawn from the whole sample, 10,000 times.

Windows of different maturities overlap, and the days after one auction may be the days before another. Both bootstraps move together everything that happens in a month or in a year, so the shared noise is not counted twice. As a check, the error is also computed from a single daily book that adds all the positions of each day.

**Random dates contain part of the effect.** Auctions are monthly, so a random date often falls near a real one: a fifth of a true effect stays in them, by the calendar alone. Drawing the session from auctions of the two years around would follow the habits of each period better, but would leave two fifths. It is described and decides nothing.

**Power decides (§16).** The cell is registered only if **both** reach 80 % with the assumed effect: the usual formula with the largest of the three errors, and the share of 2,000 made-up markets in which the whole test finds it. The second includes what random dates take away. The effect is planted in each maturity around its own auctions, half as a fall and half as a recovery. If either falls short, the idea is closed as `cannot be known`.

**Answers,** all of them needed:

1. **It exists:** p below 0.05 with a positive effect.
2. **It is stable:** positive in two thirds of the 32 years, in 1989-2004 and in 2005-2020.
3. **Both parts are there:** the mean day of the five before is below the other days, and the mean day of the five after is above them. The other days are those of the same maturity and year outside every window of that maturity, in units of their own previous volatility. No significance is asked.
4. **It pays:** the effect is larger than four orders per auction (sell, buy twice as much, sell), each of 1.5 bp in a ten-year bond (DATA §11) and in proportion to the duration in the others, in the same unit. The draft already says that since 2010 this cost is larger than the assumed effect.

**Were the dates known five sessions before?** Not shown before April 1999:

| Auctions | Announced | Source |
|---|---|---|
| Until March 1999 | No regular public calendar found. Whether dealers knew the date five sessions before is not known | [History of the Ministry of Finance, 1989-2000](https://www.mof.go.jp/pri/publication/policy_history/series/h1-12/5_1.pdf) |
| April 1999 to December 2001 | Every quarter, one week before the ten-year auction of its last month, dates and amounts of the next quarter | The same, volume on government debt, chapters 1 and 5 |
| Since January 2002 | Always the next three months; announced since October 2001 | The same, and the [debt report of 2026](https://www.mof.go.jp/english/policy/jgbs/publication/debt_management_report/2026/esaimu2026-3-1.pdf) |

It does not change the cell, which asks whether prices moved. It limits the reading: before April 1999 nobody can be said to have been able to trade on it, and the cause, making room for a known sale, is less clear.

**When the result was known.** Ten-year auctions gave it the next morning until March 1991 and at 16:30 from April 1991. It came at 14:30 from April 1993, 14:00 from April 2000, 13:30 from May 2001 and 13:00 from May 2002. The yield is that of 15:00. So since 1993 the day of the auction already holds some of the recovery, and counting it as before can only hide part of the effect.

**Described, deciding nothing:** each maturity; decades; since April 1999, with a public calendar; before and after April 2013 (large purchases by the Bank of Japan) and September 2016 (ten-year yield fixed by it); the day of the auction counted as after, that is, five sessions from it against the five before; random dates of the two years around; and German ten-year bonds, 1999-2020, already studied by others.

**Validation,** before registration, 2,000 maps of each kind through the whole test:

- **random signs:** the real auctions without their mean, with a random sign by year;
- **made-up markets:** stretches of 63 real sessions, all the maturities together, laid at random on the real calendar, before and after September 1999 apart, when the 30-year yield starts.

Limits of §16, for each kind: at most 5.8 % of p-values below 0.05, and a mean effect within 0.005 of zero. If it fails, it stops.

**Left out:** the United Kingdom, whose site answers automatic downloads with a captcha. **What it cannot say:** whether the effect is alive after 2020. If the cell fails, the idea is closed without other windows, maturities or countries.

**Outcome of the preparation, 27 December 2026.** `japan` has a power of 93 % by the formula and 87 % through the whole test, so it goes to registration ([DATA.md](DATA.md) §35). If the assumed effect is there, every answer would be met 62 % of the time at most, because costs are as large as the effect. No gain was read, nor its sign, and the validation has not been run.

**Outcome, 27 December 2026.** The validation passed and H36 ran once: 0.26 units of noise against 0.12 assumed, and every answer is met ([RESULTS.md](RESULTS.md)). The effect is only seen since the calendar is public. No strategy is proposed: at the cost of the ten-year future applied to every maturity it would pay, but in that future alone almost nothing is left since 2010. The years from 2021 stay closed.

## 34. Companies with a cash offer to buy them

A company announces that it will be bought for a fixed amount of cash per share. Its shares usually trade somewhat below that amount until it is paid. Whoever sells is paid at once; whoever buys takes the risk that the purchase
falls through. The question is whether **the buyer of the shares, after the announcement, earns more than Treasury bills**. It is a map (§10), not a strategy. `src.mergers` holds it. **Written on 27 December 2026, before the noise, the
costs and the power, and without computing any gain, its sign or the average distance between price and offer.** Only the wording of 45 documents had been looked at, to write the reader.

**What it reads that others left closed.** §20 keeps the prices of 2017-2023 for a strategy on purchases by insiders. Here 2017-2020 are read, only in companies with an offer. Whoever returns to that idea has to count this reading. **From
January 2021 nothing is read,** neither prices nor documents, by code and with a test.

**List of offers.** The first public document filed with the SEC in 2010-2020 that states a price in cash for the shares: SC TO-C, SC14D9C, PREM14A, PREM14C, SC TO-T, SC 14D9, DEFM14A, DEFM14C and DEFA14A. The last form is
also used for ordinary meetings, so it is opened only if the company reported a new agreement (8-K, item 1.01) from five days before to six after. **No offer is chosen because of what came later,** such as a final document, which would leave out those that broke early.

- **Out:** payment in shares, whole or in part, or in contingent rights; blank-check companies; funds; purchases by a company of its own shares; prices that the reader does not find.
- **One offer per company** until it ends. A later one counts as new only if the earlier one broke before, or a year after the first document if it did not close.
- **Matching:** the entry price is within 25 % of the offer, above or below. Otherwise the price read is taken to be of something else. The entry price is known when buying, so this does not look ahead.

**Entry:** the first price at least one session after the day of the document, if there is one within five sessions.

**Exit, decided by documents and never by the price:**

| End | Evidence | Gain |
|---|---|---|
| Bought | 8-K of the change of control (item 5.01, or 2.01 with 3.01) and withdrawal from the exchange or the register at about the same time | The cash stated in that 8-K; if it cannot be read, the last offer known |
| Broken | 8-K that ends the agreement (item 1.02), without a new one within five days | The first price after that day |
| Lapsed | Neither, and the company still files annual or quarterly reports a year later | The first price after that report |
| Open | None of them, and less than a year left before the cut | The last price before 2021 |
| Unknown | Nothing | Apart, and with the worst case: the last price, less 25 % |

An offer is followed for two years at most. The reader of prices is checked by hand on 40 offers drawn at random: price, day and end. **At least 95 % of the prices have to be right,** or the idea stops.

**Gain of an offer:** cash received over the price paid, less the bill over the same days, less 0.145 times the gain of the US market over bills in them. That is the exposure to the S&P 500 found by
[Jetley and Ji](https://analysisgroup.com/link/f5a479d9a8fb4799b20ff4a989d78a50.aspx) (2010, table 3) in funds that do this. In cash offers [Mitchell and Pulvino](https://www.johnhcochrane.com/s/mitchell-pulvino-characteristics-of-risk-and-return-JF.pdf) (2001, table VI)
find 0.10 in ordinary months and 0.77 in months with falls of over 4 %; the result with those two is described and decides nothing. Subtracting more in the crises would hide the very risk that is being paid.
Dividends are missing from the data, which can only lower the gain.

**One cell, `offers`,** every offer with the same weight, two-sided, level 0.05. Error: the larger of two bootstraps, by quarter and by year of the entry.

**Assumed effect: 1.6 % a year over bills,** times the mean days held.

- Mitchell and Pulvino find about 4 % a year after costs, in 1963-1998.
- After 2002 it is less. Jetley and Ji estimate for these funds 0.80 % a month in 1990-1995 and 0.41 less in 2002-2007: 0.39 % a month, 4.7 % a year. That is not over bills, which paid 2.7 %. Taking away the bill on the part not exposed to the market leaves **2.4 % a year**, after costs and fees.
- The lower figure is used, and two thirds of it (§16): 1.6 %. The power with a third, 0.8 %, and with two thirds of the old 4 %, 2.7 %, is published too and decides nothing.
- Both figures are after costs, and the cell measures before them. The cost is **not** added to the assumed effect; the power with it is described.
- [Selléus and Grøn](https://research-api.cbs.dk/ws/portalfiles/portal/59787496/469842_Master_s_Thesis_Marcus_Selleus_Morten_Gron.pdf) (2018, a thesis) give 4 to 8 % for 1998-2017, all kinds of payment. It is higher, so it is not used.

**Power decides (§16).** The cell is registered only if it finds the assumed effect at least 80 % of the time. If not, the idea is closed, without other terms, thresholds or kinds of offer.

**Answers,** all of them needed:

1. **It exists:** p below 0.05 with a positive gain, also with the unknown ones in their worst case.
2. **It is stable:** positive in two thirds of the years, in 2010-2015 and in 2016-2020.
3. **It pays:** the gain is larger than the cost. The cost is half the spread and half a cent a share when buying, and the same again in the offers that end with a sale. The spread is the larger of the two estimates of §20, in groups of price, over the shares with an offer after their entry, and never under a cent.

**Validation,** before registration: 2,000 maps with the mean removed and a random sign by quarter, at most 5.8 % of p-values below 0.05. If it fails, it stops.

**Paused on 27 December 2026,** before the noise, the costs and the power, and with no gain computed (§35). The downloaded documents are kept.

## 35. Candidates: strategies watched live without being confirmed

**Written on 27 December 2026,** before the costs of any book at the venue where it would be watched. It adds a state between "rejected" and "confirmed". It changes no verdict and no criterion above.

**Why.** The bar of this protocol keeps false discoveries out, but with the samples available it also turns away most real advantages of a normal size. Chance of meeting three of its criteria together (Deflated Sharpe Ratio, drawdown of at most twice the volatility, four of five complete
years positive) by true Sharpe ratio, in 20,000 made-up histories of 2,098 independent normal days, which is optimistic:

| True Sharpe ratio, a year | 0 | 0.5 | 0.7 | 1.0 | 1.5 |
|---|---|---|---|---|---|
| As strategy trial 3 | 0.6 % | 9 % | 19 % | 43 % | 83 % |
| As strategy trial 10 | 0.0 % | 2 % | 6 % | 20 % | 64 % |

An idea that the data cannot judge is not the same as one that failed. Until now both ended in the same place.

**What was known when this was written.** The rule has one book in mind, that of §25. A first version of it met every criterion 48.7 % of the time, with 50 % required (DATA §12). §25 says that below 50 % its line is closed and nothing is changed to rescue it. **That stands for its confirmation:** it would not be
registered, no trial would be spent and no sealed data opened. What is new is that it could be watched. This is a second chance given after seeing a figure of power, though never a gain, and any text about it has to say so.

**To enter, all of these:**

1. **Evidence from outside.** At least two independent studies, covering thirty years or more between them. A result of this repository is not enough.
2. **Not rejected here.** Neither a rejected idea nor a variant or a selection of one, in the market where it was rejected. H6.b, H8 and H14 to H16 cannot enter, nor can momentum in crypto (H4).
3. **It cannot be tested.** Its power as a strategy has been computed and is below 50 %. With 50 % or more it is registered and tested instead.
4. **It pays.** Two thirds of the published gain exceed the costs measured at the venue where it would be traded, funding included. Half of it at least equals them.
5. **It can be traded** by a small account at a venue open to individuals, with an error of rounding of 20 % of the volatility or less, as in §25.
6. **The owner of the project approves it.**

**Before its first observation,** in a commit of its own: the whole rule, the assumed gain and volatility, the costs and the limits below, in numbers.

**It stops, without appeal,** at the first of these:

- its drawdown crosses the limits of PAPER §4, computed with the assumed gain, two thirds of the published one, and never with that of a backtest;
- its measured costs, funding included, exceed the assumed gain over any three calendar months in a row;
- 24 months have passed. Going on needs another dated entry.

Its rule is not touched while it is watched. Any change is another candidate, which starts from zero.

**What it can say.** A candidate is never said to work. After 24 months a true Sharpe ratio of 0.5 gives a t-statistic of about 0.7, so lasting that long only means that it did not break. It never leads to real money by itself: that needs a separate, dated decision. **At most two are watched at once,** because among many one would look good
by chance, and every one is published, the stopped ones too. Entering spends no strategy trial. If it is ever tested on past data, it counts like any other.

**What is explored from now on.** No idea or map starts unless a small account could trade it today at a venue open to individuals. This is checked first, before data or power. The maps still waiting that do not meet it are paused, and those already measured stay published.

## 36. A blind exam of a reader of charts

Written on 28 December 2026, before any chart was chosen. The rules measured here so far are fixed rules. **Question:** does a person who reads charts see something that those rules leave out? A reader decides on 200 charts without knowing the market, the date
or what came next, and is compared with random entries on the same charts. `src.exam` holds the charts and the score.

**The 200 moments,** all in the data that §16 lets a map read (crypto 2020-2022, currencies 2003-2014, indices 2011-2014, gold and silver 2010-2014). No hold-out is touched.

- **100 with a signal** of §17 on 1h: every signal of the play that can be used, because the data cannot judge it (§17), and the rest shared in turns between the other five figures and the four groups of markets.
- **100 at random,** closes of a 1h bar, with as many in each group of markets as the signals.
- **They are chosen without looking at what follows.** The three examples of each definition already drawn are left out, as are moments with under 100 daily bars before them. In crypto the coin has to be in the universe that month. In indices no expiry may lie between 12 days before the moment and 60 after it (§17).
- **Two moments of the same market are more than 60 days apart** and are shown in order of date, so that no chart shows what came after an earlier question not yet answered. The rest of the order is random.

**What the reader sees:** the last 250 daily bars, 250 of 4h and 200 of 1h, the last one of each made only of the minutes before the moment. Prices are rescaled so that the last one is 100. No name, date, volume, or sign of which kind of moment it is. What follows is in another file, which is
not opened until the answer is saved. The list of markets, dates and kinds is in a third one, which is not opened until the end.

**The answer:** buy, sell or nothing. With a trade, a stop, an objective and a confidence from 1 to 3. The stop is at least eight round trips away (§17) and the objective between 1 and 10 times as far as the stop. The reader also says whether the chart was recognised. The first answer counts and is not changed.

**The trade:** entry at the first price after the moment. It ends at the stop, at the objective or after 60 days. If one minute reaches both, the stop comes first, and a gap fills at the open. The result is in R, what is risked.

**The control** is the exact mean of a random entry: the same side, with the same stop and objective in units of ATR(14, 1d), on every chart of the same group of markets, answered or not. A reader who buys everything in a rising sample gains nothing over it. One who picks the right charts, or the right side, does.

**The score:**

- **Main figure, the only one that decides:** mean result of the trades less that of their controls, in R and before costs, which are nearly the same on both sides. Interval and p-value by bootstrap of calendar months, 10,000 resamples. One-sided at 5 %, because the only claim is that the reader does better.
- **Hits:** share of trades that end above zero before costs, against the same share in the controls. It is always given next to the mean, and decides nothing: a near objective raises it by itself.
- **Description only:** mean result after the round trip of §16, without funding; and the main figure by confidence, by kind of moment, by definition and by group of markets. None is a finding, however large.
- Charts recognised by the reader are left out of all of it, and counted.

**Answers:**

| Answer | When |
|---|---|
| `sees something` | p below 0.05. It also pays if the mean after costs is above zero |
| `no sign of it` | Otherwise, if the upper end of the 95 % interval is under 0.2 R, the effect that §16 assumes |
| `cannot be known` | Otherwise, or with fewer than 50 trades |

**How many answers.** The spread of one result is close to the square root of the objective over the stop: 1.4 R with an objective twice as far. Trades needed to see an advantage 80 % of the time:

| Advantage over chance | Share of hits at 2 to 1, against 33.3 % | Trades needed |
|---|---|---|
| 0.2 R | 40.0 % | 310 |
| 0.3 R | 43.3 % | 138 |
| 0.35 R | 45.0 % | 101 |
| 0.4 R | 46.7 % | 78 |
| 0.5 R | 50.0 % | 50 |

**So 200 charts can only find a large advantage.** With 100 trades, one of 0.2 R would be missed more often than not, and the likely answer without a large one is `cannot be known`. This is accepted beforehand. **It is scored once, after the last chart, and never before.** If it ends in `cannot be known`,
another 200 charts may be prepared with these rules and scored apart. They are not added to the first ones.

**Validation, before the first answer:** 2,000 made-up readers who answer at random on the real charts, with at most 5.8 % of p-values below 0.05 (§16). Only the share of false alarms and the spread are printed, never the mean of a side, a group or a kind of moment.

**What it cannot say.** A reader may recognise a famous stretch of a market without saying so. Paper decisions leave out sizes, nerves and trades managed on the way. A good score is a reason to repeat the exam with later data, not a strategy.

## 37. The book of trend, momentum and carry on Hyperliquid's perpetuals: what is measured, before measuring it

**Written on 28 December 2026.** §12 of DATA found that this book asked for about 500,000 dollars in futures, and that contracts for difference cost too much. Perpetuals of the exchange `xyz`, on Hyperliquid, come in small sizes, and what longs pay in funding shorts receive. The question is whether the
book of §25 meets conditions 4 and 5 of §35 there. **No gain is computed:** not of the book, its pieces or any market. Public data only.

**What was known when this was written.** The names, size steps, fee modes and listing dates of the contracts, and the published rules on fees, funding and references. **No funding rate, order book, volume or open interest of these markets had been seen,** and no size or cost of the book with §25's rule. This is a third
version of the same idea after two that fell short, one on power (DATA §12) and one on money, and any text about it has to say so.

**Which contract stands for which market.** Same underlying or the closest one, chosen by what it follows:

| Market of DATA §12 | Contract | What it follows |
|---|---|---|
| Euro, pound | `EUR`, `GBP` | Spot |
| Yen | `JPY`, with the side turned round | Spot, yen per dollar |
| US ten-year bond | `TLT`, at half the notional | A fund of bonds of over 20 years, which moves about twice as much |
| US stocks | `SP500` | The index, without dividends |
| Nikkei | `JP225` | The index in yen points, paid in dollars |
| Crude oil, heating oil, natural gas | `CL`, `HO`, `NATGAS` | Futures, changed over five days each month |

- **Without a contract: ten.** Canadian, Australian and New Zealand dollars, franc, both krone, the German, British and Japanese bonds, and gasoline. They are dropped, and their risk goes to the rest of their class. Brent does not replace gasoline: it would be crude twice.
- **Gold and silver enter, copper does not.** The assumed effects of commodities in §25 come from studies whose baskets hold metals ([Moskowitz, Ooi and Pedersen, 2012](https://doi.org/10.1016/j.jfineco.2011.11.003), among them), so three energy contracts alone are further from the evidence than five commodities. They use the
  prices of DATA §8, from 2010, less the dollar rate, and join energy in one class. They have trend and momentum but no carry, because no futures curve is at hand. Copper has no prices in this repository.
- **The Nikkei** stays while its source is under discussion (DATA §37). Everything is also given without it, and without the metals.
- **Liquidity:** a contract needs 1,000,000 dollars traded in the last 24 hours and as much in open interest, in the median of the samples. One that fails is dropped. Neither funding nor price is a reason to choose or drop anything.

**The book** is that of §25 with those markets: signals, ranks, sizes and dates unchanged. Average positions are those from 2013 to 17 February 2023. A class with one market has only trend.

**Size.** The error of rounding is the volatility of the difference between the book that can be held and the exact one, over that of the exact one. Positions are rounded to the size step of each contract at its current price, and a change of less than 10 dollars, the minimum order, is not made. The limit is 20 %. The table uses round sizes
of account from 500 to 25,000 dollars.

**Costs,** by the year, as a share of the capital, with the book at 10 % of volatility:

1. **Trading:** what the book trades in a year, times the taker fee plus 1.5 times the measured slippage of an order of 1,000 dollars. Fees by contract: 0.9 bp with the reduced fee and 9 bp without it ([fees](https://docs.trade.xyz/perpetuals/mechanics/fees)). Slippage is the mean of all the samples of the book of orders.
2. **Funding:** average long and short holdings, times the mean funding of each contract from its listing to **31 March 2026**. Nothing later is asked for or shown: it is kept for another study. With less than 30 days of data: `GBP` takes the mean of `EUR` and `JPY`; `SP500` that of `XYZ100`; `HO` that of `CL`; anything else the rate below.
   The formula gives **5.5 % a year paid by longs** when the premium is small, and zero in currencies: half of 0.01 % every eight hours ([funding](https://docs.trade.xyz/perpetuals/mechanics/funding)).
3. **Interest that a perpetual does not pay.** The published gains are over cash: a currency earns its rate less that of the dollar, a bond its yield less the short rate, and a future the slope of its curve. These contracts follow a price and nothing else, so a long position loses that carry and a short one keeps it. The cost is each position times
   the carry of its market on that day. For gold and silver it is minus the dollar rate. Stock indices: a dividend of 2 %, assumed, less the dollar or yen rate. **It is an amount of interest and not a gain:** no move of a price enters. If carry were mostly interest, a perpetual could not earn it, and this is where that would show.

The sum of the three decides. The first two alone are published next to it. The collateral earns nothing, which costs the short rate on the whole account against leaving it in a bank; it is written down apart, since the gain assumed is over cash.

**Sides.** What decides is the average real holding, long and short, of each market. Two more are described: random sides each month, with the mean and the worst 5 % of years, and **everything long,** with the larger of the measured funding and 5.5 %.

**The assumed gain** is the lower case of §25: by class, with its breadth for the markets held here, and never above its figure by piece. The yearly gain is the sum, over pieces and classes, of the volatility that each has inside the book times its Sharpe ratio. "Half" takes half of the published figure where that is lower than what H29 measured.

**What decides,** with normal costs and the average holding:

- **Condition 4:** the gain with two thirds is above the three costs, and with half it at least equals them.
- **Condition 5:** the error of rounding is 20 % or less in an account of 5,000 dollars or smaller.

If condition 4 fails, the line is closed, and the study of its power with it. Nothing is changed to rescue it. If the answer would change with three times the slippage, it is provisional, because the samples come from few hours and days.

**Added on 28 December 2026, after a first sample and a first calculation: when the samples are enough.** The rules above say "the median of the samples" and not how many. The first ones were taken in the early hours of a Monday, so their "last 24 hours" are a Sunday after Christmas, with the real markets closed. Everything seen until now is in
[DATA.md](DATA.md) §38, and it matters: with those volumes the pound, the yen, the long bond and heating oil are dropped and condition 4 fails by less than a tenth of a point; with the first three back, it would be met. **So the answer depends on the volume of ordinary days, and these lines are written knowing which way it leans.**

- **No limit, cost or condition changes.** The million dollars stays, for volume and for open interest.
- **Each day counts once,** with the median of its volumes and the mean of its slippage, so that many samples of one night do not outweigh a week. The first night stays in.
- **Enough** is five different days, at least three of them from Tuesday to Friday, whose last 24 hours hold no weekend. `src.perps costs` says whether that is so. The last day is 15 January 2027.
- **The verdict is the first calculation after that,** whatever it says. Until then there is none, and the study of power waits.

**Added on 29 December 2026, before any other sample: when they are taken.** One a day at 22:00 in Madrid, from **Monday 4 January to 15 January 2027**, by a timer (`systemd/mtf-perps.timer`), and none between 29 December and 3 January. Volumes are usually low around New Year, and five days taken from today would be mostly that week, when the
question is about ordinary days. **This choice leans towards more contracts passing,** and it is made knowing that, as the lines above were. It is written before seeing any volume of those days, and 28 December, also a holiday week, stays in. A day missed because the computer was off is taken when it starts, with the date of that moment.

**Added on 29 December 2026, before any other sample: two points of the calculation.** The correlation in the breadth of trend is now that of the markets held, as §25 says; the code took that of every contract of the class. It lowers the assumed gain, so it makes condition 4 harder: with the first samples it fails by 0.13 points and not by 0.06. A class with one market held has none of its own and keeps that of the
class. And with the euro as the only currency, the dollar still counts as the second market, as in §25: "only trend" above is for a class with one market and no dollar. The other reading was also calculated: with the first samples, condition 4 fails with both.

**Added on 29 December 2026, before opening it: a check with a public archive, which decides nothing.** The public copy of §11 (Hydromancer Reservoir) also holds candles by the minute and order books of these contracts until 20 December 2026. In §11, three samples of one holiday understated the slippage by a factor of three, and the samples
here are also from a holiday.

- **Days:** the 25 from Monday to Friday between 16 November and 18 December 2026. The one on which the US market is closed stays in.
- **Volume:** price times volume of the 24 hours that end at 21:00 UTC, the hour of the samples of January; the median of the days. **Slippage:** an order of 1,000 dollars at that minute; the mean of the days. The mean of the 24 hours of each day is given next to it.
- **What the archive does not have** comes from the samples of 28 December: open interest, size step, fee and price.
- **The verdict stays where it was:** the samples of 4 to 15 January, whatever this says. No limit, date or condition changes. If the two disagree, both are published. Knowing this in advance cannot move the verdict, because the samples are taken by a timer and the calculation is already written.
- Only dollars traded and costs in basis points are kept out of each file. No price, return or funding is shown.

## 38. The rules a market commentator teaches

**Written on 28 December 2026,** before the power of any cell and before any return. §18 scored what a public commentator forecasts. This section measures what is taught: 121 rules were written down from 156 lessons, and 96 of them can be tested. It is one map (§10), over
the data and the cuts of §16, and it opens no hold-out.

**Two questions, kept apart,** because the source and many who follow such rules place the advantage in the management of the trade and not in its entry:

1. **The entry.** Each signal against 200 random entries in the same market and direction, with the same stop in ATRs, the same objective and limit, and the same management (§5). They fall at the same hour, whole weeks away (days in crypto).
2. **The exit.** The same signals closed by the rule, against the same signals held without a stop or an objective for as long as the rule holds on average in that market. Without direction in prices no exit can add anything, whatever its shape: it moves gains between trades. The same difference
   on random entries is published next to it.

**One definition for each rule,** in `src.taught_rules`, with the numbers of the source. What it leaves open was closed in writing before any price was read, with the literature or the simplest choice, and nothing is optimised. The choices that affect many rules:

- **Swing:** a high above the two bars on each side, known two bars later. **Zone:** two swings within half an ATR of the price, among the last 40 of each kind and 250 bars.
- **Timeframe:** the one of the source; without one, 1h. **Limit:** the one of the source; without one, 60 bars.
- **Entries at the next open.** Where the source leaves an order waiting at a price, the entry is the first open after price reaches it. Its fill is worse than the order's in some trades and better in others, and it never assumes a fill that may not have happened.
- **One position at a time** per rule, market and direction. **Stop:** at least two round trips away. §16 asked for eight, which would leave out most rules on 1 and 5 minutes. They are measured as they are taught, and the cost answers for them.
- **Rules without a stop** are measured without one, in units of the 2 ATR (one daily ATR in the two rules on yesterday's range) that others risk.
- **Rules that are a filter** (a strong trend, a level near, more touches) are measured as the signals that pass it against those that do not, each less its random entries.
- **Rules on the S&P 500 by day** are measured on US stocks from 1926 to 1974 (INDICES §2), by closes, with the entry one session later. The one that needs the VIX has no data there.
- **Exits by themselves:** the stop to the entry at a gain of 1 R, three quarters closed at 1 R, an exit at the average of 20 or 50, and half a position added at 1 R. All start from one common entry, a close above the last 20 highs on the right side of the average of 50, and are compared with a stop
  of 2 ATR and an objective of twice that.

**One cell for each rule and group of markets** that the source names, or the four groups (crypto, currencies, indices, metals) if it names none. The five classical figures (H25), the system on three timeframes (H24) and whatever is not a rule by itself are not repeated.

**Error and test.** The error of a mean is computed by whole calendar months, all markets together, as the bootstrap of §7 does, but by its formula and not by resampling: with so many cells and maps it is the only practical way. It is never below the spread of the 200 random maps, which also contains trades that
overlap from one month to the next. The p-value is that of a Student's t with one degree of freedom less than the months. Benjamini-Hochberg at 0.05 runs over each of the two families.

**What enters.** A cell with a power of 80 % for 0.2 R (§16) at a level of 0.05 / 300, 20 signals or more, and at most 12 % of false alarms at 5 % in its random maps. The others cannot be known and are not run. **Three exceptions,** which the source gives with every number
after a search among many thousands: `bitcoin_band`, `bnb_trend` and `pound_inflation`. They are run and described even without power, and without it they can give no discovery.

**Validation:** the 200 random maps of §16, over the cells that enter. In each family at most 7.5 % of false alarms and of maps with a discovery. If it fails, nothing is run.

**Answers:** the three of §10. For an exit, `it pays` asks the same of the difference and of the gross result of the trades. Costs are those of §16 plus the yearly charge of holding: 1 % in currencies, 1.5 % in indices and metals, and 11 % for longs in crypto, the base rate of funding.
**Rules that only buy** are also compared with holding the market at the same volatility, by their Sharpe ratios. **Every figure that the source gives** is set next to what is measured, as a description.

**Before registration** only counts, holding times, costs and noise are looked at. A strategy can only follow from a cell with the three answers, on the years this map does not read.

## 39. Collecting funding with a cover: money and break-even, before measuring them

**Written on 28 December 2026,** before looking up the size, margin or fee of any cover and before sampling the books that are missing. The idea: sell a perpetual whose buyers pay funding, buy the same thing elsewhere, and keep the funding without a bet on the price. The question here is only whether that fits in a small account
and which funding it needs. **No past gain is computed,** no price or funding is downloaded, and nothing after 31 March 2026 is read. If an answer of the venue holds the current funding, it is neither kept nor shown.

**What was already known.** The mean funding until March 2026 is published in DATA §38: 14.5 % a year in `SILVER`, 11.1 % in `GOLD` and 7.9 % in `XYZ100`; `SP500` had 13 days and borrows that of `XYZ100`. A calculation by hand, without fees, had put gold and silver above bills and the base rate of 5.5 % level with them.
**So this can close the idea, but it is no evidence for it:** those means cover three to six months of one period.

**Markets:** `GOLD`, `SILVER`, `XYZ100` and `SP500`. **Covers:**

1. **A small future** of the same market, if one exists.
2. **A listed fund or note** that a private investor in Europe can buy, bought without a loan. Funds listed in the United States are left out: they lack the document that European rules ask for.
3. **A token** of the same thing on Hyperliquid's own spot market.

A cover needs an official source for its size and hours. If its access for a private European investor cannot be confirmed in a source of the venue, the issuer or a broker, the pair is described and does not decide.

**How the money is split.** With `L` the value of each side:

- The short side has **one third of `L`** as margin. A fifth and a half are described.
- A fund or token takes `L` in full. A future takes the larger of a third of `L` and what the broker asks: if the price falls, it is the future that needs money.
- The cover is a whole number of units, as many as fit, and the short side follows it. Accounts of 1,000, 2,500, 5,000, 10,000 and 25,000 dollars. A pair **fits** if one unit does and no order is under the venue's minimum.
- **All the account is charged the interest it would earn in bills,** also what is left idle. Margin and idle money earn nothing.

**Costs,** for a stay of 3, 6 and 12 months:

- Both sides of both legs: fees with their minimum in dollars, and half the spread or the measured slippage each time, 1.5 times in the perpetual as in §37.
- Changing the money to dollars and back, and moving it to the venue and back.
- Once every three months the split is restored: a tenth of `L` is traded in each leg, or its minimum fee, and money is moved once.
- A fund: its yearly charge. A future: the interest inside its price, the bill rate plus 0.5 points (assumed), and a change of contract every two months in metals and three in indices.
- **Dividends are not counted** in what decides, because the rules of the venue do not say who gets them. They are described.
- Where no published figure of a spread is found, 10 bp for gold and stock indices and 20 bp for silver, assumed. Everything is also given with every cost doubled.

**Break-even** is the yearly funding, paid on `L`, that leaves the account as if it had stayed in bills. The bill rate is an input, from 0 to 6 %. Taxes are left out.

**Liquidation:** the rise that closes the short side, from its margin and the maintenance margin of the venue, and what the venue allows the price to do while the cover is closed.

**What decides,** at a bill rate of 4 %, a stay of 6 months, a third of margin and normal costs: **at least one pair fits in an account of 5,000 dollars or less, and its break-even there is below two thirds of the mean funding in DATA §38.** `SP500` is described and cannot decide alone, because its mean is borrowed. If a pair passes, the
study of power uses that cover; with several, the one with the largest distance. If none passes, the line is closed. Whether the base rate of 5.5 % alone would pay is answered too, and decides nothing.

## 40. The book on Hyperliquid against a listed fund that follows trends, before gathering its costs

**Written on 28 December 2026.** If the book of §37 leaves little after its costs, a listed fund that does something similar, in more markets and from one share, may leave more with less work. The question is which one leaves more under the same assumptions. **No past gain is computed, copied or used:** not of a fund, of the book or
of its pieces. Only official documents, costs and assumptions. The answer does not touch the verdict of §37.

**What was known when this was written.** The provisional figures of the book ([DATA.md](DATA.md) §38). Of the funds, only extracts of searches: names, launch dates, approximate sizes, and yearly charges of 0.75 % (iMGP DBi), 0.60 % (BNP Paribas Easy) and 1.70 % (Mandatum). No official document had been read, and no cost of trading inside a fund, performance fee,
volatility, spread or number of markets was known. One extract showed the total gain of a sister fund of the third. It is not written down and changes nothing here. **With those charges it was already likely that a fund would come out ahead.**

**Which funds enter.** Shares listed on a European exchange, under the UCITS rules, sold to private investors, whose main strategy is long and short futures in at least three of the four classes. Funds that add this on top of a holding of stocks are left out, and so are funds that are not listed. One share class each, in euros if there is one.
**A fund decides** if it holds 50 million euros or more and its costs are confirmed in an official document. The others are described. The list comes from type and size, never from gains.

**The assumed gain,** with the same yardstick for both, over cash and at 10 % of volatility:

- **The book:** the two provisional columns of DATA §38, seven and ten contracts, as they are.
- **A fund:** trend only. Two thirds of the published Sharpe ratio of four classes in the study of §25 is **0.69,** and half of it **0.52,** both before costs. The other study, [Hurst, Ooi and Pedersen (2017)](https://fairmodel.econ.yale.edu/ec439/hurst.pdf), gives for 1880-2016 an excess return of 18.0 % before costs and fees, 11.0 % after
  costs and 7.3 % after costs and fees of 2 and 20 %, with a volatility of 9.7 %. Before costs that is a ratio of 1.86, so the first study is the lower one and is used.
- **Nothing is subtracted twice.** The 0.69 is before all costs, so those of the fund are taken from it in full. As a second look, two thirds and half of the 0.76 that the other study keeps after its costs and fees are given with **no** cost of the fund subtracted. That is not what decides.
- **Breadth,** as in §25: 0.69 and 0.52 are multiplied by the mean of the breadth of trend in the four classes, weighted by their assumed ratios (0.41, 0.34, 0.52 and 0.29), with the markets that the fund's document names. A class it does not hold counts zero. If only a total is given, it is shared out equally. If there is none, the factor is 1, which favours the fund, and that is said.
- **Method.** A fund that copies the average of other funds, or mixes other signals, gets the same figure. Its real one is unknown.

**Costs of a fund,** by the year:

1. The yearly charge and the cost of trading inside the fund, both from its key information document. If that cost is missing, 1.2 %, what the book of DATA §12 pays in futures.
2. A performance fee, applied to the assumed gain left after the rest.
3. Buying and selling once in three years: the whole published spread, or 30 bp if none is found, and 3 euros an order, on 5,000 euros.

**The same volatility for all.** Costs 1 and 3 are multiplied by 10 % over the volatility of the fund, since a calmer fund needs more money for the same risk. The volatility is the target in its documents; without one, the middle of the range of its class of market risk in the key information document. This is a measure of risk, not of gain.

**Not charged to the book, which favours it:** changing euros to dollars, and the interest that its collateral does not earn. A fund keeps its money in bills or deposits, so its gain over cash comes on top of them. That interest is shown apart, at 2 and 4 % a year.

**What decides.** The fund leaves more if, for at least one fund that decides, its net gain is above that of the book in both columns and with both sizes of the effect. The book leaves more if it is above every such fund in the four cases. Anything else is "it depends", and the cases are said. The table also gives the
smallest amount of money, the work it asks for and the risks. Costs of the fund are also given doubled. Taxes are left out.

**As a candidate (§35).** Each condition is answered for the fund. **"The whole rule in writing" is met only if public documents give the signals, the markets and the sizes well enough to calculate its positions from prices.** To write "buy the fund and hold it" is not enough: the manager could change the method while it is watched, and §35 takes any change as another
candidate. Condition 3 uses the most that a test could reach with the life of the fund. If every condition but the owner's approval is met, the owner is asked. Nothing is registered here.

## 41. The change of contract in crude oil and natural gas, before measuring its noise

The perpetuals `CL` and `NATGAS` of the exchange `xyz`, on Hyperliquid, never expire, but the price they follow is that of a future that does. Each month that reference moves from one contract to the next, a fifth a day over five days, on a published calendar. If the next contract is cheaper, each move lowers the reference although oil has not moved. The question is whether **the traded price still falls when the step arrives, or had it already inside**. If it falls, selling just before and buying back just after would collect it.

**Written on 28 December 2026, before any noise, cost or power of this test, and without looking at any price around a step.** This is preparation: it ends in a power, not in a gain.

**What had been seen when this was written:**

- The size of the steps in 2013-2023, from old curves: a median of 12 bp a day in crude and 27 in gas, with the same sign from the first to the last step of the month in 92-93 % of months.
- The calendar, and the settlement curves that the source below gives for February, April and July 2026 in crude and for March and April in gas. **In April the second crude contract was 8 % below the first,** so some steps of 2026 are far larger than the old median. The design was chosen knowing it.
- Counts and dates of the candles, and five samples of the order books. No candle price has been seen.
- General news: oil rose sharply in March 2026.

**Data and the closed part.** Four-hour candles of both contracts, a dated copy. **Everything from 2 October 2026 at 20:00 in New York is closed,** as in §11, by code and with a test; the copy itself ends there and nothing later is asked for.

**Note on funding, 28 December 2026.** §37 kept the funding after 31 March 2026 for another study. That study now concerns silver alone. **The funding of `CL` and `NATGAS`, and only theirs, may be read here from April to 2 October 2026.** It is downloaded with the candles, only its counts are printed now, and it is used when the gain is measured. That of silver and of every other contract stays unread.

**The step has to be known before.**

- **Source:** the Short-Term Energy Outlook of the US Energy Information Administration. Each issue draws the futures curves of crude and gas, by delivery month, as the mean settlement of five days that end around the first Thursday. The report is in the public domain with acknowledgment. The numbers are read from the coordinates of the lines in each document, and checked against the spreadsheets of the issues that keep them.
- **It must end before the trade.** A step counts only if the last of those five days is over, settlement included, before the entry. The report itself comes out some days later, but anybody could see those settlements on the day.
- **Rejected: the index of Binance.** Half of the index of its crude and gas contracts is the price of `xyz` itself today, and its days of change are not published. Comparing the two would compare a thing with itself.
- **Brent is out.** The source has no curve of Brent. It moves with crude and would have counted almost as the same market. No other market is added.

**The rule, one and fixed:**

- **Steps:** the published ones of each month, 20 % each, from the 5th to the 9th business day. **The step of a Friday is not traded:** its new weight arrives on Sunday evening together with the news of the weekend. That leaves four a month.
- **Window:** in at 20:00 UTC and out at 24:00 UTC, the four-hour candle that holds the change at 18:00 in New York both in winter and in summer. The same for every step and month.
- **Side:** short if the next contract is cheaper, long if it is dearer.
- **Expected step:** with r the distance between the next contract and the first, and w its weight, the logarithm of 1 + w r after the change less the same before it.
- **Smallest step:** a market is traded in a month only if the mean size of its four steps is at least twice the cost of a round trip. Then half of the step still pays.
- **Size:** the same risk in each. The unit is the standard deviation of the gain of that window in the last 20 comparison evenings before the first step of the month, with at least ten. A market without them is not traded that month.

**Costs of a round trip:** two orders at the taker fee, reduced (0.9 bp) and normal (9 bp); twice the measured slippage of 1,000 dollars, a mean by contract with each day counted once; and four hours at the mean absolute hourly funding until March 2026, always charged against. The reduced fee decides. The samples of slippage are all from the early hours, so everything is also given with three times that slippage.

**What it is compared with.** The same window in the other evenings from Monday to Thursday of the same calendar month and market, leaving out evenings when the real market closes early or does not open. The figure of a month and market is the side times the mean gain of its step evenings less that of its comparison evenings, in units of risk. **The effect is the mean of all of them.**

**Test,** two-sided at 0.05, the larger of two p-values. The month is the block, and both markets always go together, since they share news:

- **other dates:** in each month the four evenings move, in both markets at once, to four consecutive comparison evenings drawn at random. 10,000 draws, 1,000 inside the power;
- **months:** Student's t over the means by month.

**Assumed effect: half of the expected step.** It is an assumption, not a published figure: no study of this was found. The power with the whole step and with a third is given too and decides nothing.

**Power.** 2,000 made-up histories. The real step evenings are never read. In each month a false block of four consecutive comparison evenings plays the steps, the comparison evenings lose their mean by month, each month takes a random sign, the same in both markets, and the assumed part of its own expected step is added. Each history goes through the whole test. With no effect added, at most 5.8 % may give p below 0.05; if more do, the test is not valid and the idea stops.

**What decides.** The test goes on to registration only if, with half of the step:

1. its power is 80 % or more;
2. that half, averaged over what is traded, is above the cost with the reduced fee.

Otherwise it is closed as `cannot be known`, and the number of months that would be enough is written down. It is computed by repeating the sample. **Nothing is changed to raise the power:** no market, window, Friday or threshold. Whatever share of the power comes from the largest month is published next to it, because an answer that rests on one month is worth less.

**If it goes on, all of these answers would be needed:** the effect is positive with p below 0.05; the gain by step, net of costs and real funding, is above zero, also with three times the slippage; it is positive in each market; and it stays positive without its best month. The closed part would be the confirmation. Eight or nine months of one year say little about other years, whatever comes out.

**Added on 28 December 2026, before any noise, cost or power was computed: April.** Two versions of the calendar disagree. Those captured on 9 and 22 March announce the April change from the 7th to the 13th, which counts Good Friday as a business day. Those captured from 25 April give the 8th to the 14th. When it was corrected is not known, nor whether before the first step.
**In April only the evenings with a step in both versions are traded: the 8th, 9th and 13th.** The 7th and the 14th are neither steps nor comparison. The false blocks of April have three evenings too. No other month has two versions among the captures found. The change of January is deduced from the rule, since the oldest capture is of 18 February; it is only used to keep its evenings out of the comparison.

**Also seen,** in an extract of a search about those dates: a commentary that mentions very negative funding in the crude contract during the change of April. It hints that sellers paid to be there first, which is the reason to expect that part of the step was already in the price. Its text was not read, and no rule changes for it.

**Outcome of the preparation, 28 December 2026: closed as `cannot be known`.** With half of the step the power is 60 %, below the 80 % required, although that half would pay its costs seven times over. Eleven months like these eight would be enough ([DATA.md](DATA.md) §42). No gain of a step evening was read, nothing is registered and the closed part stays closed. No market, window or threshold was changed.

## 42. The trades that a trader announces as they are made

**Written on 29 December 2026,** before the list was read and before any price was opened for it. §18 scored forecasts and §38 rules. This is a third source: messages that say "I am short" at the moment of entry, most of them with a chart where the stop and the objectives are drawn. **Question:** do those
trades earn more than the same ones opened at random times in the same market? This section fixes how they are written down. The test is registered apart, before any price is opened. Messages, charts and quotes stay private; only counts and aggregate results are published.

**What had been seen when this was written:** the text of about 130 messages, drawn at random to see what is published, and five whole threads with four of their charts. A few of both are from the reserved dates. The five threads are out.

**The messages.** 9,299 from March 2022 to December 2026. **Those from 1 April 2026 on are not read:** they fall in the reserved dates and are kept for a confirmation.

- **Main list: 1,117 messages,** every one whose own text has a word of entry (long, short, bought, added, swing, trigger and the like). **Only the text of the message itself chooses it.** Choosing by the whole thread would let in trades known by their later "first objective hit", and those are the winners.
- **Control list: 100 charts** drawn at random from the messages without such a word. It says how many entries the main list misses.
- **Second reading: 40 messages** of the main list, drawn at random.

**Order.** By date, and each one is written down before the next is opened, because later charts show what earlier trades did. The messages that a reply answers may be read, since they are earlier. Nothing later is.

**What each message is:**

| Kind | When |
|---|---|
| `new` | It says that a position is open or being opened now, or that an order waits at a stated price, and none was open in that market and direction |
| `add` | More of a position already open |
| `plan` | It waits for something before entering, or says where an entry would be |
| `other` | Closing, reducing, moving a stop, news of an open trade, opinion, and the rest |
| `unclear` | It cannot be told which |

**What is written of a trade:** market and pair as shown, side, horizon if stated (day trade, swing or spot), the price shown at the moment, the price of a waiting order, the stop, every objective from the nearest to the farthest, where each comes from, and the literal quote. A trade announced after its entry counts, and is marked: whoever follows it enters when it is published.

**Levels,** in this order when they differ: the text, the labels of the drawn position, and the mark on the chart (a line, a cross or a letter), read on the price axis and noted as approximate. A stop described as a break or a reclaim of a zone is its far edge, and it is noted that a close is asked for. If the message
gives none, the last one given earlier in the same thread holds. **A level from a later message is never used.** Without a stop the trade is written with none.

**Memory.** The reader may remember what a market did on some dates. So what is drawn or written decides, never what would make sense afterwards, and what cannot be read stays empty.

**Added on 30 December 2026, after reading 86 of the messages and with no price opened: a repeated entry.** The table asks whether a position was already open, and often the message does not say. When the list holds an earlier entry in the same market and direction, the last one before the message decides:

- **It is `new`** if the message, its thread or the thread of that earlier entry says that the earlier one was closed, stopped or reached its last objective.
- **Otherwise it is `add`:** the trader is taken to be enlarging the position. A stop moved to the entry price does not close it, and neither does the time gone by.
- **A field, `prior`, says which case it is:** `closed`, `stated` (it is said to be still open) or `unknown` (nobody says). Only what was published before the message is read for this.
- Every `add` keeps its own entry, stop and objectives. **How it is scored,** as a trade of its own or as part of the earlier one, is registered with the test, and the result is also given without the `unknown` ones, because some of those earlier positions may have been stopped at the entry price without a word.

It changes six of the 86 lines, from `new` to `add`, and nothing else in them: 15 `new` and 8 `add`.

**Added on 30 December 2026, after 281 messages and with no price opened: a general notice also closes.** An earlier message that says that every position of a side or a group is closed ("closed all my longs") closes the ones it covers, although it is in none of the threads above. `unknown` means that nobody says it, and here it is said. The 14 lines
of the list that depend on this were already written so, and none changes.

**Agreement.** The second reading is done without seeing the first. Two entries agree if kind, market and side are the same; and in levels if stop and first objective differ by less than a tenth of the distance between them. If the first figure is under two thirds, the rules are rewritten and all is read again.

**What this source cannot tell.** Of 9,731 numbers of messages, 432 are absent (4.4 %), and what they said is unknown. Only two of the absent ones had answers, against about 79 if they were like the rest, so few seem to be trades that were followed up later. A losing trade deleted at once would leave no trace.
The entries are those that were published, not every trade made.

**Freezing.** When the list is complete, its counts and its SHA-256 hash are committed here. Only then is the test registered: the measure, the random entries, what is done with trades without a stop, the management announced later and the markets whose dates are sealed.

**List closed on 1 January 2027,** with no price opened. All 1,257 messages were read: 1,117 of the main list, 100 of the control and 40 of the second reading.

| Main list | Trades | `new` | `add` | With a stop | With an objective | With both | Can be scored |
|---|---|---|---|---|---|---|---|
| **Total** | 544 | 190 | 354 | 450 | 508 | 435 | 423 |
| 2022 | 35 | 21 | 14 | 33 | 34 | 33 | 32 |
| 2023 | 252 | 99 | 153 | 238 | 249 | 235 | 228 |
| 2024 | 171 | 49 | 122 | 114 | 160 | 109 | 108 |
| 2025 | 74 | 17 | 57 | 57 | 55 | 51 | 49 |
| 2026, until March | 12 | 4 | 8 | 8 | 10 | 7 | 6 |

"Can be scored" asks for a stop, an objective and a price on the chart that lies between both. It does not say that a free price of that market exists. Of the 423, 222 buy and 201 sell, 160 are `new` and 263 `add`, and 132 of the `add` are `unknown`. They are not 423 independent trades: one coin has 65 of them, and many enlarge one position.
SHA-256 of the list: `09b0e4470c61648ded508d59e96e1c0b911747423b105b6ea22f1edc1f3508ce`.

- **Agreement:** 16 of 17 entries and 15 of 16 pairs of stop and first objective, above the minimum of two thirds. Both readings use the same rules and the same kind of reader, so this shows that the rules are clear, not that they say what the trader meant.
- **What the main list misses:** 3 of the 100 control charts are entries, so some 118 would be missing (24 to 334), about 18 % of all (4 % to 38 %).

**Doubtful cases,** settled the same way all along and accepted as they stand before any price was opened:

1. An entry that enlarges a position without a stop of its own takes the last one given, even if that one had been moved to the earlier entry price.
2. A message with several trades counts as one, the first it names. Seven messages leave 11 trades out.
3. If price had passed the stop of the earlier trade and nobody says that it was closed, the new one is `add` and `unknown`.
4. Three stops are so near zero that they cannot be reached. Those trades count as having none.
5. A trade first heard of when it is already winning, reduced or with its stop moved is `other`. Counting it would bring in trades that are known because they win.
6. A drawn position, or a stop and an objective, at the current price is an entry even without the words. A trade only described, or drawn with a question mark, is `unclear`. This is the reading that depends most on the reader.
7. Some level of 232 of the 544 was read by eye. The result is also given without them.
8. Where the two readings differ, the first one stays.

## 43. A listed fund that buys far commodity futures and sells near ones, before looking for its missing cost

**Written on 30 December 2026.** The fund is UBS CMCI Commodity Carry SF UCITS ETF (IE00BKFB6L02, Xetra, since 16 January 2020). It follows the *UBS CM-BCOM Outperformance Strategy ex-Precious Metals 2.5x Leveraged Net of Cost*: long commodities spread along their curves, short the same ones in the near contract, 2.5 times. **Two questions:**
does it cover its costs with half of what was published, and does it meet the conditions of §35? **No past gain of the fund, its index or its pieces is computed, copied or used.** Only documents, costs and assumptions. The spreadsheets of index values are not opened.

**What was known when this was written.**

- A calculation by hand with the assumed gain below: 3.3 % a year with two thirds and 2.5 % with half, against known costs of 0.44 %: a yearly charge of 0.34 % and 0.1 % of assumed spread. **So the fund covers its costs unless the index takes off about 2 points a year.** That rate had been looked for in a supplement of the prospectus and on
  the bank's page, and not found.
- Its volatility in the last year: 21 % on one page and 26 % on another. At equal risk it was already likely to leave less than the trend fund of [DATA.md](DATA.md) §41.
- Only abstracts of the studies. They may overlap and fall short of thirty years.
- Three past gains seen without looking for them: one year of a catastrophe-bond fund, about 2.4 points a year of another bank's index with far contracts (a figure of its seller), and a made-up projection in the document of a sister fund. None is used.

**The assumed gain, before all costs.** Szymanowska and others (*Journal of Finance*, 2014) put the premium for the term of a commodity future at 1 to 3 % a year. The middle, 2 %, times 2.5 is **5.0 % a year. Two thirds are 3.33 % and half is 2.5 %.** The low end, 1 %, is shown and does not decide. If the text of the study shows that its figure measures something else than far
against near in the same commodity, that is said, and the figure is not replaced by a higher one.

**Costs, by the year, all added:**

1. The yearly charge and the trading cost inside the fund, from the key information document of **this** fund, not of its sister without farm products.
2. **What the index takes off,** from its rules or from the prospectus and its supplement: fees and the cost of trading its contracts. If it is given per trade or per change of contract, it is turned into a yearly figure with the turnover that the written rules imply, and 2.5 times if it applies to each unit of exposure. If it is given as a
   range, the highest value. If a document says that cost 1 already includes it, it is counted once.
3. Any fee of the swap that the fund pays, if it is apart.
4. Buying and selling once in three years, as in §40: the published spread, or 30 bp, and 3 euros an order on 5,000 euros.

**If the rate of cost 2 is not found, the answer is "it cannot be said that it covers its costs",** condition 4 of §35 is not met and the line is closed. No figure is assumed in its place.

**Volatility.** The assumed gain is in points a year and not in units of risk, so **whether it covers its costs does not depend on the volatility.** It only counts for the comparison with the trend fund and for the power. **23.5 % is used,** the middle of the two figures already seen, because they are of this fund and were known before this rule. One year is
little, so 21 and 26 % are given too. If the document of the fund gives another through its class of market risk, it is shown and does not decide. Gain and costs are multiplied by 10 % over that volatility, to stand next to DATA §41.

**What decides "it pays",** as in §35: two thirds of the gain above the costs, and half at least equal to them. Costs are also shown doubled.

**Evidence.** Condition 1 is met only with two studies by different authors that measure **far against near contracts of the same commodity** and whose samples, joined without counting any year twice, cover thirty years or more. The dates are read in the text of each. Carry between different commodities does not count.
What goes against it is given as well, Irwin and others (2023) first.

**The whole rule in writing** is met as in §40: public documents must give the contracts, the weights, the calendar and the leverage well enough to calculate the positions from prices.

**Power.** One-sided test at 5 % on the assumed gain, two thirds of it, net of costs, with the volatility above and the years of life of the fund. That is more than a full set of criteria could reach, so below 50 % condition 3 is met.

**Order and stop.** Costs, evidence, the other conditions of §35, and the table with its risks in DATA. **The search stops at the first step that fails.** The conditions left are answered with what is already known, or marked "not checked". Nothing is registered, and nothing goes to paper trading without the owner's approval.

**Outcome, 30 December 2026: closed at the first step.** The rate that the index takes off is not in any public document found, so condition 4 of §35 is not met, and the rules of the index are not complete either. Even with that rate at zero, the fund leaves about a quarter of what the trend fund does at equal risk ([DATA.md](DATA.md) §43). The studies were not read, and nothing is registered.

## 44. The confirmed break in crypto: costs and power, before measuring them

**Written on 30 December 2026,** before any cost or power of this calculation. H39 left one entry with the three answers of §10: `confirmed_break` in crypto, +0.070 R over chance in 2020-2022 with an assumed cost of 0.047 R ([RESULTS.md](RESULTS.md)). A strategy could only be tested on the years that map did not read. **Question: with its real costs, would that
test have a fair chance of an answer?** This is preparation. It registers nothing, runs no test, and uses neither the name H40 nor strategy number 10.

**The rule does not change in any number.** `confirmed_break` of `src.taught_rules`, both sides: on 1h bars, a close beyond a zone of two swings and the next bar closing further; entry at the next open; stop at 2 ATR(14); objective at 1.5 times the risk; limit of 60 bars; one position at a time per coin and direction; stop at least two round trips away;
the ten most traded coins of each month. §38 also dropped coins with fewer than 20 random entries. That belonged to its comparison and not to the rule, so it is not applied.

**Dates.** Signals from 1 January 2023 to 31 March 2026. A trade whose limit falls after that is dropped. The reserved months are not read. Costs are measured from 20 May 2023, when the data of Hyperliquid begin.

**What is never computed or shown:** the gain of these signals in 2023-2026, in any form: mean, sign, share of winners, year, coin or side. The simulator needs their exits to know how long they last and at which minute they close. It gives back times only; its prices, gains and reasons of exit are dropped inside the function. As exits at the stop and at
the objective would tell the winners, **nothing is split by type of exit, and the spread of the results of the real signals is not computed either:** with two outcomes, it gives away the share of winners.

**Costs of each trade,** as fractions of the price and in R (divided by the distance to its stop):

1. **Fee:** taker at the base rate, twice.
2. **Slippage:** half of the spread between impact prices **in the minute of the entry and in the minute of the exit** (§6). A trade is *measured* if both minutes are in the archive. The table of costs only uses these. Those prices are for orders of 20,000 dollars in bitcoin and ether and 6,000 in the rest, so a smaller order pays the same or less.
3. **Funding:** the hourly rates of Hyperliquid between entry and exit, paid by longs if positive and by shorts if negative.

**Next to them, random moments.** For each measured trade, five hours drawn at random in the same coin and month, with the same side and the same rule of stop, objective and limit, and their costs measured in the same way. The difference is given with its interval by months (`bootstrap_t`). It answers whether a break is dearer than an ordinary moment.

**Trades that are not measured** (before May 2023, coins that Hyperliquid did not list, missing minutes) count in the power. Their funding follows §6. Their slippage is that of §6 times the ratio, in the measured trades, between what was read in the minute and the median of the coin, because the median is not what an order pays after a break.

**The criteria that the strategy would have to meet, all of them.** Those of H14, with the number of this strategy and the test in force since H40:

1. Deflated Sharpe ratio of the net daily returns above 0.95 with N = 10: z above 1.645 + 1.57, its standard error widened by the 28-day variance ratio.
2. `stats.bootstrap_t` of the mean net daily return, by months, one-sided: p below 0.05.
3. The same test on the mean advantage per trade over random entries: p below 0.05.
4. At least 100 trades, and a maximum drawdown no larger than twice the yearly volatility.
5. A positive net mean in at least two of the three complete years (2023, 2024 and 2025), and a positive advantage in at least two thirds of the coins with 20 signals or more.

Size as in H14: 0.5 % of a constant capital at risk in each trade, at most 3 times the capital open at once, and each trade booked on the day of its exit. The reserved months would ask for a positive mean afterwards. That is not counted, so the figure is a ceiling.

**Assumed effect.** Two thirds of what H39 measured, **+0.047 R a trade over random entries,** the same in every trade, year and coin. Random entries are assumed to earn nothing before costs. Whole (0.070) and half (0.035) are given as a description. Zero is given as well, as a check, and so is the smallest effect that would reach the bar, by steps of 0.01 R.

**Noise, without looking at the signals.** The calendar of all the signals is moved together by 50 offsets of whole days, evenly spaced over the period and wrapping around it. Each moved signal keeps its hour, its side and its cost in R, and goes to the coin with the same rank by volume in the new month, with the stop at 2 ATR of the new moment. Those that find no
price or no ATR are dropped, and their share is given. **2,000 histories:** each takes, for every month of the period, a month and an offset at random, as in the validation of H14. The mean of the pool is taken out, by size of the position in the daily returns and by coin and side in the advantage; then the assumed effect is added and the cost taken away. A
history passes if it meets every criterion.

**Check of the method.** Without effect and without costs, criteria 2 and 3 may each reject in at most 5.8 % of the histories (§16). If one rejects more, the power is an overestimate, and it is said next to it.

**What decides.** The chance of meeting all the criteria with two thirds of the effect and the costs above. **Below 50 %, the line is closed without a test,** and the years 2023 to 2026 stay unread for this rule. With 50 % or more, nothing is registered either: the owner decides. Nothing in the rule, the size, the costs or the universe is changed after seeing the figure.

**What was known when this was written.** With the cost assumed in H39, two thirds of the effect earn nothing, so a low figure is expected. H14 to H16 read this same period with other rules. No signal of this rule after 2022 had been counted.

**Outcome, 30 December 2026: closed without a test.** Each trade costs 0.061 R, more than the assumed effect, and none of the 2,000 histories meets every criterion ([DATA.md](DATA.md) §44). A break costs almost the same as a random moment. H40 and strategy number 10 stay free.

## 45. The trades that a trader announces, against the same ones at other times

**Written on 1 January 2027,** with the list of §42 closed and before any price was opened for it. It fixes how that list is scored. The test is registered as H40 once its power is known. It is one question about a person and not a strategy, so it adds nothing to the count of strategy trials.

**Question:** do the announced trades earn more than the same ones opened on other days in the same coin?

**Which trades.** Those of the main list in crypto that have a stop, an objective and a price on the chart between both. **Currencies, indices and commodities are out:** their free data end on 17 February 2023 (§8 of DATA), and only two of those trades end before. Left out and counted, with the reason:

- No free price: coins that only traded on decentralised or small exchanges. **Many of them died, so the result says nothing about them**, and most of those trades were purchases.
- The 60 days after publication are not over by 31 March 2026, or the coin has under 28 days of history before or under 100 days to compare with.
- It is an order waiting at a price (two trades).
- At publication, price is already beyond the stop or the first objective, or the stop is nearer than 0.8 %, the least distance of H14.
- The market's price differs by more than 5 % from the one on the chart. It would be another coin, or a chart published late. Charts drawn in market value instead of price keep their proportions.

**Prices:** bars of five minutes of Binance's spot market, or of its perpetual if the coin was not in spot, until March 2026. If a market closed before (a coin that changed its name), the trade keeps its last price.

**The trade.** It enters at the first bar after publication, which is what a follower could do. One equal part leaves at each objective, and everything at the stop or after 60 days, as in §36. If a bar reaches both the stop and an objective, the stop comes first. A gap fills at the open. The result is in R: what is risked between the entry and the stop.

- **A stop that asks for a close** counts when price touches it, because the message seldom says of which bar. It is also given with the daily close.
- **What the trader announces later** (a stop moved, a part sold) is not used. Those messages were not written down, and they come more often from trades that go well. H39 found that none of 134 exits added anything. So this measures the entries with their first plan, not everything that the trader did.

**The control.** The same trade, with its side and its distances in per cent, at the same time of every day of that coin from February 2022 to March 2026. Its expected result is the mean over the 20 % of those days, 50 at least, whose volatility over the previous 28 days was most alike, as in H37. Those days hold the rises and the falls of the whole period, so choosing the right side at the right time counts as a merit, and always buying in a market that rose does not. A second control only uses the days with the same trend over the previous 28 days: it asks whether the trader does more than follow it.

**The measure:** mean result of the trades less that of their controls, in R, before costs.

**What weighs the same.** Many trades enlarge one position, so there are two ways to add them up: every trade counts the same, or every position does, with the mean of its trades. **The one with more power on made-up prices decides, and the other is described.** Blocks of time are chosen in the same way between calendar months and quarters, among those whose false alarms stay at 6 % or less.

**Test:** two-sided at 0.05, `stats.bootstrap_t` (§7).

| Answer | When |
|---|---|
| `better than chance` | p below 0.05 and a positive mean. It is useful only if it also beats the second control (p below 0.05), is positive in two thirds of the complete quarters and without the coin with most trades, and pays: the mean after costs is above zero and the difference is larger than the cost |
| `worse than chance` | p below 0.05 and a negative mean |
| `no sign of it` | Otherwise, if the upper end of the 95 % interval is under 0.2 R, as in §36 |
| `cannot be known` | Otherwise |

**Costs:** the round trip on Hyperliquid of §6, taking its base fee and the median slippage of each coin. Funding is left out, and that is said next to the result.

**Validation before the score:** maps in which the trades of each half-year move together by the same random number of weeks, each inside the history of its coin, until `stats.sequential` decides (§16). It prints the noise and the false alarms, and nothing about the trades on their own dates. If it does not pass, the score is not run.

**Described as well,** deciding nothing: only `new` trades; without the `unknown` ones; without levels read by eye; by side, by year and by coin; with the first objective alone and with the last one; without the three best months; the first and the last third of the complete quarters with their costs (§7); and, for every trade with a price, with a stop or without one, the move of the next 28 days in its direction against the same control.

**What it cannot say.** The list misses about 18 % of the trades (§42). A trade deleted at once would leave no trace. The reader may remember some of those markets. And it says nothing of sizes, of the trades made in silence, or of what the trader earned.

## 46. An audit of a public model trained on candles

**Written on 1 January 2027,** before its noise, its power or any forecast for the months of the test. So far only its speed has been measured, on made-up candles.

**What is audited:** [Kronos](https://github.com/shiyu-coder/Kronos) ([Shi and others, 2025](https://arxiv.org/abs/2508.02739), MIT licence), a model trained only on candles of 45 markets, which draws possible next candles. Its authors report a rank correlation of 0.033 in crypto between the return it forecasts and the one that follows (their Table 16, all frequencies and samples together, before costs). **No test was found that ranks many coins on the same day and takes costs off.**

**Question:** as it is published, without any training here, does it rank the coins of each day better than chance, does it add anything to simple rules, and would that pay?

**Nothing seen in training.**

- Its authors say that the data they trained on end in June 2024 and that they include Binance's perpetuals. So the test starts in July 2024.
- That date is their word. The weights were uploaded on 30 June 2025 and have not changed since, so **what came later cannot have been seen.** The effect has to hold in that part too.
- It ends on 31 March 2026. The hold-out stays sealed.

**One setting, that of its authors** for daily candles, and no other is tried: the 40 last candles, open, high, low and close without volume, temperature 0.6, top-p 0.9 and the mean of 10 draws. **One model,** `Kronos-small`: in crypto its published figure is that of the base model (0.033 and 0.034), at a quarter of the time. One change: the forecast is for the next day only, and not for the twelfth, because the days are then independent and twelve times as many.

**Coins:** every month, the 150 crypto perpetuals with most volume in the 30 days before (`src.universe`), with 41 daily bars. The 30 largest are also taken apart, because costs are only reasonable there.

**Each day:** the forecast uses the candles closed at 00:00 UTC. The return goes from that open to the next one.

**Measure:** the rank correlation between forecast and return among the coins of each day, averaged over the days.

**Test:** two-sided at 0.05, `stats.bootstrap_t` by calendar months (21).

| Answer | When |
|---|---|
| `ranks better than chance` | p below 0.05 and a positive mean |
| `ranks worse than chance` | p below 0.05 and a negative mean |
| `no sign of it` | Otherwise, if the upper end of the 95 % interval is under 0.011, a third of the published figure |
| `cannot be known` | Otherwise |

**It is useful only if, besides:**

1. **It adds to simple rules:** the same test on what is left of its ranking after a regression, each day, on the ranks of the returns of 1, 7 and 28 days and of the volatility of 28 days.
2. **It holds after June 2025,** with a positive mean, and in two thirds of the quarters.
3. **It pays:** in the 30 largest coins, the third with the best forecast against the third with the worst one, at equal weights and changed every day, earns more than what it pays for its changes at Hyperliquid's fee and slippage (§6).

**Assumed effect:** two thirds of the published figure, 0.022, as in §16. **It is registered only if the test would see it 80 % of the time.** Its noise depends on what the ranking resembles, so it is measured with four known rankings (the return of 1, 7 and 28 days, and the volatility) after taking away the mean of each, which is not printed. **The worst of the four decides.**

**What it changes of place every day** is measured with its forecasts for May and June 2024, which it may have seen: only how much the book turns over, and never a gain. That gives the correlation that it would need to pay.

**Validation, if it is registered:** its forecasts moved to other days, all the coins together, until `stats.sequential` decides (§16).

**Described as well,** deciding nothing: whether its probabilities are honest, that is, how often price rises when 9 of its 10 draws rise, against the share of days that rise; and the four simple rankings next to it.

**What it cannot say:** nothing about other frequencies, longer forecasts, the larger models or the model after training it on crypto. A negative answer is published like a positive one.

**Outcome, 1 January 2027: not registered.** With the noise of the worst of the four rankings, the test would see the assumed effect 74 % of the time, under the 80 % required ([DATA.md](DATA.md) §46). Its costs do not close it: it would pay from a correlation of 0.017. No forecast was compared with what followed, so nothing is known about whether the model ranks coins better than chance.

**Exception, 1 January 2027: more months.** §16 forbids changing the cut after knowing the power. The owner of the project allows it here once, because nothing that the model forecasts has been compared with what followed. The effect assumed, the 80 %, the model, its setting, the coins and the questions stay as they are.

- **The months added are those after the hold-out,** from October 2026. The hold-out stays sealed, and its candles are not given to the model either. Each forecast needs 41 daily bars, so the first new day is 11 November 2026.
- **When.** From 1 March 2027, once a month, the power is computed again with the noise of all the months, each ranking without its mean. The first time that the worst of the four rankings reaches 80 %, H41 is registered, validated and run, once. With the same noise that would be with the data until February or March.
- **If it has not been reached with the data until June 2027,** the line is closed.

## 47. The announced trades again, with a p-value from other dates

**Written on 1 January 2027,** after H40 stopped at its validation (7.6 % of false alarms) and before any trade was scored on its own dates. **It is an exception:** a failed validation usually closes a line, as in H23 and H26. The owner of the project allows one variant, H40.b, because no result has been seen, not even its sign. If this one fails too, the line is closed.

**What changes: only how chance is measured.** H40 estimated it from the differences between quarters. H40.b compares the result with what the same trades give on other dates, which is one of the three methods of H37.

**What does not:** the list, the trades left out, the entry, the exits, the two controls, the measure in R, every trade weighing the same, the four answers, what makes it useful, the costs, and what is described (§45).

**The p-value.** 10,000 maps in which the trades of each half-year move together by a random number of weeks, each inside the history of its coin, as in the validation of H40. It is twice the smaller share of maps that do as well or better, or as badly or worse. The 95 % interval holds the advantages that this test does not reject.

**Two ways to compare,** and the made-up markets below choose one before the registration: the plain mean, or the mean divided by its error between quarters, which allows for the trader choosing wilder or calmer days than the others. **Of those with 6 % of false alarms or less, the one that sees 0.4 R more often.** If neither has them, the line is closed.

**The markets where it is checked.** Moved dates cannot check a test that is built on them. And the made-up prices of §45 had no calm and wild spells, which real coins have. So the real prices are used without their direction: **each day, a coin toss decides whether the moves of all the coins are turned upside down.** The size of the moves, their calendar and what the coins share stay as they were; whoever chose the side well loses the merit. Bars are of four hours instead of five minutes, for time. The trades keep their dates, sides and distances.

**Validation, after the registration:** other tosses, until `stats.sequential` decides between 5 % and 7.5 % of false alarms. If it does not pass, the score is not run. Nothing is printed about the trades in the real market.

**What the answer is for.** The question is whether there is any advantage at all, so the estimate and its interval are given first, and also the interval of 80 %, which is a hint and not an answer. Whether it would be useful comes after.

**Outcome, 2 January 2027.** H40.b ([RESULTS.md](RESULTS.md)) passed its validation and was scored once: −0.24 R against the same trades on other dates (−0.59 to 0.24), p = 0.29. `Cannot be known`, with no sign of an advantage. Closed.
