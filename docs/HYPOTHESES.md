# Pre-registered hypotheses

**Date:** 17 October 2026.

Rules in [PROTOCOL.md](PROTOCOL.md). An entry is never edited after its test runs; changes create a
new variant, which counts as one more trial. Possible statuses: `pre-registered` → `running` →
`confirmed` / `rejected` / `retracted`.

Family A (classical TA) goes first. These tools can be defined precisely, are widely used and are
rarely tested against proper nulls, and testing them exercises the whole pipeline (FOUNDATIONS
D-10). The other families in the research agenda are pre-registered when their turn comes.
Family B (trend and momentum) starts at H4, family D (derivatives positioning) at H6, and family C
(multi-timeframe confluence) at H14.

---

## Common definitions

### R0: canonical regime

Used to match nulls and to stratify results. It is never optimised.

- **Trend (4h):** up if close > EMA(200) and the EMA(200) is higher than 20 bars earlier; down in the
  symmetric case; neutral otherwise.
- **Volatility (1d):** tercile of ATR(14)/close, computed over a rolling 365-day window that uses
  only past data.

This gives 3 × 3 = 9 regime cells.

- **Warm-up:** an indicator is undefined until its lookback is filled. That means 200 bars for
  EMA(200), 220 for its 20-bar slope and 14 for ATR(14); the volatility tercile needs at least 180
  daily bars in its window. Events whose R0 is undefined are excluded.

### Forward-return horizons

Counted from the open of the bar after the event: in practice, the first traded 1-minute open at
or after the event bar's close, because zero-volume bars are untradable (PROTOCOL §6). Exits are
taken the same way. Returns are divided by the event bar's ATR(14) as a fraction of its close.

| Event timeframe | Horizons |
|---|---|
| 1h | 4, 12 and 24 bars |
| 4h | 3, 6 and 12 bars |
| 1d | 1, 3 and 5 bars |

### Economic threshold

An effect counts as relevant only if the mean return in the predicted direction exceeds the mixed
round-trip cost (maker entry, taker exit ≈ 0.06 %) plus the estimated slippage.

### Data

Binance USDⓈ-M, point-in-time top-10 universe, from 2020 to the start of the sealed hold-out.

### Breakdown by asset

Every result is also reported separately for BTC, for ETH and for the remaining assets, as a point
estimate with its bootstrap interval and no p-value. BTC and ETH are the two most liquid assets
and the cheapest to trade, so an effect pooled across the universe may not hold for them. The
breakdowns only describe where an effect comes from: they decide nothing and enter no FDR family.

---

## H1: TD Sequential anticipates exhaustion

**Status:** rejected in all 54 cells, before the hold-out (26 October 2026;
[RESULTS.md](RESULTS.md)).

**Definition** (the canonical version in J. Perl, *DeMark Indicators*, 2008; any other version is a
variant):

- **Sell setup:** 9 consecutive closes with C[t] > C[t−4], preceded by a bullish price flip
  (C[t−1] < C[t−5] on the bar before bar 1). The buy setup is symmetric.
- **Perfection (sell):** the high of bar 8 or bar 9 is ≥ the highs of bars 6 and 7.
- **Sell countdown:** starting from the completed setup, count bars (not necessarily consecutive)
  with C ≥ the high two bars earlier, up to 13. The high of bar 13 must be ≥ the close of countdown
  bar 8. Cancellation rules follow the reference.

**Reading of the reference,** fixed before the test. It is written for the buy side, and the sell
side mirrors it. The true high and true low of a bar extend its high and low to the previous close.

- A setup's count continues past 9 while the sequence holds, and only a new price flip starts
  another setup, so each setup gives one setup-9 event. Perfection counts bars 8 and 9 only: the
  later perfection that the reference allows is not an event.
- The countdown starts on setup bar 9, inclusive. A bar that qualifies as 13 but fails the bar-8
  condition is deferred, and the 13 falls on the first later bar that meets both conditions.
- A developing buy countdown is erased when a sell setup reaches 9, or when a bar's true low is
  above the highest true high of the setup that started it (TDST). The four bars before the setup,
  whose inclusion the reference describes as under study, are left out.
- A new buy setup that completes during the countdown restarts it from its bar 9 if its true range
  is at least that of the active setup, measured over all of that setup's bars, and less than
  1.618 times it. Otherwise no rule applies and the count continues. The reference states this
  for a smaller setup nested in the active one, and its upper bound keeps larger setups from
  restarting the count.
- A buy setup that reaches 18 bars during the countdown restarts the countdown on that bar.

**Hypothesis:** after a sell (buy) setup 9, the normalised forward return is lower (higher) than
under the matched null. The same applies to countdown 13.

**Family cells:** {setup 9, perfected setup 9, countdown 13} × {buy, sell} × {1h, 4h, 1d} ×
3 horizons = 54 cells, with FDR control across all of them.

**Causality:** TD Sequential uses only past closes, and the event is known at the close of bar 9.
The future-invariance test is applied anyway.

**Criterion:** confirmed in a cell if it survives FDR, exceeds the economic threshold and is stable
(PROTOCOL §7). Otherwise, rejected in that cell.

---

## H2: Fibonacci retracement levels are special

**Status:** rejected in all cells of H2a and H2b, before the hold-out (27 October 2026;
[RESULTS.md](RESULTS.md)).

**Swings:** causal ATR ZigZag. A pivot is confirmed once price reverses by k·ATR(14) from the
extreme, and it stores its `confirmed_at`. Two registered variants: k = 2 and k = 3. The ZigZag
uses bar highs and lows and the ATR of the extreme's bar. A bar that sets a new extreme cannot also
confirm it, because the order of its high and low is unknown.

### H2a: Structural. Where do retracements stop?

This part is descriptive, so it may use completed retracements.

- **Measure:** the depth r = |B − C| / |B − A| of each completed retracement, where A→B is the
  impulse and C is the retracement extreme.
- **Hypothesis:** density is higher in the ±0.02 windows around r ∈ {0.382, 0.5, 0.618} than in
  equally wide windows at neighbouring levels.
- **Double null:**
  1. local smoothness of the empirical density;
  2. **synthetic series** (a block bootstrap of returns, which keeps volatility but destroys any
     memory of levels) run **through the same ZigZag**. The pivot algorithm shapes the distribution
     of r by itself, so the null must go through it too.
- **Statistic:** for each level L, the share of retracements in [L − 0.02, L + 0.02] minus the
  mean share of the two adjacent windows of the same width, [L − 0.06, L − 0.02) and
  (L + 0.02, L + 0.06]. A retracement is dated at the confirmation of C, and counts only if its
  symbol is in the universe that month.
- **Tests:** null 1 is a calendar-month block bootstrap of that excess, one-sided. For null 2, each
  symbol's bars are rebuilt from blocks of 24 consecutive bars drawn with replacement, keeping each
  bar's open, high, low and close relative to the previous close. Twenty such series go through
  the same ZigZag, and their mean excess is subtracted before the same bootstrap. A cell must
  reject both nulls, so its p-value is the larger of the two.
- **Criterion:** confirmed in a cell if it survives FDR and is stable (PROTOCOL §7).

### H2b: Tradable. Does touching a level anticipate continuation?

This part is causal: an impulse starts at a confirmed pivot and ends at the extreme reached so far.

- **Event:** while the R0 trend agrees with the impulse, price touches level r of the current
  impulse.
- **Impulse** (amended before any test, 27 October 2026): the up impulse runs from the last
  confirmed low A to the highest high since, up to the previous bar; B does not need to be
  confirmed. The down impulse mirrors it. The R0 trend decides which one can produce events. The
  original wording took the last confirmed impulse, with B confirmed. Measured on impulse lengths
  alone, before any test, B's confirmation (a reversal of k·ATR) has already crossed level 0.382
  in 79 % of impulses, 0.5 in 60 % and 0.618 in 42 %, at both k and both timeframes. The touches
  left would come from long impulses only, in a different mix for each level.
- **Touch:** the first bar whose low reaches the level (whose high, for a down impulse), unless it
  also sets a new extreme. Each level counts once per impulse, and a new extreme or a newly
  confirmed pivot starts a new impulse. The event is dated at that bar's close, and its direction is
  the impulse's.
- **Hypothesis:** the forward return in the impulse direction is higher after touching a Fibonacci
  level than after touching the control levels {0.45, 0.55, 0.70}.
- **Statistic:** the mean event-minus-baseline return (ENGINE.md §5) of the Fibonacci touches minus
  that of the control touches, both pooled and bootstrapped jointly by calendar month, one-sided,
  at the common horizons. The control levels are deeper on average (0.567 against 0.5). The pairs
  0.382/0.45, 0.5/0.55 and 0.618/0.70 are reported as a description.
- **Criterion:** Fibonacci must beat the neighbouring levels, not just random times. A pullback
  bouncing within a trend says nothing specific about Fibonacci. Confirmed in a cell if the
  difference survives FDR, the Fibonacci touches clear the economic threshold, and the difference
  is stable.

**Timeframes:** 1h and 4h.

**Families:** FDR is controlled separately for H2a and for H2b (Benjamini-Hochberg, q = 0.05).
H2a: 3 levels × k ∈ {2, 3} × 2 timeframes = 12 cells. H2b: k × timeframe × 3 horizons = 12 cells.

---

## H3: RSI adds information as a confirmation

**Status:** rejected in all cells of H3.0 and H3.1, before the hold-out (29 October 2026;
[RESULTS.md](RESULTS.md)). H3.2 was not evaluated, since no slope was confirmed.

**Rationale:** RSI is usually used to confirm other signals rather than as a stand-alone rule. The
primary variant therefore does not test a hard filter. It measures how much information RSI adds to
a signal that already exists.

**Definition:** Wilder's RSI(14), canonical 70/30 thresholds, never optimised. RSI is a normalised
momentum oscillator: RSI = 50 + 50·(G − L)/(G + L), where G and L are Wilder averages of gains and
losses.

**Two opposite readings, one test.** The common reading is **mean reversion**: a high RSI supports
shorts and a low RSI supports longs. The opposite reading is **momentum**: a high RSI supports longs,
because strong moves in crypto can persist. The test is two-sided, so it can tell the two apart
without spending an extra trial.

| Variant | What it measures |
|---|---|
| H3.0, confluence (primary) | Over the H1 and H2b events, RSI signed by trade direction: s = 50 − RSI for longs and s = RSI − 50 for shorts. **Hypothesis:** the slope of the normalised forward return against s is non-zero. A positive slope supports the mean-reversion reading; a negative one, the momentum reading. Reported together with a zone table: supportive (s > 20), neutral, opposing (s < −20). |
| H3.1, higher-timeframe RSI | Same as H3.0, using the RSI of the regime timeframe. |
| H3.2, hard veto | RSI > 70 vetoes longs and RSI < 30 vetoes shorts. **Evaluated only if H3.0 or H3.1 yields a positive slope:** if RSI carries no information, turning it into a rule cannot help. Measured as an ablation (with and without the veto), reporting the fraction of events kept. |

**Statistics:** the slope is estimated by regression, with a block-bootstrap confidence interval,
stratified by R0.

**Design issues that are measured, not assumed:**

- **Little variation within TD Sequential.** A sell setup 9 usually coincides with a high RSI, so
  within the H1 events the signed RSI may barely vary. If so, H3.0 on H1 is declared
  **inconclusive** rather than rejected, and the test relies on H2b.
- **Conflict with the trend.** In an uptrend, RSI spends long stretches above 70, so the
  mean-reversion reading would penalise exactly the longs that follow the trend. That is why results
  are stratified by R0.

**Specification,** fixed before the test (28 October 2026):

- **Events:** H1 setup 9 and countdown 13 at 1h, 4h and 1d, and the H2b Fibonacci touches with
  k = 2 at 1h and 4h, one event per bar. The perfected setup, a subset of setup 9, is left out.
  Buys and sells are pooled, since s already carries the direction.
- **Response:** the event-minus-baseline forward return (ENGINE.md §5) at the common horizons.
- **Slope:** least squares of the response on s, both demeaned within each R0 cell, so that only
  events in the same regime are compared. Its interval and two-sided p-value come from the
  calendar-month block bootstrap. It is reported per 10 RSI points.
- **H3.1:** the RSI of the next timeframe up, as of the event's close: 4h for 1h events and 1d for
  4h events. Daily events have no H3.1.
- **Inconclusive:** a cell where s has a standard deviation below 5 RSI points across its events.
  Measured before the test on the RSI at the events alone, it is about 8 in H1 and 9 in H2b. No H1
  event has s below −20, so the opposing zone of the table stays empty for H1.
- **Criterion:** a slope is confirmed in a cell if it survives FDR and is stable (PROTOCOL §7); its
  sign gives the reading. H3.0 and H3.1 measure information, not a trade: the economic threshold
  applies to H3.2.
- **Families:** FDR is controlled separately for H3.0, with 24 cells (2 H1 signals × 3 timeframes
  × 3 horizons, and H2b × 2 timeframes × 3 horizons), and for H3.1, with 18.

**Phase 4:** the most faithful form of a non-decisive confirmation is RSI as a feature of the
meta-model, where its weight is learned and the calibrated probability decides. H3.0 tells whether
it is worth including.

---

## H4: Time-series momentum

**Status:** rejected in all cells of H4.0 and H4.1, before the hold-out (1 November 2026;
[RESULTS.md](RESULTS.md)). H4.2 was not run, since no cell was confirmed.

**Family B** (FOUNDATIONS §4) asks whether time-series momentum holds at intraday and swing
horizons, net of costs, and whether trend filters can be designed by their frequency response
instead of being tuned. The question predates every test in this file. Family A's results
described continuation after intraday exhaustion signals. That observation did not shape this
entry, which follows the literature, and it would need data not used here to count as evidence.

**Rationale:** time-series momentum, an asset's own past return predicting its future return, is
among the best-documented effects across asset classes (Moskowitz, Ooi & Pedersen, 2012). It has
been reported for cryptocurrencies at daily and weekly horizons (Liu & Tsyvinski, 2021) and within
the day for Bitcoin (Shen, Urquhart & Wang, 2022). At the shortest horizons the evidence is mixed:
across thousands of coins the previous day's return reverses, while the largest and most liquid
coins show daily momentum instead (Zaremba et al., 2021). The test is therefore two-sided.

**Signal:** at the close of every bar, s = ln C[t] − ln C[t−L], the return over the last L bars.
Every candidate bar is an event, with direction sign(s); bars with s = 0 are dropped. The effect is
then the covariance between the sign of the signal and the forward return within each stratum:
positive means momentum, negative means reversal.

**Lookbacks,** fixed in calendar time: 1 day, 1 week and 4 weeks.

| Timeframe | L (bars) | Horizons (bars) |
|---|---|---|
| 1h | 24, 168, 672 | 4, 12, 24 |
| 4h | 6, 42, 168 | 3, 6, 12 |
| 1d | 1, 7, 28 | 1, 3, 5 |

**Variants:**

| Variant | Baseline | Question |
|---|---|---|
| H4.0 (primary) | Symbol × R0 volatility tercile (PROTOCOL §5) | Is there momentum or reversal beyond each asset's drift? |
| H4.1 | Symbol × R0 cell | Does the signal add anything to the R0 regime? |
| H4.2 | A net strategy, run only on the cells that H4.0 or H4.1 confirm | Does it survive costs? |

**Statistics (H4.0, H4.1):** the event-minus-baseline mean in ATR units, with the calendar-month
block bootstrap, two-sided, at the common horizons. FDR is controlled separately for H4.0 and for
H4.1, each with 27 cells (3 timeframes × 3 lookbacks × 3 horizons).

**Criterion (H4.0, H4.1):** confirmed in a cell if it survives FDR and is stable (PROTOCOL §7); its
sign gives the reading. Like H3.0, these measure information, and the economic threshold applies
to H4.2.

**Validation before the test.** Consecutive events share most of their lookback, so the signal
persists for weeks and straddles month boundaries, unlike the sparse events on which the bootstrap
was calibrated (ENGINE.md §6). Before H4 runs, the bootstrap is run on H4.0 signals computed from
each symbol's own prices, shifted circularly by a random offset of at least 180 days. That keeps
the persistence and removes any link with the forward returns. Over 100 shifts per cell, p < 0.05
must occur in at most 8 % of the 2,700 tests. Otherwise family B resamples calendar quarters
instead of months, and the check is repeated.

**Measured before the test,** on the research period:

- **Overlap with R0.** The R0 trend is neutral on 9.4 % of candidate bars. Where it is not, the
  sign of s agrees with it on 55 % of bars with a 1-day lookback, 74 % with 1 week and 87 % with
  4 weeks. At 4 weeks, H4.1 has little variation within a cell to work with.
- **Balance.** 47 % to 49 % of the signals are long, at every lookback.
- **A partial look at the outcome.** The flip rates measured for H5 compare the signal at t with
  the signal h bars later, which uses returns after t. Where h equals L, that is, at the 1-day
  lookback with a 1-day horizon (1h: L = h = 24; 4h: L = h = 6; 1d: L = h = 1), the measurement
  is the sign of consecutive daily returns. It flipped on 52.6 % to 53.0 % of occasions, against
  50 % without autocorrelation. The grid, the kernels and the two-sided test were fixed before
  that measurement and were not changed after it, and those three cells stay in their families.

**H4.2, the strategy,** fixed now and run only on confirmed cells, in the direction of the
confirmed effect: with the signal for momentum, against it for reversal.

- **Positions:** every h bars, at closes counted from the Unix epoch, the position on each
  universe symbol takes the direction of the signal, filled at the next traded 1-minute open. A
  position whose direction is unchanged is kept, with no trade. If the rebalance bar is
  untradable, the position is kept until the next rebalance. A symbol that has left the universe
  is closed at its next rebalance.
- **Size:** set at entry, so that one ATR(14) of the decision timeframe is the same fraction of
  equity for every asset (PROTOCOL §8). There is no stop or target: exit policies are a separate
  ablation (FOUNDATIONS §6).
- **Costs:** the engine's taker fees on both sides, slippage at the fill minute and hourly funding
  (PROTOCOL §6). A reversal pays both sides.
- **Returns:** open positions are marked to market daily at 00:00 UTC. Daily portfolio returns are
  reported gross and net, from 2023-05-20 as well, and against buy-and-hold at equal risk.
- **Criterion:** a Deflated Sharpe Ratio of the net daily returns above 0.95, with a trial count
  that includes every strategy run in family B (H4.2 and H5.1) at the time of reading; at least
  100 position changes; a maximum drawdown no larger than twice the annualised volatility of the
  daily returns; and a positive net mean in at least 2/3 of the complete years and of the assets.

**Hold-out:** each cell confirmed by H4.0 or H4.1 is checked once on the hold-out. Its effect must
keep its sign, and if its H4.2 strategy passed, its net mean return must be positive there too.
Six months make this a check of sign, not of significance.

**Causality:** s uses closes up to the event bar, and forward returns start at the next traded
open. The future-invariance test is applied.

---

## H5: Trend filters designed by their frequency response

**Status:** not run, since H4 confirmed no cell (1 November 2026). It was to run only on the cells
that H4 confirms.

**Rationale:** every linear trend rule is a weighted sum of past returns, so its behaviour follows
from its kernel (Levine & Pedersen, 2016). The H4 signal is a box kernel over the last L returns.
Price above its exponential moving average is an exponential kernel, and so is the steady-state
Kalman estimate of a drift that follows a random walk, observed through white-noise returns:
matching its lag fixes the noise ratio. Kernels of equal lag differ in how much of the most recent
returns they pass, which sets how often the sign of the signal flips and therefore what it costs
to trade. Under white-noise returns, the probability that the sign differs between two decisions h
bars apart is arccos(ρ_h)/π, where ρ_h is the kernel's autocorrelation at lag h. That prediction
needs no return data.

**Kernels,** all with the same centre of mass, (L − 1)/2 bars, with L from H4:

| Kernel | Weight on the return k bars back | As a rule |
|---|---|---|
| Box (H4) | 1 for k < L | Price above its level L bars ago |
| 1-pole | (1 − α)^k, α = 2/(L + 1) | Price above its EMA(L); the steady-state Kalman filter of a random-walk drift |
| 2-pole, critically damped | (k + 1)(1 − α)^k, α = 4/(L + 3) | The EMA of the EMA of returns |

At L = 1 the three coincide, so the 1-day lookback on the daily timeframe has no H5 cell.
Predicted flip probabilities at 1h with L = 168, for example: 0.070, 0.097 and 0.029 at h = 4, and
0.172, 0.229 and 0.152 at h = 24. When h ≥ L the differences shrink: all three lie between 0.45
and 0.5.

**Variants:**

- **H5.0, information:** in each confirmed cell, the paired difference between the effect of each
  alternative kernel and that of the box, with the events, baseline and bootstrap of the family
  that confirmed the cell. Two-sided.
- **H5.1, net:** in each confirmed cell with h < L, the H4.2 strategy with each kernel, and the
  paired difference of its daily net returns against the box, bootstrapped by calendar month.
  One-sided, in the direction that the flip probabilities predict: the kernel that flips less is
  expected to earn more.

**Criterion:** FDR is controlled separately for H5.0 and H5.1, each over all its comparisons, and
stability is required as in PROTOCOL §7. A confirmed H5.1 comparison supports choosing a trend
filter by its frequency response; H5.0 says whether the shape of the kernel changes the
information.

**Measured before the test:** on the research period, the flip rates of the three kernels are
within 0.03 of the white-noise prediction at every timeframe, lookback and horizon. H4 discloses
what that measurement revealed about the outcome.

---

## H6: Cross-sectional funding carry

**Status:** not run, since its validation failed (23 December 2026; [RESULTS.md](RESULTS.md)).

**Family D** (FOUNDATIONS §4) asks whether derivatives positioning (funding rates, basis and open
interest) predicts returns. The event studies of families A and B could detect only effects larger
than most strategies earn ([RESULTS.md](RESULTS.md), "What each test could detect"). Family D
therefore starts from a single primary hypothesis, tested directly as a strategy net of costs, with
its power computed before this entry.

**Rationale:** a perpetual's funding rate is what leveraged longs pay shorts to keep its price close
to spot. It rises when leveraged demand for upside outruns the capital willing to take the other
side. Schmeling, Schrimpf & Todorov (2023) trace the large and volatile carry of Bitcoin and Ether
futures to trend-chasing smaller investors seeking leveraged exposure in booms and to scarce
arbitrage capital, and find that a high carry predicts price crashes. Across coins, a high funding
rate marks the most crowded long positioning. A book short the highest funding rates and long the
lowest collects the difference, and also gains on price if the crowding unwinds. If crowded coins
keep rising instead, the price legs can cost more than the carry earns. The test asks whether the
sum is positive net of costs.

**Universe and period:** the point-in-time top 30 by 30-day quote volume, ranked as the top 10 is
(crypto perpetuals only), from the first rebalance of July 2020, the first month with 30 members,
to the start of the hold-out.

**Signal:** at each rebalance time t, every 7 days at 00:00 UTC counted from the Unix epoch (a
Thursday), the sum of the Binance funding rates the symbol settled from t − 7 days up to, but not
including, the settlement at t. It is a sum rather than a mean so that symbols settling every 8, 4
or 1 hours compare: it is the funding a long paid over the week.

**The book:**

- **Eligible:** universe members in the month of t with ATR(14) defined on the daily bars closed by
  t and at least one settlement in the window.
- **Sides:** eligible symbols are sorted by the signal, with ties broken by symbol. The ⌊n/2⌋
  highest are short and the ⌊n/2⌋ lowest long; with an odd count, the middle one is not held.
- **Size:** weights proportional to 1/(ATR(14)/close) on the daily bar closing at t, scaled to a
  gross notional of 1: equal risk per position (PROTOCOL §8). The book is balanced in risk, not in
  notional, and its net notional is reported.
- **Rebalance:** every 7 days, every position is reset to its target weight and only the
  difference with its marked notional is traded. A symbol that left the universe or is no longer
  eligible is closed.
- **Fills:** at the open of the Binance daily bar that starts at t. A zero-volume daily bar is
  untradable (PROTOCOL §6): that symbol's position is kept unchanged until the next rebalance, and
  a new one is not opened. A symbol that stops trading between rebalances is closed at its last
  daily close.
- **Costs** (PROTOCOL §6): taker fees on every traded notional; slippage of half the Hyperliquid
  impact spread at the 00:00 minute, with §6's fallbacks; and funding on every position,
  Hyperliquid's hourly rates while the symbol is listed there for the whole week, Binance's
  otherwise. Symbols are mapped to Hyperliquid coins by daily closes, with the 2 % tolerance of the
  hourly mapping.
- **Returns:** positions are marked to market at every daily close. Daily returns are on a fixed
  capital of 1, gross and net; funding is booked on the day it settles and trading costs on the
  rebalance day.

**Criterion:** a single strategy, so no FDR. H6 is confirmed if all of the following hold.

1. The Deflated Sharpe Ratio of the net daily returns exceeds 0.95 (PROTOCOL §8), counting every
   strategy run in the project at the time of reading. H6 is the first, so this is the
   probabilistic Sharpe ratio against zero, one-sided. Validation and stability re-runs are not
   counted as trials.
2. The calendar-month block bootstrap of the mean net daily return gives a one-sided p-value below
   0.05. Unlike the DSR, it allows for autocorrelation within a month.
3. Hard constraints: at least 100 position changes (a position opened, closed or reversed), and a
   maximum drawdown no larger than twice the annualised volatility of the net daily returns.
4. Stability (PROTOCOL §7, portfolio strategies): a positive net mean in at least 2/3 of the
   complete years (2021-2025); with each symbol removed from the universe in turn; and in each
   liquidity half, ranks 1-15 and 16-30 of the monthly ranking, each half sorting its own sides.

**Validation before the test:** 200 random books with the same calendar, universe, eligibility,
sizes, fills and costs. Their sides come from a random score per symbol that follows an AR(1)
process from one rebalance to the next, with its coefficient chosen so that the random books
change side as often as the strategy does, which depends on the signal alone. A symbol entering
the universe draws a fresh score. The gross mean daily return, averaged over the books, must lie
within two standard errors of zero, so that net returns are about −costs (PROTOCOL §6). Each of the
two tests in criteria 1 and 2, applied to the gross returns of every book, may give p < 0.05 in at
most 8 % of them. Otherwise H6 does not run: the cause is reported, and any fix is pre-registered
as a variant.

**Reported as well,** deciding nothing:

- the net return split into funding collected, the price return of each leg, fees and slippage;
- results from 2023-05-20, where costs and funding are measured on Hyperliquid for every listed
  symbol, and by year;
- turnover, net notional, the correlation of daily returns with Bitcoin's, Sortino and Calmar;
- the largest contributions by symbol, with Bitcoin and Ether named. They replace the usual
  breakdown by asset, since one asset's contribution mostly reflects the side it held and the
  market's direction (PROTOCOL §7).

**Measured before the test,** with no funding after a decision and no return conditioned on the
signal:

- **The signal.** About 29.8 members a day. Annualised 7-day funding has a median of 7.7 %, with
  5th and 95th percentiles of −42 % and 72 %.
- **The carry gap.** The mean annualised funding of the higher half minus that of the lower half
  has a median of 21.5 % and a mean of 38.3 % a year, lowest in 2024 (median 13.5 %).
- **Book volatility.** Random equal-risk long-short books with a gross notional of 1 have an
  annualised volatility of 21.2 % in the top 10, 16.8 % in the top 20 and 14.6 % in the top 30.
- **Power.** A book that earned half the gap a year and nothing else, before costs, would have a
  Sharpe ratio of 0.74 to 1.31 (from the median and the mean gap), and would pass criterion 1 with
  a probability of 55 % to 93 %. In the top 10 those figures were 0.35 to 0.75 and 21 % to 56 %,
  which is why the universe is the top 30. Funding was downloaded for the symbols added.

**Hold-out:** if H6 is confirmed, the strategy runs once on the hold-out, where its net mean must
be positive. Six months make this a check of sign, not of significance.

**Causality:** the signal uses settlements before t, sizes use daily bars closed by t, fills are at
the open of the bar starting at t, and the universe is point in time. The future-invariance test is
applied to the signal and to the book.

---

## H6.b: Cross-sectional funding carry, with a corrected test

**Status:** rejected before the hold-out (23 December 2026; [RESULTS.md](RESULTS.md)).

**Family D,** a variant of H6. **Strategy trial number 1.** H6 did not run, because its validation
failed: the probabilistic Sharpe ratio rejected 9.0 % of 200 random books at p < 0.05, against a
limit of 8 % ([RESULTS.md](RESULTS.md)). H6.b tests the same strategy with that test corrected.
The returns of the strategy have never been computed, so H6 does not count as a strategy trial.

**What was seen before this entry:** the returns of random books only, those of the failed
validation, of its 2,000-book diagnosis, of the paper-trading control and of one rehearsal of the
code. The corrections below come from that diagnosis. The H6 signal has never been combined with a return.

**Null hypothesis:** the mean net daily return of the book is zero or negative.

**Metric:** the annualised Sharpe ratio of net daily returns (PROTOCOL §8).

**Rule:** the universe, period, signal, book, sizes, rebalance, fills and costs of H6, unchanged,
except for change 2. In short: every 7 days, short the half of the point-in-time top 30 with the
highest 7-day funding and long the other half, at equal risk and a gross notional of 1.

**Changes from H6:**

1. **The Sharpe ratio test allows for autocorrelation.** With T daily returns, SR their per-day
   Sharpe ratio, g3 their skewness and g4 their kurtosis, the statistic is

   z = SR · √(T − 1) / √(1 − g3·SR + (g4 − 1)/4 · SR²) / √max(1, RV28)

   where RV28 is the variance of the sums over consecutive, non-overlapping 28-day blocks, counted
   from the first day and dropping the incomplete last one, divided by 28 times the variance of the
   daily returns. Both are sample variances (n − 1). The correction can only make the test
   stricter.
2. **The settlement at t belongs to the position held before t.** Binance settlement times are
   rounded to the nearest hour. A position opened at a rebalance t neither pays nor receives the
   settlement at t; the one held until t does. Hyperliquid's funding already works that way.
3. **A stricter validation,** with 2,000 books, a limit of 6 % and new seeds (below).

**The deflation, for this entry and those that refer to it.** For the strategy trial number N, the
Deflated Sharpe Ratio is Φ(z − E(N)), where E(N) is the expected maximum of N independent standard
normal draws in the approximation of Bailey & López de Prado that `src/stats.py` uses: E(1) = 0,
E(2) = 0.52 and E(3) = 0.85. This sets the variance of the Sharpe ratio across trials to its
sampling variance without skill, because two or three trials are too few to estimate it. The
number of each trial is fixed in its entry, and stays the same if an earlier one fails its
validation and does not run.

**Criterion:** a single strategy, so no FDR. H6.b is confirmed if all of the following hold.

1. The Deflated Sharpe Ratio of the net daily returns, as defined above with N = 1, exceeds 0.95:
   z above 1.645.
2. The calendar-month block bootstrap of the mean net daily return gives a one-sided p-value below
   0.05 (2,000 resamples, seed 0).
3. At least 100 position changes, and a maximum drawdown no larger than twice the annualised
   volatility of the net daily returns.
4. Stability (PROTOCOL §7, portfolio strategies): a positive net mean in at least 2/3 of the
   complete years (2021-2025); with each symbol removed from the universe in turn; and in each
   liquidity half, ranks 1-15 and 16-30, each half sorting its own sides.

**Validation before the test:** the random books of H6, whose sides follow an AR(1) score per
symbol calibrated to change side as often as the strategy, but 2,000 of them. Seeds: 20 for the
calibration, 21 for the scores and 2,100,000 plus the book's index for the bootstrap. All of the
following must hold:

- the gross mean daily return, averaged over the books, lies within two standard errors of zero;
- p = 1 − Φ(z), on the gross returns of each book, is below 0.05 in at most 6 % of them;
- the p-value of criterion 2, on the same returns, is below 0.05 in at most 6 % of them.

The limit is two standard errors above 5 %. The uncorrected test, which rejected 7.4 % of the
diagnosis books, would have passed the former limit of 8 % with this many books. If the validation
fails, H6.b does not run and the failure is reported.

**Power:** a book that earned half the median or the mean funding gap and nothing else, before
costs, would have a Sharpe ratio of 0.74 or 1.31 (H6). With RV28 at the 1.22 of the diagnosis, it
would pass criterion 1 with a probability of 48 % or 88 %, against 55 % and 93 % in H6. A strategy
needs a true Sharpe ratio of about 1.13 to pass it with a probability of 80 %. A rejection would
therefore exclude a large advantage, not a small one.

**Reported as well,** deciding nothing: everything H6 lists, and the standard descriptions.

- **Three best months:** the total net return, the sum of its three best calendar months and the
  total without them.
- **Stability over time:** net return and Sharpe ratio by year, in three equal parts of the period,
  and before and after 2023-05-20.
- **Tradable coins only:** the result from 2023-05-20 with the universe restricted at each
  rebalance to the symbols then listed on Hyperliquid, which form their own sides.

**Hold-out:** if H6.b is confirmed, the strategy runs once on the hold-out, where its net mean must
be positive. This is the single access of H6 and its variants.

**Causality:** as in H6. The future-invariance test is applied to the signal and to the book.

---

## H7: Portfolio time-series momentum

**Status:** not run, since its validation failed (23 December 2026; [RESULTS.md](RESULTS.md)).

**Family B. Strategy trial number 2,** whether or not H6.b runs.

**Rationale:** Moskowitz, Ooi & Pedersen (2012) document that the past return of a futures contract
predicts its own future return over horizons of up to a year, and that a portfolio diversified
across contracts exploits it. Liu & Tsyvinski (2021) report time-series momentum in
cryptocurrencies. Zarattini, Pagani & Barbon (2025) combine trend rules with several lookbacks and
volatility-based sizes on Bitcoin and liquid altcoins. Han, Kang & Ryu, who study crypto momentum
under realistic assumptions, report strong time-series momentum but warn that a t-test on mean
returns is not enough to judge whether it is profitable. Two risks are specific to this book: it is
exposed to the market's direction, and it may pay funding when it is long. For this entry only the
abstracts or summaries of these studies were checked, so it quotes no figure from them.

**What H4 already saw.** H7 is not a fresh look at the data.

- H4 tested the sign of the past return over 1 day, 1 week and 4 weeks, on the top 10 and over
  this same period, and was rejected in every cell. The 28-day lookback of H7 is H4's 4-week
  lookback.
- On daily bars, H4.0 measured with it effects of +0.010, +0.028 and +0.049 ATR over 1, 3 and 5
  days, with p-values of 0.20, 0.21 and 0.17. Over 5 days the effect was +0.15 ATR in Bitcoin,
  +0.14 in Ether and +0.02 in the other assets.
- One of the three lookbacks has therefore been seen in part of the universe, with a weak positive
  effect concentrated in two assets. No run has measured returns after 84-day or 168-day signals,
  or after any trend signal in ranks 11-30.
- H7 asks another question: whether a diversified book with longer lookbacks earns anything net of
  costs. Its lookbacks were chosen knowing H4's result, so expectations should be modest.

**Null hypothesis:** the mean net daily return of the book is zero or negative.

**Metric:** the annualised Sharpe ratio of net daily returns (PROTOCOL §8).

**Universe, period and rebalance:** those of H6: the point-in-time top 30, every 7 days at 00:00
UTC counted from the Unix epoch, from July 2020 to the start of the hold-out.

**Signal:** at each rebalance t, for L = 28, 84 and 168 daily bars, the sign of
ln C[t] − ln C[t−L], where C[t] is the close of the daily bar closing at t. The signal s is the
mean of the available signs, so it lies between −1 and 1. A lookback longer than the symbol's
history is left out of the mean.

**The book:**

- **Eligible:** the eligible symbols of H6 whose 28-day return is defined.
- **Raw weights:** s / (ATR(14)/close), with the ATR and the close of the daily bar closing at t. A
  positive s is a long position, a negative one a short, and a symbol with s = 0 is not held. The
  book is directional: nothing balances its longs and shorts.
- **Scale:** all weights are multiplied by the same factor, the smaller of two: the one that brings
  the predicted volatility to 20 % a year, and the one that brings the gross notional to 2. The
  predicted volatility is the standard deviation (dividing by n), times √365, of the 90 daily
  returns up to t of a book holding the raw weights fixed, computed with each symbol's daily log
  returns. Days before a symbol's first return count as zero.
- **Rebalance, fills, costs and returns:** those of H6, with the funding rule of H6.b (its change
  2). Every position is reset to its target weight at each rebalance.

**Criterion:** a single strategy, so no FDR. H7 is confirmed if all of the following hold.

1. The Deflated Sharpe Ratio of the net daily returns, as defined in H6.b with N = 2, exceeds 0.95:
   z above 1.645 + 0.52.
2. The calendar-month block bootstrap of the mean net daily return gives a one-sided p-value below
   0.05 (2,000 resamples, seed 0).
3. At least 100 position changes (a position opened, closed or reversed), and a maximum drawdown no
   larger than twice the annualised volatility of the net daily returns.
4. Stability (PROTOCOL §7, portfolio strategies): a positive net mean in at least 2/3 of the
   complete years (2021-2025); with each symbol removed from the universe in turn; and in each
   liquidity half, ranks 1-15 and 16-30. Each of these books is scaled to its own 20 %.

**Validation before the test:** 2,000 random books with the same calendar, universe, eligibility,
sizes, scale, fills and costs, whose signals come from synthetic prices. In each book, every
symbol's daily log returns are √0.53 times a factor common to all symbols plus √0.47 times a term
of its own, all independent standard normal draws. The three signs are computed on those returns,
and a lookback is available only where it is in the real data. The random signals thus persist,
agree across lookbacks and move together across symbols roughly as the real ones do, without any
link to real returns. The 0.53 is the mean pairwise correlation of the members' daily returns over
the 90 days before each rebalance. Seeds: 31 for the synthetic returns and 3,100,000 plus the
book's index for the bootstrap. All of the following must hold:

- the gross mean daily return, averaged over the books, lies within two standard errors of zero;
- p = 1 − Φ(z), on the gross returns of each book and before any deflation, is below 0.05 in at
  most 6 % of them;
- the p-value of criterion 2, on the same returns, is below 0.05 in at most 6 % of them.

If the validation fails, H7 does not run and the failure is reported.

**Measured before the test,** with no return conditioned on the signal:

- **The book.** 29.4 eligible symbols per rebalance; a mean gross notional of 0.48 and a maximum of
  1.46, so the cap of 2 never acts; net long at 51 % of rebalances.
- **Trading costs.** A turnover of 18.8 times the capital a year, which costs 0.85 % in fees and
  0.50 % in slippage. The funding it would pay or collect was not computed.
- **Volatility.** Books with random signs realise 21 % a year, close to the 20 % targeted, with an
  RV28 of 1.11 to 1.14.
- **Synthetic signals.** From one rebalance to the next, the real signs flip on 21.6 %, 11.1 % and
  7.7 % of occasions for L = 28, 84 and 168. In three synthetic draws they flipped on 23 % to 24 %,
  12 % to 14 % and 9 % to 12 %.
- **Power.** With RV28 = 1.2, criterion 1 is passed with a probability of 12 %, 52 % and 89 % for
  true Sharpe ratios of 0.5, 1.0 and 1.5, and of 80 % for 1.37. The other criteria take away up to
  4 points, without counting the removal of each symbol, which was not simulated. A rejection would
  exclude a large advantage, not a small one.

**Reported as well,** deciding nothing:

- the three standard descriptions of H6.b: three best months, stability over time, and tradable
  coins only;
- the net return split into the price return of longs and of shorts, funding, fees and slippage;
- the correlation of daily returns with Bitcoin's, and the results in the years in which Bitcoin
  fell, since the book is not market neutral;
- buy-and-hold Bitcoin at the same realised volatility (PROTOCOL §5);
- turnover, gross and net notional, Sortino, Calmar and the largest contributions by symbol, with
  Bitcoin and Ether named.

**Hold-out:** if H7 is confirmed, the strategy runs once on the hold-out, where its net mean must be
positive. Six months make this a check of sign, not of significance.

**Causality:** signals, sizes and the scale use daily bars closed by t, fills are at the open of the
bar starting at t, and the universe is point in time. The future-invariance test is applied to the
signal, to the scale and to the book.

---

## H8: Composite relative value

**Status:** rejected before the hold-out (23 December 2026; [RESULTS.md](RESULTS.md)).

**Families D, E and F** (FOUNDATIONS §4). **Strategy trial number 3,** whether or not H6.b and H7
run.

**Its composition is fixed before any of its parts is tested.** One of its three signals is the
funding of H6.b, and this entry is published before H6.b runs. The signals, their signs and their
equal weights do not change with what H6.b or H7 show.

**Rationale:** three separate reasons why one coin may earn more than another, in a single test.

1. **Funding.** A high funding rate marks crowded leveraged longs (Schmeling, Schrimpf & Todorov,
   2023; see H6).
2. **Relative momentum.** Liu, Tsyvinski & Wu (2022) find that three factors, the crypto market,
   size and momentum, capture the cross-section of cryptocurrency returns.
3. **Low volatility.** Investors who cannot use leverage may overpay for risky assets instead
   (Frazzini & Pedersen, 2014, whose measure of risk is beta; here it is total volatility).

**Evidence against:** Han, Kang & Ryu report weak cross-sectional momentum in cryptocurrencies under
realistic assumptions, and Burggraf & Rudolf (2021) find no significant low-volatility premium
across 1,000 of them. For this entry only the abstracts of the studies in points 2 and 3 and in
this paragraph were checked, so it quotes no return from them.

**What earlier tests saw:** H4 measured time-series momentum over 1 and 4 weeks in the top 10, not
the ranking of coins against each other over 21 days. No run has measured returns after any of the
three signals ranked across coins.

**Null hypothesis:** the mean net daily return of the book is zero or negative.

**Metric:** the annualised Sharpe ratio of net daily returns (PROTOCOL §8).

**Universe, period and rebalance:** those of H6: the point-in-time top 30, every 7 days at 00:00
UTC counted from the Unix epoch, from July 2020 to the start of the hold-out.

**Signal:** at each rebalance t, three quantities per symbol, from data up to t:

- **F,** the 7-day funding of H6: the Binance rates settled from t − 7 days up to, but not
  including, t;
- **M,** the 21-day return, ln C[t] − ln C[t−21], on daily closes;
- **V,** the sample standard deviation of the last 28 daily log returns.

Each is ranked in ascending order among the eligible symbols, with tied values sharing their mean
rank. The score is rank(F) − rank(M) + rank(V). It has the order of the sum of the three ranks
scaled from 0 to 1, with M's reversed. A high score marks a coin with high funding, a poor recent
return and high volatility.

**The book:**

- **Eligible:** the eligible symbols of H6 with M and V defined. All three signals are required.
- **Sides:** eligible symbols are sorted by the score, with ties broken by symbol. The ⌊n/2⌋ highest
  are short and the ⌊n/2⌋ lowest long; with an odd count, the middle one is not held.
- **Size, rebalance, fills, costs and returns:** those of H6: weights proportional to
  1/(ATR(14)/close), scaled to a gross notional of 1, with the funding rule of H6.b (its change 2).

**Criterion:** a single strategy, so no FDR. H8 is confirmed if all of the following hold.

1. The Deflated Sharpe Ratio of the net daily returns, as defined in H6.b with N = 3, exceeds 0.95:
   z above 1.645 + 0.85.
2. The calendar-month block bootstrap of the mean net daily return gives a one-sided p-value below
   0.05 (2,000 resamples, seed 0).
3. At least 100 position changes (a position opened, closed or reversed), and a maximum drawdown no
   larger than twice the annualised volatility of the net daily returns.
4. Stability (PROTOCOL §7, portfolio strategies): a positive net mean in at least 2/3 of the
   complete years (2021-2025); with each symbol removed from the universe in turn; and in each
   liquidity half, ranks 1-15 and 16-30. Each of these books computes its own ranks and sides.

A confirmation supports the composite, not each of its signals.

**Validation before the test:** 2,000 random books built as in H6, on the eligible symbols of H8,
with the AR(1) coefficient calibrated so that they change side as often as the composite does.
Seeds: 40 for the calibration, 41 for the scores and 4,100,000 plus the book's index for the
bootstrap. All of the following must hold:

- the gross mean daily return, averaged over the books, lies within two standard errors of zero;
- p = 1 − Φ(z), on the gross returns of each book and before any deflation, is below 0.05 in at
  most 6 % of them;
- the p-value of criterion 2, on the same returns, is below 0.05 in at most 6 % of them.

If the validation fails, H8 does not run and the failure is reported.

**Measured before the test,** with no return conditioned on the signals:

- **The signals barely overlap.** Their mean rank correlations are −0.04 (F and M), 0.06 (F and V)
  and 0.02 (M and V). The composite takes the side that each signal alone would take in 70 % to
  73 % of its positions.
- **The book.** 29.0 positions; a position changes side on 21.5 % of rebalances; the net notional is
  +0.21 on average, because calm coins get larger notionals and are mostly long.
- **Trading costs.** A turnover of 30.2 times the capital a year, which costs 1.36 % in fees and
  0.82 % in slippage. The funding it would pay or collect was not computed.
- **Volatility.** Random books with the same rate of side changes have an annualised volatility of
  16.4 % and an RV28 of 1.18.
- **Power.** With RV28 = 1.2, criterion 1 is passed with a probability of 6 %, 37 % and 81 % for
  true Sharpe ratios of 0.5, 1.0 and 1.5, and of 80 % for 1.52. If each signal had a Sharpe ratio
  of 0.5 and their returns were independent, which is an assumption and not a measurement, the
  composite would have about 0.87 and pass with a probability of 26 %. The other criteria take
  away up to 2 points, without counting the removal of each symbol, which was not simulated. A
  rejection would exclude a large advantage, not a small one.

**Reported as well,** deciding nothing:

- the three standard descriptions of H6.b: three best months, stability over time, and tradable
  coins only;
- a breakdown by signal: for each one, the net return of the positions on the side that it alone
  would take, and that of the rest. No book is run on relative momentum or on low volatility
  alone, which would be another strategy trial;
- the correlation of daily returns with H6.b's, if it ran, since the two share a signal;
- the net return split into the price return of each leg, funding, fees and slippage; turnover, net
  notional, the correlation with Bitcoin's daily returns, Sortino, Calmar and the largest
  contributions by symbol, with Bitcoin and Ether named.

**Hold-out:** if H8 is confirmed, the strategy runs once on the hold-out, where its net mean must be
positive. Six months make this a check of sign, not of significance.

**Causality:** funding settles before t, returns, volatility and sizes use daily bars closed by t,
fills are at the open of the bar starting at t, and the universe is point in time. The
future-invariance test is applied to the three signals, to the score and to the book.

---

## H14: Pullback to the volume zone of an impulse

**Status:** rejected before the hold-out (24 December 2026; [RESULTS.md](RESULTS.md)).

**Family C** (FOUNDATIONS §4). **Strategy trial number 4.** H14, H15 and H16 are one batch
(FOUNDATIONS D-14): all three are registered before any of them runs, each keeps its trial number
whether or not the others run, and none gets a variant if it fails. Numbers 9 to 13 belong to
proposals that were never registered. H15 and H16 refer to this entry for everything they share.

**Rationale:** in a trend, buyers who missed an impulse may wait for the price area where most of it
was traded. The higher timeframes give the direction, the impulse gives the zone, and a break of
structure on a low timeframe shows that the pullback has ended.

**Evidence for,** by analogy only: Osler (2000) tests the support and resistance levels that six firms
sent to their currency clients in 1996-98. Intraday trends were interrupted at them 60.8 % of the
time, against 56.2 % at arbitrary levels. The paper does not test whether that pays for its costs.

**Evidence against:** H2 found that touches of Fibonacci retracement levels do no better than
touches of neighbouring levels, and H4 found no momentum per asset in 54 tests. This rule uses no
Fibonacci level, but its trend filter resembles H4's signals. That is why the baseline has the same
trend filter.

**Null hypotheses:** (a) the mean net daily return is zero or negative; (b) the mean net result per
trade is no better than that of random entries with the same background and the same management.

**Metric:** the annualised Sharpe ratio of net daily returns (PROTOCOL §8).

**Common setting:**

- **Universe and period:** the point-in-time top 10, from February 2020 to the start of the hold-out.
  A signal counts if its symbol is in the universe that month and its 15m bar is tradable.
- **Code:** the detectors and the exits are those of `src/price_action.py` at commit `b0d4ad0`,
  written before this entry. Its parameters do not change. If the text below and that code
  disagree, the code is the rule. H14 is the setup `pullback`.
- **Structure:** swings are the 2-ATR swings of each timeframe (`zigzag`, k = 2), used only once
  confirmed. The structure is up when the last two confirmed highs and the last two confirmed lows
  rise and the close is not below the last low; down in the mirrored case; without trend otherwise;
  undefined until two swings of each kind exist.
- **Volume node:** the middle of the fullest of the 24 equal price rows between the lowest low and
  the highest high of a stretch of 15m bars, each bar's volume being spread evenly over its range.
- **Entry:** a market order at the first traded 1m open at or after the close of the 15m signal bar.
- **Stop and targets** are fractions of the signal bar's close, applied to the entry price. R is the
  distance to the initial stop. Signals with a stop closer than 0.8 % are skipped.
- **Shorts** are longs on mirrored prices. Longs are described.
- **Size:** a fixed risk of 0.5 % of a constant capital per trade, with at most 3 times the capital
  open at once (`backtest.size`).
- **Costs:** taker fees on both sides, slippage and funding (PROTOCOL §6).
- **Daily returns:** each trade is booked on its exit day. Days without exits count as zero, from 1
  February 2020 to 31 March 2026. A trade whose time limit falls beyond the research period is dropped.

**Rule:**

- **Direction:** 4h structure up and 1d structure not down, both defined.
- **Zone:** the impulse runs from the last confirmed 4h low to the highest high since, and measures
  at least 3 ATR(14, 4h). Its zone starts at its volume node or its midpoint, whichever is lower.
- **Signal:** the price has reached the zone without touching the impulse's low, and a 15m bar closes
  above the last confirmed 15m swing high, which must have formed after the impulse's top. Only
  the first such close of each pullback is considered. A new high restarts the impulse; touching
  its low, or the confirmation of another 4h low, ends it.
- **Initial stop:** the pullback's low minus 0.25 ATR(14, 1h).
- **Targets:** half of the position at the impulse's high, which must be at least 1 R away. The other
  half has no target.
- **Moving stop (X6):** behind the last 1h swing low confirmed since the entry, for the whole position.
- **Time limit:** 5 days.

**The random baseline:** for each signal, 100 entries evenly spaced over all 15m closes with the same
symbol, direction and background (the rule's line on direction), in any month in which the symbol is
in the universe. They keep the signal's stop and objective in ATR(14, 1h) and its management, and
closes at which that stop would be nearer than 0.8 % are left out. With r the net return of a
trade divided by its stop distance, the excess of a signal is its r minus the mean r of its 100
entries, which is taken as fixed.

**Criterion:** a single strategy, so no FDR. H14 is confirmed if all of the following hold.

1. The Deflated Sharpe Ratio of the net daily returns, as defined in H6.b with N = 4, exceeds 0.95:
   z above 1.645 + 1.05.
2. The calendar-month block bootstrap of the mean net daily return gives a one-sided p-value below
   0.05 (2,000 resamples, seed 0).
3. The same bootstrap of the mean excess per signal, by the month of the signal, gives a one-sided
   p-value below 0.05.
4. At least 100 trades, and a maximum drawdown no larger than twice the annualised volatility of the
   net daily returns.
5. Stability: a positive net mean daily return in at least 2/3 of the complete years (2021-2025), and a
   positive mean excess in at least 2/3 of the symbols with 20 simulated signals or more. There are
   12 such symbols, so at least 8.

**Validation before the test:** 2,000 random books.

- **Pool:** the dates of all the signals are moved by a common offset, wrapping around the period, for
  50 offsets evenly spaced over it. At each new date the symbol is drawn among the members whose
  background fits the signal's direction at that 15m close, or at the next one with any. The stop,
  objective and management follow the signal as in the baseline. The least
  stop is 0.8 % too, and no symbol and bar are used twice in one offset. This keeps the number of
  signals, their directions and the way they cluster in time.
- **Books:** each takes, for every month of the period, a month and an offset of the pool at random.
- **No advantage by construction:** the mean net r of the pool is subtracted from every trade, and the
  mean excess from every excess. A trade's excess is measured against the mean of the baseline
  entries with its symbol and direction, or with its direction if that symbol has none.
- **Seeds:** 141 for the symbols, 142 for the books and 14,100,000 plus the book's index for the
  bootstraps.

All of the following must hold:

- before the subtraction, the gross mean r of the pool lies within two standard errors of zero, with
  errors clustered by month;
- p = 1 − Φ(z), before any deflation, is below 0.05 in at most 6 % of the books;
- the same holds for each of the p-values of criteria 2 and 3.

If the validation fails, H14 does not run and the failure is reported.

**Measured before the test,** with no return of any signal computed:

- **Signals:** 869, of which 4 are dropped at the end of the period; 49 % are longs, in 79 symbols; 134
  to 161 a year in 2021-2025.
- **Costs:** the median stop is 3.2 % away. Fees and slippage take 4.4 % of the risk on average.
- **Rehearsal of the validation,** with other seeds: gross mean r +0.029 (standard error 0.032).
  The three tests reject 6.0 %, 2.6 % and 2.8 % of 2,000 books. With 10,000 books the first rejects
  5.8 %, so the validation can fail by chance.
- **Power:** the probability of meeting all the criteria, for a constant advantage per trade after
  costs. A rejection would exclude a large advantage, not a small one.

| Net gain per trade, in R | 0 | 0.05 | 0.10 | 0.15 | 0.20 | 0.25 | 0.30 |
|---|---|---|---|---|---|---|---|
| Sharpe ratio | −0.1 | 0.2 | 0.6 | 0.9 | 1.2 | 1.5 | 1.8 |
| Passes everything | 0 % | 2 % | 13 % | 36 % | 68 % | 90 % | 97 % |

**What was seen before this entry:**

- H1 and H2b saw intraday continuation in this same history (RESULTS.md), so the sample is not fresh for
  ideas about price action.
- A first baseline drew random entries in the same month as each signal. It was biased: in the
  five days before a `trap` signal (H16) those entries lost 0.50 R gross, because the sweep that
  makes the signal was still to come. The baseline above replaces it. Against the first one, the
  change makes criterion 3 harder for H16 and easier for H14 and H15, by about 0.11, 0.03 and 0.07 R
  per trade.
- The diagnosis of that bias also shows random entries made between four hours and five days after a
  signal, in its direction and with its management. Their gross means were −0.05 (H14), −0.04
  (H15) and −0.09 R (H16), each with a standard error of 0.03 to 0.05. This is close to looking at what
  follows a signal. No detector, exit or parameter changed after it.

**Reported as well,** deciding nothing and opening no variant:

- **The other exits of the menu,** on the same signals and on their random baselines, with R as
  above and H14's time limit: X4, the initial stop and the time limit only; and the six policies of
  `backtest.exit_policies` (X5 at 1 R; X2 at 3 ATR(1h); X6; X7 at 1 R with a target of 2 R; X8, half
  at 1 R and half at 2 R; and X2 + X7 + X8). X1 is X5 here, and X3 is not programmed.
- **Without the higher-timeframe filter:** the same detector without its conditions on the 4h and 1d
  structure, also where that structure is undefined, against a baseline without them. Zones and
  levels still come from 4h bars.
- **The three standard descriptions of H6.b:** three best months; stability over time; and tradable
  coins only, the signals from 2023-05-20 on symbols then listed on Hyperliquid.
- The result by direction, the share of winners, the exits by reason, and the split into gross return,
  fees, slippage and funding; Sortino, Calmar, average exposure and the correlation with Bitcoin's
  daily returns; buy-and-hold Bitcoin at the same volatility (PROTOCOL §5).
- The largest contributions by symbol, with Bitcoin and Ether named, the net mean without each symbol in
  turn, and the correlation of daily returns with the other strategies of the batch that ran.

**Hold-out:** if H14 is confirmed, the strategy runs once on the hold-out, where its net mean must be
positive. Six months make this a check of sign, not of significance.

**Causality:** every timeframe is joined as of its last closed bar, swings count from their confirmation,
the stop moves on closed bars only, and the universe is point in time. The future-invariance test cuts
the data at every signal of its test series.

---

## H15: Breakout and retest of a level

**Status:** rejected before the hold-out (24 December 2026; [RESULTS.md](RESULTS.md)).

**Family C. Strategy trial number 5,** of the batch of H14.

**Rationale:** once a resistance is broken, those who sold there may close their positions when the
price returns to it, and late buyers get a second chance. The broken ceiling would then act as a
floor, and a rejection candle shows it.

**Evidence for,** by analogy only: Osler (2000), as in H14. That paper studies levels that hold, not
levels that have been broken.

**Evidence against:** the trend filter resembles the momentum rejected in H4, and H2 found nothing
special in touches of Fibonacci levels.

**Null hypotheses, metric, common setting, baseline, seen before and causality:** those of H14.
H15 is the setup `retest` of the same code and commit.

**Rule,** for longs:

- **Direction:** 1d structure up.
- **Level:** the last confirmed 4h swing high. It is broken by the first 4h close above it while it is
  still the last one.
- **Signal:** the price first moves at least 1 ATR(14, 1h) beyond the level. Then, within 72 hours of
  the breakout and before any 4h close at or below the level, a 15m bar rejects it. That bar's low is at
  most 0.25 ATR(14, 1h) above the level, its close is above the level and in the upper third of
  its range, its lower wick is at least half of its range, and its range is at least 1 ATR(14, 15m).
  Each level gives at most one signal. If one bar rejects two levels, the closer stop is kept.
- **Initial stop:** the lower of the level and the bar's low, minus 1 ATR(14, 1h).
- **Targets:** half of the position at 1 R and half at 3 R.
- **Moving stop (X7):** at the entry price once the trade has reached 1 R.
- **Time limit:** 3 days.

**Criterion:** that of H14, with N = 5: z above 1.645 + 1.19 in criterion 1. Only 5 symbols have 20
signals or more, so at least 4 must have a positive mean excess. This is a weak check on assets.

**Validation before the test:** that of H14, on the signals of H15. Seeds: 151 for the symbols, 152
for the books and 15,100,000 plus the book's index for the bootstraps. If it fails, H15 does not
run and the failure is reported.

**Measured before the test,** with no return of any signal computed:

- **Signals:** 310, 61 % of them longs, in 53 symbols; 40 to 68 a year in 2021-2025.
- **Costs:** the median stop is 2.9 % away. Fees and slippage take 4.7 % of the risk on average.
- **Rehearsal of the validation,** with other seeds: gross mean r −0.017 (standard error 0.026).
  The three tests reject 5.4 %, 5.2 % and 4.8 % of 2,000 books, and the first 4.9 % of 10,000.
- **Power,** as in H14. It is the lowest of the batch, because signals are few.

| Net gain per trade, in R | 0 | 0.05 | 0.10 | 0.15 | 0.20 | 0.25 | 0.30 |
|---|---|---|---|---|---|---|---|
| Sharpe ratio | 0.0 | 0.3 | 0.6 | 0.8 | 1.1 | 1.4 | 1.6 |
| Passes everything | 0 % | 2 % | 8 % | 22 % | 45 % | 70 % | 88 % |

**Reported as well,** deciding nothing and opening no variant: everything H14 lists, with H15's time
limit. Without the filter on the 1d structure, a level may give its only signal earlier, so those
signals do not simply include the registered ones.

**Hold-out:** as in H14, once, if H15 is confirmed.

---

## H16: Failed sweep of a range

**Status:** rejected before the hold-out (24 December 2026; [RESULTS.md](RESULTS.md)).

**Family C. Strategy trial number 6,** of the batch of H14.

**Rationale:** stop orders gather beyond the edges of a range. A move that triggers them and finds no
one to continue it leaves the price outside for a short time. Its return inside would mark a failed
breakout, with the most traded price of the range as the natural destination.

**Evidence against:**

- Osler (2002) finds that currency trends are unusually rapid when rates reach levels where stop-loss
  orders are known to cluster, and that the response lasts for hours. Triggered stops would thus
  tend to extend a move, not to reverse it.
- H1 and H2b saw intraday continuation in this same history, which also points the other way.

This is the setup with the most evidence against it, so it goes last and pays the highest bar.

**Null hypotheses, metric, common setting, baseline, seen before and causality:** those of H14.
H16 is the setup `trap` of the same code and commit.

**Rule,** for longs:

- **Direction:** 4h structure without trend, and 1d structure not down, both defined.
- **Range:** between the last confirmed 4h swing low, which is its edge, and the last confirmed 4h
  swing high.
- **Sweep:** it starts at the first 15m low below the edge since that swing was confirmed.
- **Signal:** the first 15m close back above the edge, at most 16 bars (4 hours) after the sweep starts,
  if the lowest low of the sweep is no more than 1 ATR(14, 4h) below the edge. Each edge gives at
  most one signal, and none once another 4h low is confirmed.
- **Initial stop:** the lowest low of the sweep minus 0.25 ATR(14, 1h).
- **Target:** the whole position at the volume node of the range, computed from its first swing to
  the bar before the sweep. It must be at least 1.5 R away.
- **Moving stop:** none.
- **Time limit:** 2 days.

**Criterion:** that of H14, with N = 6: z above 1.645 + 1.30 in criterion 1. There are 11 symbols
with 20 signals or more, so at least 8 must have a positive mean excess.

**Validation before the test:** that of H14, on the signals of H16. Seeds: 161 for the symbols, 162
for the books and 16,100,000 plus the book's index for the bootstraps. If it fails, H16 does not
run and the failure is reported.

**Measured before the test,** with no return of any signal computed:

- **Signals:** 628, 54 % of them longs, in 78 symbols; 85 to 119 a year in 2021-2025.
- **Costs:** the median stop is 1.6 % away. Fees and slippage take 8.5 % of the risk on average, the
  most of the batch.
- **Rehearsal of the validation,** with other seeds: gross mean r −0.010 (standard error 0.016).
  The three tests reject 6.2 %, 4.8 % and 5.3 % of 2,000 books. The first is above the limit; with
  10,000 books it rejects 4.9 %, so the excess was chance.
- **Power,** as in H14.

| Net gain per trade, in R | 0 | 0.05 | 0.10 | 0.15 | 0.20 | 0.25 | 0.30 |
|---|---|---|---|---|---|---|---|
| Sharpe ratio | 0.0 | 0.3 | 0.5 | 0.8 | 1.1 | 1.3 | 1.6 |
| Passes everything | 0 % | 1 % | 7 % | 20 % | 46 % | 72 % | 90 % |

**Reported as well,** deciding nothing and opening no variant: everything H14 lists, with H16's time
limit.

**Hold-out:** as in H14, once, if H16 is confirmed.

---

## H17: Map of reactions at support and resistance levels

**Status:** run once; no type of level passes the three questions (25 December 2026;
[RESULTS.md](RESULTS.md)).

**Family C** (FOUNDATIONS D-15). An exploratory map under PROTOCOL §10, not a strategy: it adds nothing
to the count of strategy trials. Its number of cells, 20, is reported next to any strategy built on it.

**Question:** after touching a level of each type, does price move differently from how it moves after
touching a control level?

**Null hypothesis,** in each cell: the mean reaction is zero.

**Evidence for:** Osler (2000) finds that currency trends were interrupted at published levels 60.8 %
of the time, against 56.2 % at arbitrary ones. Osler (2002) finds faster moves once stop orders are
reached, which points to breaks and not to bounces. **Evidence against:** H2, H15 and H16 found no
useful reaction at levels in this crypto history. An advantage like Osler's in an even bet of 1 ATR(1h)
would be worth about 0.09 ATR, less than a round trip costs in any cell. The prior expectation is
that few cells, or none, will pay for their costs.

**Code:** `src/levels.py` and `src/level_map.py` at commit `92c6862`. If the text below and that code
disagree, the code is the rule.

**Markets and periods:**

- **Crypto:** the point-in-time top 10, from its first bars with a defined regime to the start of the
  hold-out. The hold-out stays closed.
- **Currencies:** the seven pairs of DATA §8, from 2003 (NZDUSD, 2006) to **31 December 2014**.
- **Left unread for the strategies:** the currencies from 2015 to February 2023, and the five indices and
  two metals in their whole history. The hold-out of the fourteen, from August 2023, stays sealed.
  The split is by date and not by pair, because pairs that share the dollar move together.

**Timeframe:** touches are read on 1h bars. The timeframe of the level belongs to its type, so it is
not another axis of the grid.

**Level types,** one fixed rule each:

| Type | Rule | Why it is there |
|---|---|---|
| `day`, `week` | High and low of the previous day and of the previous week | No parameters, seen by everyone, with stops behind |
| `round` | Multiples of 1 or 5 times a power of ten, at least half a daily ATR apart | Client orders are known to gather there |
| `swing` | Confirmed daily swings of 2 ATR, for 60 days | The classic support and resistance |
| `base` | Ceiling of a stretch of 5 days or more, at most 2.5 daily ATR high, that price left upwards; the floor if it left downwards; for 60 days | Orders left behind where price rested |
| `range20` | Highest high and lowest low of 20 days | The breakout with the best evidence |
| `ma200` | 200-day simple average | The most followed average |
| `band` | Daily Bollinger bands (20, 2) | A fixed rule of volatility |
| `channel` | Both sides of a 1h channel through four swings, with widths within 25 % | The only diagonal with a fixed rule |

**Touch:** the first contact in 24 bars, from at least 1 ATR(1h) away at the start of the approach. All
touches count, not only the first of each level.

**Controls:** up to 10 per touch, displaced levels first touched at another time. They share the symbol,
the R0 cell and the time of day (within 2 hours), lie within a year, and repeat the distance (within
15 %), the length and the slope of the approach. None is within a day of the touch or within 0.5 ATR(1h) of
a real level of the same type. If more than 10 fit, those with the closest previous 20-day
move are kept. Touches without controls, about 14 % in crypto and 6 % elsewhere, are left out:
they are the most violent approaches, and the map says nothing about them.

**Metric:** the *reaction*. From the open of the bar after the touch to the open 4 or 24 bars later, the
return is divided by the ATR(14, 1h) known before the touch. It is signed so that **a bounce is
positive and a break is negative**. The mean return of the controls, signed the same way, is subtracted, and
then the bias below.

- **4 bars:** most of the evidence on orders at levels lasts minutes or hours.
- **24 bars:** costs weigh less on a longer move, and Osler saw effects that last for days.

The bar of the touch is not counted, because nobody could have traded it at that price.

**Bias of the comparison.** Controls within a day of a touch are left out. That removes the price run
of the touch itself from its controls and not from those of others, so even random levels show a small
negative reaction, between 0.00 and −0.06 ATR in the rehearsal. In a check on five pairs it
disappeared when those controls were kept. The mean reaction of each cell over the random maps of the
registered validation is subtracted from every touch of that cell.

**The grid.** Of the 54 cells of nine types, three groups of markets and two horizons, 34 were removed
before registration, looking only at counts, costs and the spread of random levels. **Rule:** a cell stays
if it would detect, at least 80 % of the time and at the strictest threshold of the correction
(0.05 / 20), an effect of twice the cost of a round trip.

- **Crypto, 4 bars:** `day`, `round`, `swing`, `range20`, `channel`.
- **Currencies, 4 bars:** the nine types.
- **Currencies, 24 bars:** `day`, `week`, `round`, `swing`, `range20`, `channel`.
- **Indices and metals:** none, by decision and not by the rule. Before 2015 they have only four years and
  their costs are the highest, near 0.3 ATR, so they are worth more kept whole for the strategies.

**Test:** two-sided. The mean reaction is bootstrapped by calendar month, all assets together (10,000
resamples, seed 0). Benjamini-Hochberg controls the false discovery rate at 0.05 over the 20 cells at once.

**Three separate answers per cell:**

1. **It differs:** it is a discovery after the correction.
2. **It is stable.** The effect has the same sign in at least 2/3 of the complete years (2021-2025 in crypto,
   2004-2014 in currencies) and in at least 2/3 of the assets with 20 touches or more. It also
   keeps its sign and at least half of its size among the touches whose previous 20-day move is within
   0.25 of the mean of their controls. That move is in units of what a random walk would cover. The last
   check is there because `range20` arrives with more momentum than its controls.
3. **It exceeds costs:** in the direction of the effect, both the reaction and the return of the touches
   themselves, without subtracting anything, are larger than a round trip. A strategy earns the
   second, not the first.

Only a cell with all three can feed a strategy. The third uses point estimates, and the best cells of a map
are flattered by the choice: the confirmation comes from the data left unread.

**Costs,** the smallest effect that would pay: two taker fees and twice the median slippage of the symbol in
crypto, and `markets.round_trip` in currencies, each over the ATR(1h) of the touch. They are lower bounds: they
leave out funding and overnight financing, slippage in fast minutes, and the wider spreads of currencies
before 2013.

**Validation before the test:** 200 maps of random levels, with the same code. In each map every touch becomes
one of its own controls, all of them equally likely, and the rest act as its controls. The touches of
one month move together in all the assets, so that they stay clustered. Half of the maps give the bias that
corrects the other half. Seed 170 for the maps, and the index of the map for the bootstraps. It passes if:

- p is below 0.05 in at most 6 % of all the cells and maps, and in at most 12 % of the maps in any one cell;
- at most 6 % of the maps have any discovery after the correction.

If it fails, the map does not run and the failure is reported.

**Measured before the test,** with no return after a real level computed:

- **Rehearsal of the validation,** with seed 9: p below 0.05 in 3.2 % of cells and maps, and in 6.5 % in the
  worst cell; 3 % of the maps have a discovery. The test is somewhat strict. Part of that is because every
  random map reuses the same history, so this is not proof against a peculiarity of that history.
- **An error found on the way:** the first versions placed each random level at the control closest to a
  random date, or at the first one after it. They rejected 10 to 11 % at 5 %, because the first and the last
  control of a run are not like the average one: the last is the last precisely when price turns
  after it. All controls are now equally likely.
- **Power,** with the spread of the rehearsal and the strictest threshold. SE is the standard error of the mean;
  costs, bias and SE are in ATR(1h).

| Market | Type | Bars | Touches | Cost | SE | Bias | Power at 0.09 | At the cost | At twice the cost | Detectable at 80 % |
|---|---|---|---|---|---|---|---|---|---|---|
| Crypto | `day` | 4 | 9,156 | 0.10 | 0.025 | −0.019 | 73 % | 89 % | 100 % | 0.10 |
| Crypto | `round` | 4 | 6,179 | 0.10 | 0.041 | −0.026 | 21 % | 32 % | 98 % | 0.16 |
| Crypto | `swing` | 4 | 2,475 | 0.10 | 0.044 | −0.034 | 17 % | 24 % | 95 % | 0.17 |
| Crypto | `range20` | 4 | 1,962 | 0.10 | 0.049 | −0.025 | 12 % | 18 % | 89 % | 0.19 |
| Crypto | `channel` | 4 | 4,966 | 0.10 | 0.028 | −0.019 | 57 % | 73 % | 100 % | 0.11 |
| Currencies | `day` | 4 | 11,147 | 0.18 | 0.021 | −0.008 | 88 % | 100 % | 100 % | 0.08 |
| Currencies | `week` | 4 | 4,089 | 0.18 | 0.032 | −0.022 | 40 % | 99 % | 100 % | 0.13 |
| Currencies | `round` | 4 | 10,921 | 0.18 | 0.024 | −0.024 | 75 % | 100 % | 100 % | 0.09 |
| Currencies | `swing` | 4 | 3,885 | 0.18 | 0.034 | −0.023 | 35 % | 99 % | 100 % | 0.13 |
| Currencies | `base` | 4 | 2,094 | 0.17 | 0.050 | −0.027 | 11 % | 66 % | 100 % | 0.19 |
| Currencies | `range20` | 4 | 3,506 | 0.18 | 0.038 | −0.019 | 26 % | 97 % | 100 % | 0.15 |
| Currencies | `ma200` | 4 | 523 | 0.19 | 0.084 | −0.023 | 3 % | 21 % | 92 % | 0.32 |
| Currencies | `band` | 4 | 2,169 | 0.18 | 0.047 | −0.016 | 14 % | 79 % | 100 % | 0.18 |
| Currencies | `channel` | 4 | 5,713 | 0.18 | 0.026 | −0.014 | 66 % | 100 % | 100 % | 0.10 |
| Currencies | `day` | 24 | 11,144 | 0.18 | 0.050 | −0.003 | 11 % | 74 % | 100 % | 0.19 |
| Currencies | `week` | 24 | 4,088 | 0.18 | 0.078 | −0.024 | 3 % | 23 % | 94 % | 0.30 |
| Currencies | `round` | 24 | 10,919 | 0.18 | 0.065 | −0.044 | 5 % | 39 % | 99 % | 0.25 |
| Currencies | `swing` | 24 | 3,884 | 0.18 | 0.088 | −0.058 | 2 % | 16 % | 84 % | 0.34 |
| Currencies | `range20` | 24 | 3,506 | 0.18 | 0.092 | −0.023 | 2 % | 15 % | 83 % | 0.36 |
| Currencies | `channel` | 24 | 5,711 | 0.18 | 0.059 | −0.016 | 7 % | 50 % | 100 % | 0.23 |

A cell without a discovery therefore excludes a reaction worth twice its costs, not a small one. An
effect of the size of Osler's would go unseen in most cells, and could not be traded in any.

**Limits known in advance:**

- The types overlap: half of the touches of `range20` are also touches of `day`. Two discoveries may be one.
- Random levels cannot show a difference between real levels and their controls that the matching misses.
- Crypto from 2020 to 2023 shares its dates with the currencies left for the strategies.

**Reported as well,** deciding nothing and opening no variant:

- the share of bounces: the first hourly close at least 1 ATR(1h) away from the level, on either side,
  from the bar of the touch to 24 bars later, for the touches and for their controls;
- supports and resistances apart, the first touch of each level, and every year and asset;
- the touches of a `base` in both markets and horizons, narrowed step by step: the first touch; back at the edge
  that was broken; after a retracement of 1/3 to 2/3; and slower than the impulse. In crypto this type has no
  power (806 touches), and the full version is rarer still, so it gets an interval and no p-value. The bias is not subtracted from these figures.

**Hold-out:** a map opens none.

**Causality:** levels are known before the bar of the touch opens and are covered by the
future-invariance tests of `src/levels.py`. A control may be later than its touch, as in any matched
baseline, but is defined with nothing later than its own bar.

---

## H18: Liquidations, resting depth and crowded accounts anticipate price

**Status:** run once; one signal of four, crowded accounts, passes the three questions, with a thin margin over
costs (25 December 2026; [RESULTS.md](RESULTS.md)). It is not a confirmed strategy.

**Family D** (FOUNDATIONS D-16). An exploratory map under PROTOCOL §10, not a strategy: it adds nothing to
the count of strategy trials. Its number of cells, 4, is reported next to any strategy built on it.

**Question:** when positioning or the order book is unusual, does price then move differently from how it
moves after the same price action without it?

**Null hypothesis,** in each cell: the mean difference is zero.

**Evidence for:** forced sales carry no information, so price may overshoot and come back.
Miralles-Quirós (2022) reports rebounds of Bitcoin after sharp falls, larger 6 to 24 hours later. Kim and
Hansen (2026) find that order imbalance predicts perpetuals for 4 to 12 hours, by a few basis points.
**Evidence against:** Caporale and Plastun find that price continues after abnormal days. The published
effects of order flow are below 2 bps per trade, against a round trip of about 14 bps here. No study was
found on depth within 5 % of price, or on account ratios, at these horizons. The prior expectation is
that few cells, or none, pay for their costs.

**Code:** `src/positioning.py` at commit `6803182`. If the text below and that code disagree, the code is the
rule.

**Market and period:** the point-in-time top 10 of crypto. Open interest and account ratios from
December 2021 (Bitcoin, September 2020), depth from January 2023, plus the warm-up of each signal, all of them
to **31 March 2025**.

- **Left unread for the strategies:** 1 April 2025 to 31 March 2026. No return in this test ends after
  1 April 2025. That year is not unseen: earlier hypotheses, H17 included, used its prices.
- **The hold-out** stays closed. A map opens none.

**Signals,** read at the close of each 1h bar. Deviations are those of the coin's own previous 720 hours,
of which 600 must have data. The direction is the one predicted; the opposite result counts as much.

| Signal | On when | Predicted | Compared with |
|---|---|---|---|
| `flush_long` | The hour falls 2 deviations or more **and** open interest drops 1 % or more | Up | Falls of 2 deviations or more without that drop |
| `flush_short` | The hour rises 2 deviations or more **and** open interest drops 1 % or more | Down | Rises of 2 deviations or more without that drop |
| `depth` | First hour in which the bid share of the volume within 5 % of price is 2 deviations from its mean | Towards the side with more orders | Hours within 2 deviations |
| `crowd` | First hour in which the log ratio of long to short accounts is 2 deviations from its mean | Against the majority | Hours within 2 deviations |

In the coin-margined contracts, whose liquidations are published, hours like `flush_long` were 1 %
of the hours and held 10 to 26 % of the liquidated volume. They are a proxy, not observed
liquidations. Open interest is taken 5 minutes late, and snapshots of broken books are dropped (DATA §9).

**Metric:** the return from the first open after the signal to the first open **4 hours** later, in ATR(14, 1h),
signed by the predicted direction. Two means are subtracted:

1. that of the same symbol and R0 cell (PROTOCOL §5), over the hours of the population;
2. what is left, on average, in the control hours with the same previous move: 12 bins of the last hour
   and 5 of the last day, in deviations. Events whose bin has fewer than 20 controls are left out.

The result is what the new data add to what price already said.

**Why 4 hours.** At 15 minutes and 1 hour, costs are several times the published effects. At
24 hours the test could only see effects of 0.33 to 0.47 ATR, four to five times the cost, and the year
left to confirm them would see even less. Of the 8 cells of two horizons, only those with a power of at
least two thirds for an effect of twice the cost of a round trip, at the strictest threshold of the
correction (0.05 / 4), were kept, looking only at counts, costs and the spread of displaced signals. These are
the four at 4 hours. The four at 24 hours are reported with their interval and enter no decision.

**Test:** two-sided. The p-value is **the larger of two:**

- a bootstrap of calendar months, all assets together, events and controls at once (10,000 resamples, seed 0);
- the share of 1,000 copies of the signal displaced in time with an effect at least as large. The labels of all the
  hours are rotated together, at least 5 % of the sample away, so that they keep their clustering. Those of
  a liquidation move only among moves of the same side.

Benjamini-Hochberg controls the false discovery rate at 0.05 over the 4 cells.

**Three separate answers per cell:**

1. **It differs:** it is a discovery after the correction.
2. **It is stable:** the effect has the same sign in at least 2/3 of the complete years (2022-2024; for `depth`,
   2023 from its first signals and 2024, so both) and of the assets with 20 events or more.
3. **It exceeds costs:** the effect is larger than a round trip, and trading its direction earns something on average
   after every cost: taker fees, slippage at the minutes of both fills, and funding.

Only a cell with all three can feed a strategy, which is then tested on the year left unread.

**Validation before the test:** the same test on 200 of the displaced copies of each signal, seed 180. It passes if
p is below 0.05 in at most 6 % of all the cells and copies and in at most 12 % in any one cell, and if at most
6 % of the copies have a discovery. If it fails, the map does not run and the failure is reported.

**Measured before the test,** with no effect of a signal in its real place computed:

- **Rehearsal,** seed 9: p below 0.05 in 4.3 % of cells and copies, 5 % in the worst cell; 2 % of the copies have a
  discovery.
- **An error found on the way:** the bootstrap of months alone rejected 7.0 % of the displaced signals at 4
  hours, 8.5 % in the worst cell and up to 14 % at 24. There are only 27 to 55 months, and few of them hold most of the
  events. That is why the second p-value was added.
- **Power.** "Detectable" is the effect seen 80 % of the time at the strictest threshold. SD is the spread over the
  displaced copies. Costs, SD and effects are in ATR(1h), whose median is 146 to 189 bps.

| Signal | Hours | Events | Days | Assets | Controls | Cost | SD | Detectable |
|---|---|---|---|---|---|---|---|---|
| `flush_long` | 4 | 2,327 | 707 | 56 | 3,728 | 0.083 | 0.051 | 0.17 |
| `flush_short` | 4 | 1,442 | 559 | 55 | 4,608 | 0.082 | 0.052 | 0.19 |
| `depth` | 4 | 3,807 | 724 | 43 | 146,972 | 0.102 | 0.030 | 0.10 |
| `crowd` | 4 | 2,083 | 799 | 53 | 232,213 | 0.089 | 0.040 | 0.13 |
| `flush_long` | 24 | 2,326 | 707 | 56 | 3,725 | 0.083 | 0.141 | 0.47 |
| `flush_short` | 24 | 1,442 | 559 | 55 | 4,607 | 0.081 | 0.122 | 0.41 |
| `depth` | 24 | 3,807 | 724 | 43 | 146,972 | 0.101 | 0.098 | 0.33 |
| `crowd` | 24 | 2,078 | 799 | 53 | 232,207 | 0.089 | 0.141 | 0.47 |

The power for an effect of twice the cost is 78 % in `flush_long`, 68 % in `flush_short`, above 97 % in the
other two, and well below half in all the cells at 24 hours. A cell without a discovery therefore makes an effect of
twice its costs unlikely, but not a small one.

**Limits known in advance:**

- The archive does not say when each reading was published. The 5 minutes of delay are an assumption.
- Displaced copies reuse the same history: they are not proof against a peculiarity of this period.
- The mean of a symbol and R0 cell covers its whole period, before and after each event, as in every matched
  baseline of the project.
- The sample of liquidations excludes October 2025, the largest cascade, which is in the year left unread.

**Reported as well,** deciding nothing and opening no variant: each side of `depth` and `crowd`, every year and
asset, the effect without matching the previous move, and Bitcoin, Ethereum and the rest apart.

---

## H19: The same coin on two venues, for the difference in funding

**Status:** rejected in its confirmation year, after meeting every criterion in research; the hold-out was not
opened (25 December 2026; [RESULTS.md](RESULTS.md)).

**Family D** (FOUNDATIONS §4). **Strategy trial number 7.** It does not reopen H6: that one held some coins
against others and carried their relative price risk; this one holds the same coin on both sides.

**Rationale:** each perpetual venue sets its own funding from its own imbalance of leveraged traders. Whoever
buys the coin where funding is lower and sells it where it is higher collects the difference and carries
almost no price risk. The one who pays is the trader who takes leverage on the more crowded venue.

**Evidence against:** a 2026 study of funding arbitrage across venues (Mathematics 14(2), 346; abstract only)
reports that about 40 % of the best opportunities are profitable after costs. The position also locks capital on two
venues, so it has to beat a Treasury bill and not zero.

**What is already known of this sample.** The average level of funding in it is known: H6.b, H8 and H18 used
Binance's rates, and Hyperliquid's have been charged as a cost since phase 2. That Hyperliquid's have often
been the higher ones is therefore no surprise here. No run has measured the return of this rule or the
average difference that it would collect. October 2025, with a market-wide cascade of liquidations, is in the
confirmation year, and its existence is known.

**Null hypothesis:** the mean daily return, net of all costs and in excess of the Treasury bill, is zero or
negative.

**Metric:** the annualised Sharpe ratio of those daily returns (PROTOCOL §8).

**Periods:**

- research, from 2023-05-27, when seven days of both fundings exist, to 2025-03-31;
- confirmation, from 2025-04-01 to 2026-03-31, only if research meets every criterion;
- the hold-out, only if the confirmation does too.

**Universe:** the point-in-time top 10 of the month, among the coins mapped to Hyperliquid with both prices.

**Rule.** One decision a day, at 08:00 UTC:

- **Signal D:** the sum of Hyperliquid's hourly rates minus the sum of Binance's, over the settlements of the
  previous 7 days, without the one at 08:00 itself.
- **Open** when 4 × |D|, what four weeks at the current pace would pay, exceeds the round trip: both taker
  fees twice, plus four times the slippage of the hour that has just closed. If D > 0, long on Binance and
  short on Hyperliquid; if D < 0, the opposite.
- **Close** when D reaches zero or changes sign, when the coin leaves the universe, or at the last decision at
  which both venues trade it, since delistings are announced. If D has changed sign by enough, the opposite position opens at once.
- **Size:** 1/10 of the capital per coin on each venue, the same number of coins on both, reset on the 1st of
  each month. No position is opened, closed or resized without both prices at that minute.

The window is that of H6. The four weeks, the sizes and the thresholds were set without looking at any
return. A 28-day window was compared on costs and margin only, and dropped because it left less margin (0.08
against the 0.10 required below). Nothing else was tried.

**Capital and margin:** the capital is what is locked on both venues, half on each, so ten open coins mean
twice each venue's collateral. All of it is charged the bill every day, also when it is idle. Collateral is
evened out between the venues once a day. If at any hour a venue's equity falls below 10 % of its notional,
with every coin at its worst price of the hour at once, the strategy counts as liquidated and fails.

**Costs:**

- **Fees:** 0.050 % on Binance and 0.045 % on Hyperliquid, both base taker rates, on every trade.
- **Slippage:** Hyperliquid's, at the minute of the fill (PROTOCOL §6), on both venues. There is no order-book
  history for Binance below 1 % of depth. Its books are deeper, so this should overstate its cost.
- **Price gap:** both legs are marked at the same instant, the last minute of the hour. The USDC/USDT rate is
  inside the gap.
- **Funding:** each venue's rates at their own settlements, on the notional at that moment. Hyperliquid's is
  the last estimate of each hour. An hour missing from its archive takes the last known rate.
- **Collateral:** 0.02 % of what is moved between venues each day, an assumption.
- **Bill:** the 3-month Treasury bill (FRED `DTB3`), the last value dated before the day.

**Criterion in research:** a single strategy, so no FDR. All of the following must hold.

1. The Deflated Sharpe Ratio of H6.b with N = 7, whose standard error is widened by the 28-day variance
   ratio, exceeds 0.95.
2. The calendar-month block bootstrap of the mean gives a one-sided p-value below 0.05 (2,000 resamples, seed
   0).
3. At least 100 positions, a maximum drawdown of at most 5 % of the capital, and the margin rule above.
4. Stability: a positive mean in at least 2/3 of the seven complete quarters; with each coin removed in turn;
   and in ranks 1-5 and 6-10 apart, each with 1/5 of the capital per coin.

**Criterion in the confirmation year:** the same, with three changes. Criterion 1 is not deflated (N = 1),
because the rule arrives chosen; at least 50 positions; and no rule on quarters or on halves, which are
reported.

**Hold-out:** if both periods pass, the rule runs once on it. Its mean must be positive and the margin rule
must hold.

**Validation before the test:** 2,000 books with the strategy's own dates and sizes and with sides drawn at
random for each coin and calendar month, the block of the bootstrap. Both must hold:

- the gross mean, averaged over the books, lies within two standard errors of zero;
- criteria 1 and 2, on gross returns and before any deflation, accept together at most 6 % of them.

Two harsher draws are reported and decide nothing: one side per position for its whole life, and one side per
month shared by every coin. A long position with a random side collects or pays the level of funding for months,
so its book has a real mean and not only noise.

If the validation fails, H19 does not run and the failure is reported.

**Measured before the test,** without reading the gain of the real sides:

- **The data.** Hyperliquid's archive loses the last hours of some 120 days, nearly all from July to December
  2024. At midnight, stale prices made the gap look four times as noisy. Until noon UTC it is complete, hence
  the decision at 08:00. The daily change of the gap has a standard deviation of 5.5 bps in the median coin.
- **The book.** 241 positions in 39 coins, 8.6 open on average, with a median life of 13 days. The lowest
  margin of the period is 0.13.
- **Costs.** 4.0 % of the capital a year (fees 2.6, slippage 1.2, transfers 0.2), plus 5.1 % of the bill. The
  book needs a gross 9.1 % a year to break even.
- **Rehearsal of the validation.** The two tests accept 5.0 % of the random books, and 1.0 % once deflated. With
  one side per position they accept 10.4 % and 2.4 %; with one per month, 6.2 % and 1.4 %.
- **Power,** from the noise of the random books plus a constant gain:

| Net gain over the bill, % a year | 0 | 2 | 4 | 5 | 6 | 8 | 10 |
|---|---|---|---|---|---|---|---|
| Criteria 1 and 2, research | 1 % | 9 % | 31 % | 44 % | 58 % | 76 % | 87 % |
| Criteria 1 and 2, confirmation year | 5 % | 48 % | 82 % | 88 % | 92 % | 98 % | 100 % |

  The other criteria lower these figures and were not simulated. A rejection would exclude a net gain of about
  10 % a year, not one of 2 % to 4 %.

**Not in the model:** the failure of a venue or of a stablecoin, forced deleveraging of a winning leg,
withdrawal delays, and one leg filling without the other. A confirmation would come before those risks.

**Reported as well,** deciding nothing: the return split into price gap, funding, fees, slippage, transfers
and bill; the three best months; every quarter and month; the largest contributions by coin; and the return
without Binance's slippage.

**Causality:** rates settle before the decision, slippage in the threshold is that of the closed hour, fills
use the price of the decision, and the universe is point in time. The future-invariance test is applied to
the signal and to the positions.

## H20: Two small published effects in one book

**Status:** rejected; the hold-out was not opened (25 December 2026; [RESULTS.md](RESULTS.md)).

**Outside the families** of FOUNDATIONS §4: effects already published, held together (D-17). **Strategy trial number 8:** E(8) is 1.46 and
the z required, 3.10. The currency fixings, the third candidate, were dropped on costs before any test ([DATA.md](DATA.md) §10).

**Rationale.** Two groups trade for reasons other than price, and someone is paid to stand on the other side:

- **Rebalancing.** Funds with fixed weights in stocks and bonds sell what has risen and buy what has fallen, on a schedule others
  can compute. Whoever trades just before earns the pressure.
- **VIX futures.** Buyers of insurance against a fall pay more than the index will be worth. The seller collects the difference
  as the contract approaches expiry.

**Sources,** read in the sections that state the rules and their results:

- Harvey, Mazzoleni and Melone, *The Unintended Consequences of Rebalancing* (NBER 33554;
  [version of December 2025](https://afajof.org/management/viewp.php?n=144452)), Section 4 and Appendix B.
- Simon and Campasano, *The VIX Futures Basis*
  ([version of 2013](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_0164_fullpaper.pdf)), Section III and Table 4.

**What is already known of this sample.** Nearly all of it. The first study covers September 1997 to March 2023 and the second,
2007 to 2011. The research period is therefore a replication after costs, with a delay and with other data, and **only the sealed
period is new evidence.** Trial number 8 counts the trials of this project, not those of the authors.

**Null hypothesis:** the mean daily return, net of costs, is zero or negative, over cash or over holding the average position.

**Metric:** the annualised Sharpe ratio of the daily returns, with √252.

**Periods:** research from 10 September 1997 to 17 February 2023, with the VIX piece from January 2007; sealed, from 1 August 2023
to 31 May 2026.

**Piece 1, rebalancing.** Long stocks and short the 10-year note by the same amount, or the opposite:

- A portfolio starts at 60 % stocks and 40 % bonds and drifts with their returns. The *threshold* signal is its distance from
  60 %, averaged over 26 portfolios that go back to 60 % after a close at which the distance is at least δ, for δ from 0 to 2.5 % by
  0.1. The *calendar* signal is the same distance for one that goes back at the close of each month.
- The position is the average of two parts: minus the threshold signal divided by 1.5 %; and minus the sign of the calendar
  signal at the last five closes of the month; at the first close of the next one, plus its sign at the fourth close from the end.
  On other days the second part is zero.
- It is decided and traded at the close and earns the next session (INDICES §10).

**Piece 2, VIX futures.** The contract is the first with at least ten business days to settlement:

- The *roll* is its price minus the index, divided by those business days. Above 0.10 points, sell one contract; below −0.10, buy one.
- The trade opens at the **next** close, lasts five sessions, and closes. The next signal is read one session after the exit
  would have come without the delay, as in the study.
- Each contract is hedged with stocks, in the same direction. The amount comes from a regression of the contract's daily change on the
  stock return, alone and times the days left, over 2006 to the previous year. It is fixed when the signal appears.
- The study's first rule is used, the exit after five days. Its other exits were compared on results, so they are not.

**One book.** Sizes are constant: 1.08 times the capital in each leg of the first piece, and 0.0109 contracts-points per unit of capital
in the second. Each then has a volatility of 10 % a year over the research period, 9.24 % and 9.20 points at one unit. Those volatilities use the
whole research period, as the first study does for its two parts. Only the proportion between the pieces depends on that, and it is
known before the sealed period. From 2007 the book is the sum of both over √2; before, the first alone.

**Data and costs:** `flows.load()` and the table of DATA §10, with four rolls a year in stocks and bonds. Stocks are the whole US
market and not the S&P 500; the bond is a 10-year note at par and not its future.

**Criterion:** a single strategy, so no FDR. All must hold, and those marked * both over cash and over the average position. That
benchmark holds each piece's average position all the time and pays no costs (INDICES §7).

1. * The Deflated Sharpe Ratio with N = 8, its standard error widened by the 28-session variance ratio, exceeds 0.95.
2. * The calendar-month block bootstrap of the mean gives a one-sided p-value below 0.05 (2,000 resamples, seed 0).
3. * A positive return in at least 2/3 of the 25 complete years, 1998 to 2022. The eras of INDICES §7 span a century and do not
   fit a sample of 25 years, so the rule of PROTOCOL §7 applies.
4. * A positive mean with each calendar decade left out in turn.
5. * A positive mean for each piece alone, which is the book without the other.
6. A maximum drawdown of at most 30 % of the capital, three times the volatility of each piece.
7. From 2011, a positive net mean of piece 1 with stocks filled at the price of 16:10, and another with the position decided
   with the price of 15:30 (INDICES §10).

The number of trades is known and decides nothing: 380 in VIX futures.

**If it passes,** before the sealed period is opened, it is examined with twice the costs, one more session of delay, without
2008 and March 2020, without the three best months, and before 1997 for piece 1, where the study finds no effect.
These are attempts to find an error. They do not add criteria, and a reason to doubt found there is written before opening.

**Hold-out,** once: the net mean of the book is positive, over cash and over the average position of the research period, and so is that
of piece 1 under both conditions of point 7. April and May 2026 are also inside the crypto hold-out.

**Validation before the test:** 2,000 books in which each piece's positions are displaced in time, end to end, by an independent
random number of sessions. Without costs and over the average position:

- the mean of the books is within two standard errors of zero;
- criteria 1 (before deflation) and 2 each reject at most 6 %.

Books with the real positions and one random side per piece and month are reported and decide nothing. If the validation fails, H20
does not run.

**Measured before the test:**

- **The rules are those of the studies.** Piece 1 at one unit has a volatility of 9.24 %, against the published 9.17 %. Piece 2 opens 83 sales
  and 37 purchases in 2007-2011, against 82 and 42. The roll collected in those years, a property of the signal, is 17.6 points a year
  against 18.0.
- **Costs:** 1.8 % a year in piece 1 and 2.4 % in piece 2, each at 10 % volatility.
- **Tails.** In March 2020 VIX futures moved up to 12 points in a day, in every contract at once and inside the range traded, so the prices are
  right. A few weeks weigh a great deal in this sample.
- **An accidental hint.** A first rehearsal of the validation excluded displacements of less than a month. Without them the average of
  the books is no longer zero, and it came out slightly negative (−0.25 % a year), which suggests a gain around the real dates. The design was corrected to use every
  displacement. No rule, size or criterion was changed after it. The assumed gain of piece 2 in the power calculation was, from the
  dollars of the study to the roll, which lowered the power.
- **Rehearsal** with 500 books: the two tests reject 4.8 % and 5.6 %. With one side per month, 6.6 % and 4.2 %.
- **Power,** with all the criteria. The gain of piece 1 is the published 10.2 % a year for each unit, spread in proportion to position and
  volatility. That of piece 2 is the roll, which the study finds equal to its profit. Point 7 is approximated by the plain result since 2011:

| Share of the published gain | 0 | 1/2 | 2/3 | 2/3, and 1/2 in the VIX | 1 |
|---|---|---|---|---|---|
| Sharpe ratio, net | −0.3 | 0.6 | 0.8 | 0.7 | 1.4 |
| Passed, one random side per day, or per week | 0 % | 15-17 % | **57 %** | 37-38 % | 78-88 % |
| Passed, one random side per month | 0 % | 11 % | 46 % | 30 % | 74 % |
| Passed, noise from displaced positions | 0 % | 34 % | 84 % | 69 % | 98 % |

  The first two kinds of noise keep the real sizes and dates, so the largest positions fall on the turbulent days. A side per day or per
  week is the relevant one: without skill, the results of successive trades are unrelated, and a trade lasts a week. A side per month
  also counts as noise whatever March 2020 brought as a whole, and with it the power falls just below 50 %, the least that was asked to
  register. The test is therefore worth running by a small margin. A rejection would not exclude half of the published gain.

**Reported as well,** deciding nothing: each piece, their correlation, the years, and the examinations listed above. The result of
one piece does not open a variant.

**Causality:** the calendar of sessions is published in advance. Everything else uses prices up to the decision. The future-invariance
test is applied to both positions.

---

## H21: Weekend gaps in currencies are partly undone

**Status:** rejected; the hold-out was not opened (25 December 2026; [RESULTS.md](RESULTS.md)).

**Outside the families** of FOUNDATIONS §4: a published effect in the currencies of [DATA.md](DATA.md) §8 (D-21). **Strategy trial number 9:** E(9) is 1.52
and the z required, 3.17. One strategy and one test. No other hour, threshold, cap or currency will be tried.

**Rationale.** On Sunday afternoon few dealers quote. Whoever has to trade at the reopening, to hedge or because a stop is hit, moves the price
too far. Whoever takes the other side is paid for waiting until London opens.

**Sources:**

- Dao, McGroarty and Urquhart (2016), [*A calendar effect: Weekend overreaction (and subsequent reversal) in spot FX
  rates*](https://ideas.repec.org/a/eee/mulfin/v37-38y2016ip158-167.html). Only the abstract was read. It finds reversals after large gaps over several horizons in the
  following week, and says that they survive costs.
- Caporale and Plastun (2017), [*Price gaps: Another market anomaly?*](https://bura.brunel.ac.uk/bitstream/2438/25828/5/FullText.pdf), read in part. On daily
  data from 2000 to 2015, 63 % of the trades against a gap win in EURUSD and 60 % in GBPUSD. The size of the gap was chosen on the same data.

**What is already known of this sample.** The effect was published in 2016 and 2017, and most of the research period falls inside those studies. **A pass would mean
that the effect repeats with this rule, these hours and these costs, not that it is new.** Only the sealed period is new evidence. Neither study says how
much of a gap is undone in the first hours.

**Null hypothesis:** the mean return of a weekend, net of costs, is zero or negative.

**Metric:** the Sharpe ratio per weekend, over the weekends with some position.

**Period:** research, January 2003 to February 2023; sealed, August 2023 to May 2026.

**Rule, data and costs:** those of [PROTOCOL.md](PROTOCOL.md) §12 and DATA §14, in `src/gaps.py`. Against gaps of more than 20 bp, in proportion up to 60 bp, from the first
price after 19:00 on Sunday to the first after 3:00 on Monday, in New York. A seventh of the capital for each currency, and 1.5 times the measured costs.

**Criteria.** A single strategy, so no FDR. All must hold, at the registered costs:

1. The Deflated Sharpe Ratio with N = 9 exceeds 0.95.
2. The bootstrap of the mean, by calendar months, gives a one-sided p below 0.05 (2,000 resamples, seed 0).
3. A positive return in at least 14 of the 20 complete years, 2003 to 2022.
4. A positive mean from 2013 on.
5. A positive mean without each currency in turn.
6. A positive total without the three best weekends.
7. A maximum drawdown of at most the standard deviation of a weekend times the square root of their number.

**If it passes,** and before the sealed period is opened, it is examined in five ways. The sealed period stays closed if any of them has a mean of zero or less:

- twice the registered costs, which is three times the measured ones;
- the entry one hour later, at the first price from 20:00;
- without 2008;
- only from 2016 on, once the effect was published;
- without the dollar as a common factor: the average position against the dollar is taken from each currency, and the resulting positions pay
  their own costs.

Three times the registered costs are reported and decide nothing: with a third of the gap undone, the strategy would lose money with them.

**Hold-out,** once: a positive net mean over the weekends with some position, at the registered costs. The last Sunday of the data has no Monday to close on and is left out.

**If the sign is the opposite,** H21 is rejected. Trading with the gaps would be a new strategy suggested by this result, and is not opened.

**Validation, passed before this entry** (`H21.signs` in the registry). Of 2,000 histories of the real book without costs, with one random side per weekend for all its
currencies, the Sharpe test before deflation rejects 5.05 % and the bootstrap 4.8 % (at most 6 %). Their mean is 0.6 standard errors from zero.

**Power,** measured before this entry (DATA §14): 64 % if a third of the gap is undone after the entry, 28 % with 28 %, and 2 % with a fifth. It is 27 % if the
part of a gap beyond 60 bp is not undone. **A rejection would not show that gaps are not undone, only that a gain of the size needed is not
established.** No figure on what follows a gap has been read.

**Reported as well,** deciding nothing: the share of the gap undone; the result by currency, before and since 2013, and for gaps under and over 60 bp;
the result before costs; the costs that would leave no gain; and the best and worst weekends.

**Causality:** the gap and the weight use no price after the signal, at the latest 18:30, and the entry is at 19:00 or later. The future-invariance test is applied to both.

---

## H22: The dollar rises before the Tokyo fixing on Japanese payment days

**Status:** run once; the effect exists, with all four answers, but the rule for a strategy is not met (25 December 2026;
[RESULTS.md](RESULTS.md)). The line is closed.

**An exploratory map** (PROTOCOL §10, FOUNDATIONS D-24), not a strategy: it adds nothing to the count of strategy trials. Its number of
cells, 3, is reported next to any strategy built on it.

**Question:** on the days when Japanese companies pay, does the dollar rise against the yen before 9:55 in Tokyo and fall after it, more than on the other days?

**Rationale.** On days 5, 10, 15, 20, 25 and 30 importers buy dollars at the rate their bank fixes at 9:55. The banks buy before that minute what they will deliver,
and the pressure ends with it. The importers pay for it, because they accept the rate of the fixing whatever it is.

**What is already known.** A study of 2018-2020 ([arXiv 2301.13204](https://arxiv.org/abs/2301.13204)) implies about 7.4 bp per payment day before costs (DATA §17). Ito and
Yamada found the pattern around 9:55 in 1999-2013, almost the years of this map. **A positive result would repeat what is published, with these
hours and this calendar. It would not be independent evidence.**

**Code:** `src/payday_map.py` and `src/paydays.py` at commit `2551c14`. If the text and that code disagree, the code is the rule.

**Period:** 2003 to 2014. The payment days of 2015 to February 2023 and everything from August 2023 stay closed. No figure of a payment day has been read.

**Days, hours and prices:** those of DATA §17. From 3:00 (8:00 on Mondays) to 9:55, and from 9:55 to 12:00, Tokyo time. No other hour is tried.

**Cells,** in basis points before costs, all signed as published:

| Cell | Measure | Role |
|---|---|---|
| `both` | Rise to 9:55 plus fall after it | **Decides** |
| `before` | Rise to 9:55 | Secondary |
| `after` | Fall from 9:55 to 12:00 | Secondary |

**Effect:** the mean of the payment days minus that of the other days of the same year, with the years joined by their number of payment days. Month ends that are not payment days are in neither group.

**Null hypothesis,** in each cell: the effect is zero.

**Test:** two-sided. The p-value is **the larger of two:**

- a bootstrap of calendar months, payment days and other days together (10,000 resamples, seed 0);
- the share of 10,000 sets of random dates with an effect at least as large. Each set has as many days of each year and weekday as the real one. Over 40 % of the
  payment days are Fridays, so an effect of Fridays appears in the random sets too.

Benjamini-Hochberg controls the false discovery rate at 0.05 over the 3 cells.

**Answers.** The cell `both` must give the first three, and the fourth must hold too:

1. **It differs:** it is a discovery after the correction and its p is below 0.0124, the z of 2.5 used for the power in DATA §17.
2. **It is stable:** the effect has the same sign in at least 8 of the 12 years.
3. **It exceeds costs:** both the effect and the plain mean of the payment days are above 2.33 bp.
4. **The payment explains it:** the effect keeps its sign in four comparisons, and in the first two the bootstrap gives p < 0.05:
   - with the other days of the same weekday, in blocks of three years;
   - with the business days just before and just after a payment day, which are the payment days displaced by one day;
   - without Fridays;
   - without the last payment day of each month, when other flows of the end of the month also happen.

**Whether a strategy follows.** Only if the four answers are yes, the sign is the published one, and a strategy would have a power of at least 50 % in 2015-2023 if its real gain
were two thirds of the effect measured in `both`. The power counts 582 payment days, a cost of 2.33 bp, the noise of the other days of those years, and a z of 3.22, that of
strategy number 10. **It takes about 9.0 bp in `both`.** If it is less, the line is closed, even if the effect exists. The power
at both ends of the interval is reported and decides nothing.

**Validation, passed before this entry** (`H22.random` in the registry). The test was run on 2,000 sets of random dates among the days that do not pay. At most 6 % may
be false alarms in any cell, and at most 6 % of the sets may have a discovery.

| | `both` | `before` | `after` |
|---|---|---|---|
| p < 0.05 | 5.9 % | 5.6 % | 4.8 % |
| The bootstrap of months alone | 7.0 % | 7.1 % | 5.5 % |

- 4.2 % of the sets have a discovery, and 1.3 % of them pass the threshold that decides, which should be 1.2 %.
- **It passes with little room.** A rehearsal with another seed gave 5.0 % in `both`. The bootstrap alone is too lenient, which is why the second p-value exists.

**Power:** 88 % for two thirds of the published effect, 4.93 bp (DATA §17). This test, with fewer events because only free days can be marked, finds that effect 83 %
of the time. Neither figure asks for the fourth answer, so the real one is lower. A map without a discovery would make an effect of the published size very
unlikely, but not one of half.

**Reported as well,** deciding nothing: every year; only Fridays and only the last payment day of each month; without Mondays, without 2008 and without the three best
months; the day before and the day after a payment day, each as if it paid; and the month ends that do not pay.

**If the sign is the opposite,** the line is closed. It is not turned round.

**Exception, added on 26 December 2026.** The entry above is unchanged and its verdict stands: the rule for a strategy was not met. As an exception to
that rule, decided on 25 December after the map had been seen, one strategy on payment days will be registered and run once, on the years from 2015 that the map did not
read. The rule subtracted both the other days and the costs, which a strategy does not pay twice. The terms are in [PROTOCOL.md](PROTOCOL.md) §14. It is no precedent.

**Same day, later:** that strategy, H23, was not registered. Its validation on random dates gave 6.45 % of false alarms, over the limit of 6 % ([RESULTS.md](RESULTS.md)).

---

## H24: Map of a reversal system on three timeframes

**Status:** run once; no cell differs from chance and the system loses its costs (26 December 2026; [RESULTS.md](RESULTS.md)).
The line is closed.

**An exploratory map** (PROTOCOL §10), not a strategy: it adds nothing to the count of strategy trials. Its number of cells, 22, is reported
next to any strategy built on it.

**Question:** the system of PROTOCOL §15 buys at a daily level, after a change of structure in 1 hour, a retracement, and a turn in 5 minutes. Does
its entry do better than a random one with the same daily idea, stop and exit? Does it make money after costs? Which of its steps adds something?

**Evidence for:** Osler (2000) finds that intraday trends in currencies are interrupted at published support and resistance levels more often than at arbitrary ones. **Evidence against:** in
this project H2, H14 to H16 and H17 found nothing at levels or in pullbacks that pays its costs, and the pattern appears about as often in series without
direction (DATA §18). The prior expectation is that no cell passes.

**Code:** `src/reversal_map.py` and `src/reversal.py` at commit `1f1c113`. If the text and that code disagree, the code is the rule.

**Markets and periods:** those of PROTOCOL §15. Crypto until the end of 2022, the rest until the end of 2014. Everything later stays unread, and no hold-out is opened.

**Units:** R, what the trade risks between the signal and its stop.

**Random entries.** Each signal is compared with the mean of 40 entries in the same symbol and direction, evenly spaced over its period, all while a
daily idea (points 1 to 5 of §15; weekly in `swing`) is alive. The stop and the objectives are at the same distance in ATR(14) of the large timeframe. The comparison is before costs, which both
would pay.

**Cells:**

| Cells | Measure | Groups |
|---|---|---|
| 6, `whole_random` | Result with `whole` less that of its random entries | `day`: crypto, currencies, indices, gold, silver. `swing`: all together |
| 6, `parts_random` | The same with `parts` | The same |
| 6, `parts_whole` | `parts` less `whole` in the same trade, before costs | The same |
| 4, steps | Each step less the one before it: `level`, `turns`, `retraced`, `signals` | `day`, all together |

**The steps.** Every one is entered with the same stop, 0.38 daily ATR, and the same objective, 0.23, near the medians of the signals, so that only the moment differs.
The mean of the entries at any moment (`free`) in the same symbol and direction is subtracted from all of them.

- `free`: one moment in one day of every three, whatever the chart shows.
- `level`: one moment in each day with an idea alive.
- `turns`: the close of the hour that changes the structure while the idea is alive.
- `retraced`: the first 5-minute close after a retracement of 1/3.
- `signals`: the complete rule, with the turn in 5 minutes and the filter of pivots.

**Null hypothesis,** in each cell: the mean difference is zero.

**Test:** two-sided bootstrap of calendar months, all symbols together (10,000 resamples, seed 0). Benjamini-Hochberg controls the false discovery rate at 0.05 over the 22 cells.

**Three separate answers** for each group and exit:

1. **It differs:** the cell against random entries is a discovery and is positive.
2. **It is stable:** that difference has the same sign in at least 2/3 of the years with 10 signals or more and of the symbols with 20 or more. In `swing`, in at
   least three of the four quarters of its signals in order of time.
3. **It pays:** the mean after costs is above zero, with its whole 95 % interval. This is not one more cell, because a rule without any edge loses its costs and that would be no discovery.

**Costs:** fees, spread and slippage as in DATA §18; Binance's funding in crypto; and in the rest, every night at 17:00 in New York, the interest of the contract. It is the 3-month rate of
the currency (the difference between both in a pair) plus 1 % a year in currencies and 1.5 % in indices and metals, on either side. The Hong Kong dollar uses the rate of the US dollar.

**What follows.** Only a group and an exit with the three answers feed a strategy, which would be registered apart and tested on the years left unread. If none has them, the line is
closed: no filter, exit, timeframe or market is changed to rescue it.

**Validation, passed before this entry** (`H24.random` in the registry). 200 histories of every market keep the size of each minute and
draw its sign at random, the same sign in all of them, and the whole map is run on each. The limits, 6 % of false alarms, 12 % in the worst cell and 6 % of maps with a discovery, are in the code of
the commit above.

| | Result | Limit |
|---|---|---|
| p < 0.05, all cells | 4.5 % | 6 % |
| p < 0.05, worst cell | 6.5 % | 12 % |
| Maps with a discovery | 5.0 % | 6 % |

- The largest mean of a cell over the 200 histories is 0.007 R in `day` and 0.017 R in `swing`. Differences of that size mean nothing.
- A rehearsal with 60 histories of another seed gave 5.8 %, 13.3 % and 5.0 %. The worst cell was over its limit, on 8 rejections in 60. With 200 histories that cell gives 6.0 %. The limits were
  committed after that rehearsal and before the validation.

**Power,** in % of the simulated histories, at the strictest threshold of the correction (0.05 / 22, two-sided), for the mean of `whole` as in DATA §18:

| Gain | crypto | currencies | indices | gold | silver | `swing` |
|---|---|---|---|---|---|---|
| 0.1 R | 45 | 98 | 33 | 11 | 14 | 9 |
| 0.2 R | 99 | 100 | 97 | 59 | 63 | 36 |
| 0.3 R | 100 | 100 | 100 | 98 | 99 | 86 |

Users of such rules report 0.57 R. All the cells see an effect of half that size. Gold, silver and `swing` would often miss one of 0.2 R, and without a discovery they do not rule it out.

**Limits known in advance:**

- The dividends of the indices are missing: a long looks worse than it is and a short better, by a few hundredths of R at most in trades of a day.
- Random entries can fall on any day of the period, before or after the signal. This is a fair control, not something that could be traded.
- Slippage beyond the price of a stop is included only when the minute opens beyond it.
- The simulated power treats markets on the same day and side as one bet, and other days as independent.

**Reported as well,** deciding nothing: wins, mean win and loss in % of price, and trades a year, next to what users report (57 % of wins, 1.19 % and 0.68 %, about 77 trades a year); the
signals with a reward of 1.25 or more, the least those users say they accept; longs and shorts; every year; the result without the three best months; the steps in each group; and the
entries before the filter of pivots.

---

## H25: Map of prices: levels, opening gaps and classical figures

**Status:** run once; no cell differs from chance (26 December 2026; [RESULTS.md](RESULTS.md)). No strategy is proposed.

**An exploratory map** (PROTOCOL §10 and §16), not a strategy: it adds nothing to the count of strategy trials. Its number of cells, 11, is reported next to any strategy built on it.

**Question:** in each cell, does price behave differently after the event than after a comparable moment, is the difference stable, and does it pay its costs?

**Evidence for:** Chang and Osler (1999) find that heads and shoulders earn something in two of six currencies, and Lo, Mamaysky and Wang (2000) that figures change the distribution of the
returns that follow in US stocks, without claiming a profit. **Evidence against:** H2, H14 to H17 and H24 found nothing in this project that pays its costs at levels, in setups or in a system of three timeframes, and
these figures appear as often in series without direction (DATA §20). The prior expectation is that no cell gives the three answers.

**Code:** `src/price_map.py`, `src/figures.py`, `src/level_map.py` and `src/cells.py` at commit `aed36f8`. If the text and that code disagree, the code is the rule.

**Markets and periods:** the cut of PROTOCOL §16. Currencies 2003-2014, indices 2011-2014, gold and silver 2010-2014, crypto February 2020 to 2022. Everything later stays unread, and no hold-out is opened.

**Cells,** closed in DATA §19 and §20 by their power:

| Cells | Event | Measure | Control |
|---|---|---|---|
| `level swing` and `level channel`, in indices and in metals (4) | Touch of the level on 1h bars, as in H17 | Return of the next 4 hours, in ATR(1h). Positive is a bounce, negative a break | The control levels of H17 |
| `opening_gap`, indices (1) | Opening more than 1/4 of the ATR(14, 1d) away from the last price of the session before | Return against the gap from 5 minutes after the opening to 5 before the close, in ATR(1d) | The sessions without such a gap of the same market and year, taken on the same side |
| `double`, `head_shoulders`, `triangle`, `wedge` and `flag` in currencies, and `double` in crypto (6) | The figure of PROTOCOL §17 on 1h bars | Result in R with its stop, its objective and its limit of 60 bars | Random entries |

**Random entries.** Each signal is compared with up to 200 entries in the same market and direction, with its stop and objective at the same fraction of the price and the same limit. They fall at the same hour, a whole number of
weeks later (days in crypto), wrapping around at the end of the period. None is on a bar that has a signal of the same figure and side. In crypto they need the coin to be in the universe that month. A signal with fewer than 20 entries is dropped.

**Null hypothesis,** in each cell: the mean difference is zero.

**Test:** two-sided bootstrap of calendar months, all markets together (10,000 resamples, seed 0). Benjamini-Hochberg controls the false discovery rate at 0.05 over the 11 cells. The small bias that the
validation measures in levels and gaps is subtracted.

**Three separate answers:**

1. **It differs:** the cell is a discovery, in either direction.
2. **It is stable:** the same sign in at least 2/3 of the complete years, or half-years if fewer than six years are complete, and in 2/3 of the markets with 20 events or more.
3. **It pays:** the difference and the plain mean of the events both exceed the mean cost of a round trip. Financing is not in the cost: over the 60 bars of the limit, the charge of 1 % a year is about 0.01 R at the usual stop in currencies, plus or minus the difference in interest.

**What follows.** Only a cell with the three answers is tried to be broken (one market, one year, the three best months, volatility at the entry, a later entry) and, if it holds, proposed as a strategy on the years left unread. A cell that
differs and does not pay is published as an effect without a strategy. No definition, exit, timeframe or market is changed to rescue a cell.

**Validation, passed before this entry** (`H25.random` in the registry, commit `9d3392f`). In 200 maps the real events are replaced. All the figures move together by one of those shifts, and so do all the gaps, each keeping its own side; levels become one of their control levels, as
in H17. The shifts keep how events cluster in time and across markets.

| | Result | Limit |
|---|---|---|
| p < 0.05, all cells | 5.6 % | 7.5 % |
| p < 0.05, worst cell (`double`, crypto) | 10.0 % | 12 % |
| Maps with a discovery | 7.5 % | 7.5 % |

- **It passes with nothing to spare.** The share of maps with a discovery is exactly at its limit, so the test may be slightly generous, and a discovery with a p-value near its threshold is weak.
- `double` in crypto rejects most: its error across maps is 0.052 R and the bootstrap sees 0.039 R. Its random maps have half of the signals, because many coins were in the universe for a short time.
- By construction, the random entries of a figure average zero in these maps, so they check the noise and not a bias of the figures. That a figure does not create a gain by itself was checked apart, on series without direction (DATA §20).

**Power,** share of those maps in which the assumed effect (PROTOCOL §16) would be a discovery at the strictest threshold, 0.05 / 11:

| Cell | Assumed effect | Power |
|---|---|---|
| `level swing` and `level channel`, indices | 0.39 and 0.44 ATR(1h), twice the cost | 100 % |
| `level swing` and `level channel`, metals | 0.83 and 0.90 ATR(1h), twice the cost | 99 and 100 % |
| `opening_gap` | 0.077 ATR(1d), twice the cost | 100 % |
| The five figures in currencies | 0.2 R | 100 % |
| `double`, crypto | 0.2 R | 97 % |

**Not run, because it cannot be known** with this part of the data: trend, H14 to H16 outside crypto, low closes, weekend gaps in metals, the rest of the figures and the discretionary play (DATA §19 and §20).

**Limits known in advance:**

- Stops are a fraction of the price at the signal, so a random entry in a calmer or wilder week meets them at another pace. Without direction that changes the spread of the result and not its mean.
- Random entries fall on both sides of the signal in time. This is a fair control, not something that could be traded.
- For levels and gaps the assumed effect is large. Without a discovery, a small reaction is not excluded. The interval says how large it could be.
- The dividends of the indices are missing, less than 0.01 ATR(1d) a day.
- The indices and currencies move together, and the bootstrap of months accounts for it. Their number of events overstates the evidence.

**Reported as well,** deciding nothing: longs and shorts, every year and market, the result without the three best months, touches with balanced controls (H17), and three splits fixed in PROTOCOL §17: the slope of the
neckline, two lows against three, and triangles that break before or after two thirds of the way.

---

## H27: Something is left of seven published effects in stocks

**Status:** run once; nothing seen at the level required, and not stable (26 December 2026; [RESULTS.md](RESULTS.md)). No strategy follows.

**An exploratory map** (PROTOCOL §10, §16 and §21) with a single cell, not a strategy: it adds nothing to the count of strategy trials.

**Question:** someone who since 1994 had bought only the good group of each signal, once it was published, would have earned more than with all the shares of the same size? Is that stable, and does it pay its costs?

**Evidence for:** the seven studies of PROTOCOL §21. In the library, and during their own samples, the good groups gained 22.7 bp a month over the rest. **Evidence against:** McLean and Pontiff (2016) find 58 % less after publication, and
Fama and French (2008) weaker effects in large companies. The prior expectation is a positive gain, smaller than the assumed one, which this test may well not see.

**Code:** `src/factor_map.py` and `src/factors.py` at commit `f24f7a1`. If the text and that code disagree, the code is the rule.

**Cell, `together`:** each month, the mean over the published signals of the return of the good group less the mean of all the groups of its size, in the three largest fifths of size. Weights by the inverse of the deviation before each signal counts.
United States, January 1994 to December 2023, 360 months. From 2024 on, and everything outside the United States, stays sealed.

**Null hypothesis:** that mean is zero.

**Test:** two-sided bootstrap by calendar months and by quarters, 10,000 resamples, seed 0. The larger p-value counts, at 0.05 / 4: the level at which the power was computed, stricter than one cell needs.

**Answers,** all of them needed:

1. **It exists:** p-value below 0.0125, with a positive mean.
2. **It is stable:** positive in 2/3 of the 30 years and in 2/3 of the signals (5 of 7), each over its own months.
3. **It pays:** more than 4.1 bp a month, the cost of the dearer way of owning it (DATA §23).
4. **It beats the whole market** after that cost. No significance is asked.

**Validation, passed before this entry** (`H27.random` in the registry, commit `f24f7a1`; rules in PROTOCOL §21). Random groups without any mean, 2,000 maps for each draw:

| | New group every quarter | New group every year |
|---|---|---|
| p < 0.05 | 4.5 % (limit 5.8 %) | 5.6 % (limit 12 %) |
| p < 0.0125 | 1.35 % | 1.1 % |
| Error from map to map | 4.27 bp | 4.42 bp |
| Error that the test sees | 4.34 bp | 4.26 bp |

**Power:** 84 % if two thirds of the gain of the studies remain (15.1 bp a month). With the error corrected by the yearly draw, 80 %. If 42 % remains, 38 %.

**What follows.** With every answer, a strategy outside the United States is considered under the rules of PROTOCOL §21: a power of 50 % with two thirds of what is measured here. Without one of them, that strategy is closed.
If nothing is seen, the largest gain that the interval admits is published. No signal, weight, size or date is changed to rescue it.

**Described as well,** deciding nothing: without the three best months; without each signal; before and from 2009; the largest fifth of companies alone; the difference with the market; each signal alone, without power to judge it; and against
11.6 bp a month, what trading cost in the past.

**Limits known in advance:**

- **A delay of one month cannot be tested.** The library gives the return of each group and not its companies, so a late purchase cannot be rebuilt. In its place, the result is given without `momentum` and `volatility`, the two that
  are rebuilt every month. The others are rebuilt every June with accounts of the year before.
- The weight of each signal changes with time: until 1996 there are only two, and the seven are together only from 2014.
- The signals were chosen because they are famous. Their fame came from the years before those measured here, except for what later books and funds kept repeating.
- The library rebuilds its history, and nobody could buy exactly these groups on those dates.

---

## H28: Groups of stocks repeat their best months in the years nobody measured

**Status:** run once; the effect exists and does not pay its costs, and most of it is January (26 December 2026; [RESULTS.md](RESULTS.md)). No strategy follows.

**An exploratory map** (PROTOCOL §10, §16 and §22) with a single cell, not a strategy: it adds nothing to the count of strategy trials.

**Question:** the US portfolios that did best in a calendar month during the 20 years before, do they do best again in that month, in 1938-1962 and in 2012-2023? Is that stable, and does it pay its costs?

**Evidence for:** Keloharju, Linnainmaa and Nyberg, 130 bp a month between the best six and the worst six in July 1963 to 2011. With the library and the same years, 86 bp (DATA §25). **Evidence against:** no test after 2011 is known here, and published effects
usually lose half or more. The prior expectation is that the effect exists, smaller than in the study, and that it does not pay.

**Code:** `src/seasons.py` at commit `688ef07`. If the text and that code disagree, the code is the rule.

**Cell, `all`:** 57 portfolios (17 industries, and tenths by size, value, dividend yield and return of the last year). Each month, the six with the highest mean relative return in that calendar month of the 20 years before. Seasonal gain: what they gain over
the mean of the 57, less what those same six gained in the other eleven months of the year. 37 years, 444 months.

**Null hypothesis:** the mean seasonal gain is zero.

**Test:** two-sided, the larger p-value of a bootstrap by years and of 10,000 shuffled calendars, seed 0, **at 0.05 / 3**. PROTOCOL §22 allows 0.05 with a single cell; the level at which the power was computed is kept, which is stricter.

**Answers,** all of them needed:

1. **It exists:** p-value below 0.0167, with a positive gain.
2. **It is stable:** a positive seasonal gain in 25 years of 37, in 1938-1962 and in 2012-2023.
3. **It is the month:** the plain gain is above that of the six best by the other months.
4. **It pays:** the seasonal gain and the plain gain are above 38.7 bp a month.

**Validation, passed before this entry** (`H28.random` in the registry, commit `688ef07`). 2,000 shuffled calendars, without any season:

| | Share | Limit |
|---|---|---|
| p < 0.05, the larger of both methods | 4.1 % | 5.8 % |
| p < 0.05, bootstrap by years alone | 6.2 % | 12 % |
| p < 0.0167 | 0.95 % | |

**Power:** 82 % with two thirds of the gain in the years of the study (29.0 bp a month), and 53 % if half is left.

**Not run, for lack of power:** `tradable` (78 %) and `no_january` (30 %).

**What follows.** No strategy. The rule asks `tradable` for every answer before even computing the power of a test outside the United States, and `tradable` is not run, so those regions stay closed to this idea whatever comes out. If nothing is seen, the largest
gain that the interval admits is published. No portfolio, window, number of picks or date is changed to rescue it.

**Described as well,** deciding nothing: the plain gain, whole and in 2012-2023; the book of the other months and the difference; both periods; each decade; without the three best months; without the size portfolios; January and the other months apart.

**Limits known in advance:**

- **Existing is not paying.** The assumed effect is below the cost, so the likely best outcome is an effect that does not pay.
- The signal of 2012-2023 is made of years that the study measured, and that of the study used years from 1944 on. Neither uses the gain of a clean year to choose anything in the rule.
- The gain is over the mean of these 57 portfolios, not over the market. Four families sort the same companies, so the six picks are often close relatives.
- Prices before 1963 are those of the New York exchange alone.
- The library rebuilds its history, and nobody could buy exactly these portfolios on those dates.

## H29: The classical effects were already there before 1972

**Status:** run once; the eight cells exist and are stable, five give every answer, and trend has no second source (27 December 2026; [RESULTS.md](RESULTS.md)). It confirms published results. No strategy follows from it alone.

**An exploratory map** (PROTOCOL §10, §16 and §24) with eight cells, not a strategy: it adds nothing to the count of strategy trials.

**Question:** did trend, momentum and carry earn anything in stock indices and commodities before 1972, the years before their first studies? Was it stable, does a second source agree, and would it pay the costs of today?

**This is not a blind test.** The authors of the data have published positive results for most of these years, and some were seen before the rules were written (PROTOCOL §24 lists them). A positive result **confirms a published one** under a stricter threshold. The prior expectation is that most cells exist.

**Code:** `src/centuries.py` at commit `ad0fc5a`. If the text and that code disagree, the code is the rule.

**Cells.** Monthly gains of finished portfolios by Baltussen, Swinkels and van Vliet, until December 1971:

| Cell | From | Assumed Sharpe ratio | Power | Cost, % a year |
|---|---|---|---|---|
| Trend, stock indices | 1800 | 0.41 | 91 % | 0.9 |
| Momentum, stock indices | 1800 | 0.41 | 98 % | 1.5 |
| Carry, stock indices | 1800 | 0.58 | 100 % | 2.8 |
| Trend, commodities | 1878 | 0.59 | 91 % | 2.4 |
| Momentum, commodities | 1878 | 0.41 | 87 % | 3.7 |
| Trend, `all` | 1878 | 0.69 | 98 % | 2.4 |
| Momentum, `all` | 1878 | 0.52 | 97 % | 3.7 |
| Carry, `all` | 1878 | 0.62 | 99 % | 4.9 |

`all` is stock indices plus commodities over the root of two. It is not independent of the other cells, and it is not the combination of four classes that the authors publish.

**Null hypothesis,** in each cell: the mean monthly gain is zero.

**Test:** two-sided bootstrap of whole years, 10,000 resamples, seed 0. Benjamini-Hochberg at 0.05 over the 25 candidates: the 17 that are not registered count as p = 1.

**Answers,** all of them needed:

1. **It exists:** a discovery, with a positive gain.
2. **It is stable:** positive in two thirds of the complete decades, and in 1875-1971.
3. **The source is reliable:** a correlation of 0.3 or more with the same portfolio of AQR in 1927-1971, 1927-1949 and 1950-1971. Already known: yes in momentum and carry, `not confirmed` in trend, which AQR does not have. **No cell of trend can therefore give every answer.**
4. **It would pay the costs of today:** the mean yearly gain is above the cost of the table.

**Validation, passed before this entry** (`H29.random` in the registry, commit `ad0fc5a`). 2,000 maps in which each year keeps or changes its sign at random:

| | Share | Limit |
|---|---|---|
| p < 0.05, all cells | 5.2 % | 5.8 % |
| p < 0.05, worst cell | 5.9 % | 12 % |
| Maps with a discovery | 1.8 % | 5.8 % |

**Not run:** the five cells of bonds, for bad data; eleven for lack of power; and the calendar month in currencies, without a published figure (DATA §27). They are published as `cannot be known`.

**Described as well,** deciding nothing: since 1875; since 1920; without the three best years; without the two world wars (1914-1918 and 1939-1945); each decade; the gain at exactly 10 % of volatility; and the test with blocks of ten years, with which trend in stock indices has 75 % of power and carry in `all` 69 %.

**What follows.** No strategy from this map alone. The signals that exist and are stable in `all` can enter a later study of money, costs and power for a portfolio in the markets of DATA §12. Years from 1972 on stay closed. No cell, date or rule is changed to rescue a result.

**Limits known in advance:**

- **Existing a century ago is not working today.**
- The prices of each market are not in the file, so neither the average position of trend nor the weight of a single country can be taken away. In 1927-1971 a constant position explains at most 0.07 of the Sharpe ratio of trend in stock indices and 0.05 in commodities, if the market earns 0.4. Before, it is not known.
- Nothing before 1926 has a second source, and in commodities both sources read the same reports.
- Until the middle of the 19th century there are two or three stock markets.
- Old prices are often averages of the month. In carry their effect was not measured.
- The authors work for a manager that sells funds built on these effects.

## H30: The cheap class of two gains on the dear one

**Status:** run once; no discovery (27 December 2026; [RESULTS.md](RESULTS.md)). Closed without variants, and no strategy follows. Registered in `fd8b741`, before its validation and before any gain was read.

**An exploratory map** (PROTOCOL §10, §16 and §27) with one cell, not a strategy: it adds nothing to the count of strategy trials.

**Question:** some companies have two classes of ordinary shares that receive the same from the company. When their prices separate by more than 2 % from their usual relation, does the cheap one gain on the dear one in the next five sessions?

**Why it could:** both receive the same money, so a separation comes from who had to buy or sell one of them. Whoever holds the dear one and does not look at the other pays for it. Against it: many funds watch these pairs, and what is left may be no more than the cost.

**This is not a blind test.** Schultz and Shive report profits after costs in 1993-2006. The years read here, July 2009 to December 2016, are later.

**Code:** `src/classes.py` at commit `255bd6d`. If the text and that code disagree, the code is the rule.

**Data and rule:** PROTOCOL §27, without changes. 25 companies, of which 20 have cases: 439 in all, in 79 months. A signal is a separation of more than 2 % and at most 25 % from the median of the 60 sessions before. The entry is the next session on which both prices are new, and the exit, five sessions of the market later.

**Null hypothesis:** the mean change of the relation between both prices, in favour of the cheap class, is zero.

**Test:** two-sided. The p-value is the largest of three: bootstrap by calendar months, bootstrap by companies, and signals displaced along the sessions of each pair, 10,000 times each, seed 0. Benjamini-Hochberg at 0.05 over the two candidate cells. The one of 20 sessions is not run for lack of power (63 %) and counts as p = 1, so this one needs p of 0.025 or less.

**Answers and checks,** all of them needed:

1. **It exists:** a discovery, with a positive gain.
2. **It is stable:** positive in two thirds of the years, and of the companies with five cases or more.
3. **It pays:** the mean gain is above the mean cost of changing one class for the other, 39 bp.
4. **It does not come from stale prices:** positive with the entry one fresh session later.
5. **It does not come from three companies:** positive without the three that add most.

**Power:** 100 % for the assumed effect, 78 bp, twice the cost. That figure is high because the cost of eight companies is a doubtful estimate. **What the map sees 80 % of the time is 34 bp or more.** If nothing is seen, a smaller effect remains possible, and it could pay in the large companies.

**Validation, after this entry and before the run:** 1,000 maps with invented prices in which nothing can be gained, by `python -m src.classes random`. At most 6.1 % may have p below 0.05 in each cell, the one of 20 sessions included, and at most 6.1 % any discovery. If it fails, H30 is not run and the validation is not repeated.

**Described as well,** deciding nothing: only the pairs of which both classes traded every day of 2013; the twelve companies with a quoted spread against their own cost, 18 bp; the companies without one; without each company in turn; without the three best months; only the exits on time; and how much of the gain is the cheap class rising and how much the dear one falling,
each against the mean of all the shares of the list. **Whoever only buys does not collect the second part.**

**What follows.** At most, an effect that is real, not a strategy. Only if every answer and check is met, a strategy that only buys is studied for 2017-2023, against holding half of each class. Its money, taxes and power are written before registering it. If not, the idea is closed without variants. From 2017 on nothing is opened here.

**Limits known in advance:**

- **Prices exist only on days with a fail to deliver.** Those days are not chosen at random, and a pair needs both.
- They are closing prices, not quotes. Each may be the last trade at either side of the spread. The entry waits a session, which avoids most of that error but not all.
- The spreads are those of 2013, for all the years.
- The list comes from companies whose insiders file forms. One without those forms would be missing.
- Six companies have 59 % of the cases.

## H31: The countries that rose most and the cheapest ones beat the rest

**Status:** run once; no discovery (27 December 2026; [RESULTS.md](RESULTS.md)). Closed without variants, and no strategy follows. Registered in `577ecf9`, before its validation and before any gain was read.

**An exploratory map** (PROTOCOL §10, §16 and §28) with one cell, not a strategy: it adds nothing to the count of strategy trials.

**Question:** every month, half of the money goes to the third of the countries that rose most in a year, and half to the third with the most book value over price. Did that earn more than the same amount in every country between August 2011 and December 2020, the years that the study did not see?

**Why it could:** money moves slowly between countries, and the least wanted ones may pay more for being held. Against it: both effects have been public for decades, country funds make them easy to follow, and cheap shares did badly in much of the world in those years.

**This is not a blind test.** The study and a later article on a similar rule report gains, and general news about those years is known (PROTOCOL §28). The months tested come after the sample of the study.

**Code:** `src/nations.py` at commit `bda1391`. If the text and that code disagree, the code is the rule.

**Data and rule:** PROTOCOL §28, without changes. Twenty countries of the French library, 113 months, in dollars, seven countries in each third.

**Null hypothesis:** the mean monthly return of the book, less that of the same amount in every country, is zero.

**Test:** two-sided at 0.05. The p-value is the larger of two, 10,000 times each, seed 0: bootstrap by calendar months, and the same table of positions with its countries exchanged at random.

**Answers,** all of them needed:

1. **It exists:** p of 0.05 or less, with a positive gain.
2. **It is stable:** positive in six of the nine complete years, 2012 to 2020.
3. **It does not come from one place or moment:** positive without each country in turn, without its three best months, and carried out one month later.
4. **It pays:** the gain is above 0.35 % a year, the cost of European funds of one country.

**Power:** 86 % with the assumed 2.5 points a year, two thirds of the published figure, and 63 % if half of it is left. The map sees 80 % of the time a gain of 2.3 points or more. If nothing is seen, a smaller one remains possible, and it could pay.

**Validation, after this entry and before the run:** 2,000 random books with the same turnover, by `python -m src.nations random`. At most 5.8 % may have p below 0.05, and at most 12 % with the bootstrap alone. If it fails, H31 is not run and the validation is not repeated.

**Described as well,** deciding nothing: each signal alone; in local currency; each half of the period; each year; only the countries with a fund; and January 1978 to July 2011, which checks that the rule is a good copy of the study. The copy is good if each signal earns at least half of its published figure, 4.6 and 2.8 points. If it is not, that is said next to the result.

**What follows.** No strategy from this map alone. If every answer is met, value and momentum in countries can enter a later study of a portfolio (PROTOCOL §25). If not, the idea is closed without variants. From January 2021 on nothing is opened here.

**Limits known in advance:**

- Nine years, all but one of them calm, and only seven countries in each third.
- The ratio is up to eighteen months old when it is used. The study renews its price more often.
- The United States is not in the file, so neither the book nor the reference holds it.
- Ireland and New Zealand have no European fund that was found, and twelve countries have an assumed spread.
- The file gives the market of each country, which a fund does not follow exactly, and the library rebuilds its history.

## H32: Chart signals on daily closes say how a sector will do against the others

**Status:** run once; one cell of fourteen meets every answer, `low 60` at 20 sessions, and leaves nothing after costs (27 December 2026; [RESULTS.md](RESULTS.md)). No strategy follows: its power is 0 %. Closed without variants.

**An exploratory map** (PROTOCOL §10, §16 and §29) with fourteen cells, not a strategy: it adds nothing to the count of strategy trials.

**Question:** when one of 49 sectors of the US market makes a new high or low, crosses its 200-day average or completes a classical figure, does it do better or worse than the other sectors in the next 5 and 20 sessions, in July 1926 to December 1999? Is that stable, is it more than momentum, and does it pay its costs?

**Why it could:** many people watch these signals and act on them, and prices may take days to absorb news. Against it: anyone could see them, H17 and H25 found nothing that pays after levels and figures in other markets, and prices of old shares that did not trade every day create false continuity.

**This is not a blind test.** A published study says that buying sectors at their highs earned money in these same years (PROTOCOL §29). The high of 60 sessions is the closest cell to it.

**Code:** `src/charts.py` at commit `498e12e`. If the text and that code disagree, the code is the rule.

**Cells:** the signals of PROTOCOL §29, without changes, traded at the next close.

| Signal | Side | Sessions |
|---|---|---|
| `high 252`, first close above those of a year | For | 5 and 20 |
| `low 252`, first close below those of a year | Against | 5 |
| `high 60` and `low 60`, the same with 60 sessions | For, against | 5 and 20 |
| `average up` and `average down`, crossing the average of 200 | For, against | 5 and 20 |
| `double`, double or triple bottom or top | That of the figure | 5 and 20 |
| `head_shoulders`, in both directions | That of the figure | 5 |

**Null hypothesis,** in each cell: the mean gain of the signals over the other sectors, times the side, is the one that the same signals have on displaced dates, and is zero.

**Test:** two-sided, 10,000 resamples, seed 0. The p-value is the largest of three: bootstrap by calendar months, by quarters, and signals displaced by 252 sessions or more. Benjamini-Hochberg at 0.05 over seventeen candidates; the three not registered count as p = 1.

**Answers,** all of them needed, on the side that the cell shows:

1. **It exists:** a discovery.
2. **It is stable:** the same sign in two thirds of the complete years and of the sectors with 20 signals or more.
3. **It is not a mirage of stale prices:** one more day later, and in 1963-1999 alone, it keeps the sign and at least half of the gain.
4. **It is not only momentum:** against the five cases most alike in past gains, it keeps the sign with p below 0.05 by months, quarters and years.
5. **It pays:** above 26 bp for a round trip.

**Validation, passed before this entry** (`H32.random` in the registry, commit `498e12e`). 2,000 markets whose sessions keep or change side at random:

| | Worst cell | Limit |
|---|---|---|
| p < 0.05, the largest of the three methods | 4.9 % | 5.8 % |
| p < 0.05, bootstraps alone | 5.7 % | 12 % |
| Any discovery in a map | 0.9 % of the maps | 5.8 % |

The test is on the strict side. Without any direction the mean gain of a cell strays from zero by 1.4 bp at most.

**Power,** with 52 bp assumed, twice the cost: from 90 % to 100 %. That figure comes from no study. With just the cost, 26 bp, nine of the fourteen still have 80 % or more, and `high 252` and `double` at 20 sessions about 20 % (DATA §31).

**Not run, for lack of power:** `low 252` at 20 sessions (73 %), `head_shoulders` at 20 (51 %) and `near` (24 %).

**What follows.** A cell with every answer can feed one strategy, trial 10, on 2000-2023, which no map has read. Its power with 12 sectors and all the criteria is computed first, without gains, and it goes on only from 50 %. If no cell has them all, the idea is closed without variants: no other window, horizon, figure or set of sectors. If nothing is seen, the largest gain that the interval admits is published.

**Described as well,** deciding nothing: decades, each side of the figures, without the three best years, without each sector, with 12 sectors instead of 49, with costs of 1.5 times, and without paper and business services, whose prices jump in 1929-1935.

**Limits known in advance:**

- Closes only: no candles, and no high or low of the day. Levels and figures are those of closes with dividends.
- A sector is an average of companies. A signal on a single share may work differently.
- The cost is that of today's sector funds, which did not exist in most of these years.
- Being on the wrong side of a signal is measured against the other sectors; selling short is not costed.
- In `high 252` the cases compared had gained 1.3 points less in the year, so part of the momentum is left in that comparison.
- The library rebuilds its history, and nobody could buy exactly these portfolios on those dates.

## H33: The shape of the last 60 closes says how a sector will do against the others

**Status:** run once; the drawing says something in both cells, but it is mostly momentum and no cell meets every answer (27 December 2026; [RESULTS.md](RESULTS.md)). Closed without variants.

**An exploratory map** (PROTOCOL §10, §16 and §30) with two cells, not a strategy: it adds nothing to the count of strategy trials.

**Question:** does a model that sees only the drawing of the last 60 closes of each sector of the US market, and learns only from earlier years, choose sectors that do better than the others in the next 20 sessions, in January 1937 to December 1999? Is that stable, is it more than momentum, and does it pay its costs?

**Why it could:** a published study found that a network that looks at charts of single stocks earns money, mostly in the first week, and many people trade on what they see in a chart. Against it: anyone could see these drawings, most of what that study earned comes from small shares and short horizons, and H32 found one signal out of fourteen, worth just its cost, in these same sectors.

**This is not a blind test.** The six rules were written before H32 was measured. What they left open was written after it (PROTOCOL §30). H32 says that sectors at their lowest close of 60 sessions do worse afterwards in these same years. The model sees that place in the window, so it could find the same thing again: a discovery here would not be independent of that one.

**Code:** `src/drawing.py` at commit `d581c75`. If the text and that code disagree, the code is the rule.

**Cells:** 49 and 12 sectors, each learning only from its own. The model, the learning, the book and the costs are those of PROTOCOL §30, without changes: every 20 sessions, the third of the sectors with the best score against every sector, 824 periods.

**Null hypothesis,** in each cell: the mean gain of the book over all the sectors is the one that the same positions have on displaced dates, and is zero.

**Test:** two-sided, 10,000 resamples, seed 0. The p-value is the largest of three: bootstrap by periods of 20 sessions, by three periods together, and books displaced by 13 periods or more. Benjamini-Hochberg at 0.05 over the two cells. The interval published is the wider of the two bootstraps.

**Answers,** all of them needed:

1. **It exists:** a discovery.
2. **It is stable:** the same sign in two thirds of the 63 years.
3. **It is not a mirage of stale prices:** the same book held from one more day later, without learning again, and the periods decided in 1963-1999 alone, keep the sign and at least half of the gain.
4. **It is not only momentum:** the book of the score without the gains of the last 20, 60 and 250 sessions keeps the sign, with p below 0.05 in the same test.
5. **It pays:** the gain, with its sign, is above what the book really trades times 13 bp. A negative effect never does.

**Validation, passed before this entry** (`H33.random` in the registry, commit `7767375`). 2,000 maps with the real windows and the futures of other years:

| | Worst book | Limit |
|---|---|---|
| p < 0.05, the largest of the three methods | 4.6 % | 5.8 % |
| p < 0.05, bootstraps alone | 5.5 % | 12 % |
| Any discovery in a map | 3.7 % of the maps | 5.8 % |

**Power,** for a gain of just the cost: 88 % with 49 sectors (13.7 bp a period) and 82 % with 12 (14.3 bp). It is that of a discovery, not of every answer: such a gain would pass the fifth one half of the time.

**What follows.** If a cell has every answer, the rule of one strategy is written and its power computed without gains before anything else. If none has them all, the idea is closed without variants: no other window, horizon, model, penalty, target or set of sectors. The largest gain that the interval admits is published.

**Described as well,** deciding nothing: decades, without the three best years, without each sector, learning again each time, and costs of 1.5 times.

**Limits known in advance:**

- What the model earns is less than what a shape is worth. From planted shapes (DATA §32): one worth 35 bp is found at least 95 % of the time with 49 sectors, but with 12 a head and shoulders of that size only 55 %.
- A shape that worked for only some decades, or that needs more than 60 sessions, or the high and low of the day, or volume, is outside of what this can rule out.
- A sector is an average of companies. The drawing of a single share may work differently.
- The cost is that of today's sector funds, which did not exist in most of these years, and the library rebuilds its history.

## H34: Inside one country, the maturities that pay most and did best beat the others

**Status:** run once; no discovery (27 December 2026; [RESULTS.md](RESULTS.md)). Closed without variants, and no strategy follows. Registered in `55f9964`, after its validation and before any gain was read.

**An exploratory map** (PROTOCOL §10, §16 and §31) with one cell, not a strategy: it adds nothing to the count of strategy trials.

**Question:** in government debt until December 1999, did the maturities that pay most if the curve stays as it is, and those that did best in the last year, earn more than the other maturities of the same country, without a bet on whether rates rise or fall? Is that stable, does it hold when decided a month later, is it more than a fixed position, and does it pay its costs?

**Why it could:** pension funds, insurers and banks need given maturities and may pay too much for them. Two studies report gains in the United States. Against it: one of them does not find momentum in the United Kingdom and finds it weak in Japan, the curves are fits whose errors can look like carry, and few people could trade all these maturities cheaply.

**This is not a blind test.** What was known is listed in PROTOCOL §31. No gain of this rule, nor its sign, was read before this entry.

**Code:** `src/curves.py` at commit `7d8a16f`. If the text and that code disagree, the code is the rule.

**Data and rule:** PROTOCOL §31, without changes. The cell is `half`: the mean of the positions of carry and momentum, in the United Kingdom, Germany and Japan, maturities of 2, 3, 5, 7 and 9 years, each country at 5 % of volatility a year. 315 months, decided from September 1973 to November 1999. `carry` alone stayed at 77 % of power and is only described.

**Null hypothesis:** the mean monthly gain of the three countries together, over their short rates and before costs, is zero.

**Test:** two-sided at 0.05 / 2. The p-value is the larger of two bootstraps, by months and by whole years, 10,000 times each, seed 0. The interval published is that of the method with the larger p-value.

**Answers,** all of them needed:

1. **It exists:** p of 0.025 or less, with a positive gain.
2. **It is stable:** positive in two thirds of the 26 complete years, 1974 to 1999, and in two of the three countries. A month counts in the year in which it is earned.
3. **It holds when decided a month later:** the same sign and at least half of the gain.
4. **It is more than a fixed position:** what the changes around the average positions of each country earn is positive and at least half of the gain.
5. **It pays its costs:** the gain is above 497 bp a year, the cost at the prices of each period.

**Validation, passed before this entry** (`H34.random` in the registry, commit `7d8a16f`). 2,000 maps in which each whole year keeps or changes its sign at random:

| | Result | Limit |
|---|---|---|
| p < 0.05, worst cell | 5.4 % | 12 % |
| p < 0.05, both cells | 5.2 % | 5.8 % |
| Maps with a discovery | 4.1 % | 5.8 % |

**Power:** 87 % for the first answer, with an assumed gain of 465 bp a year, a Sharpe ratio of 0.47 per country. **The assumed gain is below the cost,** so the fifth answer would be met about 41 % of the time even if the effect is there. Neither the rule nor the costs change because of it.

**What follows.** If every answer is met, the rule of a strategy from 2000 on is written, with countries whose maturities have futures, and its power and the money it needs are computed before anything is opened. If not, the idea is closed without variants: no other maturities, windows or countries. From January 2000 on nothing is opened here.

**Described as well,** deciding nothing: carry alone, momentum alone, each country, each decade, without each country, without the three best years, without Japan before 1986, the average positions and what changes around them, costs one and a half times higher and at the prices of 2003, and carry in the United States, which checks the copy of the study. The copy is good with a Sharpe ratio of 0.34 or more. If it is not, that is said next to the result.

**Limits known in advance:**

- The curves are fits, not prices at which anyone could trade. An error of 5 bp that disappears in a month would invent a Sharpe ratio of 0.29 to 0.38 in this cell. The third answer rejects those, but an error that lasts can leave up to 0.15 (DATA §33).
- The old German fits are poor, and Japan enters only in 1981.
- The position is decided and taken at the same prices, those of the last session of the month.
- The cost of each side is assumed equal for all maturities, and is an estimate for years without measured spreads.
- Of the three countries only Germany has futures on several maturities.

## H35: US stocks fall before the end of the month and recover around it, in the years nobody had measured whole

**Status:** run once (27 December 2026; [RESULTS.md](RESULTS.md)). `cycle` meets every answer and `before` none, so it confirms what was known. No strategy follows, for lack of power. Registered in `ef3d83b`, after its validation and before any gain was read.

**An exploratory map** (PROTOCOL §10, §16 and §32) with two cells, not a strategy: it adds nothing to the count of strategy trials.

**Question:** from January 1927 to November 1979, was the mean day of the US stock market around the end of the month better than the mean day of the week before it? Is that stable, are both the fall and the rise there, and is it larger than what a round trip costs today?

**Why it could:** pensions, wages and bills fall due at the end of the month, and those who pay them sell stocks some days before. A study of 1980-2013 reports a fall from T-8 to T-4 and a rise from T-3 to T+3, with T the last session of the month. Against it: payments, funds and the time to deliver a sale were different in these years.

**This is not a blind test.** Two studies had already published, for years that include these, that stocks rise in the last session of a month and the first ones of the next. That bears on `cycle`. The part before the end of the month, `before`, is the new one. No gain of these windows, nor its sign, was read here before this entry.

**Code:** `src/paycycle.py` at commit `ca6983d`. If the text and that code disagree, the code is the rule.

**Data and rule:** PROTOCOL §32, without changes. 635 months in 53 years, each with the same weight.

| Cell | Mean day of | less mean day of | Assumed, bp a day | Power |
|---|---|---|---|---|
| `cycle` | T-3 to T+3 | T-8 to T-4 | 9.6 | 95 % |
| `before` | T-3 to T-1 | T-8 to T-4 | 10.5 | 87 % |

**Null hypothesis,** in each cell: the mean difference is zero.

**Test:** two-sided. The p-value is the largest of three methods, 10,000 times each, seed 0: bootstrap by months, bootstrap by whole years, and random dates, which move T back 0 to 20 sessions. Benjamini-Hochberg at 0.05 over the two cells. The interval published is that of whole years.

**Answers,** all of them needed, for each cell:

1. **It exists:** a discovery with a positive difference.
2. **It is stable:** positive in two thirds of the 53 years, which is 36, and in both 1927-1952 and 1953-1979.
3. **Both parts are there:** the mean day of the fall is below the other days, and the mean day of the rise above them.
4. **It pays:** what the days of the rise gain over as many average days is more than 3.1 bp a month.

**Validation, passed before this entry** (`H35.random` in the registry, code `ca6983d`). 2,000 maps of each kind:

| | Random signs by year | Made-up markets | Limit |
|---|---|---|---|
| p < 0.05, `cycle` | 1.5 % | 3.7 % | 12 % |
| p < 0.05, `before` | 2.9 % | 3.7 % | 12 % |
| Maps with a discovery | 1.6 % | 3.3 % | 5.8 % |
| Largest mean gain, bp a day | 0.06 | 0.05 | 0.5 |

False alarms are well below 5 %, because the largest of three p-values decides: the test is strict, not loose.

**If the assumed effect is there,** every answer would be met 72 % of the time in `cycle` and 62 % in `before`. Failing only the second would not show that the effect is unstable.

**What follows.** If a cell meets every answer, that says that the effect existed, not that it is alive. The power of a strategy in the years and regions still sealed is then computed, without opening them, assuming two thirds and one third of the published figure. If `cycle` alone meets them, it adds little to what was known, and that is said. If neither does, the idea is closed without other windows or markets.

**Described as well,** deciding nothing. By the code: the first days alone, T on a Friday, months with and without Saturdays, decades, the difference in units of volatility, windows moved with the time to deliver, and the copy of the study in 1995-2013, good if both figures are within 10 bp. Afterwards, to try to break it: without the three best months and the three best years, without 1929-1933, every window one session earlier and one later, the fall and the rise apart, and the main figure computed again from the original file without this code.

---

## H36: Japanese government bonds fall before their auctions and recover after them

**Status:** run once (27 December 2026; [RESULTS.md](RESULTS.md)). It meets every answer: the effect existed. No strategy follows, because with the one contract known to be cheap enough little is left after costs since 2010. Registered in `5ef682b`, after its validation and before any gain was read.

**An exploratory map** (PROTOCOL §10, §16 and §33) with one cell, not a strategy: it adds nothing to the count of strategy trials.

**Question:** from April 1989 to December 2020, did Japanese government bonds gain more in the five sessions after an auction of their maturity than in the five before it? Is that stable, are both the fall and the recovery there, and is it larger than what trading it costs?

**Why it could:** dealers who must bid sell some days before to make room, and prices recover once the new debt is placed. It was published for the United States in 1980-2008. Against it: in Germany others found little or nothing, and from 2013 the Bank of Japan bought most of what was sold.

**What had been seen:** the figures published for other countries, the calendar of auctions, and noise, costs and power without any mean. No gain around an auction, nor its sign, was read here before this entry. The end of the sample was chosen with the power of four ends in view.

**Code:** `src/auctions.py` at commit `183472a`. If the text and that code disagree, the code is the rule.

**Data and rule:** PROTOCOL §33, without changes. 1,058 auctions of 5, 10, 20 and 30 years, each with the yield of its maturity and the same weight.

| Cell | Gain of | less gain of | Unit | Assumed | Power |
|---|---|---|---|---|---|
| `japan` | the five sessions after the auction | the five that end on its day | previous daily volatility times the square root of 10 | 0.12 | 93 % by the formula, 87 % through the whole test |

**Null hypothesis:** the mean difference is zero.

**Test:** two-sided at 0.05. The p-value is the largest of three methods, 10,000 times each, seed 0: bootstrap by months, bootstrap by whole years, and random dates that respect the time of the month. The interval published is that of whole years.

**Answers,** all of them needed:

1. **It exists:** p below 0.05 with a positive effect.
2. **It is stable:** positive in two thirds of the 32 years, which is 22, and in both 1989-2004 and 2005-2020.
3. **Both parts are there:** the mean day of the five before is below the other days, and the mean day of the five after is above them.
4. **It pays:** the effect is larger than four orders per auction, 0.116 on average in the same unit.

**Validation, passed before this entry** (`H36.random` in the registry, code `5bec1f0`). 2,000 maps of each kind:

| | Random signs by year | Made-up markets | Limit |
|---|---|---|---|
| p < 0.05 | 2.4 % | 1.5 % | 5.8 % |
| Mean effect | 0.0002 | -0.0034 | 0.005 either way |

The largest of three p-values decides, so false alarms are below 5 %: the test is strict, not loose.

**If the assumed effect is there,** every answer would be met 62 % of the time at most. The likeliest good outcome is an effect that does not pay. Failing only the second answer would not show that the effect is unstable.

**What follows.** If every answer is met, that says that the effect existed, not that it is alive. A strategy is proposed only if the effect since 2010 is also clearly above its cost in those years: the lower end of its interval by years above the cost. If it exists and does not pay, the volatility from which it would pay is given, and whether it could be a piece of a book of several effects. If it does not exist, the idea is closed without other windows, maturities or countries.

**Described as well,** deciding nothing. By the code: each maturity, decades, the periods of PROTOCOL §33, the day of the auction counted as after, random dates of the two years around, and German ten-year bonds. Afterwards, to try to break it:

- without the three best months and the three best years, those with the largest sum of gains;
- without each maturity;
- without the auctions in the first five or the last five sessions of a month;
- every window one session earlier and one later;
- the fall and the recovery apart, against the other days;
- since 2010, against the cost of those years;
- the main figure computed again from the original files without this code.

---

## H37: The forecasts of a market commentator come true more often than the same bets on ordinary days

**Status:** run once (28 December 2026; [RESULTS.md](RESULTS.md)). No better than chance: 50.8 % right against 51.4 %. Closed. Registered in `e6213a7`, before any price of its assets was opened for it.

**One question** (PROTOCOL §18), about a person's forecasts and not a strategy: it adds nothing to the count of strategy trials.

**Question:** of the forecasts with a term, from 2021 to March 2026, did more come true than the same bet would have won on a day with similar volatility? And is it more than following the trend of the last four weeks?

**Why it could:** a reader of charts may see something that rules do not. Against it: H1 to H4, H17, H24 and H25 found nothing in the usual pieces of technical analysis, and the prior expectation is that it fails.

**What had been seen:** the list, its counts by asset and term, and four rehearsal videos, which are out: four right of seven, with 3.5 expected. The reader of the list may remember what price did on some dates.

**The order is not the usual one.** §18 forbids opening prices before the registration, so the validation and the noise come after this entry and before the score. If the validation fails, the score is not run.

**Data:** five-minute bars of Binance's spot market, all of them before April 2026, checked against their published SHA-256; and for US indices, gold and currencies the bars of DATA §8 up to 17 February 2023, where their research period ends. **Code:** `src/forecasts.py`, committed before this entry. If the text and that code disagree, the code is the rule.

**Corrected before the validation and the score:** the first run of the validation stopped while reading the one inverted pair (ether against ADA), with nothing computed. Its reader was fixed; no rule changed. The first run of the score stopped too, before printing or logging any figure, in the described part without a term: it asked for Brent, which is not among the research markets. That forecast now counts as without a price. The main question has none on Brent.

**The bet.** It starts at the first five-minute bar after publication. Its levels are kept as a fraction of the first price, and a moving average keeps its own path from the same distance. It is placed at the same time of every day since 2021 (every week in markets that close), inside the same history.

**Its chance** is the share won on the 20 % of those days, 50 at least, whose volatility over the previous 28 days ranks nearest. The days include rises and falls of the whole sample, so always saying "up" in a market that rose is not a merit.

**Its chance with the trend** is the same, only among days when the price of 28 days before was on the same side.

**What is scored:** 131 forecasts at most of the 185 with a term.

| Left out before opening prices | Forecasts |
|---|---|
| No free public price: shares of the crypto market, totals of several coins | 30 |
| They end after 31 March 2026, or in a sealed period of the other markets | 24 |

Those whose condition is not met, whose level had been passed, or without enough history are also left out, and counted. Two details that §18 left open: the list does not say from which side a level is touched, so it is the side where price is, and a level within 0.1 % of price counts as passed; and a condition "if this week it does not break" ends on that Sunday.

**Measure:** right (1) or wrong (0) less its chance, averaged over the forecasts, each with the same weight.

**Null hypothesis:** the mean is zero.

**Test:** two-sided at 0.05. The p-value is the largest of three methods: bootstrap by calendar quarters of publication, 10,000 times; 2,000 maps in which the forecasts of each half-year move together to other weeks; and all of them moved by the same number of weeks, every number. Seed 0. The interval published is that of quarters, because many forecasts overlap.

**Answers,** all of them needed:

1. **It beats chance:** p below 0.05 with a positive mean.
2. **It adds to the trend:** the same against the chance with the trend.
3. **It is stable:** positive in 2021-2023 and in 2024-2026.

**Validation, before the score** (`H37.random`): on the 2,000 maps of moved dates, p below 0.05 in 5.8 % at most, and a mean within one point of zero, for both chances. It also gives the noise, and so the smallest advantage that can be seen 80 % of the time.

**What it can see.** With 131 forecasts and no overlap, the error would be about 4 points, and an advantage of 12 points would be seen 80 % of the time. With overlap, more is needed. A small ability cannot be ruled out, and the upper end of the interval says how large it could be.

**What follows.** If every answer is met, a confirmation is proposed with the forecasts published from now on, written down before their terms end. If not, the line is closed: no other terms, levels, assets or subsets. It says nothing of the rules taught in the videos, which are measured apart.

**Described as well,** deciding nothing: by asset (Bitcoin, ether against Bitcoin, other coins, other markets), by kind (direction, level, range), by term (his own, or a phrase with the term of the rule), by how sure he sounded, by side, by whether they go with the trend, and by half of the sample; one voice per video; without the best three quarters; and the forecasts without a term, with 28 days by the rule.

---

## H38: A reader of charts picks entries better than chance on 200 charts without name or date

**Status:** registered on 28 December 2026, before the first answer. Not scored.

**One question** (PROTOCOL §36), about a person and not a strategy: it adds nothing to the count of strategy trials.

**Question:** shown a moment of an unknown market, does a person who reads charts choose the side, the stop and the objective better than random entries on the same charts?

**Why it could:** an eye may weigh things together that fixed rules measure one by one. **Against it:** H1 to H4, H14 to H17, H24, H25, H32 and H39 found nothing that pays in the usual pieces of technical analysis, and H37 that a commentator's forecasts come true as often as chance. The prior expectation is `cannot be known` or no sign of it.

**The rules are those of §36, unchanged:** the 200 charts, the trade, the control, the score, the three answers and the limit of 60 days. **Code:** `src/exam.py` at commit `304df7b`. If the text and that code disagree, the code is the rule. Moments and figures are in DATA §36.

**One detail is stricter than §36:** what came after a chart is not shown when its answer is saved, but only when the 200 are in. Coins, and some currencies, move together, so the end of one chart could give away another.

**Null hypothesis:** the mean result of the trades less that of their controls is zero or less. **Test:** one-sided at 0.05, bootstrap by calendar months, 10,000 resamples.

**Validation, passed before this entry** (`exam.random`, commit `fb6cf42`): 3.0 % of false alarms with readers who answer at random, with a limit of 5.8 %.

**What it can see.** With 100 trades, an advantage of 0.35 R 80 % of the time: 45 % of hits with an objective of twice the risk, where chance gives 33 %. With fewer than 50 trades there is no answer.

**What follows.** It is scored once, after the last chart. A good score asks for a second exam on later data, and is not a strategy. Notes and lines drawn by the reader are kept apart from the answers and decide nothing.

## H39: The rules a market commentator teaches enter better than chance, or their exits add something

**Status:** run once; one entry of 160 with the three answers, by a margin that costs may erase, and no exit of 134 (28 December 2026; [RESULTS.md](RESULTS.md)).

**An exploratory map** (PROTOCOL §10 and §38), not a strategy: it adds nothing to the count of strategy trials. Its cells, 160 entries and 138 exits, are reported next to any strategy built on it. H38 is kept for the blind exam (PROTOCOL §36).

**Questions,** in each cell: do the entries of the rule beat random entries with the same stop, objective, limit and management? Apart from that, does its exit beat holding the same entries for the same time? Is it stable, and does it pay its costs?

**Evidence for:** the source reports gains for some of these rules, with no way to check them, and Brock, Lakonishok and LeBaron (1992) found gains after averages and breaks of ranges in old US stocks. **Evidence against:** H1 to H4, H14 to H17, H24, H25 and H32 found nothing that pays in the same kinds of rule, and H37 that the forecasts of the
source come true as often as chance. For exits, a price without direction gives any of them a gain of zero before costs. The prior expectation is that a few entries differ from chance by less than their cost and that no exit pays.

**Code:** `src/taught.py`, `src/taught_rules.py` and `src/taught_map.py` at commit `0b456bf`. If the text and that code disagree, the code is the rule.

**Markets and periods:** the cuts of PROTOCOL §16, as in H25: currencies 2003-2014, indices 2011-2014, gold and silver 2010-2014, crypto February 2020 to 2022, and US stocks 1926-1974. Everything later stays unread, and no hold-out is opened. Many rules were taught with results from 2014 to 2024, so for them these are other years.

**Null hypothesis,** in each cell: the mean difference is zero. **Test:** two-sided, with the error by calendar months or the spread of the random maps, whichever is larger, and Benjamini-Hochberg at 0.05 in each family.

**Answers:** it differs, it is stable (2/3 of the complete years, or half-years, and of the markets with 20 signals), and it pays (the difference and the gross mean of the trades are both larger than the mean cost). An entry that differs has to give the three to be of use, in the direction taught or against it.

**Validation, passed before this entry** (`H39.random`, commit `0b456bf`), on 200 maps in which every signal becomes one of its random entries, at the same shift in every market:

| | Entries | Exits | Limit |
|---|---|---|---|
| Cells that enter | 160 | 138 | |
| p < 0.05, all cells | 3.5% | 3.4% | 7.5 % |
| Maps with a discovery | 2.0% | 1.0% | 7.5 % |

The worst cell that enters rejects 8.0% of the time, with a limit of 12 %. False alarms are under 5 % because the error never goes below either of its two estimates, so the test is a little strict.

**Signals of each rule,** one position at a time. In bold, the entries that enter: 80 % of power for 0.2 R at a level of 0.05 / 300. The rest cannot be known with this part of the data.

| Rule | Crypto | Currencies | Indices | Metals | Stocks | Exits that enter |
|---|---|---|---|---|---|---|
| `adx_filter` | 11,440 | **27,223** | 7,457 | 3,247 |  | crypto, currencies, indices, metals |
| `arrival_speed` | **13,312** | **34,433** | **10,705** | **4,009** |  | None |
| `asian_range` |  | 1,430 |  |  |  | None |
| `band30_rsi13` | 1,354 | **3,127** | 620 | 408 |  | currencies |
| `bat_pattern` | 148 | 263 | 66 | 25 |  | None |
| `bitcoin_band` | 171 |  |  |  |  | None |
| `bnb_trend` | 14 |  |  |  |  | None |
| `candle_at_ema50` | **4,024** | **6,503** | **1,309** | 467 |  | crypto, currencies |
| `candle_range_theory` |  | 1,771 | 936 | 378 |  | None |
| `close_sequence a` | **26,483** | **55,014** | **15,145** | **6,769** |  | None |
| `close_sequence b` | **12,030** | **27,677** | **8,872** | **3,501** |  | None |
| `close_sequence c` | **6,627** | **16,213** | **5,028** | **1,787** |  | None |
| `close_sequence d` | **7,362** | **13,027** | **3,258** | **1,693** |  | None |
| `confirmed_break` | **15,552** | **34,388** | **9,020** | **4,101** |  | crypto, currencies, indices, metals |
| `confluence` | **18,007** | **28,303** | **6,903** | **3,141** |  | crypto, currencies, indices, metals |
| `crossed_average_filter` | 11,440 | **27,178** | 7,383 | 3,226 |  | crypto, currencies, indices, metals |
| `currency_strength` |  | 2,241 |  |  |  | None |
| `deep_fall` | 39 |  |  |  |  | None |
| `diagonal_and_swing` | **8,059** | **17,735** | **4,476** | **2,223** |  | crypto, currencies, indices, metals |
| `diagonal_break` | **10,869** | **23,633** | **4,244** | **2,861** |  | crypto, currencies, indices, metals |
| `diagonal_touch` | 1,839 | **4,164** | 1,106 | 407 |  | currencies |
| `ema50_filter` | 11,440 | **27,223** | 7,457 | 3,247 |  | crypto, currencies, indices, metals |
| `ema70_band` |  | 623 |  |  |  | None |
| `engulfing_at_zone` | **21,758** | **38,913** | **10,310** | 3,691 |  | crypto, currencies, indices, metals |
| `evening_sweep_euro` |  | **2,907** |  |  |  | currencies |
| `evening_sweep_gold` |  |  |  | 570 |  | None |
| `exhaustion` | **7,432** | **15,224** | **3,813** | **1,991** |  | crypto, currencies, indices, metals |
| `failed_break` | **11,900** | **17,251** | **4,181** | **1,877** |  | crypto, currencies, indices, metals |
| `fear_peak` | 1,645 | **6,347** | 1,627 | 445 |  | currencies |
| `fib_cluster` | **17,213** | **30,967** | **7,455** | **3,901** |  | None |
| `fib_reclaim` | 255 | 517 | 85 | 65 |  | None |
| `fib_resume` | **8,059** | **13,664** | **3,246** | **1,604** |  | crypto, currencies, indices, metals |
| `fib_time` | **17,029** | **36,462** | **10,990** | **4,441** |  | crypto, currencies, indices, metals |
| `figure_at_zone` | 3,383 | **7,327** |  |  |  | crypto, currencies |
| `four_candle_steps` | 918 | **2,149** | 697 | 241 |  | None |
| `friday_extreme` |  | **1,178** | **426** | **120** |  | None |
| `gap_return` | **2,801** | **4,605** | 1,133 | 438 |  | currencies |
| `gold_80_280` |  |  |  | **1,509** |  | metals |
| `gold_friday` |  |  |  | **257** |  | None |
| `golden_zone` | **5,563** | **8,086** | **1,850** | 513 |  | None |
| `heikin_doji` | 468 | **1,245** | 263 | 134 |  | None |
| `heikin_smooth` | **8,697** | **18,739** | **4,857** | **2,226** |  | crypto, currencies, indices, metals |
| `impulse_macd` | 1,931 | **4,587** | 1,280 | 518 |  | currencies |
| `index_divergence` |  |  | 441 |  |  | None |
| `inside_break` | 1,311 | **2,976** | 802 | 342 |  | currencies |
| `inside_retest` | **4,071** | **8,616** | **2,720** | **856** |  | crypto, currencies, indices |
| `kicker` |  | 10 | 5 | 1 |  | None |
| `last_red_box` | **3,255** | **6,107** | 1,447 | 638 |  | currencies |
| `macd_3_10` | **1,730** | **2,927** | **587** | **375** |  | crypto, currencies, indices |
| `macd_divergence` | 1,347 | **3,146** | 787 | 396 |  | currencies |
| `macd_ema100` | **5,333** | **11,428** | **2,887** | **1,243** |  | currencies |
| `many_touches` | **13,312** | **34,437** | **10,706** | 4,009 |  | None |
| `month_end` |  |  |  |  | 582 | None |
| `month_start` |  |  |  |  | 382 | None |
| `moon` | 644 |  |  |  | 1,198 | crypto |
| `opening_range` |  |  | **1,892** |  |  | indices |
| `order_block` | **10,366** | **23,815** | **5,991** | **2,496** |  | crypto, currencies, indices, metals |
| `pound_inflation` |  | **470** |  |  |  | currencies |
| `pullback_20_200` | 4,009 | **9,680** | 2,571 | 1,053 |  | currencies |
| `quiet_break` | 8,646 | **20,165** | 5,530 | 2,455 |  | crypto, currencies, indices, metals |
| `range_close_outside` | **20,678** | **46,979** | **15,199** | **5,692** |  | None |
| `range_sweep` |  | **26,356** |  |  |  | currencies |
| `range_wick_outside` | **15,626** | **29,554** | **7,457** | **3,659** |  | crypto, currencies, indices, metals |
| `rejected_extreme` | **6,444** | **10,247** | **2,204** | 653 |  | None |
| `rsi25_sma185` |  | 21 |  |  |  | None |
| `rsi3_adx5` | **24,619** | **33,402** | **8,933** | **782** |  | crypto |
| `rsi_21_30` | 2,844 | **6,014** | 1,190 | 432 |  | currencies |
| `rsi_50` | 1,298 | **3,270** | 670 | 391 |  | currencies |
| `rsi_at_zone` | 822 | **1,586** | 457 | 159 |  | None |
| `rsi_far_from_ema` | 3,978 | **9,573** | 2,783 | 1,178 |  | crypto, currencies, indices |
| `six_percent_away` | **380** |  |  |  |  | None |
| `smaller_frame` | 2,807 | 6,984 | 1,471 | 611 |  | None |
| `spread_volume` | **36,479** |  |  |  |  | None |
| `strong_pause` | 93 |  |  |  |  | None |
| `sweep_and_gap` |  | 9,449 | **1,452** | 684 |  | None |
| `ten_oclock_gap` |  |  | 515 |  |  | None |
| `three_averages` |  | **3,124** | **1,227** |  |  | currencies |
| `three_falls` |  |  |  |  | 378 | None |
| `three_sigma_band` | **2,728** | **4,602** | 798 | 748 |  | crypto, currencies |
| `tired_trend` | 5,109 | **13,497** | 4,115 | 1,557 |  | None |
| `turn_and_candle` | **13,334** | **22,526** | **5,227** | **2,326** |  | crypto, currencies, indices, metals |
| `turtles` | 269 | 672 |  | 68 |  | None |
| `valid_pullback` | 5,654 | **12,822** | 3,355 | 1,626 |  | crypto, currencies, indices, metals |
| `value_area` | **6,201** |  |  |  |  | None |
| `volume_break` | **15,651** |  |  |  |  | crypto |
| `vwap_band` | **67,969** |  |  |  |  | crypto |
| `vwap_ema9` | **35,733** |  |  |  |  | crypto |
| `vwap_pullback` | **36,313** |  |  |  |  | crypto |
| `week_open_sweep` | 1,267 | **2,884** | 818 | 305 |  | None |
| `weekly_boxes` |  |  |  |  | 29 | None |
| `yesterday_break` | **7,492** | **18,439** | **6,400** | **2,151** |  | crypto, currencies, indices, metals |
| `yesterday_fade` | **3,619** | **9,239** | 1,371 | **1,094** |  | crypto, currencies, metals |
| `management: add half at 1 R` | **8,490** | **19,450** | **5,318** | **2,359** |  | crypto, currencies, indices, metals |
| `management: exit at the EMA of 20` | **8,490** | **19,450** | **5,318** | **2,359** |  | crypto, currencies, indices, metals |
| `management: exit at the EMA of 50` | **8,490** | **19,450** | **5,318** | **2,359** |  | crypto, currencies, indices, metals |
| `management: stop to the entry at 1 R` | **8,490** | **19,450** | **5,318** | **2,359** |  | crypto, currencies, indices, metals |
| `management: three quarters at 1 R` | **8,490** | **19,450** | **5,318** | **2,359** |  | crypto, currencies, indices, metals |

`bitcoin_band`, `bnb_trend` and `pound_inflation` are run whatever their power, to set them next to what the source reports. Without power they are a description.

**What follows.** A cell with the three answers is first tried to be broken (one market, one year, the three best months, an entry one bar later) and, if it holds, proposed as a strategy on the years left unread. No number, timeframe, market or exit is changed to rescue a cell.

**Limits known in advance:**

- Each rule is one reading of what was taught. Someone who applies it by eye may do something that no rule here holds.
- Random entries may fall on a bar with a signal of the same rule. In the most frequent ones that hides up to a tenth of the effect.
- With 0.2 R assumed, a smaller effect may go unseen in the cells with least signals. Its interval says how large it could be.
- Indices jump at each expiry until 2018 (DATA §8). Trades across one are dropped, but averages and levels computed before still contain the jump.
- In US stocks, the closes of those years hide the path within the day, and dividends are in.

**Described as well,** deciding nothing: hits, gains and holding time of each rule next to what the source reports, each market and year, and for rules that only buy their Sharpe ratio against holding the market.

**Corrected before the run,** with prices made up: `fib_time` counts swings and is not a trade, so its four cells leave the family of exits, which has 134. Nothing real had been read.

---

## H40: The trades that a trader announces earn more than the same ones on other days

**Status:** registered on 1 January 2027, before any price was opened for it. **Stopped the same day, not scored:** its validation gave more false alarms than allowed ([RESULTS.md](RESULTS.md)).

**One question** (PROTOCOL §45), about a person and not a strategy: it adds nothing to the count of strategy trials.

**Question:** do the trades of the closed list (PROTOCOL §42), entered when they are published and held with their first plan, earn more than the same ones opened at the same time of other days in the same coin?

**Why it could:** these are real decisions with a stop and an objective, by someone who chooses the coin, the side and the moment by eye, and may weigh things that fixed rules miss. **Against it:** H37 and H39 found nothing in the forecasts and the rules of another commentator, and H1 to H4, H14 to H17, H24, H25 and H32 nothing that pays in the usual pieces of technical analysis. The prior expectation is `cannot be known` or no sign of it.

**The rules are those of §45, unchanged.** What it left to the power on made-up prices (DATA §45) is now fixed: **every trade weighs the same and the blocks are calendar quarters.** Code: `src/announced.py` at commit `d267452`. If the text and that code disagree, the code is the rule.

**Trades:** 371 at most of the 544, in 154 positions. The market's price and the history of each coin may leave out more, and they are counted.

**Null hypothesis:** the mean result of the trades less that of their controls is zero. **Test:** two-sided at 0.05, `stats.bootstrap_t` by quarters, 10,000 resamples, seed 400.

**Answers:** `better than chance`, `worse than chance`, `no sign of it` or `cannot be known`, as §45 defines them. If better, it is useful only with the four conditions of §45: it beats the second control, it holds in two thirds of the quarters and without the coin with most trades, and it pays.

**Validation, before the score** (`H40.random`): the trades of each half-year moved together, until `stats.sequential` decides between 5 % and 7.5 % of false alarms. If it does not pass, the score is not run.

**What it can see.** An advantage of 0.46 R for each trade 80 % of the time, and one of 0.2 R 21 % of the time. So a moderate ability would most likely end in `cannot be known`. This is accepted beforehand.

**What had been seen:** the messages and charts, which show the price until each publication, and the traders' own later remarks in the threads that were read. No price after a publication has been opened. The reader may remember what some of those markets did.

**What follows.** If the answer is `better than chance` and it is useful, a confirmation is proposed with the messages from April 2026 on, which have not been read. If not, the line is closed: no other exits, limits, coins or subsets. Each cut described in §45 decides nothing.

## H40.b: The same trades, with chance measured on other dates

**Status:** registered on 2 January 2027, after H40 stopped at its validation and before any trade was scored on its own dates. **Run the same day: `cannot be known`,** −0.24 R (−0.59 to 0.24), p = 0.29. Closed ([RESULTS.md](RESULTS.md)).

**A variant by exception** (PROTOCOL §47). H40 failed its validation, which usually closes a line. The owner of the project allows one variant because no result has been seen, not even its sign. It is still one question about a person: it adds nothing to the count of strategy trials.

**Question:** the one of H40. Do the trades of the closed list, entered when they are published and held with their first plan, earn more than the same ones opened at the same time of other days in the same coin?

**What changes:** the p-value and the interval come from 10,000 maps in which the trades of each half-year move together to other weeks. **The comparison is the mean of the trades divided by its error between quarters, against the same figure in each map,** chosen by the rule of §47 on 1,000 markets made with real prices without their direction (DATA §47). Everything else is as in H40. Code: `src/announced.py` at commit `7f63c93`. If the text and that code disagree, the code is the rule.

**Trades:** 349, in 144 positions and 16 quarters.

**Null hypothesis:** the trades do not earn more or less than on other dates. **Test:** two-sided at 0.05, seed 400.

**Answers:** `better than chance`, `worse than chance`, `no sign of it` or `cannot be known`, as in §45. The estimate and its intervals of 95 % and 80 % are given first. If better, it is useful only with the four conditions of §45.

**Validation, before the score** (`H40.b.random`): other markets without direction, until `stats.sequential` decides between 5 % and 7.5 % of false alarms. If it does not pass, the score is not run and the line is closed.

**What it can see:** an advantage of 0.38 R for each trade 80 % of the time, one of 0.3 R 61 % and one of 0.2 R 33 %. A moderate ability would most likely end in `cannot be known`. This is accepted beforehand.

**What had been seen:** what H40 says, and its validation: false alarms, mean and noise of maps on other dates. Nothing about the trades on their own ones.

**What follows.** If the answer is `better than chance` and it is useful, a confirmation is proposed with the messages from April 2026 on, which have not been read. If not, the line is closed: no other ways to measure chance, exits, limits, coins or subsets.
