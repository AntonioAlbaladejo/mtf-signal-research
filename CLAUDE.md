# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

**mtf-signal-research** is a research platform for systematic trading of crypto perpetuals. Signals are
multi-timeframe: regime 4h/1d, setup 1h/15m, execution 1m + order book. Signals are researched on
Binance USDⓈ-M history, and the execution venue is Hyperliquid. Profitability is a hypothesis under
test, never a premise.

**Current phase: 3 (hypotheses).** If `docs/WORKLOG.md` exists locally, read it first. It is
deliberately not versioned.

## Commands

```bash
uv sync                                               # install (creates .venv)
uv run pytest                                         # tests; `-n 4` runs them in parallel, 45 s
uv run ruff check . && uv run ruff format --check .   # lint
uv run python -m src.binance klines/1d                # daily bars, every USDT perpetual
uv run python -m src.universe                         # point-in-time universes, top 10 and 30
uv run python -m src.binance klines/1m --universe     # 1m bars for every universe member
uv run python -m src.binance fundingRate --universe
uv run python -m src.binance fundingRate --universe30 # every top-30 member, for H6
uv run python -m src.quality                          # gaps, stalls, bad bars, funding steps
uv run python -m src.binance backfill                 # fill reported gaps from daily archives
uv run python -m src.hyperliquid gap                  # venue price gap (needs the AWS CLI)
uv run python -m src.hyperliquid ctx                  # Hyperliquid costs by hour and minute; --again repeats days cut short
uv run python -m src.bars                             # 15m/1h/4h/1d bars, checked vs native 1d
uv run python -m src.costs                            # Binance -> Hyperliquid symbol mapping
uv run python -m src.indices download                 # equity indices, a dated copy never overwritten
uv run python -m src.indices quality                  # index checks; prints no mean return
uv run python -m src.markets download                 # currencies, indices, metals: 1m bid bars
uv run python -m src.markets build                    # the same in UTC, indexed by close
uv run python -m src.markets quality                  # structure, identity, official prices, no returns, 1 min
uv run python -m src.markets spreads                  # quoted spreads in two sampled months
uv run python -m src.markets fixes                    # spreads at the currency fixing hours, 3 min
uv run python -m src.markets closes                   # spreads of the indices at their close, 5 min
uv run python -m src.official                         # official exchange and interest rates: Fed, OECD, Bank of Japan, a dated copy
uv run python -m src.flows download                   # VIX futures, a dated copy
uv run python -m src.flows quality                    # structure of those files, no returns
uv run python -m src.bonds download                   # 10-year yields of six countries, a dated copy, 3 min
uv run python -m src.bonds quality                    # structure of those files, no returns
uv run python -m src.premia download                  # German mark and energy, a dated copy, 1 min
uv run python -m src.premia quality                   # structure of those files, no returns
uv run python -m src.weekend download                 # stock perpetuals on both venues, a dated copy, 25 min
uv run python -m src.weekend quality                  # counts and agreement of both venues, no gains
uv run python -m src.weekend book                     # one sample of Hyperliquid's stock books, appended
uv run python -m src.weekend reservoir                # those books at 41 closures from a public archive, a dated copy, 5 min
uv run python -m src.weekend costs                    # what an order paid on them at each closure, no gains, 5 s
uv run python -m src.gaps spreads                     # weekend spreads of currencies in sampled months, 20 min
uv run python -m src.gaps quality                     # weekend gaps: counts, false gaps and costs, no gains
uv run python -m src.gaps power                       # chance of meeting every criterion, 1 min
uv run python -m src.gaps random                      # H21 validation on random sides, logged, first, 20 s
uv run python -m src.gaps H21                         # H21, weekend gaps in currencies, logged
uv run python -m src.gaps holdout                     # H21 on its sealed period, once, only if it passed
uv run python -m src.closes quality                   # low closes of stock indices: counts and costs, no gains
uv run python -m src.closes power                     # chance of meeting every criterion, 2 min
uv run python -m src.closes capital                   # error of whole contracts by size of the account
uv run python -m src.countries download               # 150 years of annual returns and monthly references, a dated copy
uv run python -m src.countries clocks                 # which annual returns are year-end and which are averages, 5 s
uv run python -m src.countries quality                # useful years, gaps and jumps of those files, no returns
uv run python -m src.paydays download                 # official Japanese holidays, a dated copy
uv run python -m src.paydays spreads                  # USDJPY spreads at the Tokyo fixing in sampled months, 3 min
uv run python -m src.paydays quality                  # payment days by year and missing prices, no returns
uv run python -m src.paydays costs                    # cost of a payment day, and by size of the order
uv run python -m src.paydays power                    # chance that the map finds the effect
uv run python -m src.payday_map random                # H22 validation on random dates, logged, first, 30 s
uv run python -m src.payday_map H22                   # H22, the map of payment days in 2003-2014, logged, once
uv run python -m src.payday_strategy power            # chance that H23 meets every criterion, 20 s
uv run python -m src.payday_strategy random           # H23 validation on random dates, logged, first: it failed, do not repeat it
uv run python -m src.payday_strategy H23              # H23, the strategy of payment days, once: not registered, blocked
uv run python -m src.payday_strategy holdout          # H23 on its sealed period, once, only if it passed
uv run python -m src.sec check                        # is the contact for the SEC accepted? One request
uv run python -m src.spacs download                   # SPAC prices and cash per share from the SEC, 40 min, it resumes
uv run python -m src.spacs quality                    # coverage by year, signals and spreads, no gains
uv run python -m src.spacs power                      # chance of meeting every criterion, 15 s
uv run python -m src.stocks download                  # prices of US stocks, forms of insiders and share counts, 2 min
uv run python -m src.stocks build                     # one table of prices with splits, 20 s
uv run python -m src.stocks quality                   # coverage by year, splits and size, no returns
uv run python -m src.insiders quality                 # purchases by insiders by year, with a price and controls, no gains
uv run python -m src.insiders bias                    # do days with a price differ? Shares not bought only, 20 s
uv run python -m src.insiders costs                   # round trip by price and size, two methods
uv run python -m src.insiders power                   # chance that the map finds the effect of each cell
uv run python -m src.insider_map random               # H26 validation on random shares, logged, first: it failed, do not repeat it
uv run python -m src.insider_map H26                  # H26, the map of purchases by insiders, once: not registered, blocked
uv run python -m src.factors download                 # stock portfolios of the French library, a dated copy
uv run python -m src.factors quality                  # coverage and companies of those files, no returns
uv run python -m src.factors costs                    # yearly cost of each published signal, by shares and by fund
uv run python -m src.factors power                    # chance that the map finds what is left of them, 1 min
uv run python -m src.factors strategy                 # chance that a strategy abroad meets every criterion, 20 s
uv run python -m src.factor_map random                # H27 validation on random groups, logged, first, 1 min
uv run python -m src.factor_map H27                   # H27, the map of published stock effects, logged, once
uv run python -m src.seasons download                 # portfolios of the French library by month, a dated copy
uv run python -m src.seasons quality                  # coverage and companies of those files, no returns
uv run python -m src.seasons power                    # costs, assumed effect and power of each cell, 20 s
uv run python -m src.seasons random                   # H28 validation on shuffled calendars, logged, first, 20 s
uv run python -m src.seasons H28                      # H28, stocks that repeat by calendar month, logged, once
uv run python -m src.insurance download               # nine volatility indices of Cboe, a dated copy
uv run python -m src.insurance build                  # closes of the nine funds and shares until the cut of each, 5 s
uv run python -m src.insurance quality                # coverage, dates and splits, no gains
uv run python -m src.insurance bias                   # corrections of the measure on series with a fair price, 1 min
uv run python -m src.insurance costs                  # cost of a sale, money asked and worst month
uv run python -m src.insurance power                  # noise, assumed advantage and power, 1 min: no cell has it
uv run python -m src.centuries download               # classical effects since 1800, two sources, a dated copy
uv run python -m src.centuries quality                # coverage, extreme months and averaged prices, no gains, 5 s
uv run python -m src.centuries sources                # agreement of both sources until 1971
uv run python -m src.centuries costs                  # yearly cost of each signal on made-up markets, 10 s
uv run python -m src.centuries power                  # noise, assumed effect and power of each cell, 5 s
uv run python -m src.centuries random                 # validation on random signs by year, logged, first
uv run python -m src.centuries H29                    # H29, classical effects before 1972, logged, once
uv run python -m src.sectors download                 # daily US stock sectors of the French library, a dated copy
uv run python -m src.sectors quality                  # coverage of those files, no returns
uv run python -m src.sectors power                    # trend by sector: costs, noise and power of each cell, no gains, 10 s
uv run python -m src.sectors bias                     # which side its reference favours, made-up markets, 40 s
uv run python -m src.sectors costs                    # its yearly cost by size of the account
uv run python -m src.sectors strategy                 # chance that its strategy meets every criterion, 20 s
uv run python -m src.charts quality                   # chart signals on sector closes: counts and controls, no gains, 5 s
uv run python -m src.charts power                     # their noise and power by cell, no gains, 20 s
uv run python -m src.charts random                    # H32 validation on markets without direction, logged, first, 30 min
uv run python -m src.charts H32                       # H32, the map of chart signals, logged, once
uv run python -m src.charts strategy                  # chance that its strategy meets every criterion: none, 10 s
uv run python -m src.drawing learn                    # model that only sees the drawing: what it can learn from planted shapes, 75 s
uv run python -m src.drawing random                   # its validation on shuffled futures, logged, first, 1 min
uv run python -m src.drawing power                    # its costs, noise and power by cell, no gains, 35 s
uv run python -m src.drawing H33                      # H33, the map of that model, logged, once, 3 min
uv run python -m src.classes download                 # quoted spreads of every US share in 2013, from the SEC
uv run python -m src.classes build                    # prices of both classes of 36 companies, 5 s
uv run python -m src.classes quality                  # sessions and cases by company, no gains
uv run python -m src.classes costs                    # spread of each class, three ways, and money that fits
uv run python -m src.classes power                    # noise, assumed effect and power of each cell, no gains
uv run python -m src.classes random                   # H30 validation on invented prices, logged, first, 1 min
uv run python -m src.classes H30                      # H30, the cheap class of two, logged, once
uv run python -m src.nations download                 # stock markets of twenty countries by month, a dated copy
uv run python -m src.nations quality                  # coverage and the date of each ratio, no gains
uv run python -m src.nations power                    # choosing countries: costs, noise and power, no gains
uv run python -m src.nations random                   # H31 validation on random books, logged, first, 20 s
uv run python -m src.nations H31                      # H31, countries by past gain and book value, logged, once
uv run python -m src.curves download                  # German government curve by month, a dated copy
uv run python -m src.curves quality                   # curves of three countries: months, gaps and interpolation, no gains
uv run python -m src.curves fake                      # carry that errors of the fitted curves would invent, 25 s
uv run python -m src.curves costs                     # yearly cost of choosing maturities, by period
uv run python -m src.curves power                     # its noise and power by cell, no gains
uv run python -m src.curves money                     # error of whole contracts by size of the account
uv run python -m src.curves random                    # H34 validation on random signs by year, logged, first, 20 s
uv run python -m src.curves H34                       # H34, the map of maturities, logged, once
uv run python -m src.paycycle quality                 # payment cycle at the end of the month: months and closures, no gains
uv run python -m src.paycycle power                   # its noise, power and chance of every answer, no gains, 1 min
uv run python -m src.paycycle random                  # H35 validation on maps without effect, logged, first, 2 min
uv run python -m src.paycycle H35                     # H35, the map of the payment cycle, logged, once
uv run python -m src.paycycle strategy                # best chance of its strategy in the sealed years, unopened
uv run python -m src.auctions download                # dates of Japanese and German debt auctions, a dated copy
uv run python -m src.auctions quality                 # auctions, dates and overlaps, no gains
uv run python -m src.auctions power                   # their noise, costs and power, no gains, 40 s
uv run python -m src.auctions random                  # H36 validation on maps without effect, logged, first, 1 min
uv run python -m src.auctions H36                     # H36, the map of auctions, logged, once
uv run python -m src.liquidity metrics                # open interest and long/short ratios, top 10
uv run python -m src.liquidity bookDepth              # resting volume within 1-5 % of price
uv run python -m src.liquidity quality                # usable share and clock checks, no returns
uv run python -m src.events candidates 1h             # event-study candidates per timeframe
uv run python -m src.events random 1h                 # validation: random events show no effect
uv run python -m src.backtest random                  # validation: random entries lose ~costs
uv run python -m src.backtest exits                   # the same under every exit policy, logged
uv run python -m src.signals H1                       # H1 test, logged (clean tree only)
uv run python -m src.signals H2                       # H2a and H2b tests, logged
uv run python -m src.signals H3                       # H3.0 and H3.1 tests, logged
uv run python -m src.signals H4-shifted               # H4 bootstrap validation, logged, first
uv run python -m src.signals H4                       # H4.0 and H4.1 tests, logged
uv run python -m src.carry random                     # H6.b validation on random books, logged, first
uv run python -m src.carry H6.b                       # H6.b test, logged
uv run python -m src.trend random                     # H7 validation on random books, logged, first
uv run python -m src.trend H7                         # H7 test, logged
uv run python -m src.composite random                 # H8 validation on random books, logged, first
uv run python -m src.composite H8                     # H8 test, logged
uv run python -m src.price_action                     # price-action signals: counts, no returns
uv run python -m src.setups random H14                # H14-H16 validation on random books, logged, first
uv run python -m src.setups H14                       # H14-H16 tests, logged
uv run python -m src.levels                           # support and resistance touches and controls, no returns
uv run python -m src.level_map random                 # H17 validation on random levels, logged, first
uv run python -m src.level_map H17                    # H17, the map of reactions at levels, logged
uv run python -m src.level_map displaced              # the same on displaced levels, logged, 2 min
uv run python -m src.positioning shifted              # H18 validation on displaced signals, logged, first, 30 s
uv run python -m src.positioning H18                  # H18, liquidations, depth and crowding, logged
uv run python -m src.venues random                    # H19 validation on random sides, logged, first, 40 s
uv run python -m src.venues H19                       # H19, the same coin on two venues, logged
uv run python -m src.venues confirm                   # H19 on its confirmation year, only if it passed
uv run python -m src.small_effects random             # H20 validation on displaced positions, logged, first, 1 min
uv run python -m src.small_effects H20                # H20, rebalancing and VIX futures in one book, logged
uv run python -m src.small_effects holdout            # H20 on its sealed period, once, only if it passed
uv run python -m src.reversal quality                 # three-timeframe reversals: counts and costs, no returns, 15 s
uv run python -m src.reversal random                  # its detector and exits on series without direction, logged, 1 min
uv run python -m src.reversal power                   # chance of seeing an assumed gain, 1 min
uv run python -m src.reversal_map random              # H24 validation on series without direction, logged, first, 1 h
uv run python -m src.reversal_map H24                 # H24, the map of that system, logged, once, 1 min
uv run python -m src.cells power                      # map of effects: power of each cell, no mean return, 20 s
uv run python -m src.cells figures                    # events that a figure needs in each group
uv run python -m src.figures quality                  # classical figures and one play: counts, costs and power, no returns, 1 min
uv run python -m src.figures random 1h                # their exit on series without direction, logged, 2 min
uv run python -m src.price_map random                 # H25 validation on 200 random maps, logged, first, 1 min
uv run python -m src.price_map H25                    # H25, the map of levels, gaps and figures, logged, once, 1 min
uv run python -m src.exam build                       # blind exam for a reader of charts: its 200 moments, no results shown, 1 min
uv run python -m src.exam random                      # its validation on readers who answer at random, logged, first
uv run python -m src.exam score                       # the score of the exam, logged, once, after the last chart
uv run python -m src.forecasts download               # spot prices of the forecasts of PROTOCOL §18, until March 2026, 15 min
uv run python -m src.forecasts count                  # which of them can be scored, no prices
uv run python -m src.forecasts random                 # H37 validation on moved dates, logged, first
uv run python -m src.forecasts H37                    # H37, forecasts against the same bets on ordinary days, logged, once
uv run python -m src.announced download               # 5-minute prices of the coins of the announced trades (PROTOCOL §42), until March 2026, 4 min
uv run python -m src.announced count                  # which of those trades have a market, no prices
uv run python -m src.announced power                  # false alarms and power of H40.b on real prices without direction, 8 min
uv run python -m src.announced random                 # H40.b validation on other such prices, logged, first: done
uv run python -m src.announced H40.b                  # H40.b, announced trades against the same ones on other days, logged, once: done
uv run python -m src.taught_map power                 # rules of a commentator (PROTOCOL §38): signals, noise and power, no gains, 5 min
uv run python -m src.taught_map random                # H39 validation on random maps, logged, first, 5 min
uv run python -m src.taught_map H39                   # H39, the map of those rules and of their exits, logged, once
uv run python -m src.paper update                     # paper trading: today's observations
uv run python -m src.paper status                     # the paper accounts, gaps and drawdown
uv run python -m src.paper reference                  # the control's drawdown limits, logged
uv run python -m src.paper reference-h8               # H8's drawdown limits, logged
uv run python -m src.crowd record                     # live ratio of long to short accounts and its delay, hourly
uv run python -m src.crowd status                     # delays so far and the signals of the last hour
uv run python -m src.perps download                   # funding of Hyperliquid's index, currency and commodity contracts until March 2026, a dated copy, 2 min
uv run python -m src.perps book                       # one sample of their order books, volume and open interest, appended
uv run python -m src.perps costs                      # the book of trend, momentum and carry there: sizes and costs, no gains, 20 s
uv run python -m src.perps archive                    # volume and slippage of those contracts in 25 ordinary days, a dated copy, 3 min
uv run python -m src.perps check                      # the same costs with those days; it decides nothing, 20 s
uv run python -m src.cover book                       # one sample of the books that a covered funding trade needs, appended
uv run python -m src.cover costs                      # that trade by size of the account: money, costs and break-even funding, no gains
uv run python -m src.funds                            # that book against a listed trend fund: costs and assumptions, no past gains, 10 s
uv run python -m src.rolls download                   # change of contract in crude and gas (PROTOCOL §41): candles, curves and calendar, a dated copy
uv run python -m src.rolls quality                    # counts, dates and curves, no price near a step
uv run python -m src.rolls costs                      # size of each expected step against its cost
uv run python -m src.rolls power                      # chance that its test sees part of the step: too low, closed, 1 min
uv run python -m src.breaks build                     # confirmed break in crypto (PROTOCOL §44): signals since 2023 and their costs, no gains, 1 min
uv run python -m src.breaks costs                     # those costs next to random moments of the same coins
uv run python -m src.breaks power                     # chance of meeting every criterion: none, closed, 1 min
uv run python -m src.candles power                    # audit of a public model of candles (PROTOCOL §46): noise and power, too low until new months are added, 30 s
data/kronos/.venv/bin/python -m src.candles forecast  # its forecasts for May and June 2024, graphics card, 3 min
uv run python -m src.candles costs                    # rank correlation that it would need to pay, 20 s
uv run python -m src.compare                          # paper against backtest, once, at 8 clean weeks
```

Heavy jobs run in the background, capped so that a job that grows too large dies alone instead of
pushing the system into swap:

```bash
systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 \
  nice -n 19 ionice -c 3 env POLARS_MAX_THREADS=4 uv run python -m src.<module> ...
```

At most 4 workers. Exit code 137 means the cap was hit. Minute-level data (243 M Hyperliquid
rows, 230 M Binance klines) is never loaded whole: read lazily with filters, per symbol or per
day, and use `collect(engine="streaming")` for full-archive aggregations.

## Layout

| Path | Role |
|------|------|
| `src/data.py` | Paths, `HOLDOUT_START`, and `scan()`, the guarded loader all research code must use |
| `src/binance.py` | data.binance.vision archives to checksum-verified Parquet |
| `src/universe.py` | Point-in-time top-10 universe, and the top 30 for H6 |
| `src/quality.py` | Structural data checks |
| `src/hyperliquid.py` | Hyperliquid archive: L2 snapshots, asset contexts per hour and minute |
| `src/indices.py` | Equity index snapshots, their quality checks, and the only loaders for them |
| `src/markets.py` | Currencies, indices and metals: ingestion, checks, costs, and their guarded `scan()` |
| `src/official.py` | Exchange and interest rates from the Federal Reserve, the OECD and the Bank of Japan, for all the modules below (DATA §37) |
| `src/flows.py` | VIX futures, 10-year yield and US stocks for the portfolio of published effects: sealed `load()` and costs |
| `src/bonds.py` | Ten-year government yields of six countries: sealed `load()`, bond returns from yields, and costs |
| `src/premia.py` | Excess returns and carry of 19 markets for trend and carry: sealed `load()`, contract rolls, and costs |
| `src/weekend.py` | US stock perpetuals while the market is closed: ingestion, sealed `load()`, closures, eligible stocks, positions and order-book costs |
| `src/gaps.py` | H21: weekend gaps in currencies, their positions, measured spreads, criteria, power, validation and runs |
| `src/closes.py` | Stock indices bought at a low close, not registered: the rule, futures costs, criteria, power and capital |
| `src/countries.py` | Annual stock and bond returns of 16 countries since 1870: ingestion, sealed `load()`, and the check of what each figure measures |
| `src/paydays.py` | Japanese payment days in USDJPY: calendar, `load()` that hides what happened on them, costs and power of the map |
| `src/payday_map.py` | H22: payment days against the other days, its validation on random dates, the map and the rule for a strategy |
| `src/payday_strategy.py` | H23: the strategy of payment days, its criteria, power, validation and guarded runs; not run |
| `src/liquidity.py` | Order-book depth and open interest: ingestion, broken-book filter, `load()` and `attach()` |
| `src/bars.py` | Multi-timeframe bars from 1m, and `asof()`, the only way to join timeframes |
| `src/indicators.py` | Causal EMA, Wilder average, ATR, RSI with warm-up |
| `src/regime.py` | R0, the pre-registered regime |
| `src/costs.py` | Hyperliquid fees, fill-minute slippage and funding, with documented fallbacks |
| `src/backtest.py` | 1-minute trade simulator, equal-risk daily returns, H6's daily-marked book |
| `src/events.py` | Event studies: forward returns, matched baseline, block bootstrap |
| `src/signals.py` | Pre-registered signals as per-bar events, and the runs that test them |
| `src/carry.py` | H6.b: the funding signal, its weekly book, and the validation and tests H7 and H8 share |
| `src/trend.py` | H7: portfolio momentum, its volatility-scaled weights, and the runs that test it |
| `src/composite.py` | H8: funding, relative momentum and low volatility in one score, and its runs |
| `src/price_action.py` | Three multi-timeframe setups: detectors on 1d/4h/1h/15m, and the exits of each |
| `src/setups.py` | H14-H16: random baseline, random books, and the runs that test the price-action setups |
| `src/levels.py` | Nine kinds of support and resistance level, their touches on 1h bars, and matched control levels |
| `src/level_map.py` | H17: reaction at each type of level against its controls, its validation on random levels, and the comparison with displaced ones |
| `src/positioning.py` | H18: liquidations, depth and crowded accounts against hours with the same price move, and its validation on displaced signals |
| `src/venues.py` | H19: the same coin on Binance and Hyperliquid in opposite directions, its ledger, margin and runs |
| `src/small_effects.py` | H20: pension rebalancing and the VIX premium in one book, its validation and runs |
| `src/reversal.py` | A reversal system on three timeframes (PROTOCOL §15): detector, two exits, validation on series without direction, and power |
| `src/reversal_map.py` | H24: that system against random entries with the same idea, each of its steps, financing, validation and the map |
| `src/cells.py` | The cells of the map of effects in every market (PROTOCOL §16): data, assumed effect and power |
| `src/figures.py` | Classical figures and one discretionary play (PROTOCOL §17): detectors, exit, counts, power and validation |
| `src/price_map.py` | H25: levels, opening gaps and figures against comparable moments, its validation and the map |
| `src/exam.py` | A blind exam of a reader of charts (PROTOCOL §36): its moments, files without anything later, validation on random readers and the score |
| `src/forecasts.py` | H37: the forecasts of a commentator (PROTOCOL §18) as bets, their chance on days alike, validation on moved dates and the score |
| `src/announced.py` | H40.b: the trades that a trader announces (PROTOCOL §42, §45 and §47) against the same ones on days alike: chance from other dates, its check on real prices without direction, validation and the score. H40, stopped at its validation, is at commit `d267452` |
| `src/taught.py` | Bars, indicators, zones and the exits of the rules a commentator teaches (PROTOCOL §38), seen from either side |
| `src/taught_rules.py` | Those rules, one function each, and the exits measured by themselves |
| `src/taught_map.py` | H39: each rule against random entries, and each exit against holding; power, validation and the map |
| `src/paper.py` | Paper trading of the random control book, and of H8 under observation, on live public prices |
| `src/crowd.py` | Live record of the crowded-accounts signal of H18 and of when its data are published; no positions |
| `src/perps.py` | The book of trend, momentum and carry on Hyperliquid's contracts (PROTOCOL §37): rule, sizes, funding until March 2026, missing interest, costs and assumed gain |
| `src/cover.py` | Selling a perpetual that pays funding with the same thing bought elsewhere (PROTOCOL §39): covers, money, costs, break-even and liquidation; no gains |
| `src/funds.py` | Listed funds that follow trends against the book of `src/perps.py` (PROTOCOL §40): costs, assumed gain and answer; no past gains |
| `src/rolls.py` | The change of contract in Hyperliquid's crude and gas, not registered: calendar, futures curves read from public reports, sealed `load()`, costs and power |
| `src/breaks.py` | The confirmed break of H39 in crypto since 2023, not registered: signals without their gain, costs by minute, random moments, moved calendars and power |
| `src/candles.py` | Kronos, a public model of candles, as a daily ranking of coins, not registered: power with known rankings, its turnover in months it may have seen, and the correlation it needs to pay; never a forecast against what followed |
| `src/sec.py` | Downloads from the SEC, with the contact it asks for read from outside the repository |
| `src/spacs.py` | Shares of blank-check companies below their cash, not registered: prices from fails to deliver, cash per share, sealed `load()`, costs and power |
| `src/stocks.py` | Daily prices of US stocks, dead ones included, by company: splits, size, and the sealed `load()` |
| `src/insiders.py` | Shares bought by their own insiders: which purchases count, controls, bias of the prices, costs and power |
| `src/insider_map.py` | H26: shares bought by insiders against similar ones, its validation on random shares and the map; not run |
| `src/factors.py` | Seven published effects in stocks after their publication: sealed `load()`, `noise()` without means, costs and power |
| `src/factor_map.py` | H27: those effects together against all the shares of their size, its validation on random groups and the map |
| `src/seasons.py` | H28: portfolios of stocks that repeat by calendar month, in the years its study did not measure: sealed `load()`, costs, power, validation on shuffled calendars and the map |
| `src/insurance.py` | Volatility paid in options against the one that follows, not registered: sealed prices and indices, correction of its bias, made-up fair series, costs and power |
| `src/centuries.py` | H29: trend, momentum, value and carry before 1972 from finished portfolios: sealed `load()`, second source, costs, power, validation and the map |
| `src/sectors.py` | Trend of each US stock sector against its average exposure, not registered: the rule, sealed `load()`, displaced positions, costs, power and validation |
| `src/charts.py` | H32: highs, lows, the 200-day average and figures on daily closes of 49 sectors: signals, cases alike, displaced signals, power and validation |
| `src/drawing.py` | H33: a model that only sees the last 60 closes of a sector: windows, yearly learning from the past, planted shapes, validation on shuffled futures, costs and power |
| `src/classes.py` | H30: two classes of shares of one company: the list, separations, sealed `load()`, quoted spreads, costs, power, validation and the map |
| `src/nations.py` | H31: countries chosen every month by past gain and book value: sealed `load()`, costs, power, validation on random books and the map |
| `src/curves.py` | H34: choosing maturities inside the debt of each country (PROTOCOL §31): curves by month, sealed `load()`, positions without duration, invented carry, costs, power, validation and money |
| `src/paycycle.py` | H35: US stocks before and after the end of the month in 1927-1979 (PROTOCOL §32): sealed `load()`, windows, costs, power, validation and the map |
| `src/auctions.py` | H36: Japanese government bonds before and after their auctions in 1989-2020 (PROTOCOL §33): dates of auctions, sealed `load()`, random dates, costs, power, validation and the map |
| `src/compare.py` | PAPER §3: the control's log against the backtest, evaluated once |
| `src/stats.py` | Calendar-block bootstrap, FDR, Sharpe/Sortino/Calmar, PSR and DSR |
| `src/registry.py` | Append-only `research/trials.jsonl`; hold-out access, once per family |
| `tests/` | pytest; `tests/causality.py` holds the future-invariance check every feature needs |

`data/` is generated and never committed. `data/paper/`, `data/indices/`, `data/flows/`, `data/bonds/`,
`data/premia/`, `data/weekend/`, `data/countries/`, `data/paydays/`, `data/factors/`, `data/seasons/`, `data/insurance/`, `data/centuries/`, `data/sectors/`, `data/nations/`, `data/curves/`, `data/auctions/`, `data/forecasts/`, `data/announced/`, `data/perps/`, `data/rolls/`, `data/taught/` and `data/official/` are the exception to the first half: they record what each run or download saw and cannot be regenerated, so
never delete or edit them.

## Non-negotiable research rules

Full text in [docs/PROTOCOL.md](docs/PROTOCOL.md), which overrides everything else.

- **Pre-register before testing.** A hypothesis entry in [docs/HYPOTHESES.md](docs/HYPOTHESES.md) is
  committed before its test runs. Never edit an entry after its test ran; add a variant instead.
- **Log every trial,** including failed and discarded ones, in an append-only registry.
- **Sealed hold-out:** the most recent 6 months at dataset freeze. Never read it except through
  `scan(..., unseal_for="H<n>")`, which logs the access; each family gets one.
- **Causality.** Bars are indexed by close, and an event at the close of bar *t* trades at the open
  of *t+1*. Joins across timeframes are as-of on close time. Pivots carry `confirmed_at`. Every
  feature needs a future-invariance test.
- **Always net of costs,** compared with a matched baseline, the exact expectation of a matched
  random entry. If SL and TP fall in the same bar, resolve it with 1-minute data; otherwise assume
  the worst case.

## Default coding mode: ponytail

Vendored at [.claude/skills/ponytail/SKILL.md](.claude/skills/ponytail/SKILL.md) (MIT).

- **Writing or modifying code:** invoke it at intensity `full` first.
- **Reviewing code:** invoke it as well, but only *after* the code has been read end to end. It
  contributes one category of findings: reimplemented helpers, unrequested abstractions, needless
  dependencies and dead scaffolding. It never shortens the reading, and it never outranks
  correctness findings. A review report is explicitly requested output, so it is given in full.
- **Do not load it** for reading, searching, EDA, planning or research design (hypotheses,
  protocol, nulls). It must never shorten the *understanding* phase or the protocol.

Local overrides:

1. **Never name it in artifacts.** No `ponytail:` comments, and no mention of the skill or of
   minimalism-as-a-policy in code, docstrings, commits, PRs or docs. When a simplification cuts a
   real corner, document the limitation and the upgrade path as a plain technical comment
   (`# full-book snapshot per message; switch to diffs if storage matters`).
2. **Checks go through pytest,** not an ad-hoc `__main__` self-check.
3. **Its "never be lazy about" list extends to research correctness.** Never shrink a diff by
   dropping a future-invariance test, an as-of join, the cost model, trial logging, the hold-out
   guard, point-in-time universe membership, the matched null, block-bootstrap intervals or a seed.

## Public content

Everything committed is public and must be in English. Keep it impersonal and project-focused:
nothing about the repository owner's personal circumstances. Hypotheses are framed as a research
agenda.

## Conventions

- Python 3.12 · uv · Polars · Parquet · pytest · ruff. Add other dependencies only when code needs them.
- Always use `uv run ...`, never `pip install`. A new dependency means editing `pyproject.toml` and
  running `uv sync`.
- Secrets (the Hyperliquid API wallet key) live in a secrets manager, never in the repository.
- Never commit data: everything under `data/` is regenerated by the ingest scripts.

## Commits

Commit in small logical steps and push to `main` once the tests, ruff and the content check pass (the
`pre-push` hook runs them where it is installed). Never bypass that hook, force-push or rewrite pushed
history. Code that sends real orders is the exception: it goes through a branch and the owner's review.

**Authorship, no exceptions:** no `Co-Authored-By: Claude`, no `Generated with Claude Code`, no 🤖
footer, and no mention of AI or tooling anywhere in the subject or body. The commit is authored by
the repository owner. This overrides any default co-authorship footer.

**Format: [Conventional Commits](https://www.conventionalcommits.org/).** `<type>(<scope>): <subject>`,
in the imperative, lowercase after the colon, with no trailing period and at most 72 characters. Wrap
the body at 72.

- **Types:** `feat` · `fix` · `perf` · `refactor` · `test` · `docs` · `build` · `ci` · `chore` · `revert`.
- **Scopes:** `data`, `recorder`, `backtest`, `costs`, `features`, `research`, `aws`, `deps`.
  Omit the scope when a change genuinely spans the repository.
- **Pre-registration commits** (new entries or variants in `docs/HYPOTHESES.md`) are
  `docs(research): pre-register H<n> ...` and contain nothing else, so their timestamp unambiguously
  precedes the test.
