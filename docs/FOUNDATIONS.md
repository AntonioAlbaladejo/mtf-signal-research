# Project foundations

**Date:** 17 October 2026 · **Status:** phase 0 (foundations).
**Related:** [PROTOCOL.md](PROTOCOL.md) (research rules) · [HYPOTHESES.md](HYPOTHESES.md)
(pre-registration).

This document fixes **what** is built and **why**. The rules for **how** research is done live in
PROTOCOL.md and take precedence: if anything here conflicts with the protocol, the protocol wins.

---

## 1. Purpose

A research platform for systematic trading of crypto perpetual futures, built around
multi-timeframe decisions, with the order book used as an execution tool.

The goal is to find out, rigorously, whether a robust long-term edge exists for systematic trading,
and to explore new research avenues along the way. **Profitability is a hypothesis, not a premise.**
If after phase 3 nothing beats a cost-adjusted random baseline, that is the result, and it is
documented as such. A methodology that explains why most strategies fail is worth more than an
equity curve nobody can audit.

## 2. Decisions

| # | Decision | Rationale |
|---|---|---|
| D-01 | **Profitability is tested, never assumed** | Every claim is net of costs, measured against a matched null, with every trial counted (PROTOCOL). |
| D-02 | **Live trading is gated** | Paper trading or testnet comes first, with acceptance criteria written *before* it starts. Minimal capital follows only if those criteria are met. |
| D-03 | **The data chooses the horizon** | Intraday (1-8 h holding) and swing (1-5 days) are both candidates. The horizon is a registered hyperparameter, compared at equal risk and selected on validation data (PROTOCOL §3, §8). |
| D-04 | **Execution venue: Hyperliquid perpetuals** | Open API with every order primitive needed (§6), and lower base fees than the large centralised venues. |
| D-05 | **Hybrid data** | Signals are researched on years of Binance USDⓈ-M history, covering several market regimes. Execution and costs are modelled on Hyperliquid. The price gap between the two venues is measured, not assumed. |
| D-06 | **Universe: top 10 by liquidity, point-in-time** | Enough events for statistical power without dropping into thin order books. Point-in-time membership avoids survivorship bias. |
| D-07 | **In-house backtester, built in phases** | A vectorised research layer (Polars/NumPy) comes first; most research happens there. The event-driven layer (NautilusTrader or an in-house C++ engine) is chosen when execution research starts. |
| D-08 | **Research runs locally; no own order-book recording** | Decided in phase 1, against the measured archive: Hyperliquid stores a 20-level snapshot every ≈5.4 s since April 2023. That is enough for spread and slippage modelling. Trades with their aggressor side are archived too (§7), and they are sampled for maker-fill studies in phase 5. No cloud compute is needed. The only cloud cost is the requester-pays download, a few euros at most. |
| D-09 | **Public repository from day one** | Commit timestamps are the evidence of pre-registration (PROTOCOL §1). If something ever works, its parameters live outside the repository. |
| D-10 | **Broad research agenda, with classical TA first** | The agenda (§4) spans trend, derivatives positioning, volatility, cross-section, microstructure and ML. Classical TA goes first because it can be defined precisely, is widely used, is rarely tested against proper nulls, and exercises the whole pipeline (causality, nulls, multiple testing). |
| D-11 | **Stack:** Python 3.12, uv, Polars, Parquet, pytest, ruff | Columnar and fast enough for several years of 1-minute data. Other libraries are added only when code needs them. |
| D-12 | **Language:** English for everything in the repository | |
| D-13 | **Equity indices follow crypto, under their own rules** | Decided on 23 December 2026: 5.7 years of crypto detect only large advantages, and an index has a century of history. Data, hold-out, costs and criteria are fixed in [INDICES.md](INDICES.md) before any test. The strategy count continues from crypto. |
| D-14 | **The crypto sample is reopened for one batch only** | Decided on 24 December 2026, after D-13 had closed it to new strategies. The batch is three multi-timeframe price-action strategies (H14-H16), trials 4, 5 and 6, all registered before any of them runs. Each has one position management, chosen beforehand, and a failure gets no variant. Two earlier proposals on this sample, a corrected test of H7 (H7.b) and a book on the age of coins (H12), stay unregistered and do not run. Every trial raises the bar for the next: the statistic of the Sharpe ratio must exceed 1.64 for trial 1, 2.50 for trial 3 and 2.94 for trial 6. |
| D-15 | **Support and resistance: map first, strategies in new markets** | Decided on 25 December 2026. First, one exploratory map measures how price reacts at each type of level against comparable control levels (PROTOCOL §10). The crypto sample is reopened for that map only: this batch tests no strategy on it, and its hold-out stays sealed. Then, at most three strategies are built from the levels that hold, and each is tested only in markets new to the project, whose hold-out is sealed before any return is read. The strategy count is common to every market and continues from 6. A line of work with no power, costs above the plausible effect or unreliable data stops, with the reason in writing. **Outcome:** no level held (H17), so no strategy was built and the data reserved for them stay unread. |
| D-16 | **Liquidity and positioning in crypto: new data on a known period** | Decided on 25 December 2026. Order-book depth, open interest and long/short ratios have not been used by any test, so the crypto sample is reopened for them, strategies included. The period itself is known, so nothing here is treated as unseen: every strategy counts as a trial, continues the common count from 6 and raises the bar. The hold-out stays sealed until a hypothesis meets every criterion. PROTOCOL §10 applies in full, so the study that measures the effects must leave part of the sample unread for the strategies built on it. **Outcome:** one signal of four held (H18, crowded accounts). No strategy was registered on it: the year left unread would confirm a gain like the measured one only 6 % of the time, so it stays unread, as does the hold-out. |
| D-17 | **Small published effects are tested together, in one trial** | Decided on 25 December 2026. An advantage with a Sharpe ratio of 0.4 to 0.6 cannot be confirmed alone, and every trial raises the bar. Effects from published work, with different causes, are therefore held at equal risk in a single registered portfolio, with no weights chosen from results. The candidates were pension rebalancing, currency fixings and VIX futures. The fixings were dropped before any test, because at two thirds of their published size they do not cover the spread ([DATA.md](DATA.md) §10). The other two share one hold-out and trade under [INDICES.md](INDICES.md) §10. **Outcome:** H20, rejected before the hold-out ([RESULTS.md](RESULTS.md)). |
| D-18 | **Month-end buying of government bonds: not registered** | Decided on 25 December 2026. The effect is published for the United States, and official yields of six countries were prepared to test it as strategy number 9. The rule was fixed first: at two thirds of the published Sharpe ratio, the criteria have to be met at least half of the time. Canada and Sweden drop out on costs, and the other four reach 39 % ([DATA.md](DATA.md) §11). No return of a month end was read, so the line can be reopened with a stronger reason to expect the effect outside the United States. |
| D-19 | **Trend and carry outside crypto: not registered** | Decided on 25 December 2026. Two published premia, held in one book of 19 currencies, bonds, stock indices and energies, were prepared as strategy number 9, under the rule of D-18: at two thirds of the published effect, the criteria have to be met at least half of the time. The figure is 48.7 %, and lower under most of the doubts examined. The book also needs about 500,000 dollars in futures, and the financing of contracts for difference would take most of the expected gain ([DATA.md](DATA.md) §12). No gain was read, so the line can be reopened with new evidence on the size of the effect or on costs, not by loosening a criterion. |
| D-20 | **Stock perpetuals at weekends: closed without a test** | Decided on 25 December 2026. Perpetuals on US stocks trade while the stock market is closed, and may overshoot. Data of both venues, costs and a rule for strategy number 9 were prepared, and PROTOCOL §11 sets the criteria of a market without a complete year. If a third of the move were undone, the criteria would be met 46 % of the time, under the half required. The limit is the number of closures, 27, so time can fix what other ideas could not. Reopening it needed more closures. **Closed on 29 December 2026:** a public archive of order books gave fourteen more and the slippage of each, over three times the one assumed, and the power falls to 0 % ([DATA.md](DATA.md) §13). |
| D-21 | **Weekend gaps in currencies: tested and rejected** | Decided on 25 December 2026. Seven currencies reopen on Sunday with few dealers, and the jump may be partly undone. The rule, the costs and the criteria were fixed before the power was computed (PROTOCOL §12). If a third of the gap were undone, the criteria would be met 64 % of the time, over the half required, so it became strategy number 9 ([DATA.md](DATA.md) §14). **Outcome:** H21, rejected before the hold-out ([RESULTS.md](RESULTS.md)). Gaps were not undone at all: prices moved 9 % further away, and the rule lost money even before costs. No variant with other hours, thresholds or the opposite sign is opened. The stock weekends of D-20 rest on the same reason, so their assumed third is now less credible. |
| D-22 | **Stock indices bought at a low close: not registered** | Decided on 25 December 2026. An index that closes near the low of its session tends to recover the next day, by about 17 bp over holding it in published figures for 2013-2026. Eight indices were prepared for strategy number 10. The rule, the costs that decide and an assumed 10 bp were committed first (PROTOCOL §13). With them, every criterion would be met 8 % of the time, and 63 % even without costs, against the half required ([DATA.md](DATA.md) §15). What limits it is the comparison with holding the same indices. What follows a low close was not read, so the line can be reopened with new evidence that the effect is over 13 bp in the indices themselves, not with another threshold or cheaper costs. |
| D-23 | **Choosing countries once a year: not registered** | Decided on 25 December 2026. The idea was to hold the stocks and the bonds of the best-ranked third of countries, on annual returns since 1870. An annual figure can be a year-end price or a yearly average, and an average creates false persistence. The rule for accepting each stretch was committed first ([DATA.md](DATA.md) §16). By it, at least 8 countries have a dated return in both stocks and bonds in 27 of the 120 years to 1989, against the 80 required, and in 55 even if every measured rejection were wrong. No signal was computed and 1990-2020 was not opened. It can be reopened with monthly bond yields from before 1910 for at least four more countries and ten more dated years of stocks, not with other thresholds. |
| D-24 | **Japanese payment days in the dollar against the yen: the effect exists, and no strategy follows** | Decided on 25 December 2026. Importers buy dollars at the 9:55 fixing in Tokyo on days 5, 10, 15, 20, 25 and 30. The calendar, the hours and the thresholds were committed before any figure ([DATA.md](DATA.md) §17). At two thirds of the published effect, the map of 2003-2014 would find it 88 % of the time (80 % required), and the measured cost is 2.33 bp per payment day against 4.93 bp. A strategy is much harder: at that same effect, 2015-2023 would confirm it about 18 % of the time, and the map would have to measure about 9 bp, more than published, for it to go on. That rule is not relaxed. **Outcome:** H22 ([RESULTS.md](RESULTS.md)) measured 7.8 bp over the other days (5.3 to 10.5), positive in 12 of 12 years and not due to Fridays or month ends. It is less than 9.0, and at two thirds of it a strategy would be confirmed 25 % of the time, so the line is closed. The rule proved stricter than needed, because it subtracts both the other days and the costs, but it was fixed beforehand and stands. **On 26 December** one strategy, H23, was prepared as a written exception to that rule (PROTOCOL §14), and stopped before registration: its validation gave 6.45 % of false alarms, over the limit of 6 %. A longer measurement puts the rate at 5.3 %, but it was made after the failure, so it does not lift the stop by itself. The payment days from 2015 on stay unread. |
| D-25 | **A reversal system on three timeframes: measured as a map, and closed** | Decided on 26 December 2026. A complete system that traders describe (daily level, change of structure in 1 hour, retracement, entry in 5 minutes) was given one definition for each gap, committed before any count (PROTOCOL §15, [DATA.md](DATA.md) §18). A map of 22 cells compares its entry with random ones that share its context, stop and exit, its two exits with each other, and each step with the one before. **Outcome:** H24 ([RESULTS.md](RESULTS.md)) has no discovery. The entry earns what a random one earns, no step adds anything measurable, and after costs the system loses about 0.1 R per trade. No strategy is proposed. Crypto from 2023 and the other markets from 2015 stay unread by it. |
| D-26 | **A map of effects in every market** | Decided on 26 December 2026. Ideas had been closed because they could not be confirmed as strategies. A map asks less of them: whether the effect exists, is stable and pays. The cut of each market, the yardstick, the assumed effects and the power required were committed before any power was computed (PROTOCOL §16). Of the 35 rows computed, six cells can be measured ([DATA.md](DATA.md) §19); the rest are published as what these data cannot answer. Figures and one discretionary play have 24 more places, to be filled from counts alone; six were. **Outcome of the prices:** H25 ([RESULTS.md](RESULTS.md)) ran the eleven cells of levels, opening gaps and figures, and has no discovery. No strategy is proposed. The entry of dates has not run. |
| D-27 | **Blank-check shares below the cash held for them: not registered** | Decided on 26 December 2026. A share bought under its part of the trust earns the difference if it is redeemed. Free data from the SEC are enough to study it: 1,400 companies, 88 % of them with prices, dead ones included. The rule, two thirds of the difference as the assumed effect and the criteria were committed before comparing any price (PROTOCOL §19). It would earn about 1.1 % a year over bills, and every criterion would be met 3 % of the time, or 41 % in the most favourable case, against the half required ([DATA.md](DATA.md) §21). Three quarters of the chances come from 2021 and 2022. What each purchase earned was not computed, and 2024 onwards stays sealed. It can be reopened with another episode like 2022, not with another threshold. |
| D-28 | **Shares bought by their insiders: a map of two cells** | Decided on 26 December 2026. Free files of the SEC give a daily price for some 6,000 US companies, dead ones included, on about half of the days. Those days are not ordinary: shares with a price nearly every day lose 2.9 % in three months against similar ones, which would have given the purchases 33 bp of false gain. A second control leaves 6. The rules were committed before the power (PROTOCOL §20). With two thirds of the published effect, the map finds it 95 % of the time for any purchase and 86 % when two people buy, both at three months; at one month it cannot be known. Costs of about 70 bp may take most of the 84 bp assumed ([DATA.md](DATA.md) §22). No gain of a purchase was computed; 2017-2023 is left for a strategy and 2024 onwards is sealed. **Later that day,** the validation on random shares failed (9.5 % of false alarms, limit 7.5 %), so the map is not registered or run ([RESULTS.md](RESULTS.md), H26). |
| D-29 | **Published effects in stocks: one map of seven signals together, and no strategy after it** | Decided on 26 December 2026. No signal can be judged alone, but the seven together had a power of 84 % if two thirds of the published gain remained (PROTOCOL §21, [DATA.md](DATA.md) §23). The map found 8.5 bp a month, p = 0.049 against 0.0125, positive in 19 years of 30. The strategy planned for Europe, Japan and Asia Pacific is closed without opening them ([RESULTS.md](RESULTS.md), H27). |
| D-30 | **Stocks that repeat by calendar month: a real effect that does not pay** | Decided on 26 December 2026. The study used 1963-2011, so it was measured in 1938-1962 and 2012-2023 (PROTOCOL §22, [DATA.md](DATA.md) §25). Of three cells only the one with all 57 portfolios had power (82 %). It gained 28.3 bp a month, p = 0.0014, in 26 years of 37, against a cost of 38.7. January gives 61 % of it, and 2012-2023 alone cannot confirm it. No strategy, and the regions outside the United States stay sealed ([RESULTS.md](RESULTS.md), H28). |
| D-31 | **Trend, momentum and carry were there before they were studied; that does not say that they still are** | Decided on 27 December 2026. In stock indices since 1800 and commodities since 1878, until 1971, the eight cells with power are positive, stable by decade and above the costs of today (PROTOCOL §24, [DATA.md](DATA.md) §27). It confirms what the authors of the data had published. No second source covers trend, or anything before 1926. The three signals pass to a study of money, costs and power for a portfolio; value and the calendar month do not, and bonds were left out for bad data ([RESULTS.md](RESULTS.md), H29). |
| D-32 | **The trend of stock sectors is not tested: the data cannot tell** | Decided on 27 December 2026. A published rule claims a Sharpe ratio of 1.39 over a century. Against always holding the same average amount of each sector, what it published is 2.7 to 3.4 % a year, not 10.9 %. The map would find two thirds of the larger figure 65 % of the time at most, with 80 % required, and trading it costs 2.5 % a year (PROTOCOL §26, [DATA.md](DATA.md) §28). No gain was read. The strategy that would have followed is closed with it. |
| D-33 | **Two classes of shares of one company: nothing seen, and no strategy** | Decided on 27 December 2026. 36 companies whose two classes receive the same were listed from their own documents before any later price was compared (PROTOCOL §27, [DATA.md](DATA.md) §29). Of two cells, one had power. After a separation of more than 2 %, the cheap class gained 14.4 bp in five sessions, p = 0.18, against a cost of 39, or 17.6 in the companies with a quoted spread. One false price gives 5.7 of the 14.4. The map sees 34 bp or more, so a smaller effect may exist. Closed without variants; 2017 onwards was not opened ([RESULTS.md](RESULTS.md), H30). |

## 3. Architecture: three layers, three questions

Calling the direction and timing the entry are different problems. Each layer answers its own
question and is evaluated separately.

| Layer | Timeframe | Question | Data |
|---|---|---|---|
| **Regime** | 4h / 1d | Should this asset be traded at all, and in which direction? | Candles, volatility, funding |
| **Setup** | 1h / 15m | Is there a concrete opportunity now? | Levels, moving averages, volume, oscillators |
| **Execution** | 1m / order book | When and how to enter and exit? | L2 book, trade flow |

**Filters** veto setups: they never propose a trade, they only discard one. They are evaluated as
ablations, comparing the same signal with and without the filter. **Confirmations** do not veto;
they add information. First we measure how much (see H3), and from phase 4 on their weight is
learned.

**The order book serves execution first, not prediction.** Entering as maker instead of taker cuts
the fee to a third, the largest cost lever available. The price is uncertain fills and adverse
selection (getting filled precisely when the price moves against you); both are measured. Using the
book as a standalone alpha source requires latency this project does not have.

## 4. Research agenda

When its turn comes, each family turns into pre-registered hypotheses in HYPOTHESES.md. Families A,
B, C, D and F have entries today.

| Family | Question | Status |
|---|---|---|
| **A. Classical TA** | Do TD Sequential, Fibonacci retracements and RSI confirmation carry information beyond a matched null? | H1-H3 rejected before the hold-out ([RESULTS.md](RESULTS.md)) |
| **B. Trend and momentum** | Does time-series momentum hold at intraday and swing horizons, net of costs? Can trend filters be designed by their frequency response rather than tuned by trial and error? Moving averages are FIR/IIR filters with a known lag-versus-noise trade-off; Kalman filters estimate the trend directly. | H4 rejected before the hold-out; H5 not run; H7 (portfolio time-series momentum) not run, since its validation failed ([RESULTS.md](RESULTS.md)) |
| **C. Multi-timeframe confluence** | Does a higher-timeframe regime filter improve lower-timeframe setups? Does agreement across timeframes add information beyond what each timeframe carries alone? | Three price-action strategies, H14-H16 (D-14), rejected before the hold-out ([RESULTS.md](RESULTS.md)). A map of support and resistance levels, H17 (D-15), found none worth a strategy |
| **D. Derivatives positioning** | Do funding rates, basis and open-interest dynamics (crowding) predict returns or reversals? | H6.b (cross-sectional funding carry) and H8 (composite of funding, momentum and low volatility) rejected before the hold-out; H6 not run, since its validation failed ([RESULTS.md](RESULTS.md)). A map of liquidations, order-book depth and crowded accounts, H18 (D-16), found one signal, crowded accounts, that anticipates 4 hours of price with a thin margin over costs; no strategy was registered on it, because one unread year has too little power to confirm one. The difference in funding between Binance and Hyperliquid, H19, beat the Treasury bill in 2023-2025 and not in its confirmation year: rejected, hold-out unopened |
| **E. Volatility** | Volatility clustering is among the most robust stylised facts. Does regime-aware volatility targeting improve the risk-adjusted returns of other signals? | Planned |
| **F. Cross-section** | Does relative strength across the universe persist at these horizons (cross-sectional momentum)? | Tested only as part of H8, rejected before the hold-out ([RESULTS.md](RESULTS.md)) |
| **G. Microstructure for execution** | Do book imbalance, order-flow imbalance and the microprice improve entry timing and maker fill quality? | Phase 5 |
| **H. Meta-labelling** | Can a calibrated model combine the surviving signals and size positions better than hard rules? | Phase 4 |

Starting points in the literature, not claims about what will hold here:
- Moskowitz, Ooi & Pedersen (2012): time-series momentum.
- Liu & Tsyvinski (2021); Liu, Tsyvinski & Wu (2022): crypto return factors.
- Cont, Kukanov & Stoikov (2014): order-flow imbalance.
- Stoikov (2018): the microprice.
- López de Prado (2018): meta-labelling and purged cross-validation.
- Lo, Mamaysky & Wang (2000): formalising chart patterns.

## 5. Costs: why frequency is an outcome

| Venue (base tier) | Maker | Taker | Round trip, taker | Round trip, maker |
|---|---|---|---|---|
| Hyperliquid perps | 0.015 % | 0.045 % | 0.09 % | 0.03 % |
| Binance USDⓈ-M (reference) | 0.02 % | 0.05 % | 0.10 % | 0.04 % |

Slippage comes on top: half the spread between Hyperliquid's impact bid and ask prices at the
minute of the fill (PROTOCOL §6). So does funding, which Hyperliquid settles hourly.

The example that shapes everything: a strategy that wins 55 % of the time, with an average win and
loss of 0.5 %, expects 0.05 % gross per trade. That is less than a taker round trip. **"Several trades
a day" is not a design goal.** If it happens, it comes from breadth (a few signals on each of the 10
assets), not from frequency on a single one. Effective breadth is smaller than it looks, because
altcoins are strongly correlated with BTC. That is measured too.

## 6. Position management

### What the venue provides and what we build

Checked against the Hyperliquid API documentation (October 2026):

| Need | Native on Hyperliquid |
|---|---|
| Limit entry | Yes: GTC, IOC and **post-only (ALO)**, which guarantees a maker entry |
| Stop loss / take profit | Yes: market or limit trigger orders, reduce-only, attachable to the entry |
| Trailing stop | Yes: `trailingStop` action, by percentage or price, with an activation price |
| TWAP | Yes |
| Auto-cancel if the bot dies | Yes: `scheduleCancel` (≥ 5 s ahead, at most 10 triggers per day) |
| Exit on a moving-average cross; trailing a moving average or swing level | **No, on any venue: this is our own logic** |

### Principle: two layers of protection

1. **On the venue:** a native catastrophe stop is always in place. It protects the position even if
   the bot crashes, the network drops, or our own code fails.
2. **In our engine:** the sophisticated logic *moves* the native stop; it never replaces it.

A native trailing stop follows the mark price tick by tick, while a rule on closed candles only acts
at the close. They behave differently, and the backtest simulates whichever one is actually used.

### Closed menu of exit policies

Exits enlarge the search space as much as entries do. Until phase 4, only these policies exist. They
are evaluated as an ablation over **the same set of entries**:

| Id | Policy |
|---|---|
| X1 | Fixed SL and TP at ATR multiples |
| X2 | ATR trailing stop (chandelier style): the best price since the entry minus k·ATR(14) |
| X3 | Exit on a moving-average cross at the setup timeframe (not programmed) |
| X4 | Time stop (N bars) |
| X5 | X1 + X4 combined |
| X6 | Trailing stop at the last swing low confirmed since the entry (swing high for a short) |
| X7 | Stop moved to the entry price once the trade is a set distance ahead |
| X8 | Partial exits: shares of the position closed at different targets, under one stop |

**Amended 2026-12-24, before any of them was run on a signal:** X6, X7 and X8 join the menu, and X2
gets its exact definition. A strategy may combine them, but it registers one combination, with its
parameters, before its test. All share these rules ([ENGINE.md](ENGINE.md) §4):

- Every trade has an initial stop and a time limit. A stop only moves in the trade's favour, and only
  on bars that have closed.
- A stop and a target in the same minute count as the stop, for whatever is still open.
- Each partial exit pays its own costs.

**Size** is fixed risk: notional = risk / stop distance, so a stop-out loses the same fraction of
equity whatever the distance (costs and gaps come on top), under a cap on the total notional open
at once. Both numbers are registered with the strategy.

Entries are studied through event studies; exits, over a fixed set of entries. **Entries and exits
are never optimised together** before phase 4.

## 7. Data

| Source | What | Used for |
|---|---|---|
| `data.binance.vision` (USDⓈ-M) | 1-minute candles, aggregated trades and funding since 2020, with checksums | Signal research: regime and setup across several market regimes |
| `data.binance.vision` (USDⓈ-M, daily files) | Open interest and long/short ratios every 5 minutes since 2021-12 (Bitcoin, 2020-09); resting volume within 1-5 % of price every 30 seconds since 2023 | Liquidity and positioning (D-16, [DATA.md](DATA.md) §9) |
| Hyperliquid archive on S3 (`hyperliquid-archive`, requester pays) | L2 snapshots (20 levels per side, ≈5.4 s apart, since 2023-04-15) and asset contexts | Spread and slippage. The archive is documented as **possibly incomplete**, and it holds no candles |
| Hyperliquid node data on S3 (`hl-mainnet-node-data`, requester pays) | Every fill with its aggressor side, in hourly files for all coins (≈1 GB/day, since 2025-07-27) | Maker-fill and adverse-selection studies, on sampled windows |
| HistData (free, no account) | 1-minute bid bars of seven currencies, five equity indices, gold and silver, with their own sealed hold-out | Strategies built on the level map (D-15). Oil and single stocks were rejected ([DATA.md](DATA.md) §8) |
| Cboe and the Federal Reserve (free, no account) | VIX futures by contract since 2006, the VIX index and the 10-year Treasury yield | Portfolio of small published effects (D-17, H20, [DATA.md](DATA.md) §10) |
| Central banks and finance ministries of six countries (free, no account) | Daily 10-year government yields since 1971 to 2001, and short rates | Month-end effect in bonds (D-18, [DATA.md](DATA.md) §11) |
| Federal Reserve, OECD, Bundesbank and EIA (free, no account) | Nine currencies since 1973, short rates, the Nikkei, and two maturities of four energy futures until April 2024 | Trend and carry (D-19, [DATA.md](DATA.md) §12) |
| Binance and Hyperliquid (free, no account) | 5-minute bars, mark prices and funding of perpetuals on US stocks since February 2026, and hourly candles of the same stocks on Hyperliquid | Weekends with the stock market closed (D-20, [DATA.md](DATA.md) §13) |
| Hydromancer Reservoir (free, no account, CC BY 4.0) | Hyperliquid's order books by the minute since December 2025 | What an order cost at each of those weekends |
| Cabinet Office of Japan (free, no account) | Official holidays, 1955-2027 | Japanese payment days (D-24, [DATA.md](DATA.md) §17) |

Hyperliquid candles are neither archived nor served by the API beyond a recent window. Mid prices
are taken from the snapshots instead. Measured details are in [DATA.md](DATA.md).

**Point-in-time universe:** each month, the top 10 by trailing 30-day quote volume on Binance,
ranked on the daily bar that closes at the month boundary. Only USDT-quoted perpetuals are
considered; quarterly contracts and stablecoin bases are excluded. A symbol with no bar on the last
day of the previous month cannot enter. For execution, the universe is intersected with the assets
listed on Hyperliquid on that date.

## 8. Phases and exit criteria

A phase is not closed until its exit criterion is met.

| Phase | Content | Exit criterion |
|---|---|---|
| 0. Foundations | This document, protocol, hypotheses | Documents in the public repository |
| 1. Data | Binance ingestion to Parquet; point-in-time universe; Hyperliquid archive measured; first venue comparison | Quality report with no unexplained gaps. Recording decision taken from the measured archive cadence (D-08). Dataset frozen and hold-out sealed |
| 2. Engine | Multi-timeframe bars and as-of alignment; base indicators and R0; Hyperliquid cost data and cost model; 1-minute trade simulator; event-study engine; trial registry; metrics | Future-invariance test passing on every feature. Multi-timeframe alignment tested. Bars match Binance's native daily klines. **Random entries ≈ −costs**, which validates the cost model. The bootstrap is calibrated: uniform p-values without an effect, and a planted effect recovered |
| 3. Hypotheses | Event studies for family A; multi-timeframe strategies with walk-forward; exit ablation | A written verdict per hypothesis; survivors confirmed once on the sealed hold-out |
| 4. ML | Meta-labelling: triple barrier, purged CV, calibration, SHAP | The calibrated model beats hard filters on validation, net of costs, or it is documented that it does not |
| 5. Execution | Maker versus taker on the recorded book | Implementation shortfall, fill rate and adverse selection measured |
| 6. Paper → capital | Testnet, then minimal capital | Acceptance criteria pre-registered before starting |

## 9. Risks and known limits

- **Costs** are the most likely cause of death for any strategy (§5).
- **Overfitting** is controlled by the protocol, not by more data.
- **Regime change:** what worked in 2021 may not work in 2026. Stability is assessed year by year.
- **Venue gap:** signals researched on Binance may not transfer 1:1 to Hyperliquid.
- **Platform risk:** a decentralised venue carries its own risks (contracts, oracles, tail liquidity).
- **Regulation and tax:** access and the tax treatment of each closed trade are checked before
  phase 6. Many trades will require automated bookkeeping.
- **Credentials:** the bot signs with an API (agent) wallet authorised by the main account, never
  with the main key. The key lives in a secrets manager, never in the repository. Its exact
  permissions are verified when the bot is set up.

## 10. Out of scope

Market making, high-frequency trading, LLM agents that make trading decisions, and model
fine-tuning.
