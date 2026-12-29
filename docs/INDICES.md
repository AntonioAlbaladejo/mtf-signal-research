# Equity indices: rules of the phase

**Date:** 23 December 2026, written before the research dataset was downloaded and before any index
hypothesis was registered or tested.

[PROTOCOL.md](PROTOCOL.md) applies to equity indices in full, except where this document replaces it:
the calendar and execution delay (§3), the hold-out (§4), costs (§5) and stability (§7), for index
hypotheses only. **The rules for crypto do
not change,** and neither does any verdict reached under them. Once the first index hypothesis is
registered, a change here is dated and applies only to later hypotheses.

**Why indices.** The crypto sample has 5.7 years. After three numbered strategies, the next one would
need a true Sharpe ratio of about 1.7 to pass 8 times in 10. A century of daily returns lowers that
to about 0.4. More years, not more ideas, are what is missing. The price is that this history is
anything but new (§1).

---

## 1. What is already known

**No held-out stretch of the past is truly unseen here.** The history of the US stock market is
among the most studied series there are. The dates of its crashes are common knowledge, its
anomalies were published decades ago, and any rule proposed today is chosen by someone who knows how
the century went. Sealing part of it would look rigorous and protect almost nothing.

What this project and related work have seen:

- **The same market in another repository.** `market-cycle-pattern-research` has used the daily
  S&P 500 since 1927 up to the present: analogues of past windows, forecasts of the following year's
  drawdown from volatility and the preceding move, tables of what followed large rises and falls,
  and a weekly forward check. None of it is a trading rule with returns net of costs, but it is
  knowledge of the same data.
- **A power calculation in this repository.** On 23 December 2026, before these rules, the four
  library files of §2, regions included, were downloaded to a temporary folder. Their returns were combined with random,
  persistent signals only, to estimate volatility, false rejections and power. No real signal was
  computed and no mean return was read. Those copies are not the research dataset.
- **The literature.** Time-series momentum was reported by Moskowitz, Ooi & Pedersen (2012), index
  futures included. Huang, Li, Wang & Zhou (2020) find little evidence of it asset by asset, and a
  performance virtually the same as that of a similar strategy that needs no predictability (abstract
  read).

Two consequences. A pass on US history is **evidence from known data,** never an independent
confirmation, and is worded that way. And protection has to come from elsewhere: few rules, taken
from published work with no fitted parameters; every trial counted (§6); other countries (§4); and
time that has not happened yet (§4).

## 2. Markets and series

| Role | Market | Series | Daily from |
|---|---|---|---|
| Research | United States | `F-F_Research_Data_Factors_daily`: Mkt-RF and RF | 1926-07-01 |
| Hold-out | Europe | `Europe_3_Factors_Daily`: Mkt-RF and RF | 1990-07 |
| Hold-out | Japan | `Japan_3_Factors_Daily`: Mkt-RF and RF | 1990-07 |
| Hold-out | Asia Pacific ex Japan | `Asia_Pacific_ex_Japan_3_Factors_Daily`: Mkt-RF and RF | 1990-07 |
| Check only, once, on 23 December 2026 | S&P 500 price index | FRED `SP500` | the last ten years |
| Check only | 3-month Treasury bill | Federal Reserve, H.15 ([DATA.md](DATA.md) §37), discount basis | as published |

The first four come from the
[Kenneth R. French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html).
Only the market and bill columns are used. The size and value columns are not read: they would be
other hypotheses.

- **The market is not the S&P 500.** The US series is the value-weighted return of all US firms listed
  on the NYSE, AMEX and NASDAQ (CRSP). It is close to the S&P 500, not equal to it, and the check
  against FRED measures how close, over ten years.
- **Regions are in US dollars,** so their returns include currency moves. A signal on them is partly
  a signal on the dollar.
- **The library rebuilds its whole history every month,** and CRSP changed its file format in January
  2025. A download can therefore differ from an earlier one in old dates.

**Snapshots.** Every download is stored as a dated copy that is never overwritten, with its source,
time, row count and SHA-256. All tests read one frozen copy. Later copies only add dates after its
last one, and differences in the common dates are reported.

### Licences

| Source | Terms on its page | Consequence |
|---|---|---|
| French library | Provided for academic colleagues; "We do not allow redistribution of the data in any form"; the permission may be rescinded | Never committed, nor any daily or monthly series derived from it. Only aggregate statistics are published |
| FRED `SP500` | Copyright of S&P Dow Jones Indices; reproduction prohibited without written permission | Never committed or plotted. Only agreement statistics are published. The code no longer downloads or reads it |
| Federal Reserve | Public domain, citation requested | Cited; not committed, like all data |

Anyone reproducing the results downloads the files from the source. If the library withdraws its
permission, the phase stops until another source is agreed.

### Considered and rejected

- **S&P 500 price index since 1927** (Yahoo, unofficial interface). It has no dividends, which for
  much of the century were a large part of the return.
- **S&P 500 total return index.** Daily only since 1988.
- **Shiller's monthly data** (since 1871, with dividends). Prices are monthly averages of daily closes,
  which smooths returns and creates persistence where there is none: a serious fault for testing trend.
- **Jordà-Schularick-Taylor** (18 countries since 1870, with total returns and bills). It is the best
  source of other countries over a long period, but it is annual, so it cannot run a monthly rule.
  Its licence is non-commercial (CC BY-NC-SA 4.0).

## 3. Returns, risk-free rate and calendar

- **Total return in excess of the bill.** Mkt-RF includes dividends. It is the return of holding the
  market financed at the bill rate, and it is what a position earns per unit of notional, before
  costs. Out of the market, the excess return is zero: cash earns the bill.
- **Risk-free rate:** the library's RF, the one-month US Treasury bill, from Ibbotson Associates to
  May 2024 and from the ICE BofA index since June 2024. Regions use the same US bill. It is not mixed
  with other rates; `DTB3` only checks its level.
- **Compounding.** Simple daily returns; the return of a period compounds them.
- **Calendar.** Sessions are the dates in the file. Closures are not gaps to fill, and Saturdays were
  sessions for part of the sample. Annualisation uses the number of sessions per calendar year in the
  sample evaluated, not √365.
- **Causality.** A signal at the close of session *t* trades at the close of *t+1* and earns from
  *t+2*. The files have no opening prices, so PROTOCOL §4's "open of the next bar" is replaced by a
  full session of delay, which is stricter. The future-invariance test stays mandatory.

## 4. Periods and hold-out

| Part | Dates | Who reads it |
|---|---|---|
| **Research** | United States, 1926-07-01 to 2026-03-31 | Every registered test |
| **Hold-out 1: other countries** | Europe, Japan and Asia Pacific ex Japan, all dates | Once per hypothesis family, only after every criterion passes on the United States |
| **Quarantine** | United States from 2026-04-01 until registration | Nobody as evidence. Only as the warm-up of a forward signal |
| **Hold-out 2: the future** | All markets, from the first full month after the hypothesis is registered | Forward tracking (below) |

**Why this split:**

- **The research period ends with crypto's.** The two markets move together, so an index result
  computed over April to September 2026 would reveal something about the sealed crypto hold-out. The
  cost is a few months out of a century.
- **No US decade is sealed.** It would take power away and, as §1 says, protect little.
- **Other countries are the best past data available,** not a clean sample. Their history is also
  published, they overlap with the US in 1990-2026, and world markets fall together. A rule that
  works in the US in 2008 will probably work in Europe in 2008. They can reject a rule that is
  peculiar to the US; they cannot confirm one on their own.
- **Only the future is unseen, and it is slow.** At one-sided 5 % and 80 % power, a true Sharpe ratio
  of 0.5 needs about 25 years, and 0.3 about 69. Forward data can expose a broken implementation or a
  collapse; it will not prove a modest advantage within any useful time. This is said now so
  that a good first year is not read as proof.

**Structural reads are allowed** on every part, as in PROTOCOL §3: dates, coverage, duplicates,
missing codes, isolated jumps and agreement between sources. No mean return, cumulative return or
price chart is printed for any part, research included, until a registered test runs.

**Validation and power** use synthetic data, or US research returns combined with random signals. They
do not use the regions again.

**Exception, 26 December 2026.** For the published effects in stocks, the noise of differences between
portfolios of those regions was measured, with the mean taken away first (PROTOCOL §21, DATA §23).

**Loader.** Research code reads through a loader that serves the research period only. Hold-out 1
opens by naming the hypothesis. The access is logged, and a second one by the same family is refused.
Index and crypto hold-outs are counted separately: opening one neither spends nor opens the other.

## 5. Trading costs by era

One-way cost, as a percentage of the notional traded. It is charged on every change of position, the
resizing of an open one included, to the strategy and to its benchmark alike.

| Period | One-way cost | Basis |
|---|---|---|
| 1926-1929 | 0.60 % | Jones |
| 1930-1934 | 1.40 % | Jones; the peak is 1932 |
| 1935-1952 | 1.20 % | Jones |
| 1953-1975 | 1.30 % | Jones; fixed commissions, abolished in May 1975 |
| 1976-1982 | 1.05 % | Jones |
| 1983-1990 | 0.65 % | Jones |
| 1991-1995 | 0.50 % | Jones |
| 1996-2000 | 0.35 % | Jones |
| 2001-2009 | 0.20 % | Assumption |
| 2010 onwards | 0.10 % | Assumption; covers the standard fee of §8 plus its spread |

- **Source.** Jones (2002),
  [A Century of Stock Market Liquidity and Trading Costs](https://business.columbia.edu/sites/default/files-efs/pubfiles/4048/A%20century%20of%20Market%20Liquidity%20and%20Trading%20Costs.pdf):
  half the quoted spread on Dow Jones stocks plus the average NYSE commission. Its average for
  1925-2000 is 0.84 %. The annual values were read by eye from its Figure 4, and each row is rounded
  up from the highest year it contains.
- **After 2000 there is no source,** only a deliberately high assumption for a fund or a future.
- **Regions** pay twice the US figure of the same date. This is also an assumption.
- **Before index funds and futures existed, this was not a trade.** Nobody could leave the whole
  market with one order in 1930. Early results describe the behaviour of returns under a plausible
  cost, not a record that could have been earned.
- **Always reported as well,** deciding nothing: results with every cost doubled, and with 0.10 %
  throughout.

## 6. Trials

**The strategy count continues from crypto.** H6.b, H7 and H8 were numbers 1, 2 and 3, so **the next
strategy is number 4,** in whatever market it runs. Restarting would lower the bar just by moving to
another market.

| Strategy trial | 4 | 5 | 6 | 7 |
|---|---|---|---|---|
| E(N), expected best of N without skill | 1.05 | 1.19 | 1.30 | 1.39 |
| z required | 2.70 | 2.83 | 2.94 | 3.03 |

Validations are logged but are not trials. Hold-outs do not add a trial: they can only reject. The
count covers this project's trials, not those of a century of published research, so even a corrected
result is optimistic.

## 7. Criteria

Each hypothesis fixes its rule, null, metric and figures in [HYPOTHESES.md](HYPOTHESES.md). They can be
stricter than these, never looser.

**The benchmark is constant exposure, not zero.** Stocks rose over the century, so any rule that is
usually long makes money. A timing rule is judged by its net return minus that of the same sizing rule
held at a constant exposure equal to the rule's average. That average uses the whole sample; it
defines the comparison and is not a tradable portfolio.

**Before the test,** and without the real signal:

1. **Validity.** On random signals as persistent as the real one, each significance test rejects at
   most 6 % of the time at a nominal 5 %. The horizon of the variance correction and the length of the
   blocks must cover the time the rule holds a position; H7 failed for ignoring this. If the
   validation fails, the hypothesis does not run.
2. **Power,** stated for true Sharpe ratios of 0.2, 0.3 and 0.4 over the benchmark, together with the
   size that published work makes plausible and its source. If the power at that size is below 50 %,
   the entry says that a rejection will not be informative.

**Confirmation on the United States.** All of the following, on net returns over the benchmark:

1. The Deflated Sharpe Ratio, with the trial number of §6, exceeds 0.95.
2. A second test, valid for long-lasting positions and named in the entry, gives a one-sided p-value
   below 0.05.
3. **Eras:** the mean is positive in at least 3 of 4, and **the last must be one of them**: 1926-1949,
   1950-1974, 1975-1999 and 2000-2026. This replaces the rule on complete years.
4. **No single decade carries it:** the mean stays positive when each calendar decade is left out in
   turn. This replaces the rule on assets, since there is only one.
5. A minimum number of position changes and a maximum drawdown, both set in the entry. The drawdown
   limit accounts for the length of the sample, because the worst fall of a century is deeper than
   that of five years.

**Confirmation on other countries,** once, after the above: the net mean over the benchmark is
positive for the three regions combined at equal risk, and in at least 2 of the 3 separately. This is
a check of sign: a useless rule would pass it almost half of the time.

**Why eras and not years.** With a true Sharpe ratio of 0.3, any one year is negative about 38 % of the
time, so counting years would mostly measure luck. If returns were independent and normal, criterion
3 would be passed 93 % of the time with a Sharpe ratio of 0.3 and 25 % with zero. This was decided
knowing that H6.b and H8 failed the rule on years in crypto. It does not reopen them: the rule stays
in force there.

**What a pass allows.** Paper trading, under its own dated entry in [PAPER.md](PAPER.md). It is
described as "consistent with a century of known data and with other countries", not as proven. No
capital follows from the backtest alone (FOUNDATIONS D-02).

**What a failure means.** It is reported, with no variants to rescue it.

## 8. What would be traded today

**The S&P 500 perpetual on Hyperliquid,** `xyz:SP500`, listed on 18 March 2026 under a licence from
S&P Dow Jones Indices. It keeps the venue of the project (D-04). From its
[documentation](https://docs.trade.xyz/perpetuals), read on 23 December 2026:

| Item | Value |
|---|---|
| Reference | The S&P 500 spot index in the cash session; outside it, index futures discounted to spot |
| Taker fee, base tier | 0.090 % standard; 0.009 % in "growth mode". Whether this contract has it was not documented, so the standard fee is assumed. The public metadata of the venue, read on 29 December 2026, show it on, last changed on 18 March 2026. It can be withdrawn |
| Funding | Hourly, half of the venue's usual formula. When price and index agree, a long pays about 5.5 % a year |
| Dividends | Not mentioned. The index does not include them, so a long is assumed not to receive them |

- **It earns less than the research series.** A long receives the price return minus funding; the
  research series is the total return minus the bill. The gap is the dividend yield plus the
  difference between funding and the bill. It largely cancels in a comparison between two portfolios
  with the same average exposure, but not in the return of an account. Any proposal to trade reports
  the return after this gap.
- **It has nine months of history,** too few to model its funding or its behaviour in a crisis.
- **It is a third-party market** (HIP-3), with the risk of its operator and its oracle on top of the
  venue's. Eligibility is checked before phase 6 (FOUNDATIONS §9).
- **Regions.** There is a Japanese index perpetual, with little volume, and no European one was found.
  The regions serve as evidence, not as markets to trade.
- **Alternatives** if the perpetual proves unsuitable: an index future or a fund. Choosing one would
  need its own costs, dated before use.

## 9. Order of work

1. These rules, published.
2. Download, quality report and sealed loader. Nothing about returns is printed.
3. A draft of the first hypothesis, with validity and power measured on random signals. It is
   registered only if approved, in its own commit, before its test runs.

## 10. Amendment of 25 December 2026: trading at the close, for one portfolio

Written before the portfolio of FOUNDATIONS D-17 is registered and before any return of its pieces is read. It applies to that
portfolio only. Everything else keeps §3.

**What changes.** §3 makes a signal known at the close of session *t* wait until the close of *t+1*, because the files have no
other price. The rebalancing piece now trades **between 16:00 and 16:15 New York time on the day of the signal,** and earns from the
next session. In the data, its position is set at the close of *t*.

**Why a full session is the wrong delay for it.** The published effect is the pressure of the next day. The position keeps a
correlation of only 0.47 with that of the session before, so a day later it is mostly another position.

**Why minutes are realistic.** Measured from 1997 to February 2023, or from 2011 where minutes are needed, without computing any gain:

| Question | Answer |
|---|---|
| Is there a market? | The E-mini S&P 500 trades without a break until 16:15, with a spread of one tick at any hour ([DATA.md](DATA.md) §10). Treasury notes trade in New York until 17:30, with spreads that widen from 16:30 ([Fleming, 1997](https://www.newyorkfed.org/medialibrary/media/research/epr/97v03n2/9707flem.pdf)). Their future now trades until 17:00 |
| Is there time to decide? | The position computed with the price of 15:45 has a correlation of 0.99 with the one of the close; with that of 15:30, 0.98 |
| How far does price move first? | From 16:00 to 16:10, a standard deviation of 11 bp, against 115 bp for a day |
| Does the yield, taken at 15:30, leak the future? | A little. The bond's move from 15:30 to 16:00 is booked as earned although the position came after it. Given how stocks and bonds moved together, this is estimated to cost the piece 0.2 to 0.5 % a year until 2020 and **flatters it by about 0.1 % from 2021**, when the correlation turned positive |

The authors report largely the same results with prices of 15:30 instead of the close
([version of December 2025](https://afajof.org/management/viewp.php?n=144452), footnote 27).

**What it requires.** The entry that registers the portfolio must include, as conditions to pass and not as information:

1. From 2011, the net result stays positive with the stock leg filled at the price of 16:10.
2. From 2011, it stays positive with the position decided at the price of 15:30, the hour of the yield. This removes the
   overlap above, and it applies to the hold-out too, where the correlation may flatter the piece.

The result with a full session of delay is also reported, and decides nothing.

**VIX futures keep the full session.** Their signal needs the settlement price and the closing index, both known only when the
regular session is over. The delay costs them less: the correlation with the position of the session before is 0.74.

**Costs** are those of DATA §10 instead of §5, as §8 foresaw for a future. **Dates:** research ends on 17 February 2023, and August
2023 to May 2026 is sealed for the whole portfolio. April and May 2026 are also inside the crypto hold-out and the quarantine
of §4: opening them would say something about both, and the report must say so.

**Trial.** The portfolio is one strategy, number 8: E(8) is 1.46 and the z required, 3.10.
