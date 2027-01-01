# Data

**Date:** 18 October 2026. Everything here was measured on the data itself. To reproduce, run
the commands in the README.

---

## 1. Binance USDⓈ-M (signal research)

| | |
|---|---|
| Source | `data.binance.vision`, monthly archives: 1d and 1m klines, funding rates |
| Integrity | Every zip is checked against its published SHA-256 before it is converted |
| Coverage | 899 USDT-quoted perpetuals ever archived, including 31 that no longer trade; 2020-01 to 2026-09 |
| Layout | `data/binance/um/<dataset>/<SYMBOL>/<YYYY-MM>.parquet`, generated and never committed |

Format details that the ingestion handles explicitly:

- **Time convention.** `open_time` is the bar open, and `time` is the bar **close**, computed as
  `open_time + interval`. Binance's own close stamp (`open + interval − 1 ms`) is dropped.
  Research joins on `time` (PROTOCOL §4).
- **Headers.** Older kline files have no header row; newer ones do.
- **Dtypes are fixed, not inferred.** A month that starts with integer volumes would otherwise be
  read as integers and break later on a decimal value. It happened on SOLUSDT 2025-04.
- **Timestamps** are milliseconds. Binance moved its spot archives to microseconds in 2025, so
  microsecond values are detected and normalised in case futures follow.
- **Non-ASCII symbols** exist (for example `币安人生USDT`), so archive paths are URL-encoded.
- **Funding** comes with its settlement interval (`interval_hours`), which is not always 8 h.
- **Some monthly files are truncated** and are completed from the daily archives (§3).

## 2. Point-in-time universe

Each month, the top 10 by trailing 30-day quote volume, ranked on the daily bar that closes at the
month boundary (FOUNDATIONS §7). Only USDT-quoted crypto perpetuals are considered:

- **Excluded by name:** quarterly contracts, and stablecoin bases (USDC, BUSD, TUSD, FDUSD, DAI,
  USDP, USDE).
- **Excluded by Binance's contract metadata:** index perpetuals (`underlyingType = INDEX`), and the
  **TradFi perpetuals** on stocks, commodities and FX (`contractType = TRADIFI_PERPETUAL`), listed
  since 2025-12-11. Without this rule, gold, crude oil and several equities would have entered the
  universe by 2026-10.
- **Delisted contracts** are absent from the metadata. They are kept as crypto only if they started
  trading before the first TradFi listing; otherwise the build fails instead of guessing. All 32
  absent contracts qualify. Two of them, `FOOTBALLUSDT` and `BLUEBIRDUSDT`, look like index
  contracts by name, but neither ever ranked in the top 10.

Result: 81 months (2020-02 to 2026-10), **105 distinct symbols**. BTC and ETH are present every
month; most of the others enter for a handful of months. Five members later stopped trading:
YFII, LUNA (May 2022), MATIC (renamed POL, September 2024), EOS and SXP. Keeping such members is
exactly what the point-in-time rule is for: a universe built from today's listings would leave
them out and bias every result towards survivors.

H6 uses the top 30 under the same rules (`data/universe30.parquet`): 2,388 member-months and **322
distinct symbols**, whose funding is downloaded with `fundingRate --universe30`.

## 3. Data quality (1-minute klines)

Produced by `uv run python -m src.quality` over all 105 universe symbols, for every month each one
traded, not only its universe months: 229.5 million bars.

| Check | Result |
|---|---|
| Duplicated bars | 0 |
| Inconsistent bars (high < open/close, low > open/close, low ≤ 0) | 0 |
| Missing minutes | **0**, after the backfill below |
| Zero-volume bars inside universe months | 0.033 % overall; the highest is XTZ, at 0.77 % |

**Truncated monthly files.** The first run found two gaps, and both were archive artefacts.
About half of the symbols then listed (25 of 54, alphabetically from FIL to ZIL) are missing
2022-02-26 to 02-28 in their monthly file. Nearly the same set (26 of 56) is missing 2022-04-01 to
04-02. The daily archives
have those days, so `src.binance backfill` merges them in, checksum-verified. Each monthly file is
rewritten by a single task, because two concurrent rewrites of the same file corrupted it in a
first attempt.

**The daily klines were truncated too,** which was found on 2026-12-23, before H6 ran. Across all
899 symbols, 48 monthly 1d files lacked 2022-02-26 to 02-28 and 49 lacked 2022-04-01 to 04-02.
BNX, TLM and ICP had six more gaps between them. `src.binance backfill` now fills 1d files as well.
What is left is ICP in September 2022, when it was halted: the archive has no file for 09-22 to
09-26.

The first gap had a consequence: a symbol without a bar on the last day of February could not enter
the **March 2022 universe**, so LUNA, SOL and XRP, among others, were left out. The rebuilt universe
changes members in that month only (5 of 10, and 12 of 30), and the order of some in May 2022. H1 to
H4 ran on the earlier universe, with that one month wrong, and are not re-run.

**Funding files that do not exist.** The archive has no funding for some months in which a top-30
member traded: 38 symbol-months, all but two of them ICP, TLM and BNX. H6 cannot rank a symbol
without funding, so it is not eligible there.

**Outages are padded, not missing.** The archive fills exchange outages with flat zero-volume bars
instead of leaving gaps, so they look like real prices. `src.quality` reports every run of at
least 5 zero-volume bars as a *stall*. A stall is classed as market-wide when, at its first minute,
at least half of the symbols trading are inside one. Market-wide stalls:

| Start (UTC) | Longest (min) | Symbols affected |
|---|---|---|
| 2020-09-27 11:17-11:25 (staggered) | 15 | 12 |
| 2021-03-02 01:01 | 59 | 43 |
| 2022-05-01 22:26 | 29 | 55 |
| 2022-05-28 16:40 | 35 | 54 |
| 2023-09-12 08:34 | 19 | 67 |
| 2024-10-28 16:21 and 20:00 (two events) | 75 | 81 |
| 2025-01-29 01:23 | 13 | 80 |
| 2025-08-29 06:18-06:19 | 19 | 87 |

The 2020-09-27 event starts over several minutes (11:13 to 11:25), so its earliest stalls fall
below the threshold. Inside
universe months, the stalls that are not market-wide add up to 1,149 minutes:

- the LUNA halt during its collapse: 2022-05-12, 917 minutes;
- BTCUSDT alone, 2023-11-10 15:07: 99 minutes, which the data does not explain;
- the rest of the 2020-09-27 event;
- runs of 5-11 minutes in thin early-2020 markets (XLM, TRX, XTZ).

**Delisted contracts are padded too.** Before the hold-out, 39 of the top-30 members end with flat
zero-volume daily bars after their last trade, FTT since November 2022. A symbol's history
therefore ends at its last traded bar.

**Consequence for research.** A zero-volume bar is not a price observation that a strategy can
trade on. PROTOCOL §6 makes such bars untradable.

**Funding.** 573,615 settlements, with intervals of 1, 2, 4 and 8 hours that change over time. Every
step between settlements matches the previous or the new interval, with two exceptions:

- 11 single-symbol realignments to a new interval grid;
- one missed market-wide settlement, at 04:00 on 2026-06-24, for 44 symbols on 4-hour funding.
  It falls inside the hold-out.

## 4. Hyperliquid archive (execution)

Measured by downloading and decoding archive files on 2026-10-18:

| | `hyperliquid-archive` | `hl-mainnet-node-data` |
|---|---|---|
| Content | L2 snapshots per coin and hour (`market_data/<date>/<hour>/l2Book/<coin>.lz4`) | All fills with aggressor side, all coins in one file per hour (`node_fills_by_block/hourly/`) |
| Cadence | One snapshot every ≈5.4 s (median 5,389 ms, range 4.9-5.6 s, BTC) | Every fill |
| Depth | 20 levels per side | n/a |
| Since | 2023-04-15 | 2025-07-27 |
| Freshness | The previous day is available | The previous day is available |
| Size | ≈240 KB per hour for BTC (lz4) | 40-60 MB per hour (lz4) |
| Region | us-east-1 | ap-northeast-1 |

Both buckets are requester-pays, so downloads are billed to the caller's AWS account. Raw files
are cached under `data/hyperliquid/` so each one is paid for once. At these sizes, a year of hourly
snapshots for the 10 universe members is in the tens of GB, and a week of fills is about 8 GB.

This is what settled D-08: a 5-second, 20-level book is enough to model spread and slippage, so
nothing is recorded in-house.

**Incomplete days.** The asset contexts lose the last hours of some 120 days before April 2025, nearly all from July to
December 2024: 23:59 UTC is missing on 119 of them. Before noon UTC nothing is missing. The last row of an incomplete
hour is older than the hour's end, so comparing its price with Binance's at the end of the hour invents a gap.
`src/venues.py` therefore requires the last minute of the hour and takes its decisions at 08:00 UTC. The hourly
rates agree with those the public API reports as settled (correlation of 0.998 or more in the months checked).

**It happened again in 2026,** seen on 29 December by counting hours, without reading a price, in the files downloaded on 20
October: 30 May, four days of August and 12 of the 16 from 15 to 30 September end early. In those 16 days 52 % of the hours are
missing. From June 2025 to April 2026 Bitcoin has them all. `src/compare.py` refuses to run on days cut short.

## 5. Venue gap: Hyperliquid versus Binance

The Hyperliquid mid is compared with the Binance 1-minute close at every close. The mid comes from
the last snapshot at or before the close, at most 10 s old. The sample is one hour (00:00-01:00
UTC on the 15th) per month, from 2023-05 to 2026-03, so it is entirely before the hold-out.

| Coin | Minutes | Median gap (bps) | 5th pct | 95th pct | Mean \|gap\| | Median HL spread (bps) |
|---|---|---|---|---|---|---|
| BTC | 2,050 | +3.0 | −1.0 | +12.5 | 4.2 | 0.15 |
| ETH | 2,050 | +2.7 | −2.3 | +11.2 | 3.8 | 0.38 |
| SOL | 2,050 | +3.0 | −2.7 | +12.0 | 4.4 | 0.70 |

| Year | Median gap, BTC / ETH / SOL (bps) | Median HL spread, BTC / ETH / SOL (bps) |
|---|---|---|
| 2023 | +2.4 / +2.3 / +2.1 | 2.38 / 2.71 / 3.20 |
| 2024 | +5.4 / +3.2 / +6.2 | 0.16 / 0.35 / 0.69 |
| 2025 | +3.1 / +2.6 / +2.6 | 0.10 / 0.33 / 0.62 |
| 2026 (to March) | +0.5 / +1.0 / −0.2 | 0.14 / 0.48 / 0.11 |

The Hyperliquid spread narrowed by an order of magnitude after 2023.

How to read it:

- **The gap is not a pure venue effect.** Hyperliquid settles in USDC and Binance in USDT, so it
  includes the USDC/USDT rate, plus up to ≈5 s of snapshot age and any difference in perpetual
  premium. Its drift by year is consistent with a varying stablecoin rate, but that is not tested
  here.
- **Consequence for research.** Signals are defined on Binance in relative terms (returns, ATR
  multiples), never as absolute price levels carried across venues. Costs and fills are always
  modelled on Hyperliquid. A typical gap of a few bps is small next to ATR-scale moves, but it is the
  same order as one taker fee (4.5 bps), so it matters for any edge measured in single bps.

## 6. Freeze and hold-out

The research dataset was frozen on **2026-10-18**: Binance monthly archives up to 2026-09.
The hold-out runs from **2026-04-01 to 2026-09-30** and is sealed. `src.data.scan()` serves it
only with `unseal_for=<hypothesis>`, which logs the access in the trial registry and refuses a
second one for the same family (PROTOCOL §3). Data published after the freeze is forward data.

## 7. Equity indices

The series, their licences and what may be published are fixed in [INDICES.md](INDICES.md) §2.
`src.indices` stores each download as a dated copy in `data/indices/<date>/`: the six files as
published plus a manifest with source, time, rows and SHA-256. An existing date is refused, and a file
that changed after its download is not read.

**Frozen copy: 2026-12-23.** The code pins it by the SHA-256 of its manifest. The library publishes no
checksums and rebuilds its history every month, so a download made on another day is not the same
dataset. Reproducing the results from one means pinning it in `src/indices.py` and saying so.

Measured on 23 December 2026 with `uv run python -m src.indices quality`, which prints dates, counts and
agreement between sources, never a mean or cumulative return:

| Check | United States | Europe | Japan | Asia Pacific ex Japan |
|---|---|---|---|---|
| Coverage | 1926-07-01 to 2026-10-30 | 1990-07-02 to 2026-10-30 | same | same |
| Sessions | 26,360 | 9,480 | 9,480 | 9,480 |
| Duplicates, dates out of order, missing codes | 0 | 0 | 0 | 0 |
| Sessions per complete year | 226 to 302 | 260 to 262 | 260 to 262 | 260 to 262 |
| Closures of more than three days | 9 | 0 | 0 | 0 |
| Days with a return of exactly zero | 162 | 54 | 47 | 54 |
| Isolated jumps, over 10 times the typical move around them | 22 | 8 | 5 | 7 |
| of them, undone the next day | 0 | 0 | 2 | 0 |

- **US calendar.** Saturdays are sessions until 24 May 1952 (1,158 of them). The nine closures include
  the bank holiday of March 1933, September 2001 and the storm of October 2012. The year with 226
  sessions is 1968, when the exchange closed on Wednesdays for months.
- **The regions have no calendar of their own.** Their files hold every weekday, holidays included, which
  is why no year has fewer than 260 rows. On a local holiday the return should be only the currency's
  move. A lookback counted in sessions therefore spans less time than in the
  US, by about 4 %. A rule for both should count months or say which it uses.
- **Jumps.** None in the US is undone the next day, which is how a misprinted level would look. The two in
  Japan, 15 March 2011 and 7 April 2025, are days of known market falls and rebounds.
- **The bill is coarse.** RF is published with two decimals of a percent per day, so its annual rate
  can be off by up to 1.3 points either way. The regional files round some months differently: 346
  days, in 17 months, differ from the US file by one step. The excess return, Mkt-RF, is published
  separately and is the only series that gains and costs are measured on (INDICES §3), so this does not
  affect it. Do not build absolute total returns from the RF column without saying this.

**Against a second source,** inside the research period only:

| Check | Result |
|---|---|
| US market against FRED `SP500`, 2016-12-27 to 2026-03-31: sessions in only one of them | 0 |
| Correlation of daily returns | 0.996 |
| Standard deviation of the difference, annualised | 1.8 % |
| Days more than 1 % apart | 0 |
| Dividends: mean excess of the total return over the price index | 1.7 % a year, standard error 0.6 |
| RF against FRED `DTB3`, monthly, 1954-01 to 2026-03: correlation | 0.965 |
| Median gap, RF minus `DTB3` | −0.19 points a year |
| 95 % of months are closer than | 1.7 points a year |

- **Dividends are in.** The excess has the size of a dividend yield. It also contains the return of the
  firms outside the S&P 500, so it is a check of presence, not a measurement of the yield.
- **The bill's gap** is mostly rounding, plus the difference between one and three months of maturity. It
  is widest in the 1980s, when rates were high and moved fast.
- **Not checked:** the US market before December 2016 and the regions have no second source here. FRED
  serves only the last ten years of the index, so later copies will not reach further back.

**Sealed parts.** `research()` serves the United States up to 2026-03-31 and nothing else. `holdout()`
serves the three regions together, once per hypothesis family, and logs it; it is counted apart from
the crypto hold-out. US data from April 2026 has no loader.

## 8. Currencies, indices and metals

Markets new to the project, for the strategies that come out of the level map (FOUNDATIONS D-15,
PROTOCOL §10). `src.markets` downloads, converts, checks and serves them. Measured on 25 December 2026.

### Sources compared

| Source | What it offers | Decision |
|---|---|---|
| [HistData](https://www.histdata.com/) | 1-minute bid bars of currencies since 2000, and of metals, index and oil quotes since 2009-2010; ticks with bid and ask | **Used.** Free download form, no account |
| Dukascopy | Bid and ask, down to ticks | Its data server refuses anonymous requests and points to a bucket that needs AWS credentials and bills the reader |
| Stooq | Daily and some intraday bars | Its `robots.txt` excludes automated clients and the site checks for a browser |
| FRED | Official daily rates and closes, no highs or lows | Used only to check the prices; now from their publishers (§37) |
| Single stocks | No free source without an account was found that includes delisted companies | **Not used.** A sample of survivors would flatter any strategy |

**Licence.** HistData publishes no licence. It says the data is shared free for testing strategies, without
warranty, and charges only for faster access. The files are used for research, downloaded over two
connections with pauses, and never redistributed: neither they nor any series derived from them.

### What is served

| | |
|---|---|
| Markets | EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD, USDCHF, NZDUSD; XAUUSD, XAGUSD; SPXUSD (S&P 500), NSXUSD (Nasdaq 100), GRXEUR (DAX), UKXGBP (FTSE 100), JPXJPY (Nikkei 225), FRXEUR (CAC 40), HKXHKD (Hang Seng), AUXAUD (ASX 200) |
| Bars | 1 minute, **bid** prices, no volume; a minute without quotes has no bar |
| Research | From 2003 (currencies; NZDUSD 2006), 2010 (metals) or 2011 (indices) to **2023-02-17** |
| Damaged | 2023-02-18 to 2023-07-31, served to nobody |
| Withheld | GRXEUR from 2020-06-13 to 2023-12-01, served to nobody: another index under its name |
| Hold-out | **2023-08-01 to 2026-05-31**, sealed for the seventeen markets at once; the DAX has it from 2023-12-03 only |

`markets.scan()` serves the research period only. `unseal_for=<hypothesis>` adds the hold-out, logs the
access and refuses a second one to the same family, whatever markets it names. It is counted apart
from the crypto and index hold-outs. The limits were fixed before any return was read. They are the
same for every market because the markets move together: one that is open would reveal another.

These are quotes for contracts on the index or metal, not exchange prices, so there is no central volume
and no exchange auction. The indices follow the future: until 2018 as it trades, with its discount and its expiries,
and from 2019 close to the cash index (see the false steps below).

### Defects found, and what was done

- **The documented time zone is wrong.** The source declares Eastern Standard Time without daylight
  saving. Compared with the official noon rates and with the weekly opening, the stamps are New York local time
  until 2018, and **London local time minus five hours from 2019 on**. The two agree except during the
  three or four weeks a year when only one of them has changed its clock, when the second is an hour
  behind New York. Read as documented, every summer would be an hour off. After the conversion to UTC, the
  week opens at the expected hour of New York in 97 % or more of the weeks for currencies, over 99 % for
  metals and US indices, and about 90 % for the other three, whose quotes started later at times.
- **2023 lost whole hours.** From 20 February to 28 July 2023, about a quarter of the minutes are
  missing in every market, and up to 40 % in the DAX. Daily highs and lows would be false, so research ends before.
- **The latest files repeat minutes with different prices,** from 28 June 2026. The data ends in May 2026. The
  only other repetition is one identical hour at the end of October, from 2019 on, which is dropped.
- **A few minutes carry impossible prices:** AUDUSD at 39.82 in November 2004, USDCHF at half its price in
  2004. One such minute sets a false high or low for its day. `build` drops every minute whose high or low is more than
  3 % beyond those of both neighbours: nine before the hold-out (USDCHF 3, AUDUSD 2, JPXJPY 2, NZDUSD 1, USDJPY 1)
  and one inside it, in the DAX. Those nine are at least 4.5 % away, and the largest genuine case is 2.4 %.
- **The DAX is not the DAX from 15 June 2020 to 1 December 2023.** `GRXEUR` closes near 12,000 on Friday 12 June and
  opens the next Monday near 3,100, the level of the Euro Stoxx 50. It returns to the level of the DAX on Sunday 3
  December 2023, inside the hold-out, where only the level was read. **Fixed:** `WITHHELD` in `src/markets.py` keeps
  those rows from every reader, the structural checks included, and the raw files are untouched. DAX research
  therefore ends on 12 June 2020. No verdict changes, since the map of levels (H17) measured crypto and currencies
  only. The counts of index levels published before this fix include the wrong rows.
- **The Euro Stoxx 50 is not usable either.** `ETXEUR` jumps from 3,060 to 8,800, the level of the Ibex 35, on 17
  December 2018, and has no file after 1 February 2019. **Rejected.** The missing years are partly inside `GRXEUR`,
  but sixteen months would still be absent, and the hold-out would end four months after it starts.
- **The indices carry false steps at the expiries until 2018.** See "Three more indices" below.
- **A trading day ends at 17:00 in New York** and takes the date on which it ends. `markets.bars` builds 1h, 4h
  and daily bars on that calendar, so Sunday evening belongs to Monday.
- **Oil is rejected.** WTIUSD and BCOUSD jump from one expiry to the next without saying when. In WTI from
  2013 to 2019, 21 daily breaks moved the price more than 0.5 %, all between the 15th and the 22nd of
  the month, when the front contract expires. Each roll shifts every earlier level and books a false
  profit or loss several times its cost. WTI also has no files from 2024 to May 2026. The loader refuses
  both.

### Checks

`uv run python -m src.markets quality`: complete years before 2023, prices compared inside the research
period only. A hole is a session whose main hours lack more than 30 minutes in a row; half-day holidays count
as holes. A misprint is a move over 0.5 % that the next minute takes back,
counted after `build` has dropped the impossible ones.

| Market | Bars (millions) | Sessions | With holes | Misprints | Impossible bars |
|---|---|---|---|---|---|
| EURUSD | 7.07 | 5,181 | 78 | 1 | 0 |
| GBPUSD | 7.01 | 5,183 | 86 | 1 | 0 |
| USDJPY | 7.00 | 5,185 | 92 | 3 | 0 |
| AUDUSD | 6.82 | 5,183 | 131 | 8 | 0 |
| USDCAD | 6.50 | 5,185 | 97 | 2 | 0 |
| USDCHF | 7.00 | 5,176 | 81 | 5 | 0 |
| NZDUSD | 5.83 | 4,408 | 62 | 9 | 0 |
| XAUUSD | 4.59 | 3,356 | 8 | 8 | 0 |
| XAGUSD | 4.38 | 3,356 | 8 | 88 | 0 |
| SPXUSD | 3.41 | 3,087 | 99 | 16 | 0 |
| NSXUSD | 4.01 | 3,087 | 99 | 16 | 0 |
| GRXEUR, to June 2020 | 2.17 | 2,395 | 9 | 15 | 0 |
| UKXGBP | 2.93 | 3,041 | 26 | 6 | 0 |
| JPXJPY | 3.13 | 3,088 | 28 | 28 | 0 |
| FRXEUR | 2.54 | 3,068 | 26 | 19 | 0 |
| HKXHKD | 2.04 | 2,955 | 127 | 4 | 0 |
| AUXAUD | 3.10 | 3,035 | 99 | 16 | 0 |

- Most holes in currencies are from 2003 to 2006, and minutes without quotes are common until 2008-2011.
  Hourly and daily bars are sound then; a 1-minute stop is less precise.
- Quoting hours changed. The DAX was quoted for 14 hours a day in most years and for 21 in others, and the FTSE
  went from 13 to 21 in 2019. An indicator over 24 hours is not comparable across those dates.

| Against FRED, last price of the hour | Days | Median gap (bp) | 99th percentile (bp) |
|---|---|---|---|
| Seven currencies, noon New York | 4,291 to 5,044 | 0.8 to 2.6 | 6.1 to 12.4 |
| SPXUSD, 16:00 New York, from December 2016 | 1,530 | 2.6 | 23.7 |
| NSXUSD, 16:00 New York | 3,023 | 4.7 | 31.0 |
| JPXJPY, 15:00 Tokyo | 2,936 | 5.7 | 86.4 |

The gap of the Nikkei widens in March and September, the dividend months, as a future does. **Not checked against
a second source:** gold and silver.

**Identity.** The same command counts, for every market, the days with a price outside limits that its history
never crossed (`LEVELS`, all dates) and the daily changes over 15 % (before the hold-out only). In the markets
served, no day is outside. Three changes exceed 15 %, all real: the Swiss franc on 15 January 2015, and silver on 23
September 2011 and 11 August 2020. The check finds both defects above. It would miss a swap between two indices of
similar level, such as the FTSE and the ASX, so the next table compares year ends, which cover up to 2022 and
not the hold-out.

### Three more indices

Added on 25 December 2026: the CAC 40, the Hang Seng and the ASX 200. The research dates and the hold-out are those of
the other markets, sealed before any return was read.

| Year ends against the published close | Years | Gap (bp) |
|---|---|---|
| FRXEUR | 2011-2022 | -22 to +14; -125 in 2018, whose last session is missing |
| HKXHKD | 2011-2022 | -28 to +24 |
| AUXAUD | 2011-2018, 2019-2022 | -95 to -54, then -25 to +28 |
| GRXEUR | 2011-2019 | -39 to +56; -124 in 2019, compared one day late |
| UKXGBP | 2011-2017, 2018-2022 | -135 to -67, then -17 to +6 |
| ETXEUR (rejected) | 2011-2017, 2018 | -91 to +50, then +18,526 |

The closes come from the index tables of Wikipedia (Hang Seng after 2017: Statista) and, for the ASX, from the
[month-end statistics](https://www.asx.com.au/about/market-statistics/historical-market-statistics.html) of the exchange.

- **No index repeats another.** The highest correlation of daily changes among those served is 0.93, between the DAX and
  the CAC 40 and between the two US indices. For sizing, the European three (0.84 to 0.93) are close to one bet.
- **The clock is right.** The first quote of the day is at 08:00 in Paris, 09:15 in Hong Kong and 09:50 in Sydney, in
  winter, in summer and in the weeks when only New York or London has changed its clock.
- **Hong Kong stops at noon.** Since 5 March 2012 the quotes break from 12:00 to 13:00 in 97 % of the sessions. From
  7 March 2011 the exchange stopped from 12:00 to 13:30, and only 114 of 246 sessions show it exactly. Before that the exchange opened at 10:00 and reopened at 14:30, and the quotes break at irregular
  hours. The checks join both halves of the session. Of its 127 sessions with holes, 69 are in 2011, so **2011 is
  weak in Hong Kong**.
- **The close of a session is not the official close.** Hong Kong (since July 2016), Paris and Sydney end with an
  auction 5 to 12 minutes after the hour used here. Tokyo has closed at 15:30 since 5 November 2024, inside the
  hold-out, while `HOURS` holds 15:00.
- **False steps at the expiries until 2018.** Against the month ends of the exchange, 120 from 2011 to 2020, the ASX is 28 to
  145 bp below the cash index at the end of December, January, June and July until 2018, and close to it or above it
  at the end of May: the discount of a future that goes over to the next contract without adjustment. On the expiry day the
  quotes reopen with a median change of -91 bp in June and -31 bp in December. The same shows in the FTSE in
  December (-43 bp), the S&P 500 in September (-35 bp) and the Nikkei in March (-22 bp), over eight years each. From
  2019 those months no longer stand out, and 19 of 24 month ends are within 30 bp of the exchange. No holder of a contract gains or loses
  that step. **A strategy that holds one night must leave out the nights around the expiries, by calendar;** one that
  holds for weeks cannot use these indices before 2019 without correcting it.

### Costs

`markets.round_trip()`: two commissions and one spread. The commission is the published tariff of
Interactive Brokers for contracts for difference
([indices](https://www.interactivebrokers.co.uk/en/pricing/commissions-cfd-index.php),
[metals](https://www.interactivebrokers.co.uk/en/pricing/commissions-cfd-metals.php),
[currencies](https://www.interactivebrokers.co.uk/en/pricing/commissions-cfd-forex.php)), smallest tier. The spread
is the median quote per minute in the ticks of the source, the larger of October 2013 and October 2023
(`uv run python -m src.markets spreads`).

| Market | Commission, each side (bp) | Spread 2013 / 2023 (bp) | Round trip (bp) |
|---|---|---|---|
| EURUSD | 0.2 | 1.25 / 0.28 | 1.7 |
| GBPUSD | 0.2 | 1.86 / 0.74 | 2.3 |
| USDJPY | 0.2 | 2.04 / 0.34 | 2.4 |
| AUDUSD | 0.2 | 2.11 / 1.58 | 2.5 |
| USDCAD | 0.2 | 2.90 / 0.87 | 3.3 |
| USDCHF | 0.2 | 3.32 / 1.00 | 3.7 |
| NZDUSD | 0.2 | 3.61 / 1.88 | 4.0 |
| XAUUSD | 1.5 | 3.87 / 1.61 | 6.9 |
| XAGUSD | 3.0 | 20.52 / 13.24 | 26.5 |
| SPXUSD | 0.5 | 1.47 / 1.20 | 2.5 |
| NSXUSD | 1.0 | 0.78 / 2.28 | 4.3 |
| GRXEUR | 0.5 | 0.58 / 1.72 (2019) | 2.7 |
| UKXGBP | 0.5 | 0.78 / 1.95 | 3.0 |
| JPXJPY | 1.0 | 6.96 / 2.27 | 9.0 |
| FRXEUR | 1.0 | 1.19 / 1.68 (2022) | 3.7 |
| HKXHKD | 1.0 | 4.32 / 6.66 (2022) | 8.7 |
| AUXAUD | 1.0 | 5.71 / 6.08 (2022) | 8.1 |

- **Not included:** slippage beyond the quote, which matters in stops and at the opening after a weekend; and the
  minimum ticket, about 2 USD in currencies and metals, which weighs on small sizes.
- **Overnight financing** is the benchmark rate plus or minus 1.5 % a year in indices and metals, and the rate
  difference plus or minus 1 % in currencies (`FINANCING` holds only the markup). Retail clients under MiFID
  pay one more point in the currency and metal tariffs. The benchmark is not modelled yet: a strategy that
  holds for days must add it before its test.
- Two sampled months are not a history of spreads, and a quote is not a fill.

**At the close of each exchange** (`uv run python -m src.markets closes`): the median spread, in basis points, in the five
minutes before the end of the session. One month a year from 2011 to 2022, fixed before any was read: February, May,
August and November in turn, which avoids the quarterly expiries.

| Market | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | Median |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| SPXUSD | 1.9 | 1.9 | 1.5 | 1.2 | 1.2 | 1.2 | 1.0 | 0.9 | 1.7 | 1.7 | 1.1 | 1.3 | 1.3 |
| NSXUSD | 1.1 | 1.0 | 0.8 | 0.7 | 0.7 | 0.7 | 0.5 | 0.4 | 1.5 | 1.5 | 1.0 | 1.3 | 0.9 |
| GRXEUR | 0.7 | 0.8 | 0.6 | 1.6 | 1.4 | 1.5 | 1.2 | 1.3 | 1.0 | 1.2 | - | - | 1.2 |
| UKXGBP | 0.8 | 0.9 | 0.8 | 0.8 | 0.7 | 0.8 | 0.7 | 0.7 | 1.4 | 2.0 | 1.7 | 1.4 | 0.8 |
| JPXJPY | 8.5 | 11.3 | 7.3 | 2.9 | 2.8 | 3.0 | 2.6 | 2.3 | 2.8 | 3.5 | 2.6 | 2.5 | 2.9 |
| FRXEUR | 2.4 | 1.7 | 1.2 | 1.2 | 1.1 | 1.2 | 1.0 | 1.0 | 2.0 | 3.3 | 1.5 | 1.5 | 1.4 |
| HKXHKD | 2.2 | 5.3 | 4.6 | 2.1 | 2.0 | 2.5 | 1.8 | 1.9 | 3.9 | 4.6 | 4.2 | 6.3 | 3.2 |
| AUXAUD | 4.1 | 4.8 | 5.9 | 1.8 | 1.7 | 1.9 | 1.8 | 1.7 | 2.4 | 2.8 | 2.3 | 2.3 | 2.3 |
| ETXEUR (rejected) | 6.6 | 9.3 | 7.1 | 9.7 | 8.7 | 10.3 | 8.7 | 9.4 | 8.4 | - | - | - | 8.7 |

- **After the close it is wider from 2019** where the exchange is the main source of the price: 2.3 to 3.7 bp in the FTSE,
  1.9 to 2.4 in the DAX and 1.6 to 2.4 in the S&P 500. In the others both sides are nearly equal,
  except the CAC 40 in 2020 (3.3 and 4.6).
- The first year of the new feed is 2019: spreads rise then in seven of the eight, so the average of the whole period
  understates the cost of the recent years.

## 9. Liquidity and positioning in crypto

Order-book depth, open interest and long/short ratios of the top 10 (FOUNDATIONS D-16). `src.liquidity` downloads,
checks and serves them. Measured on 25 December 2026, on research dates only: no file from the
hold-out onwards is ever requested.

| | `metrics` | `bookDepth` |
|---|---|---|
| Content | Open interest, three long/short ratios, taker buy/sell ratio | USDT resting within 1, 2, 3, 4 and 5 % of price, each side; 0.2 % only from 15 January 2026 |
| Every | 5 minutes | 30 seconds |
| Since | 2021-12-01; Bitcoin, 2020-09-01 | 2023-01-01 |
| Downloaded | Months in the top 10, plus the month before each entry | The same |
| Symbols, symbol-months | 89, 698 | 75, 506 |

**Integrity.** The files are daily and small, so each one is checked against the MD5 that the server sends with it
instead of a second request for its SHA-256. On 224 files the two sources of truth never disagreed.

### What each timestamp means

Checked against the 1-minute klines (`data/quality/metrics_clocks.csv`):

- **Open interest** is the value at the stamp: the mark price it implies is the close of that minute, with a median
  gap of 1.7 bps across symbols.
- **The taker ratio covers the 5 minutes before the stamp,** not the ones after it: the median gap with the ratio
  computed from the klines is 0.005 %.
- **Publication time is not recorded.** `time` is the stamp plus 5 minutes, so a row is never used before one full
  interval has passed. Live delays have not been measured.
- **A depth snapshot shows the book 0 to 10 seconds before its stamp,** judging by the lag at which its implied
  price fits the klines best. `time` is the stamp.

`attach()` gives each bar the last row known at its close. Rows older than 10 minutes (metrics) or 2 minutes
(depth) count as missing, so an outage is never filled with an old value.

### Broken books

The archive's copy of the book sometimes stops updating, on one side or both, and repeats the same volume while
the market moves on. The longest spells:

| Dates (UTC) | What happened |
|---|---|
| 16 April to 19 May 2025 | Every coin downloaded for those days, both sides, the whole spell |
| 10 to 15 October 2025 | Ten of twelve coins, usually one side. In Bitcoin and XRP the bid freezes and the book shows 99 % of the volume within 1 % on the ask |
| 31 October to 1 December 2025, 12:08 | Ether alone, the bid |

The second falls on the largest liquidation cascade of the sample, so an unfiltered study would find an imbalance
signal there that never existed.

`load()` drops two kinds of snapshot, using only earlier snapshots and closed minutes:

- **Wrong price:** the price implied by the snapshot is more than 1 % from the last closed minute (3.1 % of
  43 million snapshots).
- **Frozen side:** the volume within 1 % on a side has not changed in 10 snapshots. The price rule alone misses 50,513 of
  these, mostly from 16 to 22 April 2025, when the market kept returning to where the book had frozen.

The filter has limits. It also drops true snapshots taken while price jumps more than 1 % within the minute, it lets through
the first 5 minutes of a freeze, and it cannot see a book that moves but is wrong by less than 1 %.

### Coverage

Share of 15-minute bars with a usable value, over the downloaded months:

| Year | Open interest | Ratio of all accounts | Ratios of top accounts | Taker ratio | Depth, 1 to 5 % |
|---|---|---|---|---|---|
| 2020 | 99.9 % | 99.9 % | 99.9 % | 99.9 % | none |
| 2021 | 99.9 % | 98.1 % | 98.1 % | 98.1 % | none |
| 2022 | 100.0 % | 100.0 % | 18.0 % | 69.3 % | none |
| 2023 | 100.0 % | 100.0 % | 100.0 % | 100.0 % | 96.9 % |
| 2024 | 99.8 % | 99.9 % | 99.9 % | 99.9 % | 99.6 % |
| 2025 | 100.0 % | 100.0 % | 100.0 % | 100.0 % | 89.1 % |
| 2026 | 100.0 % | 100.0 % | 100.0 % | 100.0 % | 98.5 % |

- **Ratios of top accounts** are mostly missing in 2022: nothing or almost nothing from February to May and from July to
  November, and between half and 80 % in January, June and December. The taker ratio fails from January to May, but the
  klines give the same figure.
- **Depth** is below 97 % in January to March 2023 (85 to 96 %), June 2024 (97 %), April and May 2025 (51 and 40 %) and October
  and November 2025 (84 and 90 %). Any result on 2025 rests on what is left.
- Failed readings of open interest are archived as zeros, which would look like a total liquidation. `load()` serves them
  as missing.

### What this data cannot answer

- **Walls at a price.** The depth is cumulative over wide bands.
- **Where positions would be liquidated.** Commercial liquidation heatmaps are the output of a model, not
  observations.
- **Trade sizes.** They need `aggTrades`, about 223 GB compressed for the universe since September 2020 (estimated from
  48 sampled symbol-months). Volume delta does not: the 1-minute klines already carry the taker buy volume.
- **Liquidations of USDT contracts.** Binance publishes none. It does for coin-margined contracts, from 2023-06-25
  to 2024-10-14 (`futures/cm/daily/liquidationSnapshot`).
  They serve to check what a fall in open interest means, in Bitcoin and Ether. The hours in which price falls at
  least two standard deviations and open interest at least 1 % are about 1 % of all hours, and hold 10 % (Bitcoin) and 26 %
  (Ether) of the volume liquidated. With the same fall in price but not in open interest, 9 and 13 %, over 1.4 to 1.5 % of the hours.
  It is a proxy: other contracts, two coins and sixteen months.

### Other free sources, not used

| Source | What it offers | Why not |
|---|---|---|
| Bybit daily files | The full book of its perpetuals every 100 ms, 500 levels (200 since August 2025), at least since January 2023 | 90 to 290 MB a day for Bitcoin alone, and another venue. The only free route found to walls at a price |
| Tardis | Books and liquidations of Binance USDT contracts | Without a key, only the first day of each month |
| Binance `bookTicker` | Best bid and ask | Starts in 2023-05 and is no longer updated |

## 10. VIX futures, the 10-year yield and the cost of small published effects

Data for one portfolio of three effects already published: pension funds rebalancing between stocks and bonds, the
currency fixings, and the premium in VIX futures (FOUNDATIONS D-17). `src.flows` downloads, checks and serves it.
Measured on 25 December 2026. **No return of any of the three was computed,** only counts, costs, volatility and timing.
**The currency piece is dropped on costs alone** (below).

### Sources

| Series | Source | Dates | Terms |
|---|---|---|---|
| 252 monthly VIX futures, daily | Cboe: [archive](https://www.cboe.com/us/futures/market_statistics/historical_data/) to 2013, one file per contract since | Expiries of 2006 to 2026; 2004 and 2005 lack eight | [Website terms](https://www.cboe.com/terms/): one copy for personal, non-commercial use in connection with Cboe's products; no redistribution, no derived product |
| VIX index, daily | Cboe | From 1990 | The same |
| 10-year constant-maturity yield, `DGS10` | Federal Reserve, H.15 (§37) | From 1962 | §37 |
| US stocks and the bill | The French library, frozen copy of INDICES §2 | From 1926 | INDICES §2 |
| S&P 500 by minutes | §8 | From 2011 | §8 |

The terms of Cboe are narrow, so its files are kept as one read-only copy, nothing derived from them is stored, and only
aggregate statistics are published. A use beyond personal research would need its written consent.

The snapshot is dated, never overwritten, and pinned by the SHA-256 of its manifest.

### What is served

`flows.load()` returns every series up to **2023-02-17**. `load("H<n>")` adds **2023-08-01 to 2026-05-31** for all of them in a
single logged access, the one of §8, so a family cannot open one piece after having seen another. Later dates are served to
nobody. US stocks from August 2023 to March 2026 belong to the research period of INDICES §4; for this portfolio they are sealed.

- **Futures before 26 March 2007 are divided by ten,** the scale on which they were quoted until then. The settlements
  join without a step.
- **`expiry` is the last date of the contract's file.** It matches the published calendar, 30 days before the third Friday
  of the next month, except in seven contracts that settled a day earlier because of a holiday.
- **The yield is taken at about 15:30 New York time**
  ([Treasury](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics)), half an hour before
  the stock market closes.
- **VIX futures settled at 16:15 New York time and, by a
  [rule change](https://cftc.gov/filings/orgrules/rule092420cfedcm001.pdf) effective on or after 7 October 2020, settle at 16:00.**
  The stock series closes at 16:00, so hedges before the change miss 15 minutes. That adds noise (13.5 bp a day), not a gain.

### Checks

`uv run python -m src.flows quality`: structure, sealed dates included, and never a return.

| Check | Result |
|---|---|
| VIX futures: rows, duplicates | 45,369 to May 2026, none |
| US sessions since 2006 without VIX futures, or without the index | None of 5,133, none |
| Rows without a settlement price | 356; none in the contract that the published strategy trades |
| That contract (first with ten business days left): days without volume | 2 of 5,136, in 2006 and 2007 |
| The same: settlement outside the day's range | 52 days, never by more than 1 % |
| Both Cboe routes, four contracts of 2013 | The 539 common rows agree in settlement and volume |
| Moves over 10 % undone the next session | 38. Those before the hold-out fall on days of market stress, such as August 2011 and March 2020, or in contracts without trades |
| Yield against the Treasury's own file, 2008 and 2020 | 502 days, all equal |
| US sessions since 1997 without a yield | 55 of 7,398, bond holidays above all: the last yield is carried forward |

- **Volume in VIX futures is thin at first:** a median of 217 contracts a day in 2006 and 1,000 to 1,500 in 2007-2009, against
  more than 37,000 from 2012.
- **A yield is not a price.** The bond is a 10-year note at par, repriced each day at the new yield. Its duration, 8.4 years in
  the median, is longer than that of the future on the 10-year note, so replicating it takes a larger notional of the future.

### Spreads at the fixing hours

`uv run python -m src.markets fixes`: four months a year from 2003 to 2022, 160 files of ticks, in the five minutes before and
after each hour. Mean quoted spread, in basis points:

| | 02:00 New York | 14:15 Frankfurt | 16:00 London | Before 17:00 New York | After 17:00 |
|---|---|---|---|---|---|
| EURUSD, 2015-2022 | 0.35 | 0.30 | 0.30 | 0.88 | 2.23 |
| GBPUSD, 2015-2022 | 0.80 | 0.64 | 0.61 | 1.80 | 4.73 |

- **Until 2014 the source quotes an almost flat spread,** the same at every hour of the day: a dealer's price list, not a market.
  Costs at those hours can be measured only from 2015.
- **The spread jumps after 17:00,** when the trading day changes, and on Fridays there is no market. An exit has to come before.
- Files up to 2009 often swap the bid and ask columns. Only the size of the gap is used.

**The currency piece does not cover its costs.** It trades four times a day. The effect published by Krohn, Mueller and Whelan
([version of 2022](https://www.wu.ac.at/fileadmin/wu/d/ri/isk/VSFX_2022/Paper/Session_III_1a_Krohn__foreign_Exchange_Fixings_Returns_Around_The_Clock_0712.pdf),
Tables II and IV) is 6.26 bp a day in EURUSD and 4.95 in GBPUSD over 1999-2019. Their split by years covers only the average of nine
currencies, so each pair is scaled by it:

| Basis points a day | Cost: half of each spread plus 0.2 a trade | Published, scaled | Two thirds of it |
|---|---|---|---|
| EURUSD 2004-2009 | 5.3 | 6.8 | 4.5 |
| EURUSD 2010-2013 | 4.0 | 3.2 | 2.1 |
| EURUSD 2014-2019 | 2.0 | 3.8 | 2.5 |
| GBPUSD 2004-2009 | 6.2 | 5.3 | 3.6 |
| GBPUSD 2010-2013 | 5.5 | 2.5 | 1.7 |
| GBPUSD 2014-2019 | 2.9 | 3.0 | 2.0 |

At two thirds of the published size, the allowance used for every piece, the pair loses in all three periods. The authors reach
the same conclusion for whoever pays the spread: −0.98 bp a day in GBPUSD over 2006-2019 (their Table X). EURUSD alone would leave about
0.5 bp a day over eight years. Keeping one currency because it is the cheap one adds a choice and no power. A desk with
better prices than these could reach another answer.

### Costs of the futures

One way, applied to every change of position (`flows.STOCK_BP`, `BOND_BP`, `VIX_POINTS`):

| Leg | Cost | Basis |
|---|---|---|
| Stocks, 1997-2012 | 2.5 bp | Half a tick of 0.25 points plus 2.24 USD, over the lowest close of the period (676.53, March 2009) |
| Stocks, from 2013 | 1.2 bp | The same over 1,423, the lowest price in the research data since then |
| Bond | 1.5 bp | Half the average spread of the 10-year note, 2.44 bp until 2000 and 1.78 since, plus commission. In the future, half a tick is 0.8 bp, which leaves room for its larger notional |
| VIX futures, 2006-2011 | 0.0525 points | Half of 0.10, the spread exceeded on one day in ten at the close; the average was 0.062 |
| VIX futures, from 2012 | 0.0275 points | Half of 0.05, the median spread at the close in 2011-2014 and one tick |

- **Sources.** The spread of the E-mini S&P 500 is almost always one tick, at any hour, in 2004-2018
  ([Market Return Around the Clock](https://portal.northernfinanceassociation.org/viewp.php?n=2240010836)). Treasury note: New York Fed
  [Staff Report 827](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr827.pdf), Table 2. VIX futures:
  [Simon and Campasano](https://www.efmaefm.org/0EFMAMEETINGS/EFMA%20ANNUAL%20MEETINGS/2013-Reading/papers/EFMA2013_0164_fullpaper.pdf) and
  [CFTC staff](https://www.cftc.gov/idc/groups/public/@economicanalysis/documents/file/oce_volderivatives.pdf). Commissions: the
  [broker's tariff](https://www.interactivebrokers.com/en/pricing/commissions-futures.php), 0.85 USD a contract plus 1.38 of exchange fee in the
  E-mini, and [1.51](https://www.cboe.com/us/futures/membership/fee_schedule/) in VIX futures. For the bond future, the total of the E-mini is assumed.
- **Rolls.** Stock and bond futures change contract four times a year. Each roll costs two trades on what is held.
- **Today's commission is applied to the whole past,** when it was higher. At the median price of 18.8, the VIX cost is 28 and 15 bp.
- **Not measured:** the spread of the E-mini before 2004, and that of VIX futures after 2014 or in a crisis. Every result is also reported
  at twice these costs.

## 11. Ten-year government bonds of six countries, and the month-end effect

Data for one published effect: index funds and insurers buy long bonds on the last session of the month, when the indices they
follow are rebalanced, and prices rise in the sessions before
([Hartley and Schwarz](https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf), United States,
1990-2018). `src.bonds` downloads, checks and serves it. Measured on 25 December 2026. **No return of the last days of any month
was computed,** only counts, costs, volatility, timing and power. **No strategy was registered:** the test would miss a realistic
effect more often than it would find it (below).

### Sources

| Country | 10-year yield | From | Taken at | Terms |
|---|---|---|---|---|
| United States | [Federal Reserve](https://www.federalreserve.gov/data/nominal-yield-curve.htm), par yield of its fitted curve (`SVENPY10`) | 1971-08 | End of day: New York Fed quotes since December 1987, CRSP before ([paper](https://www.federalreserve.gov/pubs/feds/2006/200628/200628pap.pdf)) | Public domain |
| Germany | [Riksbank](https://www.riksbank.se/en-gb/statistics/), benchmark bond (`DEGVB10Y`) | 1991-01 | Afternoon (measured, below) | Free use, source cited |
| United Kingdom | [Bank of England](https://www.bankofengland.co.uk/statistics/yield-curves), zero-coupon yield, continuously compounded | 1979-01 | Close of business, as its pages say of market yields; afternoon (measured) | [Non-commercial use](https://www.bankofengland.co.uk/legal) |
| Japan | [Ministry of Finance](https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/qa.htm), constant maturity, semi-annual | 1986-07 | 15:00 Tokyo, the market close | No explicit licence found; not redistributed |
| Canada | [Bank of Canada](https://www.bankofcanada.ca/rates/interest-rates/canadian-bonds/), benchmark bond | 2001-01 | Closing mid-market yield; hour not stated | Property of CanDeal, for reference only: no commercial use or redistribution |
| Sweden | Riksbank, benchmark bond (`SEGVB10YC`) | 1987-01 | Afternoon (measured) | As Germany |

**Short rates,** to finance the position: 3-month deposits in dollars, euros, pounds and yen (Riksbank), 3-month Treasury bills in
Canada and Sweden (Bank of Canada, Riksbank) and, for Germany until 1998, the monthly 3-month interbank average of
the OECD (§37), used only once its month has ended. The published study uses overnight
repo, for which no free series covers the period. A deposit rate usually sits above it, so it charges the position slightly more: 0.2
points a year are 0.2 bp over four days.

The snapshot is dated, never overwritten and pinned by the SHA-256 of its manifest. No yield is stored elsewhere or republished.

### The hour of each curve

What moves a price at the close of the last session is lost if that day's yield was taken at noon. Where the publisher gives no hour, it was
measured: US payrolls come out at 08:30 in New York, early afternoon in Europe, so a yield taken later reacts the same day and one taken
earlier reacts the next. Correlation of each daily change with that of the US yield, on the first Fridays of the month:

| Same day / next day | 1988-1997 | 1998-2004 | 2005-2010 | 2011-2016 | 2017-2023 |
|---|---|---|---|---|---|
| Germany, Bundesbank curve | | 0.33 / 0.58 | 0.31 / 0.61 | −0.04 / 0.69 | 0.30 / 0.62 |
| Germany, Riksbank series | 0.63 / 0.07 | 0.77 / 0.10 | 0.67 / 0.16 | 0.76 / −0.02 | 0.78 / 0.08 |
| United Kingdom | 0.45 / −0.07 | 0.72 / 0.02 | 0.47 / 0.09 | 0.77 / 0.05 | 0.79 / −0.08 |
| Sweden | 0.34 / 0.20 | 0.70 / 0.26 | 0.57 / 0.35 | 0.65 / 0.21 | 0.37 / 0.23 |
| Canada | | 0.92 / −0.18 | 0.85 / 0.10 | 0.89 / −0.13 | 0.85 / 0.02 |
| Japan | 0.11 / 0.37 | 0.18 / 0.27 | 0.21 / 0.54 | −0.10 / 0.69 | 0.26 / 0.50 |

- **The Bundesbank's curve is a noon curve in every period.** Its reference prices are
  [fixed around noon](https://www.bundesbank.de/en/service/federal-securities/prices-and-yields). Germany therefore uses the afternoon
  series that the Riksbank publishes, and the Bundesbank's serves only as a check and as the German calendar.
- **No other yield shows a change of hour.** Japan reacts the next day because its market closes before the US opens.
- Canada's test cannot tell mid-morning from the close, since payrolls come out at 08:30 there too. The publisher says closing yields.
- **Sweden's reaction is the least clean.** Part of its trading may fall on the next day.

### What is served

`bonds.load()` returns each country up to **2023-02-17**. `load("H<n>")` adds **2023-08-01 to 2026-05-31** in one logged access, shared
with §8 and §10. Later dates are served to nobody.

- **Calendar.** One row per planned session of each country, so the last session of a month is known in advance from its holidays.
  Closures decided at the last moment and gaps in a source keep their row without a yield, and an order waits for the next session that
  has one: from 1990 to the end of the research period, three month ends in the United States, six in Germany and two in Sweden.
- **Germany starts in 1991.** One session in seven is missing before. The Riksbank skips Swedish holidays on which Germany trades.
- **From yield to return** (`bonds.hold`). A yield of a bond with coupons buys a bond at par, and a zero-coupon yield a bond without
  them, which moves 10 % for each point instead of about 8.4 %. Both are repriced as they age, less the short rate. The slope of the curve
  over the days held is ignored, which understates the gain by 1 bp at a slope of 10 bp a year.
- **Benchmark bonds** (Germany, Canada, Sweden) change from time to time, and part of the change in yield on that day is the new bond.

### Checks

`uv run python -m src.bonds quality`: structure, sealed dates included, and never a return.

| | US | Germany | UK | Japan | Canada | Sweden |
|---|---|---|---|---|---|---|
| Sessions to May 2026 | 13,678 | 8,981 | 11,981 | 9,795 | 6,354 | 9,880 |
| Without a yield | 11 | 130 | 0 | 0 | 0 | 8 |
| Yield unchanged from the day before | 0.1 % | 3.1 % | 0.0 % | 5.6 % | 8.9 % | 3.8 % |
| Moves over 0.2 points undone the next day | 3 | 1 | 4 | 1 | 0 | 5 |
| Correlation with a second source, 1 and 3 sessions | 0.93, 0.97 | 0.43, 0.79 | 0.95, 0.97 | 0.84, 0.88 | none | none |

- **The price formula reproduces the Bundesbank's own list** of 2 May 2022 within the rounding of its yields: four bonds with coupons of 0 to 5.5 %.
- Germany's low daily correlation is the difference in hour: the second source is the noon curve.
- Two of the five Swedish reversals are consecutive days, 29 and 30 March 1995, and look like a misprint. They were left as published.

### Costs

One way, in basis points of a 10-year bond at par (`bonds.COST_BP`). A position in the United Kingdom, a zero-coupon bond, pays 10/8.4 of it.

| Country | Cost | Basis |
|---|---|---|
| United States | 1.5 | §10. Half of the 3.03 bp average spread of the note in [BIS Working Paper 1229](https://www.bis.org/publications/working-paper-1229-through-stormy-seas-how-fragile-liquidity-across-asset-classes-and-time_1.pdf), Table 1 |
| Germany | 1.2 | Bund future: half a tick of 0.01, scaled to the duration of the bond, plus commission, about 0.7, with a margin for the [slightly wider spreads of the 1990s](https://www.bauer.uh.edu/spirrong/dtbtip2.pdf) |
| United Kingdom | 2.2, then 1.2 from 1999 | Long gilt future, almost always [one tick wide](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2018/liquidity-resilience-in-the-uk-gilt-futures-market-evidence-from-the-order-book.pdf): 1/32 before decimal pricing and 0.01 since |
| Japan | 1.5 | JGB future, [one tick of 0.01 yen](https://www.boj.or.jp/en/research/wps_rev/wps_2015/data/wp15e02.pdf), on a bond of about seven years, with a margin for early years |
| Canada | 4.2 | Half of the [1 bp of yield](https://www.bankofcanada.ca/wp-content/uploads/2010/06/r954a.pdf) between bid and offer on long benchmark bonds |
| Sweden | 5.0 | Half of the [0.08 to 0.10 points](https://www.imf.org/external/np/seminars/eng/2008/bondmkt/pdf/olofsson.pdf) quoted on 10-year bonds. No liquid future was found |

- **The bonds themselves cost more than their futures:** half of the spread is 2.3 bp in Germany, 3.7 in the United Kingdom and 5.5 in Japan (same BIS table).
- **Commissions are an assumption,** about 0.2 bp a trade, as in §10. The margins are judgement, not measurements.

### Power

The book buys each country three sessions before the last of the month, sells at the last one, at equal risk, as strategy trial number 9: a z of
3.17 is needed. Months are simulated from January 1990 to December 2022 with real windows of three sessions, drawn at random between
the fourth session and the last six, with the same position in every country and a random sign. This keeps volatility, tails and correlation, and
shows nothing about the end of the month. Volatility there, the only thing measured on those days, is 0.93 to 0.98 of that of the random windows.

| | US | Germany | UK | Japan | Canada | Sweden |
|---|---|---|---|---|---|---|
| Volatility of one window, % | 0.80 | 0.64 | 0.95 | 0.47 | 0.68 | 0.77 |
| Round trip, bp | 3.0 | 2.4 | 3.5 | 3.0 | 8.4 | 10.0 |
| Costs in units of Sharpe ratio | 0.14 | 0.14 | 0.13 | 0.28 | 0.45 | 0.50 |

**Canada and Sweden drop out on costs:** they take 0.45 and 0.50 from an expected gross Sharpe ratio of 0.59, two thirds of the published 0.88.
The study reports 0.17 % a month in futures against 0.25 %. That is no weaker per unit of risk, because its bond is a zero-coupon with a duration of ten
years and its future has one of about six.

Probability of meeting every criterion (both z tests, two thirds of the years, every decade, and without each country):

| True effect in each country | US alone | Six countries | US, Germany, UK, Japan | The four, double costs |
|---|---|---|---|---|
| Two thirds of the published Sharpe ratio, 0.59 | 18 % | 19 % | **39 %** | 6 % |
| Two thirds of the published price move, 14 bp, in every country | 30 % | 78 % | 95 % | 68 % |
| Halfway between the two | 24 % | 47 % | 77 % | 29 % |
| The first in the US, none elsewhere | | | 0 % | |

**No strategy was registered.** The rule was fixed before these figures: at two thirds of the published effect, the criteria have to be met at
least half of the time. The effect had been defined by its Sharpe ratio in the calculation that opened this line, and on that definition the best set of
countries reaches 39 %, or 50 % counting a single z test alone.

- **The answer depends on an assumption that cannot be checked without reading the result.** If the price moved by the same amount
  everywhere, instead of in proportion to each market's risk, the test would have power to spare. No study of this effect was found for Japan or the
  United Kingdom, so the generous case has no support. Choosing it after seeing the first row would be relaxing the rule.
- **It is close to the line on costs as well.** At half these costs, which is more than the futures of the four countries are likely to allow, the first
  row reaches 63 %. Starting in 1986 gives 46 %.
- The data stay unread at the end of the month, and the hold-out sealed. No trial was spent.

## 12. Nineteen markets for one book of trend and carry

Data for two published premia held together: following trends of 1, 3 and 12 months, and holding what pays more interest against
what pays less. `src.premia` downloads, checks and serves it. Measured on 25 December 2026. **No gain of the book, of its pieces or
of any market was computed,** only counts, costs, volatility, sizes and power. **No strategy was registered:** the test would find a
realistic effect slightly less than half of the time (below).

### Sources

| Series | Source | Terms |
|---|---|---|
| Nine currencies against the dollar, noon in New York | Federal Reserve, H.10 (§37) | §37 |
| German mark until 1998, Frankfurt fixing | [Bundesbank](https://api.statistiken.bundesbank.de/rest/data/BBEX3/D.USD.DEM.AA.AC.000?format=csv&lang=en), joined to the euro at 1.95583 | Not found stated for this file; not redistributed |
| 3-month interbank rates, monthly averages; the call rate where there is none (pound from 2026-03, franc to 1999-06, krona to 1981) | OECD; the pound before 1986, Bank of England (§37) | §37 |
| 3-month yen deposit, and the 10-year yields of the US, Germany, UK and Japan | §11 | §11 |
| Nikkei 225 | [FRED](https://fred.stlouisfed.org/series/NIKKEI225) | Copyright of Nikkei Inc.: no permitted source found, and its removal is proposed (§37) |
| US stocks over the bill | INDICES §2 | INDICES §2 |
| Crude oil, heating oil, gasoline and natural gas: nearest and second futures | [EIA](https://www.eia.gov/dnav/pet/pet_pri_fut_s1_d.htm), **until 5 April 2024** | [Public domain](https://webarchive.library.unt.edu/web/20121027102427/http:/www.eia.gov/about/copyrights_reuse.cfm) |

The EIA refused the automated reading of its page on terms, so that line comes from an archived copy.
The snapshot is dated, never overwritten and pinned by the SHA-256 of its manifest.

### What is served

`premia.load()` returns each market up to **2023-02-17**: date, return over cash since its last session and, in currencies and
bonds, the carry known at that close. `load("H<n>")` adds **2023-08-01 to 2026-05-31** in one logged access, shared with §8, §10 and §11.

- **Currencies** earn their move plus the difference in short rates. The average of a month is used only once the month has ended, for the
  signal and for the interest. They start at the float of March 1973, the Australian and New Zealand dollars at their own (December
  1983 and March 1985), and the yen and the Norwegian krone in 1979, with their rates.
- **While capital controls lasted,** in the 1970s and 1980s, domestic rates were not those a foreigner earned. Interest before then is an approximation.
- **The Nikkei** pays the yen rate as its financing. **Its dividends are missing,** which understates a long position and flatters a short one.
- **Energy** holds the second contract. The day after the nearest one expires, yesterday's second contract is listed as the nearest, so the
  return ends in that column, and the position moves to the new second contract at that close.
- **Expiries** follow the exchange: in crude, three sessions before the 25th of the month
  ([EIA](https://www.eia.gov/dnav/pet/tbldefs/pet_pri_fut_tbldef2.asp)); in heating oil and gasoline, the last session of the month; in gas, three
  sessions before the next month. For gas in 1994-1995 and in 1996 the prices point to six and five sessions, and those are used.
- **Energy in the sealed period.** Its source stops eight months into it. Decided before any registration: it would be traded until its last session,
  closed at that price, and its share of the risk would go to the other classes, as it does in the years before energy has data.

### Checks

`uv run python -m src.premia quality`: structure, sealed dates included, and never a return.

| | From | Sessions to May 2026 | Longest gap, days | Large moves undone the next day | Five-session moves against §8: correlation, standard deviation of the gap |
|---|---|---|---|---|---|
| Euro, pound, Canadian dollar, franc | 1973-03 | 13,332-13,345 | 5-6 | 1-5 | 0.999, 4-5 bp |
| Yen | 1979-11 | 11,667 | 5 | 2 | 0.999, 6 bp |
| Swedish and Norwegian krone | 1973-03, 1979-02 | 13,344 and 11,873 | 5 | 5 each | no second source |
| Australian and New Zealand dollar | 1983-12, 1985-03 | 10,655 and 10,349 | 5 | 5 and 8 | 0.999, 6 bp |
| Nikkei | 1979-11 | 11,501 | 11 | 0 | 0.998, 20 bp |
| Crude oil | 1985-01 | 9,491 | 8 | 1 | 0.94, 197 bp |
| Heating oil | 1994-02 | 6,043 | 28 | 1 | no second source |
| Gasoline, gas | 2005-10, 1994-01 | 4,581 and 7,406 | 5 and 7 | 0 and 2 | no second source |

- "Large" is 2 % in currencies and bonds and 10 % in stocks and energy. They were left as published.
- The source of crude in §8 is one of those rejected there, since it jumps between expiries without saying when. It confirms the direction and little more.
- **The files of the EIA miss sessions,** each its own: one in five in heating oil, mostly before 2006. A return then spans the gap, and an order waits for the
  next price. A gap with two expiries has no return.
- **The roll falls on the right day.** When both contracts were over 2 % apart, the new nearest price is closer to yesterday's second contract in 60 to 80 %
  of the cases on the day after an expiry, and in 13 to 33 % on the three sessions either side. Synthetic contracts with a known gain are recovered exactly.

### The rule that was going to be registered

Fixed from the studies. Nothing in it was chosen from a gain:

- **Trend** ([Hurst, Ooi and Pedersen](https://fairmodel.econ.yale.edu/ec439/hurst.pdf)): in each market, the average sign of its return over cash in the last 21, 63 and
  252 sessions. Equal risk by market inside each class, and by class, with the volatility of the last 63 sessions, never below 1 %.
- **Carry** (Koijen, Moskowitz, Pedersen and Vrugt): weights by rank, longs equal to shorts. Currencies by their short rate, the dollar included, with at least six; bonds
  by their yield less the short rate, with at least three. The study adds the roll down the curve, which these data do not give.
- **One book:** each piece at equal volatility, times 40 % trend, 40 % currency carry and 20 % bond carry, and the whole to 10 % a year, all with the
  last 252 sessions. The 40/40/20 was chosen for power, before this section.
- **Dates:** decided at the last close of each month, and traded in each market at its next own session, a full session later.

### Costs

One way, in basis points of the notional (`premia.COST_BP`): the table of
[Hurst, Ooi and Pedersen (2014)](https://www.TrendFollowing.com/whitepaper/Century_Evidence_Trend_Following.pdf), Appendix B, which includes impact and commission
and multiplies recent costs by about 2 and 6 for the earlier periods.

| | Until 1992 | 1993-2002 | From 2003 |
|---|---|---|---|
| Currencies | 18 | 6 | 3 |
| Bonds, or §11 where it is larger | 6 | 2 | 1.2-1.5 |
| Stock indices | 34 | 11 | 6 |
| Energy | 58 | 19 | 10 |

- They are not below those measured in §8 for any of its currencies. No quoted spread was found for the Swedish and Norwegian krone, or for the energy futures.
- **Rolls,** which the study leaves out, pay one more cost each: twelve a year in energy and four elsewhere. §10 charges two. One is used here because
  the two contracts trade as a single spread order. The power below is also given with two.
- **The book pays** 6.0 % of the capital a year in 1976-1992, 2.1 % in 1993-2002 and 1.2 % since, at a volatility of 10.7 %. Holdings add up to 3.0-3.8 times the capital.

### Can it be traded?

**With futures, from about 500,000 dollars.** Below that, whole contracts distort the book. Average holdings since 2013 against the smallest contract of each market:

| Capital, USD | 25,000 | 50,000 | 100,000 | 250,000 | 500,000 | 1,000,000 |
|---|---|---|---|---|---|---|
| Error from rounding, as a share of the book's volatility | 87 % | 81 % | 61 % | 34 % | 19 % | 11 % |

- Micro contracts exist in six currencies ([CME](https://www.cmegroup.com/markets/fx/g10.html)), both stock indices and the four energies. The New Zealand dollar, both krone and the
  bonds have only larger ones. Prices are approximate, and the sizes of the three currencies, the gilt and the small Japanese bond were not checked against a source.
- **With contracts for difference, no.** The charge over the benchmark rate (§8: 1 % a year in currencies, 1.5 % elsewhere, one point more for some retail
  clients) falls on all that is held: **5.2 to 9.4 % of the capital a year,** against the 8.7 % a year that two thirds of the published gain would leave after the costs
  above. The charge in bonds and energy is assumed equal to that of indices.

### Power

Strategy trial number 9: a z of 3.17 is needed. Real sizes and dates since the start, with one random side per month common to all markets, plus a planted gain in
proportion to the risk taken. The criteria are those of H20: both tests, two thirds of the years and every decade, over cash and over the average position; positive without each piece,
without each class and since 2009; and a maximum drawdown of 30 %. The average position is assumed to earn a Sharpe ratio of 0.4 on its stocks and bonds.
Published, before costs: 0.4 in each market for trend, 0.68 in currency carry and 0.52 in bond carry.

| True effect | From 1993 | From 1993, double costs | From 1976 |
|---|---|---|---|
| As published | 88 % | | 21 % |
| **Two thirds of it** | **48.7 %** | 25 % | 3 % |
| Two thirds until 2008, half since | 31 % | | |
| Half of it | 12 % | | 0 % |
| Only trend, or only carry, at two thirds | 0.5 % and 0.4 % | | |
| None | 0 % | | |

**No strategy was registered.** The rule was fixed before these figures: at two thirds of the published effect and normal costs, the criteria have to be met at least half of
the time. The figure in bold comes from 20,000 simulated histories, with a standard error of 0.4 points.

- **It is close to the line, and most doubts push it down.** With two costs per roll it is 38 %, and with one random side per week, 43 %. If the average position earned nothing it would be 59 %.
- **What holds it back** is the drawdown limit, met 62 % of the time, and the comparison with the average position. Without the limit it would be 69 %. The limit is the
  one H20 had, and removing it after seeing this would be relaxing the rule.
- **The start was changed once.** The first calculation began in 1976, as the one that opened this line did, and gave 3.5 %: costs before 1993 take most of the gain. The case that decides was then
  written down in full before its figure was known. It is stricter than the one case from 1993 already seen, 57 %, in which the average position earned nothing. 1993 is where the table of costs changes and was the only other start in the earlier calculation.
- That calculation gave 75 %, or 81 % from 1993, with fewer criteria (one test and the years), rougher returns and a scale that used the whole sample.
- The gains stay unread and the hold-out sealed. No trial was spent, and the next strategy is still number 9.

## 13. Perpetuals on US stocks while the market is closed

Data for one idea: with the stock market closed nobody can hedge, so perpetuals on stocks overshoot, and part of the move is undone when the
real price returns, on Sunday at 20:05 in New York. `src.weekend` downloads, checks and serves it. Measured on 25 December 2026. **Whether moves
are undone has not been looked at,** and no strategy was registered: the reason is at the end. **Closed on 29 December 2026,** with fourteen earlier closures and
the costs of every weekend: the last part of this section replaces the costs and the power given before it.

### Sources

A dated copy in `data/weekend/2026-12-25/`, with a manifest of hashes. All public and without an account.

| Source | What | Dates |
|---|---|---|
| `data.binance.vision`, monthly files with published checksums | 5-minute bars and funding of the 215 USDT perpetuals of type `EQUITY`; 5-minute mark prices of the 91 that Hyperliquid also lists | February to November 2026 |
| Hyperliquid's public API, exchange `xyz` | Contracts, fee mode, first day of trading, and the last 5,000 hourly candles of the 91 | Candles from the end of May 2026 |
| Hyperliquid's public books | Cost of an order of 1,000, 5,000 and 20,000 USD (`data/weekend/books.jsonl`) | Three samples on 25 December 2026 |
| [Hydromancer Reservoir](https://huggingface.co/datasets/Hydromancer/hyperliquid-reservoir) ([hydromancer.xyz](https://hydromancer.xyz)), CC BY 4.0 | Hyperliquid's order books, one picture a minute with 20 levels a side. Only the five-minute windows of each closure are kept, in `data/weekend/2026-12-29/`, each file checked against its published hash | 41 closures, 19 December 2025 to 25 September 2026 |

- **No stock contract has been withdrawn.** Every ticker in the archive that Binance no longer lists is an index or a coin.
- **Three tickers belonged to a coin before** (ANT, MDT and NU, with bars from 2021 or 2023). The loader drops everything before the day the stock contract was listed.
- The hourly candles cannot be downloaded again: the API only keeps the last 5,000.

### What is served

`weekend.load()` returns bars, mark prices, funding and Hyperliquid's candles up to **2 October 2026 at 20:00 in New York**. What follows is sealed: `unseal_for` opens it,
once per family. Before the seal was written, October and November were used only for counts, the size of moves and shuffled noise.

`weekend.closures()` gives the instants of each closure, with holidays and daylight saving. After Good Friday, the last real price is Thursday's. When Monday is a holiday,
the real price returns on Monday evening, and the signal moves to that day.

`weekend.eligible()` keeps **74 stocks,** and each only from the day it could be traded:

- 91 of the 215 exist on Hyperliquid. MSTR, BMNR and STRC pay the full fee, 9 bp instead of 0.9 ([fees](https://docs.trade.xyz/perpetuals/mechanics/fees)), and drop out.
- 14 drop out because their real price returns at 21:15 on Sunday or at 4:00 on Monday, after the exit ([specifications](https://docs.trade.xyz/perpetuals/specifications-and-schedules/specification-index)).
  This list is today's: four of them returned at 20:05 until 11 December 2026.
- Four contracts are older than the stock itself. They enter on the first session of the stock.
- The reduced fee is also today's. The dates on which each contract received it are not published.

### Checks

`uv run python -m src.weekend quality`, on the research period only.

- **Bars:** 5.0 million, without duplicates or gaps. 10 % have no trades.
- **Closures:** 34 between 6 February and 25 September 2026. The first with at least 10 stocks is that of 27 March, which leaves **27,** with 11 to 53 stocks each.
- **No move over 15 %** between the last real price and the signal, so no split falls inside a closure.
- **Both venues agree.** Over 641 pairs of stock and closure since June, the correlation of the move before the signal is 0.998, and from entry to exit 0.997. The median gap between the two moves is 4 to 5 bp,
  against a median move of 70 to 76 bp. No stock has a median price gap over 18 bp, so every ticker is the same stock on both.
- **Bounce between bid and ask does not fake a reversal.** If all the distance between the entry price and the mark price were an error undone by the exit, it would take 0.4 bp per closure away
  from the strategy, not add to it. The figure is the same with the last trade and with the five-minute average.

### The rule that was going to be registered

- **Reference:** the last real price, on Friday at 20:00 in New York. **Signal:** Sunday at 16:00. **Entry:** 17:00. **Exit:** 21:00.
- **Position:** against the move of each stock relative to the median one, in proportion to it, capped at 5 %. Longs equal shorts, and together they add up to the capital.
- **Prices:** the average of five minutes, ending at the reference and at the signal, and beginning at the entry and at the exit. A stock without trades before the signal is not held.
- At least 10 stocks. Weights by volatility or within sectors were compared by power alone: none improved it.

### Costs

Each way: the 0.9 bp fee and 1.5 times the slippage of a 5,000 USD order ([PROTOCOL.md](PROTOCOL.md) §11).

| One way, against the mid price, bp | 1,000 USD | 5,000 USD | 20,000 USD |
|---|---|---|---|
| Median of the eligible stocks | 1.7 | 2.6 | 6.0 |
| 90th percentile | 9 | 10 | 38 |

- Weighted as the book, 2.0 bp for 5,000 USD: **about 8 bp per closure for the round trip,** margin included.
- **The sample is weak:** three readings in half an hour of one holiday. A public history of these books was found later: it gives more than three times this slippage (below).
- Funding is not included. Over the four hours it is 0.9 bp in the median, in either direction. The sign that the book would get was not measured.
- **Capital:** orders have a minimum of 10 USD, so 2,000 USD follow the book with an error of 2 %. The cost grows little up to about 100,000 USD.

### Power

Strategy trial number 9: a z of 3.17 is needed. The moves of each closure are paired with what followed another one, with a random sign, plus the assumed return and minus the costs. 5,000
histories per cell, with every criterion of PROTOCOL §11.

| Share of the move that is undone | Every criterion | With 3 times the slippage |
|---|---|---|
| 50 % | 96 % | |
| 40 % | 76 % | |
| **33 %** | **46 %** | 29 % |
| 20 % | 7 % | 3 % |
| 10 % | 0.5 % | |
| None, and no costs | 0.1 % | |

**No strategy was registered.** The rule was fixed before any figure: 50 % at a third of the move.

- **The first figure was 67 %, and it was wrong.** It took the noise of one closure as if it had nothing to do with the moves of the same closure. The stocks that move most at a weekend also move most afterwards, in
  either direction. Comparing only squares, the real noise is 1.21 times the simulated one if a third is undone, and 1.32 times if nothing is.
- **That correction is itself uncertain.** It comes from 27 closures, and its 90 % interval, 1.03 to 1.38, gives a power between 64 % and 34 %.
- Weights by the inverse of volatility give 45 %, and by the inverse of variance, 41 %.
- **What holds it back is the number of closures.** With the same stocks as since July, a third of the move would pass 63 % of the time with 32 closures and 76 % with 39. A fifth would not pass a quarter of the time even with 78.
- The third is an assumption, not a published figure. The closest study found by this project, on tokenised stocks, saw moves continue on the Monday after a weekend.
- No gain was read, the hold-out is sealed, and the next strategy is still number 9.

### Fourteen earlier closures and the real costs (29 December 2026)

**The idea is closed: the test would confirm a third of the move less than one time in a thousand, and 50 % was required.** The rules were written before any price was opened
([PROTOCOL.md](PROTOCOL.md) §11). More closures did not raise the power, because the same source shows what each weekend cost, and it is far more than three samples of one holiday said.

| 5,000 USD, one way, `uv run python -m src.weekend costs` | Median, of those that fit | Orders that do not fit in 20 levels |
|---|---|---|
| 19 December 2025 to 30 January 2026, 7 closures | 6 to 24 bp | 0 to 58 % |
| 6 February to 1 May 2026, 13 closures | 6 to 10 bp | 0 to 13 % |
| 8 May to 25 September 2026, 21 closures | 3 to 8 bp | 0 to 7 % |

Weighted as the book, slippage was **6.7 bp each way in the 27 closures already used, against the 2.0 assumed.** In the fourteen earlier ones it is 42 bp, which is mostly the rule for orders that do not fit: they
pay the highest cost measured in that closure. The first weekends were the thinnest, and adding them lowers the power.

| A third of the move undone, every criterion | Closures | Power |
|---|---|---|
| The first figure, computed again | 27 | 46 % |
| The same with the costs of each closure, strategy number 10 and `bootstrap_t` | 27 | 9 % |
| **The rule fixed beforehand** | **41** | **0 %** |
| What does not fit pays the last level it sees, a figure that is too low | 41 | 0.1 % |
| Orders of 1,000 USD, which always fit but for one weekend | 41 | 2.5 % |
| Orders of 1,000 USD | 27 | 25 % |
| No slippage at all, only the fee | 41 | 72 % |

- **The last four rows were computed after seeing the answer,** to check that it does not come from the rule for large orders. It does not: with half of the move undone, and what does not fit paying the last level, 13 %.
- With a fifth of the move undone the figure is also 0 %.
- **Both sources give the same moves, less closely than the two venues did.** Over 890 pairs since March, the correlation between the middle of Hyperliquid's books and the price traded on Binance is 0.98, before the signal and
  after the entry. The median gap is 5 bp, and one in twenty is over 50.
- **Not verified:** that the real price already returned at 20:05 on Sundays in early 2026. The spreads at 19:55 and 20:10 do not show it, but they do not show it in September either, when it did.
- The simulation is not part of the repository; the download, the costs and the prices are.
- No gain was read and the hold-out stays sealed. Opening it would add closures, not cheaper books: waiting for more weekends is no longer a reason to keep the idea on hold.

## 14. Weekend gaps in currencies

Preparation of one idea: when currencies reopen on Sunday few dealers quote, the price may jump too far, and part of the jump may be undone in a few
hours. `src.gaps` holds the rule, its costs and its power, on the minutes of §8. Measured on 25 December 2026. **No gain had been read
when this was written;** the test came later (H21, [RESULTS.md](RESULTS.md)). The rule and its criteria are in [PROTOCOL.md](PROTOCOL.md) §12.

### Weekends

- **1,012 weekends** between January 2003 and February 2023, of 1,050 on the calendar. The others lack prices in the last hour of Friday or after 18:05 on Sunday:
  most are Christmas and New Year, and several are the first weekend of a month in 2004, when the source has a hole.
- **481 have a position,** 1,131 positions in total. From 2003 to 2012 there are 29 traded weekends a year, and 19 since 2013. 2021 has only 7.
- **Three positions are cancelled** because no price came between 19:00 and 20:00. All fall on the Sunday when London changes its clock in March, from 2019 on, when the
  source has no prices in that hour.
- **One exit is late.** The source has no prices for most of Monday 30 November 2020, so the position closes at 19:00 and pays a night of financing. Only the markup is charged, not
  the difference between both interest rates.

### The false gap

The bars are bid prices, so a change of spread moves them without any trade. In 27 sampled months of ticks:

- **It comes from Friday, not from Sunday.** Since 2014 the spread is widest just before 17:00 on Friday, 4 to 14 bp by currency on average, and narrower at 18:05 on Sunday. The Friday bid is too low, and the gap between bids is
  too high by 1.6 bp (EURUSD) to 6.4 bp (NZDUSD). `FALSE_GAP_BP` removes that average.
- **Until 2013 there is nothing to correct:** the source quotes nearly fixed spreads. October 2008 is the exception, with 2.4 bp in the other direction, and is left as it is.
- **What is left:** the average does not fit every weekend. In 5 % of the traded positions the last price of Friday is over 10 bp away from the median of the last five minutes. That adds
  positions against gaps that did not exist, which costs money and cannot fake a gain, because the entry uses a later price.

### Costs

`uv run python -m src.gaps spreads` samples nine ordinary and crisis months and, for each year, the month with most positions. Spreads in basis points, in the first five
minutes after 19:00 on Sunday.

| Currency | Until 2012, normal / large gap | Since 2013, normal / large gap |
|---|---|---|
| EURUSD | 2.41 / 2.35 | 0.62 / 1.00 |
| GBPUSD | 2.72 / 3.42 | 1.30 / 2.08 |
| USDJPY | 3.74 / 3.61 | 0.76 / 1.41 |
| AUDUSD | 4.76 / 5.83 | 1.64 / 2.22 |
| USDCAD | 5.12 / 5.36 | 1.49 / 1.61 |
| USDCHF | 4.29 / 4.68 | 2.45 / 4.00 |
| NZDUSD | 5.35 / 9.91 | 2.42 / 3.49 |

- **The spread is wider when the gap is large,** so the larger of each pair is used, plus two commissions of 0.2 bp, all times 1.5.
- **In a crisis it is wider still:** 11.5 bp on average in October 2008 and 4.9 in March 2020, on weekends with large gaps. November 2008 and March 2009 were back to about 5.
- The spreads before 2013 look indicative rather than traded. The real ones may have been different.
- A position closes before 17:00 on Monday, so there is no financing except after a late exit.

### Power

Strategy trial number 9: a z of 3.17 is needed. `uv run python -m src.gaps power` keeps what followed each gap, gives every weekend a random sign, and adds the assumed return minus the
costs. 3,000 histories per row, with every criterion of PROTOCOL §12.

| Share of the gap returned after the entry | Every criterion | Net gain per weekend (bp of capital) |
|---|---|---|
| **33 %** | **64 %** | 1.9 |
| 28 % | 28 % | 1.4 |
| 20 % | 2 % | 0.6 |
| 33 % until 2012, 20 % since | 31 % | 1.4 |
| 33 % until 2012, 10 % since | 9 % | 1.1 |
| 33 %, twice the costs | 1 % | 0.4 |
| None, without costs | 0.1 % | 0.0 |

**The rule was fixed before any figure: 50 % at a third of the gap. It is met, so the strategy can be registered.** How firm that figure is, at a third returned:

| Doubt | Every criterion |
|---|---|
| Only the gap from the median of the last five minutes of Friday is returned | 60 % |
| Without 2008 | 63 % |
| Noise 10 % larger | 53 % |
| Costs doubled in 2008 and 2009 | 32 % |
| **The part of a gap beyond 60 bp is not returned** | **27 %** |

- **The figure rests on the largest gaps** being returned as much as the others. The registered assumption is a third of the whole gap.
- The third is an assumption, not a published figure, and it counts only what is returned after 19:00. What is returned before the entry is lost to the strategy.
- An earlier estimate gave 83 %. It used spreads of ordinary months, no correction for the false gap and fewer criteria.
- **The hold-out** has 148 weekends, of which 42 to 54 would be traded at the rates of recent years. With a third returned, its mean would be positive 96 % of the time and significant alone
  (p < 0.05) about 65 %. With a fifth, 80 % and 29 %.

### Can it be traded?

- The book is small: 18 % of the capital in use on an average weekend since 2013, with a volatility of 0.3 % a year without leverage. If a third is returned, the net gain is 0.4 % a year.
- **The minimum ticket of 2 USD decides.** Without leverage it takes away the whole gain below roughly 50,000 USD. With positions ten times larger, which means up to ten times the capital in the worst weekend, 5,000 USD
  barely break even, 10,000 USD would gain 2.3 % a year with a volatility of 3.3 %, and 50,000 USD 3.6 %. With a fifth returned, 10,000 USD would gain 0.3 %.

## 15. Stock indices bought at a low close

Preparation of one published idea: an index that closes near the low of its session tends to recover the next day. `src.closes` holds the rule, its costs
and its power, on the minutes of §8. Measured on 25 December 2026. **What follows a low close has not been read.** The rule, the assumed effect and the
criteria are in [PROTOCOL.md](PROTOCOL.md) §13, committed before the figures below.

### Sessions

| Index | Sessions used | Nights left out at expiries | Nights held | Median daily volatility (bp) |
|---|---|---|---|---|
| S&P 500 | 3,018 | 64 | 504 | 76 |
| Nasdaq 100 | 3,021 | 64 | 526 | 97 |
| DAX, to June 2020 | 2,391 | 64 | 382 | 99 |
| CAC 40 | 3,084 | 192 | 516 | 98 |
| FTSE 100 | 3,050 | 64 | 548 | 79 |
| Nikkei 225 | 2,697 | 64 | 530 | 116 |
| Hang Seng | 2,878 | 192 | 527 | 112 |
| ASX 200 | 2,983 | 64 | 626 | 79 |

- **There is a position on 1,930 of 3,133 dates,** 41 % of the capital on average and 2.4 times at most.
- **Japan loses quiet sessions in 2011 and 2012,** 272 of 515: the rule asks for quotes in 60 % of the minutes, and the source writes none when the price does not move. A position held then
  waits for the next full session. Asking for 30 % instead does not help (below).

### Costs

Each side pays 1.5 times half of the spread, the larger of one tick and the mean measured in the five minutes before the close (§8), plus the fees of the smallest contract listed that year. Fees are
today's, applied to the past.

| Index | Contract used, value of a point, tick | Fees per side | Round trip, futures (bp) | Round trip, contracts for difference (bp) |
|---|---|---|---|---|
| S&P 500 | E-mini, 50 USD, 0.25; [micro](https://www.cmegroup.com/media-room/press-releases/2019/5/06/cme_group_announceslaunchofnewmicroe-miniequityindexfutures.html), 5 USD, from 6 May 2019 | 2.24; 0.62 (a) | 2.8 | 3.1 |
| Nasdaq 100 | E-mini, 20 USD, 0.25; micro, 2 USD, from the same day | 2.24 (a); 0.62 (a) | 2.1 | 3.5 |
| DAX | 25 EUR, 0.5; [mini](https://www.eurex.com/ex-en/find/news-center/news/mini-dax-futures-a-decade-of-growth-4740444), 5 EUR, 1, from 28 October 2015 | 2.16; 0.75 | 2.1 | 2.8 |
| CAC 40 | 10 EUR, 0.5 (a) | 1.20 | 3.1 | 4.6 |
| FTSE 100 | [10 GBP, 0.5](https://www.ice.com/products/38716764/FTSE-100-Index-Future) | 1.70 (a) | 2.4 | 2.9 |
| Nikkei 225 | [Mini](https://www.jpx.co.jp/english/derivatives/products/domestic/225mini/01.html), 100 JPY, 5, since July 2006 | 51 (a) | 6.8 | 8.2 |
| Hang Seng | [Mini](https://www.hkex.com.hk/Products/Listed-Derivatives/Equity-Index/Hang-Seng-Index-(HSI)/Mini-Hang-Seng-Index-Futures?sc_lang=en), 10 HKD, 1, since October 2000 | 17 | 6.8 | 7.3 |
| ASX 200 | 25 AUD, 1; [mini](https://www.asx.com.au/content/dam/asx/participants/derivatives-market/ird/asx24-contract-specifications.pdf), 5 AUD, 1, from 12 October 2015 | 6.40 (a); 1.28 | 5.1 | 6.1 |

- **(a) Assumed.** No source was found for that figure. The other fees are those of Interactive Brokers
  ([Europe](https://www.interactivebrokers.com/en/pricing/commissions-futures-europe.php),
  [Asia](https://www.interactivebrokers.com/en/pricing/commissions-futures-asia-pacific.php)), read as extracts of a search because the pages refuse automated reading, and they differ between its regional
  sites. Fees are 0.1 to 0.9 bp a side; the spread decides the cost.
- The minis of the CAC 40 and the FTSE 100 (1 EUR and 1 GBP a point) exist today. Their date of listing was not found, so they give no historical cost.
- **A contract for difference pays 0.6 bp more per night held,** the 1.5 % a year over the benchmark (§8). The benchmark itself, less the dividends, is not charged.
- **A signal that repeats does not trade again,** so the book pays 3.5 bp per night held with futures and 4.9 with contracts for difference.
- From 2019 the source no longer follows the future, and the small difference between its financing and the dividends is not modelled.

### Power

Strategy trial number 10: a z of 3.22 is needed. `uv run python -m src.closes power`: 3,000 histories per row, with every criterion.

| Excess per trade over holding (bp) | Futures | Contracts for difference |
|---|---|---|
| 17, the published figure of the lowest 10 % | 94 % | 81 % |
| 13 | 45 % | 20 % |
| **10, the assumption** | **8 %** | 2 % |
| 7 | 0.3 % | |
| 0 | 0 % | |

**No strategy was registered.** The rule fixed before these figures asked for 50 % at 10 bp.

- **What fails is the comparison with holding.** At 10 bp the book would earn 8.5 % a year after costs, with a Sharpe ratio of 0.95, and its deflated ratio would pass 53 % of the time. Part of that gain is the rise of the
  indices. Over holding it passes 8 %.
- **No doubt examined changes the answer.** At 10 bp and with futures:

| Doubt | Every criterion |
|---|---|
| The same 10 bp every night, instead of more when the volatility is high | 26 % |
| Without the margin of 1.5 on the spread | 19 % |
| Nights around the expiries kept | 10 % |
| Quotes in 30 % of the minutes | 7 % |
| Twice the costs | 0.1 % |
| **No costs at all** | **63 %** |

- The effect would have to be somewhat over 13 bp at the 20 % threshold, close to what the published figure would give with no loss from the wider threshold or the other instrument.
- **Limits of the simulation.** The random sign keeps the size of each night and the links between indices on a date. It loses any relation between one date and the next, and the sign of the falls, which are larger than the rises.
- An earlier calculation gave 23 % at 10 bp. It had five indices, fewer criteria, no comparison test, no expiries and lower assumed costs.

### Can it be traded?

`uv run python -m src.closes capital` rounds the positions held since 2019 to the smallest contracts of today, at the last prices of the research period (February 2023).

| Capital, USD | 25,000 | 50,000 | 100,000 | 250,000 |
|---|---|---|---|---|
| Error from rounding, as a share of the book's volatility | 67 % | 44 % | 18 % | 7 % |
| Positions too small for one contract | 58 % | 28 % | 8 % | 0 % |

**About 100,000 dollars, and more where prices have risen since.** With contracts for difference a few thousand would be enough, but their power is 2 %.

## 16. Annual returns of 18 countries since 1870

The Jordà-Schularick-Taylor Macrohistory Database, release 6 (macrohistory.net), gives one stock
return, one bond return and several interest rates per country and year. It is the longest free sample
found, for a rule that chooses countries once a year. 1870-1989 is for research and 1990-2020 is
sealed.

An annual figure hides its clock. A return between two year-end prices can follow a signal known at
the year-end. A return between two yearly averages cannot: it still contains part of the year before,
which creates false persistence and lets the signal see its own result.

### The rule for accepting a stretch

Written before it is applied to any stretch. A **stretch** is a run of years of one country that the
documentation of the database attributes to one source. Only 1870-1989 is read.

1. **Reference.** Each stretch is compared with a monthly series of the same country from another
   file. Stocks: log price changes. Bonds: the return less the yield of the December before, against
   the change in the monthly yield with its sign reversed, or in the monthly price. Rates: changes in
   the level. Years of closed markets, of interpolated values and of hyperinflation are left out first.
2. **Candidates.** December to December, yearly average to yearly average, and both one year earlier
   and one year later. At least 10 years in common.
3. **Year-end.** Accepted if the correlation with December is at least 0.80, is at least 0.10 above
   the average and above every shifted candidate, and stays above them all when any one year is removed.
4. **One-year wait.** If a stretch is not year-end but December or the average reaches 0.80 and the
   better of the two is at least 0.10 above every shifted candidate, it may be used only with signals
   known one full year before. That holds for either clock: an average-to-average return labelled
   *t+1* starts in January of *t*, after a signal of December *t-1*. The same applies to a year-end
   match that is late: February or March of the next year fits better than December, or January does
   by at least 0.05.
5. **Rates** are signals, not returns. A yearly average is known at the year-end, so December and the
   average are both accepted under the conditions of point 4. A late match is rejected.
6. **No monthly series of the country.** The average change of the monthly stock indices of the other
   countries stands in, with at least 30 years. Year-end is accepted if the correlation with December
   is at least 0.40 and exceeds that with the average by at least 0.10, with a 95 % interval
   of the difference above zero (bootstrap of five-year blocks). There is no such route for bonds or rates.
7. **Everything else is rejected**, including what cannot be checked. A statement in the documentation
   that a rate is a December value or a yearly average counts as a check of a rate, not of a return.
8. **Reach.** The verdict covers the whole stretch if the common years are at least a third of it, and
   only the common years otherwise. With two references, the stricter verdict holds.

**Enough data?** A year counts for stocks, or for bonds, if at least 8 countries have an accepted
return in it. The test needs both halves, since either alone had a chance of 26-40 % of passing. With
fewer than 80 years that count for both, it is not run.

### Result: not enough years

Measured on 25 December 2026 with `uv run python -m src.countries clocks` and `quality`. No signal was computed and no gain was read.

| Years with at least 8 countries, 1870-1989 | Stocks | Bonds | Both |
|---|---|---|---|
| **By the rule** | 70, from 1913 | 27, from 1961 | **27** |
| If every stretch that was measured and rejected were accepted | 109 | 55 | 55 |

**The minimum was 80, so the test is not run and nothing is registered.** Bonds decide it, and not because the thresholds are strict: five of the sixteen countries (Denmark, Finland, Italy,
Japan and Portugal) have no monthly yield before 1987 among the files used, and Spain's starts in 1980. Their bond returns may well be right, but nothing here shows it.

### Accepted and rejected stretches

"Wait" means only with signals known one full year before. The years in the table are those served; closed markets and the like (below) are taken out of them.

**Stocks**

| Country | Year-end | Wait | Rejected |
|---|---|---|---|
| Australia | 1960-1988 | | 1870-1959: no monthly series. The later match covers too little of the source to extend it |
| Belgium | 1870-1989 | | None. Dated by the stocks of other countries: 0.55 with December, 0.35 with the average |
| Denmark | | | 1873-1922: no series. **1923-1989: looks like an average,** 0.48 against 0.35 |
| Finland | 1913-1989 | | 1896-1912: no series |
| France | 1870-1989 | | None |
| Germany | 1870-1889, 1960-1989 | 1890-1913, 0.92 with December but 0.82 with the average | 1914-1959: fits neither |
| Italy | 1955-1989 | | 1870-1912: no series. 1913-1954: fits neither |
| Japan | | **1949-1989: an average,** 0.97 against 0.55 | 1886-1940: fits neither. 1941-1948: closed or no series |
| Netherlands | 1900-1989 | | None |
| Norway | 1921-1989 | | 1881-1920: December and average fit alike |
| Portugal | | | 1871-1987: fits neither. 1988-1989: too short |
| Spain | | | 1900-1940: fits neither. **1941-1989: looks like an average,** 0.40 against 0.09 |
| Sweden | 1871-1989 | | None |
| Switzerland | 1926-1983 | | 1900-1925 and 1984-1989: too few years in common |
| United Kingdom | 1908-1989 | | 1871-1907: 0.69 with an index of industrial shares |
| United States | 1872-1989 | | None |

**Bonds**

| Country | Year-end | Wait | Rejected |
|---|---|---|---|
| Australia | 1969-1987 | | 1900-1968 and 1988-1989: no yields, or too few |
| Belgium | | 1938-1989, 0.94 and 0.85 | 1870-1937: no yields |
| France | 1870-1969 | 1970-1989, 0.86 and 0.80 | None |
| Germany | 1969-1989 | **1956-1968: an average,** 0.96 against 0.63 | 1870-1903: 0.72 with December. 1904-1955: too few years |
| Netherlands | | 1961-1987: closer to January than to December | 1870-1960 and 1988-1989: no yields, or too few |
| Norway | 1870-1989 | | None |
| Sweden | | | 1871-1989: 0.77 with December, just below the threshold |
| Switzerland | | 1900-1989: the two references disagree, or both clocks fit | None |
| United Kingdom | 1870-1989 | | None |
| United States | | 1929-1989: closer to January in one of three references | 1871-1928: 0.61 with railway bonds |
| Denmark, Finland, Italy, Japan, Portugal, Spain | | | All: no monthly yields, or too few. Japan's 1941-1965 are yields written as returns |

**Rates.** Nearly every rate that could be measured is a yearly average, not a year-end value: the correlation is 0.80 to 1.00 with the average and 0.29 to 0.88 with December. It is known at the
year-end, but it is half a year old. The main exception is the Swiss discount rate, a December value from 1907 to 1968.

| Country | Short rate accepted | Long rate accepted |
|---|---|---|
| Australia | 1929-1944, 1969-1989 | 1915-1925, 1935-1989 |
| Belgium | 1913-1914, 1920-1989 | 1920-1985 |
| Denmark | | |
| Finland | None. From 1987 it is January of the next year, by its own documentation | 1914-1920 |
| France | 1870-1914, 1925-1938, 1948-1989 | 1948-1989 |
| Germany | 1870-1921, 1924-1944, 1950-1989 | 1880-1913, 1956-1989 |
| Italy | 1870-1871, 1885-1914, 1930-1965 | |
| Japan | 1957-1989 | 1914-1929 |
| Netherlands | 1870-1872, 1913-1914 | 1948-1989 |
| Norway | | 1870-1989 |
| Portugal | 1885-1914 | 1926-1930, 1974-1975 |
| Spain | 1870-1919, 1975-1989 | 1972-1978 |
| Sweden | 1870-1989 | 1874-1989 |
| Switzerland | 1907-1968 | 1899-1912, 1916-1989 |
| United Kingdom | 1870-1989 | 1870-1989 |
| United States | 1870-1989 | 1871-1939, 1954-1989 |

Every other year of a rate is rejected for lack of a monthly series, except the Swiss short rate from 1969 (compared with two rates, and one does not match) and the United States long rate of
1940-1953 (closer to January). Canada and Ireland have no returns in the database.

### Defects of the source

- **Closed or frozen markets, never served:** Swiss stocks and bonds 1914-1916, Dutch 1944-1946, Spanish 1937-1940, Portuguese stocks 1974-1977 and bonds 1974-1975, Japanese stocks 1945-1948,
  and German 1943-1948 with its currency reform. The database fills in Spain 1937-1940 and Portugal 1975-1977.
- **German hyperinflation, never served:** stocks 1922-1924, bonds 1922-1925, rates 1922-1923.
- **Leaving these years out flatters any rule.** Nobody knew in 1913 or 1936 which market would close. A test would have to charge the loss to whoever held the country.
- **Missing years to 1989:** Belgian bonds 1914-1919, German bonds 1944-1948, Danish and Swiss bonds 1915, Spanish bonds 1937-1940, Japanese stocks 1946-1947. Short rates miss 5 to 20 years
  in Belgium, France, Germany, Italy and Japan. 1990-2020 is complete.
- **Years in which stocks doubled or halved, outside those above:** Germany 1921, 1926, 1949 and 1951, Belgium and the Netherlands 1940, Italy 1943, 1944 and 1946, Finland 1945, Japan 1949, France 1954,
  the United Kingdom 1974 and 1975, Portugal 1980, 1985 and 1987, Spain 1986. The British pair is the real crash and rebound. The others were not checked one by one.
- **Bonds that moved over 25 % in a year:** 50 cases, 10 of them Portuguese, 6 British and 6 Finnish. No default was dated: the documentation does not mark them.
- **Three parts that do not add up.** Price change and dividend differ from the total return by over half a point in many years in Germany, Finland, Japan, the Netherlands and Sweden.
- **The dividend may not have been known.** The yield divides the dividends of a year by its last price, and the documentation does not say when they were announced. A signal would have to use those of the year before over the last price.

### What limits this check

- The rule was committed before the comparison. One defect was mended after seeing the first run: three months of 1931, when the German exchange was closed, were stored as negative prices and spoilt
  the average of other countries. The repair moved Belgium's stocks from rejected to accepted, and changed no other verdict.
- Some references share an author with the figure they date (Sweden, Norway, United States). They show the clock well, but are not a second opinion on the figures.
- A match in part of a source is taken to hold for the rest of it: Finland and the Netherlands before 1957, and France before 1899, rest on that.
- The search for monthly series was not exhaustive. The statistics pages of the Reserve Bank of Australia refuse automated downloads, and the monthly Finnish index is not published yet.

**To reopen it:** free monthly bond yields from before 1910 for at least four more countries, and monthly stock indices that date about ten more years of stocks. Changing the thresholds would not be enough, as the second row of the first table shows.
1990-2020 stays sealed.

### Sources

The database, and one monthly file or more for each reference: OECD series and the Japanese discount rate (§37), the NBER Macrohistory Database, the Bank of England's millennium data set, Shiller's US stock data, and the
historical statistics of Norges Bank, the Riksbank and the Swiss National Bank. `data/countries/2026-12-25/` keeps them with their SHA-256. **The database is licensed for non-commercial use
(CC BY-NC-SA 4.0):** no figure of it is stored in the repository. `src.countries.load()` is the only read. It serves 1870-1989, and opens 1990-2020 once for each family, marked "unchecked".

## 17. Japanese payment days in the dollar against the yen

Japanese companies settle on days 5, 10, 15, 20, 25 and 30 (gotobi), and importers buy the dollars at the rate their bank fixes at 9:55 in Tokyo. The dollar would rise before that minute and fall after it.
`src.paydays` holds the calendar, the reader, the costs and the power of a first test. **It passes the thresholds to run that test, but a strategy would be hard to confirm.** When this section was written, no command had read what the price did on
a payment day, and no mean of any day had been printed. The map ran later the same day: H22 in [RESULTS.md](RESULTS.md).

### Calendar

The holidays are the official list of the Cabinet Office of Japan
([syukujitsu.csv](https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv), 1955-2027), kept with its SHA-256 in `data/paydays/2026-12-25/`. These rules were committed before any cost or power was computed:

- **Closed days:** weekends, official holidays, and 31 December to 3 January, when banks close.
- **A payment day that falls on a closed day moves to the business day before.** Two that meet on the same day count once.
- **February has no day 30,** so its last day takes that place.
- **Day 31 is not a payment day,** as in the study that inspired the idea. Companies also settle at the end of the month, so a last business day that is not a payment day belongs to neither group: 3 to 6 days a year.
- **The other days** are the remaining business days: about 169 a year, against 71 or 72 payment days. Over 40 % of the payment days are Fridays, because those of the weekend move there.

### Hours and prices

From 3:00 to 9:55 and from 9:55 to 12:00, Tokyo time. The market is closed at 3:00 on Mondays, so they start at 8:00. No other hour is tried. Each price is the first of the five minutes that start at the hour. Of the
payment days, 97 % have the three prices in 2003-2014 and 99.5 % in 2015-2023. Their dates are known in advance.

| Stretch | Use | Payment days | What `load()` serves |
|---|---|---|---|
| 2003-2014 | Map: does the effect exist? | 860 | The other days. The payment days only to a named hypothesis |
| 2015 to 17 February 2023 | Strategy | 582 | The same, and naming one opens it once for each family, logged |
| August 2023 to May 2026 | Hold-out | 203 | Nothing without a name; it also counts as the hold-out of §8 |

### Costs

`uv run python -m src.paydays spreads` reads January, April, July and October of 2015-2022: 32 months of ticks, measured and not stored. Quoted spread in the five minutes after each hour, in basis points.

| Hour in Tokyo | Payment days, mean / 95th percentile | Other days, mean / 95th percentile |
|---|---|---|
| 3:00, Tuesday to Friday | 0.40 / 0.62 | 0.39 / 0.62 |
| 8:00, Mondays | 0.71 / 1.16 | 0.72 / 1.46 |
| 9:55 | 0.44 / 0.75 | 0.42 / 0.70 |
| 12:00 | 0.45 / 0.76 | 0.41 / 0.67 |

The strategy would buy one unit at the start, sell two at 9:55 and buy one at 12:00.

| Part | Basis points per payment day |
|---|---|
| Spread: half, one, and half | 0.88 (0.55 in 2019 to 1.31 in 2016) |
| Commission: four sides of 0.2 | 0.80 |
| Financing | 0.65 |
| **Total** | **2.33** |

- **Financing was missing from the first estimate, of 1.5 bp.** The day of the currency market ends at 17:00 in New York, which is 6:00 or 7:00 in Tokyo, so a position opened at 3:00 is held overnight. Thursdays pay three nights and
  Mondays none. The markup is 2 % a year, that of a retail client in the European Union; at 1 % the total is 2.00.
- The interest on the difference between dollar and yen rates is left out. It favours the buyer of dollars whenever dollar rates are higher, so the real cost may be lower.
- A quote is not a fill: slippage in the minute of the fixing is not measured.

**Money needed.** Each order pays at least 2 USD. The gain assumes two thirds of the published effect, which nobody has verified here.

| Position (USD) | Margin at 30:1 (USD) | Cost (bp) | Net gain a year (USD) | Typical deviation of a year (USD) | Of a day (USD) |
|---|---|---|---|---|---|
| 10,000 | 333 | 7.5 | -186 | 232 | 27 |
| 25,000 | 833 | 3.9 | 180 | 581 | 69 |
| 50,000 | 1,667 | 2.7 | 789 | 1,162 | 137 |
| 100,000 | 3,333 | 2.3 | 1,865 | 2,324 | 275 |
| 250,000 | 8,333 | 2.3 | 4,662 | 5,811 | 687 |

The minimum stops weighing at 100,000 USD. The margin is only what the broker requires: the account also has to stand the losses.

### Power

The published effect, 7.4 bp gross, is deduced from the profit factors of a study of 2018-2020 ([arXiv 2301.13204](https://arxiv.org/abs/2301.13204)), assuming normal returns; the study does not give it in basis points. Half is
placed before the fixing and half after. `uv run python -m src.paydays power` compares payment days with the others of the same year in 2003-2014, without costs. The noise comes from the other days of the same year and weekday, with
random signs. The effect counts as found at z > 2.5. 2,000 histories per row.

| Share of the published effect | Both halves | Before the fixing only | After it only |
|---|---|---|---|
| 100 % | 99.8 % | 84 % | 99 % |
| **67 %** | **88 %** | 44 % | 79 % |
| 50 % | 62 % | 21 % | 50 % |
| 33 % | 26 % | 8 % | 21 % |
| None, either sign | 1.4 % | 1.0 % | 1.2 % |

| Doubt, at 67 % and both halves | Found |
|---|---|
| Noise 10 % larger on payment days | 82 % |
| Mondays, which start at 8:00, keep none of the first half | 82 % |
| Without 2008 | 91 % |

- **Both thresholds, fixed beforehand, are met:** 88 % against 80 % at two thirds of the published effect, and a cost of 2.33 bp against the 4.93 bp of those two thirds. The map can be registered.
- Asking also for the expected sign in two thirds of the years takes away less than one point.
- The first estimate gave 92 %. It ignored the Japanese holidays and the weekday of each day.
- The rows count every payment day of the calendar, and 3 % of them miss a price, which slightly overstates the power.
- The noise of the payment days themselves was not measured.

**What it means for a strategy.** An approximate calculation (normal returns, trial number 10, z of 3.22, 2015-2023), with the costs above:

| Real effect, share of the published one | Chance of confirming the strategy |
|---|---|
| 100 % | 89 % |
| 67 % | 18 % |
| 50 % | 2 % |

- **The strategy goes on only if its power reaches 50 % at two thirds of what the map measures.** For that the map would have to measure about 9.0 bp, more than the published 7.4. Its standard error is 1.3 bp, so with a real
  effect of 7.4 bp that happens about 11 % of the time, and with two thirds of it, 0.1 %. Without any financing it would take 8.0 bp.
- So the map can answer whether the effect exists. It will probably not lead to a strategy that this sample can confirm.
- **The map is not independent of what is published.** Ito and Yamada found the pattern around 9:55 in 1999-2013, almost the same years.

## 18. A reversal system on three timeframes: signals, costs and power

Measured on 26 December 2026 with `src.reversal`. The rule, the markets and the periods are in [PROTOCOL.md](PROTOCOL.md) §15.
No return of a real signal had been computed when this was written. The map ran later the same day: H24 in [RESULTS.md](RESULTS.md).

### Signals and costs

Cost, reward and power are in units of what a trade risks (R). The reward is the distance to the end of the impulse. `Break-even` is the share of wins
that pays the costs if everything is closed there. Medians, except the counts.

| Style | Group | Signals | A year | Risk, % of price | Reward | Cost | Break-even |
|---|---|---|---|---|---|---|---|
| `day` | crypto | 801 | 267 | 3.04 | 0.62 | 0.04 | 64 % |
| `day` | currencies | 2,043 | 170 | 0.36 | 0.58 | 0.08 | 68 % |
| `day` | indices | 450 | 113 | 0.67 | 0.56 | 0.07 | 69 % |
| `day` | gold | 115 | 23 | 0.53 | 0.57 | 0.13 | 73 % |
| `day` | silver | 111 | 22 | 1.08 | 0.65 | 0.25 | 76 % |
| `swing` | crypto | 14 | 7 | 19.2 | 0.57 | 0.01 | 64 % |
| `swing` | currencies | 33 | 4 | 1.67 | 0.34 | 0.02 | 76 % |
| `swing` | indices, gold and silver | 9 | | | | | |

- Years without any signal are not counted in `A year`.
- **The end of the impulse is close.** Waiting for the small timeframe to turn uses up part of the way. Users of such rules report rewards of 1.25 to 1.6 and
  57 % of wins. Here only 4 to 12 % of the `day` signals offer 1.25 or more, and 57 % of wins would lose money at the median reward.
- **Not included in the cost:** financing or funding, and what a stop loses beyond its price. On random series half of the `day` trades last less than
  22 hours, and one in ten more than six days. For a currency those six days cost about 0.05 R more.
- The pivots of point 10 drop three entries in ten.

### Validation on series without direction

Four histories per symbol keep the size of every minute and draw its sign at random. Before costs:

| Style | Trades | Wins | Wins expected by chance | `whole`, R | `parts`, R |
|---|---|---|---|---|---|
| `day` | 15,865 | 62.5 % | 62.6 % | −0.001 (−0.013 to 0.012) | 0.006 (−0.007 to 0.021) |
| `swing` | 221 | 67.9 % | 66.8 % | 0.013 (−0.092 to 0.112) | −0.020 (−0.125 to 0.084) |

Intervals are at 95 %. Neither exit earns anything where nothing can be earned. A test also changes every later minute and requires the same signals.

The random series give about as many signals as the real ones: 6,392 a history against 5,810 in `day`, and 91 against 79 in `swing`, both before
the filter of the crypto universe. The pattern itself is therefore no sign of an order in prices. H24 measures whether what follows differs.

### Power

Share of simulated histories in which the mean of `whole` after costs is above zero, one-sided. Trades of a group on the same side and day win or lose together.
The strict level divides 5 % among the twelve rows computed, the five groups of each style and their totals.

| Style | Group | 0.1 R at 5 % | 0.2 R at 5 % | 0.2 R, strict | 0.3 R, strict |
|---|---|---|---|---|---|
| `day` | crypto | 84 % | 100 % | 100 % | 100 % |
| `day` | currencies | 100 % | 100 % | 100 % | 100 % |
| `day` | indices | 77 % | 100 % | 98 % | 100 % |
| `day` | gold | 46 % | 94 % | 73 % | 100 % |
| `day` | silver | 45 % | 94 % | 74 % | 100 % |
| `swing` | all | 38 % | 81 % | 50 % | 95 % |

- **The gain users report, 0.57 R per trade after costs, cannot exist in most groups with `whole`.** Winning every trade would not reach it, because the reward is smaller. In crypto
  and in currencies it would take nearly every trade.
- With no gain at all, the test finds one in 5 to 8 % of the histories in the `day` groups, and in 9 % in `swing`. It is slightly generous, more so with few trades.
- `swing` has too few signals to judge any group alone. It can only be read as a whole.

## 19. The cells of the map of effects, and what cannot be known

Computed on 26 December 2026 with `uv run python -m src.cells power`, after the rules of [PROTOCOL.md](PROTOCOL.md) §16 were committed. **No mean return of any cell was computed.**
Returns enter through their size alone: their squares summed by date, common to the markets that share it, or the reaction of random levels. Power is that of a two-sided normal test at 0.05 / 40
in prices and 0.05 / 12 in dates. `Smallest` is the effect found 80 % of the time. σ is the volatility of the same window known beforehand.

### Closed list: cells that can be measured

| Entry | Cell | Data | Events | Assumed | Smallest | Power |
|---|---|---|---|---|---|---|
| Prices | `level swing`, indices | Eight indices, 2011-2014 | 1,356 | 0.40 ATR(1h) | 0.23 | 100 % |
| Prices | `level channel`, indices | The same | 1,556 | 0.44 ATR(1h) | 0.23 | 100 % |
| Prices | `level swing`, metals | Gold and silver, 2010-2014 | 355 | 0.83 ATR(1h) | 0.51 | 100 % |
| Prices | `level channel`, metals | The same | 620 | 0.90 ATR(1h) | 0.33 | 100 % |
| Prices | `opening_gap` | Eight indices, 2011-2014 | 3,609 | 0.077 ATR(1d) | 0.049 | 99.9 % |
| Dates | `hours_currencies` | EURUSD, GBPUSD, USDCHF, 2003-2014 | 8,990 | 0.086 σ | 0.063 | 99 % |

- **Levels and gaps have no published size, so what is assumed is twice their cost.** That is a large effect, most of all in metals. Without a discovery, these cells would exclude a reaction worth
  trading and not a small one. The 0.09 ATR of Osler (2000) would go unseen, as in H17.
- **`hours_currencies` covers years of the published sample** (1997-2007), so a positive result would mostly repeat it. It also contains the hours before and after the European fixings, so the
  fixings get no cell of their own.
- **Exact prices of `opening_gap`.** The last price of a session is the first quoted from five minutes before its close, where the position also ends. The gap runs from there to the first quote of the
  next session, and the entry is the first quote from five minutes later. The ATR is the one known the day before.

- **Updated the same day, before H25 was registered.** Returns that cross an expiry are now left out of the levels of indices too, as §16 asks. Events fall to 1,263 and 1,472, and the smallest effects
  become 0.25 and 0.23. Both cells keep their power, and the table above is the one that chose them.

### Cannot be known with the part of the data the map may read

| Entry | Cell | Events | Years read | Assumed | Smallest | Power | Years needed |
|---|---|---|---|---|---|---|---|
| Dates | `half_hour`, all | 5,160 | 12 | 0.034 σ | 0.038 | 68 % | 15 |
| Dates | `half_hour`, indices alone | 968 | 4 | 0.039 σ | 0.064 | 27 % | 11 |
| Dates | `half_hour`, metals alone | 1,179 | 5 | 0.055 σ | 0.099 | 21 % | 16 |
| Dates | `half_hour`, currencies alone | 3,013 | 12 | 0.025 σ | 0.046 | 20 % | 41 |
| Dates | `month_end_bonds` | 643 | 18 | 0.170 σ | 0.197 | 63 % | 24 |
| Dates | `carry`, currencies and bonds | 298 | 25 | Sharpe 0.57 | 0.74 | 49 % | 42 |
| Dates | `turn` | 579 | 48 | 0.154 σ | 0.230 | 35 % | 107 |
| Dates | `summer` | 48 | 48 | 7.3 points | 11.8 | 28 % | 125 |
| Dates | `hours_gold` | 1,224 | 5 | 0.062 σ | 0.113 | 20 % | 16 |
| Dates | `bitcoin_hours` | 1,036 | 3 | 0.061 σ | 0.124 | 15 % | 12 |
| Dates | `positions` | 144 | 12 | Sharpe 0.4 | 1.07 | 7 % | 86 |
| Dates | `night` | 6,895 | 4 | 0.019 σ | 0.075 | 3 % | 66 |
| Prices | `pullback`, currencies | 758 | 12 | 0.2 R | 0.24 | 54 % | 18 |
| Prices | `retest`, currencies | 239 | 12 | 0.2 R | 0.31 | 28 % | 29 |
| Prices | `trap`, currencies | 270 | 12 | 0.2 R | 0.47 | 7 % | 65 |
| Prices | `pullback`, indices | 198 | 4 | 0.2 R | 0.51 | 5 % | 26 |
| Prices | `retest`, indices | 47 | 4 | 0.2 R | 0.69 | 2 % | 48 |
| Prices | `trap`, indices | 93 | 4 | 0.2 R | 0.92 | 1 % | 84 |
| Prices | `pullback`, `retest`, `trap`, metals | 36, 8, 5 | 5 | 0.2 R | 1.0 to 2.6 | under 1 % | over 100 |
| Prices | `trend`, all | 3,414 | 24 | 0.077 σ | 0.138 | 17 % | 76 |
| Prices | `trend`, currencies | 2,131 | 24 | 0.077 σ | 0.190 | 6 % | 144 |
| Prices | `trend`, US stocks since 1926 | 570 | 48 | 0.077 σ | 0.254 | 2 % | over 500 |
| Prices | `trend`, bonds, stocks and energy, each alone | 196 to 600 | 12 to 24 | 0.077 σ | 0.26 to 0.33 | 1 to 2 % | over 200 |
| Prices | `low_close` | 1,347 | 4 | 0.094 σ | 0.190 | 11 % | 16 |
| Prices | `weekend_gap`, metals | 151 | 5 | 0.197 σ | 0.786 | 1 % | 80 |

- **None of these is run,** and none is counted as false. The years needed assume the same markets and the same noise.
- **A position that is always held needs a Sharpe ratio of about 3.7 over the square root of the years.** That is 0.74 in 25 years and 1.07 in 12. No published premium of this kind reaches it in one class of
  markets, which is why trend, carry and positions cannot be settled here.
- **Three are close:** `half_hour`, `month_end_bonds` and `pullback` in currencies. The size assumed, the cut and the level were fixed first and stay. All the groups of `pullback` together would
  reach about 71 %, taking the groups as independent.
- `carry` is computed from its published Sharpe ratios, taking the two parts as independent, and from 25 years, although bonds start later. Its power is therefore an upper limit. So is that of `positions`.
- `month_end_bonds` starts in November 1979, when the short rate of its source starts. Its noise and that of `turn` come from the middle of the month.
- Setups assume a fair bet at the reward of each signal, and that trades of a group on the same side and day win or lose together.

### Left out before computing anything

| Idea | Reason |
|---|---|
| Levels, setups and figures in bonds and single stocks | One price a day in bonds. No free intraday history of single stocks that includes the delisted ones (§8) |
| Oil by the minute | The source jumps between expiries without saying when (§8) |
| Trend among sectors of the stock market | No data on disk. With the recalled Sharpe ratio of 0.3 to 0.5, 48 years are not enough for two thirds of it |
| Currency fixings in Europe | The same hours as `hours_currencies` |
| Reversal after the end of the month in currencies | About 4 bp, twelve times a year: far below the smallest effect visible |
| Front-running the roll of commodity indices | The funds grew after 1997, where the map of daily data ends |
| Days of the Federal Reserve | About 32 announcements in 2011-2014 |
| Weekends of stock perpetuals | 27 weekends (§13); closed later by their costs |
| Unlocks of tokens; quarter-hour patterns in crypto | No free history of the calendar was found; far below the cost of a trade |
| Volatility of bitcoin, and options elsewhere | Five years at most, or no free history |
| Value: currencies, countries, metals | Always held, so the same limit as carry; for countries, only 27 usable years (§16). Metals have no accepted measure |
| Funding of index, metal and stock perpetuals | It has its own line and less than two years of data |
| Several signals together | It needs pieces that work first |

### Places for figures and one discretionary play

Six were taken: the counts are in §20.

Independent bets needed to find 0.2 R at least 80 % of the time (`src.cells figures`). Signals of a group on the same side and day count as one. The reward is the distance to the objective over that to the stop.

| Reward | Bets | A year in currencies (12) | Indices (4) | Metals (5) | Crypto (3) |
|---|---|---|---|---|---|
| 0.5 | 207 | 17 | 52 | 41 | 69 |
| 1 | 414 | 34 | 104 | 83 | 138 |
| 1.5 | 621 | 52 | 155 | 124 | 207 |
| 2 | 828 | 69 | 207 | 166 | 276 |
| 3 | 1,242 | 104 | 310 | 248 | 414 |

- **Twenty-four places,** six definitions in four groups, inside the 40 of the entry. With the five above, 29 at most. The level stays at 0.05 / 40 even if fewer enter.
- A play that asks for twice what it risks needs 828 separate bets. `pullback`, the closest thing measured, gave 700 in the currencies in twelve years. Such a play will probably be measurable only with every
  group together, or not at all. Its counts decide.

## 20. Classical figures and one discretionary play: signals and power

Computed on 26 December 2026 with `uv run python -m src.figures quality`. The definitions are in [PROTOCOL.md](PROTOCOL.md) §17, committed before any count. **Nothing that happened after a signal was read.**

### The timeframe

§16 asked for 4h if at least 12 of the 24 cells had power there, and 1h if not. With 4h bars, two do: `double` and `wedge` in currencies. **All the figures use 1h bars.** The play has its own, the daily and the 1h.

### Cells that enter the map of prices

| Cell | Signals | Separate bets | Reward | Median cost | Smallest effect | Power |
|---|---|---|---|---|---|---|
| `double`, currencies | 2,031 | 1,679 | 0.76 | 0.03 R | 0.09 R | 100 % |
| `head_shoulders`, currencies | 1,380 | 1,254 | 1.05 | 0.04 R | 0.12 R | 100 % |
| `wedge`, currencies | 4,686 | 3,209 | 1.82 | 0.06 R | 0.12 R | 100 % |
| `flag`, currencies | 3,356 | 2,495 | 2.97 | 0.07 R | 0.16 R | 96 % |
| `double`, crypto | 945 | 560 | 0.76 | 0.02 R | 0.17 R | 94 % |
| `triangle`, currencies | 1,749 | 1,433 | 2.03 | 0.06 R | 0.17 R | 92 % |

With the five of §19, the map of prices has **eleven cells.** The level stays at 0.05 / 40. A separate bet joins the signals of a group on the same side and day. The reward is the median distance to the objective over that to the stop.

### Cannot be known with the part of the data the map may read

| Cell | Signals | Smallest effect | Power | Years needed |
|---|---|---|---|---|
| `double`, indices | 446 | 0.20 R | 79.6 % | 4.03, and there are 4 |
| `wedge`, crypto | 2,783 | 0.21 R | 75 % | 3.2 |
| `head_shoulders`, crypto | 698 | 0.22 R | 66 % | 3.8 |
| `head_shoulders`, indices | 358 | 0.26 R | 46 % | 7 |
| `double`, metals | 187 | 0.27 R | 43 % | 9 |
| `wedge`, indices | 1,093 | 0.27 R | 40 % | 7 |
| `triangle`, crypto | 1,186 | 0.28 R | 38 % | 6 |
| `flag`, crypto | 2,394 | 0.28 R | 36 % | 6 |
| `triangle`, indices | 352 | 0.39 R | 13 % | 15 |
| `wedge`, metals | 225 | 0.41 R | 11 % | 21 |
| `flag`, indices | 606 | 0.42 R | 10 % | 17 |
| `head_shoulders`, metals | 94 | 0.42 R | 10 % | 22 |
| `triangle`, metals | 115 | 0.58 R | 3 % | 41 |
| `flag`, metals | 128 | 0.64 R | 3 % | 51 |
| `play`, every market together | 37 | 1.36 R | under 1 % | over 500 |

- **`double` in indices misses the 80 % by less than half a point,** and stays out. The bar was fixed first.
- **The play cannot be judged with data.** Thirty signals come from currencies, six from crypto, one from metals and none from indices, where a limit of 60 days crosses an expiry almost always. Each condition is common alone; together
  they are rare. 828 separate bets would be needed.

### What the counts already show

- **Figures appear as often where there is nothing to find.** Series with the sign of each minute drawn at random give 25,455 signals per history, and the real ones 24,849. Seeing a figure is no evidence of anything.
- **They are different bets.** The largest overlap is between `head_shoulders` and `double`: 9 % of the former complete a `double` in the same bar. A head less than 1 ATR below its shoulders counts as both.
- In currencies, 60 % of the heads and shoulders have a neckline that slopes against the trade, and 37 % of the triangles break before two thirds of the way to where their lines meet. 59 % of `double` have three lows or highs.
- **Hong Kong and Paris** still give 79 and 257 signals in spite of expiring every month: figures and limits on 1h bars take days, not weeks.

### Validation

Four random histories per symbol, 101,788 trades with the exit of §17, before costs. Every mean has to be zero.

| Figure | Trades | Mean R | 95 % interval | p | Spread | Spread assumed by the power |
|---|---|---|---|---|---|---|
| `head_shoulders` | 11,372 | 0.008 | -0.011 to 0.026 | 0.43 | 1.00 | 1.02 |
| `double` | 15,258 | 0.011 | -0.003 to 0.023 | 0.11 | 0.78 | 0.87 |
| `triangle` | 13,208 | -0.010 | -0.032 to 0.011 | 0.36 | 1.34 | 1.49 |
| `wedge` | 39,741 | 0.008 | -0.005 to 0.021 | 0.24 | 1.32 | 1.38 |
| `flag` | 22,009 | 0.017 | -0.008 to 0.042 | 0.16 | 1.68 | 1.80 |
| `play` | 200 | -0.133 | -0.326 to 0.068 | 0.19 | 1.30 | 1.94 |

The detectors and the exit do not create a gain. The real spread is a little below the assumed one because some trades end at their limit, so the power above is slightly low.
This checks the exit, not the comparison with random entries, which has its own validation before the map runs (§16).

## 21. Shares of blank-check companies below the cash held for them

Preparation of one idea: buying a SPAC for less than its part of the trust and waiting for the cash. `src.spacs` holds the data, the costs and the power. Measured on
26 December 2026. The rule, the assumed effect and the criteria are in [PROTOCOL.md](PROTOCOL.md) §19, committed before any price was compared with the cash. **What each purchase
would have earned has not been computed,** and from 2024 only counts were read.

### Sources

All from the SEC, free and without an account.

| Data | Source | What it gives |
|---|---|---|
| Prices | [Fails to deliver](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data), two files a month since July 2009 | The close of the day before, for every security with a fail that day, dead ones included |
| Which companies | XBRL frames: trust against total assets at each quarter | 1,400 companies that held over 90 % of their assets in a trust of at least 10 million dollars, whatever they became later |
| Cash per share | XBRL facts of each company, and the notes of its balance sheets for the figures split by class of share | Redeemable value over redeemable shares, or the stated redemption price, with its date of filing |
| Listing and end | List of filings | Prospectus; closing of a merger (form 8-K, item 5.06); exit from the exchange |

- **Dead companies are there.** Taking today's industry code or name would have left out those that merged.
- **Prices and companies are joined by name,** cut at 30 characters and abbreviated in the price files. A security that fits two companies is left out, and so are units, warrants and rights.
- **Prices with an error exist:** one that is 10 % away from two equal neighbours is dropped. Some remain.
- **Where a filing gives both figures,** the redeemable value over the shares agrees with the stated price within one cent in 90 % of 2,671 balances, and within five in 96 %.

### Coverage

| Year | SPACs alive | With a price | And with cash per share | Days with a price | Bought by the rule |
|---|---|---|---|---|---|
| 2011 | 10 | 5 | 2 | 111 | 2 |
| 2012 | 13 | 6 | 3 | 171 | 3 |
| 2013 | 18 | 10 | 3 | 299 | 3 |
| 2014 | 17 | 15 | 10 | 565 | 10 |
| 2015 | 26 | 21 | 17 | 590 | 17 |
| 2016 | 25 | 22 | 19 | 729 | 15 |
| 2017 | 45 | 37 | 29 | 1,698 | 24 |
| 2018 | 71 | 62 | 45 | 2,674 | 32 |
| 2019 | 96 | 84 | 52 | 3,566 | 11 |
| 2020 | 300 | 203 | 119 | 7,095 | 39 |
| 2021 | 828 | 666 | 546 | 32,227 | 296 |
| 2022 | 726 | 646 | 632 | 21,776 | 396 |
| 2023 | 497 | 412 | 401 | 10,849 | 79 |
| 2024 | 266 | 208 | not completed | 4,762 | sealed |
| 2025 | 243 | 169 | not completed | 4,018 | sealed |
| 2026 | 336 | 289 | not completed | 6,636 | sealed |

"Bought by the rule" counts the companies with a signal in that year.

- **The data are good enough.** 88 % of the companies have some price, half of the prices come two days or less after the previous one, and the cash is known on 72 % of the days before 2024.
- **A price appears only on days with a fail,** which is not a random sample of days. The files are published weeks later, so they serve to study the past and not to trade.
- **Before 2011 there is nothing to use:** small companies did not file structured balances.
- **The chances come together.** 2021 and 2022 hold three quarters of the companies with a signal in each year. In 2023 the median price was above the last cash known, which does not count the interest earned since.

### Costs

Half of the spread, from the reversal of prices on consecutive days, is 3 to 4 cents a share until 2017 and 1 to 3 since, that is, 0.1 to 0.4 % of a share of 10 dollars. The rule never charges less than 2
cents, plus half a cent of commission. Closes, not quotes, are behind this figure, and it is an estimate. What a broker charges for a redemption has not been checked.

### Power

As strategy number 10. `uv run python -m src.spacs power`: 1,000 histories per row, 147 months from 2011 to 2023, with 62 % of the capital in use on average.

| Share of the difference that is kept | Costs | Gain over bills, a year | Noise, a year | Every criterion |
|---|---|---|---|---|
| **2/3, the assumption** | **as measured** | **1.1 %** | **6.4 %** | **3 %** |
| all of it | as measured | 1.8 % | 6.4 % | 7 % |
| all of it | none | 2.0 % | 6.4 % | 9 % |
| 1/3 | as measured | 0.3 % | 6.4 % | 0.7 % |
| 2/3 | double | 0.8 % | 6.4 % | 2 % |
| none | as measured | -0.4 % | 6.4 % | 0 % |
| 2/3, monthly moves cut at 5 % | as measured | 1.1 % | 2.1 % | 14 % |
| all of it, monthly moves cut at 5 % | as measured | 1.8 % | 2.1 % | 33 % |
| all of it, monthly moves cut at 5 % | none | 2.0 % | 2.1 % | 41 % |

**No strategy was registered.** The rule fixed before these figures asked for 50 %. Not even the best case, with no costs, no late redemption and the large moves cut, gets there.

- **The gain is small because the difference is.** The median signal is 2 to 5 % below the cash with about a year to wait, so 2 to 3 % a year in most years, and part of it goes in the company's taxes and the purchase.
- **The cash is a floor at the end, not month by month.** Of 175 monthly moves over 5 %, 119 are rises, and 2020 is by far the noisiest year. Announcements of mergers are the likely cause, not checked. The simulation gives them a
  random sign, which is harsh with an idea that gains from a rise. That is why the rows with the moves cut are published.
- **Part of the large differences are not bargains.** 40 % of the prices more than 5 % below the cash fall in the last 45 days before the end of the SPAC. By then the time to ask for the cash may have passed: the share is already that of the merged company.

### What this does not answer

- Whether each purchase would have been paid in full. Redemption dates and amounts are in the text of the filings and were not read.
- Judging each purchase by its redemption, instead of month by month, would have less noise. It would be another rule, designed after seeing these figures, and nearly all its cases come from one episode, 2021 and 2022, which count as few bets and not as hundreds.

## 22. Daily prices of US stocks, and the shares that insiders buy

Preparation of one map: do the shares that officers and directors buy rise more than similar ones? The rules are in [PROTOCOL.md](PROTOCOL.md) §20, committed before the noise and the power of the purchases were
computed. `src.stocks` holds the prices, `src.insiders` the rest. Measured on 26 December 2026. **No gain of the purchases has been computed, nor its sign.** From 2017 on only counts were read.

### Sources

All from the SEC, free and without an account.

| Data | Source | What it gives |
|---|---|---|
| Prices | [Fails to deliver](https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data) (§21), since July 2009 | The close of the session before, for each security with a fail that day, dead ones included |
| Purchases | [Forms 3, 4 and 5 of insiders](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets), one file a quarter | Who bought, when, how much, at what price, and the day of the form |
| Company of each symbol | The same forms | Which company used a symbol, and when |
| Size | XBRL frames: shares outstanding | One count a quarter, used 45 days after its date |

- **The price is that of the session before the file.** The changes of SPY in these files have a correlation of 0.992 with those of the US market on that session, and of -0.05 one session earlier or later.
- **Joined by CUSIP.** A security belongs to the company that used its symbol within half a year, if both names start alike. Funds without insiders, notes and warrants are left out this way. One class of share at
  a time, and a new CUSIP takes over when the old one ends.
- **Splits:** a jump in the price confirmed by the number of shares. Without that number, only an exact half, third or quarter from over 25 dollars, or a rise with a new CUSIP. Those of Apple, Coca-Cola,
  Citigroup and Netflix are found. Before 2011 few companies stated their shares, so fewer are found: 21 in 2010, against 168 to 225 a year in 2011-2016. A split that is missed looks like a loss.
- **Wild jumps remain:** 23,000 rises over 70 %, or falls as large, before 2017, of which 1,300 between prices of 2 dollars or more. Some are real and some are wrong quotes of shares that barely trade.

### Coverage

| Year | Companies | With a price each day | Days with a price, median company | With known size | Splits | Reverse splits |
|---|---|---|---|---|---|---|
| 2009, half | 6,766 | 3,446 | 87 of 127 | 7 % | 6 | 55 |
| 2010 | 7,062 | 3,532 | 152 of 250 | 24 % | 21 | 149 |
| 2011 | 6,897 | 3,307 | 144 | 66 % | 168 | 84 |
| 2012 | 6,644 | 3,171 | 143 | 79 % | 174 | 86 |
| 2013 | 6,612 | 2,934 | 129 | 78 % | 203 | 72 |
| 2014 | 6,631 | 3,319 | 153 | 81 % | 217 | 74 |
| 2015 | 6,545 | 3,311 | 153 | 82 % | 225 | 89 |
| 2016 | 6,261 | 2,512 | 110 | 82 % | 181 | 120 |
| 2017 | 6,121 | 2,043 | 89 | 81 % | 158 | 73 |
| 2018 | 6,081 | 2,182 | 97 | 81 % | 135 | 62 |
| 2019 | 5,933 | 1,796 | 76 | 79 % | 144 | 72 |
| 2020 | 6,031 | 1,970 | 87 | 80 % | 191 | 82 |
| 2021 | 6,970 | 2,385 | 93 | 78 % | 158 | 46 |
| 2022 | 6,736 | 2,516 | 100 | 79 % | 154 | 96 |
| 2023 | 6,485 | 2,353 | 98 | 80 % | 170 | 221 |
| 2024 | 6,227 | 1,804 | 69 | 79 % | 224 | 175 |
| 2025 | 6,238 | 1,783 | 67 | 80 % | 237 | 164 |
| 2026, to November | 6,136 | 1,734 | 60 | 79 % | 183 | 400 |

**Size before mid-2011 is mostly unknown:** small companies did not file structured reports. Those shares form a group of their own and are compared with each other by past gain and price only.

Purchases that count, and those that can be used. "Priced" have a price within 10 days after the form, and "matched" have controls too:

| Year | Forms | Companies | `any` | Priced | Matched | `together` | Priced | Matched |
|---|---|---|---|---|---|---|---|---|
| 2009, last quarter | | | | 656 | 573 | | 196 | 167 |
| 2010 | 6,470 | 1,952 | 3,228 | 2,711 | 2,399 | 888 | 743 | 635 |
| 2011 | 8,770 | 2,268 | 3,828 | 3,195 | 2,848 | 1,360 | 1,140 | 996 |
| 2012 | 6,801 | 1,929 | 3,168 | 2,642 | 2,311 | 1,031 | 841 | 712 |
| 2013 | 6,104 | 1,821 | 2,958 | 2,477 | 2,144 | 915 | 769 | 612 |
| 2014 | 7,344 | 2,045 | 3,358 | 2,864 | 2,550 | 1,155 | 1,001 | 831 |
| 2015 | 8,792 | 2,209 | 3,792 | 3,321 | 3,015 | 1,332 | 1,175 | 1,030 |
| 2016 | 7,195 | 1,953 | 3,149 | 2,578 | 2,066 | 1,050 | 857 | 667 |

From 2017 to 2023 there are 2,945 to 3,699 `any` a year, and 943 to 1,470 `together`. The last months of 2016 have no matched events because their term ends in 2017.

- **How the terms end:** 97 % at a price within 14 days, in purchases and in the rest. 2.9 % of the purchases and 1.9 % of the rest end at an earlier price in one month, and 3.1 % and 3.0 % in three. At most 0.2 % have no price after the entry.
- **The purchases are of smaller companies:** a median of 0.6 billion dollars against 1.4, and 15 dollars a share against 18. They have a price on 65 % of the days against 70 %.

### Days with a price are not ordinary days

Measured on the shares that no insider had bought in three months, 3.8 million prices, each against similar shares of the same day (gain of the last three months, price and size):

| Share of the last three months with a price | Not bought | Bought | Next month | Next three months |
|---|---|---|---|---|
| Under 25 % | 2 % | 5 % | +70 bp | +176 bp |
| 25 to 50 % | 13 % | 19 % | +40 bp | +95 bp |
| 50 to 75 % | 46 % | 45 % | +10 bp | +33 bp |
| 75 to 90 % | 30 % | 24 % | -8 bp | -18 bp |
| Over 90 % | 9 % | 7 % | **-101 bp** | **-291 bp** |

- **Shares that fail every day do badly afterwards.** They may be the ones that are hard to borrow and that many people sell short. That was not checked.
- **It would have been taken for skill of the insiders.** They buy shares with fewer fails, and the first price after a purchase often comes after some days without one. Shares that nobody bought, weighted like the
  purchases, gain 14 bp in one month and 33 bp in three over their first control. That is 40 % of the effect assumed for three months.
- **The second control removes most of it.** 2.5 bp and 5.8 bp are left, with errors of 0.6 and 1.1. The map is judged against those figures.
- **Exits that come late** move the mean of shares like those bought by -3.5 and -2.3 bp, against the effect and small.

### Costs

Round trip of the shares that insiders buy, by size, from two estimates that need only closes. The first looks at how many closes fall on round prices (effective tick, Holden 2009). It always gives a figure, and a
steady one from year to year. The second looks at how much of a day's change is undone the next day (Roll), after taking away the change of shares of similar size. It is zero in several groups, and it also counts reversals that are not a spread.

| Size | Round prices | Reversal | Round trip used |
|---|---|---|---|
| Under 100 million | 68 to 96 bp | 188 to 246 bp | 209 to 270 bp |
| 100 to 500 million | 18 to 23 bp | 41 to 104 bp | 50 to 115 bp |
| 0.5 to 2 billion | 7 to 9 bp | 0 to 80 bp | 12 to 85 bp |
| Over 2 billion | 3 to 4 bp | 0 to 23 bp | 5 to 26 bp |

Ranges over 2011-2016. The figure used is the larger one plus a cent a share of commission. Over the purchases, the mean is **69 bp** in `any` and **75 bp** in `together`. With round prices alone the spread is 20 and 22 bp. The real cost is probably
between both, and no quote was available to settle it. Three quarters of the purchases are in groups that cost less than 100 bp, 28 bp on average.

### Power

`uv run python -m src.insiders power`. Two-sided, at 0.05 / 4, with the effect assumed in §20:

| Cell | Purchases | Assumed | Error of the mean | Smallest seen 80 % of the time | Power | If all of the published effect remains | If half does |
|---|---|---|---|---|---|---|---|
| `any`, 1 month | 17,906 | 28 bp | 9.0 bp | 30 bp | 72 % | 98 % | 43 % |
| **`any`, 3 months** | 17,615 | 84 bp | 20.0 bp | 67 bp | **95 %** | 100 % | 74 % |
| `together`, 1 month | 5,650 | 28 bp | 14.4 bp | 48 bp | 28 % | 65 % | 15 % |
| **`together`, 3 months** | 5,572 | 84 bp | 23.3 bp | 78 bp | **86 %** | 100 % | 58 % |

**The two cells of three months are registered. Those of one month cannot be known** and are not run.

- **Against the 81 % of a first estimate** for `any` at three months. Its error was 25 bp, and here it is 20. About 1 bp comes from the way of measuring it: the first estimate gave each month the same weight, and that
  method gives 21 bp here. The rest comes from the changes in controls and events, not separated: the same session instead of the same half month, size as well, and one event per company until a month passes
  without purchases, 17,615 instead of 27,673. The second control hardly matters for the error (20.7 without it), nor do the extreme gains (18.8 with moves cut at 50 %).
- **`together` is the weaker of the two.** With the error by months of equal weight, 28 bp, its power would be about 70 %. The rule fixed quarters beforehand, so it enters, with that warning.
- **Existing is not paying.** The assumed 84 bp in three months leave about 15 after the 69 of the round trip, and 9 in `together`. The map can well find an effect that does not pay.

### What else these prices are good for

- **Yes, for terms of a month or more against similar shares,** with the second control. Shares that issue or buy back stock can be studied from 2012, when the number of shares is known for 79 % of the
  prices. Shares sold short to fund an issue may fail more often, so there the second control matters even more.
- **Yes, with less data, for portfolios that are published each quarter,** as long as the term is a quarter.
- **No, for what happens in one or a few days,** such as the reaction to results: the median company has a price on 44 to 61 % of the days in 2010-2016 and on 27 to 40 % since.
- **No dividends.** Over a year they matter, and more so in closed-end funds. Those ideas need them from another source.
- **Not to trade:** the files are published weeks later.

## 23. Published effects in stocks after their publication: files, costs and power

The rules are in PROTOCOL §21 and the code in `src.factors`. **No mean gain after a publication was computed or read here.** The means that do appear end before the signal starts to count.

### Files

A copy of 26 December 2026 in `data/factors/`, never overwritten and pinned by its SHA-256: 23 files of the French library. Seven are US portfolios by size and signal, twelve are the same for four signals in
Europe, Japan and Asia Pacific without Japan, and four hold the return of each whole market. The licence does not allow redistribution.

- **Complete.** No month is skipped or missing: the US from July 1963 to October 2026, the other regions from July 1990, or November 1990 in momentum.
- **Few companies in some groups.** From 1994 to 2023, the smallest portfolio read has 2 companies in `issuance` (those that neither issue nor buy back), 5 in `momentum` and 8 in `value`. Outside the United States, 4 in Asia Pacific and 7 in Japan.
- **Sealed by code, with tests.** `load()` gives the United States until December 2023 and refuses the rest. `noise()` takes away the mean of each signal before giving anything.
- The library rebuilds its history, so another copy can differ in old dates.

### Costs

Turnover comes from Novy-Marx and Velikov ([working paper, Table 3](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf)). Funds of one signal on US stocks charge
[0.20 % a year](https://www.justetf.com/en/etf-profile.html?isin=IE00BD1F4M44) and one on the S&P 500, [0.07 %](https://www.justetf.com/en/etf-profile.html?isin=IE00B5BMR087), so the fee adds 0.13 points.

| Signal | Replaced each month | Buying the shares, a year | Through a fund, a year |
|---|---|---|---|
| `value` | 2.9 % | 0.09 % | 0.22 % |
| `momentum` | 34.5 % | 1.08 % | 1.21 % |
| `accruals` | 5.7 % | 0.18 % | 0.31 % |
| `volatility` | 24.6 % | 0.77 % | 0.90 % |
| `issuance` | 14.4 % | 0.45 % | 0.58 % |
| `investment` | 6.4 % | 0.20 % | 0.33 % |
| `profitability` | 2.0 % | 0.06 % | 0.19 % |
| **`together`** | | 0.36 % | **0.49 %, 4.1 bp a month** |

- **The fund decides.** It is the dearer one by construction, since it pays the same trading and its fee.
- **Three things push the figure up.** That turnover is of tenths, not fifths; `issuance` was rebuilt monthly there and is rebuilt yearly in the library; and the trading of the control is taken as zero.
- **One pushes it down.** 26 bp describes large companies in 2011-2016, and trading was dearer in the 1990s. Half of what that study charges to both sides, over 1963-2013 and with small companies, would be 11.6 bp a month with the fee. The
  gain would hardly pay that. The answer is therefore about earning it today, not about having earned it then.
- **Not every signal has a fund.** They exist for `value`, `momentum` and `volatility`. For `accruals` and `issuance` none was looked for.

### Power

`uv run python -m src.factors power`. Basis points a month, two-sided at 0.05 / 4. "In its study" is the mean gain in the library during the sample of each study.

| Cell | Months | In its study | Assumed, two thirds | Error of the mean | Smallest seen 80 % of the time | Power | If 42 % remains |
|---|---|---|---|---|---|---|---|
| **`together`** | 360 | 22.7 | 15.1 | 4.35 | 14.5 | **84 %** | 38 % |
| `momentum` | 360 | 55.1 | 36.7 | 16.5 | 55.0 | 39 % | 14 % |
| `issuance` | 180 | 26.7 | 17.8 | 9.2 | 30.9 | 28 % | 10 % |
| `accruals` | 324 | 13.3 | 8.9 | 6.4 | 21.4 | 13 % | 5 % |
| `value` | 372 | 21.7 | 14.5 | 11.4 | 38.1 | 11 % | 4 % |
| `investment` | 180 | 15.1 | 10.0 | 10.2 | 33.9 | 7 % | 3 % |
| `profitability` | 120 | 13.4 | 8.9 | 8.9 | 29.9 | 7 % | 3 % |
| `volatility` | 204 | -5.3 | -3.5 | 18.5 | 61.9 | 0 % | 0 % |

**Only `together` is registered.** No signal can be judged alone.

- **Fama and French (2008), large companies, July 1963 to 2005:** 41 bp for `momentum`, 20 for `accruals` and 26 for `issuance`, against 55, 13 and 27 here. They compare with companies of similar size and value, and over other years.
  With their three figures, the power is 82 %. With the lower of both in each, 73 %.
- **`volatility` gained less than the rest already in its study.** Calm companies are said to give more for their risk, not more in all, and the rule measures the plain gain. It takes away from the assumed effect and it stays: it was fixed before seeing this.
- **It leans on `momentum` and `value`.** Without either, the power falls to 49 %. Until 1996 the book holds only those two. Without any other one, it stays between 80 and 86 %. From 2009 alone it would be 61 %.
- **The error is the one of quarters.** By months it would be 4.1 and by whole years 4.5.

**Chance of each answer of the map,** in 1,000 histories with the real noise, its sign drawn by quarters:

| What remains | Found | Two thirds of years | Two thirds of signals | Pays | Beats the market | All |
|---|---|---|---|---|---|---|
| All of it | 100 % | 100 % | 99 % | 100 % | 99 % | 98 % |
| Two thirds | 82 % | 99 % | 94 % | 100 % | 94 % | **76 %** |
| 42 % | 38 % | 78 % | 79 % | 89 % | 80 % | **31 %** |
| Nothing | 1 % | 5 % | 24 % | 18 % | 29 % | 1 % |

- **If the published decline is right, the map will probably not see it.** "Nothing seen" would then not mean that nothing is left, and the largest effect that the interval admits has to be given.
- **Against the market the noise is larger,** 7.0 bp instead of 4.35. That is why no significance was asked there: its power would be 37 %. These histories assume that large, medium and very large companies gain the same.

### The strategy that would follow

`uv run python -m src.factors strategy`. Four signals in three regions, 396 months, with every criterion of PROTOCOL §21 and as trial 10. The error is 2.9 bp a month over the groups and 4.5 over the market, and the cost, 5.7 bp.

| Left of the gain in the studies | After costs, a month | Deflated Sharpe ratio | Two thirds of years | Drawdown | Every criterion |
|---|---|---|---|---|---|
| Two thirds | 9.4 bp | 65 % | 93 % | 87 % | **61 %** |
| 42 % | 3.8 bp | 8 % | 31 % | 63 % | 7 % |
| Two thirds of two thirds | 4.4 bp | 11 % | 41 % | 67 % | 10 % |
| Nothing | -5.7 bp | 0 % | 0 % | 3 % | 0 % |

- **It is less than the 78 to 94 % of a first estimate,** which looked only at the deflated ratio with 10 or 12 bp after costs, used weights that knew the whole period and an error of 2.5 bp.
- **It needs about 62 % of the gain of the studies to reach a power of 50 %.** A strategy takes two thirds of what its map measures, so the map would have to find about 93 % of that gain, 21 bp a month. If two thirds are really left, that
  happens by luck about one time in twelve. **The map can answer its question, but a strategy after it is unlikely.**
- **Part of 1991-2023 comes before the publication** of `investment` (2009) and `profitability` (2014). A gain there shows that the effect existed in other countries, not that it can still be earned. That is why the months after the publication have their own criterion.

## 24. Daily short sale volume: the terms of use do not allow this study

The question was whether the shares with the fewest short sales gain more than similar ones. FINRA publishes, for each security and session since August 2009, the short and the total volume reported off the exchanges.
**The study stopped before it began:** its rules, costs and power were not written or computed, and no gain was read. The terms were read on 26 December 2026.

| Way to get the data | What it allows | Is it enough? |
|---|---|---|
| [Daily files](https://www.finra.org/finra-data/browse-catalog/short-sale-volume-data/daily-short-sale-volume-files) of the website | Free for non-commercial use, under the [terms of use](https://www.finra.org/terms-of-use) of 9 November 2023 | **No:** see below |
| [Query API](https://developer.finra.org/docs) | Non-commercial use and derived data, under its [terms for equity data](https://developer.finra.org/specific-terms-equity-data) of 20 December 2022. It needs an account and a key | **No:** it holds only the last 12 months |
| [Written permission](https://www.finra.org/contact-finra/permission-use-finra-copyrighted-material) | Whatever is agreed | Not requested |

Being free for non-commercial use is not enough, because the restrictions of the website apply on top. Four of them describe this study:

- **(d)** no database may be built from the website, unless other terms there allow it. The page of the files gives none.
- **(e)** nothing may be copied in bulk or with tools that gather data. The map needs about 3,700 files.
- **(m)** no part may be used to develop software, or with a model or process designed to predict trades for a portfolio.
- **(o)** no use without written permission for that purpose.

**What would reopen it:** a written permission that covers a bulk download since 2009, its storage, and research on trading rules whose aggregate results are published. The same files from another site would not solve it
unless that site has the right to pass them on.

## 25. Portfolios that repeat by calendar month: files, costs and power

The rules are in PROTOCOL §22 and the code in `src.seasons`. **No gain of 1938-1962 or 2012-2023 was read here:** the power comes from calendars whose months were shuffled. The means that do appear belong to the years of the study.

### Files

A copy of 26 December 2026 in `data/seasons/`, never overwritten and pinned by its SHA-256: five files of the French library. The licence does not allow redistribution. No month is skipped or missing from the first one until 2026.
The smallest portfolio in the clean years has 12 companies, in industries. `load()` stops in December 2023.

| Portfolios | From |
|---|---|
| 17 industries; tenths by size and by value | July 1926 |
| Tenths by return of the last year (`momentum`) | January 1927 |
| Tenths by dividend yield | July 1927 |

### Does the code measure what the study measured?

Best less worst in the years of the study, July 1963 to 2011, in basis points a month:

| Set | Here | Published | Without January, here | Published |
|---|---|---|---|---|
| Industries | 71 (t = 3.79) | 70 (t = 3.79) | 60 | 59 |
| Size | 73 | 135 | 34 | 73 |
| Value | 36 | 47 | 9 | 23 |
| `momentum` | 122 | 183 | 122 | 182 |
| All together | **86** (t = 6.8) | **130** (t = 8.65) | 66 | 90 |

**The industries give the same figure and the same t-value, so the calculation is the same.** The sorted portfolios differ more between them in the study. The likely reason, not checked, is where the tenths are cut: the library uses only the companies
of the New York exchange, so its smallest tenth is larger and less extreme. Adding the portfolio of companies without dividends changes nothing (82). For what these portfolios can show, the published figure is too high, and the rule takes the smaller one.

### Costs and power

`uv run python -m src.seasons power`. Basis points a month, two-sided at 0.05 / 3.

| Cell | Replaced each month | Cost | Seasonal gain in the study | Assumed | Error | Smallest seen 80 % of the time | Power |
|---|---|---|---|---|---|---|---|
| **`all`** | 81 % | 38.7 | 43.5 | 29.0 | 8.8 | 28.4 | **82 %** |
| `tradable` | 79 % | 21.5 | 33.0 | 22.0 | 7.0 | 22.5 | 78 % |
| `no_january` | 80 % | 34.9 | 24.9 | 16.6 | 8.8 | 28.5 | 30 % |

- **Only `all` is registered.** `tradable` misses by two points and the rule is not moved. With the figures planned at first, 43 and 30 bp, `all` would have had 99 % and `no_january` about 85 %, but the library does not support them.
- **In `all`, the assumed effect does not pay its cost.** The map can say whether the effect exists. Earning it with these 57 portfolios would take about nine tenths of what the years of the study gave.
- **If only half of the gain of the study is left,** the power of `all` is 53 %.
- The error of shuffled calendars and the one of whole years agree (8.8 and 8.5).

## 26. Volatility paid in advance in options: files, bias, costs and power

The rules are in PROTOCOL §23 and the code in `src.insurance`. **The map was not registered or run: no cell can find a realistic advantage.** No mean advantage, nor its sign, was computed or printed here. Only counts, noise, bias, costs and the worst month were.

### Files

- **Insured volatility:** nine indices of Cboe, daily, a copy of 26 December 2026 in `data/insurance/`, never overwritten and pinned by its SHA-256. The [terms of Cboe](https://www.cboe.com/terms/) allow one copy for personal, non-commercial use, so no series is
  published. The files reach the day of the download, and `implied()` drops what comes after each cut.
- **Prices:** closes in the files of fails to deliver of the SEC (§22). `build` does not open the files of 2021 on.

| Market | Index | Sales from | Until | Years with sales | Sessions with a price | Longest gap, sessions |
|---|---|---|---|---|---|---|
| GLD | GVZ | September 2009 | November 2020 | 11.0 | 2,322 | 7 |
| SLV | VXSLV | March 2011 | November 2020 | 8.1 | 2,113 | 12 |
| USO | OVX | September 2009 | November 2020 | 11.1 | 2,616 | 9 |
| TLT | VXTLT | June 2009 | November 2020 | 11.3 | 2,548 | 6 |
| AAPL | VXAPL | January 2011 | November 2016 | 5.9 | 1,678 | 4 |
| AMZN | VXAZN | January 2011 | November 2016 | 5.7 | 1,562 | 7 |
| GOOG | VXGOG | January 2011 | November 2016 | 5.7 | 1,418 | 8 |
| GS | VXGS | January 2011 | November 2016 | 5.7 | 1,422 | 6 |
| IBM | VXIBM | January 2011 | November 2016 | 5.8 | 1,560 | 8 |

- **The price in a file is the close of the session before.** Two checks agree. The splits of USO (29 April 2020) and GOOG (3 April 2014) appear in the file of the next day. And the size of a day's change goes with that of
  the index, with a correlation of 0.27 to 0.62, only when the date is moved back one session. With no move or with two it is 0.24 at most.
- **One defect:** AAPL split on 9 June 2014, but its files hold the old price for two more sessions. The code undoes the split where the file shows it.
- **After undoing the splits,** changes over 20 % are left only in USO in March and April 2020 and in AMZN on 23 October 2009, after its results and before its index begins.
- **Read by mistake:** the noise of the earlier look used the prices of the five stocks in 2017-2020, which §20 of PROTOCOL leaves unread. Only the error of the mean was printed. Those rows were deleted, and this code stops in 2016.

### The bias, on made-up series with a fair price

`uv run python -m src.insurance bias`, 2,000 histories of each kind with the coverage of the data. What each measure shows when there is nothing to find, cell `all`, in % of the insured volatility:

| Series | Plain mean | Assuming a lognormal ratio | Root after the mean (used) | False alarms at 5 %, positive side only | Threshold |
|---|---|---|---|---|---|
| Usual pace | 2.4 | 0.0 | 0.0 | 4 % | 2.80 |
| Slow | 1.5 | -0.1 | 0.0 | 4 % | 2.77 |
| Wild | 7.3 | 0.5 | 0.1 | 5 % | 2.99 |
| Jumps in each market | 5.0 | 0.9 | 0.1 | 5 % | 2.70 |
| Shocks to all, once in five years | 5.4 | 2.2 | 0.4 | **20 %** | **6.78** |

- **The plain mean would announce an advantage in 53 to 91 % of the histories without one.** In the data its bias is 5.0 % in TLT, 7.5 to 8.6 % in commodities and 4.0 to 7.4 % in stocks. That figure does not show the advantage: it stays
  the same if every ratio is multiplied by a number.
- **The correction holds in the five,** with 0.5 % left at most in any cell. The first runs, with 300 histories, had given 0.2 %.
- **Shocks are the limit of these data.** Whoever sells insurance is paid for a disaster that may not come in eleven years, and even less in six. Fair insurance then looks expensive, and no correction can know it. That is why the
  threshold of that kind of series is so high. How often shocks come and how large they are is an assumption, not a measure.

### Costs, money and the worst month

`uv run python -m src.insurance costs`. A call and a put at the money, one month, hedged every day. The money is for one contract of each, with the prices of the last sale read: 20 % of the value of the shares plus what
was received for both ([margin manual of Cboe](https://cdn.cboe.com/resources/membership/Margin_Manual.pdf)). A broker may ask for more.

| Market | Cost, % of the insured volatility | With the quoted spread | Money asked, dollars | Received, dollars | Worst month: realised over insured volatility |
|---|---|---|---|---|---|
| GLD | 2.0 | 2.6 | 4,161 | 771 | 4.2, from 27 March 2013 |
| SLV | 8.0 | 10.2 | 624 | 190 | 3.6, from 14 February 2020 |
| USO | 7.1 | 8.9 | 957 | 338 | 5.7, from 19 February 2020 |
| TLT | 2.7 | 3.4 | 3,760 | 559 | 4.4, from 21 February 2020 |
| AAPL | 0.8 | 1.0 | 2,756 | 526 | 2.5, from 29 July 2015 |
| AMZN | 0.4 | 0.5 | 19,739 | 4,488 | 1.8, from 1 August 2011 |
| GOOG | 0.3 | 0.3 | 18,168 | 2,935 | 2.9, from 22 June 2015 |
| GS | 1.0 | 1.3 | 5,396 | 1,189 | 2.4, from 26 October 2016 |
| IBM | 1.2 | 1.5 | 3,933 | 680 | 2.3, from 22 July 2011 |

- **By cell:** commodities 5.7 %, bond 2.7 %, stocks 0.7 % and all together 3.0 %. It is a lower limit (PROTOCOL §23), and the spreads are of 2003-2006, from a summary of the study.
- **What can be lost in a month:** with the volatility at `k` times the insured one, a hedged seller loses about `k - 1` times what was received. In the worst month of USO that is 4.7 times, over one and a half times the money asked
  at the start. In TLT, 3.4 times, half of that money. Without the hedge the loss has no limit.

### Power

`uv run python -m src.insurance power`. In % of the insured volatility, two-sided at 0.05 / 4.

| Cell | Years | Assumed | Error | Threshold | Power | Power with the normal threshold | Smallest seen 80 % of the time, normal threshold | Years needed, at least |
|---|---|---|---|---|---|---|---|---|
| `commodities` | 11.2 | 6.2 | 5.0 | 6.37 | 0 % | 10 % | 16.8 | 82 |
| `bond` | 11.3 | 5.7 | 4.1 | 5.16 | 0 % | 13 % | 13.8 | 66 |
| `stocks` | 5.9 | 1.0 | 2.8 | 6.73 | 0 % | 2 % | 9.3 | 510 |
| `all` | 11.4 | 4.3 | 3.2 | 6.78 | 0 % | 13 % | 10.5 | 68 |

- **It does not depend on the made-up shocks.** With the normal threshold, which ignores them, the best cell reaches 13 %. The years needed are those of that threshold.
- **Nor on the assumed advantage.** With the normal threshold, the bond without its deduction (10.7 %) would have 54 %, and `all` with an advantage of 7 % would have 39 %, and with 10 %, 75 %.
- **Nor on the correction.** The earlier look had promised 86 % for `all`, with an advantage of 7 % and an error of 2.0 %. That was the error of the plain mean, 1.8 % here. Taking the bias away leaves the noise of the very bad months, and the error rises to 3.2 %.
  Even with the smaller error, the assumed 4.3 % would be found 44 % of the time.
- **What this does not say:** that insurance is fairly priced. Eleven years are too few to know.

## 27. Classical effects before 1972: files, sources, costs and power

The rules are in PROTOCOL §24 and the code in `src.centuries`. **No mean gain, nor its sign, was computed or printed here.** Only counts, noise, correlations, costs and power were. The copy, the figures and the power are of 27 December 2026.

### Files

One copy in `data/centuries/`, never overwritten and pinned by its SHA-256. Both files reach recent years, and `load()` and `load_other()` drop everything from January 1972 on.

| File | Months | Terms |
|---|---|---|
| [Global Factor Premiums](https://datarepository.eur.nl/articles/dataset/Global_Factor_Premiums_dataset_with_raw_data_series/14237024), Baltussen, Swinkels and van Vliet (2021), *Journal of Financial Economics* 142(3) | 1800-01 to 2016-12 | CC BY 4.0. The authors ask to be cited, and for their consent before any commercial use. Funded by Erasmus University and Robeco |
| [Century of Factor Premia](https://www.aqr.com/Insights/Datasets/Century-of-Factor-Premia-Monthly), Ilmanen, Israel, Lee, Moskowitz and Thapar (2021) | 1926-07 to 2026-02 | Copyright AQR, with no licence found: used only to compare, and not redistributed |

Both sources belong to managers that sell funds built on these effects. What is served is finished portfolios by signal and class. The prices of each market are in neither file.

### Three doubts, and what was found

The answers come from the final study, which differs from its draft of January 2019 in data and in some figures.

- **Bonds before 1950 cannot be trusted, and leave.**

| Correlation of the two sources | 1927-1949 | By ranks | 1950-1971 | By ranks |
|---|---|---|---|---|
| Momentum | 0.04 | 0.11 | 0.50 | 0.54 |
| Value | 0.05 | 0.15 | 0.24 | 0.23 |
| Carry | 0.05 | 0.15 | 0.47 | 0.50 |

  Two months stand out in the main source, September 1912 and January 1946, up to 35 and 30 typical deviations wide. Their cause was not looked for. AQR starts after the first, and the second is not among its widest months. They are not the whole reason, because ranks barely improve. What is known:
  its authors warn that a missing old yield may be filled with an earlier one; AQR takes the nearest maturity to ten years in 1920-1960 and single bonds before; it covers 26 countries against 16; and it does not size markets by volatility. **Which of the two is wrong is not known.**
- **Old prices are often averages,** of the highest and lowest of the month. The gains of trend in stock indices remember the month before since 1920 (correlation of 0.27, and 0.05 until 1919), which is what averages produce (0.25), although slow markets do too. On a made-up price without any effect:

| Sharpe ratio | Closes | Averages |
|---|---|---|
| Trend | 0.01 | **0.19** |
| Trend that skips the last month, as in the study | 0.02 | 0.03 |
| Buying what fell in five years | -0.01 | -0.09 |

  The skipped month removes the problem from trend and momentum. In carry, whose signal has no skipped month, the size of the effect was not measured.
- **No spot price is in the gains of commodities.** The final study uses only futures, from the reports of the Chicago Board of Trade since 1877. The draft used spot prices since 1800. Spot prices enter only in the signal of value. AQR uses the same reports, so both sources share those prices.

### Do the two sources agree?

The rule asks for 0.3 in the three windows.

| | 1927-1971 | 1927-1949 | 1950-1971 | Reliable |
|---|---|---|---|---|
| Momentum, stock indices | 0.56 | 0.56 | 0.68 | Yes |
| Value, stock indices | 0.14 | 0.14 | 0.16 | No |
| Carry, stock indices | 0.33 | **0.302** | 0.43 | Yes, just |
| Momentum, commodities | 0.58 | 0.60 | 0.60 | Yes |
| Value, commodities | 0.39 | 0.44 | 0.38 | Yes |
| Carry, commodities | 0.42 | 0.37 | 0.49 | Yes |
| Momentum, `all` | 0.60 | 0.61 | 0.62 | Yes |
| Value, `all` | 0.33 | 0.39 | 0.295 | No, just |
| Carry, `all` | 0.39 | 0.33 | 0.46 | Yes |
| Trend, calendar month, and currencies | | | | Not confirmed: AQR has no such portfolio |

**Nothing before 1926 has a second source.** That is 126 of the 172 years in stock indices.

**Trend against holding the market.** A constant position explains at most the correlation of trend with its market times the ratio of the market, for which 0.4 is assumed. In 1927-1971 that is 0.07 of a Sharpe ratio in stock indices (0.15 in 1950-1971) and 0.05 in commodities (0.10 in 1927-1949), against
0.41 and 0.59 assumed for the effect. So the average position is a small part there. The market of AQR has other countries and weights, and before 1927 nothing can be said.

### Costs and power

`uv run python -m src.centuries costs` and `power`. Two-sided at 0.05 / 25. Costs in % of the capital a year at 10 % of volatility, with the prices of today; the rest in basis points a month.

| Cell | From | Cost, % a year | Assumed Sharpe | Assumed | Error | Smallest seen 80 % of the time | Power | Since 1875 | With half of the published effect |
|---|---|---|---|---|---|---|---|---|---|
| **Trend, stock indices** | 1800 | 0.9 | 0.41 | 37.1 | 8.4 | 33.0 | **91 %** | 54 % | 59 % |
| **Momentum, stock indices** | 1800 | 1.5 | 0.41 | 33.9 | 6.6 | 25.9 | **98 %** | 77 % | 78 % |
| Value, stock indices | 1800 | 1.0 | 0.13 | 10.7 | 7.3 | 28.8 | 5 % | 2 % | 2 % |
| **Carry, stock indices** | 1800 | 2.8 | 0.58 | 48.7 | 7.3 | 28.8 | **100 %** | 93 % | 97 % |
| Calendar month, stock indices | 1800 | 3.3 | 0.21 | 17.9 | 6.4 | 25.3 | 38 % | 14 % | 16 % |
| **Trend, commodities** | 1878 | 2.4 | 0.59 | 46.7 | 10.5 | 41.3 | **91 %** | 91 % | 60 % |
| **Momentum, commodities** | 1878 | 3.7 | 0.41 | 34.2 | 8.1 | 31.9 | **87 %** | 87 % | 53 % |
| Value, commodities | 1878 | 3.1 | 0.11 | 8.9 | 9.7 | 38.2 | 1 % | 1 % | 1 % |
| Carry, commodities | 1878 | 4.1 | 0.29 | 23.9 | 8.7 | 34.1 | 37 % | 37 % | 15 % |
| Calendar month, commodities | 1879 | 6.1 | 0.20 | 16.4 | 8.1 | 31.8 | 14 % | 14 % | 6 % |
| Trend, currencies until 1939 | 1800 | | 0.29 | 31.0 | 9.6 | 37.9 | 55 % | 12 % | 25 % |
| Momentum, currencies until 1939 | 1800 | | 0.15 | 15.3 | 7.9 | 31.1 | 12 % | 2 % | 5 % |
| Value, currencies until 1939 | 1871 | | 0.21 | 22.4 | 13.1 | 51.6 | 8 % | 7 % | 4 % |
| Carry, currencies until 1939 | 1800 | | 0.35 | 34.2 | 9.1 | 35.8 | 75 % | 20 % | 39 % |
| **Trend, `all`** | 1878 | 2.4 | 0.69 | 58.8 | 11.6 | 45.6 | **98 %** | 98 % | 76 % |
| **Momentum, `all`** | 1878 | 3.7 | 0.52 | 44.7 | 8.9 | 35.1 | **97 %** | 97 % | 75 % |
| Value, `all` | 1878 | 2.9 | 0.16 | 14.3 | 10.3 | 40.6 | 4 % | 4 % | 2 % |
| **Carry, `all`** | 1878 | 4.9 | 0.62 | 52.4 | 9.3 | 36.5 | **99 %** | 99 % | 87 % |
| Calendar month, `all` | 1879 | 6.6 | 0.25 | 21.5 | 8.2 | 32.3 | 32 % | 32 % | 13 % |

**Eight cells can be registered:** trend, momentum and carry in stock indices, trend and momentum in commodities, and trend, momentum and carry in both together. The other 17 are `cannot be known`: five in bonds for bad data, eleven for lack of power, and the calendar month in currencies, which has no published figure. Costs of currencies were not computed, since no cell of them has power.

- **`all` is not independent evidence.** It is the sum of the cells of stock indices and commodities since 1878.
- **All eight could pay the costs of today** if the assumed effect is there. Carry in `all` is the closest: 4.9 % a year against 6.3 %.
- **Costs are an upper guess within the made-up markets,** not a measure: the holdings of the study are not in the file. The cost of the energy futures is used for every commodity.
- **Stock indices need the oldest years.** With two or three markets until the middle of the 19th century, momentum there is little more than one country against another.
- **Memory longer than a year** would lower some figures. With blocks of ten years instead of one, trend in stock indices has 75 % and carry in `all` 69 %, and the other six 90 % or more. The rule fixed blocks of one year before this was seen, and it stays. The result of those two cells will need that caution.
- **Validation passed and the map was run once** on 27 December 2026, after everything above was published ([RESULTS.md](RESULTS.md), H29).

## 28. Following the trend of each stock sector: files, costs and power

The rules are in PROTOCOL §26 and the code in `src.sectors`. **No gain of the rule was computed or printed, nor its sign.** Noise comes from positions moved at random in time; what is traded and held needs no gain. **No cell has the power required, so nothing is registered.**

### Files

A copy of 27 December 2026 in `data/sectors/`, never overwritten and pinned by its SHA-256: 49 and 12 sectors of the French library, daily and weighted by market value, and the daily short rate. The licence does not allow redistribution. `load()` stops in December 1999. For 2000-2023 the code only gives out positions displaced by 252 sessions
or more, and nothing from 2024 on.

- Sessions from 1 July 1926, with none repeated. The longest gap is 12 days, the bank holiday of March 1933. Saturdays count until 1952.
- The 12 sectors are complete. Of the 49, nine start later: personal services in 1927, paper in 1929, rubber in 1930, soda, metal products, guns and gold in 1963, software in 1965 and health services in 1969.
- After its start, rubber lacks 310 sessions, paper 34, personal services 16 and five others one or two. A sector without a return is sold, and waits 60 sessions to come back.
- Returns of exactly zero are 1 to 2 % of the total before 1963 and 1 % later. Stale prices inside a sector cannot be seen here.

### Is it the rule of the study?

By its counts, yes. The study gives 6.6 trades a year per sector that last 52.3 days, which means about two thirds of the time inside if each entry and each exit count as a trade, and 77 % of the money invested without debt. Here, with 12 sectors in 1927-1999: 6.5 entries and exits, 67 % and 78 %; with 49, 65 % and 81 %. Its gains were not compared, because that would be the result.

### A correction: the published advantage is smaller than the rules say

PROTOCOL §26 takes the published Sharpe ratios as returns over the short rate, and gets 3.4 % a year over the same average exposure. **They are not.** Dividing the whole published return by its volatility reproduces the published figures to the last digit or almost:

| | Published return and volatility, % a year | Published ratio | Whole return over volatility | Over the short rate |
|---|---|---|---|---|
| Market | 9.7 and 17.1 | 0.63 | 0.63 | 0.45 |
| Equal parts of all the sectors | 11.1 and 17.0 | 0.70 | 0.70 | 0.52 |
| The rule, no debt | 12.9 and 9.2 | 1.37 | 1.36 | 1.03 |
| The rule, up to 200 % | 18.2 and 12.6 | 1.39 | 1.39 | 1.14 |

The short rate was 3.1 % a year. The 23 % of the money that the rule keeps out of the market earns it, and that is not an advantage. **The difference is then 2.7 % a year, and two thirds of it 1.8 %, not 2.3 %.** The rules are not changed: both figures are in the table, and with neither does a cell enter.

### Costs and power

`uv run python -m src.sectors power`. In % a year, two-sided at 0.05 / 4.

| Cell | Traded, times a year | Cost today | Volatility of the gain | Assumed | Error | Smallest seen 80 % of the time | **Power** | With the correction | With a Sharpe ratio of 0.5 |
|---|---|---|---|---|---|---|---|---|---|
| `49`, 1927-1999 | 19.8 | 2.6 | 5.8 | 2.3 | 0.81 | 2.7 | **63 %** | 40 % | 85 % |
| `12`, 1927-1999 | 19.6 | 2.5 | 6.0 | 2.3 | 0.79 | 2.6 | **65 %** | 42 % | 90 % |
| `49 late`, 1963-1999 | 19.2 | 2.5 | 4.4 | 2.2 | 0.96 | 3.2 | **41 %** | 28 % | 41 % |
| `12 late`, 1963-1999 | 19.1 | 2.5 | 4.4 | 2.2 | 0.88 | 2.9 | **49 %** | 33 % | 49 % |

- **The rule asks for 80 % with the smaller of two effects, and the published one is the smaller.** To enter, `12` would need 77 % of the published advantage to be real, instead of two thirds, or 97 % with the correction. The rule is not moved.
- **The map could see a large effect.** A Sharpe ratio of 0.5 over the reference, 3 % a year, would be found 85 to 90 % of the time. That is more than all of what the study found, once the short rate is taken away.
- **With the assumed effect, every answer of the map would come out 37 to 38 % of the time** in the two long cells. The usual obstacle after existence is the cost: 2.5 % a year, above the 2.3 % assumed.
- **Why so much is traded:** entries and exits are 46 % of it. The rest is resizing, because a volatility of 14 days moves by more than 10 % very often.
- **The reference is fair over the whole period.** On made-up markets with nothing to gain, the rule comes out 0.05 % a year below it (error 0.04) with 49 sectors and 0.02 % (0.04) with 12. **With the average of each year it would come out 2.7 % below,** more than the whole effect. That one must not be used.
- **An error of the code, corrected before this table.** The first run did not take the average position out of the daily series, which more than doubled the error by months and gave 6 to 10 % of power. The rules already said to take it out.

### What it would cost a small account

`uv run python -m src.sectors costs`: 12 sectors in 2000-2023, 15.4 times traded a year in 928 orders. Half the spread, and 5 bp of commission with a minimum of 1.25 euros per order (sources in PROTOCOL §26).

| Account, euros | Median order | Cost, % a year |
|---|---|---|
| 5,000 | 38 | 24.4 |
| 10,000 | 76 | 12.8 |
| 25,000 | 191 | 5.9 |
| 50,000 | 382 | 3.7 |
| 100,000 | 764 | 2.7 |
| 250,000 | 1,910 | 2.2 |

- Another study gives a [wider spread](https://www.dimensional.com/be-en/insights/overview-of-the-european-etf-market): 25.6 bp on average for all sector funds in Europe, from January 2024 to June 2025. With it the cost would rise by about 0.7 %.
- The funds charge from 0.09 to 0.15 % a year on what is held, about 0.1 % here. Those fees come from search extracts. The reference pays them too.

### The strategy that would have followed

`uv run python -m src.sectors strategy`: `12` in 2000-2023, 1,000 displaced books with a planted gain, as trial 10. Error of the mean 1.2 % a year, cost 2.0 %.

| Planted gain, % a year | Sharpe ratio after costs | Deflated ratio above 0.95 | Two thirds of the years | Every criterion but the drawdown |
|---|---|---|---|---|
| **1.3, the one that decides** | -0.11 | 0 % | 2 % | **0 %** |
| 2.3, that of the map | 0.05 | 0 % | 8 % | 0 % |
| 3.2, a ratio of 0.5 before costs | 0.19 | 1 % | 29 % | 1 % |
| 6.5, a ratio of 1 before costs | 0.69 | 49 % | 97 % | 49 % |

**The effect that decides does not even pay its costs.** The criterion of drawdown is never met in this exercise, and says nothing about the rule: a displaced position meets 2008 with any size, and what the rule does is to leave. Without it the answer is the same.

### What prepared code is left

`sectors.validate()` runs the validation of PROTOCOL §26. It is tested on made-up markets and was never run on these files. If there were a reason to come back, such as another country with daily sectors over many years, it would need new rules and data.

## 29. Two classes of shares of the same company: pairs, costs and power

The rules are in PROTOCOL §27 and the code in `src.classes`. **No gain of the cheap class was computed or printed, nor its sign.** Measured on 27 December 2026, with prices until the end of 2016. **One cell of two has the power required: 5 sessions.**

### Sources

All from the SEC, free and without an account.

| Data | Source |
|---|---|
| Prices | Fails to deliver (§22): the close of the session before, only on days with a fail. A pair needs both |
| Rights of each class | Annual reports, charters and registrations of each company |
| Spreads and volume | [Spreads by individual security](https://www.sec.gov/data-research/sec-markets-data/spreads-depth-individual-security): every share and day of 2013, and no other year. **It is the first quoted spread of US stocks in this project,** and it can check the estimates of §22 |

`src.stocks` keeps one class of each company, so `src.classes` reads the files again.

### The list

36 pairs are in. Every one was accepted because its documents say that both classes receive the same, before looking at how its separation moved later. Three needed a closer reading:

- **Molson Coors** looked like a case of different dividends. Its articles have required equal ones since 2001.
- **Wiley:** no text on the liquidation was read. Both dividends are the same in all the years of its reports, and one share of class B converts into one of class A.
- **Tronox** has 103 sessions and was missed in the first list. It was added later, and gives no case.

**One class converts into the other,** share for share, in what was read of Wiley, CBS, Molson Coors, Seneca Foods and Blackhawk (B when it is sold); in Berkshire, one A into 1,500 B. In McCormick, Molex, Under Armour and Alphabet, only after certain events. In Discovery, Liberty Broadband, Liberty Media and class D of Radio One, no. In the rest it was not checked one by one.

| Out | Reason |
|---|---|
| Bel Fuse | Class B is paid at least 5 % more |
| Constellation Brands, Donegal, Urstadt Biddle | Class A is paid at least 10 % more |
| K-V Pharmaceutical, QAD | Class A is paid 20 % more |
| Greif | 1.5 cents to class B for each cent to class A |
| National Research | Class A receives a sixth of the dividend of class B |
| Crawford, Moog, Bio-Rad | Class A can be paid more than class B |
| Astronics | Common stock can be paid more than class B |
| Advanta, Benihana, Forest City, Haverty, Kelly, Playboy, Watsco, First Citizens, Meredith, TriMetals | Fewer than 100 sessions with both prices |
| LiLAC, and class B of Discovery and of Liberty Global | Second pair of a company that is already in |
| QVC and Ventures of Liberty Interactive, Liberty Capital and Starz | They follow different parts of the company |
| Vale, Petrobras, AmBev, America Movil, Telmex, Brasil Telecom, Shell and others | Depositary receipts, several of them preferred shares |
| Arlington Asset and similar | The second security is a note |

The candidates came from all the pairs of securities with the same first six characters of the CUSIP, whose symbol appears in the forms of insiders. A company without those forms would be missing.

### Prices that move without a trade

The rules ask for a session in which both prices changed. **That is not enough.** Of the 59 sessions of 2013 in which one of the two classes had no valid trade, 40 passed. The price in the file moved anyway, for a reason that was not found. So eleven companies with a class that went without trades on more than 10 % of the days are left out of the cases:
Baldwin & Lyons, Farmer Mac, Gray Television, Hubbell, Liberty Interactive, McCormick, Molson Coors, Radio One, Reading, Seneca Foods and Wiley. In five of them it is over 50 % of the days.

Eight companies with cases have no file of 2013, because their two classes were not listed together that year. For them there is only the fresh session. In IDT, 27 cases, it could matter. The other seven are larger.

### Cases

| | 5 sessions | 20 sessions |
|---|---|---|
| Cases | 439 | 208 |
| Companies | 20 | 20 |
| 2009 / 2010 / 2011 / 2012 | 6 / 92 / 78 / 19 | 2 / 40 / 34 / 11 |
| 2013 / 2014 / 2015 / 2016 | 16 / 41 / 94 / 93 | 10 / 18 / 48 / 45 |
| Median separation | 290 bp | 270 bp |
| Closed at an earlier price, for lack of one | 20 | 22 |
| With no later price, counted as zero | 5 | 1 |
| Cases if the entry is one fresh session later | 354 | 192 |

Viacom (54), HEICO (48), Discovery (47), 21st Century Fox (44), SunPower (35) and Liberty Global (33) have 59 % of the cases of 5 sessions. The other five pairs in use have no case: Berkshire never separates by 2 %, Blockbuster and Tronox are too cheap or too few, and CBS and Tecumseh hardly ever have 60 sessions in a year.

### Costs

Changing the dear class for the cheap one: half the spread of each, plus half a cent a share for each order.

| | Cases of 5 sessions | Cost with the quoted spread | Cost with the larger estimate |
|---|---|---|---|
| Twelve companies with a quote | 327 | **18 bp** | 26 bp |
| Eight without it | 112 | | 102 bp |
| All, by the rules | 439 | **39 bp**, median 13 | 46 bp |

- **From 7 to 8 bp** in Comcast, Liberty Global, Discovery and Fox; 11 in Viacom; 37 in HEICO; 59 in Rush.
- **The 102 bp are doubtful.** They come from the reversal of the price from one day to the next, which gives 125 bp for class C of Under Armour and 140 for Zillow. Shares like those were quoted at 3 to 7 bp. That estimate also counts reversals that are not a spread, and it gives zero for many shares.
- **The round prices fall short:** 3 to 7 bp where the quote is 15 to 50 (HEICO, Brown-Forman, the small classes of Viacom and Lennar), and they agree with it in the large shares. This also bears on §22: there the cost by round prices is probably too low and the one by reversal is not reliable.
- **Whoever starts with neither class pays twice that:** a purchase and a sale.
- **With little money** a minimum of one dollar an order adds 20 bp to a change of 1,000 dollars, 4 to one of 5,000 and 1 to one of 20,000.

**Money that fits,** as 1 % of what the class that trades less moved in a median day of 2013:

| Dollars | Companies |
|---|---|
| Under 5,000 | Rush, CBS, Brown-Forman |
| 5,000 to 25,000 | Central Garden, Viacom, Lennar, HEICO, Molex |
| 100,000 to 700,000 | Discovery, News Corp, Liberty Global, 21st Century Fox, Comcast, Berkshire |

### Power

`uv run python -m src.classes power`. Two-sided at 0.05 / 2, in bp. The error is the largest of the three.

| Cell | By months | By companies | Displaced | Cost | Assumed, twice the cost | Smallest seen 80 % of the time | **Power** |
|---|---|---|---|---|---|---|---|
| **5 sessions** | 10.9 | 9.3 | 8.5 | 39 | 78 | 34 | **100 %** |
| 20 sessions | 28.2 | 20.6 | 19.7 | 36 | 73 | 87 | **63 %** |

**The 100 % says less than it seems,** because the assumed effect grows with a doubtful cost:

| 5 sessions, if the cost were | Assumed | Power |
|---|---|---|
| The one of the rules | 78 bp | 100 % |
| Only the companies with a quote, and only their cases | 35 bp | 77 % |
| The median of the cases | 25 bp | 54 % |
| By round prices | 23 bp | 43 % |

- **How to read the result:** the map sees 34 bp or more, a ninth of the median separation. "Nothing seen" will mean less than about that, and not that the effect is zero. An effect of 20 to 30 bp would pay in the large companies and could be missed.
- **Before the correction** of the rules, with the shares that barely trade, there were 536 and 266 cases, a cost of 62 and 63 bp, and a power of 100 and 97 %. The cell of 20 sessions entered only because of them.
- **Published figure:** the text of Schultz and Shive could not be read. A secondary page speaks of 82 % of trades with a profit, which is not a size.

### Validation, ready and not run

`uv run python -m src.classes random` makes 1,000 maps with invented prices on the same pairs and days, in which nothing can be gained and one class does not trade on 30 % of the sessions. It takes about a minute, and is logged. The tests check on 40 smaller maps that it gives no discoveries, and that it finds an effect when the relation does return.

**It passed, and the map was run once** on 27 December 2026 ([RESULTS.md](RESULTS.md), H30). Two faults of these files appeared then:

- **A split can show in one class sessions before the other.** Discovery, August 2014: two sessions. The rule took it for a gain of 25 %. Any later use of two prices of one company has to leave out the sessions around a split.
- **There is no file on Columbus Day and Veterans Day,** when the market opens. 16 sessions of 2009-2016 are missing from the calendar of `src.classes`. The dates of the prices are right.

## 30. Choosing countries every month: files, dates, costs and power

The rules are in [PROTOCOL.md](PROTOCOL.md) §28, written before these figures. No gain of the rule, nor its sign, was read to make this section. Code: `src/nations.py`.

### Files

[International countries](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) of the French library, copy of 27 December 2026 in `data/nations/`, which is neither published nor edited. One text file for each country. What is read of each: the monthly return of its whole market with dividends, in dollars and in local currency, and its yearly book value over price.

- **Twenty countries,** without gaps or missing values. Fourteen start in January 1975; Canada in 1977, Austria in 1987, Finland and New Zealand in 1988, Denmark in 1989 and Ireland in 1991. All of them reach December 2020, where the code stops.
- **Countries with both signals:** 15 to 20 in 1978-2011, and all 20 in each month of August 2011 to December 2020.
- **The number of companies jumps in the first years,** most of all in 2008, when the coverage grows from about 90 to 980 in Germany and from 200 to 1,900 in the United Kingdom. The decisive months come later.
- The United States is not in the file, nor is Portugal.

**The files repeat their titles.** Each holds eight tables of returns, and `Value-Weight Dollar` heads four of them. A reader that does not stop at the end of a table takes the figures in local currency for dollars. The first draft did, and its power (93 %) is replaced by the one below. A test covers it.

### The date of each ratio

The [description of the library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/int_country_port_formed.html) says that the portfolios are formed at the end of December and followed for the next twelve months, but not which year labels the ratio. The files answer it. When a market rises, book value over price falls, so the change of the ratio must go against the market of the year that ends in its price.
In 830 changes of one year, the correlation is **-0.93 with the market of the year before the label** and 0.02 with that of the label. The row of 2009 therefore holds the prices of December 2008. It is used from July 2009, six months later.

### Costs

Quoted spread for orders of 25,000 euros, in June 2026, on [Borsa Italiana](https://www.borsaitaliana.it/etf/statistiche/statistichedettaglio/statistichedettagliogiugno2026.pdf), and yearly fee by [justETF](https://www.justetf.com/en/how-to/invest-in-austria.html) in November 2026:

| Country | Spread, bp | Fee, % | Country | Spread, bp | Fee, % |
|---|---|---|---|---|---|
| Australia | 8.5 | 0.50 | Austria | 20, assumed | 0.25 |
| Canada | 9.0 | 0.33 | Belgium | 20, assumed | 0.50 |
| France | 8.7 | 0.25 | Finland | 20, assumed | 0.18 |
| Germany | 4.3 | 0.09 | Netherlands | 20, assumed | 0.30 |
| Italy | 4.8 | 0.35 | Singapore | 20, assumed | 0.50 |
| Japan | 9.3 | 0.12 | Spain | 20, assumed | 0.30 |
| Switzerland | 4.3 | 0.30 | Hong Kong, Sweden | 20, assumed | 0.50, assumed |
| United Kingdom | 7.1 | 0.07 | Denmark, Norway | 20, assumed | 0.50, assumed |

- **Ireland and New Zealand: no European fund was found.** They stay in the map with 20 bp and 0.50 %, and the book without them is described.
- Hong Kong and Sweden have a fund whose current fee was not checked. For Denmark and Norway neither the fund nor its fee was checked.
- Some funds follow only the largest companies of their country, not its whole market. That difference is not measured.

| Book, Aug 2011 - Dec 2020 | Replaced each month | Bought plus sold in a year | Trading, % a year | Fees over the reference | Cost, % a year |
|---|---|---|---|---|---|
| Past gain | 20 % | 5.1 times the money | 0.63 | 0.01 | 0.63 |
| Book value | 1 % | 0.5 | 0.07 | -0.01 | 0.07 |
| **Half and half** | 11 % | 2.8 | 0.35 | 0.00 | **0.35** |

### Power

Points a year over the same amount in every country, 113 months, 0.05 two-sided:

| Book | Error, months | Error, exchanged countries | Assumed | Power | If half of the published is left | If 42 % is left | Seen 80 % of the time |
|---|---|---|---|---|---|---|---|
| Past gain | 1.37 | 0.91 | 3.07 | 61 % | 39 % | 29 % | 3.8 |
| Book value | 1.22 | 0.95 | 1.87 | 33 % | 21 % | 16 % | 3.4 |
| **Half and half** | 0.81 | 0.63 | 2.47 | **86 %** | 63 % | 49 % | **2.3** |

- **Only half and half is registered.** The other two are described without a verdict, as the rules said beforehand.
- **An effect cut in half would be missed more than one time in three.** "Nothing seen" would leave room for that.
- The bootstrap by months has the larger error, so it decides: the real book concentrates its risk more than one with its countries exchanged.

## 31. Chart signals on daily closes of stock sectors: counts, controls and power

The rules are in [PROTOCOL.md](PROTOCOL.md) §29, written before these figures. No gain of a signal, nor its sign, was read to make this section: noise comes from gains less their mean, which is never printed, and from displaced signals. Code: `src/charts.py`. The files are those of §28, until December 1999.

### Signals

| Cell | Signals | Since 1963 | Sectors with 20 or more | Most on one day | Years without any |
|---|---|---|---|---|---|
| `high 252` | 2,601 | 1,450 | 49 | 8 | 1 |
| `low 252` | 1,478 | 706 | 44 | 21 | 4 |
| `high 60` | 8,363 | 4,362 | 49 | 14 | 0 |
| `low 60` | 6,530 | 3,343 | 49 | 22 | 0 |
| `average up` | 5,393 | 2,838 | 49 | 14 | 0 |
| `average down` | 5,329 | 2,806 | 49 | 17 | 0 |
| `double` | 1,788 (983 bottoms and 802 tops with 20 sessions after them) | 896 | 44 | 7 | 0 |
| `head_shoulders` | 868 (438 and 428) | 451 | 18 | 3 | 0 |

- **Head and shoulders are few by sector.** Only 18 sectors have 20, so the rule on sectors rests on those.
- **Two sectors were hardly a sector.** In 1929-1935, paper and business services jump by more than 35 % in a day some forty times. Paper rises 150 % on 11 August 1932, and medical equipment 112 % on 27 March 1931 after falling 54 % the day before. That is the price of one or two very cheap shares. They count, as the rules say, and also move the mean of the others:
  a rise of 150 % in one of 40 sectors is almost 4 % against all the rest. The result without paper and business services will be described.

### Are the cases compared alike?

Mean gain over the other sectors before the signal, in the direction of the signal, and what is left of it against the five cases most alike, in %:

| Cell | 20 sessions | Left | 60 sessions | Left | 252 sessions | Left |
|---|---|---|---|---|---|---|
| `high 252` | 3.05 | 0.32 | 3.42 | 0.50 | 2.96 | **1.33** |
| `low 252` | 3.08 | 0.22 | 4.56 | 0.23 | 9.40 | 0.66 |
| `high 60` | 1.93 | 0.25 | 1.36 | 0.30 | 1.36 | 0.31 |
| `low 60` | 2.42 | 0.17 | 3.28 | 0.20 | 3.94 | -0.02 |
| `average up` | 0.57 | 0.10 | -0.57 | -0.02 | -3.55 | -0.22 |
| `average down` | 1.14 | 0.05 | 1.94 | 0.06 | 3.59 | 0.07 |
| `double` | 1.86 | 0.08 | 1.35 | 0.00 | 1.81 | 0.01 |
| `head_shoulders` | 1.48 | 0.06 | 0.46 | -0.07 | -0.81 | -0.17 |

Yes, with one caution: in `high 252` almost half of the gain of the year is left. The first version of this comparison, with sectors of the same day, left 2.2, 3.5 and 7.8 in that cell, and was changed before measuring any noise. In `near`, the chosen third had gained 7.6 points more in the year than all the sectors, and -0.35 once past gains are taken out.

### Power

Basis points for each signal, two-sided at 0.05 / 17. Assumed: 52 bp, twice the cost, and 20 bp a month in `near`:

| Cell | Sessions | Error, blocks | Error, displaced | Seen 80 % of the time | Power | For just the cost, 26 bp | Every answer but momentum | Error over cases alike |
|---|---|---|---|---|---|---|---|---|
| **`high 252`** | 5 | 4.7 | 5.2 | 20 | **100 %** | 98 % | 100 % | 6.2 |
| **`high 252`** | 20 | 11.8 | 9.7 | 45 | **92 %** | 22 % | 94 % | 15.0 |
| **`low 252`** | 5 | 9.6 | 6.7 | 37 | **99 %** | 39 % | 99 % | 12.0 |
| `low 252` | 20 | 14.5 | 13.0 | 55 | 73 % | 12 % | 64 % | 17.3 |
| **`high 60`** | 5 | 2.8 | 2.8 | 11 | **100 %** | 100 % | 100 % | 3.1 |
| **`high 60`** | 20 | 5.9 | 4.9 | 22 | **100 %** | 92 % | 100 % | 7.2 |
| **`low 60`** | 5 | 3.8 | 3.1 | 15 | **100 %** | 100 % | 100 % | 4.2 |
| **`low 60`** | 20 | 6.5 | 5.4 | 25 | **100 %** | 85 % | 100 % | 8.0 |
| **`average up`** | 5 | 5.6 | 3.4 | 21 | **100 %** | 95 % | 100 % | 5.5 |
| **`average up`** | 20 | 7.9 | 6.1 | 30 | **100 %** | 62 % | 100 % | 8.9 |
| **`average down`** | 5 | 3.2 | 3.4 | 13 | **100 %** | 100 % | 100 % | 3.7 |
| **`average down`** | 20 | 6.8 | 6.2 | 26 | **100 %** | 80 % | 99 % | 7.8 |
| **`double`** | 5 | 5.9 | 6.4 | 24 | **100 %** | 86 % | 99 % | 6.9 |
| **`double`** | 20 | 11.8 | 12.2 | 46 | **90 %** | 20 % | 77 % | 13.1 |
| **`head_shoulders`** | 5 | 7.8 | 9.1 | 35 | **100 %** | 45 % | 95 % | 8.3 |
| `head_shoulders` | 20 | 17.1 | 17.2 | 66 | 51 % | 7 % | 29 % | 18.8 |
| `near`, by month | | 8.9 | 5.0, exchanged | 34 | 24 % | | | 6.4 |

- **Fourteen cells can be registered,** those in bold. The other three are `cannot be known`.
- **The only cell with a published figure is out.** Its sectors move together, so its book is noisier than a third drawn at random, which was the first estimate. It would need 34 bp a month, more than the 30 that the study gives to that side. Its book trades 18 % of the money a month, 2.4 bp.
- **The assumed effect is generous and comes from no study.** It is what a signal should earn to be worth trading. If one earned just what it costs, nine of the fourteen would still see it 80 % of the time or more, and `high 252` and `double` at 20 sessions one time in five. In those, "nothing seen" will leave room for effects of up to about 45 bp.
- **Every answer but momentum:** share of 200 displaced sets of signals with 52 bp planted that are a discovery, stable, hold one day later and since 1963, and pay. The demands on years, sectors and dates cost little power. The answer on momentum is left out, and in the fourteen cells its own power is 93 % or more, at 0.05.

### Validation

Run once on 27 December 2026, and passed (`H32.random` in the registry). `charts.validate` draws 2,000 markets in which each session keeps or changes side, in logarithms, and repeats detectors and test. It takes about 35 minutes with four workers. In logarithms because the mirror image of a rise of 112 % is a price below zero: the first draft had that mistake, and a warning showed it before any run.

A test that changes the prices after a date and asks for the same signals before it found another mistake: the first session took the last price of the file as the day before. It moved signals only around the 252nd session. The figures above are later than both corrections.

## 32. A model that only sees the drawing of the price: what it can learn, costs and power

The rules are in [PROTOCOL.md](PROTOCOL.md) §30. No gain of the real model, nor its sign, was read to make this section. Code: `src/drawing.py`. The files are those of §28, until December 1999: 824 periods of 20 sessions from January 1937.

### What it is able to learn

A model that finds nothing says something only if it would have found what there was. So four shapes were planted: the real windows, the futures of other years (as in the validation below), and on top of them a gain for the sectors whose window has that shape. 60 maps each. Basis points per period over all the sectors:

| Shape | Earned by who knows the shape | Model, 49 sectors | Found | Model, 12 sectors | Found |
|---|---|---|---|---|---|
| Place of the last close within its range | 17 | 14.0 | 87 % | 13.0 | 67 % |
| | 35 | 31.2 | 100 % | 29.7 | 100 % |
| | 70 | 63.2 | 100 % | 60.3 | 100 % |
| Turn at the middle of the window, up or down | 17 | 10.1 | 57 % | 9.8 | 40 % |
| | 35 | 27.7 | 100 % | 27.5 | 100 % |
| | 70 | 60.4 | 100 % | 60.3 | 100 % |
| Double bottom | 17 | 15.6 | 97 % | 13.2 | 73 % |
| | 35 | 33.3 | 100 % | 29.3 | 100 % |
| | 70 | 66.4 | 100 % | 60.2 | 100 % |
| Inverted head and shoulders | 17 | 11.1 | 65 % | 6.9 | 12 % |
| | 35 | 24.0 | 95 % | 15.5 | 55 % |
| | 70 | 47.7 | 100 % | 33.2 | 75 % |

Found: p below 0.05 / 2 in the test of the map. The model's means have an error of 0.4 to 1.7 bp.

- **With 49 sectors it learns most of what there is.** A shape worth 35 bp, about two and a half times what the book costs, is found at least 95 % of the time.
- **With 12 it is weak for complicated figures:** a head and shoulders worth 35 bp is found one time in two, and one worth 70, three in four. "Nothing seen" there will not rule those out.
- **It is a favourable exam.** The planted shape says the same from 1926 to 1999. One that worked for only some decades, or that takes longer than 60 sessions to draw, would be harder to find or invisible.
- In the tests, on prices made day by day in which a sector low in its window rises later, the model also finds it, and finds nothing when there is nothing.

### Validation

Run once on 27 December 2026, and passed (`H33.random` in the registry). 2,000 maps in which the windows are real and each block of about a year receives the future of another one. The model learns again in each, which takes one minute.

| Book | p below 0.05 | Bootstraps alone | Mean gain, bp | Deviation between maps, bp |
|---|---|---|---|---|
| 49 sectors | 3.6 % | 5.1 % | -0.22 | 3.8 |
| 49, without momentum | 2.6 % | 3.6 % | -0.25 | 3.6 |
| 12 sectors | 4.6 % | 5.5 % | 0.04 | 4.6 |
| 12, without momentum | 4.2 % | 4.8 % | -0.19 | 4.4 |
| Limit | 5.8 % | 12 % | | |

Some discovery in 3.7 % of the maps (limit, 5.8 %). With 49 sectors the mean is about 0.2 bp below zero, more than its error of 0.09. It is one sixtieth of the cost and goes against finding a gain.

### Costs and power

With the turnover of the real model. Basis points per period, and the level is 0.05 / 2, or 0.05 for the books without momentum:

| Book | Bought and sold, share of the money | Cost | Error, periods | Error, displaced | Seen 80 % of the time | Power for just the cost |
|---|---|---|---|---|---|---|
| **49 sectors** | 106 % | 13.7 | 4.0 | 3.5 | 12.3 | **88 %** |
| 49, without momentum | 118 % | 15.2 | 3.2 | 3.1 | 8.9 | 100 % |
| **12 sectors** | 110 % | 14.3 | 4.5 | 4.5 | 14.0 | **82 %** |
| 12, without momentum | 126 % | 16.3 | 3.7 | 3.9 | 10.8 | 99 % |

- **Both cells can be registered.** It is less power than the first estimate, over 98 %, because the sectors that the model chooses look alike and move together more than sectors drawn at random, and because the book trades less, so the effect asked for is smaller.
- **That is the power for what the model earns, not for what the shape is worth.** For the model to earn its cost with 49 sectors, the planted shapes had to be worth between 15 and 21 bp. With 12, between 18 and 32.
- **It is the chance of a discovery, not of every answer.** An effect of just the cost would pass the fifth answer half of the time.
- **The penalty is seen.** The real model uses 10 in 56 of the 63 years with 49 sectors and 59 with 12, and 100 in the rest. That was printed to describe the model and was not compared with the shuffled maps, because it would hint at the result.

## 33. Maturities inside the government debt of each country: files, costs and power

The rules are in [PROTOCOL.md](PROTOCOL.md) §31, published before these figures. No gain of the rule, nor its sign, was read to make this section. Code: `src/curves.py`.

### Files

| Country | Source | From | Day | Quoted as | Terms |
|---|---|---|---|---|---|
| Germany | [Bundesbank](https://www.bundesbank.de/en/statistics/money-and-capital-markets/interest-rates-and-yields/term-structure-of-interest-rates), six parameters of its Svensson curve, by month (`BBSIS.M.I.ZST.B0` to `T2`) | 1972-09 | Last session of the month | Zero-coupon, annual, turned into continuous | Not found stated for these files; not redistributed |
| United Kingdom | Bank of England, copy of §11 | 1979-01 | Last session | Zero-coupon, continuous, every half year | §11 |
| Japan | Ministry of Finance, copy of §11 | 1974-09 | Last session | At par, semi-annual, every year; 10 years only from July 1986 | §11 |
| United States, only to check the copy | Federal Reserve, copy of §11 | 1971-08 | Last session | Zero-coupon, continuous, by its parameters | §11 |

The German copy is dated, in `data/curves/2026-12-27/`, and pinned by its SHA-256.

- **The German month is its last session.** Its ten-year yield equals that of the last day of the daily file in the 29 months until 1999 in which both exist, but for rounding. The first day of the month differs from it by up to 0.37 points.
- **Its parameters are better than its yields,** which are rounded to 1 bp: at 9 years that is up to 4.5 bp of price. The parameters return every published yield within the rounding.
- **The old German fits are poor.** In 36 of the 88 months of the 1970s a parameter sits at the limit of 30 that the fit allows, in 37 of the 1980s and in 12 of the 1990s. In those months the short end of the curve can take odd shapes.
- **Interpolating:** on the German curve, whose exact yield is known, the cubic of the other two countries errs by 0.7 bp of price at 2 and 3 years, 6 at worst, and by 0.2 at most from 5 years on.
- **Missing months.** Japan has no one-year yield, or lacks another short maturity, from May 1978 to July 1980, so it starts in August 1980. The deposits in pounds and yen skip March and April 1984, and take the rate of February. From its first usable month on, no country lacks one.

| | Usable from | Months of gains | Months of the book, after 12 to measure its risk |
|---|---|---|---|
| United Kingdom | 1979-12 | 240 | 228 |
| Germany | 1972-09 | 327 | 315 |
| Japan | 1980-08 | 232 | 220 |

**Corrections to the first draft:** Japan was read as zero-coupon; every position was financed at the one-year rate; the risk of each country used the whole sample; and the yields between maturities came from straight lines, which err by up to 19 bp of price. The draft gave 81 % of power to `carry` and 83 % to `half`.

### Noise and power

Three countries, September 1973 to November 1999, 315 months. Basis points a year for the sum of the three, each at 5 % of volatility:

| Book | Correlation of its two signals | Error, months | Error, years | Sharpe ratio assumed per country | Assumed gain | Power | If it were 0.30 | Seen 80 % of the time from |
|---|---|---|---|---|---|---|---|---|
| `carry` | | 168 | 180 | 0.45 | 537 | **77 %** | 40 % | 0.46 |
| **`half`** | 0.31 | 139 | 134 | 0.47 | 465 | **87 %** | 46 % | 0.43 |
| Momentum, described | | 166 | 166 | 0.31 | 390 | 54 % | | 0.41 |
| `carry`, a month late | | 164 | 158 | 0.45 | 534 | 84 % | | 0.43 |
| `half`, a month late | | 141 | 125 | 0.46 | 456 | 84 % | | 0.44 |

- **Only `half` can be registered.** `carry` stays at 77 %. With the error by months alone it would have 83 %, but the rule takes the larger of the two and does not change.
- **The books of different countries hardly move together:** correlations of 0.01 to 0.24 in `half` and 0.09 to 0.21 in `carry`.
- **Checked apart:** German carry from the rounded yields, with the best weights found by trying every corner, has the same weights in 96 % of the months, a correlation of 0.99 and a noise of 439 bp against 444.

### Costs

In units of the volatility of each book, so that they compare with the Sharpe ratio assumed:

| | Bought and sold a year, times the money of the book | Held | Until 1992 | Since 1993 | Whole period | At the prices of 2003 |
|---|---|---|---|---|---|---|
| United Kingdom, `half` | 25 | 3.8 | 0.58 | 0.18 | 0.44 | 0.11 |
| Germany, `half` | 22 | 4.7 | 0.52 | 0.23 | 0.44 | 0.11 |
| Japan, `half` | 40 | 5.0 | 0.84 | 0.45 | 0.69 | 0.26 |
| United Kingdom, `carry` | 21 | 4.7 | 0.54 | 0.14 | 0.39 | 0.10 |
| Germany, `carry` | 21 | 5.6 | 0.46 | 0.22 | 0.40 | 0.10 |
| Japan, `carry` | 50 | 8.0 | 0.90 | 0.42 | 0.72 | 0.26 |

- **The assumed effect would not pay the costs of its time.** For the three countries, `half` costs 497 bp a year against an assumed gain of 465. Even if the effect is as large as assumed, answer 5 would be met about 41 % of the time. The likeliest good result of the map is `effect that does not pay`.
- **At the prices of 2003 it would:** 146 bp. That matters for a later strategy and is described, but it does not change the answer.
- **They are high on purpose:** the same basis points for a two-year bond as for a ten-year one, and four changes of contract a year.

### Carry that a bad fit would invent

Real curves taken as true, a next move worth nothing on average, and an independent error in every whole maturity. Sharpe ratio that appears in each country, as a range of the three:

| Error, bp | Correlation with the month before | `carry` | `carry`, a month late | `half` | `half`, a month late |
|---|---|---|---|---|---|
| 1 | 0 | 0.03-0.04 | 0.00 | 0.02 | 0.00 |
| 3 | 0 | 0.25-0.26 | -0.01 | 0.14-0.17 | 0.00 to -0.01 |
| 3 | 0.5 | 0.16-0.18 | 0.07-0.08 | 0.07 | 0.02-0.03 |
| 3 | 0.9 | 0.08-0.10 | 0.08-0.09 | 0.05-0.06 | 0.05 |
| 5 | 0 | 0.50-0.56 | -0.01 | 0.29-0.38 | -0.01 |
| 5 | 0.5 | 0.36-0.40 | 0.15-0.18 | 0.14-0.17 | 0.06-0.07 |
| 5 | 0.9 | 0.21-0.25 | 0.18-0.22 | 0.12-0.15 | 0.11-0.13 |

- **An error of 5 bp gone in a month invents more than the 0.45 assumed for `carry`,** and 0.29 to 0.38 of the 0.47 assumed for `half`. The size of the real errors is not known here.
- **Deciding a month late removes the errors that last little,** and answer 3 asks for half of the gain, so it also rejects those with a correlation of 0.5. **It does not catch the lasting ones,** but they invent less: up to 0.15 in `half`.
- An error shared by neighbouring maturities would invent less than these independent ones.

### Validation

Run once on 27 December 2026, before the entry of H34, and passed (`H34.random` in the registry). In 2,000 maps with random signs by year, 5.4 % of the p-values of `carry` and 5.1 % of those of `half` are below 0.05, and 4.1 % of the maps have a discovery. The limits are 12 % for the worst cell, and 5.8 % for both cells and for the maps.

### Countries with several futures, and money

[Eurex](https://www.eurex.com/ex-en/markets/int/long-term-interest-rates/fix/government-bonds/Euro-Bund-Futures-137298) lists contracts of 100,000 euros on German debt of 1.75-2.25, 4.5-5.5, 8.5-10.5 and 24-35 years, and on Italian debt of 2-3.25, 4.5-6 and 8.5-11. The United States has them at 2, 3, 5, 10 and more years, and Canada at 2, 5 and 10 (recalled, not checked). In the United Kingdom and
Japan almost everything trades in one maturity (recalled, not checked), so **only one of the three countries of the map could be traded this way**.

German carry with 2, 5 and 9 years, in whole contracts, for an account at 10 % of volatility shared with another country that moves apart:

| Largest position, contracts | Error of whole contracts, share of the volatility | Account, euros |
|---|---|---|
| 1 | 64 % | 42,000 |
| 3 | 25 % | 126,000 |
| **4** | **11 %** | **168,000** |
| 5 | 9 % | 210,000 |
| 10 | 6 % | 421,000 |

With the 20 % allowed in PROTOCOL §25, it asks for about **170,000 euros**.

## 34. The payment cycle at the end of the month: calendar, noise, power and costs

The rules are in [PROTOCOL.md](PROTOCOL.md) §32, published before these figures, and the code in `src.paycycle`. **No gain of any window was computed or printed, nor its sign.** Noise is measured without the mean. Both cells have the power required and go to registration.

### Calendar

`uv run python -m src.paycycle quality`, on the frozen copy of §7.

- 635 months, T from 31 January 1927 to 30 November 1979, in 53 years. No return is missing and no date is repeated.
- The shortest month has 17 sessions (November 1929). Between the windows of two months there are always 5 to 15 other days, so no session belongs to two months.
- **March 1933 breaks no window.** The banks closed after T+3 of February, 3 March. The next session, 15 March, is one of the other days, and the fall of March starts later.
- Four windows contain a closure of more than four days, all of them around holidays: November 1929, December 1956, December 1958 and May 1961. They stay.
- T is a Friday in 200 months. In 274 the windows hold a Saturday.
- Months by sessions needed to deliver a sale (sources in PROTOCOL §32): 72 with one, 240 with two, 108 with three, 72 with four and 143 with five. Only 108 match the three days of the study.

### Noise and power

`uv run python -m src.paycycle power`. In bp a day, two-sided at 0.05 / 2.

| Cell | Assumed | Error by months | By whole years | By random dates | **Power** | With half of the published | With a third |
|---|---|---|---|---|---|---|---|
| `cycle` | 9.6 | 2.46 | 2.13 | 2.49 | **95 %** | 74 % | 38 % |
| `before` | 10.5 | 3.00 | 2.85 | 3.12 | **87 %** | 61 % | 29 % |

The largest error decides. A separate calculation from the original file, with none of this code, gives the same errors by months and years within 0.03.

**To see an effect is easier than to meet every answer.** The published fall and rise were added to 2,000 made-up markets, which lay stretches of 63 real sessions on the same calendar:

| Share of the published added | Cell | It exists | Stable | Both parts | Pays | **All** |
|---|---|---|---|---|---|---|
| Two thirds | `cycle` | 90 % | 75 % | 96 % | 100 % | **72 %** |
| | `before` | 81 % | 67 % | 96 % | 97 % | **62 %** |
| Half | `cycle` | 65 % | 44 % | 88 % | 97 % | 39 % |
| | `before` | 52 % | 37 % | 87 % | 89 % | 32 % |
| A third | `cycle` | 29 % | 17 % | 71 % | 89 % | 13 % |
| | `before` | 22 % | 14 % | 70 % | 74 % | 10 % |

- **Stability is the hardest answer.** A year has twelve months, and with a true effect of the assumed size many years come out negative by chance. A cell that exists and fails there would not show that the effect is unstable. The rule is not moved.
- **A negative result would rule out little below half of the published size.**

### Costs

One round trip a month, 2.8 bp with futures and 3.1 with contracts for difference (§15), about 37 bp a year with the dearer one. Two thirds of the published gain over ordinary days is 32 bp a month from T-3 to T+3, and 17 from T-3 to T-1. **It is the first idea in a long time whose cost does not decide.** Those are costs of today; the commissions
of 1927-1979 were far higher.

### Does the link between one day and the next invent it?

In these years the return of a day has a correlation of 0.11 with that of the day before. Such a link does not favour any date, but it could make the test too confident. The second half of the validation checks both things on made-up markets that keep it. The validation is written and tested on invented prices, **and has not been run on these files**.

## 35. Auctions of Japanese government debt: lists, dates, costs and power

The rules are in [PROTOCOL.md](PROTOCOL.md) §33, published before these figures, and the code in `src.auctions`. **No gain around any auction was computed or printed, nor its sign.** Noise is measured without the mean. The cell has the power required and goes to registration.

### Files

`uv run python -m src.auctions download`, a dated copy of 27 December 2026 in `data/auctions/`.

| File | Source | From | Conditions |
|---|---|---|---|
| `japan` | [Ministry of Finance](https://www.mof.go.jp/english/policy/jgbs/auction/past_auction_results/index.html), results of every auction by maturity | 1977 | [Public Data License 1.0](https://www.mof.go.jp/english/notice.htm): reuse with the source named |
| `germany` | [Finance Agency](https://www.deutsche-finanzagentur.de/en/federal-securities/issuances/issuance-results), results since 1999 | 1999 | [May be saved, passed on and duplicated](https://www.deutsche-finanzagentur.de/en/imprint) unaltered, naming the source |

- **Only the dates are read.** The lists also give the price and yield of each auction, which would say something about the answer. The code never returns them.
- The Ministry has another list, of auctions that add to old issues to improve their liquidity. They are not counted.
- Yields by maturity are those of the frozen copy of §11, file `mof`: 5, 10 and 20 years since before 1989, 30 years since 2 September 1999. They are those of a smooth curve, not of the bond that is sold.

### Dates

`uv run python -m src.auctions quality`.

| | Auctions used | First | Session of the month, quartiles | Window with the end of a month inside |
|---|---|---|---|---|
| 5 years | 251 | February 2000 | 6, 8, 10 | 14 % |
| 10 years | 381 | April 1989 | 1, 2, 15 | 82 % |
| 20 years | 269 | May 1989 | 9, 12, 14 | 25 % |
| 30 years | 157 | February 2000 | 4, 6, 8 | 32 % |
| **All** | **1,058** | | | |

- No date is repeated within a maturity, no auction failed, and all of them fell on a day with a yield. The first one of 30 years, on the day its yield starts, is the only one dropped. No yield is missing inside a series.
- **Most are recent:** 160 before April 1999, when the calendar became public, and 898 since then.
- **Windows of one maturity never overlap; those of different maturities often do.** Of the 8,432 sessions since the start of the data, 3,247 have one window open, 2,333 have two, 797 have three and 69 have four. Real auctions are therefore fewer independent cases than their number.
- **Ten-year auctions do sit at the turn of the month,** which is why the random dates respect the time of the month.
- Germany: 268 auctions of ten-year bonds used, three on days without a yield. There 57 windows overlap with the next one of the same maturity.

### Noise and power

`uv run python -m src.auctions power`. In units of the noise of ten sessions, two-sided at 0.05. The largest error decides.

| | Auctions | Error by months | By whole years | By random dates | Power with 0.12 | With 0.09 | With 0.06 |
|---|---|---|---|---|---|---|---|
| **`japan`** | 1,058 | 0.033 | 0.034 | 0.035 | **93 %** | 73 % | 40 % |
| Since April 1999 | 898 | 0.035 | 0.030 | 0.037 | 90 % | 67 % | 36 % |
| Before April 1999 | 160 | 0.090 | 0.117 | 0.093 | 18 % | 12 % | 7 % |
| Since April 2013 | 371 | 0.050 | 0.028 | 0.058 | 54 % | 34 % | 18 % |
| Since September 2016 | 204 | 0.056 | 0.041 | 0.073 | 38 % | 24 % | 13 % |
| 5 years | 251 | 0.069 | 0.066 | 0.070 | 40 % | 25 % | 13 % |
| 10 years | 381 | 0.057 | 0.058 | 0.057 | 54 % | 34 % | 18 % |
| 20 years | 269 | 0.063 | 0.073 | 0.068 | 37 % | 23 % | 13 % |
| 30 years | 157 | 0.098 | 0.108 | 0.096 | 20 % | 13 % | 8 % |
| Germany, 10 years | 268 | 0.065 | 0.074 | 0.065 | 37 % | 23 % | 12 % |

- **Only the whole sample can decide.** No maturity or period has the power to say anything alone, and few years make the error by years unreliable in the short ones.
- **The shared noise is counted once.** A daily book that adds every position of each day gives an error of 0.029, below the three used.
- **Random dates keep 19 % of a true effect,** and would keep 37 % if they followed the two years around.
- **Checked apart** from the original files, without any of this code: the same 1,058 auctions and errors of 0.033, 0.034 and 0.035.

**The whole test on made-up markets,** 2,000 of each, with the effect planted at the real dates:

| Effect planted | It exists | Stable | Both parts | Pays | **All** |
|---|---|---|---|---|---|
| 0.12, two thirds | **87 %** | 80 % | 96 % | 67 % | 62 % |
| 0.09, half | 60 % | 57 % | 89 % | 28 % | 25 % |
| 0.06, a third | 24 % | 29 % | 71 % | 8 % | 7 % |

The rule asked for 80 % in both calculations, and they give 93 % and 87 %.

### Costs

Four orders per auction, 1.5 bp each in a ten-year bond (§11), in proportion to the duration.

| | Noise of ten sessions, bp | Cost, bp | Cost in units of noise |
|---|---|---|---|
| 5 years | 29 | 3.1 | 0.15 |
| 10 years | 78 | 6.0 | 0.10 |
| 20 years | 118 | 10.7 | 0.11 |
| 30 years | 162 | 15.1 | 0.11 |
| 1990-1999 | 116 | 6.9 | 0.07 |
| 2000-2009 | 91 | 7.1 | 0.09 |
| 2010-2019 | 79 | 8.7 | 0.15 |
| **All** | 89 | 7.8 | **0.116** |

- **The cost takes the whole of the assumed effect,** 0.12, and in 2010-2019 more than all of it. The likeliest good result is `effect that does not pay`. The 67 % of the table above is generous: made-up markets mix calm and nervous years, and in the real ones most auctions fall in the calm years. With the real cost it is a coin toss.
- **It is also a low cost.** It is that of the ten-year future. The bonds themselves cost several times more (§11), and whether the other maturities had a liquid future was not checked.
- Netting positions that overlap would save something. It is not counted.

### Validation

Written and tested on invented yields, **and not run on these files**. It goes first in the next step, before the entry of the map.

## 36. A blind exam for a reader of charts: the moments and the validation

The rules are in [PROTOCOL.md](PROTOCOL.md) §36, published before any moment was chosen, and the code in `src.exam`. The charts are not published until they have been answered.

| Group | With a signal | At random |
|---|---|---|
| Currencies | 42 | 42 |
| Crypto | 23 | 23 |
| Gold and silver | 18 | 18 |
| Indices | 17 | 17 |

- **Signals:** 31 of the play, 16 `head_shoulders`, 16 `double`, 13 `triangle`, 12 `wedge` and 12 `flag`. Of the 37 signals of the play, three had been drawn before and three more fell within 60 days of another one in the same market.
- **Forty markets.** Moments go from June 2003 to October 2022, and the last bar kept apart ends in December 2022, before the part of crypto that maps do not read.
- **Short histories:** 33 charts have fewer than 250 daily bars, 104 at least.
- **Nothing later is shown.** Every file was rebuilt apart from the minutes before its moment, with no difference. A test changes all the later minutes and gets the same chart.
- **Steps in the indices.** Daily and 4h charts of indices still carry the jumps of earlier expiries (§8). The 1h chart and the trade do not.

**Validation** (`exam.random`, 28 December 2026): of 2,000 readers who answer at random, 3.0 % get a p-value below 0.05, with a limit of 5.8 %. It passes, and is somewhat strict. The spread of a result at 2 to 1 is 1.38 R, against the 1.41 assumed, so the table of trades needed in §36 stands.

## 37. Official rates from the institutions that publish them

Until 28 December 2026, 49 series of exchange rates, interest rates and share prices came from FRED, whose terms do not allow a stored copy. `src.official` reads 46 of them, and the Japanese discount rate, from
their publishers. Everything that the loaders serve was computed before and after the change, and no return was printed.

### Sources and terms

| Series | Source | Terms |
|---|---|---|
| Nine currencies (`DEX*`), 10-year yield (`DGS10`), 3-month bill (`DTB3`) | Federal Reserve, [Data Download Program](https://www.federalreserve.gov/datadownload/), releases H.10 and H.15 | [Its site](https://www.federalreserve.gov/disclaimer.htm): "in the public domain and may be copied and distributed without permission", unless otherwise indicated. Cited as the source |
| 35 monthly series: 3-month and call rates, long yields, share prices | OECD (2026), Financial market (`DSD_STES@DF_FINMARK`), [SDMX API](https://sdmx.oecd.org/public/rest/), accessed on 28 December 2026 | [Terms](https://www.oecd.org/en/about/terms-conditions.html), section 3: "Except where additional restrictions apply as stated above, you can extract from, download, copy, adapt, print, distribute, share and embed Data for any purpose, even for commercial use", with credit |
| Basic discount rate of Japan (`INTDSRJPM193N`) | Bank of Japan, [time-series search](https://www.stat-search.boj.or.jp/index_en.html), `MADR1M` | [Notice](https://www.stat-search.boj.or.jp/info/notice_en.html): "may be copied or reproduced", with credit and not for commercial purposes |
| 3-month rate of the pound before 1986 | Bank of England, millennium data set, sheet M9, copy of §16 | [Non-commercial use](https://www.bankofengland.co.uk/legal) |

- **The terms of the OECD, checked on its site on 29 December 2026.** Section 3 allows what is quoted above, for any purpose, with credit. The site refuses automated reading, so the first reading was of a [copy](https://github.com/datasets/oda-by-donor/blob/main/archive/oecd-terms-and-conditions.txt) of 3 December; the page says the same.
- **Third parties.** Those terms leave to the user the check of whether a third party owns part of the data. The metadata of the 35 series were read: none states a restriction. For share prices they name indices of
  exchanges and private firms, such as the FTSE 100 or the TOPIX. Those 11 series only date the annual returns of §16 up to 1989, and are not redistributed.

`data/official/2026-12-28/` keeps the four files as published, with their SHA-256. The loaders skip the FRED files of older snapshots: with all of them out except the Nikkei, every table is the same. Those copies were deleted on 28 December 2026.

### Against the earlier copies, date by date

| Series | Dates in the earlier copies | Absent now | Values that differ |
|---|---|---|---|
| Nine currencies | 7,012 to 14,039 each | 0 | 0 |
| `DGS10`, `DTB3` | 16,228 and 18,233 | 0 | 0 |
| 34 series of the OECD | 329 to 923 each | 0 | 0 |
| `IR3TIB01GBM156N`, the pound | 829 | **348, January 1957 to December 1985** | 0 |
| `INTDSRJPM193N` | 772 | 0 | 0 |

A value differs when it moves by more than half of its fourth decimal, or by the same proportion if it is above 1. The rates of the euro, the Canadian dollar, the franc and others carry more decimals now, with changes below 0.000001 points. The
discount rate begins in 1882 instead of 1953, and ends in November 2026 instead of April 2017.

**The pound before 1986.** The OECD no longer serves those months. The Bank of England's monthly average of eligible bills equals the earlier series in all 132 months from 1975 to 1985. Before 1975 the closest
column is the prime bank bill, given only at the end of each month: the mean of two ends is within 0.46 points in 90 % of the 24 months of 1973 and 1974, and 1.2 points at most. It was chosen by that distance. The pound enters
the portfolio of §12 in March 1973, so 22 months carry an approximate rate.

**What changes in the results.** Nothing already published. Beyond the pound's rate, no value of any loader moves by more than 0.000001 points. The annual returns of §16 keep every verdict. The Japanese short rate now
has 54 years to be compared with, where it had none, and is still rejected (0.71 against the 0.80 required).

### Not replaced

- **Nikkei 225.** Nikkei Inc. asks for a licence beyond personal use, and for use as an input of algorithmic trading, according to extracts of [its pages](https://indexes.nikkei.co.jp/en/nkave/license/), which refuse automated reading. Its free daily file covers three years. It stays in the trend and carry portfolio
  (decided on 28 December 2026): `src.premia` reads the earlier copy, the only series left from FRED, which is not redistributed. The costs of §38 are also given without it.
- **S&P 500.** It only served for the checks of §7 and §8, already published. The code no longer reads it.
- **Checks of three index prices** (S&P 500, Nasdaq 100 and Nikkei, §8) are no longer repeated by `markets quality`. Those of currencies and oil now use the Federal Reserve and the EIA; those of currencies give the published figures.

## 38. The book of trend, momentum and carry on Hyperliquid's perpetuals: markets, sizes and costs

Rules in [PROTOCOL.md](PROTOCOL.md) §37, published before anything here was measured, with one dated addition after the first figures. `src.perps`, 28 December 2026. **No gain was computed,** of the book, its pieces or any market.

**There is no verdict yet. Small accounts can hold the book. Whether it pays its costs depends on which contracts are liquid on an ordinary day,** and the only samples so far were taken in the early hours of a Monday after Christmas. A check with 25 ordinary days of a public archive, at the end of this section, points to a yes that depends on the yen.

### Sources

| What | Source | Dates |
|---|---|---|
| Hourly funding of eight contracts, a dated copy pinned by its hash | Hyperliquid's public API, exchange `xyz` | From listing to 31 March 2026. Nothing later was asked for |
| Order books, volume in 24 hours and open interest, appended to `data/perps/books.jsonl` | The same | One sample so far. The answer also holds the current funding, which is neither kept nor shown |
| Positions, carry and volatility | §12, and gold and silver of §8 | 2013 to 17 February 2023 |

Days of funding: `XYZ100` 169, `GOLD` 99, `EUR` and `JPY` 98, `SILVER` 96, `CL` 84 and `NATGAS` 69. `SP500` had 13 and takes that of `XYZ100`. The others were listed later or have none, and follow the rule for missing data.

### Contracts

| Market | Contract | 24 hours, million USD | Open interest, million USD | Slippage of 1,000 and 20,000 USD, bp | Taker fee, bp | Funding a year, paid by longs |
|---|---|---|---|---|---|---|
| US stocks | `SP500` | 85.5 | 567 | 0.1 and 0.2 | 0.9 | 7.9 %, of `XYZ100` |
| Crude oil | `CL` | 33.6 | 94 | 0.1 and 0.6 | 0.9 | 15.5 % |
| Silver | `SILVER` | 20.2 | 99 | 0.6 and 0.8 | 0.9 | 14.5 % |
| Gold | `GOLD` | 7.6 | 244 | 0.1 and 0.4 | **9.0** | 11.1 % |
| Natural gas | `NATGAS` | 4.1 | 12.9 | 0.2 and 1.2 | 0.9 | 18.2 % |
| Euro | `EUR` | 1.7 | 27 | 0.9 and 1.7 | 0.9 | 3.5 % |
| Nikkei | `JP225` | 1.0 | 1.8 | 1.7 and 2.2 | 0.9 | 5.5 %, assumed |
| Yen per dollar | `JPY` | **0.9** | 32 | 0.6 and 0.9 | 0.9 | -7.6 % |
| Pound | `GBP` | **0.1** | **0.8** | 0.8 and 2.3 | 0.9 | -2.0 %, of `EUR` and `JPY` |
| US bonds | `TLT` | **0.07** | 8.6 | 3.3 and 5.8 | 0.9 | 5.5 %, assumed |
| Heating oil | `HO` | **0.001** | **0.02** | **93 and 145** | 0.9 | 15.5 %, of `CL` |

In bold, what fails the limits or stands out. The last four are dropped with these volumes. Funding above the 5.5 % of the formula is what buyers paid over it. **It covers three to six months of one single period,** and it does not say what comes next.

### Sizes

Error of rounding over the volatility of the book, with a minimum order of 10 dollars. The limit is 20 %:

| Account, USD | 500 | 1,000 | 2,500 | 5,000 | 10,000 | 25,000 |
|---|---|---|---|---|---|---|
| Seven liquid contracts | 4.6 % | 2.1 % | 0.6 % | 0.2 % | 0.1 % | 0.0 % |
| Ten, all but heating oil | 4.6 % | 2.1 % | 0.4 % | 0.2 % | 0.1 % | 0.0 % |

**Condition 5 of PROTOCOL §35 is met** in every book tried. With futures the same error took about 500,000 dollars (§12). Losing ten of the 19 markets is not in this figure: it is in the assumed gain, through its breadth.

### Costs against the assumed gain

Share of the capital a year, with the book at 10 % of volatility:

| | Seven liquid contracts, **the rule today** | Ten, all but heating oil | All eleven | Without the Nikkei | Without metals |
|---|---|---|---|---|---|
| Held, times the capital: mean and highest 5 % | 1.4 and 2.3 | 1.9 and 2.9 | 2.0 and 3.0 | 1.4 and 2.4 | 1.3 and 1.9 |
| Trading | 0.20 % | 0.26 % | 2.01 % | 0.18 % | 0.13 % |
| Funding, with its sampling error | -0.39 % ± 0.55 | -3.31 % ± 0.81 | -3.17 % ± 0.83 | -0.33 % ± 0.64 | -0.40 % ± 0.56 |
| Interest that a perpetual does not pay | 3.43 % | 3.58 % | 4.38 % | 3.65 % | 2.97 % |
| **The three** | **3.24 %** | **0.53 %** | **3.22 %** | **3.50 %** | **2.70 %** |
| With three times the slippage | 3.38 % | 0.77 % | 6.94 % | 3.60 % | 2.85 % |
| Assumed gain, two thirds of the published | 4.02 % | 4.58 % | 4.84 % | 3.86 % | 3.69 % |
| Assumed gain, half of the published | 3.11 % | 3.52 % | 3.73 % | 3.00 % | 2.83 % |
| Condition 4 | **Fails with half, by 0.13 points** | Met | Met; not with three times the slippage | Fails with half | Met |
| Everything long | 8.95 % | 12.21 % | 15.04 % | 9.17 % | 7.33 % |

**Corrected on 29 December 2026:** the two rows of assumed gain, and the 0.13 points. The breadth of trend took the correlation of every
contract of a class, also of those dropped, when §25 asks for that of the markets held. The gains were up to 0.25 points higher. No
answer changes. Costs are those published on 28 December. With all the samples of that night they move by 0.02 points at most, and by 0.25 with heating oil, or 0.75 with three times the slippage.

The last two columns also leave out the four contracts dropped. The second and third are described and decide nothing; the second was added after seeing the volumes.

- **Longs and shorts do offset each other in funding.** With random sides, funding and interest add up to nothing on average, and the worst 5 % of years cost 0.2 points. All long, the costs are twice the gain or more.
- **But the real cost is another one.** The largest item is the interest that these contracts do not pay, and half of it is in carry. A currency with a high rate, or a future below the next one, gives its holder that income. A contract that only follows the price does not, unless its funding happens to pay for it. The costs of trading hardly count.
- **The yen changes the answer.** In those years the book was mostly short of yen, and holders of `JPY` were paid 7.6 % a year from December to March. That is 2.7 points of capital in the book of ten. With zero funding in the yen, its costs would be 3.2 %, close to the gain with half of the effect.
- **Two periods are mixed.** Positions and interest are those of 2013-2023, when short rates were near zero for years, and funding is that of early 2026. Reading the interest of 2026 would open sealed dates.
- **The gain is low because the book is small.** Two thirds of the published effects would give 0.4 a year of Sharpe ratio before costs with seven markets, and about 0.1 after them. With ten, 0.46 and 0.40.
- **The collateral earns nothing.** Against leaving the money in a bank, that costs the short rate on the whole account. It is not in the table.

### Risks

- **One venue and one operator.** All the contracts belong to one deployer, which sets the reference price, the fees and the funding multiplier. It may stop a market and settle every position at the mark price ([rules](https://hyperliquid.gitbook.io/hyperliquid-docs/hyperliquid-improvement-proposals-hips/hip-3-builder-deployed-perpetuals)). Its stake can be
  taken by a vote of the validators, and it is burned, not paid to users. A failure of the venue would reach every position at once.
- **Access.** The [documentation](https://docs.trade.xyz/legal-and-disclaimers/general-disclaimer) forbids it to United States persons and in other restricted places, without listing them there. The terms of use have not been read.
- **Weekends.** With the real market closed, the [reference](https://docs.trade.xyz/perpetuals/mechanics/oracle-price) follows the contract's own order book, inside bounds of 2 to 10 %. On Sunday it jumps to the real price. An order cannot count on a price in between.
- **Liquidation.** The book holds 1.4 to 2 times the capital on average and close to 3 at its largest. Seven of the eleven contracts only take isolated margin. With the account shared out in proportion and 2.9 times held, each position has 34 % of its size as margin, and is closed after a move against it of 28 % in gas and heating oil if short and 31 % if long, and of 31 to 34 % in the rest (corrected on 29 December 2026 with the venue's formula: it said 29 %, and 32 to 33 %).
  Losses in one do not draw on gains in another unless margin is moved by hand.
- **Futures inside.** Crude, heating oil and gas change contract from the 5th to the 9th business day, and the step between contracts enters the price that is followed. It is counted here as interest.
- **Dividends.** The documentation read does not say what happens with those of `TLT` and the indices. They are taken as lost by longs.
- **Short life.** The oldest of these contracts has about a year, and three were listed after March 2026. Growth mode, which cuts the fee by 90 %, is a setting of each contract that can be withdrawn. Without it, trading would cost ten times the fee.

### A check with 25 ordinary days (29 December 2026)

**It decides nothing:** the verdict stays with the samples of January (PROTOCOL §37, written before opening these data). `uv run python -m src.perps check`. Volume and slippage come from
[Hydromancer Reservoir](https://huggingface.co/datasets/Hydromancer/hyperliquid-reservoir) ([hydromancer.xyz](https://hydromancer.xyz), CC BY 4.0), Monday to Friday from 16 November to 18 December 2026, at the hour of the samples of January. Open interest, step and
fee are still those of 28 December. The copy is in `data/perps/2026-12-29/`, without prices.

| Contract | Million USD in 24 hours: ordinary days, 28 December | Days under one million, of 25 | Slippage of 1,000 USD, bp: ordinary days, 28 December |
|---|---|---|---|
| `SP500` | 423, 87 | 0 | 0.4, 0.1 |
| `SILVER` | 116, 21 | 0 | 0.4, 0.4 |
| `GOLD` | 77, 8 | 0 | 0.2, 0.2 |
| `CL` | 69, 34 | 0 | 0.2, 0.1 |
| `NATGAS` | 10, 4.4 | 0 | 0.7, 0.3 |
| `EUR` | 5.8, 1.7 | 0 | 0.8, 0.8 |
| `JPY` | **3.4, 0.9** | 0 | 0.8, 0.9 |
| `JP225` | 3.0, 1.0 | 2 | 4.1, 1.8 |
| `TLT` | 0.8, 0.1 | 17 | 4.0, 3.2 |
| `GBP` | 0.4, 0.1 | 23 | 1.6, 0.9 |
| `HO` | 0.05, 0.00 | 25 | 42, 107 |

**The yen passes on every day; the pound, the long bond and heating oil do not pass either.** That leaves eight contracts:

| Share of the capital a year | Eight contracts | Without the Nikkei | Without metals |
|---|---|---|---|
| Trading | 0.26 % | 0.22 % | 0.21 % |
| Funding, with its sampling error | -2.53 % ± 0.70 | -2.61 % ± 0.77 | -2.63 % ± 0.70 |
| Interest that a perpetual does not pay | 3.51 % | 3.77 % | 3.06 % |
| **The three** | **1.24 %** | **1.38 %** | **0.64 %** |
| With three times the slippage | 1.49 % | 1.54 % | 0.91 % |
| Assumed gain, two thirds and half of the published | 3.85 % and 2.97 % | 3.78 % and 2.93 % | 3.58 % and 2.75 % |

- **With these figures condition 4 would be met,** also with three times the slippage. Slippage is not the problem here: it is a little higher than on 28 December in several contracts, and trading still costs a quarter of a point.
- **It rests on one contract over 98 days.** The yen alone takes 2.5 points off the costs. With no funding in the yen the three add up to 3.73 %, above the gain with half of the effect. The limit is a funding of -2.3 % a year; it was -7.6 %, and between -6.6 and -8.6 % in each of the four months.
- **There is a reason for the sign, not for the size.** Who buys dollars against yen in this contract does not earn the higher rate of the dollar, so someone has to pay them for it. That is worth the difference between both rates, and the rest of the 7.6 % may not last.
- **The assumed gain may be generous.** "Half of the published" is close to what is left of effects in stocks after their study: [about 50 %](https://arxiv.org/abs/2212.10317). Strategies sold by banks keep less in their first year of real trading: the average of
  [1,694 of them](https://arxiv.org/abs/2604.18821) went from 4.1 to 1.0 % a year, at 10 % of volatility. With a quarter of the published effect the book would gain about 1.5 %, hardly more than it costs. PROTOCOL §35 does not change for this.
- **The listed fund of §41 stays ahead.** Eight contracts would leave 2.6 and 1.7 % after costs, with two thirds and half of the published effect. The fund leaves 5.0 and 3.6 % with the same yardstick.

### What is missing

Samples on five different days, three of them from Tuesday to Friday, before 15 January 2027 (PROTOCOL §37). The first calculation after that is the verdict.

## 39. Expected inflation, for one rule of PROTOCOL §38

The ten-year par yield less the ten-year real one, by day, from the US Treasury ([daily rates](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView)), 2003 to 2014. Downloaded on 28 December 2026 to `data/taught/2026-12-28`, one file per year and
curve, and checked against its SHA-256 at every read. A day is used from the second day after its date. The source of the rule does not say which series it follows, so this is a choice. The prices of that map are those of §8, and the crypto ones of §1.

## 40. Collecting funding with a cover: money, costs and break-even

`uv run python -m src.cover costs`, with the rules of PROTOCOL §39. Sell a perpetual whose buyers pay funding, buy the same thing elsewhere and keep the funding. **No past gain is computed.** Taken on 28 December 2026.

**Answer: one pair of eight passes, and by little.** Silver with a listed note needs 7.7 % of funding a year in an account of 5,000 dollars, and two thirds of its published mean are 9.7 %. Gold misses by 0.4 points, and the two stock indices by about 2. **None pays at the base rate of 5.5 %.** By the rule, the study of power goes on with
silver and its note. With every cost doubled, silver fails too.

### Covers

There are now futures small enough. Sizes come from CME: gold and silver from its product pages, and those on indices from its [article on them](https://www.cmegroup.com/articles/faqs/faq-e-nano-equity-index-futures.html). Fees and margins come from the pages of one broker with an entity in the European Union.

| Cover | Of | One unit, USD | Fee of one side | Margin asked, USD | Hours |
|---|---|---|---|---|---|
| Future of [1 ounce](https://www.cmegroup.com/markets/metals/precious/1-ounce-gold.html), `1OZ` | Gold | 3,630 | 0.68 USD | 221 | All week |
| Future of [100 ounces](https://www.cmegroup.com/markets/metals/precious/100-ounce-silver.html), `SIC` | Silver | 4,254 | 0.78 USD | 548, scaled | All week |
| E-nano future, 0.2 USD a point, `NNQ` | Nasdaq 100 | 5,565 | 0.61 USD | 336, scaled | Closed on weekends |
| E-nano future, 0.5 USD a point, `NES` | S&P 500 | 3,703 | 0.61 USD | 235, scaled | Closed on weekends |
| [Gold note](https://www.ishares.com/uk/individual/en/products/258441/ishares-physical-gold-etc), 0.12 % a year | Gold | 70.64 | 0.05 %, at least 4 USD | All its value | Exchange hours |
| [Silver note](https://www.ishares.com/uk/individual/en/products/258443/ishares-physical-silver-etc), 0.20 % a year | Silver | 40.31 | The same | All its value | Exchange hours |
| Fund on the Nasdaq 100, 0.20 % a year (IE00BMFKG444) | Nasdaq 100 | 64.93 | The same | All its value | Exchange hours |
| Fund on the S&P 500, 0.03 % a year (IE000XZSV718) | S&P 500 | 17.96 | The same | All its value | Exchange hours |
| Tokens `XAUT0`, `QQQX`, `SPYX` on Hyperliquid | Three | 3,586, 680 and 745 | 0.07 % | All their value | Always |

- **Hours.** The two metals [trade all week](https://www.cmegroup.com/media-room/press-releases/2026/8/11/cme-group-to-expand247tradingto100-ouncesilverfuturesaftergoldss) since July and September 2026, with short stops for maintenance. The pages of CME did not open for a program: their figures are those that a search engine shows of them. Whether the broker offers the weekend session was not found.
- **Access.** The tariff of the [European entity](https://www.interactivebrokers.ie/en/pricing/commissions-futures.php?re=amer) names all four futures, and the notes and funds are listed in London, two of them on the issuer's page for private investors. Permission still depends on each client. For the tokens no source was found, so they are described and do not decide.
- **Margins** are in its [table](https://www.interactivebrokers.ie/en/trading/margin-futures-fops.php) for `1OZ`. The other three are not there, and are scaled from the next larger contract of the same market. They do not matter: a third of the value is always more.
- **Fees** of futures add 0.15 or 0.25 USD of the broker, those of [COMEX](https://www.interactivebrokers.ie/en/accounts/fees/COMEX.php) or [CME](https://www.interactivebrokers.ie/en/accounts/fees/CME.php), and up to 0.03 of clearing and regulation.
- **Moving money:** 0.03 % to change euros at the broker, 0.2 % at a crypto exchange and one dollar for each transfer ([withdrawals](https://hyperliquid.gitbook.io/hyperliquid-docs/)). The 0.2 % was read in a search result and not confirmed for that pair of currencies.
- **Assumed:** spreads of 10 bp, and 20 in silver; 0.5 points over bills inside a future.

**Books of Hyperliquid.** An order of 5,000 dollars pays 0.2 bp in `GOLD`, `XYZ100` and `SP500` and 0.5 in `SILVER`. In the tokens, 2 bp in `QQQX` and `SPYX` and **16 in `XAUT0`**. In 24 hours they traded 29,000, 63,000 and 7,000 dollars. One night of samples, a Monday after Christmas.

### Money

Value of each side, with what is left idle in brackets. A dash means that one unit does not fit.

| Account, USD | 1,000 | 2,500 | 5,000 | 10,000 | 25,000 |
|---|---|---|---|---|---|
| Gold, future | – | 3,630 (80) | 7,259 (161) | 14,519 (321) | 36,297 (802) |
| Silver, future | – | – | 4,254 (2,164) | 12,763 (1,492) | 34,034 (2,311) |
| Nasdaq 100, future | – | – | 5,565 (1,290) | 11,129 (2,581) | 33,387 (2,742) |
| S&P 500, future | – | 3,703 (32) | 7,405 (63) | 14,811 (126) | 37,027 (316) |
| Any note or fund | 706 to 726 (33 to 58) | 1,814 to 1,850 (34 to 81) | 3,673 to 3,718 (43 to 102) | 7,402 to 7,453 (62 to 131) | 18,578 to 18,660 (119 to 229) |

Idle money includes what pays the fees. A quarter of the account is margin with a note, and all of it with a future.

### Break-even

Funding a year, paid on the value of one side, that equals leaving the whole account in bills. Bills at 4 %, a stay of 6 months and a third of margin:

| Account, USD | 1,000 | 2,500 | 5,000 | 10,000 | 25,000 | Two thirds of the mean |
|---|---|---|---|---|---|---|
| Gold, future | – | 9.5 % | 9.3 % | 9.3 % | 9.2 % | 7.4 % |
| Gold, note | 12.6 % | 8.9 % | **7.8 %** | 7.2 % | 6.9 % | 7.4 % |
| Silver, future | – | – | 11.9 % | 10.1 % | 9.9 % | 9.7 % |
| **Silver, note** | 12.2 % | **8.9 %** | **7.7 %** | 7.1 % | 6.9 % | **9.7 %** |
| Nasdaq 100, future | – | – | 9.5 % | 9.4 % | 8.7 % | 5.3 % |
| Nasdaq 100, fund | 12.2 % | 8.7 % | 7.4 % | 6.9 % | 6.7 % | 5.3 % |
| S&P 500, future | – | 8.8 % | 8.6 % | 8.5 % | 8.5 % | 5.3 %, borrowed |
| S&P 500, fund | 11.9 % | 8.4 % | 7.2 % | 6.7 % | 6.5 % | 5.3 %, borrowed |
| `XAUT0`, described | – | – | 8.1 % | 8.1 % | 8.0 % | 7.4 % |
| `QQQX`, described | 8.0 % | 9.2 % | 7.5 % | 7.5 % | 7.0 % | 5.3 % |
| `SPYX`, described | – | 8.5 % | 7.0 % | 6.9 % | 6.9 % | 5.3 %, borrowed |

In an account of 5,000 dollars, by the rate of bills, the length of the stay and the costs:

| | Bills at 0 % | 1 % | 2 % | 3 % | **4 %** | 5 % | 6 % | 3 months | 12 months | Costs doubled |
|---|---|---|---|---|---|---|---|---|---|---|
| Gold, future | 2.6 | 4.3 | 6.0 | 7.6 | **9.3** | 11.0 | 12.7 | 10.1 | 8.8 | 11.4 |
| Gold, note | 2.3 | 3.7 | 5.0 | 6.4 | **7.8** | 9.1 | 10.5 | 9.3 | 7.0 | 10.1 |
| Silver, future | 3.2 | 5.3 | 7.5 | 9.7 | **11.9** | 14.0 | 16.2 | 12.3 | 11.4 | 14.5 |
| Silver, note | 2.3 | 3.6 | 5.0 | 6.3 | **7.7** | 9.0 | 10.4 | 9.1 | 7.0 | 10.0 |
| Nasdaq 100, future | 1.9 | 3.8 | 5.7 | 7.6 | **9.5** | 11.4 | 13.3 | 10.2 | 9.2 | 10.9 |
| Nasdaq 100, fund | 2.0 | 3.4 | 4.7 | 6.1 | **7.4** | 8.8 | 10.1 | 8.6 | 6.9 | 9.6 |
| S&P 500, future | 1.9 | 3.6 | 5.3 | 6.9 | **8.6** | 10.3 | 12.0 | 9.3 | 11.1 | 13.0 |
| S&P 500, fund | 1.9 | 3.2 | 4.5 | 5.9 | **7.2** | 8.6 | 9.9 | 8.4 | 6.7 | 9.2 |

A few figures jump, as 12 months in the S&P future: with more costs one contract fewer fits, and the idle money is charged.

- **A note beats a future.** A future needs less money but carries the interest inside its price, and both of its margins earn nothing. That interest is 4.5 of the 9.3 points in gold.
- **The minimum fee decides the size.** Silver passes from an account of 1,900 dollars and gold only from 7,250. Under those sizes the four dollars of each order, and the transfers, take the gain.
- **The base rate alone never pays** with bills at 4 %, in any pair or size tried. In 5,000 dollars it would with bills at 2.4 % or less in silver, 2.3 % in gold and 2.5 to 2.7 % in the stock funds. What is collected above bills is what buyers pay over the formula, and that can stop at any time.
- **Dividends** are left out. With 0.7 % a year in the Nasdaq 100 and 1.2 % in the S&P 500, from memory, both funds would still miss.
- With a fifth of margin, silver needs 6.9 % and gold 7.0 %, which would pass. With a half, 8.7 and 8.8 %. The third was fixed before measuring and stays.

### Liquidation

| | `GOLD`, `SILVER` | `XYZ100` | `SP500` |
|---|---|---|---|
| Rise that closes the short side, a fifth of margin | 18 % | 18 % | 19 % |
| **A third** | **31 %** | **31 %** | **32 %** |
| A half | 47 % | 48 % | 49 % |
| Largest rise the venue allows with the real market closed | 12.5 % | 7.1 % | 4.0 % |

Maintenance is half the margin at the leverage limit: 2, 1.7 and 1 % ([margin](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/margining)). The [bounds](https://docs.trade.xyz/perpetuals/mechanics/discovery-bounds) are 4, 3.5 and 2 %, and move on twice in the metals and once in the indices.

- **A weekend cannot close a short side that starts it with a third of margin.** After a rise of 17 % in metals without a transfer, it can.
- **The gap is Sunday night.** The real price is back at 18:00 in New York, the bounds then follow it, and a note only opens on Monday morning in Europe. The same happens every weekday night. The futures on metals do not have that gap.
- **If it happens with the cover closed,** the short side loses its margin and the note is left alone, bought and without a pair, until its exchange opens. The gain of the note makes up for the loss only if the price stays there. On top, the maintenance margin can be lost, 2 % of the position, which is about a year of what silver would leave over its break-even at two thirds of the mean.
- **Money is slow.** To feed the short side a part of the note is sold, settled in days, changed and sent. In a fast rise the only defence is to close both sides.

### Before believing the silver pair

- **The margin is about 37 dollars in six months** in an account of 5,000: that is what the funding assumed leaves over bills. Each transfer to restore the split costs 6. The rules assume two; with eight nothing is left. In an account of 2,500, with one more.
- **Silver is the market that needs them most.** The page of the note, open for its price, also shows a range of 37 to 113 dollars in 52 weeks. It includes dates after March and was not looked for. A rise of that kind closes a third of margin more than once.
- **The mean funding covers 96 days,** from December 2025 to March 2026, of a single period. Two thirds of it is a rule and not a forecast.
- Taxes are left out, and so is the risk of the venue itself (§38), which holds a quarter of the money.

## 41. The book on Hyperliquid against a listed fund that follows trends

Rules in [PROTOCOL.md](PROTOCOL.md) §40, published before any document was opened. `src.funds`, 28 December 2026. **No past gain was computed or used.**

**With the same assumptions the fund leaves more: 5.0 % a year over cash with two thirds of the published effect and 3.6 % with half,** against 0.9 to 4.1 % and -0.1 to 3.0 % for the book. In exchange, it hands the money to a manager with a private method, and in euros it also carries the dollar. **The lead is wide over the book of seven contracts, which is the rule today, and thin over that of ten.**

### Funds

| | iMGP DBi | BNP Paribas Easy | Mandatum |
|---|---|---|---|
| Share class and exchange | LU2951555403, Paris, euros | LU3307218399, Paris and Xetra, euros | IE000N4P5QK5, Xetra |
| Since | 24 March 2025 | 29 May 2026 | November 2026 |
| Size, approximate | 240 million euros the class, 857 million dollars the fund | 33 million euros | Not found |
| Yearly charge | 0.75 % | 0.60 % | 1.70 % |
| Trading inside the fund | 0.08 % | 0.20 %, estimated | Not found: 1.2 % by the rule |
| Performance fee | None | None | Not found |
| Method | A private model that copies the positions that the largest trend funds seem to hold, from their last 60 days | Its own trend model, decided daily | Trend mixed with reversal, carry and seasons |
| Markets named | 10: 3 of stocks, 3 of bonds, 2 currencies, gold and oil | No number. No farm products | No number. No commodities |
| Volatility used | 16 %, the middle of its class of risk | 12.5 %, the middle of its target | 8.5 %, from a sister fund |
| **Decides?** | **Yes** | No: too small | No: no document of its own found |

- **Sources.** iMGP: [key information document](https://www.imgp.com/fund/LU2951555403-imgp-dbi-managed-futures-fund-r-eur-ucits-etf/) of 12 February 2026, prospectus of 1 October 2026 and monthly sheet, on the same page. BNP: [key information document](https://docfinder.bnpparibas-am.com/api/files/3077fda6-737c-4908-8a30-cf7fc744777e/512) of 29 May 2026. Mandatum: only the
  [page of the fund](https://etfs.waystone.com/fund/mandatum-managed-futures/) and the press; its risk comes from the [document of a sister fund](https://assets.finanzfluss.de/informer/documents/LU2100568745-kiid.pdf). Sizes of the classes: [justETF](https://www.justetf.com/en/etf-profile.html?isin=LU2951555403).
- **The charges reported by the press for iMGP and BNP are right.** That of Mandatum is on its own page. A sister fund of it does charge a performance fee, so its row may be too kind.
- **Exit fee.** The document of iMGP gives a maximum of 1 %. It is taken as one for those who redeem from the fund and not for those who sell on the exchange, as BNP's says of its own. The document of iMGP does not say it.
- **No spread was found** for any of them: 30 bp, assumed.
- **Left out:** funds that add trend on top of stocks, a version of iMGP without commodities, its other share classes, and a new trend fund that is not listed.

### What each one leaves

Share of the capital a year, over cash, at 10 % of volatility:

| | Costs | Net, two thirds | Net, half | Net with double costs |
|---|---|---|---|---|
| **Book, seven contracts, the rule today** (provisional) | 3.24 % | 0.9 % | -0.1 % | |
| **Book, ten contracts** (provisional) | 0.53 % | 4.1 % | 3.0 % | |
| **iMGP DBi** | 0.61 % | **5.0 %** | **3.6 %** | 4.4 and 3.0 % |
| BNP Paribas Easy, described | 0.75 % | 6.1 % | 4.4 % | 5.4 and 3.7 % |
| Mandatum, described | 3.58 % | 3.3 % | 1.6 % | -0.3 and -2.0 % |

**Answer by the rule: the fund.** iMGP DBi is ahead in the four cases. The rows of the book are the provisional ones of §38, with samples of one night, and the first verdict of §37 may move them.

- **The other two rows do not compare with it.** Without a number of markets their factor is 1, which favours them. That of iMGP is 0.82. With 0.82, BNP would leave 4.9 and 3.5 %, about the same.
- **Second look,** with the study that already takes away costs and fees of 2 and 20 %, and nothing subtracted: 5.1 and 3.8 %.
- **Interest.** The fund keeps its money in Treasury bills. On Hyperliquid the collateral earns nothing: 2 to 4 points a year less for the book, with short rates of 2 and 4 %, not subtracted above. **With it, the book of ten falls to 0.1-2.1 % with two thirds, and the lead is wide in every case.** A bridge fee and the change to dollars would be added.

### What could turn it round

- **The volatility.** The rule gives 16 %, and the monthly sheets show less: 11.8 % in euros and 9.5 % in dollars in one year. At 9.5 % the costs are 1.02 % and the fund leaves 4.6 and 3.2 %. Still ahead in the four cases, by 0.2 points in the closest.
- **The breadth.** Below 0.70 instead of 0.82, the fund loses to the book of ten with half of the effect. Ten markets are few, but they copy funds with many more, and nobody outside knows how much of that is kept.
- **What it copies has already paid fees.** If the funds behind it keep only the 0.76 of the second look, and its own costs and its breadth are taken away as well, 3.5 and 2.5 % are left: **behind the book of ten,** 4.1 and 3.0 %, before counting interest, and ahead of that of seven.
- **The figures of the study are old.** In its last seven years, 2010-2016, the gain before costs was 7.6 % a year, against 18.0 % in 137 years. This hits both sides alike.

### Money, work and risks

| | Book on Hyperliquid | iMGP DBi |
|---|---|---|
| Smallest amount | About 500 dollars, by its rounding (§38) | One share, about 123 euros on an undated page |
| Work | A monthly calculation, up to ten orders, margin moved by hand, and data kept up to date | One order |
| Who can fail | One operator of the markets and one venue; settlement and code | One manager and one model. Its assets are held apart by a depositary |
| Forced closing | Yes, by liquidation of each position | No. Losses stop at what was paid |
| Method | Written and public (PROTOCOL §25) | Private, and it may change |
| Other | Funding can turn; contracts of about a year of life | The euro class is not hedged: the prospectus keeps the letters HP for those that are, and one exists. Up to 20 % in structured notes, with an issuer behind them. It may be closed or merged |
| Money left idle | Earns nothing | Earns the short rate, inside the fund |

Taxes are left out of both. The document of iMGP exists in Spanish and says that any kind of investor may buy the class. Its page lists it as registered in fourteen European countries, Spain among them. Its presence at a given broker was not checked.

### Is the fund a candidate? (PROTOCOL §35)

| Condition | Met? |
|---|---|
| 1. Two independent studies, thirty years or more | **Yes, for trend:** Baltussen, Swinkels and van Vliet, 1800-2016, and Hurst, Ooi and Pedersen, 1880-2016. They share many years and markets, and neither studied this fund |
| 2. Not rejected here | **Yes.** Trend outside crypto was never rejected; it could not be tested |
| 3. It cannot be tested | **Yes.** With 1.8 years of life, a test would see the assumed gain 0.5 % of the time at most |
| 4. It pays | **Yes.** 5.6 % before costs with two thirds and 4.3 % with half, against 0.61 % |
| 5. A small account can trade it | **Yes.** Half a share is 1.2 % of 5,000 euros. The limit of 20 % is met from about 310 |
| 6. The owner approves | Not asked |
| **The whole rule in writing** | **No.** The model is private. The documents give the kind of data and its 60 days, but not the funds copied, the calculation or the sizes |

**It cannot be a candidate, and the reason is the last row.** Nothing is registered. BNP describes its method in one sentence and fails in the same place. This says nothing against buying one: it is a purchase and not a strategy of this repository, and there would be nothing here to confirm or to stop.

### Seen by accident

The monthly sheets of iMGP and the pages of justETF show past gains next to the data needed, and the key information documents show made-up scenarios. They were seen after the rules were published. None is written here or used, and no figure above depends on them.

## 42. The change of contract in crude and gas: calendar, curves, costs and power

Rules in [PROTOCOL.md](PROTOCOL.md) §41, published before anything here was computed. `src.rolls`, 28 December 2026. **The gain of the evenings with a step was not computed or shown,** and the code that gives gains leaves them out.

**The idea is closed as `cannot be known`.** With half of the step still to come, the test would see it 60 % of the time, and 80 % was required. Eight months are too few: eleven like these would do.

### Calendar

| Version of the [calendar](https://docs.trade.xyz/perpetuals/specifications-and-schedules/roll-schedules) | What it fixes | Known before? |
|---|---|---|
| 18 February 2026, the oldest found | The rule (a fifth a day from the 5th business day), the contract of each month, and February | The rule, yes; the dates of February, not shown |
| 9 and 22 March | March, and April **from the 7th to the 13th** | March, its rule; April, yes |
| 25 April | April **from the 8th to the 14th,** and all the dates until December | May onwards, yes |
| 11 June, 10 July, 17 August and 28 December | The same dates; from August also those of 2027 | Yes |

- Past versions come from the Internet Archive. A version may be older than its first capture.
- The weights change with the first external price after 18:00 in New York. Text of March gives 17:30 for the change of weight and says nothing of when it is seen.
- **The two versions of April** do not agree on Good Friday. Only the 8th, 9th and 13th have a step in both, and only those count.
- The documentation says "5th to 10th business day" until July and "5th to 9th" from August. The dates did not change: the tenth was the first day with the new contract alone.

### The step known before

Curves of the [Short-Term Energy Outlook](https://www.eia.gov/outlooks/steo/) of the US Energy Information Administration (issues of January to September 2026): mean settlement of five days, by delivery month. Public domain, with [acknowledgment](https://www.eia.gov/about/copyrights_reuse.php); it takes the prices from Bloomberg and LSEG.

- **How they are read.** Each issue draws the curve in its document. The past prices of the same chart, which are known, give the scale. Worst error of that scale: 5 cents in crude and 2 in gas.
- **Check** against the five spreadsheets of past issues that were found: the step differs by 0.6 to 3.0 bp a day.
- **Wrong notes in the source:** January, February and the gas of March say 2025, and the gas of June repeats the day of May with other prices. The day of the crude chart is used.
- March ends on the 9th, a Monday. Its step of that evening comes hours after the settlement, and the one before was a Friday, which is not traded.

Expected step a day, in basis points, and unit of risk (deviation of the window in 20 earlier evenings):

| 2026 | Crude: step | Unit | Gas: step | Unit |
|---|---|---|---|---|
| February | -11 | 39 | -99 | 79 |
| March | -56 | 96 | +12 | 70 |
| April | **-173** | 142 | +58 | 67 |
| May | -91 | 122 | **+192** | 36 |
| June | -65 | 87 | +19 | 25 |
| July | -9 | 57 | -25 | 27 |
| August | -49 | 91 | +36 | 26 |
| September | -55 | 85 | +96 | 26 |

January is lost: the contracts had less than ten evenings of history. All 16 cells pass the smallest size. The mean is 65 bp and the median 55, against 12 and 27 in 2013-2023: **2026 is not an ordinary year.**

### Two sources that do not serve

- **The index of Binance.** Today `CLUSDT` and `NATGASUSDT` take 49 % of their index from `xyz` itself, 49 % from another provider and the rest from Binance's own contract ([constituents](https://fapi.binance.com/fapi/v1/constituents?symbol=CLUSDT)). Their composition in April was not found, nor their days of change.
- **Pyth** has a price for each contract, but asks for a key and its [terms](https://pyth.network/terms-of-use) do not make clear what may be done with them. The daily curves of the Energy Information Administration end in April 2024.

### Prices and costs

Four-hour candles without gaps or candles without trades: 1,616 in `CL` from 6 January and 1,525 in `NATGAS` from 21 January, until 2 October 2026. Comparison evenings: 113 and 109. Funding: 6,465 and 6,100 hours, counted and not looked at after March (note in PROTOCOL §41).

| Round trip | Crude | Gas | Cells traded | Mean step | Half of it less costs |
|---|---|---|---|---|---|
| Reduced fee, **the rule** | 4.2 bp | 5.3 bp | 16 | 65 bp | **+28 bp** |
| Three times the slippage | 4.6 bp | 6.3 bp | 14 | 73 bp | +31 bp |
| Normal fee | 20.4 bp | 21.5 bp | 10 | 93 bp | +26 bp |

Slippage was measured in the early hours of one day, never at 20:00 or 24:00 UTC. **The cost is not the problem.** Funding, always against and never in favour, is the largest part of it with the reduced fee.

### Power

2,000 made-up histories through the whole test, from comparison evenings without their mean:

| Part of the step still to come | None | A third | **Half, which decides** | Whole |
|---|---|---|---|---|
| The test sees it | 1.1 % | 29 % | **60 %** | 96 % |

| Months | 8, now | 9 | 10 | 11 | 12 | 14 | 16 |
|---|---|---|---|---|---|---|---|
| Power with half | 60 % | 72 % | 76 % | **84 %** | 88 % | 93 % | 97 % |

- **One month weighs a lot.** May has 32 % of the planted step, because of gas. Without it, the power with half is 34 %.
- **The test is strict,** 1.1 % of false findings where 5 % is allowed, because it takes the larger of two p-values. It does not change the answer. By months alone it would see half 61 % of the time. By other dates alone, 91 %, but with 7.6 % of false findings, above the limit of 5.8 %, so it would not be valid.
- **Eleven months means months like these.** Steps in 2026 were several times the usual size. In calmer months both the step and the noise are smaller, and it is not known which one shrinks more.
- October to December 2026 would make eleven, but they are the closed part. Using them to test would leave nothing to confirm with.

**What it leaves.** Nothing is said about whether the step is already in the price. What is known is its size: whoever is long of crude or gas there faces, in a change of contract, a fall or a rise of the reference of up to several per cent in five days without the market moving.

## 43. A listed fund that buys far commodity futures and sells near ones

Rules in [PROTOCOL.md](PROTOCOL.md) §43, published before its costs were looked for. 30 December 2026, documents only. **No past gain was computed or used.**

**It cannot be said that the fund covers its costs with half of the published effect, because what its index takes off is not in any public document found; it fails condition 4 of PROTOCOL §35 and the written rule, and the line is closed.** The other conditions are in the table below; the evidence was not checked, since the search stops at the first failure.

### Costs, by the year

| | Rate | Source |
|---|---|---|
| Yearly charge | 0.34 % | Key information document of this fund, 20 April 2026 |
| Trading inside the fund | 0 | The same |
| **What the index takes off** | **Not found** | See below |
| Fee of the swap | None apart | Annual report to June 2024: the bank kept nothing on top of the yearly charge |
| Buying and selling once in three years | 0.14 % | 30 bp assumed, 3 euros an order on 5,000 euros |
| **Known total** | **0.48 %** | |

- **The official cost figures leave the index out.** Another document of the fund, of 7 July 2026, says that its charges generally exclude payments related to the derivatives and "Index Replication costs". So 0.34 % is not the whole cost.
- **The rules of the index name its family and stop there.** The [technical document of December 2025](https://www.ubs.com/global/en/investment-bank/cmci.html), page 89, gives it one paragraph: the relative performance of the constant-maturity index and the Bloomberg one, rebalanced monthly, also "in a net of cost format". It gives no rate and no leverage.
- **The nearest rate is that of another index.** The same document, and [that of July 2022](https://merqube.com/documents/methodologies/UBS%20CMCI%20Technical%20Document.pdf), take 0.29 % a year from the constant-maturity index alone, without a short side or leverage.
- **Not found:** the supplement of the prospectus for this fund. Those of five sister funds were opened, and they do not give it.

### What it would leave

Assumed gain of 2 % a year times 2.5, in points a year at the fund's own volatility. **Only the first row uses known costs, and it is a ceiling. The others are examples with the rate of the other index and decide nothing.**

| Taken off by the index | Total cost | Net, two thirds (3.33 %) | Net, half (2.5 %) | Net with double costs |
|---|---|---|---|---|
| Nothing, the ceiling | 0.48 % | 2.85 % | 2.02 % | 2.37 and 1.54 % |
| 0.29 % on the long side, 2.5 times | 1.21 % | 2.13 % | 1.29 % | 0.92 and 0.09 % |
| 0.29 % on both sides, 2.5 times | 1.93 % | 1.40 % | 0.57 % | -0.53 and -1.36 % |

**It would cover them if the index took off 2.02 points or less,** and that is likely, but likely is not what the rule asks for. With the low end of the study, 1 % a year, half of the effect leaves room for 0.77 points only.

### Next to the trend fund of §41, at 10 % of volatility

| | Net, two thirds | Net, half |
|---|---|---|
| Trend fund, iMGP DBi | 5.0 % | 3.6 % |
| **This fund, at most** (volatility 23.5 %) | **1.2 %** | **0.9 %** |
| The same with 21 % and 26 % | 1.4 and 1.1 % | 1.0 and 0.8 % |

**The missing rate does not matter here: even if it were zero, this fund leaves about a quarter of what the trend fund does for the same risk.** Its document puts it in class 3 of 7, calmer than those volatilities. At 12 %, about the top of that class, it would leave 2.4 and 1.7 %, still behind. The two assumed gains come from different studies, one in units of risk and the other in points, so the comparison is rough.

### Conditions of PROTOCOL §35

| Condition | Met? |
|---|---|
| 1. Two independent studies, thirty years or more | **Not checked.** One study known by its abstract, 1986-2010, and another without its dates. Against: Irwin and others (2023) find that the cost of rolling of the funds has fallen (abstract) |
| 2. Not rejected here | **Yes.** Far against near in the same commodity was never tested |
| 3. It cannot be tested | **Yes.** With 6.95 years of life and the ceiling above, a test would see it 9 % of the time |
| 4. It pays | **No: it cannot be said** |
| 5. A small account can trade it | **Yes, by size.** One share is about 130 euros; the limit of rounding is met from about 325. No broker was checked |
| 6. The owner approves | Not asked |
| **The whole rule in writing** | **No.** The long side is fully described. How the leverage is applied, the weights without precious metals and the cost are not |

### Risks

- **Leverage.** 2.5 times on each side. A sudden shortage lifts the near contract more than the far one, and the fund loses 2.5 times the difference.
- **The bank.** One bank owns the index, is the other side of the swap and belongs to the group that manages the fund. There is collateral, in government bonds, supranational bonds and cash.
- **The dollar.** This class is not hedged. A hedged one in euros exists and was not studied.
- **The method** can be changed by the owner of the index.

**What would reopen it:** a public document with the rate and the leverage of this index. Even then the evidence would have to be checked, and it would be a complement to trend and not a substitute.

### Seen by accident

The annual report shows the gain of the fund in one year next to its costs, its key information document shows scenarios, and its monthly sheet shows past gains. They were seen after the rules were published. None is written here or used. The spreadsheets of index values were not opened.

## 44. The confirmed break in crypto: real costs and power

Rules in [PROTOCOL.md](PROTOCOL.md) §44, published before anything here was computed. `src.breaks`, 30 December 2026. **The gain of the rule in 2023-2026 was not computed or shown.**

**The line is closed without a test.** With two thirds of the effect of H39, none of 2,000 made-up histories meets every criterion. **A trade costs 0.061 R and the assumed effect is 0.047 R:** it would lose 0.015 R in each.

### Costs

19,780 signals from January 2023 to March 2026 in 73 coins, 9,967 of them longs. In 16,097 both orders fall in a minute that the archive has. Means a trade, on these:

| | After a break | Random moment, same coin and month |
|---|---|---|
| Hours open, mean and median | 16.5 and 10.9 | 17.1 and 11.7 |
| Distance to the stop, median | 2.55 % | 2.52 % |
| Fees | 9.0 bp | 9.0 bp |
| Slippage at the entry | 2.0 bp | 1.7 bp |
| Slippage at the exit | 2.5 bp | 2.4 bp |
| Funding | 0.4 bp | 0.2 bp |
| **Total** | **13.8 bp** | **13.3 bp** |
| Fees, in R | 0.042 | 0.043 |
| Slippage, in R | 0.018 | 0.017 |
| Funding, in R | 0.002 | 0.001 |
| **Total, in R** | **0.061** | **0.060** |

- **A break is hardly dearer.** Slippage is 0.29 bp more (0.16 to 0.43), most of it at the entry. In R the whole difference is 0.0003 (-0.0006 to 0.0012). The worry of H39 about the order just after a break was right in its sign and tiny in its size.
- **The median was the wrong figure anyway.** What is read in the minutes averages 1.8 times the median of each coin, after a break and at random moments alike, because some minutes are very dear: one round trip in ten pays more than 9 bp of slippage.
- **The fee alone is 0.042 R,** nine tenths of the assumed effect.

| Total cost in R, after a break | |
|---|---|
| Bitcoin, ether, the rest | 0.100, 0.077, 0.053 |
| 2023 (from 20 May), 2024, 2025, 2026 (to March) | 0.104, 0.049, 0.049, 0.056 |
| Longs, shorts | 0.068, 0.053 |

Bitcoin has the least slippage and the dearest trades: its stops are the closest, so the same fee is a larger part of the risk. Shorts are cheaper because longs paid them funding.

**The trades not measured,** 3,683, most from before 20 May 2023, take the rule of PROTOCOL §44 and cost 0.065 R. All together, the mean is 0.062 R.

### Chance of meeting every criterion

2,000 made-up histories in each row, with the noise of the same calendar of signals moved to other dates (0.2 % of the moved signals found no price):

| Effect over random entries | Net, R | Sharpe ratio | 1. Deflated Sharpe | 2. Net | 3. Advantage | 4. Drawdown | 5. Years | 5. Coins | **All** |
|---|---|---|---|---|---|---|---|---|---|
| None, without costs (check) | 0 | 0.0 | 0 % | 5.2 % | 5.3 % | 51 % | 51 % | 1 % | 0 % |
| Half, 0.035 | -0.027 | -1.2 | 0 % | 0 % | 92 % | 4 % | 5 % | 53 % | 0 % |
| **Two thirds, 0.047, which decides** | **-0.015** | **-0.7** | **0 %** | **0.3 %** | **99 %** | **16 %** | **18 %** | **79 %** | **0 %** |
| Whole, 0.070 | +0.008 | 0.4 | 0.4 % | 16 % | 100 % | 67 % | 70 % | 98 % | 0.4 % |
| 0.10 | +0.038 | 1.7 | 43 % | 89 % | 100 % | 98 % | 99 % | 100 % | 43 % |
| 0.11, the first above 50 % | +0.048 | 2.1 | 71 % | 98 % | 100 % | 99 % | 100 % | 100 % | 71 % |

- **The method holds:** without effect, the two tests reject 5.2 and 5.3 % of the histories, under the limit of 5.8 %.
- **The data are enough to see the effect, and the effect is too small to pay.** Criterion 3 would be met 99 % of the time. A test would most likely repeat what H39 said: the price goes on a little, and trading it does not pay.
- **It would take 0.11 R,** 1.6 times what H39 measured before any discount for having been chosen among 160 cells.
- The cap on open positions lets through 75 % of the wanted risk, because breaks come together in many coins.

**Three cases added after seeing the figure,** which decide nothing. With the fee as the only cost, two thirds of the effect pass 0.3 % of the time, and the whole effect 18 %. With no cost at all, two thirds pass 61 %. So neither smaller orders nor a better book would change the answer.

**Limits.** These chances are ceilings: the effect is the same in every year and coin, random entries are assumed to earn nothing before costs, and the reserved months are not counted. The noise comes from random moments; that of real breaks was not looked at, because it would give away the winners. The impact prices are for orders of 6,000 to 20,000 dollars, and at the exit they are those of
an ordinary minute's record, not of the exact second at which a stop fires.

## 45. The announced trades: markets and power

Rules in [PROTOCOL.md](PROTOCOL.md) §42 and §45. 1 January 2027. `src.announced` at commit `d267452`. **No price was opened for this section:** the counts come from the list and the power from made-up prices.

**The test can only see a large advantage: 0.46 R for each trade, 80 % of the time. One of 0.2 R would be seen 21 % of the time.**

Prices are bars of five minutes of 50 pairs of Binance's spot market and 7 of its perpetuals, January 2022 to March 2026, checked against their published SHA-256. Two names were a trap: the coin that the exchange calls NEIRO is not the one that the list calls so, and the perpetual PUMP belonged to another coin until July 2025.

| The 544 trades | |
|---|---|
| **Can be scored by what the list says** | **371, in 154 positions** |
| No price: coins of decentralised or small exchanges | 81 |
| No stop or no objective | 42 |
| Currencies, indices and commodities | 31 |
| No price on the chart | 8 |
| Stop nearer than 0.8 % | 5 |
| They end after 31 March 2026 | 4 |
| Order waiting at a price | 2 |

The market's price and the history of each coin may leave out a few more.

### Power

1,000 made-up histories of hourly prices without direction, with heavy tails and a correlation of 0.6 between coins, and the real dates, sides, stops and objectives. An advantage is added to every trade.

| What weighs the same, blocks | False alarms | 0.2 R | 0.3 R | 0.4 R | 0.5 R | 0.7 R |
|---|---|---|---|---|---|---|
| Trades, months | 9.6 % | 27 % | 50 % | 76 % | 93 % | 100 % |
| **Trades, quarters** | **5.0 %** | **21 %** | **42 %** | **66 %** | **86 %** | **100 %** |
| Positions, months | 9.8 % | 31 % | 54 % | 80 % | 94 % | 100 % |
| Positions, quarters | 7.5 % | 26 % | 48 % | 72 % | 90 % | 100 % |

- **By the rule of §45 every trade counts the same and the blocks are quarters,** the only way with 6 % of false alarms or less. Trades last up to 60 days and coins move together, so months share too much.
- The noise of the mean is 0.17 R. With independent trades it would be about half: many of them are the same bet.
- Real prices have quieter and wilder spells than these, so the validation gives the noise that counts.

## 46. A public model of candles: power and costs

Rules in [PROTOCOL.md](PROTOCOL.md) §46, published before anything here was computed. `src.candles`, 1 January 2027. **No forecast was compared with what followed, and none was made for the months of the test.**

**The test falls short: it would see the assumed effect 74 % of the time, and 80 % was required.** By its rule it is not registered.

### Noise and power

637 days from July 2024 to March 2026, with 141 coins a day on average. 5,000 made-up samples in each row, with the months of the real series after taking away their mean, which was not printed. The columns are the true rank correlation.

| Coins | Ranking that gives the noise | Error of the mean | None | 0.011 | **0.022, which decides** | 0.033, the published one |
|---|---|---|---|---|---|---|
| 150 | **Return of 1 day, the worst** | 0.0080 | 4.8 % | 24 % | **74 %** | 98 % |
| 150 | Return of 7 days | 0.0069 | 5.0 % | 29 % | 86 % | 100 % |
| 150 | Return of 28 days | 0.0071 | 4.8 % | 30 % | 83 % | 99 % |
| 150 | Volatility of 28 days | 0.0078 | 5.2 % | 30 % | 76 % | 97 % |
| 30 | Return of 1 day | 0.0093 | 4.6 % | 21 % | 62 % | 92 % |
| 30 | Return of 7 days | 0.0122 | 4.8 % | 16 % | 45 % | 74 % |
| 30 | Return of 28 days | 0.0077 | 5.3 % | 30 % | 77 % | 97 % |
| 30 | Volatility of 28 days | 0.0117 | 4.7 % | 17 % | 46 % | 77 % |

- **The method holds:** without effect it sees something 4.6 to 5.3 % of the time.
- **It is close.** Two of the four rankings pass and two do not, and the rule was that the worst one decides. Another seed gave 75 % for it.
- If the model kept the whole of its published figure, the test would see it. It is assumed that it keeps two thirds, as everywhere else (§16).

### What it would need to pay

In the 30 largest coins, the best third against the worst one, changed every day:

| | |
|---|---|
| Traded a day, when 4 would change the whole book | 2.38 (a random ranking, 2.73) |
| Fee and slippage of each order | 6.9 bp |
| **Cost a day** | **16.5 bp** |
| Gain a day before costs with a correlation of 0.022, on made-up rankings | 20.6 bp |
| **Correlation from which it pays** | **0.017** |

- **Costs do not close it.** With the assumed effect 4 bp a day would be left, before funding.
- What it trades comes from its forecasts for May and June 2024, which it may have seen in training. Only the changes of the book were read.
- 11 % of those coins are not on Hyperliquid and take the cost of the dearer ones. Their place would have to go to others.
- The published figure mixes frequencies and is for twelve candles ahead. Here it is asked of the next day only, so the same figure is an assumption.

### More months, computed after seeing that it falls short

It decides nothing. Power of the worst ranking with the same noise and more months: 75 % with one more, 77 % with two, 80 % with three, 82 % with four, 83 % with five and 86 % with six. The six months of the hold-out are not among them: they stay sealed.

## 47. The announced trades again: false alarms on real prices without direction

Rules in [PROTOCOL.md](PROTOCOL.md) §47, published before anything here was computed. `src.announced power`, 2 January 2027. **Nothing about the trades in the real market was printed.**

1,000 markets made with the real prices of the 48 coins of those trades, each with the moves of every day turned upside down or not by a coin toss, the same one for all the coins. The 349 trades keep their dates, sides and distances, in 16 quarters. In each market they are compared with 2,000 maps on other dates.

| Comparison | False alarms | 0.2 R | 0.3 R | 0.4 R | 0.5 R | 0.7 R |
|---|---|---|---|---|---|---|
| Plain mean | **8.9 %**, out | 39 % | 66 % | 86 % | 97 % | 100 % |
| **Mean over its error between quarters, chosen** | **5.1 %** | **33 %** | **61 %** | **84 %** | **96 %** | **100 %** |

- **By the rule of §47 the second one is used:** it is the only one with 6 % of false alarms or less.
- **It sees 0.38 R, 80 % of the time.** §45 promised 0.46 with made-up prices.
- The plain mean would fail if the trader chose wilder days than the others, or if moved trades shared less than real ones. Dividing by the error of each map allows for both. Which one it is was not tested.
- Bars are of four hours here and of five minutes in the score. The entry is up to four hours later.
