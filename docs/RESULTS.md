# Results

**Phase 3.** The outcome of each pre-registered test, as logged in `research/trials.jsonl`.

An effect is the forward return after an event minus its matched baseline (by default, the mean
of the same symbol and R0 cell), in ATR units and in the predicted direction: positive means the
signal works as the hypothesis says. Intervals are 95 % calendar-month block bootstrap intervals,
and p-values are one-sided in the predicted direction (ENGINE.md §5). Where a hypothesis uses
another baseline or a two-sided test (H3, H4), its section says so. "Years" counts the complete
years, out of five (2021 to 2025), whose mean has the sign of the effect; "assets" is the same
share over symbols. Stability requires two thirds of each (PROTOCOL §7).

---

## H1: TD Sequential

**Run:** 27 October 2026, commit `254ce82`, clean tree. Data from July 2020 to the hold-out, 69
symbols. The hold-out was not opened. A first run on 26 October (`e6fba0c`) drew its bootstrap
blocks in an order that the seed did not fix (ENGINE.md §6). Its effects and stability are
identical; its intervals and p-values differ by Monte Carlo noise, at most 0.03 in a p-value, and
its verdict is the same.

**Verdict: rejected in all 54 cells.** No cell survives the FDR control at q = 0.05. The smallest
p-value, 0.0025, would have needed to be below 0.0009, the Benjamini-Hochberg threshold for the
first of 54.

| Timeframe | Signal | Side | n | Horizons (bars) | Effect [95 % interval] · p | | | Years | Assets |
|---|---|---|---|---|---|---|---|---|---|
| 1h | Setup 9 | buy | 5,082 | 4, 12, 24 | -0.01 [-0.07, +0.06] · 0.626 | -0.11 [-0.23, +0.01] · 0.967 | -0.01 [-0.18, +0.16] · 0.559 | 2/4/1 | 0.49/0.55/0.43 |
| 1h | Setup 9 | sell | 5,133 | 4, 12, 24 | +0.00 [-0.05, +0.06] · 0.456 | -0.08 [-0.18, +0.03] · 0.929 | -0.06 [-0.24, +0.12] · 0.749 | 3/5/2 | 0.51/0.56/0.43 |
| 1h | Perfected setup 9 | buy | 3,459 | 4, 12, 24 | +0.02 [-0.05, +0.10] · 0.286 | -0.10 [-0.24, +0.04] · 0.928 | +0.03 [-0.16, +0.21] · 0.389 | 4/3/4 | 0.58/0.57/0.60 |
| 1h | Perfected setup 9 | sell | 3,679 | 4, 12, 24 | +0.02 [-0.05, +0.08] · 0.296 | -0.08 [-0.19, +0.03] · 0.908 | -0.04 [-0.22, +0.13] · 0.666 | 3/4/3 | 0.66/0.52/0.45 |
| 1h | Countdown 13 | buy | 1,638 | 4, 12, 24 | -0.11 [-0.19, -0.03] · 0.994 | -0.25 [-0.42, -0.08] · 0.998 | -0.16 [-0.43, +0.11] · 0.881 | 5/5/4 | 0.61/0.65/0.55 |
| 1h | Countdown 13 | sell | 1,615 | 4, 12, 24 | -0.01 [-0.11, +0.07] · 0.623 | -0.08 [-0.26, +0.08] · 0.831 | +0.01 [-0.23, +0.25] · 0.470 | 3/3/2 | 0.41/0.52/0.55 |
| 4h | Setup 9 | buy | 1,346 | 3, 6, 12 | -0.02 [-0.12, +0.08] · 0.670 | -0.05 [-0.21, +0.09] · 0.756 | -0.13 [-0.39, +0.10] · 0.863 | 3/4/4 | 0.44/0.47/0.56 |
| 4h | Setup 9 | sell | 1,331 | 3, 6, 12 | -0.08 [-0.17, -0.00] · 0.963 | -0.02 [-0.15, +0.11] · 0.625 | -0.05 [-0.23, +0.14] · 0.710 | 3/3/4 | 0.56/0.51/0.41 |
| 4h | Perfected setup 9 | buy | 935 | 3, 6, 12 | -0.07 [-0.19, +0.05] · 0.883 | -0.05 [-0.23, +0.11] · 0.726 | -0.07 [-0.33, +0.17] · 0.705 | 3/4/3 | 0.46/0.49/0.51 |
| 4h | Perfected setup 9 | sell | 942 | 3, 6, 12 | -0.10 [-0.19, -0.01] · 0.979 | -0.11 [-0.25, +0.04] · 0.923 | -0.21 [-0.39, -0.01] · 0.980 | 4/3/4 | 0.53/0.48/0.58 |
| 4h | Countdown 13 | buy | 455 | 3, 6, 12 | -0.01 [-0.14, +0.14] · 0.540 | +0.02 [-0.16, +0.22] · 0.402 | +0.08 [-0.17, +0.35] · 0.278 | 3/2/3 | 0.51/0.58/0.64 |
| 4h | Countdown 13 | sell | 395 | 3, 6, 12 | -0.00 [-0.17, +0.19] · 0.522 | +0.01 [-0.22, +0.25] · 0.494 | -0.19 [-0.52, +0.19] · 0.860 | 3/2/4 | 0.40/0.42/0.60 |
| 1d | Setup 9 | buy | 262 | 1, 3, 5 | +0.11 [+0.02, +0.20] · 0.013 | +0.16 [-0.04, +0.38] · 0.070 | +0.29 [+0.10, +0.50] · 0.002 | 4/5/5 | 0.65/0.58/0.65 |
| 1d | Setup 9 | sell | 211 | 1, 3, 5 | -0.01 [-0.14, +0.12] · 0.571 | -0.00 [-0.27, +0.26] · 0.497 | -0.17 [-0.56, +0.16] · 0.816 | 3/3/2 | 0.59/0.51/0.61 |
| 1d | Perfected setup 9 | buy | 179 | 1, 3, 5 | +0.10 [+0.01, +0.21] · 0.030 | +0.24 [+0.03, +0.51] · 0.032 | +0.33 [+0.12, +0.54] · 0.002 | 4/3/4 | 0.60/0.58/0.67 |
| 1d | Perfected setup 9 | sell | 158 | 1, 3, 5 | -0.05 [-0.18, +0.10] · 0.759 | -0.05 [-0.32, +0.25] · 0.668 | -0.19 [-0.63, +0.19] · 0.827 | 3/3/3 | 0.61/0.56/0.58 |
| 1d | Countdown 13 | buy | 63 | 1, 3, 5 | -0.04 [-0.20, +0.09] · 0.683 | +0.03 [-0.25, +0.26] · 0.407 | -0.01 [-0.37, +0.29] · 0.534 | 4/3/4 | 0.48/0.59/0.52 |
| 1d | Countdown 13 | sell | 63 | 1, 3, 5 | +0.08 [-0.10, +0.24] · 0.171 | +0.14 [-0.27, +0.52] · 0.248 | +0.11 [-0.40, +0.65] · 0.347 | 2/3/3 | 0.64/0.48/0.56 |

**What stands out.** These are descriptive observations, not findings: none of them was tested
as stated here.

- **Daily buy setups** are the closest to the hypothesis: +0.10 to +0.33 ATR, with p-values of
  0.0025 to 0.033 taken alone. They fail the FDR control, and their share of assets with the same
  sign (0.58 to 0.67) is at or below the stability bar. In the breakdown by asset, the 5-day effect
  of a setup 9 is +0.70 ATR on BTC (interval +0.06 to +1.35) and +0.76 on ETH (+0.32 to +1.34),
  over 24 and 20 events.
- **Intraday signals point the other way.** After a 1h buy countdown 13, price underperforms its
  baseline by 0.11 and 0.25 ATR over 4 and 12 bars, with intervals that exclude zero and the same
  sign in all five years. 4h perfected sell setups behave the same way (−0.10 and −0.21 ATR over
  3 and 12 bars). On these timeframes, price tends to continue after a TD exhaustion signal rather
  than reverse. The test was one-sided, so this is not a result: a continuation hypothesis would
  be new, informed by these data, and would need data not used here.
- **The hold-out is short for effects of this size.** Six months hold about 23 daily buy setups
  and 140 hourly buy countdowns, so an effect of 0.3 ATR could not be confirmed there on its own.

---

## H2: Fibonacci retracements

**Run:** 27 October 2026, commit `73bf3d6`, clean tree. Data from July 2020 to the hold-out. H2a
counts the retracements of the 105 universe symbols while they are in the universe; H2b uses the
event-study candidates (69 symbols). The hold-out was not opened.

### H2a: where retracements stop

**Verdict: rejected in all 12 cells.** Retracements are no denser within 0.02 of 0.382, 0.5 and
0.618 than in the windows beside them. Excesses are in percentage points of all retracements; the
net excess subtracts the mean excess of 20 synthetic series run through the same ZigZag, and p is
the larger of the two nulls' p-values. Every interval contains zero and the smallest p-value is
0.17. The ZigZag itself adds almost nothing at these levels: at most +0.08 points.

| Timeframe | k | Level | Retracements | Share in window | Excess | Synthetic | Net excess [95 % interval] · p | Years | Assets |
|---|---|---|---|---|---|---|---|---|---|
| 1h | 2 | 0.382 | 53,656 | 2.2 % | +0.09 | +0.06 | +0.03 [-0.13, +0.20] · 0.333 | 3/5 | 0.49 |
| 1h | 2 | 0.5 | 53,656 | 2.9 % | +0.01 | +0.01 | -0.01 [-0.18, +0.16] · 0.537 | 2/5 | 0.52 |
| 1h | 2 | 0.618 | 53,656 | 3.3 % | +0.06 | +0.03 | +0.03 [-0.15, +0.22] · 0.369 | 3/5 | 0.53 |
| 1h | 3 | 0.382 | 23,155 | 2.1 % | +0.03 | +0.03 | +0.00 [-0.24, +0.24] · 0.497 | 2/5 | 0.41 |
| 1h | 3 | 0.5 | 23,155 | 2.9 % | -0.04 | +0.07 | -0.10 [-0.39, +0.20] · 0.754 | 3/5 | 0.58 |
| 1h | 3 | 0.618 | 23,155 | 3.2 % | -0.22 | -0.01 | -0.21 [-0.47, +0.06] · 0.945 | 3/5 | 0.52 |
| 4h | 2 | 0.382 | 13,161 | 2.2 % | -0.02 | -0.00 | -0.02 [-0.27, +0.23] · 0.545 | 3/5 | 0.43 |
| 4h | 2 | 0.5 | 13,161 | 2.9 % | -0.08 | +0.06 | -0.14 [-0.50, +0.24] · 0.771 | 3/5 | 0.61 |
| 4h | 2 | 0.618 | 13,161 | 3.6 % | +0.20 | +0.00 | +0.19 [-0.21, +0.58] · 0.168 | 4/5 | 0.44 |
| 4h | 3 | 0.382 | 5,735 | 2.4 % | +0.22 | +0.06 | +0.16 [-0.30, +0.64] · 0.272 | 4/5 | 0.37 |
| 4h | 3 | 0.5 | 5,735 | 3.5 % | +0.26 | +0.08 | +0.18 [-0.29, +0.65] · 0.236 | 4/5 | 0.33 |
| 4h | 3 | 0.618 | 5,735 | 3.2 % | -0.24 | +0.01 | -0.25 [-0.80, +0.28] · 0.801 | 3/5 | 0.71 |

### H2b: does a touch anticipate continuation?

**Verdict: rejected in all 12 cells.** Two cells survive the FDR control, both at 1h and 12 bars:
Fibonacci touches beat control touches by 0.015 ATR with k = 2 (p = 0.0005) and by 0.023 ATR with
k = 3 (p = 0.0035). Both fail the rest of the criterion. The Fibonacci touches return 2.9 and
3.5 bps gross in the trade's direction, far below the economic threshold, and the gap has the
same sign in only 54 % and 62 % of assets.

| Timeframe | k | Horizon | Touches, Fibonacci / control | Difference [95 % interval] · p | Fibonacci vs baseline | Control vs baseline | Fibonacci gross, bps | Years | Assets |
|---|---|---|---|---|---|---|---|---|---|
| 1h | 2 | 4 | 65,267 / 57,661 | +0.005 [-0.003, +0.013] · 0.0940 | -0.004 | -0.009 | +3.2 | 3/5 | 0.55 |
| 1h | 2 | 12 | 65,243 / 57,637 | +0.015 [+0.005, +0.025] · 0.0005 **FDR** | -0.029 | -0.044 | +2.9 | 4/5 | 0.54 |
| 1h | 2 | 24 | 65,220 / 57,616 | +0.004 [-0.011, +0.018] · 0.2989 | -0.049 | -0.052 | +4.0 | 2/5 | 0.48 |
| 1h | 3 | 4 | 29,800 / 25,851 | +0.013 [+0.002, +0.025] · 0.0155 | +0.017 | +0.003 | +8.2 | 4/5 | 0.54 |
| 1h | 3 | 12 | 29,779 / 25,831 | +0.023 [+0.005, +0.040] · 0.0035 **FDR** | -0.031 | -0.054 | +3.5 | 5/5 | 0.62 |
| 1h | 3 | 24 | 29,763 / 25,816 | -0.000 [-0.029, +0.029] · 0.5142 | -0.091 | -0.091 | +1.2 | 3/5 | 0.46 |
| 4h | 2 | 3 | 15,712 / 13,538 | +0.004 [-0.009, +0.017] · 0.2664 | -0.020 | -0.024 | -3.1 | 3/5 | 0.50 |
| 4h | 2 | 6 | 15,697 / 13,525 | -0.003 [-0.025, +0.017] · 0.6062 | -0.023 | -0.020 | +4.4 | 3/5 | 0.51 |
| 4h | 2 | 12 | 15,682 / 13,512 | +0.002 [-0.022, +0.025] · 0.4278 | -0.044 | -0.046 | +4.6 | 2/5 | 0.53 |
| 4h | 3 | 3 | 6,964 / 5,722 | +0.003 [-0.020, +0.026] · 0.4088 | -0.018 | -0.020 | -4.5 | 2/5 | 0.47 |
| 4h | 3 | 6 | 6,964 / 5,722 | -0.007 [-0.040, +0.028] · 0.6747 | -0.010 | -0.003 | +4.6 | 4/5 | 0.49 |
| 4h | 3 | 12 | 6,950 / 5,711 | +0.015 [-0.026, +0.059] · 0.2334 | -0.028 | -0.043 | +2.2 | 2/5 | 0.51 |

Effects are in ATR units. "Difference" is Fibonacci touches minus control touches, both measured
against their matched baseline, which the next two columns give separately.

**What stands out.** These are descriptive observations, not findings.

- **Touching a level is a poor entry.** In 11 of 12 cells, both kinds of touch return less than
  the matched baseline: buying a pullback in an up-trending regime, or selling a bounce in a
  down-trending one, does worse than a random entry in the same regime. At 1h this reaches −0.05
  to −0.09 ATR over 24 bars, and it matches the intraday continuation seen in H1.
- **The gap may be depth, not Fibonacci.** The control levels are deeper on average (0.567
  against 0.5), as noted when H2 was pre-registered. By pairs, at 1h and 12 bars, 0.382 beats 0.45
  by 0.03 to 0.04 ATR and 0.618 beats 0.70 by 0.02, but 0.5 and 0.55 are even (−0.007 and +0.001).
- **The gap is small.** 0.015 to 0.023 ATR is 2 to 3 bps at the median 1h ATR (1.3 %), against
  round-trip costs of about 12 bps.

---

## H3: RSI as a confirmation

**Run:** 29 October 2026, commit `5588c6b`, clean tree. Data from July 2020 to the hold-out, 69
symbols. The hold-out was not opened.

**Verdict: rejected in all 24 cells of H3.0 and all 18 of H3.1.** No slope survives the FDR
control at q = 0.05. The smallest p-values, 0.0055 in H3.0 and 0.0075 in H3.1, both for 1h
Fibonacci touches over 4 bars, would have needed to be below 0.0021 and 0.0028, the
Benjamini-Hochberg thresholds for the first of 24 and of 18. No cell is inconclusive: the standard
deviation of s ranges from 7.4 to 11.3 RSI points. H3.2, the hard veto, was to be evaluated only
after a positive slope, so it was not run.

Unlike those of H1 and H2, these p-values are two-sided. With s = 50 − RSI for longs and
RSI − 50 for shorts, a positive slope supports the mean-reversion reading of RSI and a negative
one the momentum reading. The slope is that of the event-minus-baseline return, in ATR units, per
10 points of s, with both demeaned within each R0 cell. "Years" and "assets" count the slopes,
computed on the same within-cell values, that have the sign of the pooled one.

### H3.0: RSI of the event's timeframe

| Timeframe | Event | n | SD of s | Horizons (bars) | Slope per 10 RSI points [95 % interval] · p | | | Years | Assets |
|---|---|---|---|---|---|---|---|---|---|
| 1h | Setup 9 | 10,215 | 8.7 | 4, 12, 24 | +0.007 [-0.040, +0.054] · 0.7541 | -0.047 [-0.132, +0.032] · 0.2504 | -0.004 [-0.113, +0.100] · 0.9325 | 3/5/3 | 0.53/0.49/0.41 |
| 1h | Countdown 13 | 3,253 | 7.7 | 4, 12, 24 | +0.009 [-0.055, +0.077] · 0.7841 | -0.018 [-0.148, +0.097] · 0.7646 | +0.179 [-0.001, +0.347] · 0.0450 | 3/3/4 | 0.48/0.55/0.59 |
| 1h | Fibonacci touch | 43,393 | 9.2 | 4, 12, 24 | -0.028 [-0.048, -0.009] · 0.0055 | -0.051 [-0.098, -0.007] · 0.0265 | -0.053 [-0.130, +0.019] · 0.1634 | 5/4/4 | 0.54/0.46/0.46 |
| 4h | Setup 9 | 2,677 | 8.4 | 3, 6, 12 | +0.015 [-0.046, +0.076] · 0.6097 | +0.001 [-0.117, +0.113] · 0.9905 | -0.101 [-0.280, +0.072] · 0.2449 | 4/3/3 | 0.57/0.54/0.48 |
| 4h | Countdown 13 | 850 | 7.4 | 3, 6, 12 | +0.069 [-0.071, +0.214] · 0.3428 | +0.033 [-0.141, +0.210] · 0.7226 | +0.028 [-0.220, +0.270] · 0.8276 | 3/2/2 | 0.54/0.51/0.46 |
| 4h | Fibonacci touch | 10,825 | 8.8 | 3, 6, 12 | -0.028 [-0.065, +0.010] · 0.1474 | -0.039 [-0.095, +0.014] · 0.1644 | -0.085 [-0.186, +0.012] · 0.0935 | 4/4/5 | 0.50/0.51/0.49 |
| 1d | Setup 9 | 473 | 8.8 | 1, 3, 5 | -0.030 [-0.112, +0.052] · 0.4633 | +0.008 [-0.149, +0.181] · 0.9280 | -0.049 [-0.288, +0.189] · 0.6897 | 4/4/2 | 0.43/0.58/0.42 |
| 1d | Countdown 13 | 126 | 8.0 | 1, 3, 5 | +0.115 [-0.057, +0.276] · 0.1619 | +0.075 [-0.228, +0.365] · 0.6172 | -0.039 [-0.409, +0.273] · 0.8311 | 4/2/2 | 0.55/0.53/0.50 |

### H3.1: RSI of the next timeframe up

The 4h RSI for 1h events and the 1d RSI for 4h events, as of the event's close.

| Timeframe | Event | n | SD of s | Horizons (bars) | Slope per 10 RSI points [95 % interval] · p | | | Years | Assets |
|---|---|---|---|---|---|---|---|---|---|
| 1h | Setup 9 | 10,215 | 10.9 | 4, 12, 24 | -0.014 [-0.045, +0.015] · 0.3608 | -0.056 [-0.114, +0.002] · 0.0555 | -0.007 [-0.106, +0.091] · 0.8866 | 3/4/4 | 0.51/0.54/0.43 |
| 1h | Countdown 13 | 3,253 | 8.9 | 4, 12, 24 | +0.020 [-0.037, +0.080] · 0.4783 | -0.025 [-0.148, +0.097] · 0.6762 | +0.115 [-0.076, +0.297] · 0.2169 | 3/3/4 | 0.48/0.55/0.58 |
| 1h | Fibonacci touch | 43,393 | 10.5 | 4, 12, 24 | -0.030 [-0.051, -0.008] · 0.0075 | -0.058 [-0.101, -0.013] · 0.0100 | -0.077 [-0.152, -0.002] · 0.0430 | 4/4/4 | 0.58/0.62/0.54 |
| 4h | Setup 9 | 2,677 | 11.3 | 3, 6, 12 | +0.038 [-0.009, +0.087] · 0.1109 | +0.015 [-0.059, +0.084] · 0.6827 | -0.039 [-0.144, +0.065] · 0.4733 | 4/3/3 | 0.58/0.63/0.49 |
| 4h | Countdown 13 | 850 | 9.6 | 3, 6, 12 | +0.002 [-0.109, +0.114] · 0.9700 | +0.004 [-0.134, +0.147] · 0.9580 | -0.011 [-0.231, +0.195] · 0.9305 | 2/2/3 | 0.61/0.56/0.49 |
| 4h | Fibonacci touch | 10,825 | 7.7 | 3, 6, 12 | +0.003 [-0.029, +0.040] · 0.8551 | -0.020 [-0.076, +0.038] · 0.4783 | +0.001 [-0.079, +0.093] · 0.9790 | 3/3/4 | 0.59/0.37/0.65 |

### Zones

The mean event-minus-baseline return in each zone of s, at the three horizons of the row:
supportive (s > 20, that is, RSI below 30 for a long and above 70 for a short), neutral, and
opposing (s < −20). Unlike the slope, these means are not demeaned within R0 cells, so they mix
regimes.

**H3.0**

| Timeframe | Event | Supportive: n · effect | Neutral: n · effect | Opposing: n · effect |
|---|---|---|---|---|
| 1h | Setup 9 | 2,461 · -0.02 / -0.21 / -0.05 | 7,754 · +0.00 / -0.06 / -0.03 | 0 |
| 1h | Countdown 13 | 739 · -0.02 / -0.16 / +0.12 | 2,514 · -0.07 / -0.17 / -0.13 | 0 |
| 1h | Fibonacci touch | 638 · -0.08 / -0.14 / -0.05 | 41,842 · +0.01 / -0.01 / -0.03 | 913 · +0.00 / +0.05 / +0.05 |
| 4h | Setup 9 | 694 · -0.05 / -0.12 / -0.31 | 1,983 · -0.05 / -0.01 / -0.01 | 0 |
| 4h | Countdown 13 | 184 · +0.04 / +0.10 / +0.04 | 666 · -0.02 / -0.01 / -0.06 | 0 |
| 4h | Fibonacci touch | 35 · -0.04 / -0.19 / +0.39 | 10,397 · -0.03 / -0.04 / -0.07 | 393 · +0.08 / +0.21 / +0.32 |
| 1d | Setup 9 | 118 · -0.04 / +0.02 / -0.04 | 355 · +0.09 / +0.11 / +0.13 | 0 |
| 1d | Countdown 13 | 30 · +0.28 / +0.38 / +0.28 | 96 · -0.06 / -0.01 / -0.02 | 0 |

**H3.1**

| Timeframe | Event | Supportive: n · effect | Neutral: n · effect | Opposing: n · effect |
|---|---|---|---|---|
| 1h | Setup 9 | 1,325 · +0.01 / -0.19 / +0.17 | 8,844 · -0.01 / -0.08 / -0.07 | 46 · +0.06 / -0.11 / +0.11 |
| 1h | Countdown 13 | 530 · -0.05 / -0.18 / +0.18 | 2,722 · -0.06 / -0.17 / -0.13 | 1 · +0.17 / +0.29 / +0.35 |
| 1h | Fibonacci touch | 145 · -0.14 / +0.11 / +0.23 | 38,944 · -0.00 / -0.02 / -0.04 | 4,304 · +0.07 / +0.10 / +0.10 |
| 4h | Setup 9 | 237 · +0.04 / +0.05 / -0.09 | 2,410 · -0.06 / -0.04 / -0.10 | 30 · -0.09 / -0.23 / +0.21 |
| 4h | Countdown 13 | 114 · -0.03 / -0.04 / -0.18 | 736 · -0.00 / +0.03 / -0.02 | 0 |
| 4h | Fibonacci touch | 0 | 9,439 · -0.03 / -0.04 / -0.08 | 1,386 · -0.03 / +0.06 / +0.08 |

**What stands out.** These are descriptive observations, not findings.

- **Where RSI comes closest, it reads as momentum.** For 1h Fibonacci touches the slope is
  negative at all three horizons in both variants, from −0.03 to −0.08 ATR per 10 points, and also
  on BTC and on ETH alone: a pullback bought with a low RSI does worse than one bought with RSI
  still high. It holds in four or five of the five years, but in only 46 % to 62 % of assets, and
  it is small: 0.03 ATR is about 4 bps at the median 1h ATR. In H3.1, the 4,304 touches whose 4h
  RSI is above 70 for a long or below 30 for a short beat the baseline by 0.07 to 0.10 ATR.
- **An extreme RSI does not rescue the TD setups.** At 1h and 4h, setups in the supportive zone
  do worse than neutral ones at 12 bars: −0.21 against −0.06 ATR at 1h and −0.31 against −0.01 at
  4h. This is the intraday continuation seen in H1 and H2b. Countdowns lean the other way, and
  none of these slopes is significant.
- **Daily countdowns** in the supportive zone of H3.0 return +0.28 to +0.38 ATR, against about
  zero for the rest, but there are only 30 of them.
- **For phase 4,** H3.0 gives no evidence that RSI, as a linear term within R0, adds information
  to these events.

---

## H4: Time-series momentum

**Run:** 1 November 2026, commit `6f2ce66`, clean tree. Data from July 2020 to the hold-out, 69
symbols. The hold-out was not opened.

**Verdict: rejected in all 27 cells of H4.0 and all 27 of H4.1.** No effect survives the FDR
control at q = 0.05. The smallest p-values, 0.0145 in H4.0 and 0.0345 in H4.1, both for the 1h
signal with a 1-week lookback over 4 bars, would have needed to be below 0.0019, the
Benjamini-Hochberg threshold for the first of 27. Since no cell was confirmed, the H4.2 strategy
and H5 were not run, and no cell is checked on the hold-out.

**Validation before the test.** On H4.0 signals shifted by a random calendar offset, common to
every symbol and of at least 180 days either way, p < 0.05 occurred in 4.9 % of the 2,700 tests,
against the 8 % allowed. The p-values were close to uniform, 249 to 312 per decile against 270
expected, and the rejection rate of each cell over its 100 shifts ranged from 1 % to 10 %. The
calendar-month blocks were therefore kept. Events whose shifted signal fell outside their
symbol's history dropped out, so each shifted test kept 78 % to 100 % of the events.

These p-values are two-sided: a positive effect means momentum and a negative one reversal. Every
candidate bar is an event, in the direction of the sign of its return over the lookback. Its
baseline is the mean of the same symbol and R0 volatility tercile in H4.0, and of the same symbol
and full R0 cell in H4.1 (PROTOCOL §5). Effects are in ATR units of the event's timeframe.

**H4.0**

| Timeframe | Lookback (bars) | n | Horizons (bars) | Effect [95 % interval] · p | | | Years | Assets |
|---|---|---|---|---|---|---|---|---|
| 1h | 1 day (24) | 428,281 | 4, 12, 24 | +0.006 [-0.005, +0.018] · 0.2914 | +0.007 [-0.026, +0.044] · 0.6682 | +0.020 [-0.044, +0.090] · 0.5572 | 4/1/2 | 0.51/0.39/0.42 |
| 1h | 1 week (168) | 428,527 | 4, 12, 24 | +0.019 [+0.004, +0.033] · 0.0145 | +0.050 [+0.006, +0.093] · 0.0270 | +0.083 [-0.001, +0.161] · 0.0465 | 5/5/5 | 0.57/0.57/0.54 |
| 1h | 4 weeks (672) | 428,606 | 4, 12, 24 | +0.004 [-0.009, +0.018] · 0.5372 | +0.014 [-0.025, +0.054] · 0.4673 | +0.024 [-0.054, +0.109] · 0.5392 | 2/3/3 | 0.39/0.36/0.33 |
| 4h | 1 day (6) | 107,055 | 3, 6, 12 | +0.002 [-0.016, +0.020] · 0.8521 | +0.008 [-0.024, +0.043] · 0.6277 | +0.035 [-0.016, +0.091] · 0.1934 | 1/2/4 | 0.36/0.41/0.41 |
| 4h | 1 week (42) | 107,113 | 3, 6, 12 | +0.023 [+0.002, +0.042] · 0.0260 | +0.037 [-0.001, +0.073] · 0.0555 | +0.046 [-0.031, +0.120] · 0.2494 | 5/5/4 | 0.52/0.55/0.49 |
| 4h | 4 weeks (168) | 107,134 | 3, 6, 12 | +0.010 [-0.009, +0.029] · 0.2769 | +0.016 [-0.021, +0.057] · 0.3803 | +0.030 [-0.045, +0.110] · 0.4148 | 3/3/3 | 0.39/0.35/0.32 |
| 1d | 1 day (1) | 17,840 | 1, 3, 5 | +0.001 [-0.015, +0.017] · 0.9190 | +0.020 [-0.006, +0.048] · 0.1389 | +0.012 [-0.022, +0.048] · 0.4863 | 3/3/3 | 0.43/0.43/0.46 |
| 1d | 1 week (7) | 17,849 | 1, 3, 5 | +0.015 [+0.000, +0.030] · 0.0465 | +0.026 [-0.017, +0.072] · 0.2584 | +0.021 [-0.044, +0.091] · 0.5552 | 5/4/2 | 0.55/0.49/0.45 |
| 1d | 4 weeks (28) | 17,850 | 1, 3, 5 | +0.010 [-0.004, +0.026] · 0.1999 | +0.028 [-0.015, +0.073] · 0.2094 | +0.049 [-0.020, +0.122] · 0.1714 | 5/4/4 | 0.30/0.35/0.38 |

**H4.1**

| Timeframe | Lookback (bars) | n | Horizons (bars) | Effect [95 % interval] · p | | | Years | Assets |
|---|---|---|---|---|---|---|---|---|
| 1h | 1 day (24) | 428,281 | 4, 12, 24 | +0.005 [-0.006, +0.017] · 0.4148 | +0.004 [-0.030, +0.040] · 0.8381 | +0.014 [-0.050, +0.084] · 0.6797 | 3/1/2 | 0.51/0.43/0.39 |
| 1h | 1 week (168) | 428,527 | 4, 12, 24 | +0.015 [+0.002, +0.029] · 0.0345 | +0.042 [+0.000, +0.084] · 0.0500 | +0.071 [-0.008, +0.146] · 0.0755 | 4/4/5 | 0.68/0.65/0.61 |
| 1h | 4 weeks (672) | 428,606 | 4, 12, 24 | -0.003 [-0.015, +0.011] · 0.6412 | -0.003 [-0.041, +0.037] · 0.8686 | -0.004 [-0.079, +0.079] · 0.9195 | 3/3/2 | 0.62/0.59/0.59 |
| 4h | 1 day (6) | 107,055 | 3, 6, 12 | +0.000 [-0.017, +0.018] · 0.9695 | +0.006 [-0.026, +0.040] · 0.7141 | +0.031 [-0.019, +0.086] · 0.2334 | 1/2/4 | 0.39/0.41/0.46 |
| 4h | 1 week (42) | 107,113 | 3, 6, 12 | +0.019 [-0.001, +0.037] · 0.0570 | +0.032 [-0.004, +0.066] · 0.0870 | +0.042 [-0.030, +0.113] · 0.2579 | 5/5/3 | 0.65/0.67/0.58 |
| 4h | 4 weeks (168) | 107,134 | 3, 6, 12 | +0.001 [-0.017, +0.020] · 0.9260 | +0.003 [-0.033, +0.043] · 0.8731 | +0.011 [-0.058, +0.089] · 0.7561 | 2/3/3 | 0.39/0.38/0.35 |
| 1d | 1 day (1) | 17,840 | 1, 3, 5 | +0.000 [-0.015, +0.016] · 0.9940 | +0.017 [-0.008, +0.044] · 0.2064 | +0.006 [-0.025, +0.041] · 0.7046 | 3/3/3 | 0.43/0.46/0.43 |
| 1d | 1 week (7) | 17,849 | 1, 3, 5 | +0.011 [-0.003, +0.026] · 0.1184 | +0.019 [-0.021, +0.063] · 0.3748 | +0.011 [-0.051, +0.076] · 0.7341 | 4/4/2 | 0.62/0.52/0.55 |
| 1d | 4 weeks (28) | 17,850 | 1, 3, 5 | +0.003 [-0.011, +0.018] · 0.6752 | +0.013 [-0.028, +0.056] · 0.5262 | +0.029 [-0.038, +0.099] · 0.3883 | 1/3/2 | 0.36/0.35/0.39 |

**Breakdown at the longest horizon**

| Timeframe | Lookback | H4.0: BTC · ETH · other | H4.1: BTC · ETH · other |
|---|---|---|---|
| 1h | 1 day | +0.09 · +0.09 · -0.00 | +0.07 · +0.08 · -0.00 |
| 1h | 1 week | +0.06 · +0.11 · +0.08 | -0.03 · +0.05 · +0.09 |
| 1h | 4 weeks | +0.20 · +0.13 · -0.02 | +0.07 · +0.04 · -0.02 |
| 4h | 1 day | +0.12 · +0.08 · +0.01 | +0.10 · +0.06 · +0.02 |
| 4h | 1 week | +0.05 · +0.04 · +0.05 | -0.03 · -0.02 · +0.06 |
| 4h | 4 weeks | +0.16 · +0.13 · -0.01 | +0.05 · +0.05 · -0.00 |
| 1d | 1 day | +0.05 · +0.04 · +0.00 | +0.03 · +0.02 · -0.00 |
| 1d | 1 week | +0.04 · +0.01 · +0.02 | -0.03 · -0.04 · +0.03 |
| 1d | 4 weeks | +0.15 · +0.14 · +0.02 | +0.05 · +0.06 · +0.02 |

**What stands out.** These are descriptive observations, not findings.

- **Every H4.0 effect is positive, but that is not 27 pieces of evidence:** the cells share their
  events and overlap in lookback and horizon. The closest cells all use a 1-week lookback, with p
  from 0.015 to 0.047 at 1h, 0.026 at 4h over 3 bars and 0.047 at 1d over 1 bar, and at 1h the
  sign holds in all five years. They fail on assets, where it holds in 52 % to 57 % of symbols
  against the two thirds required. They are also small: 0.02 to 0.08 ATR at 1h is 2.5 to 11 bps at
  the median 1h ATR, and 0.015 ATR at 1d is about 12 bps.
- **With a 4-week lookback, the momentum is that of BTC and ETH.** At the longest horizon their
  effects are +0.13 to +0.20 ATR in H4.0, against about zero for the other assets, and the sign
  holds in only 30 % to 39 % of symbols. Matching on the full R0 cell (H4.1) removes most of it,
  as the 87 % agreement between this signal and the R0 trend implies. It resembles the contrast
  between the largest coins and the rest that Zaremba et al. (2021) report for daily returns,
  although here the other assets show no momentum rather than a reversal.
- **At 1 week, what the signal adds to R0 lies mostly in the other assets.** In H4.1, at the
  longest horizon, BTC falls to −0.03 at every timeframe and ETH to between −0.04 and +0.05,
  while the other assets keep +0.03 to +0.09.
- **The disclosed partial look did not anticipate the outcome.** In the three cells where the
  lookback equals the horizon, the sign of consecutive daily returns had flipped on 52.6 % to
  53.0 % of occasions. Their H4.0 effects are +0.020, +0.008 and +0.001 ATR, with p from 0.56 to
  0.92: no reversal once returns are weighted by size and matched to their baseline.

---

## H6: Cross-sectional funding carry

**Validation run:** 23 December 2026, commit `0895643`, clean tree. The hold-out was not opened.

**Verdict: not run, because its validation failed.** The entry requires each of its two significance
tests, applied to the gross returns of 200 random books, to give p < 0.05 in at most 8 % of them.
The probabilistic Sharpe ratio (criterion 1) did so in 9 %. H6 therefore has no result, neither
for nor against. Its strategy was never computed.

| Check on 200 random books | Result | Required | |
|---|---|---|---|
| Gross mean daily return | +0.07 bps, 0.46 standard errors from zero | within 2 | pass |
| Costs, funding included | 0.71 bps a day | reported | |
| p < 0.05, month block bootstrap | 5.0 % | at most 8 % | pass |
| p < 0.05, probabilistic Sharpe ratio | **9.0 %** | at most 8 % | **fail** |

**The cause.** A second set of 2,000 random books, with new seeds and logged as
`H6.random_books_diagnosis`, separates a defect from an unlucky draw:

- The probabilistic Sharpe ratio rejects 7.4 % of them (standard error 0.6), and the bootstrap
  4.7 %. The first is miscalibrated; the second is not.
- The probabilistic Sharpe ratio takes daily returns as independent. A book keeps most of its
  positions for weeks, and the variance of its 28-day returns is 1.22 times what independent days
  would give. Its standard error is therefore about 10 % too small (√1.22 = 1.105), which matches
  the spread of the t-statistics across books, 1.11 instead of 1.
- With each book's standard error scaled by its own 28-day variance ratio, the rejections fall to
  5.2 %.
- Chance decided only on which side of the limit the run fell: of the ten batches of 200 among the
  2,000 books, four exceed 8 %.

The book and its costs behave as they should. What fails is one of the two tests, in the direction
that makes discoveries too easy.

**Also found,** and to be settled by any variant: Binance stamps about half of its settlements at a
rebalance a few milliseconds after the hour, and the simulator credits those to positions opened at
that same instant. The signal and Hyperliquid's funding both leave the settlement at t out of a
position opened at t.

Any fix is a new variant, pre-registered before it runs (HYPOTHESES.md, H6). H6.b, below, is that
variant.

---

## H6.b: Cross-sectional funding carry, with a corrected test

**Run:** 23 December 2026, commit `66b5574`, clean tree, strategy trial number 1. Its validation ran
first, on `9d7e3d0`. The hold-out was not opened.

**Verdict: rejected.** The book earned 18.6 % a year net on its fixed capital, with a Sharpe ratio
of 1.02, but it fails three of the registered conditions. Almost all of that return comes from 2021.

**Validation, passed at the limit.** On the gross returns of 2,000 random books:

| Check | Result | Required | |
|---|---|---|---|
| Gross mean daily return | +0.07 bps, 1.47 standard errors from zero | within 2 | pass |
| p < 0.05, corrected Sharpe ratio | 6.0 % (120 books) | at most 6 % | pass |
| p < 0.05, month block bootstrap | 5.7 % (113 books) | at most 6 % | pass |

One more rejection would have failed it. The true rate of the corrected test may be slightly above
5 %, which would favour the strategy, so it does not weaken the rejection below.

**The test,** 2,098 days from 2 July 2020 to 30 March 2026:

| Criterion | Result | Required | |
|---|---|---|---|
| 1. Deflated Sharpe ratio (N = 1) | **0.937** (z = 1.53) | above 0.95 | **fail** |
| 2. Month block bootstrap, one-sided p | 0.041 | below 0.05 | pass |
| 3. Position changes | 3,409 | at least 100 | pass |
| 3. Maximum drawdown | **42.3 %** | at most 36.4 % (twice the 18.2 % volatility) | **fail** |
| 4. Complete years with a positive mean | **3 of 5** | at least 2/3 | **fail** |
| 4. Without each symbol in turn | positive in all; lowest 15.5 % a year, without BNB | all positive | pass |
| 4. Liquidity halves, ranks 1-15 and 16-30 | +21.4 % and +28.3 % a year | both positive | pass |

**The correction of the Sharpe ratio test decided criterion 1, not the verdict.** The variance of the
strategy's 28-day returns is 2.51 times what independent days would give, against 1.22 for random
books: its gains and losses come in long runs. Without the correction z would be 2.42 and criterion
1 would pass. The drawdown and the years would still reject the strategy.

**Where the return comes from,** as a share of capital per year:

| | Whole period | From 2023-05-20 |
|---|---|---|
| Price, long leg | +26.2 % | +0.4 % |
| Price, short leg | −11.1 % | +0.6 % |
| Funding collected | +6.1 % | +4.4 % |
| Fees | −1.6 % | −1.7 % |
| Slippage | −0.9 % | −0.9 % |
| **Net** | **+18.6 %** | **+2.8 %** |
| Sharpe ratio | 1.02 | 0.17 |

The carry itself is small: 6.1 % a year, against the 11 % to 19 % that the power calculation
took from the funding gap. Most of the result is price, and since costs are measured rather than
approximated the net return is close to zero.

**Descriptions that decide nothing:**

| Period | Net per year | Sharpe ratio |
|---|---|---|
| 2020 (from July) | −3.7 % | −0.24 |
| 2021 | +104.1 % | 3.85 |
| 2022 | −10.8 % | −0.83 |
| 2023 | +3.7 % | 0.28 |
| 2024 | +41.0 % | 2.64 |
| 2025 | −24.2 % | −1.26 |
| 2026 (to March) | −20.8 % | −1.19 |
| First third, from 2020-07-02 | +49.4 % | 2.22 |
| Second third, from 2022-06-02 | +3.9 % | 0.28 |
| Last third, from 2024-05-01 | +2.6 % | 0.15 |
| Before 2023-05-20 | +34.4 % | 1.77 |

- **Three best months:** October, February and April 2021 add 68.6 points of the total of 107.1. The
  other months leave 38.5.
- **One year:** 2021 makes 97 % of the total. The rest of the period adds up to about 3 points.
- **Tradable coins only,** from 25 May 2023, with 25.6 members on average: +13.4 % a year and a
  Sharpe ratio of 0.92, more than the +2.8 % of the full universe. Three months make 34.6 of its
  38.2 points. It covers under three years, was not a criterion, and does not rescue the result.
- **Book:** it trades 36.6 times its capital a year, its net notional averages +3.6 %, and its
  correlation with Bitcoin is 0.06. Sortino 1.51, Calmar 0.44.
- **Largest contributions,** in points of the total: SOL +27.7, BNB +23.6, FIL +19.5, SHIB +14.5 and
  BTC +12.7; MYX −21.5, LUNA −12.5, ETH −9.6, XRP −9.3 and DOGE −8.0.

**What the rejection means.** The advantage is not established, and what there was is concentrated in
one year. The test needs a true Sharpe ratio of about 1.13 to pass criterion 1 with a probability of
80 %, so a smaller and steadier carry is not excluded.

---

## H7: Portfolio time-series momentum

**Validation run:** 23 December 2026, commit `017c52e`, clean tree. The hold-out was not opened.

**Verdict: not run, because its validation failed.** The entry requires each of its two significance
tests, applied to the gross returns of 2,000 random books, to give p < 0.05 in at most 6 % of them.
Both exceed it. H7 therefore has no result, neither for nor against. The returns of its strategy
were never examined: from the real signals only weights, turnover and trading costs were read, and
they match the figures in the entry. It keeps its number, so H8 is still strategy trial 3.

| Check on 2,000 random books | Result | Required | |
|---|---|---|---|
| Gross mean daily return | +0.09 bps, 1.44 standard errors from zero | within 2 | pass |
| Costs, funding included | 0.45 bps a day | reported | |
| p < 0.05, corrected Sharpe ratio | **7.5 %** (149 books) | at most 6 % | **fail** |
| p < 0.05, month block bootstrap | **8.2 %** (163 books) | at most 6 % | **fail** |

**The diagnosis.** A second set of 2,000 random books, with new seeds and logged as
`H7.random_books_diagnosis`, separates a defect from an unlucky draw:

- **The tests are too lenient for this kind of book.** The new books are rejected 6.2 % and 6.6 % of
  the time, and in the opposite tail, by the same tests on returns with their sign changed, 7.9 % and
  8.8 %. Opposite signals give exactly opposite books, so both tails estimate the same rate: about
  7 %, not 5 %. The new set would have failed too.
- **The book itself is not biased.** That symmetry, checked on the code, makes the expected gross
  return of the random books zero. Their mean is 1.44 standard errors above it in the first set and
  2.17 below it in the second, which would have failed the check on the mean by chance.
- **The standard errors are too small.** Across books, the variance of the mean return is 1.35 times
  what independent days would give. The 28-day variance ratio sees 1.11 of it, and the month
  bootstrap underestimates the spread of the mean by about 12 %.
- **The likely cause is persistence beyond a month.** Signals over 84 and 168 days hold similar
  positions for months, while both tests treat periods of about a month as independent. The variance
  ratio grows with the block: 1.02, 1.11, 1.16 and 1.29 over 7, 28, 84 and 168 days. With the
  average 168-day ratio, the Sharpe ratio test rejects 4.6 %.

The random books of H6.b, which change side more often, did not show this clearly: they were
rejected 6.0 % and 5.7 % of the time. Any fix is a new variant, pre-registered before it runs.

---

## H8: Composite relative value

**Run:** 23 December 2026, commit `5907858`, clean tree, strategy trial number 3. Its validation ran
first, on `e1d5ed6`. The hold-out was not opened.

**Verdict: rejected.** The book earned 31.3 % a year net on its fixed capital, with a Sharpe ratio of
1.48, and it passes both significance tests. It fails two of the other registered conditions, both
narrowly: the maximum drawdown exceeds its limit by half a
point, and three of five years are positive where four are needed. All conditions are required.

**Validation, passed.** On the gross returns of 2,000 random books:

| Check | Result | Required | |
|---|---|---|---|
| Gross mean daily return | +0.003 bps, 0.07 standard errors from zero | within 2 | pass |
| p < 0.05, corrected Sharpe ratio | 4.8 % (96 books) | at most 6 % | pass |
| p < 0.05, month block bootstrap | 5.0 % (100 books) | at most 6 % | pass |

**The test,** 2,098 days from 2 July 2020 to 30 March 2026:

| Criterion | Result | Required | |
|---|---|---|---|
| 1. Deflated Sharpe ratio (N = 3) | 0.957 (z = 2.57) | above 0.95 | pass |
| 2. Month block bootstrap, one-sided p | 0.005 | below 0.05 | pass |
| 3. Position changes | 3,011 | at least 100 | pass |
| 3. Maximum drawdown | **42.7 %** | at most 42.2 % (twice the 21.1 % volatility) | **fail** |
| 4. Complete years with a positive mean | **3 of 5** | at least 2/3 | **fail** |
| 4. Without each symbol in turn | positive in all; lowest 27.4 % a year, without XRP | all positive | pass |
| 4. Liquidity halves, ranks 1-15 and 16-30 | +28.3 % and +31.8 % a year | both positive | pass |

**The drawdown is recent.** It runs from 23 August 2025 to 12 February 2026, near the end of the
period. September 2025 and January 2026 are the two worst months, at −19.4 and −13.3 points.

**Where the return comes from,** as a share of capital per year:

| | Whole period | From 2023-05-20 |
|---|---|---|
| Price, long leg | +36.1 % | +8.9 % |
| Price, short leg | −3.3 % | +6.8 % |
| Funding | +0.7 % | −1.9 % |
| Fees | −1.4 % | −1.3 % |
| Slippage | −0.8 % | −0.8 % |
| **Net** | **+31.3 %** | **+11.6 %** |
| Sharpe ratio | 1.48 | 0.58 |

**Descriptions that decide nothing:**

| Period | Net per year | Sharpe ratio |
|---|---|---|
| 2020 (from July) | +92.3 % | 4.37 |
| 2021 | +90.3 % | 3.08 |
| 2022 | −4.6 % | −0.29 |
| 2023 | +19.8 % | 1.41 |
| 2024 | +44.3 % | 2.43 |
| 2025 | −2.4 % | −0.10 |
| 2026 (to March) | −57.4 % | −3.38 |
| First third, from 2020-07-02 | +68.2 % | 2.74 |
| Second third, from 2022-06-02 | +13.9 % | 0.87 |
| Last third, from 2024-05-01 | +11.7 % | 0.55 |
| Before 2023-05-20 | +50.9 % | 2.31 |

- **Three best months:** February 2021, November 2024 and October 2021 add 78.5 points of the total
  of 179.9. The other months leave 101.4.
- **The early period:** the 18 months to the end of 2021 make 76 % of the total. The first three
  months of 2026 lose 14.0 points.
- **Tradable coins only,** from 25 May 2023, with 25.3 members on average: +22.2 % a year and a
  Sharpe ratio of 1.34. Three months make 48.8 of its 63.3 points. It covers under three years, was
  not a criterion, and does not rescue the result.
- **By signal:** the net return of the positions on the side that each signal alone would take, and of
  the rest, which includes the cost of closing positions. The groups overlap, so this does not say
  what each signal would earn alone.

| Signal | Share of position-days on its side | Net from them, per year | Net from the rest |
|---|---|---|---|
| Funding | 73 % | +26.7 % | +4.6 % |
| Relative momentum | 70 % | +23.2 % | +8.1 % |
| Low volatility | 72 % | +19.7 % | +11.6 % |

- **Not market neutral:** the net notional averages +21 % and the correlation with Bitcoin's daily
  returns is 0.42, so part of the result is exposure to a market that rose over the period. How
  much was not measured.
- **Correlation with H6.b:** 0.56. The two share the funding signal, so H8 is not independent
  evidence.
- **Book:** it trades 30.4 times its capital a year. Sortino 2.24, Calmar 0.73. The variance of its
  28-day returns is 1.84 times what independent days would give, against 1.22 for random books.
- **Largest contributions,** in points of the total: XRP +27.7, BNB +24.9, SHIB +16.3, BTC +11.6 and
  FIL +10.1; MYX −19.3, DOGE −9.6, LUNA −7.7, XLM −6.9 and OP −4.0. ETH adds +9.2.

**What the rejection means.** The mean return is unlikely to be luck under the registered tests, but
it was not steady: most of it came before 2022, and the strategy was in its deepest loss in early
2026. The registered conditions exist to stop such a profile from reaching the hold-out, and they do
not change because the misses are narrow. The conditions on drawdown and years can also reject a real
advantage, so this is not evidence that there is none.

---

## H14, H15 and H16: price action across timeframes

**Run:** 24 December 2026, clean tree, strategy trials number 4, 5 and 6, all registered before any of
them ran. Code of `e24052d`; the records are stamped `e24052d`, `ba8f8d0` and `9e83526`, which differ
only in the trial registry. The hold-out was not opened.

**Verdict: all three rejected.** None earns its costs and none beats random entries with the same
background and management. H14 and H16 lose even before costs.

r is a trade's return divided by its stop distance; a trade risks 0.5 % of the capital.

**Validations, all passed.** On 2,000 random books each:

| Check | H14 | H15 | H16 | Required |
|---|---|---|---|---|
| Gross mean r of the pool (standard error) | +0.046 (0.032) | −0.009 (0.026) | +0.012 (0.016) | within 2 errors |
| p < 0.05, corrected Sharpe ratio | 5.5 % | 4.2 % | 4.6 % | at most 6 % |
| p < 0.05, bootstrap of the net mean | 2.9 % | 4.2 % | 3.7 % | at most 6 % |
| p < 0.05, bootstrap of the excess | 2.8 % | 4.8 % | 3.6 % | at most 6 % |

**The tests,** 2,251 days from 1 February 2020 to 31 March 2026:

| Criterion | H14, pullback | H15, retest | H16, trap | Required |
|---|---|---|---|---|
| 1. z of the Sharpe ratio | **−1.91** | **−0.58** | **−3.70** | above 2.70, 2.84 and 2.94 |
| 2. Net mean, one-sided p | **0.993** | **0.734** | **1.000** | below 0.05 |
| 3. Excess over random entries, one-sided p | **0.949** | **0.360** | **0.997** | below 0.05 |
| 4. Trades | 865 | 309 | 628 | at least 100 |
| 4. Maximum drawdown (limit) | **76.3 %** (17.7 %) | **11.4 %** (8.4 %) | **91.2 %** (17.5 %) | twice the volatility |
| 5. Complete years with a positive mean | **0 of 5** | **2 of 5** | **0 of 5** | at least 2/3 |
| 5. Symbols with a positive excess | **6 of 12** | **2 of 5** | **3 of 11** | at least 2/3 |

**Per trade,** in r, with 95 % intervals:

| | H14 | H15 | H16 |
|---|---|---|---|
| Gross | −0.070 | +0.023 | −0.202 |
| Net | −0.119 (−0.213 to −0.029) | −0.039 (−0.175 to +0.088) | −0.286 (−0.409 to −0.156) |
| Its random entries, net | −0.041 | −0.061 | −0.112 |
| Excess | −0.078 (−0.170 to +0.013) | +0.021 (−0.112 to +0.149) | −0.174 (−0.300 to −0.042) |
| Winners | 32 % | 48 % | 22 % |
| Longs, net · excess | −0.152 · −0.075 | −0.021 · +0.072 | −0.281 · −0.104 |
| Shorts, net · excess | −0.086 · −0.081 | −0.068 · −0.057 | −0.292 · −0.254 |

**Per year,** as a share of capital:

| | H14 | H15 | H16 |
|---|---|---|---|
| Price, longs | −3.2 % | +0.6 % | −5.3 % |
| Price, shorts | −1.7 % | −0.0 % | −5.0 % |
| Funding | −0.4 % | −0.4 % | +0.0 % |
| Fees | −2.3 % | −0.9 % | −3.0 % |
| Slippage | −0.8 % | −0.3 % | −1.3 % |
| **Net** | **−8.3 %** | **−1.0 %** | **−14.6 %** |
| Sharpe ratio | −0.94 | −0.24 | −1.67 |
| Sortino · Calmar | −1.74 · −0.11 | −0.36 · −0.09 | −2.60 · −0.16 |
| Average exposure | 6.9 % | 1.3 % | 2.9 % |
| Bitcoin at the same volatility, before costs | +7.3 % | +3.5 % | +7.3 % |

**What each rejection says:**

- **H14** loses in every complete year. The interval of the net mean lies below zero, so an advantage
  of any size is unlikely on this sample.
- **H15** is the only one with a positive gross mean and excess, both within noise. Its interval
  excludes a net advantage above about 0.09 r, not a smaller one. It has the fewest signals.
- **H16** loses 0.20 r before costs, and more than its random entries. After a sweep of a range that
  closes back inside, the price tended to resume the direction of the sweep. This agrees with the
  evidence against listed in its entry (Osler, 2002; H1 and H2b). Trading the opposite side would be
  another hypothesis, suggested by this same sample; it was not computed, and D-14 allows no variant.
  A plain minute-by-minute loop over 194 of its trades, in six symbols, gives the same exits and
  returns as the engine.

**Descriptions that decide nothing:**

| Net per year · Sharpe ratio | H14 | H15 | H16 |
|---|---|---|---|
| 2020 (from February) | −7.9 % · −1.41 | −2.9 % · −0.86 | −8.9 % · −1.08 |
| 2021 | −18.7 % · −2.46 | −1.3 % · −0.28 | −13.5 % · −1.37 |
| 2022 | −12.8 % · −1.91 | −2.0 % · −0.51 | −20.1 % · −2.33 |
| 2023 | −16.0 % · −2.57 | +1.3 % · 0.28 | −14.4 % · −1.74 |
| 2024 | −7.6 % · −0.90 | +0.5 % · 0.13 | −14.4 % · −1.56 |
| 2025 | −2.1 % · −0.17 | −0.7 % · −0.17 | −9.0 % · −1.09 |
| 2026 (to March) | +52.9 % · 2.78 | −5.1 % · −1.59 | −41.8 % · −5.17 |
| First third, from 2020-02-01 | −12.6 % · −1.81 | −1.4 % · −0.34 | −10.2 % · −1.09 |
| Second third, from 2022-02-21 | −15.7 % · −2.53 | +1.0 % · 0.24 | −19.2 % · −2.41 |
| Last third, from 2024-03-12 | +3.3 % · 0.27 | −2.6 % · −0.65 | −14.3 % · −1.62 |
| Before 2023-05-20 | −13.7 % · −2.09 | −2.6 % · −0.66 | −14.7 % · −1.66 |
| From 2023-05-20, measured costs | −2.1 % · −0.20 | +0.9 % · 0.20 | −14.4 % · −1.68 |
| Tradable coins only, from 2023-05-20 | −1.1 % · −0.10 | +1.2 % · 0.27 | −11.6 % · −1.38 |

- **Three best months,** in points of capital: H14 +21.7 of a total of −51.4; H15 +8.0 of −6.1; H16
  +11.6 of −89.9. H14's gain in 2026 is 13 points in 90 days.
- **The other exits,** and the detectors without their higher-timeframe filter, as net mean r and
  excess over their own random entries..

| Variation | H14, net · excess | H15, net · excess | H16, net · excess |
|---|---|---|---|
| X4: initial stop and time limit | −0.185 · −0.106 | +0.024 · +0.055 | −0.323 · −0.191 |
| X5: target at 1 R | −0.120 · −0.060 | −0.080 · −0.014 | −0.235 · −0.139 |
| X2: trail at 3 ATR | −0.078 · −0.033 | +0.079 · +0.128 | −0.286 · −0.162 |
| X6: trail at swings | −0.113 · −0.074 | +0.053 · +0.087 | −0.282 · −0.159 |
| X7: breakeven at 1 R, target at 2 R | −0.133 · −0.071 | −0.075 · −0.016 | −0.230 · −0.128 |
| X8: half at 1 R, half at 2 R | −0.134 · −0.067 | −0.079 · −0.018 | −0.244 · −0.143 |
| X2 + X7 + X8 | −0.093 · −0.044 | +0.003 · +0.061 | −0.242 · −0.136 |
| Without the 4h and 1d filter | −0.052 · −0.044 | −0.029 · +0.024 | −0.203 · −0.109 |
| Its signals | 3,240 | 987 | 2,735 |

- **No variation rescues a rejection.** None of the 24 has a net mean or an excess whose interval lies
  above zero. The best, H15 with an ATR trail, has a net mean of +0.079 (−0.134 to +0.306).
- **The higher-timeframe filter** did not help in any of the three: without it the net mean per
  trade is less negative. The two sets of signals overlap, and the difference was not tested.
- **Largest contributions,** in points of the total: in H14, SOL −13.5, ETH −9.9 and LTC −4.9; DOGE
  +4.7, SUI +3.2 and AAVE +3.0; BTC −1.6. In H15, ETH −4.4, LTC −4.1 and BTC −2.8; SOL +4.0, DOT +3.1
  and LUNA +2.8. In H16, 1000PEPE −12.1, ETH −7.5 and BNB −6.7; PEOPLE +3.5, SOL +2.3 and VET +1.9;
  BTC −2.6.
- **Without each symbol in turn,** H14 loses in every case and so does H16. H15 does too: no single
  symbol explains the results.
- **Independence:** the daily returns correlate by 0.04 at most between the three, and by 0.01 in
  absolute value with Bitcoin's.
- **Exits, by leg:** H14, 1,157 moved stops, 375 initial stops, 174 targets and 24 time limits; H15, 85,
  306, 203 and 24; H16, 487 initial stops, 110 targets and 31 time limits.

**Differences from the entries:**

- **H15 has 309 signals, not 310.** The count in its entry came from a file written before the registered
  code, in which one candle that rejects two levels counted twice. The registered code keeps one.
- **The random books ignore the cap on open notional,** as in the rehearsal of the entry. The cap
  never bound in the three tests.

---

## H17: map of reactions at support and resistance levels

**Run:** 25 December 2026, clean tree, code of `92c6862`; the validation is stamped `17ef24c` and the
map `b98c36d`, which differ only in the trial registry. Crypto from 2020 to March 2026, currencies from
2003 to 2014. No hold-out was opened, and the data left for the strategies were not read. This is a
map, not a strategy: the count of strategy trials stays at 6.

**Verdict: no type of level passes the three questions.** Three of the 20 cells differ from their
controls, all of them channels, and in the three price tends to go on through the line and not to bounce.
The move is smaller than a round trip costs. A check made afterwards shows most of it
at channels moved to arbitrary prices too. No strategy is built on this map.

**Validation, passed.** On 200 maps of random levels, p is below 0.05 in 3.2 % of cells and maps (at most
6 %) and in 5.5 % in the worst cell (at most 12 %); 2 % of the maps have a discovery (at most 6 %).

**The 20 cells.** The reaction is in ATR(1h), net of the controls and of the bias: positive is a bounce,
negative a break. "Balanced" is the reaction where the previous move is like that of the controls,
"raw" the return of the touches with nothing subtracted. Years and assets are shares with the sign of the effect.

| Market | Type | Bars | Touches | Reaction (95 % interval) | p | Years · assets | Balanced | Raw | Cost | Differs | Stable | Pays |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Crypto | `day` | 4 | 9,883 | −0.036 (−0.090 to +0.019) | 0.200 | 80 % · 57 % | −0.030 | −0.045 | 0.11 | no | no | no |
| Crypto | `round` | 4 | 7,645 | +0.001 (−0.063 to +0.069) | 0.970 | 40 % · 47 % | −0.004 | −0.054 | 0.09 | no | no | no |
| Crypto | `swing` | 4 | 3,114 | +0.026 (−0.076 to +0.120) | 0.607 | 60 % · 65 % | −0.004 | +0.014 | 0.09 | no | no | no |
| Crypto | `range20` | 4 | 2,228 | −0.111 (−0.249 to +0.018) | 0.098 | 80 % · 56 % | −0.185 | −0.178 | 0.09 | no | no | **yes** |
| Crypto | `channel` | 4 | 5,294 | −0.091 (−0.148 to −0.035) | 0.001 | 80 % · 73 % | −0.063 | −0.072 | 0.10 | **yes** | **yes** | no |
| Currencies | `day` | 4 | 11,455 | −0.041 (−0.080 to −0.003) | 0.039 | 82 % · 71 % | −0.020 | −0.019 | 0.19 | no | no | no |
| Currencies | `week` | 4 | 4,405 | −0.065 (−0.133 to +0.001) | 0.057 | 73 % · 86 % | −0.056 | −0.037 | 0.18 | no | **yes** | no |
| Currencies | `round` | 4 | 12,211 | −0.045 (−0.082 to −0.008) | 0.019 | 64 % · 100 % | −0.049 | −0.020 | 0.17 | no | no | no |
| Currencies | `swing` | 4 | 4,307 | −0.025 (−0.079 to +0.027) | 0.349 | 64 % · 71 % | −0.017 | −0.008 | 0.18 | no | no | no |
| Currencies | `base` | 4 | 2,348 | +0.018 (−0.055 to +0.098) | 0.640 | 64 % · 57 % | +0.027 | +0.050 | 0.17 | no | no | no |
| Currencies | `range20` | 4 | 3,678 | +0.042 (−0.031 to +0.114) | 0.257 | 73 % · 57 % | +0.050 | +0.028 | 0.18 | no | no | no |
| Currencies | `ma200` | 4 | 573 | +0.035 (−0.134 to +0.221) | 0.688 | 50 % · 57 % | +0.081 | +0.013 | 0.18 | no | no | no |
| Currencies | `band` | 4 | 2,349 | −0.031 (−0.121 to +0.058) | 0.504 | 45 % · 57 % | −0.025 | −0.001 | 0.18 | no | no | no |
| Currencies | `channel` | 4 | 5,837 | −0.070 (−0.123 to −0.017) | 0.007 | 91 % · 86 % | −0.069 | −0.048 | 0.17 | **yes** | **yes** | no |
| Currencies | `day` | 24 | 11,451 | −0.011 (−0.114 to +0.086) | 0.817 | 45 % · 57 % | −0.003 | −0.016 | 0.19 | no | no | no |
| Currencies | `week` | 24 | 4,404 | −0.080 (−0.240 to +0.082) | 0.328 | 64 % · 71 % | −0.051 | −0.038 | 0.18 | no | no | no |
| Currencies | `round` | 24 | 12,209 | −0.031 (−0.136 to +0.072) | 0.553 | 55 % · 86 % | −0.062 | −0.038 | 0.17 | no | no | no |
| Currencies | `swing` | 24 | 4,306 | −0.122 (−0.277 to +0.030) | 0.121 | 64 % · 71 % | −0.059 | −0.144 | 0.18 | no | no | no |
| Currencies | `range20` | 24 | 3,676 | +0.055 (−0.122 to +0.226) | 0.543 | 64 % · 71 % | +0.055 | −0.047 | 0.18 | no | no | no |
| Currencies | `channel` | 24 | 5,836 | −0.142 (−0.240 to −0.042) | 0.003 | 82 % · 71 % | −0.114 | −0.120 | 0.17 | **yes** | **yes** | no |

- **Touches** are more than in the entry, because the rehearsal needed two controls per touch and the
  map needs one.
- **The one cell that pays** is `range20` in crypto: breaks of 0.11 ATR, but p = 0.098, a failure among
  assets, and two years, 2020 and 2023, that hold most of it.
- **What the map excludes.** In 12 of the 20 cells the interval leaves out a reaction as large as the cost
  of a round trip, in either direction. The rest exclude one of twice the cost, except `range20` in
  crypto, whose interval reaches 2.7 times its cost on the side of breaks. Smaller reactions may exist.

### Attempts to break the channel cells

Made after seeing the result. They decide nothing and none is a new test of the map.

**Displaced levels.** The random levels of the validation are controls themselves, so they cannot show a
difference between real levels and controls that the matching misses; the entry lists it as a limit.
Here every real level is moved 1 to 5 ATR(1h) up or down at random, keeping its shape and its life, and goes
through the whole process, controls included: six maps, without the touches within 0.5 ATR(1h) of
a real level of the type (`level_map displaced`, logged as a diagnostic). If the place matters, the real levels must beat these.
No bias is subtracted here from either side. "Bounces" is the share of touches that move 1 ATR
away on the side they came from, next to that of their controls.

| Market | Type | Bars | Real | Displaced | Difference (95 % interval) | Bounces, real · controls | Bounces, displaced · controls |
|---|---|---|---|---|---|---|---|
| Crypto | `day` | 4 | −0.059 | −0.007 | −0.052 (−0.102 to +0.001) | 52 % · 60 % | 56 % · 61 % |
| Crypto | `round` | 4 | −0.023 | −0.031 | +0.008 (−0.037 to +0.052) | 53 % · 62 % | 56 % · 62 % |
| Crypto | `swing` | 4 | −0.012 | −0.007 | −0.004 (−0.090 to +0.077) | 56 % · 64 % | 57 % · 62 % |
| Crypto | `range20` | 4 | −0.137 | −0.046 | −0.091 (−0.209 to +0.021) | 47 % · 60 % | 56 % · 62 % |
| Crypto | `channel` | 4 | −0.109 | −0.060 | −0.049 (−0.107 to +0.008) | 50 % · 60 % | 53 % · 60 % |
| Currencies | `day` | 4 | −0.050 | −0.013 | −0.037 (−0.080 to +0.005) | 48 % · 57 % | 52 % · 57 % |
| Currencies | `week` | 4 | −0.091 | −0.034 | −0.057 (−0.127 to +0.013) | 47 % · 57 % | 51 % · 57 % |
| Currencies | `round` | 4 | −0.068 | −0.045 | −0.023 (−0.060 to +0.015) | 50 % · 58 % | 51 % · 57 % |
| Currencies | `swing` | 4 | −0.048 | −0.013 | −0.035 (−0.093 to +0.023) | 50 % · 57 % | 52 % · 57 % |
| Currencies | `base` | 4 | −0.013 | −0.014 | +0.001 (−0.076 to +0.082) | 53 % · 57 % | 52 % · 58 % |
| Currencies | `range20` | 4 | +0.021 | −0.013 | +0.034 (−0.042 to +0.110) | 48 % · 55 % | 52 % · 57 % |
| Currencies | `ma200` | 4 | +0.004 | −0.020 | +0.024 (−0.165 to +0.225) | 47 % · 57 % | 52 % · 58 % |
| Currencies | `band` | 4 | −0.048 | −0.025 | −0.024 (−0.118 to +0.071) | 52 % · 58 % | 51 % · 57 % |
| Currencies | `channel` | 4 | −0.080 | −0.061 | −0.019 (−0.074 to +0.035) | 48 % · 56 % | 51 % · 57 % |
| Currencies | `day` | 24 | −0.020 | −0.021 | +0.001 (−0.098 to +0.100) | 48 % · 57 % | 52 % · 57 % |
| Currencies | `week` | 24 | −0.119 | −0.077 | −0.042 (−0.192 to +0.108) | 47 % · 57 % | 51 % · 57 % |
| Currencies | `round` | 24 | −0.071 | −0.072 | +0.001 (−0.069 to +0.073) | 50 % · 58 % | 51 % · 57 % |
| Currencies | `swing` | 24 | −0.164 | −0.121 | −0.043 (−0.185 to +0.098) | 50 % · 57 % | 52 % · 57 % |
| Currencies | `range20` | 24 | +0.008 | −0.032 | +0.040 (−0.128 to +0.203) | 48 % · 55 % | 52 % · 57 % |
| Currencies | `channel` | 24 | −0.156 | −0.106 | −0.051 (−0.154 to +0.050) | 48 % · 56 % | 51 % · 57 % |

- **Channels moved elsewhere break too:** −0.060, −0.061 and −0.106 ATR, against −0.109, −0.080 and
  −0.156 at the real lines. Between 55 % and 76 % of the reaction does not need the line to be where it is, and
  what is left is not distinguishable from zero. The registered answer "it differs" stands as
  logged, but it is not evidence that the line itself matters.
- **No other cell differs from its displaced levels** either: the 20 intervals include zero, that of
  `day` in crypto only just (−0.102 to +0.001). The six maps reuse the same history, and `ma200` and `band`
  are one line per asset, moved only six times.
- **The share of bounces cannot be read against the controls.** Controls bounce more in every cell, by 5 to 12
  points, and they do so against displaced levels as well. The bar of a control closes 0.11 to 0.27 ATR
  short of its level on average, and that of a real touch closes at it or beyond it. A control counts even
  if its bar barely reaches it, and the first distance that fits is taken, so levels near the end of
  the bar are favoured. The reaction starts at the next open and does not
  use the level, but it could inherit part of this. That is one more reason to trust the displaced levels
  over the controls.

**The rest,** on the three channel cells (crypto at 4 bars, currencies at 4 and at 24):

| Check | Crypto, 4 | Currencies, 4 | Currencies, 24 |
|---|---|---|---|
| Reaction | −0.091 | −0.070 | −0.142 |
| Without any one asset, range | −0.103 to −0.083 | −0.080 to −0.052 | −0.172 to −0.113 |
| Without any one year, range | −0.114 to −0.083 | −0.085 to −0.057 | −0.173 to −0.117 |
| Without the 3 best months | −0.070 (p = 0.010) | −0.052 (p = 0.043) | −0.111 (p = 0.023) |
| Tails clipped at 1 % and 99 % | −0.094 | −0.070 | −0.137 |
| One value per asset and month | −0.107 | −0.098 | −0.215 |
| Trading the break, net of costs | −0.029 | −0.127 | −0.055 |

- **Not one coin, one year or a few months.** The reaction is regular, but it is small and mostly not
  due to the place.
- **Overlap:** 30 % of the channel touches in crypto and 29 % in currencies are in the same bar and direction as
  a touch of another type. The two currency cells share their touches, so they are not two findings.
- **Look-ahead:** the detectors pass the future-invariance tests, and the return starts at the open after the touch.
- **Trading the break loses in the three cells** after costs that are lower bounds.

### Bases, described only

Reaction at the edge of a previous base, narrowed step by step. No p-value and no bias subtracted. The
step "back at the broken edge" removes nothing after the first touch, so it is not shown.

| Market | Bars | Touches kept | Touches | Reaction (95 % interval) |
|---|---|---|---|---|
| Crypto | 4 | all | 1,041 | +0.004 (−0.236 to +0.207) |
| Crypto | 4 | first touch | 251 | +0.095 (−0.199 to +0.396) |
| Crypto | 4 | and a retracement of 1/3 to 2/3 | 161 | +0.016 (−0.390 to +0.461) |
| Crypto | 4 | and slower than the impulse | 48 | +0.290 (−0.755 to +1.477) |
| Crypto | 24 | all | 1,040 | +0.209 (−0.090 to +0.503) |
| Crypto | 24 | first touch | 251 | +0.247 (−0.301 to +0.797) |
| Crypto | 24 | and a retracement of 1/3 to 2/3 | 161 | +0.010 (−0.784 to +0.797) |
| Crypto | 24 | and slower than the impulse | 48 | +0.376 (−1.137 to +2.065) |
| Currencies | 4 | all | 2,348 | −0.013 (−0.088 to +0.070) |
| Currencies | 4 | first touch | 496 | +0.084 (−0.080 to +0.260) |
| Currencies | 4 | and a retracement of 1/3 to 2/3 | 282 | +0.034 (−0.164 to +0.239) |
| Currencies | 4 | and slower than the impulse | 84 | +0.068 (−0.326 to +0.465) |
| Currencies | 24 | all | 2,348 | −0.072 (−0.275 to +0.132) |
| Currencies | 24 | first touch | 496 | +0.163 (−0.179 to +0.514) |
| Currencies | 24 | and a retracement of 1/3 to 2/3 | 282 | +0.275 (−0.213 to +0.778) |
| Currencies | 24 | and slower than the impulse | 84 | +0.350 (−0.729 to +1.435) |

All the intervals include zero. The full version has 48 touches in crypto and 84 in currencies: too few to
say anything about it, for or against.

---

## H18: liquidations, resting depth and crowded accounts

**Run:** 25 December 2026, clean tree, code of `6803182`; the validation is stamped `b3228af` and the map
`a2cff3a`, which add only documents and the trial registry. Crypto from September 2020 (depth, January 2023)
to March 2025. The hold-out was not opened, and no return after 1 April 2025 was read. This is a map, not a
strategy: the count of strategy trials stays at 6.

**Verdict: one signal of four passes the three questions, with a thin margin over costs.** After the
accounts of a coin lean unusually to one side (`crowd`), price moves against them over the next 4 hours by
0.16 ATR more than after the same price action without it. It survived every check below. After costs 0.08 ATR
is left, about half, and that remainder is not established: without its three best months, or since
costs are measured on Hyperliquid, it cannot be told from zero. Forced liquidations and depth show nothing
distinguishable from chance. Nothing here is a confirmed strategy.

**Validation, passed.** On 200 displaced copies of each signal, p is below 0.05 in 4.1 % of cells and copies
(at most 6 %) and in 7.5 % in the worst cell (at most 12 %); 1.5 % of the copies have a discovery (at most 6 %).

**The cells.** In ATR(1h), whose median is 146 to 189 bps. Positive means the predicted direction. "Raw" is the return of
the signals with nothing subtracted, and "net" what trading the direction of the effect earns after fees,
slippage at the minutes of the fills and funding. The two p-values are the one that resamples months and
the one against displaced copies; the larger decides. The cells at 24 hours are described, not tested.

| Signal | Hours | Events | Effect (95 % interval) | p, months · displaced | Years · assets | Raw | Cost | Net | Differs | Stable | Pays |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `flush_long` | 4 | 2,269 | +0.078 (−0.014 to +0.176) | 0.107 · 0.131 | 67 % · 62 % | +0.087 | 0.084 | +0.004 | no | no | no |
| `flush_short` | 4 | 1,442 | −0.032 (−0.208 to +0.118) | 0.703 · 0.571 | 67 % · 56 % | −0.090 | 0.082 | +0.010 | no | no | no |
| `depth` | 4 | 3,807 | +0.053 (−0.019 to +0.119) | 0.127 · 0.081 | 100 % · 60 % | +0.062 | 0.102 | −0.043 | no | no | no |
| `crowd` | 4 | 2,083 | +0.162 (+0.089 to +0.235) | 0.0001 · 0.001 | 100 % · 82 % | +0.168 | 0.089 | +0.080 | **yes** | **yes** | **yes** |
| `flush_long` | 24 | 2,268 | +0.078 (−0.238 to +0.415) | 0.638 · 0.600 | 67 % · 62 % | +0.235 | 0.084 | +0.145 | | | |
| `flush_short` | 24 | 1,442 | +0.015 (−0.294 to +0.290) | 0.919 · 0.883 | 33 % · 50 % | −0.278 | 0.081 | −0.360 | | | |
| `depth` | 24 | 3,807 | +0.112 (−0.052 to +0.300) | 0.217 · 0.269 | 100 % · 64 % | +0.113 | 0.101 | −0.008 | | | |
| `crowd` | 24 | 2,078 | +0.236 (+0.020 to +0.445) | 0.029 · 0.107 | 100 % · 57 % | +0.257 | 0.089 | +0.179 | | | |

- **Liquidations:** neither side differs from the same move without the drop in open interest. The intervals still
  allow a rebound of twice its cost after falls, so this is absence of evidence, not evidence of absence.
- **Depth:** the interval leaves out an effect much larger than its cost (0.119 against 0.102). What may exist would not pay.
- **Crowding, by group:** Bitcoin +0.217 (+0.062 to +0.379), Ethereum +0.228 (+0.041 to +0.420), the rest +0.139 (+0.062
  to +0.216). Against a majority of longs +0.198, against a majority of shorts +0.131. By year, 2020 to 2025:
  +0.115, +0.404, +0.244, +0.075, +0.108 and +0.186 (2020 and 2025 are not complete).

### Attempts to break the crowding cell

Made after seeing the result and logged as a diagnostic (`H18.crowd_robustness`). They decide nothing, and no
variant below replaces the registered definition.

| Check | Effect (95 % interval) |
|---|---|
| As registered | +0.162 (+0.089 to +0.235) |
| Entry 5 minutes later, same exit | +0.143 (+0.070 to +0.220) |
| Entry 30 minutes later, same exit | +0.131 (+0.065 to +0.203) |
| Entry 1 hour later, held 4 hours | +0.117 (+0.055 to +0.180) |
| Entry 2 hours later, held 4 hours | +0.094 (+0.038 to +0.156) |
| Entry 4 hours later, held 4 hours | +0.031 (−0.037 to +0.100) |
| Matched on the moves of 4, 12 and 72 hours | +0.155 (+0.084 to +0.230) |
| Matched on the last funding rate | +0.157 (+0.087 to +0.230) |
| Minus the average coin of the universe in the same hours | +0.074 (+0.033 to +0.115) |
| Threshold of 1.5 · 2.5 · 3 deviations instead of 2 | +0.133 · +0.190 · +0.303 |
| Window of 14 · 60 days instead of 30 | +0.120 · +0.153 |
| Without the 3 best months | +0.130 (+0.063 to +0.193) |
| Without any one year, range | +0.140 to +0.195 |
| Without any one asset, range | +0.154 to +0.175 |
| Tails clipped at 1 % and 99 % | +0.150 |

- **Look-ahead was the main suspect.** The change of the ratio correlates by −0.02 to −0.05 with the return of the 5
  minutes after its timestamp, so the archive may date it slightly early. That could only touch the first
  minutes. An entry 5 minutes later keeps 88 % of the effect, and one an hour later 72 %.
- **Not momentum in disguise.** Price was already moving in the signal's direction in the previous hours, by 0.7
  deviations over 4 hours on average. The same move with a normal ratio is followed by +0.016 (−0.027 to +0.062).
- **Half of it is the whole market,** not the coin: against the average coin the effect falls to +0.074.
- **It lives in the tails.** The median event gains 0.02 ATR and 51 % of the events gain. A few large moves make the mean.
- **It fades within about 5 hours,** which agrees with the weaker result at 24 hours.

**After costs,** the part that matters for a strategy, in ATR per trade:

| Sample | Trades | Net (95 % interval) |
|---|---|---|
| All | 2,083 | +0.080 (+0.011 to +0.151) |
| Without the 3 best months | 1,900 | +0.042 (−0.020 to +0.108) |
| Since 20 May 2023, with costs measured on Hyperliquid | 1,197 | +0.036 (−0.021 to +0.090) |
| 2021 | 112 | +0.334 (+0.033 to +0.652) |
| 2022 | 540 | +0.194 (+0.000 to +0.379) |
| 2023 | 456 | −0.048 (−0.189 to +0.088) |
| 2024 | 666 | +0.029 (−0.040 to +0.117) |
| January to March 2025 | 267 | +0.103 (+0.074 to +0.139) |

- **The information is better established than the profit.** Most of the profit is in 2021 and 2022, 2023 loses, and the median trade
  loses about 7 bps.
- **These figures are flattered.** This is the best of four cells, and the choice used the same data. Only the year
  left unread can say whether something remains. It has 883 signals (a count; no return was read), enough
  to see an effect like this one before costs about nine times in ten, but a net gain of 0.08 ATR only about four.

### No strategy was registered on it

**Decided on 25 December 2026, before reading any return of the year left unread.** A strategy on `crowd`, with
its exact definition in H18, would have been trial number 7. It was not registered, because one year of data could not
confirm a gain of a realistic size. The rule was fixed before the calculation: register only if the
criteria pass at least half of the time for a net gain of 0.08 ATR per trade, the one measured above.

The calculation (`H18.strategy_power`) draws 1,000 years of 883 trades from whole months of the signals of 2022 to
March 2025, with their real spread and clustering, and sets their mean net gain to a given value. The criteria are those
of H14 with N = 7: the bootstrap of the net return, that of the excess, and a Deflated Sharpe Ratio above 0.95.

| Net gain per trade, in ATR | 0 | 0.036 | 0.08 | 0.12 | 0.16 | 0.20 |
|---|---|---|---|---|---|---|
| Sharpe ratio | 0.0 | 0.6 | 1.3 | 2.0 | 2.7 | 3.3 |
| Bootstrap of the net return passes | 5 % | 18 % | 44 % | 70 % | 89 % | 97 % |
| **All three pass, 1 year** | 0 % | 1 % | **6 %** | 21 % | 45 % | 72 % |
| All three pass, 3 years | 1 % | 3 % | 27 % | 75 % | 98 % | 100 % |
| All three pass, 5 years | 0 % | 6 % | 55 % | 97 % | 100 % | 100 % |

- **The "about four times in ten" above** is the bootstrap alone. The deflation for seven trials, which every strategy
  must pass, takes it to 6 %.
- **Cheaper execution would not solve it.** The whole effect before costs is 0.16 ATR. Even if trading were free, a year would
  confirm it less than half of the time.
- **Neither does sharing the risk** among the signals of the same four hours: 7 % instead of 6 %.
- **These figures are optimistic.** They leave out the rules on drawdown and assets, and the gain of 0.08 is itself flattered. Since
  costs are measured on Hyperliquid it is 0.036, which would pass 1 % of the time.
- **What this means.** The signal is neither confirmed nor rejected as a strategy. A test that nearly always says no
  teaches nothing, and it would have used up the only unread year. That year and the hold-out stay unread. The count of
  strategy trials stays at 6.

---

## H19: the same coin on two venues

**Run:** 25 December 2026, clean tree. Validation `a55807e`, research `df21922`, confirmation `eb16a36` (the code of
`b6ea898`; the later commits add documents and the trial registry). Strategy trial number 7. The hold-out was not
opened.

**Verdict: rejected in the confirmation year.** Holding a coin where funding is lower and selling it where it is
higher earned 8.2 % a year over the Treasury bill from May 2023 to March 2025 and met every criterion. From April
2025 to March 2026 the same rule returned 0.4 % a year less than the bill. The position works as designed, with
almost no price risk, but the difference in funding that pays for it shrank to about what the costs and the bill take.

**Validation, passed.** Of 2,000 books with random sides per coin and month, the two tests accept 4.4 % (at most
6 %) and 0.7 % once deflated. The gross mean is 0.9 standard errors from zero. In the two harsher draws they accept
11.9 % (one side per position) and 6.5 % (one side per month), 2.8 % and 1.1 % deflated.

| | Research, 2023-05-27 to 2025-03-31 | Confirmation, 2025-04-01 to 2026-03-31 |
|---|---|---|
| Net return over the bill, % a year (95 % interval) | **+8.2** (+3.1 to +14.0) | **−0.4** (−3.1 to +3.2) |
| z, and the value it needs | 3.51 (3.00, seven trials) | −0.30 (1.645) |
| Bootstrap p | 0.005 | 0.546 |
| Funding collected, % a year | 17.0 | 6.4 |
| Change of the price gap | +0.3 | +0.4 |
| Fees · slippage · transfers | 2.6 · 1.2 · 0.2 | 2.4 · 0.6 · 0.1 |
| Treasury bill | 5.1 | 4.0 |
| Volatility, % a year | 1.2 | 0.7 |
| Maximum drawdown, % of the capital | 1.1 | 1.6 |
| Lowest margin (at least 0.10) | 0.13 | 0.18 |
| Positions · coins open on average | 241 · 8.6 | 126 · 8.1 |
| Worst mean without one coin, % a year | +6.3 (DOGE) | −0.8 (XRP) |
| Ranks 1-5 · 6-10, % a year | +6.6 · +10.1 | −0.9 · +0.5 |

Returns are over all the capital locked on both venues, idle or not.

| Quarter | 2023 Q3 | Q4 | 2024 Q1 | Q2 | Q3 | Q4 | 2025 Q1 | Q2 | Q3 | Q4 | 2026 Q1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Net over the bill, % in the quarter | +1.0 | +5.3 | +4.4 | +0.7 | −0.7 | +3.3 | −1.0 | −0.1 | +1.2 | −0.6 | −0.9 |

- **The gain came from a few hot months.** December 2023, March 2024 and November 2024 make 8.5 of the 15.2 points
  of the research period. Without them it is positive but less than half. Since January 2025 only one quarter in five beats
  the bill.
- **Costs are not what broke it.** They were lower in the second year, and without any slippage on Binance the result
  would be −0.1 %. The funding collected fell by more than half.
- **The confirmation could have seen a smaller gain.** Its two tests pass 82 % of the time with a true gain of 4 % a year
  and 48 % with one of 2 %. Its interval leaves out the 8.2 % of research. It does not leave out 2 % or 3 %, nor a loss.

**Checked, because either result could come from bad data:**

- **Funding.** The archive's hourly rates against those that Hyperliquid's public API reports as settled, 20 days in
  each of eight months from July 2023 to February 2026, for four or five coins: the sums agree within 0.02 points and the correlation is
  0.998 or more.
- **Prices.** Both legs are read at the same minute. One minute of difference nearly doubled the noise in Bitcoin.
  The gap contributes 0.3 to 0.4 % a year, so the return does not come from the marks.
- **Look-ahead.** The signal and the positions pass the future-invariance test.

**What it does not say.** Whether the difference returns when leverage does is unknown. A rule that waits for hot
months would be a new trial, suggested by these results, and it would need data after them. The
model also leaves out the failure of a venue, forced deleveraging and one leg filling alone, all of which make the real
position worse than the one measured.

---

## H20: two small published effects in one book

**Run:** 25 December 2026, clean tree. Validation `fb7448b`, test `6cabbc8`. Strategy trial number 8. The hold-out was not
opened.

**Verdict: rejected.** Trading ahead of pension rebalancing and collecting the premium in VIX futures, at equal risk, earned 6.4 % a year
after costs from September 1997 to February 2023, with a volatility of 10 %. It fails two criteria. Its Sharpe ratio is not enough after
eight trials, and only 14 of 25 years are positive. Most of the gain comes from 2008 and March 2020.

**Almost all of this period was already in the two studies.** Even a pass would have been a replication. The new evidence was the
sealed period, which stays closed.

**Validation, passed.** Of 2,000 books with displaced positions, the two tests reject 4.4 % and 5.1 % (at most 6 %), and the mean is 0.3
standard errors from zero. With one random side per month they reject 6.2 % and 4.4 %.

| Criterion | Needed | Over cash | Over the average position | |
|---|---|---|---|---|
| z of the Sharpe ratio | 3.10 | 2.68 | 2.48 | **Fails** |
| Deflated Sharpe Ratio | > 0.95 | 0.89 | 0.85 | **Fails** |
| Bootstrap p | < 0.05 | 0.023 | 0.029 | Passes |
| Positive years, of 25 | 2/3 | 14 (56 %) | 13 (52 %) | **Fails** |
| Lowest mean without a decade, % a year | > 0 | +3.6 | +3.6 | Passes |
| Lowest mean of a piece alone, % a year | > 0 | +4.7 | +5.2 | Passes |
| Maximum drawdown, % of the capital | ≤ 30 | 20.5 | | Passes |
| Piece 1 from 2011, filled at 16:10 · decided at 15:30, % a year | > 0 | +3.9 · +3.4 | | Passes |

| | Rebalancing, from 1997 | VIX futures, from 2007 | Book |
|---|---|---|---|
| Net return, % a year (95 % interval) | +4.7 (+0.1 to +10.0) | +6.6 (+1.3 to +12.9) | **+6.4** (+1.4 to +12.5) |
| The same over the average position | +5.2 (+0.7 to +10.3) | +5.7 (−0.5 to +13.3) | +6.4 (+1.2 to +13.1) |
| Sharpe ratio, net | 0.47 | 0.66 | 0.63 |
| Costs, % a year | 1.8 | 2.4 | |

The two pieces have a correlation of 0.12.

**Registered examinations.** They decide nothing, since it had already failed:

| | Net, % a year | Sharpe ratio |
|---|---|---|
| As registered | +6.4 | 0.63 |
| Twice the costs | +3.8 | 0.37 |
| One more session of delay | +2.4 | 0.25 |
| Without 2008 and March 2020 | +1.9 | 0.24 |

- **Three months make 57 % of the total:** March 2020 (+51 points), October 2008 (+30) and August 2011 (+13), out of 163.
- **Outside the crises there has been little since 2012.** Without 2020, those years add about 8 points in ten years.
- **Rebalancing cannot wait.** With one more session of delay it loses 1.1 % a year. The VIX piece loses nothing (+7.3 %).
- **Before 1997** the rebalancing rule loses 3.8 % a year before costs. The study finds no effect there either.

**Is the shortfall an error?** Checked after the run against figures the studies publish, with no new trial:

- **VIX futures: replicated, and then it faded.** Without the extra session of delay, the rule earns 18.0 points a year before costs in 2007-2011,
  exactly what the study's tables add up to. From 2012 to 2023, with the registered delay, it earns 3.7 against 1.8 of costs, and 1.3
  without March 2020: less than it costs.
- **Rebalancing: the same signals, a smaller gain.** The mean, volatility, persistence and correlation of both signals are close to the
  published ones, and so is the volatility of the strategy (9.24 % against 9.17 %). The gain before costs is 6.1 % a year for each unit,
  against 10.2 %. The series differ: here, the whole market at 16:00 and a yield of 15:30; there, both futures. How much of the
  gap comes from that was not separated.

**What it does not say.** It does not show that the effects do not exist: both means are positive, and with two thirds of the published gain the
test passed 57 % of the time. It says that a book of the two is not established after eight trials, and that whoever held it
would have lived through many flat or losing years waiting for a crisis. Trading it only in turbulent markets, or only one of the pieces, would be
a new trial suggested by these results.

---

## H21: weekend gaps in currencies

**Run:** 25 December 2026, clean tree. Validation `edf1ae9`, test `d8f81d8`. Strategy trial number 9. The hold-out was not
opened.

**Verdict: rejected, on all seven criteria.** After a weekend gap of more than 20 bp, seven currencies did not come back between 19:00 on Sunday and 3:00 on Monday. On
average they moved slightly further away. Trading against the gaps lost 11.4 % of the capital from January 2003 to February 2023, and 4.5 % before costs.

**Validation, passed.** Of 2,000 histories with one random side per weekend, the two tests reject 5.05 % and 4.8 % (at most 6 %), and the mean is 0.6 standard errors
from zero.

| Criterion | Needed | Result | |
|---|---|---|---|
| z of the Sharpe ratio | 3.17 | −4.74 | **Fails** |
| Bootstrap p | < 0.05 | 0.9995 | **Fails** |
| Positive years, of 20 | 14 | 5 | **Fails** |
| Mean since 2013, bp per weekend | > 0 | −1.1 | **Fails** |
| Best mean without a currency, bp per weekend | > 0 | −1.7 | **Fails** |
| Total without the three best weekends, % of the capital | > 0 | −13.0 | **Fails** |
| Maximum drawdown, % of the capital | ≤ 2.6 | 12.1 | **Fails** |

| 481 weekends | Mean, bp of capital per weekend (95 % interval) |
|---|---|
| Before costs | −0.9 (−2.0 to +0.0) |
| **As registered** | **−2.4** (−3.5 to −1.3) |
| Until 2012 | −3.2 (−4.9 to −1.6) |
| Since 2013 | −1.1 (−2.2 to −0.2) |

**Where it comes from.** The share undone is the gain before costs over the size of the gaps, both weighted like the book. A negative share means that the price moved further away.

| | Positions | Share of the gap undone | Before costs, % of the capital | Net, % of the capital |
|---|---|---|---|---|
| All | 1,131 | −9 % | −4.5 | −11.4 |
| Gaps of 20 to 60 bp | 969 | −11 % | −2.8 | −8.1 |
| **Gaps over 60 bp** | 162 | −8 % | −1.7 | −3.3 |
| Until 2012 | 713 | −12 % | −3.7 | −9.2 |
| Since 2013 | 418 | −5 % | −0.8 | −2.2 |

- **The largest gaps were not the exception.** The power rested on them being undone as much as the others. Neither group was.
- **Six of seven currencies lose before costs.** USDJPY undoes 7 % of its gaps, which does not pay its costs.
- **The five registered examinations also lose:** twice the costs (−3.8 bp), one hour later (−2.5), without 2008 (−1.8), since 2016 (−1.6) and without the dollar as a common
  factor (−1.7).

**Is it an error?** The gain before costs was computed again from the minutes with separate code, which does not use `src/gaps.py`. It gives the same 1,131 positions and the same total. The three best and
three worst weekends include known ones: on 9 May 2010, when the European rescue fund was announced, the gaps kept growing.

**What it says.** This rejection is informative, unlike one for lack of power. The interval of the share undone goes from about −20 % to 0 %, taking the size of the gaps as fixed. It excludes the third that was assumed, and
also the fifth.

**What it does not say:**

- **That the published studies are wrong.** They look at the days that follow, on other data and with the gap chosen differently. A reversal before 19:00, or later in the week, was not
  tested here.
- **That trading with the gap pays.** Before costs the opposite position would have gained 0.9 bp per weekend, less than the 1.4 of its costs, and the interval touches zero. It
  was registered that the sign would not be turned round.

**What follows from it.** Two ideas on hold rest on the same reason, that prices overshoot when few people trade. Weekend moves of stock perpetuals (DATA §13) assumed the same third. That figure
now has evidence against it in the closest market with a long history, although not in stocks themselves. Tokenised gold and the euro at weekends, never prepared, are dropped.

---

## H22: Japanese payment days in the dollar against the yen

**Run:** 25 December 2026, clean tree. Validation `2551c14`, map `7658098`. This is a map, not a strategy, with 3 cells: the count of strategy trials stays at 9. The
payment days of 2015 onwards were not read.

**Verdict: the effect exists, and no strategy follows from it under the registered rule.** On payment days, from 2003 to 2014, the rise of the dollar before 9:55 in Tokyo plus its
fall until 12:00 is 7.8 bp larger than on the other days of the same year. The rule asked for about 9.0. At two thirds of 7.8 bp, a strategy would be confirmed in 2015-2023 only
25 % of the time (50 % required), so the line is closed.

**Validation, passed with little room.** On 2,000 sets of random dates among the days that do not pay, p is below 0.05 in 5.9 % in the cell that decides and in 5.6 % and 4.8 % in the
others (at most 6 %); 4.2 % of the sets have a discovery (at most 6 %).

**The cells,** in basis points before costs, signed as published. 836 payment days and 1,986 other days. The larger p decides.

| Cell | Effect (95 % interval) | p, months · random dates | Years with its sign | Mean of payment days | Mean of other days | Discovery |
|---|---|---|---|---|---|---|
| **`both`** | **+7.8** (+5.3 to +10.5) | 0.0001 · 0.0001 | 12 of 12 | +10.9 | +3.1 | **yes** |
| `before`, rise to 9:55 | +5.7 (+3.5 to +7.9) | 0.0001 · 0.0001 | 10 of 12 | +6.8 | +1.1 | **yes** |
| `after`, fall to 12:00 | +2.2 (+0.5 to +3.8) | 0.009 · 0.010 | 9 of 12 | +4.1 | +2.0 | **yes** |

| | 2003 | 2004 | 2005 | 2006 | 2007 | 2008 | 2009 | 2010 | 2011 | 2012 | 2013 | 2014 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `both` | 5.4 | 8.7 | 9.7 | 10.2 | 0.5 | 16.2 | 1.2 | 11.8 | 11.7 | 2.0 | 12.6 | 4.3 |
| `before` | 4.0 | 5.9 | 3.9 | 7.5 | −1.0 | 11.3 | −3.2 | 12.0 | 9.1 | 2.6 | 13.5 | 2.3 |
| `after` | 1.4 | 2.8 | 5.8 | 2.7 | 1.6 | 4.9 | 4.3 | −0.2 | 2.6 | −0.7 | −0.9 | 2.0 |

| Question | Needed | Result | |
|---|---|---|---|
| Does it differ? | p < 0.0124 and a discovery | 0.0001 | Yes |
| Is it stable? | 8 of 12 years | 12 | Yes |
| Does it exceed costs? | 2.33 bp | 7.8, and 10.9 without subtracting other days | Yes |
| Does the payment explain it? | Four comparisons | All four hold | Yes |
| **Would a strategy have power?** | 50 % at two thirds of the effect | **25 %** (1 % to 81 % at the ends of the interval) | **No** |

**The comparisons,** all on `both`. The first four belong to the fourth answer; the rest decide nothing.

| Comparison | Payment days | Effect (95 % interval) | p, months |
|---|---|---|---|
| With the same weekday | 836 | +6.6 (+3.5 to +10.0) | 0.0002 |
| With the days just before and after a payment day | 836 | +7.2 (+4.6 to +10.0) | 0.0001 |
| Without Fridays | 473 | +6.6 (+3.7 to +9.6) | 0.0001 |
| Without the last payment day of each month | 695 | +7.9 (+5.2 to +10.8) | 0.0001 |
| Only Fridays, against other Fridays | 363 | +6.7 (+0.6 to +13.3) | 0.041 |
| Only the last payment day of each month | 141 | +7.3 (+1.3 to +13.3) | 0.019 |
| Without Mondays | 730 | +9.0 (+6.2 to +12.1) | 0.0001 |
| Without 2008 | 765 | +7.1 (+4.7 to +9.4) | 0.0001 |
| Without the three best months | 819 | +7.0 (+4.5 to +9.5) | 0.0001 |
| The day before, as if it paid | 845 | +2.9 (+0.4 to +5.4) | 0.027 |
| The day after, as if it paid | 767 | −0.6 (−3.0 to +1.6) | 0.60 |
| Month ends that do not pay | 50 | −0.5 (−24.6 to +17.6) | 0.96 |

**Attempts to break it,** logged as a diagnostic (`H22.checks`):

- **Is it an error?** Separate code, which shares only the price reader and the list of holidays, gives the same days and the same effects to the last decimal.
- **A few large days?** No. With the extremes clipped at 1 % and 99 % it is +7.7. The median payment day gives +11.0 against +3.4, and 67 % of them are positive against 56 %.
- **Does it fade?** Slightly at most: +8.5 in 2003-2008 and +7.2 in 2009-2014.
- **Look-ahead?** The dates and the hours are known years before. The prices are the first quoted at each hour.
- **The day before also shows something,** +2.9 bp. Some buying may come a day early, or it may be chance: it is one of several descriptive figures without correction.

**What it says.** The published effect repeats with an official calendar and fixed hours, close to the 7.4 bp deduced from a study of later years. It is not Fridays, the end of the month
or 2008. Most of it is before the fixing.

**What it does not say:**

- **That it makes money.** The spreads of 2003-2014 were not those of the 2.33 bp, which were measured in 2015-2022. No profit was computed.
- **That it is still there.** Nothing after 2014 has been read, and the effect is public.
- **That it is new.** Ito and Yamada studied almost the same years.

**The rule turned out stricter than it had to be, and it stands.** It subtracts from the gain what the dollar does on any other day, and then subtracts the costs too. A strategy earns the
whole move of a payment day, 10.9 bp here, and pays costs once; against a random day, both would pay the same costs. With two thirds of 10.9 bp the same calculation gives 87 % instead of 25 %. This
was noticed after seeing the result, so it changes nothing here: the line stays closed. Reopening it would be an explicit exception to a registered rule, and would have to be recorded as one.
The years 2015-2023 have not been read, so a test on them would still be honest.

---

## H23: a strategy on Japanese payment days, prepared and not run

**26 December 2026.** Validation at `ea21295`. As the exception of [PROTOCOL.md](PROTOCOL.md) §14, one strategy would have been tested on 2015 to February 2023: on payment days, long
USDJPY from 3:00 in Tokyo (8:00 on Mondays) to 9:55, and short until 12:00.

**Status: stopped before registration.** Its validation had to give at most 6 % of false alarms, and two of its three tests gave more. The strategy count stays at 9, and **no price of a
payment day after 2014 has been read.**

| Test, 2,000 histories without any effect | False alarms | Limit | |
|---|---|---|---|
| Against the other days, on random dates | 5.05 % | 6 % | Passes |
| Sharpe ratio against zero, before deflation | 6.45 % | 6 % | **Fails** |
| Bootstrap of the mean by months, against zero | 6.45 % | 6 % | **Fails** |

**Why it failed: mostly the draw, not the tests.** Afterwards the rate was measured with many more histories (`H23.calibration` in the registry).

| Histories | Sharpe ratio | Bootstrap |
|---|---|---|
| 40,000, dates and sides from independent generators | 5.3 % | 5.1 % |
| 16,000, both from one seed, as in the validation | 5.4 % | 5.3 % |

- **The validation had a defect:** it drew dates and sides from the same seed. It is corrected, and the second row shows that it does not explain the failure.
- With 2,000 histories the rate has an error of 0.5 points, so a sound test also exceeds 6 % now and then.
- **The failure stands all the same.** The limit was fixed beforehand, and this second measurement was made because the first one failed. Accepting it would be another exception, on top of
  the one already made, and it has to be decided as such.

**Power,** if it were run: the chance of meeting the eight criteria at once, with 1,000 histories built from the noise of the other days. Gains are before costs, which average 2.34 bp.

| Assumed gain of payment days · of other days, bp | All criteria | Sharpe ratio, z over 3.22 | Beats the other days |
|---|---|---|---|
| 7.3 · 2.1, two thirds of H22 | **83 %** | 84 % | 98 % |
| The same, with 10 % more noise | 73 % | 74 % | 95 % |
| 5.2 · 0, the other days no longer rise | **26 %** | 26 % | 98 % |
| 7.4 · 0, the published effect | 86 % | 87 % | 100 % |
| 7.3 · 7.3, payment days are like any other | 3 % | 84 % | 3 % |
| None | 0 % | 0 % | 3 % |

---

## H24: a reversal system on three timeframes

**Run:** 26 December 2026, clean tree. Validation `1f1c113`, map `cbe4b63`. This is a map, not a strategy, with 22 cells: the count of strategy trials stays at 9. Crypto from 2023 and the other
markets from 2015 were not read.

**Verdict: nothing in the system beats chance, and it loses its costs.** There is no discovery in the 22 cells; the smallest p-value is 0.10. Before costs the 3,481 `day` trades earn −0.006 R each, the
same as random entries with the same daily idea, stop and exit. After costs they lose 0.10 R, or 0.08 R with the exit in parts. No group and exit gives the three answers, so no strategy is proposed
and the line is closed.

**The entry against random ones, and the money after costs,** in R (95 % interval). Neither the difference nor the p-value includes costs.

| Group | Trades | Exit | Against random entries | p | Stable | After costs | Pays |
|---|---|---|---|---|---|---|---|
| `day` crypto | 782 | `whole` | +0.04 (−0.03 to +0.11) | 0.30 | yes | −0.03 (−0.09 to +0.04) | no |
| | | `parts` | +0.06 (−0.02 to +0.14) | 0.20 | yes | −0.01 (−0.08 to +0.08) | no |
| `day` currencies | 2,032 | `whole` | −0.03 (−0.07 to +0.01) | 0.10 | no | −0.11 (−0.15 to −0.08) | no |
| | | `parts` | −0.01 (−0.05 to +0.03) | 0.54 | no | −0.10 (−0.14 to −0.06) | no |
| `day` indices | 445 | `whole` | −0.02 (−0.09 to +0.06) | 0.66 | no | −0.10 (−0.18 to −0.02) | no |
| | | `parts` | −0.01 (−0.11 to +0.08) | 0.77 | no | −0.09 (−0.18 to −0.00) | no |
| `day` gold | 112 | `whole` | +0.10 (−0.06 to +0.28) | 0.24 | yes | −0.07 (−0.23 to +0.10) | no |
| | | `parts` | +0.16 (−0.03 to +0.37) | 0.13 | no | −0.02 (−0.21 to +0.19) | no |
| `day` silver | 110 | `whole` | −0.04 (−0.19 to +0.13) | 0.65 | no | −0.32 (−0.51 to −0.12) | no |
| | | `parts` | −0.00 (−0.15 to +0.16) | 0.99 | no | −0.31 (−0.49 to −0.11) | no |
| `swing` all | 48 | `whole` | +0.02 (−0.17 to +0.21) | 0.84 | no | −0.01 (−0.20 to +0.18) | no |
| | | `parts` | +0.08 (−0.16 to +0.33) | 0.55 | yes | +0.06 (−0.17 to +0.30) | no |

47 of the 3,576 signals have no result, because the price opened beyond a limit or the data end first.

**Does the exit in parts improve on the plain one, trade by trade?** Not measurably. It adds between 0.01 and 0.08 R before costs in every group, always the same sign, and never more than chance allows.
Over all `day` trades together it is +0.02 R, a figure without a registered test and far below the costs.

| | crypto | currencies | indices | gold | silver | `swing` |
|---|---|---|---|---|---|---|
| `parts` less `whole` | +0.02 | +0.01 | +0.01 | +0.05 | +0.02 | +0.08 |
| p | 0.22 | 0.25 | 0.69 | 0.27 | 0.71 | 0.24 |

**Does any step add something?** No. All the steps use the same stop and objective, so only the moment differs. Pooled `day` markets, before costs.

| Step | Entries | Over an entry at any moment, R | Over the step before, R (95 % interval) | p |
|---|---|---|---|---|
| `level`, a daily idea alive | 23,812 | −0.004 | −0.004 (−0.013 to +0.006) | 0.45 |
| `turns`, change of structure in 1 hour | 8,133 | +0.008 | +0.012 (−0.007 to +0.031) | 0.24 |
| `retraced`, retracement of 1/3 | 7,188 | +0.012 | +0.004 (−0.018 to +0.027) | 0.75 |
| `signals`, turn in 5 minutes and pivots | 3,486 | −0.012 | −0.024 (−0.055 to +0.006) | 0.14 |

- These are the most precise figures of the map. By the intervals no step adds more than about 0.03 R, and costs are 0.09 R on average.
- Just before the filter of pivots the entries stand at −0.003 R, so neither the turn in 5 minutes nor the filter helps.
- By group, `retraced` is slightly above zero in currencies and crypto (+0.03 and +0.04) and below it in indices (−0.06). These are 25 more comparisons without correction, their signs disagree, and none pays
  the costs.

**Against what users of such rules report.** `day`, after costs:

| | Reported | `whole` | `parts` |
|---|---|---|---|
| Wins | 57 % | 61 % | 45 % |
| Mean win, % of price | 1.19 | 0.71 | 1.10 |
| Mean loss, % of price | 0.68 | 1.30 | 0.95 |
| Mean trade, R | +0.57 | −0.10 | −0.08 |

- **The wins are there, and they mean nothing.** Before costs `whole` wins 61.9 % of the time. With objectives this close and no edge at all, chance alone wins 62.5 %. To pay the costs it would have to be 67.8 %.
- The difference is in the size: the mean loss is almost twice the mean win, and users report the opposite.
- They report about 77 trades a year. Here there are about 170 a year in currencies and 260 in crypto, over all the symbols of each group.

**Described only,** deciding nothing:

- **Reward of 1.25 or more,** the least users say they accept: 292 `day` trades, 44 % of wins, −0.01 R after costs with `whole` (−0.16 to +0.14) and +0.04 with `parts` (−0.14 to +0.22). In crypto it is +0.14 and
  +0.22 on 93 trades, all of it from 2022, and negative without the three best months. This is not a finding to pursue.
- **Longs and shorts:** −0.09 and −0.11 R with `whole`.
- **Years:** with `whole`, 2 of the 15 are above zero, both by less than 0.03 R. In currencies the last two, 2013 and 2014, are the worst.
- **Without the three best months** every group is negative with both exits.
- **Financing is small,** under 0.01 R in `day` and under 0.02 R in `swing`. Fees and spread are what matter.

**What it does not say:**

- **Gold and `swing` are not settled.** Their intervals still allow 0.2 R over random entries. There is no sign of it, only too few trades to exclude it. In crypto, currencies, indices and silver
  the intervals of both exits stay below that.
- **It is one definition of each step.** Traders describe the system without numbers, and someone who trades it by eye may see something that these rules do not. That is not testable here.
- The variants of the same system (limit orders, wedges, entries in a gap, other timeframes) were not measured. They are not tried as a rescue.

---

## H25: map of prices

**Run:** 26 December 2026, clean tree. Validation `aed36f8`, map `cfa33d4`. This is a map, not a strategy, with 11 cells: the count of strategy trials stays at 9. Crypto from 2023 and the other
markets from 2015 were not read.

**Verdict: nothing seen in any cell.** There is no discovery; the smallest p-value of the eleven is 0.25. Touching a level, opening with a gap or completing a classical figure is followed by what follows a comparable moment
without them. No cell gives the three answers, so no strategy is proposed and nothing is retouched.

**Every cell,** before costs, with its 95 % interval. A level is positive if price bounces, a gap if it closes, and a figure if it earns more than random entries.

| Cell | Events | Difference | Interval | p | Stable | Cost | Plain mean less cost | Could a difference above the cost be hidden? |
|---|---|---|---|---|---|---|---|---|
| `level swing`, indices | 1,533 | +0.02 ATR(1h) | −0.09 to +0.14 | 0.68 | no | 0.19 | −0.18 | no |
| `level channel`, indices | 1,523 | −0.04 ATR(1h) | −0.14 to +0.07 | 0.52 | no | 0.22 | −0.18 | no |
| `level swing`, metals | 408 | −0.13 ATR(1h) | −0.43 to +0.17 | 0.37 | yes | 0.40 | −0.20 | yes |
| `level channel`, metals | 637 | −0.08 ATR(1h) | −0.25 to +0.07 | 0.29 | no | 0.46 | −0.35 | no |
| `opening_gap`, indices | 3,609 | +0.005 ATR(1d) | −0.018 to +0.029 | 0.66 | no | 0.039 | −0.033 | no |
| `double`, currencies | 2,031 | −0.00 R | −0.04 to +0.03 | 0.94 | no | 0.03 | −0.04 | yes |
| `head_shoulders`, currencies | 1,379 | −0.02 R | −0.07 to +0.04 | 0.53 | no | 0.05 | −0.07 | yes |
| `triangle`, currencies | 1,748 | +0.01 R | −0.06 to +0.07 | 0.88 | no | 0.06 | −0.05 | yes |
| `wedge`, currencies | 4,685 | −0.00 R | −0.04 to +0.04 | 0.97 | no | 0.06 | −0.07 | no |
| `flag`, currencies | 3,353 | −0.02 R | −0.09 to +0.04 | 0.48 | no | 0.07 | −0.09 | yes |
| `double`, crypto | 843 | +0.03 R | −0.02 to +0.08 | 0.25 | no | 0.02 | +0.01 | yes |

The plain mean is that of the figure as traded, and of a level or a gap in the direction of its difference. The last column asks whether the interval, on either side of zero, reaches the cost of a round trip.

**How firm is the no:**

- **Figures in currencies: firm against what users of such rules expect.** They were assumed to earn 0.2 R, a third of what is reported, and the widest interval ends below half of that. Only
  in `triangle` does the interval admit a gain above the cost, and by less than 0.02 R. In `double`, `head_shoulders` and `flag` it passes the cost on the losing side alone.
- **Opening gaps in indices: firm.** Neither closing the gap nor following it covers the costs, even at the ends of the interval.
- **Levels in indices: firm at the size of the costs.** A reaction of 0.1 ATR(1h) could exist and would not pay.
- **Levels in metals: nearly so.** Only a break after a `swing` of 0.40 to 0.43 ATR(1h) stays inside the interval and above the cost. The mean is a third of that.
- **`double` in crypto: not settled at the size of its costs.** 0.2 R is excluded, but costs are only 0.02 R, and the interval reaches 0.08. The mean, +0.03 R, is above the cost and cannot be told from chance (p = 0.25). Without its three best months
  it is +0.003 R, and only 3 of its 5 complete half-years are positive. It is also the cell whose test was the most generous in the validation.

**Described only,** deciding nothing. These are intervals without any correction for the number of comparisons.

| Split fixed beforehand | Difference, R (95 % interval) | Signals |
|---|---|---|
| `head_shoulders`, neckline that slopes with the trade | −0.08 (−0.16 to −0.00) | 528 |
| `head_shoulders`, neckline against it or flat | +0.02 (−0.05 to +0.10) | 851 |
| `double` in currencies, two / three lows or highs | +0.02 (−0.03 to +0.07) / −0.02 (−0.06 to +0.03) | 810 / 1,221 |
| `double` in crypto, two / three | +0.08 (+0.01 to +0.14) / −0.01 (−0.09 to +0.08) | 403 / 440 |
| `triangle`, break before / after two thirds | −0.04 (−0.13 to +0.05) / +0.03 (−0.06 to +0.12) | 653 / 1,095 |

- **Two of the eight intervals leave zero out by a little,** `double` with two lows in crypto and heads and shoulders whose neckline slopes with the trade. They were not cells, and the first is not repeated in currencies. They are not findings to pursue.
- **Longs and shorts:** the only interval that leaves zero out is that of shorts at `channel` in metals, a break of −0.23 ATR(1h), half of its cost.
- **Years:** no figure in currencies has the same sign in more than 2/3 of them.
- **Balanced controls** (H17) change the level cells by at most 0.07 ATR(1h), always below the costs.

**Signals lost:** 6 of the 13,202 signals of figures in currencies have no result, because the price opened beyond a limit. In crypto 102 of 945 have none, nearly all because the coin was in the universe too briefly to have 20 random entries.

**What it does not say:**

- **It is one definition of each figure.** Someone who draws them by eye may choose differently. That needs another test, with a person who decides without seeing what follows.
- **The figures were judged in seven currencies until 2014,** and one of them in crypto. The other 14 combinations of a figure and a market have too few signals to be judged (DATA §20), and are neither confirmed nor rejected.
- **A figure may still change how prices move without earning anything,** which is what Lo, Mamaysky and Wang report. Only the money was measured.

**Still unknown, and published as such:** trend, H14 to H16 outside crypto, low closes, weekend gaps in metals and the discretionary play, for lack of power (DATA §19 and §20).

---

## H26: shares bought by their own insiders, prepared and not run

**26 December 2026.** Validation at `1453324`. This is a map (PROTOCOL §10 and §20) with two cells, both at 91 days: any purchase by an officer or a director, and purchases by two people within 30 days.

**Status: stopped before registration.** Its validation on random shares gave more false alarms than allowed. **No gain of a purchase has been computed, nor its sign,** and nothing from 2017 on was read. Nothing is
known yet about whether these shares do better than others.

**The validation.** In 200 maps, each purchase is replaced with a share that no insider bought, drawn from the same session and the same groups of both controls. The reference is the 5.8 bp that the controls leave (DATA §22).

| | Result | Limit | |
|---|---|---|---|
| p < 0.05, both cells | 9.5 % | 7.5 % | **Fails** |
| p < 0.05, worst cell (`together`) | 16.5 % | 12 % | **Fails** |
| Maps with a discovery | 12.0 % | 7.5 % | **Fails** |

| Cell | Purchases replaced | Mean of the maps | Error from map to map | Error that the test sees | p < 0.05 |
|---|---|---|---|---|---|
| `any` | 17,615 | 3.5 bp | 12.1 bp | 14.3 bp | 2.5 % |
| `together` | 5,572 | **34.4 bp** | 21.9 bp | 26.2 bp | **16.5 %** |

**Why it failed: `together` is off centre, and the draw cannot say if that is chance.** This was measured afterwards, on shares that nobody bought.

- **The error by quarters is not the problem.** It is larger than the one seen from map to map in both cells.
- **The 200 maps are not 200 independent samples.** Few shares meet every condition on the same session: 6 in the median, and only one for 14 % of the purchases. All the maps draw from those same few, so they share their luck.
  In `together` those shares average 35.8 bp, with an error of 12.2.
- **With more shares the excess is smaller.** In the same groups over the whole month, with about 85 shares for each purchase, `together` leaves 13.5 bp (error 6.3), and over all the sessions 7.7 (error 1.8). `any` leaves 10.5 (3.5) and 5.8 (1.1).
- **A sound test would fail this validation about 17 % of the time,** by an approximation that includes the shared luck. An excess as large as that of `together` would still be rare, about one time in fifty.
  A real bias of the controls on the dates when several insiders buy is not ruled out.

**The failure stands.** The limits and the draw were fixed beforehand, and these figures were looked at because the validation had failed. Another draw would be an exception, and has to be decided as such. It would also be weaker
evidence than a first one: the figures over the whole month already suggest that it would pass.

**`together` was already the weaker cell** (DATA §22). Its error by quarters holds here, so its power stays at 86 %. What fails is its centre: an excess of 28 bp is a third of the assumed effect of 84.
`any` alone would have met the limit of a cell. It is not run alone, because the limits were set for the map as a whole.

---

## H27: what is left of seven published effects in stocks

**26 December 2026.** Registered in `e3b8ab0`, validated at `f24f7a1` and run once at `e3b8ab0`. This is a map (PROTOCOL §10 and §21) with one cell: US stocks, January 1994 to December 2023, 360 months.

**Verdict: nothing seen, by the rule fixed beforehand.** The good groups of the signals already published gained 8.5 bp a month more than all the shares of their size. The p-value is 0.049 and 0.0125 was required, and the gain was positive in 19 years of 30,
one fewer than required. **It does not show that nothing is left:** the interval goes from almost zero to 17.2 bp.

| Answer | Result | Required | |
|---|---|---|---|
| It exists | 8.5 bp a month, 95 % interval 0.3 to 17.2, p = 0.049 | p < 0.0125 | **No** |
| Stable by years | 19 of 30 | 20 | **No** |
| Stable by signals | 6 of 7 | 5 | Yes |
| It pays | 8.5 bp | 4.1 bp | Yes |
| It beats the whole market | 14.9 bp before costs, 10.8 after | Above 0 | Yes |

**How much was lost.** During the samples of their studies these groups gained 22.7 bp. What was measured later is 37 % of that, close to the 42 % that McLean and Pontiff find. The test had 38 % of power for an effect of that size, so this outcome was the likely one if they are right.
Two thirds of the published gain, 15.1 bp, is still inside the interval.

**After costs, 4.4 bp a month remain, 0.5 % a year.** With what trading cost in the past, 11.6 bp a month, the gain would not have paid.

**Described, deciding nothing.** Basis points a month, before costs:

| | Gain | 95 % interval | p |
|---|---|---|---|
| Without the 3 best months | 5.7 | -2.1 to 13.6 | 0.16 |
| **Before 2009** | **14.2** | 0.6 to 29.4 | 0.054 |
| **From 2009** | **2.8** | -6.3 to 11.9 | 0.55 |
| The largest fifth of companies alone | 7.7 | -6.4 to 21.8 | 0.28 |
| Without the two signals rebuilt every month | 5.9 | -3.1 to 15.1 | 0.20 |
| Against the whole market | 14.9 | 1.1 to 28.5 | 0.034 |
| Without `value` | 9.4 | -3.1 to 22.8 | 0.16 |
| Without `momentum` | 6.4 | -2.1 to 15.1 | 0.14 |
| Without `accruals` | 13.0 | 2.4 to 23.7 | 0.016 |
| Without `volatility` | 8.2 | -0.3 to 17.3 | 0.066 |
| Without `issuance` | 7.9 | -0.4 to 16.6 | 0.069 |
| Without `investment` | 7.8 | -0.6 to 16.7 | 0.077 |
| Without `profitability` | 8.0 | -0.7 to 17.0 | 0.078 |

- **Three months of 360 hold a third of the gain.**
- **Since 2009 the gain does not cover its costs,** although all seven signals count by 2014. The two halves are too noisy to say that they differ.
- **Against the market the figure is larger** because it also includes the difference in size: three fifths in equal parts against a market where the largest companies weigh most.
- `accruals` takes away more than any other. It is not removed: with thirteen variants in the table, one with a p-value of 0.016 is not evidence, and it would not pass 0.0125 either.

**Each signal alone, without power to judge it** (DATA §23). Every interval includes zero:

| | Gain | 95 % interval |
|---|---|---|
| `value` | 3.6 | -19.5 to 26.5 |
| `momentum` | 13.1 | -19.4 to 45.7 |
| `accruals` | 3.2 | -9.3 to 15.7 |
| `volatility` | -0.4 | -36.8 to 37.1 |
| `issuance` | 8.1 | -9.8 to 26.3 |
| `investment` | 7.2 | -12.2 to 28.1 |
| `profitability` | 13.3 | -4.3 to 30.6 |

**Checks.** On random groups the test gives 4.5 and 5.6 % of false alarms, under its limits (HYPOTHESES, H27). A separate calculation from the original files, sharing no code, gives the same 8.48 bp and 19 years. A delay of one month could not be tested: the library does not say which companies are in each group.

**The strategy outside the United States is closed without being registered,** and those regions and everything from 2024 stay sealed. The rule asked for every answer. Apart from the rule, two thirds of 8.5 bp are 5.7, exactly what it was expected to cost there.
Its power would have been under the 7 % that DATA §23 gives for a gain of 9.5 bp.

---

## H28: stocks that repeat by calendar month, in the years nobody measured

**26 December 2026.** Registered in `6403c55`, validated at `688ef07` and run once at `6403c55`. This is a map (PROTOCOL §10 and §22) with one cell: 57 US portfolios, 1938-1962 and 2012-2023, 444 months.

**Verdict: an effect that does not pay.** The six portfolios that did best in a calendar month during the 20 years before gained 28.3 bp more in that month than in the rest of the year. It holds in years that the study did not measure, so it was not an
accident of the ones it did. It costs 38.7 bp a month to follow, and **most of it comes from January**.

| Answer | Result | Required | |
|---|---|---|---|
| It exists | 28.3 bp a month, 95 % interval 11.6 to 44.0, p = 0.0014 | p < 0.0167 | Yes |
| Stable by years | 26 of 37 | 25 | Yes |
| Stable by periods | 33.3 bp in 1938-1962 and 17.9 in 2012-2023 | Both above 0 | Yes |
| It is the month | Plain gain of 30.8 bp, against -0.4 for the best of the other months | Above | Yes |
| It pays | 28.3 and 30.8 bp | 38.7 bp | **No** |

It is 65 % of the 43.5 bp that the same rule gives in the years of the study, almost exactly the two thirds assumed.

**Described, deciding nothing.** Seasonal gain in basis points a month, before costs:

| | Gain | 95 % interval | p |
|---|---|---|---|
| **January** | **206.4** | 101.3 to 316.5 | 0.0006 |
| **February to December** | **12.1** | -2.3 to 25.6 | 0.09 |
| 1938-1962 | 33.3 | 11.0 to 51.8 | 0.002 |
| **2012-2023** | **17.9** | -6.5 to 42.0 | 0.15 |
| Without the 3 best months | 21.7 | 5.0 to 37.1 | 0.009 |
| Without the size portfolios | 20.8 | 6.6 to 34.2 | 0.004 |
| 1940s | 38.4 | 13.1 to 62.4 | 0.002 |
| 1950s | 49.0 | 31.4 to 66.7 | 0.0001 |
| 1960-1962 | 50.0 | Three years only | |
| 2012-2019 | 14.7 | -13.7 to 47.0 | 0.30 |
| 2020-2023 | 24.2 | -15.3 to 63.7 | 0.35 |

The two years of the 1930s lost 95.6 bp a month. Two or three years are too few for an interval. Plain gains: 14.7 bp in 2012-2023 (-9.1 to 38.4), and 31.2 bp between the best of the month and the best of the other months (6.0 to 52.9, p = 0.011).

- **January holds 61 % of the gain, in one month of twelve.** The other eleven alone cannot be told from zero. They are not the cell `no_january`, which had no power and was not run: here their control includes January. What is confirmed is therefore
  mostly that some groups do well every January, long known for small companies. The rest may exist, smaller than these years can show.
- **It is not only size.** Without the ten size portfolios, 20.8 bp remain. Small companies also sit inside the other families, so this does not rule them out as the cause.
- **Three months of 444 hold a quarter of the gain,** and the rest still stands.
- **Whether it is still alive cannot be known.** In 2012-2023 it has the right sign and less than half the cost, with an interval that includes zero. The two periods are too noisy to say that they differ.
- **It fails its costs by a third,** with costs of today and in the average of both periods. In 1938-1962, when it was largest, trading was much dearer.

**Checks.** The signal ends eleven months before each purchase, so neither the future nor a late order can explain it; a test changes everything after that date and gets the same signal. On calendars with their months shuffled, the test gives 4.1 % of
false alarms. A separate calculation from the original files, sharing no code, gives the same 28.31 and 30.80 bp and 26 years. The portfolios include the companies that disappeared.

**No strategy follows, and Europe, Japan and Asia Pacific stay sealed to this idea.** The rule asked for every answer in `tradable`, the cell of portfolios that are easy to buy. It was not run, because its power was 78 % and 80 % was required. Apart from
the rule, replacing 80 % of a book every month needs a gain that these years do not show since 2012.

---

## H29: the classical effects before 1972

**27 December 2026.** Registered in `fd2501f`, validated at `ad0fc5a` and run once at `fd2501f`. This is a map (PROTOCOL §10 and §24) of 25 candidate cells, of which eight had power. Monthly gains of finished portfolios, stock indices since 1800 and commodities since 1878, until December 1971. Later years stay closed.

**Verdict: the eight cells exist and are stable, in years before their first studies.** Momentum and carry give the four answers. Trend gives three, because no second source has it. **This confirms published results; it discovers nothing,** and it was not a blind test: the authors had already published
positive results for most of these years. **Nor does it say that any of them works today.**

Gains in basis points a month, before costs. The p-value is 0.0001 in every cell, the smallest that 10,000 resamples can give.

| Cell | Gain | 95 % interval | Sharpe ratio | Assumed | Complete decades above 0 | Second source | Gain, % a year | Cost today, % a year | All four |
|---|---|---|---|---|---|---|---|---|---|
| Trend, stock indices | 80.3 | 64.5 to 97.1 | 0.90 | 0.41 | 17 of 17 | **Not confirmed** | 9.6 | 0.9 | No |
| **Momentum, stock indices** | 46.4 | 33.5 to 59.2 | 0.56 | 0.41 | 16 of 16 | Yes | 5.6 | 1.5 | **Yes** |
| **Carry, stock indices** | 46.3 | 32.1 to 60.8 | 0.55 | 0.58 | 15 of 16 | Yes, just | 5.6 | 2.8 | **Yes** |
| Trend, commodities | 41.5 | 21.2 to 62.5 | 0.52 | 0.59 | 8 of 9 | **Not confirmed** | 5.0 | 2.4 | No |
| **Momentum, commodities** | 51.3 | 35.9 to 67.7 | 0.62 | 0.41 | 8 of 8 | Yes | 6.2 | 3.7 | **Yes** |
| Trend, `all` | 98.7 | 76.4 to 122.1 | 1.16 | 0.69 | 9 of 9 | **Not confirmed** | 11.8 | 2.4 | No |
| **Momentum, `all`** | 79.5 | 62.4 to 97.5 | 0.92 | 0.52 | 8 of 8 | Yes | 9.5 | 3.7 | **Yes** |
| **Carry, `all`** | 47.8 | 29.8 to 66.5 | 0.57 | 0.62 | 6 of 7 | Yes | 5.7 | 4.9 | **Yes** |

A decade counts as complete with its 120 months, and some portfolios miss a few. `all` is stock indices plus commodities over the root of two: the sum of other cells, not more evidence.

**Trying to break them.** Basis points a month, with the 95 % interval:

| Cell | Since 1875 | Since 1920 | Without the 3 best years | Without the world wars | Interval with blocks of ten years |
|---|---|---|---|---|---|
| Trend, stock indices | 97.6 (75.8 to 121.0) | 103.2 (68.5 to 141.2) | 73.5 (59.2 to 87.9) | 81.6 (64.6 to 99.2) | 62.8 to 100.5 |
| Momentum, stock indices | 63.3 (46.2 to 80.7) | 59.6 (36.3 to 82.5) | 42.6 (29.8 to 55.0) | 43.7 (30.0 to 57.4) | 29.7 to 65.1 |
| Carry, stock indices | 52.6 (32.2 to 73.4) | **29.7 (-0.2 to 60.1)** | 41.5 (27.9 to 54.9) | 47.9 (33.7 to 62.6) | 30.3 to 61.5 |
| Trend, commodities | The same | 48.5 (19.3 to 76.9) | 33.4 (14.0 to 51.8) | 42.3 (20.5 to 64.0) | 25.6 to 59.1 |
| Momentum, commodities | The same | 54.7 (35.7 to 76.0) | 43.9 (29.9 to 57.7) | 53.7 (36.7 to 70.7) | 35.5 to 69.3 |
| Trend, `all` | The same | 107.3 (75.3 to 142.9) | 87.6 (68.2 to 107.3) | 102.8 (79.3 to 127.4) | 77.3 to 127.3 |
| Momentum, `all` | The same | 80.8 (57.6 to 105.7) | 71.8 (56.4 to 87.2) | 78.9 (60.5 to 97.8) | 60.4 to 103.8 |
| Carry, `all` | The same | 40.0 (13.7 to 67.1) | 39.7 (23.1 to 56.0) | 51.3 (32.2 to 71.5) | 25.7 to 70.1 |

**By decade,** basis points a month. An asterisk marks a decade with missing months; 1878-1879 and 1970-1971 are two years.

| | Trend, stocks | Momentum, stocks | Carry, stocks | Trend, commodities | Momentum, commodities | Trend, `all` | Momentum, `all` | Carry, `all` |
|---|---|---|---|---|---|---|---|---|
| 1800s | 60.8 | 18.7 | 44.6 |  |  |  |  |  |
| 1810s | 40.7 | 1.9 | 9.6 |  |  |  |  |  |
| 1820s | 22.3 | 0.6 | 39.9 |  |  |  |  |  |
| 1830s | 62.2 | 18.5* | 14.6* |  |  |  |  |  |
| 1840s | 116.7 | 39.8 | 50.1 |  |  |  |  |  |
| 1850s | 75.3 | 17.3 | 52.8 |  |  |  |  |  |
| 1860s | 22.0 | 25.4 | 70.2 |  |  |  |  |  |
| 1870s | 80.7 | 126.8 | 42.6 | 53.1 | 68.0 | 108.7 | 142.4 | 61.9 |
| 1880s | 100.2 | 30.2 | 88.6 | 15.7 | 20.3 | 81.9 | 35.7 | 60.1 |
| 1890s | 74.0 | 34.5 | 48.2 | 30.9 | 82.3 | 74.2 | 82.6 | 53.5 |
| 1900s | 105.6 | 95.7 | 104.0 | 81.9 | 46.6 | 132.6 | 100.6 | 79.5 |
| 1910s | 84.5 | 79.0 | 75.4 | -1.0 | 35.3 | 59.1 | 80.8 | 32.9 |
| 1920s | 113.5 | 61.7 | 40.9 | 32.7 | 30.4 | 103.4 | 65.2 | 25.6 |
| 1930s | 100.7 | 15.6 | -39.7 | 29.6 | 54.8 | 92.1 | 49.8 | -23.9 |
| 1940s | 53.9 | 47.3 | 14.5 | 46.6 | 11.8* | 71.1 | 40.9* | 33.3* |
| 1950s | 193.9 | 115.6 | 41.5 | 84.6 | 93.2 | 196.9 | 147.6 | 62.0 |
| 1960s | 63.9 | 43.4 | 84.8 | 44.9 | 59.6 | 76.9 | 72.8 | 123.6* |
| 1970-1971 | 54.2 | 131.8 | 63.3 | 69.2 | 159.4 | 87.3 | 205.9 | 70.4 |

- **Carry is the weakest.** In stock indices since 1920 its interval reaches zero (p = 0.053), and it lost 39.7 bp a month in the 1930s. In `all` it beats its cost by 0.9 points a year, and the lower end of its interval, 3.6 %, does not cover the 4.9 %. Since 1920 it earned 4.8 % and would not have covered it.
- **"It would pay" compares averages.** Carry in `all` is the only cell whose interval includes its cost. Trend in commodities clears it by little (2.5 % against 2.4 % at the lower end). The costs come from made-up markets, and nobody could trade at them before 1972.
- **Trend in stock indices has twice the ratio assumed,** and is above the smaller published one, 0.62. That is a reason for care. No second source has it, many old prices are averages of a month at which nobody could have traded, and slow markets repeat their moves. Skipping a month
  removes the false trend of averages (DATA §27). A constant position in a rising market explains at most 0.07 of the ratio in 1927-1971, if the market earns 0.4; before that it is not known.
- **The oldest half century is the least solid.** Momentum in stock indices earned 1 or 2 bp a month in the 1810s and 1820s, with two or three markets. From 1875 on it is stronger.
- **Before 1926 nobody checks the source,** and in commodities both sources read the same reports.

**The other 17 cells: `cannot be known`,** which is not "there is nothing". None was run, and no gain of theirs was read.

| Cells | Reason |
|---|---|
| Bonds: trend, momentum, value, carry and calendar month | The two sources do not agree before 1950 |
| Value: stock indices, commodities, currencies and `all` | Power of 1 to 8 % |
| Calendar month: stock indices, commodities and `all` | Power of 14 to 38 % |
| Carry: commodities (37 %) and currencies until 1939 (75 %) | Power |
| Trend (55 %) and momentum (12 %): currencies until 1939 | Power |
| Calendar month: currencies | No published figure to assume |

**Checks.** On 2,000 maps with random signs by year, 5.2 % of p-values were below 0.05 and 1.8 % of the maps had a discovery. A separate calculation from the original file, sharing no code, gives the same eight gains, and the same intervals within 1 bp. Neither the use of future prices nor the markets that
disappeared can be checked: the file has finished portfolios, not prices.

**What follows.** Trend, momentum and carry pass to a study of the money, the costs and the power of a portfolio, trend with its source unconfirmed. Value and the calendar month do not. No strategy follows from this map alone, and whether these effects outlived their publication is another question, still not measured here.

---

## H30: the cheap class of two

**27 December 2026.** Registered in `fd8b741`, validated there and run once at `f9763b0`. This is a map (PROTOCOL §10 and §27) of two candidate cells, of which one had power. 439 cases in 20 companies with two classes of shares that receive the same, from July 2009 to December 2016. Nothing from 2017 on was opened.

**Verdict: nothing is seen, and it would not pay.** After a separation of more than 2 %, the cheap class gained 14.4 basis points on the dear one in five sessions, with p = 0.18 against the 0.025 required, and below the 39 it costs to change one for the other. **This is not "there is nothing":** the map sees 34 bp or more 80 % of the time, and a smaller effect may exist.

| Answer or check | Result | Met |
|---|---|---|
| It exists | 14.4 bp, 95 % interval -6.6 to 36.5 by months. p = 0.18 by months, 0.12 by companies, 0.09 with displaced signals; the largest counts | **No** |
| It is stable | Positive in 6 years of 8, and in 14 of the 18 companies with five cases or more | Yes |
| It pays | 14.4 bp against 39.2 | **No** |
| Not from stale prices | One fresh session later: 11.0 bp (-19.0 to 41.4) | Yes |
| Not from three companies | Without Discovery, Zillow and Under Armour: 2.6 bp (-19.4 to 24.8) | Yes, barely |

**The largest gain is false.** In August 2014 the price of one class of Discovery shows a split two sessions before the other. The rule counts the limit, 25 %, as a gain. It was found after the run, and the registered figure is not changed. That one case of 439 gives 5.7 of the 14.4 bp.

**Described only.** Basis points, 95 % interval by months. The column without the false case was computed after the run:

| Cases | Number | Gain | Interval | Without the false case | Cost |
|---|---|---|---|---|---|
| All | 439 | 14.4 | -6.6 to 36.5 | 8.7 (-9.8 to 27.7) | 39.2 |
| Companies with a quoted spread | 327 | 16.9 | -4.6 to 41.7 | 9.3 (-8.3 to 27.3) | 17.6 |
| Companies without one | 112 | 6.9 | -51.7 to 65.4 | The same | 102 |
| Both classes traded every day of 2013 | 314 | 18.4 | -4.1 to 44.1 | 10.4 (-8.2 to 28.8) | 15.9 |
| Without the 3 best months | 412 | 1.6 | -15.4 to 17.8 | The same: it is in one of them | |
| Only exits on time | 419 | 15.8 | -5.9 to 39.6 | | |
| Without one company, lowest and highest | | 6.6 to 20.5 | | | |

- **It does not cover the cost in the companies with a real quote either:** 16.9 bp against 17.6, and about half of it without the false case.
- **By companies instead of months, two of these intervals leave zero out:** 3.0 to 37.3 with a quote, and 4.7 to 40.6 where both trade every day. They are two views among many, with few companies, and the largest p-value is the one that counts. They are written down and are not a finding.
- **Three months give nearly all of it:** November 2009, August 2014 and September 2015.
- **Which class moves cannot be told.** Against the mean of all the shares of the list, the cheap class rose -3.7 bp (-41.4 to 34.8) and the dear one fell 12.2 (-24.8 to 48.9), in the 437 cases where neither class has a split. Nothing suggests that whoever only buys would collect the gain. Against holding half of each class, holding only the cheap one earns half of the gain by construction, about 7 bp for each case.

| Year | 2009 | 2010 | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 |
|---|---|---|---|---|---|---|---|---|
| Cases | 6 | 92 | 78 | 19 | 16 | 41 | 94 | 93 |
| Gain, bp | 132 | -2 | -25 | 2 | 40 | 77 | 26 | 14 |

2014 is 17 bp without the false case.

| Company | Cases | Gain, bp | Company | Cases | Gain, bp |
|---|---|---|---|---|---|
| Viacom | 54 | 9 | Central Garden | 13 | -1 |
| HEICO | 48 | 5 | Rush | 13 | -19 |
| Discovery | 47 | 79 (26 without the false case) | Brown-Forman | 12 | 47 |
| 21st Century Fox | 44 | 3 | Under Armour | 12 | 56 |
| SunPower | 35 | -57 | Alphabet | 8 | 11 |
| Liberty Global | 33 | -1 | Lennar | 6 | 8 |
| IDT | 27 | 19 | Liberty Media | 5 | 15 |
| Molex | 21 | 7 | Liberty Broadband | 3 | 120 |
| News Corp | 21 | 17 | Blackhawk | 2 | 27 |
| Zillow | 20 | 50 | | | |
| Comcast | 15 | 8 | | | |

**The other cell, 20 sessions: `cannot be known`.** It had a power of 63 % and was not run. No gain of it was read.

**Checks.**

- **Validation:** on 1,000 maps with invented prices, p was below 0.05 in 0.8 % (5 sessions) and 0.1 % (20 sessions), with no discovery and a limit of 6.1 %. It passes, but far below the 5 % expected: asking for the largest of three p-values makes the test strict, and it may miss effects a little above 34 bp.
- **A separate calculation** from the original files, sharing only the list of companies and the calendar, gives the same 439 cases and the same 14.4 bp.
- **Sessions:** the SEC publishes no file on two days a year on which the market opens. The code does not count those 16 sessions, so a few cases last one more. Counting them, 13.5 bp.

**What follows.** The idea is closed without variants: no other threshold, period or list. No strategy is prepared, and 2017-2023 stays unread for this idea. The spreads of 2013 remain useful to check costs of US stocks (DATA §29).

## H31: choosing countries every month

**Outcome (27 December 2026): nothing is seen, and what the study found is not there in these years.** Half of the money in the third of the countries that rose most and half in the cheapest third earned **0.3 points a year less** than the same amount in every country, from August 2011 to December 2020, before costs. The interval goes from -1.9 to 1.3 points and p is 0.71.
None of the four answers is met. Registered in `577ecf9`, run once, `H31` in the registry.

| Points a year over the same amount in every country | Gain | 95 % interval | p |
|---|---|---|---|
| **Half and half, Aug 2011 - Dec 2020, decides** | **-0.30** | -1.85 to 1.31 | **0.71** (months 0.71, exchanged countries 0.64) |
| Past gain alone, described | 0.53 | -2.10 to 3.24 | 0.71 |
| Book value alone, described | -1.12 | -3.46 to 1.29 | 0.35 |

**How to read it.** Unlike other maps that saw nothing, this one says something about the size. The assumed effect, 2.5 points, is outside the interval, and so is half of the published figure, 1.9. A gain of up to 1.3 points a year remains possible.

**The rule is a good copy of the study.** In January 1978 to July 2011, which counts as no evidence, it earned what was published or close:

| 1978 - July 2011 | Here | Published, over the mean of the thirds |
|---|---|---|
| Past gain | 3.2 (0.9 to 5.6) | 4.6 |
| Book value | 3.2 (1.2 to 5.2) | 2.8 |
| Half and half | 3.2 (1.7 to 4.7) | 3.7 |

The same rule, data and countries went from 3.2 points a year to -0.3 when the sample of the study ended. This does not tell why: the effect may have worn out once it was public, it may have been partly luck, or these may be nine bad years for it.

**Answers.**

| Question | Answer | Figure |
|---|---|---|
| Does it exist? | No | p = 0.71, negative |
| Is it stable? | No | Positive in 4 of 9 complete years, with 6 required |
| Does it hold without its best parts? | No | Without each country, from -0.6 to 0.2; without the three best months, -0.9; a month later, -0.4 |
| Does it pay? | No | The cost is 0.35 points a year, on top |

| Year | 2011, 5 months | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 |
|---|---|---|---|---|---|---|---|---|---|---|
| Points | -1.0 | -1.3 | 2.4 | -3.4 | 1.2 | -0.5 | -0.2 | 2.2 | -3.3 | 1.1 |

**Described as well:** in local currency, -0.7 (-2.3 to 0.9); August 2011 to March 2016, -0.7; April 2016 to 2020, 0.1; without Ireland and New Zealand, the two countries without a fund, -0.9 (-2.5 to 0.7).

**Checks.**

- **Validation:** of 2,000 random books with the same turnover, 3.4 % had p below 0.05, with a limit of 5.8 %; 4.1 % with the bootstrap alone, with a limit of 12 %.
- **A separate calculation** from the original file, without sharing code, gives the same -0.30, 0.53 and -1.12, and the same three figures for 1978-2011.
- **The age of the ratio does not explain it.** It is between six and eighteen months old, but it was the same in 1978-2011, when book value earned more than published.

**Limits.** Nine years are few. The United States is not in the file. And the fair comparison is the same amount in every country, not an index weighted by size: a rule can beat the world index and not this reference.

**What follows.** The idea is closed without variants: no other third, window or mix. Choosing countries does not enter the portfolio of published effects by this route. What was found in stock indices before 1972 (H29) stands, but it is not evidence for recent years. From January 2021 on nothing was opened.

---

## H32: chart signals on daily closes of stock sectors

**Outcome (27 December 2026): one cell of fourteen meets every answer, by very little, and leaves nothing after costs.** A sector that closes below its lowest close of 60 sessions does **0.27 % worse** than the others in the next 20 sessions (26.7 bp, 95 % interval from 14.1 to 39.2, p = 0.0001). A round trip costs 0.26 %.
The strategy that would follow has a 0 % chance of meeting its criteria, so it is not registered. In the other thirteen cells no effect is established. Registered in `a21b5aa`, run once, `H32` in the registry.

Basis points for each signal over the other sectors, times the side of the chart: positive means that the chart was right.

| Signal | Sessions | Cases | Gain | 95 % interval, months | p | Exists | Against cases alike (p) | 1963-1999 | Stable | Pays |
|---|---|---|---|---|---|---|---|---|---|---|
| `high 252` | 5 | 2,599 | -5.0 | -13.3 to 3.2 | 0.3291 | No | -7.3 (0.230) | 0.7 | No | No |
| `high 252` | 20 | 2,597 | 10.0 | -9.4 to 29.7 | 0.3841 | No | 15.0 (0.266) | 20.9 | No | No |
| `low 252` | 5 | 1,477 | 5.3 | -13.2 to 23.5 | 0.5723 | No | 17.4 (0.123) | -13.4 | No | No |
| `high 60` | 5 | 8,352 | 2.8 | -2.6 to 8.4 | 0.3188 | No | 6.4 (0.078) | 7.7 | No | No |
| `high 60` | 20 | 8,348 | 8.8 | -2.2 to 19.8 | 0.1357 | No | 10.3 (0.162) | 17.3 | No | No |
| `low 60` | 5 | 6,528 | 4.6 | -3.0 to 12.0 | 0.2300 | No | 7.2 (0.087) | 9.2 | No | No |
| **`low 60`** | 20 | 6,523 | **26.7** | 14.1 to 39.2 | 0.0001 | Yes | 14.6 (0.043) | 28.6 | Yes | Yes |
| `average up` | 5 | 5,389 | -13.8 | -25.0 to -4.2 | 0.0175 | No | -10.2 (0.066) | -6.1 | Yes | No |
| `average up` | 20 | 5,382 | -20.6 | -35.6 to -5.8 | 0.0101 | No | -14.0 (0.119) | -13.2 | No | No |
| `average down` | 5 | 5,327 | -1.2 | -7.7 to 5.0 | 0.7519 | No | -2.0 (0.600) | -5.5 | No | No |
| `average down` | 20 | 5,321 | 6.9 | -6.4 to 19.3 | 0.3114 | No | 0.8 (0.922) | 6.3 | No | No |
| `double` | 5 | 1,787 | 6.7 | -4.8 to 18.5 | 0.2738 | No | 10.4 (0.124) | 5.8 | No | No |
| `double` | 20 | 1,785 | 30.8 | 8.1 to 54.5 | 0.0139 | No | 41.8 (0.002) | 17.0 | No | Yes |
| `head_shoulders` | 5 | 866 | 2.0 | -13.1 to 17.3 | 0.8351 | No | 0.4 (0.961) | 3.1 | No | No |

"Exists" is a discovery at 0.05 among seventeen candidates. "Stable" asks for the same sign in two thirds of the years and of the sectors.

**What each group says:**

- **New lows of 60 sessions: a real effect, in the direction of the chart, at 20 sessions.** At 5 sessions it is 4.6 bp and cannot be told from zero.
- **New highs: nothing is seen.** The largest gain that the intervals admit is 30 bp at 20 sessions for the high of a year, and 20 bp for the high of 60. With twelve sectors, a description without correction, both highs do earn at 20 sessions, 28 and 19 bp, with intervals above zero. That agrees with the published study and was not what this map tested.
- **The 200-day average: nothing in favour.** After crossing it upwards sectors did *worse* than the rest, 21 bp in 20 sessions, but p is 0.010 and a second discovery needed 0.006. The interval leaves out any gain for whoever follows that signal in these years.
- **Double tops and bottoms: not established.** 31 bp at 20 sessions, with p of 0.014 where 0.009 was needed for a third discovery. The same sign appears in 58 % of the years, and 67 % was required. It earned most in the 1920s and 1930s, and 9, 15 and 7 bp in the last three decades. Power was low for a small effect, so this is no proof of absence either.
- **Head and shoulders: nothing is seen** at 5 sessions, up to 17 bp.

### Trying to break the low of 60 sessions

| Check | Gain, bp | Holds |
|---|---|---|
| As registered | 26.7 | |
| One more day later | 27.4 | Yes |
| 1963-1999 alone | 28.6 (11.5 to 45.8) | Yes |
| Without its three best years (1932, 1934, 1999) | 20.4 | Positive, but below the cost |
| Without each sector in turn | 24.5 to 28.8 | Positive; below the cost without any of nine sectors |
| Without paper and business services | 29.5 | Yes |
| Twelve sectors instead of 49 | 21.1 (6.8 to 35.0) | Positive, but below the cost |
| Costs of 1.5 times, 39 bp | | **No** |
| Against the five cases most alike in past gains | 14.6 (0.4 to 28.8) | Barely: p = 0.043 |

- **It is not a stale price or a single moment.** It is positive in 54 of 72 complete years and in every decade but the first, which has three years.
- **Around half of it is ordinary momentum.** Sectors that had fallen as much without making the low also did worse. What is left for the low itself is 15 bp, close to not being told from zero.
- **That it pays is not established.** The gain is above the cost by 0.7 bp, and the interval starts at 14. On the made-up markets of the validation this same cell gave 1.1 bp without any effect, which is already more than that margin.
- **The cost counted is the least possible.** Whoever sells the sector to buy the others also pays for the others.

| Cell | Sessions | 1920s | 1930s | 1940s | 1950s | 1960s | 1970s | 1980s | 1990s | Without 3 best years | 12 sectors | Without paper and services |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `high 252` | 5 | 7.1 | -39.5 | -13.1 | 0.4 | -28.5 | 9.4 | 14.9 | 4.2 | -0.0 | 5.8 (-4.5 to 15.8) | -4.4 |
| `high 252` | 20 | 79.9 | -78.3 | 0.3 | 15.2 | -1.5 | 33.8 | 33.3 | 16.0 | 2.3 | 27.5 (6.7 to 49.0) | 12.9 |
| `low 252` | 5 | 60.5 | 42.0 | 4.5 | 15.9 | -12.4 | -3.7 | -25.0 | -13.7 | -4.1 | -1.1 (-20.2 to 17.2) | 1.6 |
| `high 60` | 5 | -18.7 | -2.6 | 3.2 | -0.1 | -0.8 | 16.5 | 11.3 | -3.0 | -0.2 | 6.4 (0.7 to 12.1) | 5.2 |
| `high 60` | 20 | 57.7 | -17.1 | -8.2 | 3.4 | 3.0 | 37.0 | 19.4 | 5.9 | 4.5 | 18.8 (7.3 to 30.3) | 14.7 |
| `low 60` | 5 | -22.1 | 0.9 | -1.3 | 5.0 | 1.6 | 10.9 | 20.7 | 0.0 | 2.0 | 13.8 (5.7 to 21.8) | 6.2 |
| `low 60` | 20 | -5.5 | 53.4 | 2.9 | 13.7 | 21.6 | 40.0 | 27.4 | 24.1 | 20.4 | 21.1 (6.8 to 35.0) | 29.5 |
| `average up` | 5 | -60.5 | -32.2 | -12.3 | -16.7 | -18.8 | -2.5 | 0.4 | -6.4 | -8.9 | 0.1 (-7.7 to 7.6) | -8.8 |
| `average up` | 20 | -46.5 | -53.1 | -12.6 | -8.9 | -65.5 | 13.0 | 6.0 | -22.2 | -15.0 | -4.5 (-21.0 to 12.1) | -13.8 |
| `average down` | 5 | 2.5 | 0.7 | 10.7 | 2.3 | -1.3 | -13.7 | 6.4 | -11.9 | 1.0 | 3.2 (-5.0 to 11.5) | -0.5 |
| `average down` | 20 | 8.3 | 14.9 | -9.9 | 13.6 | 31.0 | -9.6 | -1.7 | 14.6 | 1.0 | 14.0 (-2.6 to 30.6) | 6.3 |
| `double` | 5 | -19.1 | 6.6 | 22.0 | 2.7 | 22.9 | 13.3 | 13.8 | -15.8 | 2.4 | 9.7 (-4.3 to 23.4) | 8.2 |
| `double` | 20 | 191.1 | 82.0 | -23.1 | 23.4 | 59.2 | 8.9 | 15.4 | 6.8 | 18.3 | 36.1 (5.1 to 67.8) | 34.5 |
| `head_shoulders` | 5 | -9.2 | 18.6 | 7.8 | -5.2 | 9.1 | -22.7 | -15.0 | 17.2 | -2.6 | -1.8 (-22.4 to 18.0) | 3.2 |

### The strategy that would follow

Its rules were written with this result known and before its power was computed (PROTOCOL §29): twelve sectors, 2000-2023, 521 signals, as trial 10.

| Effect for each signal | Net, a year | Sharpe ratio | Chance of meeting every criterion |
|---|---|---|---|
| **17.8 bp, two thirds of the map, decides** | -0.15 % | -0.14 | **0 %** |
| 26.7 bp, the whole effect | 0.01 % | -0.01 | 0 % |
| 39.2 bp, the top of the interval | 0.24 % | 0.17 | 0 % |

With 50 % required, it is **not registered**. The count of strategy trials stays at nine. No gain of the rule from 2000 on was computed, and nothing from 2024 on was opened.

**Checks.**

- **Validation:** of 2,000 markets without direction, at most 4.9 % had p below 0.05 in any cell, with a limit of 5.8 %; 5.7 % with the bootstraps alone, with a limit of 12 %; and 0.9 % of the maps had a discovery.
- **A separate calculation** from the original file, without sharing code, gives the same gain in the eleven cells of levels and averages. The figures were not repeated that way.
- **A slip:** that calculation also printed `low 252` at 20 sessions, which had been left out for lack of power: 49 bp, without test or answers. It is said here because it was read. It is still `cannot be known`, it decides nothing, and it cannot be registered later on these years.

**Limits.** Closes only, no candles. A sector is an average of companies, so this does not answer for single shares. The funds whose cost is used did not exist in most of these years. The test was not blind to published work on highs.

**What follows.** Closed without variants: no other window, horizon, figure or set of sectors. For someone who already holds sectors, the result says that new lows of 60 sessions were not a bargain in 1927-1999. It is not a way to earn after costs.

---

## H33: a model that only sees the drawing of the price

**Outcome (27 December 2026): the drawing does say something, and it is mostly momentum. No cell meets every answer, and the idea is closed.** The third of the sectors that the model prefers does better than all of them by 15.0 bp every 20 sessions with 49 sectors and by 17.2 with 12, against costs of 13.7 and 14.3. Once the gains of the last 20, 60 and 250 sessions are taken out of its score, 5.2 and 4.0 bp are left, which cannot be told from zero.
Registered in `4727d02`, run once, `H33` in the registry. The model sees only the last 60 closes, from 0 at the lowest to 1 at the highest, and learns only from earlier years (PROTOCOL §30). January 1937 to December 1999, 824 periods.

Basis points a period over every sector at equal weight, before costs:

| | 49 sectors | 12 sectors |
|---|---|---|
| **Gain** (95 % interval) | 15.0 (7.0 to 22.7) | 17.2 (8.4 to 26.1) |
| p, the largest of three | 0.0025 | 0.0013 |
| Its cost | 13.7 | 14.3 |
| 1. It exists, over the two cells | Yes | Yes |
| 2. Stable: years with the same sign, 67 % needed | Yes, 78 % | Yes, 70 % |
| 3. One more day later | Yes, 13.4 | Yes, 15.4 |
| 3. 1963-1999 alone | Yes, 15.1 (2.9 to 26.8) | Yes, 18.3 (6.1 to 30.8) |
| 4. **Without the past gains** | **No**, 5.2 (-1.1 to 11.3), p = 0.10 | **No**, 4.0 (-3.3 to 11.3), p = 0.29 |
| 5. It pays its cost | Yes, by 1.3 | Yes, by 2.9 |

**What it says:**

- **There is information in the shape of 60 closes,** and a model that starts from nothing finds it with only the past. The gain is there in both cells, a day later and since 1963.
- **No sign that figures add anything.** What is left without momentum is about a third of the gain with 49 sectors and a quarter with 12. The likely reading, which was not measured, is that a drawing that ends near its top belongs to a sector that has risen, and what has risen tends to go on doing better, which was already known.
- **What is left would not pay either.** The intervals admit at most 11.3 bp in both cells, and those books cost 15.2 and 16.3 (DATA §32).
- **The whole gain hardly covers its cost.** The margin is 1.3 and 2.9 bp a period, and both intervals start well below the cost. That it pays is not established.

### Described, deciding nothing

| | 49 sectors | 12 sectors |
|---|---|---|
| Without its three best years | 11.9 (1946, 1969, 1973) | 13.5 (1960, 1973, 1974) |
| Without each sector, learning again | 12.7 to 16.8 | 15.6 to 21.7 |
| Above costs of 1.5 times | No, 20.5 | No, 21.4 |

| Decade, bp a period | 1930s | 1940s | 1950s | 1960s | 1970s | 1980s | 1990s |
|---|---|---|---|---|---|---|---|
| 49 sectors | 6.6 | 5.7 | 18.7 | 40.0 | 16.8 | -3.8 | 16.8 |
| 12 sectors | -9.8 | 18.6 | 11.6 | 39.0 | 9.5 | 10.0 | 24.0 |

Without the three best years neither cell covers its cost, and with 49 sectors that is also so without any one of three sectors (retail, cars and coal). The 1930s have three years. The 1960s are the best decade of both.

### What it can and cannot rule out

- **With 49 sectors, unlikely:** a shape of up to 60 closes, steady for decades, that adds much to momentum. In the exam with planted shapes the model found at least 95 % of the time one worth 35 bp. That exam was for the whole book. The one without momentum sees gains of 8.9 bp 80 % of the time, but how much of a planted shape survives in it was not measured, so this is not proof of absence.
- **With 12 sectors, much less:** a head and shoulders worth 35 bp would have been found only 55 % of the time, and one worth 70, 75 %.
- **Not answered:** shapes that worked for only some decades, longer than 60 sessions, with highs and lows of the day or volume, other horizons, and single shares, where the published study worked.
- **Part of a figure may be inside momentum.** Taking away past gains also takes away whatever a figure shares with them. The answer is about what the drawing adds, not about whether a figure is ever followed by a gain.

**Checks.**

- **Validation,** before registering: with the futures of other years, p was below 0.05 in at most 4.6 % of 2,000 maps in any book, with a limit of 5.8 %.
- **A separate calculation** from the original files, sharing no code but using the same random combinations, gives the same gain in both cells, a day later, since 1963 and the same share of years. Its first version gave other figures, because it divided by zero in inputs that never change; that was corrected in it, and the registered code was not touched. The book without momentum was not repeated that way.
- **It is not independent of H32.** Both use the same sectors and years, and the model sees where the last close is within its range, which is the signal that H32 found.

**What follows.** Closed without variants: no other window, horizon, model or set of sectors. No strategy is written, because no cell has every answer. The count of strategy trials stays at nine, and nothing from 2000 on was read.

---

## H34: choosing maturities inside the government debt of each country

**Outcome (27 December 2026): nothing is seen at the level required, and it would not have paid its costs.** The maturities that pay most and did best, against the others of the same country, earned **244 bp a year** before costs in the United Kingdom, Germany and Japan together, from October 1973 to December 1999. The interval goes from -31 to 513 and p is 0.080, with 0.025 required. Trading it cost 497 bp a year.
Two of the five answers are met. Registered in `55f9964`, run once, `H34` in the registry.

| Basis points a year, three countries at 5 % of volatility each | Gain | 95 % interval | p |
|---|---|---|---|
| **`half`, decides** | **244** | -31 to 513 | **0.080** (months 0.080, years 0.068) |
| Carry alone, described | 466 | 125 to 828 | 0.009 |
| Momentum alone, described | 22 | -313 to 343 | 0.90 |

**How to read it.** It does not show that there is nothing. The assumed gain, 465 bp, is inside the interval, and the map only sees 80 % of the time a gain of about 430 or more. It does say that the gain hardly could have paid: the top of the interval is 513 and the cost 497.

**Carry alone is not a discovery of this map.** Its p-value is below 0.025, but it had not been registered, because with 77 % of power it stayed under the 80 % fixed beforehand, and the rule is not changed after seeing the figure. It agrees with what was already published, and it does not pay either: 466 bp against a cost of 579.

**Answers.**

| Question | Answer | Figure |
|---|---|---|
| Does it exist? | No | p = 0.080 |
| Is it stable? | No | Positive in 17 of 26 complete years, with 18 required. Positive in the three countries, with two required |
| Does it hold a month later? | Yes | 162 bp, 66 % of the gain |
| Is it more than a fixed position? | Yes, just | What changes earns 136 bp, 56 % of the gain; the average positions earn 108 |
| Does it pay? | No | 244 bp against 497 |

The two answers that are met compare parts of a gain that is itself not established. On their own, neither the gain a month later (p = 0.25) nor that of what changes (p = 0.32) can be told from zero.

| Country | Gain, bp a year | 95 % interval | Sharpe ratio, before costs |
|---|---|---|---|
| United Kingdom | 50 | -147 to 242 | 0.12 |
| Germany | 149 | -24 to 318 | 0.34 |
| Japan | 84 | -72 to 240 | 0.24 |

Each country counts over its own months, so the three do not add up to the total. The Sharpe ratio assumed was 0.47.

**The rule is not a good copy of the study.** Carry in the United States, which decides nothing, has a Sharpe ratio of 0.25 until 1999, when 0.34 was required and 0.68 is published for 1971-2012. The years and the way of weighting are different, and this does not tell which of the two matters. So the result speaks of this rule, and less of the published one.

### Trying to break it

| | Gain, bp a year | 95 % interval |
|---|---|---|
| Without the United Kingdom | 208 | -4 to 419 |
| Without Germany | 132 | -120 to 379 |
| Without Japan | 185 | -59 to 420 |
| **Without its three best years, 1981, 1989 and 1995** | **42** | -230 to 304 |
| Without Japan before 1986 | 247 | -10 to 522 |
| October 1973 to 1979 | 74 | -200 to 337 |
| 1980s | 479 | -8 to 967 |
| 1990s | 114 | -403 to 599 |
| After costs | -254 | -536 to 45 |
| After costs one and a half times higher | -502 | -818 to -177 |
| After costs, at the prices of 2003 | 97 | -177 to 366 |

- **It depends on three years of 26.** Without them hardly anything is left.
- **It does not depend on one country,** nor on the first years of Japan.
- **With the prices of 2003 it would leave 97 bp,** which cannot be told from zero.

| Year | 1974 | 1975 | 1976 | 1977 | 1978 | 1979 | 1980 | 1981 | 1982 | 1983 | 1984 | 1985 | 1986 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Points | -0.3 | 4.4 | 2.6 | 4.4 | -1.9 | -4.2 | 6.0 | 11.0 | -5.7 | 2.3 | 3.5 | 5.4 | 5.3 |

| Year | 1987 | 1988 | 1989 | 1990 | 1991 | 1992 | 1993 | 1994 | 1995 | 1996 | 1997 | 1998 | 1999 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Points | 8.3 | -7.8 | 19.7 | -3.6 | 5.2 | -7.6 | 6.4 | -15.6 | 23.5 | 0.4 | 4.7 | 1.8 | -3.9 |

**Checks.**

- **Validation:** 2,000 maps with random signs by year gave 5.2 % of p-values below 0.05 and 4.1 % of maps with a discovery, both with a limit of 5.8 %.
- **A separate calculation** from the original files, without sharing code, trying one by one every corner of the weights and pricing Japanese bonds payment by payment, gives 243.9 bp for `half`, 466 for carry and 22 for momentum, the same three countries, 17 years of 26, and 162 a month later.

**Limits.** The curves are smooth fits and not prices at which anyone could trade, and errors that last more than a month could have invented part of the gain (DATA §33). The costs of these years are estimates.

**What follows.** The idea is closed without other maturities, windows or countries, and no strategy is written. From January 2000 on nothing was opened.

---

## H35: the payment cycle at the end of the month in US stocks

**Outcome (27 December 2026): the whole cycle existed in 1927-1979; its new part, before the end of the month, is not seen.** From three sessions before the last one of the month to three after it, stocks earned **14.4 bp a day** more than in the five sessions before (`cycle`). It meets the four answers. From T-3 to T-1 alone (`before`) the difference is 6.3 bp and p is 0.067, and it meets none.
Registered in `ef3d83b`, run once, `H35` in the registry.

| Basis points a day | Difference | 95 % interval, by years | p | Assumed |
|---|---|---|---|---|
| **`cycle`:** T-3 to T+3 less T-8 to T-4 | **14.4** | 10.3 to 18.7 | **0.0001** | 9.6 |
| **`before`:** T-3 to T-1 less T-8 to T-4 | **6.3** | 0.7 to 12.0 | **0.067** | 10.5 |

The p-value is the largest of three methods. In `before` it is that of random dates; by whole years it would be 0.032, which is why its interval leaves out zero.

| Question | `cycle` | `before` |
|---|---|---|
| Does it exist? | Yes | No, p = 0.067 |
| Is it stable? | Yes: 48 of 53 years, 14.6 and 14.2 in the halves | No: 35 of 53 years, with 36 required; 4.1 and 8.3 |
| Are both parts there? | Yes | No: T-3 to T-1 is not above the other days |
| Does it pay a round trip of today, 3.1 bp? | Yes: 47.7 bp a month over average days | No: -3.9 |

**It adds little to what was known,** as written beforehand for this case. That stocks rise in the last session of a month and the first ones of the next was already published for these years. The recovery before the end of the month, which was the new part, is not there:

| Mean day, bp | T-8 to T-4 | T-3 to T-1 | T to T+3 | Other days | All |
|---|---|---|---|---|---|
| | -4.9 | 1.4 | 15.6 | 1.7 | 2.7 |

- **The fall before is there, but it was not a cell.** T-8 to T-4 is 6.6 bp a day below the other days (3.1 to 10.0, p = 0.006, described). More than two thirds of the fall comes from one session, T-4. The other days are mostly from the first half of the month, already published as the better one.
- **T-3 to T-1 is an ordinary time:** 0.4 bp a day below the other days (-5.8 to 5.0). `before` was positive only because of what it is compared with.
- **It does not prove the reason.** Sales to meet payments would explain the fall, but the recovery comes with the new month and not before. And in most of these years a sale took another number of days to be paid.

**The copy of the study is good:** in July 1995 to 2013, -19 bp in the fall and +76 in the rise, against -17 and +77 published.

### Trying to break it

| Basis points a day | `cycle` | 95 % interval | `before` | 95 % interval |
|---|---|---|---|---|
| Without its three best months (a) | 12.8 | 9.2 to 16.5 | 4.4 | -1.0 to 9.5 |
| Without its three best years (b) | 12.2 | 8.7 to 15.7 | 3.5 | -1.4 to 8.1 |
| Without 1929-1933 | 15.8 | 11.9 to 20.1 | 9.2 | 4.5 to 14.4 |
| Every window one session earlier | 5.2 | 1.0 to 9.3 | -6.1 | -12.8 to 0.2 |
| Every window one session later | 16.3 | 12.0 to 20.9 | 12.8 | 6.5 to 19.6 |
| Months without Saturdays | 13.5 | 8.7 to 18.3 | 7.0 | 1.4 to 12.5 |
| Months with Saturdays | 15.6 | 8.9 to 22.5 | 5.3 | -4.0 to 15.2 |
| T on a Friday | 17.1 | 9.3 to 25.4 | 11.4 | 2.3 to 21.0 |
| T on another day | 13.1 | 7.8 to 18.6 | 3.9 | -3.9 to 11.7 |
| Windows moved with the time to deliver | 15.9 | 11.2 to 21.3 | 10.6 | 2.2 to 20.2 |
| 1927-1929 | 1.8 | -13.6 to 12.0 | -15.7 | -54.2 to 14.6 |
| 1930s | 16.8 | 2.5 to 31.9 | 2.2 | -16.6 to 23.4 |
| 1940s | 14.2 | 7.9 to 20.9 | 8.2 | -0.5 to 18.0 |
| 1950s | 15.3 | 8.2 to 23.8 | 9.8 | 3.7 to 17.9 |
| 1960s | 16.0 | 9.4 to 23.6 | 9.4 | 0.8 to 18.5 |
| 1970s | 13.3 | 4.7 to 22.1 | 8.3 | -0.6 to 18.2 |

(a) September 1938, November 1937 and May 1970. (b) 1937, 1951 and 1962 for `cycle`; 1937, 1951 and 1970 for `before`.

- **`cycle` does not break.** It does not depend on a few months, on the crash or on one decade. One session earlier it loses two thirds and stays positive: most of the gain comes from T-1 on.
- **`before` depends on three years** and on where T is placed. Without 1929-1933 it looks better, but those years were not to be chosen after seeing them. The idea is not rescued that way.
- **In units of the volatility before each month** `cycle` is 0.21 daily volatilities (0.15 to 0.26), so calm and nervous months agree.

**Checks.**

- **Validation:** 2,000 maps with random signs by year and 2,000 made-up markets gave 1.6 % and 3.3 % of maps with a discovery, with a limit of 5.8 %.
- **A separate calculation** from the original file, without sharing code, gives the same: 14.38 and 6.26 bp, and 48 and 35 years.

### Why it is not a strategy

It says that the effect existed before its study, not that it is alive. Nobody could trade the whole market in one order in those years, and the commissions were far higher. A [work of 2025](https://ideas.repec.org/a/eee/finlet/v71y2025ics1544612324014909.html), read only as a summary, says that the turn of the month disappeared in 2001.

It could only be tested in what stays sealed. This is the most that its chance of being confirmed could be, computed without opening any of it (`src.paycycle strategy`, rule in PROTOCOL §32). The true chance is lower, since only one of the criteria is counted:

| Sealed data | Gain left | Net, bp a month | Sharpe ratio | Ceiling of the chance | With a favourable correlation |
|---|---|---|---|---|---|
| United States, 2014 to March 2026 | Two thirds | 29 | 0.40 | 4 % | |
| | A third | 13 | 0.18 | 0 % | |
| Europe, Japan and Asia Pacific, 1990-2026 | Two thirds | 26 | 0.43 | 25 % | 41 % |
| | A third | 10 | 0.17 | 1 % | 2 % |
| **All of it** | Two thirds | 27 | 0.43 | 27 % | 44 % |
| | **A third, decides** | **11** | **0.17** | **1 %** | **2 %** |

**None reaches the 50 % required, so no strategy is proposed.** The cost does not decide here: it is the noise of seven days of stocks each month.

**As a piece of a book of several effects** it would add little. If the rest of the book had a Sharpe ratio of 0.7 and nothing in common with it, this piece would raise it to 0.72 with a third of the published gain and to 0.82 with two thirds. The book of PROTOCOL §25 has its pieces fixed, and this one is not added to it.

**Limits.** Before 1963 many shares did not trade every day, so part of a move could show up a session late. The figures of these tables that are not in the two cells were not registered as tests.

**What follows.** `before` is closed without other windows or markets. The years from 2014 and the other regions were not opened.

---

## H36: Japanese government bonds around their auctions

**Outcome (27 December 2026): the effect existed in 1989-2020 and meets the four answers, but only pays at a cost that most of these bonds do not have.** Bonds gained **0.26 units of noise** more in the five sessions after an auction than in the five before it, more than twice the 0.12 assumed. It was not there in 1989-1999. With the ten-year future, the one contract known to be cheap enough, almost nothing is left after costs since 2010, so no strategy is proposed.
Registered in `5ef682b`, run once, `H36` in the registry.

| | Effect | 95 % interval, by years | p | Assumed | Cost |
|---|---|---|---|---|---|
| **`japan`**, 1,058 auctions | **0.26** | 0.19 to 0.33 | **0.0001** | 0.12 | 0.116 |

The unit is the noise of ten sessions, from the 63 before the window. In price, it is 22 bp per auction on average: 10 in five years, 15 in ten, 32 in twenty and 41 in thirty.

| Question | Answer |
|---|---|
| Does it exist? | Yes, p = 0.0001, the smallest possible with 10,000 draws |
| Is it stable? | Yes: 26 of 32 years, with 22 required; 0.17 in 1989-2004 and 0.30 in 2005-2020 |
| Are both parts there? | Yes: a mean day is worth -0.05 daily volatilities before, 0.11 after and 0.04 on the other days |
| Does it pay? | Yes with the cost of the rule, 0.116. See below: that cost is a low one |

### Trying to break it

The checks written in the entry:

| | Auctions | Effect | 95 % interval | Positive years |
|---|---|---|---|---|
| Without its three best months (a) | 1,049 | 0.24 | 0.17 to 0.30 | 26 of 32 |
| Without its three best years (b) | 934 | 0.22 | 0.16 to 0.28 | 23 of 29 |
| Without 5 years | 807 | 0.24 | 0.16 to 0.31 | 26 of 32 |
| Without 10 years | 677 | 0.28 | 0.20 to 0.36 | 27 of 32 |
| Without 20 years | 789 | 0.27 | 0.18 to 0.35 | 26 of 32 |
| Without 30 years | 901 | 0.26 | 0.19 to 0.34 | 25 of 32 |
| Without the first and last five sessions of a month | 594 | 0.31 | 0.21 to 0.40 | 26 of 32 |
| Every window one session earlier | 1,058 | 0.28 | 0.20 to 0.35 | 27 of 32 |
| Every window one session later | 1,058 | 0.13 | 0.07 to 0.18 | 26 of 32 |
| The fall alone, against the other days | 1,058 | 0.15 | 0.10 to 0.21 | 26 of 32 |
| The recovery alone, against the other days | 1,058 | 0.11 | 0.06 to 0.16 | 23 of 32 |

(a) September 2002, September 2010 and July 2003. (b) 2008, 2010 and 2005.

Those of the code:

| | Auctions | Effect | 95 % interval |
|---|---|---|---|
| 5 years | 251 | 0.34 | 0.20 to 0.47 |
| 10 years | 381 | 0.23 | 0.12 to 0.35 |
| 20 years | 269 | 0.24 | 0.10 to 0.38 |
| 30 years | 157 | 0.25 | 0.05 to 0.47 |
| Before April 1999, without a public calendar | 160 | 0.05 | -0.19 to 0.28 |
| Since April 1999 | 898 | 0.30 | 0.24 to 0.36 |
| 1990s | 160 | 0.07 | -0.15 to 0.30 |
| 2000s | 372 | 0.37 | 0.28 to 0.45 |
| 2010s | 467 | 0.27 | 0.20 to 0.35 |
| 2020 alone | 48 | 0.14 | one year, no interval |
| Since April 2013 | 371 | 0.23 | 0.18 to 0.29 |
| Since September 2016 | 204 | 0.21 | 0.13 to 0.29 |
| The day of the auction counted as after | 1,058 | 0.28 | 0.20 to 0.34 |
| Germany, 10 years, 1999-2020 | 268 | 0.00 | -0.13 to 0.16 |

- **It does not break.** No month, year or maturity carries it, and it is not the end of the month in disguise. With random dates of the two years around, p is still 0.0001.
- **It is seen only since the calendar is public.** Before April 1999 the interval holds both nothing and the assumed effect, so its absence is not proved either. It fits the idea, sales to make room for a known date, without proving it.
- **It survived the purchases of the Bank of Japan,** somewhat smaller.
- **Germany gives zero,** as others had found. This is not a law of every auction.
- **It is quick.** The largest moves are those of the session before the auction and the one after it, -0.21 and +0.22 daily volatilities against the other days. The day of the auction gives nothing, and one session late half of the effect is lost.

**Could the curve invent it?** This check was added after seeing the result. These yields are those of a smooth curve, and a new bond that enters it at a dear price would lower the yield with nobody gaining. Then the maturities that are not sold that day would not move. They do (since 2000):

| Auction of | Its own yield | Maturities not sold that day |
|---|---|---|
| 5 years | 0.34 | 4 years 0.37, 6 years 0.24, 7 years 0.15 |
| 10 years | 0.34 | 9 years 0.29, 8 years 0.27, 7 years 0.27 |
| 20 years | 0.27 | 15 years 0.28, 25 years 0.21 |
| 30 years | 0.25 | 25 years 0.22 |

It makes that explanation unlikely, not impossible: neighbours share the same curve. Prices of the future would settle it.

**Checks.** The validation gave 2.4 % and 1.5 % of false alarms, with a limit of 5.8 %. A separate calculation from the original files, without sharing code, gives the same 0.262, 26 years of 32, both halves and the four maturities.

### Does it pay today?

The entry allowed a strategy only if the lower end of the effect since 2010 was above its cost. **On paper it is:** 0.26 (0.19 to 0.34) against 0.153, which leaves 0.11 net (0.03 to 0.19), positive in 8 of 11 years. That condition was necessary, not sufficient, and the cost inside it is the weak part: 1.5 bp an order is that of the ten-year future (DATA §11), stretched to every maturity by its duration.

- **The effect stands 1.7 times that cost since 2010.** Half the spread of the bonds themselves is 5.5 bp (DATA §11), 3.7 times. Traded in bonds it loses. Whether 5, 20 and 30 years had a liquid future was not checked.
- **The ten-year future follows bonds of about seven years.** With the yield of seven years around every auction, the effect since 2010 is 0.15 (0.07 to 0.22) and its cost 0.20.

Yearly Sharpe ratio of a book with the same risk in every auction, described after the result:

| | 1989-2020 | 2000-2020 | 2010-2020 | 2010-2020, double cost |
|---|---|---|---|---|
| Each maturity at the cost of the rule, before costs | 1.62 | 2.19 | 1.89 | |
| The same, after costs | 0.90 | 1.29 | 0.78 | -0.32 |
| **Only the future (seven years), positions netted, after costs** | 0.23 | 0.46 | **0.13** | -0.87 |

**Why no strategy is proposed.** The only data left are the years from 2021, about six. With 0.13 a year, a test there would pass the bar of the next strategy, number 10 (z of 3.22), less than 1 % of the time. With 0.78, which needs futures that may not exist, 9 %. The rule asks for 50 %. This is a simple normal calculation with the gain measured here, and the true chance is lower: what is left of an effect in later years is usually less.

**From which volatility it would pay:**

| Since 2010 | Volatility needed, a year | Median it had | Auctions above it |
|---|---|---|---|
| 5 years, at the cost of the rule | 0.6 % | 0.8 % | 75 % |
| 10 years, the same | 1.1 % | 2.2 % | 95 % |
| 20 years, the same | 2.1 % | 4.2 % | 96 % |
| 30 years, the same | 2.9 % | 6.3 % | 98 % |
| **The future, with the yield of seven years** | **2.0 %** | **1.6 %** | **31 %** |

It only covers costs there; to be worth trading it needs more. Double it, about 4 % a year in the future, and half of the gain would be left, if the effect grows with the noise as the rule assumes.

**As a piece of a book of several effects:** next to a book with a Sharpe ratio of 0.7 and nothing in common, the future alone would raise it to 0.71. It adds nothing today, and the pieces of PROTOCOL §25 stay as they are.

**Limits.** It says that the effect existed until 2020, not that it is alive. Interest, financing and the price of borrowing a bond to sell it are not counted. The end of the sample was chosen by its power.

**What follows.** The map is closed. The years from 2021 were not opened. Two things would change the reading: prices of the futures themselves, and volatility well above that of the 2010s.

---

## H37: The forecasts of a market commentator

**Run:** 28 December 2026, commit `c05dd90`, clean tree. Registered in `e6213a7`, before any price was opened. Score run once, `H37` in the registry. Two technical errors stopped a run before it gave any figure, and are written in the entry.

**Verdict: no better than chance.** Of 128 forecasts with a term, 65 came true, **50.8 %. The same bets on days of similar volatility win 51.4 %.** The difference is -0.6 points, with an interval by quarters of -10.7 to +11.1 and p = 0.91.

| Answer | Difference, points | Interval | p | Met |
|---|---|---|---|---|
| It beats chance | -0.6 | -10.7 to +11.1 | 0.91 | No |
| It adds to the trend of four weeks | -1.1 | -11.1 to +10.5 | 0.85 | No |
| Positive in both halves | -3.2 in 2021-2023, +4.5 in 2024-2026 | | | No |

**What was scored.** Of the 185 with a term, 30 have no free public price, 24 end after March 2026 or in a sealed period, 2 did not meet their condition and one had its level already passed.

**Validation** (`H37.random`): 4.4 % of false alarms against chance and 4.5 % against the trend, with a limit of 5.8 %, and a mean of zero. The noise is 4.4 points, so an advantage of 12 points would be seen 80 % of the time.

**Described, deciding nothing.** No group stands out, and every interval includes zero except in four forecasts on US indices, too few to have one.

| Group | Forecasts | Right | Chance | Difference |
|---|---|---|---|---|
| Bitcoin | 81 | 49 % | 50 % | -1 |
| Ether against Bitcoin | 5 | 40 % | 53 % | -13 |
| Other coins | 38 | 55 % | 54 % | +2 |
| US indices | 4 | 50 % | 53 % | -3 |
| Direction | 53 | 51 % | 50 % | +1 |
| Level | 68 | 51 % | 54 % | -3 |
| Range | 7 | 43 % | 36 % | +7 |
| His own term | 50 | 46 % | 49 % | -3 |
| A phrase, with the term of the rule | 78 | 54 % | 53 % | +1 |
| Sounds very sure | 14 | 50 % | 57 % | -7 |
| Sounds fairly sure | 96 | 52 % | 52 % | 0 |
| Sounds unsure | 18 | 44 % | 43 % | +2 |
| No term given, 28 days by the rule | 261 | 53 % | 51 % | +2 (-4 to +6) |

- **It is not trend following either.** Forecasts split evenly: 54 with the trend of four weeks, 49 against it.
- **One voice per video:** +3.7 points (-6.1 to +14.9). **Without the best three quarters:** -7.5 (-15.7 to +1.5).
- **Checked apart:** 92 forecasts were scored again from one-minute prices of perpetuals with separate code. All 92 give the same answer. The other 36 have no such price, a condition, a range or a level given by name.

**Limits.**

- **A small ability cannot be ruled out,** only one of more than about 11 points. The 261 without a term, which are more, rule out more than about 6, but their term is ours.
- **It counts hits, not money.** A forecast right half of the time can pay if it wins more than it loses. The list has no stops or sizes, so that cannot be measured here.
- **It says nothing of the rules taught in the videos,** which are measured apart, nor of other commentators.
- The list was read by one reader, who agreed with a second reading of their own in 83 % of asset and direction.

**What follows.** The line is closed: no other terms, assets or subsets, and no confirmation with later forecasts, since there is nothing to confirm.

---

## H39: the rules a market commentator teaches

**Run:** 28 December 2026, commit `2171911`, clean tree. Registered in `498407a` and corrected in `2171911`, both before the run. Run once, `H39` in the registry.

**Verdict: the rules enter like chance, and their exits add nothing.** Of 160 entries, 21 differ from random ones. Twelve of them do worse than chance, and four are not trades. Only one has the three answers: `confirmed_break` in crypto, by a margin that half as much again in costs would erase. Of 134 exits, none differs from holding the same trades for the same
time: the mean difference is −0.003 R, and 64 are positive.

**Validation** (`H39.random`): 3.5 % of false alarms in entries and 3.4 % in exits, with a limit of 7.5 %, and a discovery in 2 % and 1 % of the maps.

### Entries

Difference from random entries with the same stop, objective and management, in R, with its 95 % interval; then the mean result after costs. In bold, what differs after the correction. A blank is a cell that the rule does not name, or that cannot be known (HYPOTHESES, H39, has its signals).

| Rule | Crypto | Currencies | Indices | Metals |
|---|---|---|---|---|
| `adx_filter` |  | -0.06 ± 0.06; -0.12 |  |  |
| `arrival_speed` | -0.00 ± 0.06; -0.06 | -0.01 ± 0.03; -0.09 | +0.01 ± 0.05; -0.10 | +0.01 ± 0.08; -0.22 |
| `band30_rsi13` |  | -0.07 ± 0.09; -0.16 |  |  |
| `bitcoin_band` | +0.19 ± 0.30; +0.25 |  |  |  |
| `bnb_trend` | -0.08 ± 0.97; +0.13 |  |  |  |
| `candle_at_ema50` | -0.09 ± 0.06; -0.20 | -0.03 ± 0.04; -0.23 | -0.02 ± 0.08; -0.20 |  |
| `close_sequence a` | -0.00 ± 0.02; -0.05 | -0.01 ± 0.01; -0.10 | -0.01 ± 0.02; -0.11 | -0.03 ± 0.02; -0.24 |
| `close_sequence b` | -0.03 ± 0.02; -0.08 | **-0.03 ± 0.01**; -0.12 | -0.02 ± 0.03; -0.13 | -0.03 ± 0.03; -0.24 |
| `close_sequence c` | -0.00 ± 0.04; -0.04 | -0.01 ± 0.02; -0.10 | -0.01 ± 0.04; -0.10 | +0.03 ± 0.06; -0.17 |
| `close_sequence d` | +0.02 ± 0.03; -0.03 | +0.02 ± 0.02; -0.07 | +0.01 ± 0.04; -0.09 | +0.04 ± 0.05; -0.17 |
| `confirmed_break` | **+0.07 ± 0.03**; +0.03 | **+0.05 ± 0.01**; -0.03 | **+0.06 ± 0.03**; -0.03 | +0.03 ± 0.04; -0.17 |
| `confluence` | +0.01 ± 0.05; -0.09 | +0.00 ± 0.02; -0.14 | +0.00 ± 0.06; -0.12 | +0.01 ± 0.07; -0.27 |
| `crossed_average_filter` |  | **-0.07 ± 0.05**; -0.08 |  |  |
| `diagonal_and_swing` | +0.00 ± 0.05; -0.04 | +0.01 ± 0.02; -0.09 | -0.02 ± 0.06; -0.13 | -0.05 ± 0.06; -0.24 |
| `diagonal_break` | +0.01 ± 0.05; -0.05 | -0.01 ± 0.03; -0.11 | -0.02 ± 0.07; -0.17 | -0.05 ± 0.07; -0.25 |
| `diagonal_touch` |  | -0.02 ± 0.04; -0.17 |  |  |
| `ema50_filter` |  | +0.03 ± 0.05; -0.05 |  |  |
| `engulfing_at_zone` | +0.01 ± 0.07; -0.07 | +0.03 ± 0.04; -0.15 | +0.06 ± 0.08; -0.13 |  |
| `evening_sweep_euro` |  | -0.00 ± 0.08; -0.16 |  |  |
| `exhaustion` | +0.00 ± 0.04; -0.03 | +0.01 ± 0.02; -0.05 | +0.01 ± 0.04; -0.04 | +0.02 ± 0.04; -0.11 |
| `failed_break` | -0.03 ± 0.03; -0.10 | -0.02 ± 0.02; -0.14 | -0.01 ± 0.04; -0.14 | -0.01 ± 0.05; -0.26 |
| `fear_peak` |  | **-0.06 ± 0.04**; -0.22 |  |  |
| `fib_cluster` | +0.03 ± 0.03; -0.02 | -0.02 ± 0.01; -0.11 | -0.01 ± 0.03; -0.11 | +0.01 ± 0.04; -0.21 |
| `fib_resume` | **-0.04 ± 0.03**; -0.09 | **-0.03 ± 0.01**; -0.13 | -0.00 ± 0.03; -0.12 | -0.05 ± 0.04; -0.26 |
| `fib_time` | **+0.03 ± 0.01** | **+0.02 ± 0.01** | **+0.02 ± 0.01** | **+0.03 ± 0.01** |
| `figure_at_zone` |  | +0.08 ± 0.06; -0.04 |  |  |
| `four_candle_steps` |  | -0.07 ± 0.07; -0.19 |  |  |
| `friday_extreme` |  | -0.03 ± 0.02; -0.05 | -0.03 ± 0.06; -0.05 | +0.02 ± 0.11; -0.02 |
| `gap_return` | -0.05 ± 0.08; -0.13 | -0.02 ± 0.04; -0.17 |  |  |
| `gold_80_280` |  |  |  | **+0.06 ± 0.04**; +0.01 |
| `gold_friday` |  |  |  | +0.06 ± 0.05; +0.03 |
| `golden_zone` | **-0.09 ± 0.06**; -0.23 | -0.02 ± 0.08; -0.25 | +0.02 ± 0.08; -0.20 |  |
| `heikin_doji` |  | -0.08 ± 0.08; -0.14 |  |  |
| `heikin_smooth` | +0.04 ± 0.04; +0.00 | +0.01 ± 0.02; -0.07 | -0.03 ± 0.04; -0.11 | +0.02 ± 0.05; -0.15 |
| `impulse_macd` |  | -0.01 ± 0.05; -0.11 |  |  |
| `inside_break` |  | -0.01 ± 0.04; -0.04 |  |  |
| `inside_retest` | -0.01 ± 0.05; -0.07 | -0.02 ± 0.02; -0.15 | +0.01 ± 0.04; -0.14 | -0.01 ± 0.07; -0.27 |
| `last_red_box` | +0.01 ± 0.07; -0.04 | +0.00 ± 0.04; -0.09 |  |  |
| `macd_3_10` | +0.02 ± 0.05; -0.02 | -0.02 ± 0.03; -0.10 | -0.03 ± 0.06; -0.14 | +0.06 ± 0.07; -0.15 |
| `macd_divergence` |  | +0.06 ± 0.05; -0.04 |  |  |
| `macd_ema100` | +0.08 ± 0.07; +0.02 | **+0.04 ± 0.03**; -0.06 | +0.01 ± 0.06; -0.09 | -0.00 ± 0.08; -0.18 |
| `many_touches` | +0.01 ± 0.07; -0.05 | +0.01 ± 0.03; -0.08 | +0.02 ± 0.07; -0.08 |  |
| `opening_range` |  |  | -0.02 ± 0.06; -0.25 |  |
| `order_block` | **-0.06 ± 0.04**; -0.12 | **-0.03 ± 0.01**; -0.12 | -0.02 ± 0.03; -0.12 | -0.03 ± 0.04; -0.23 |
| `pound_inflation` |  | -0.02 ± 0.07; -0.09 |  |  |
| `pullback_20_200` |  | -0.05 ± 0.05; -0.15 |  |  |
| `quiet_break` |  | +0.05 ± 0.05; -0.02 |  |  |
| `range_close_outside` | +0.00 ± 0.01; -0.02 | -0.00 ± 0.00; -0.04 | -0.01 ± 0.01; -0.05 | +0.00 ± 0.01; -0.10 |
| `range_sweep` |  | -0.03 ± 0.03; -0.21 |  |  |
| `range_wick_outside` | -0.00 ± 0.01; -0.02 | -0.00 ± 0.00; -0.04 | +0.00 ± 0.01; -0.05 | +0.01 ± 0.01; -0.09 |
| `rejected_extreme` | -0.04 ± 0.06; -0.18 | +0.01 ± 0.06; -0.22 | -0.05 ± 0.08; -0.26 |  |
| `rsi3_adx5` | +0.01 ± 0.03; -0.27 | -0.03 ± 0.05; -0.35 | -0.01 ± 0.03; -0.30 | +0.02 ± 0.09; -0.33 |
| `rsi_21_30` |  | -0.06 ± 0.05; -0.13 |  |  |
| `rsi_50` |  | -0.02 ± 0.07; -0.07 |  |  |
| `rsi_at_zone` |  | -0.05 ± 0.08; -0.18 |  |  |
| `rsi_far_from_ema` |  | -0.04 ± 0.04; -0.13 |  |  |
| `six_percent_away` | -0.07 ± 0.09; -0.09 |  |  |  |
| `spread_volume` | -0.00 ± 0.01; -0.05 |  |  |  |
| `sweep_and_gap` |  |  | -0.07 ± 0.08; -0.39 |  |
| `three_averages` |  | -0.02 ± 0.05; -0.32 | +0.05 ± 0.08; -0.20 |  |
| `three_sigma_band` | -0.08 ± 0.07; -0.13 | **-0.06 ± 0.04**; -0.15 |  |  |
| `tired_trend` |  | +0.03 ± 0.06; -0.08 |  |  |
| `turn_and_candle` | **-0.05 ± 0.03**; -0.13 | **-0.03 ± 0.01**; -0.15 | -0.01 ± 0.03; -0.14 | -0.05 ± 0.04; -0.29 |
| `valid_pullback` |  | -0.07 ± 0.06; -0.12 |  |  |
| `value_area` | -0.00 ± 0.02; -0.01 |  |  |  |
| `volume_break` | +0.05 ± 0.04; -0.03 |  |  |  |
| `vwap_band` | **-0.05 ± 0.02**; -0.23 |  |  |  |
| `vwap_ema9` | -0.02 ± 0.03; -0.27 |  |  |  |
| `vwap_pullback` | +0.02 ± 0.02; -0.11 |  |  |  |
| `week_open_sweep` |  | -0.04 ± 0.07; -0.15 |  |  |
| `yesterday_break` | +0.01 ± 0.04; -0.01 | -0.01 ± 0.08; -0.05 | +0.01 ± 0.03; -0.03 | +0.01 ± 0.03; -0.07 |
| `yesterday_fade` | +0.01 ± 0.08; -0.03 | +0.01 ± 0.03; -0.02 |  | -0.02 ± 0.08; -0.10 |

- **Five entries end above zero after costs,** without counting `fib_time`, and none by two standard errors except `confirmed_break` in crypto. The mean difference from chance is −0.007 R.
- **Waiting for a candle against the move is worse than chance.** `fib_resume`, `turn_and_candle`, `order_block`, `golden_zone`, `three_sigma_band`, `fear_peak` and `vwap_band` buy a fall that stops, and lose between 0.03 and 0.09 R more than random entries. It agrees with the next point: on these scales prices went on a little more than they turned.
- **A break that the next bar confirms goes on,** in currencies (+0.05 R), indices (+0.06) and crypto (+0.07). It costs 0.09, 0.10 and 0.05 R to trade.
- **`fib_time` is not a trade.** It counts swings near the projected bar: 43 to 46 % against 41 to 44 % at random moments. It is real, small, and says nothing about direction. That swings follow each other at regular distances would explain it without Fibonacci.
- **What was promised.** A confluence of signs was said to be right eight times in ten: it was right 58 % of the time in crypto, 54 % in currencies, 53 % in indices and 44 % in metals after costs, the same as chance with those objectives. The break of the first 15 minutes, which the source already
  reports as losing without filters, loses 0.25 R. The band at six per cent, presented with a gain of 86 %, loses 0.09 R.
- **The three with every number** cannot be judged. `bitcoin_band`: 171 trades, 37 % of hits (42 % reported), +0.25 R after costs, and +0.19 over chance with an interval from −0.11 to +0.49. Its Sharpe ratio was 1.0, against 0.3 for holding bitcoin. `bnb_trend`: 14 trades, +0.13 R, less than chance, and a
  Sharpe ratio of 0.2 against 1.0 for holding the coin (2.34 reported). `pound_inflation`, which did have power: 470 trades, 64 % of hits (80 % reported), −0.09 R, and no better than chance.
- **Rules that only buy** and have power were worse than holding their markets at the same volatility, except `gold_friday` (0.6 against 0.1, not different from other days).

### Exits

The rule's exit against holding the same trades, without stop or objective, for as long as the rule holds on average. None differs after the correction.

| Rule | Crypto | Currencies | Indices | Metals |
|---|---|---|---|---|
| `adx_filter` | +0.01 ± 0.04 | -0.00 ± 0.02 | +0.01 ± 0.04 | +0.01 ± 0.05 |
| `band30_rsi13` |  | -0.01 ± 0.08 |  |  |
| `bitcoin_band` | +0.16 ± 0.23 |  |  |  |
| `bnb_trend` | +0.22 ± 0.98 |  |  |  |
| `candle_at_ema50` | -0.00 ± 0.08 | +0.02 ± 0.04 |  |  |
| `confirmed_break` | -0.04 ± 0.03 | +0.00 ± 0.02 | +0.01 ± 0.03 | +0.03 ± 0.05 |
| `confluence` | -0.02 ± 0.03 | -0.01 ± 0.02 | +0.00 ± 0.04 | -0.01 ± 0.05 |
| `crossed_average_filter` | +0.01 ± 0.04 | +0.00 ± 0.02 | +0.01 ± 0.04 | +0.02 ± 0.05 |
| `diagonal_and_swing` | -0.02 ± 0.05 | -0.00 ± 0.02 | -0.02 ± 0.05 | +0.01 ± 0.07 |
| `diagonal_break` | -0.01 ± 0.06 | +0.00 ± 0.03 | +0.01 ± 0.09 | +0.01 ± 0.08 |
| `diagonal_touch` |  | +0.05 ± 0.08 |  |  |
| `ema50_filter` | +0.01 ± 0.04 | -0.00 ± 0.02 | +0.01 ± 0.04 | +0.01 ± 0.05 |
| `engulfing_at_zone` | +0.02 ± 0.04 | +0.02 ± 0.02 | +0.03 ± 0.05 | +0.00 ± 0.08 |
| `evening_sweep_euro` |  | -0.04 ± 0.08 |  |  |
| `exhaustion` | +0.03 ± 0.05 | +0.00 ± 0.02 | +0.01 ± 0.05 | -0.02 ± 0.07 |
| `failed_break` | -0.01 ± 0.03 | -0.01 ± 0.02 | -0.04 ± 0.05 | +0.01 ± 0.07 |
| `fear_peak` |  | -0.00 ± 0.06 |  |  |
| `fib_resume` | -0.04 ± 0.04 | -0.02 ± 0.02 | -0.02 ± 0.04 | -0.06 ± 0.06 |
| `figure_at_zone` | +0.01 ± 0.08 | -0.03 ± 0.04 |  |  |
| `gap_return` |  | +0.01 ± 0.06 |  |  |
| `gold_80_280` |  |  |  | +0.02 ± 0.04 |
| `heikin_smooth` | +0.03 ± 0.06 | -0.01 ± 0.03 | -0.02 ± 0.05 | +0.08 ± 0.08 |
| `impulse_macd` |  | -0.06 ± 0.07 |  |  |
| `inside_break` |  | +0.01 ± 0.03 |  |  |
| `inside_retest` | -0.03 ± 0.06 | +0.01 ± 0.05 | -0.00 ± 0.07 |  |
| `last_red_box` |  | +0.01 ± 0.05 |  |  |
| `macd_3_10` | -0.04 ± 0.05 | +0.01 ± 0.03 | -0.03 ± 0.07 |  |
| `macd_divergence` |  | +0.02 ± 0.08 |  |  |
| `macd_ema100` |  | -0.00 ± 0.05 |  |  |
| `moon` | -0.00 ± 0.00 |  |  |  |
| `opening_range` |  |  | +0.04 ± 0.07 |  |
| `order_block` | -0.05 ± 0.04 | -0.01 ± 0.02 | -0.01 ± 0.04 | -0.06 ± 0.06 |
| `pound_inflation` |  | -0.06 ± 0.08 |  |  |
| `pullback_20_200` |  | -0.02 ± 0.06 |  |  |
| `quiet_break` | -0.02 ± 0.06 | -0.01 ± 0.03 | +0.03 ± 0.05 | -0.02 ± 0.08 |
| `range_sweep` |  | +0.02 ± 0.04 |  |  |
| `range_wick_outside` | +0.01 ± 0.01 | +0.00 ± 0.00 | -0.00 ± 0.01 | +0.00 ± 0.01 |
| `rsi3_adx5` | +0.01 ± 0.05 |  |  |  |
| `rsi_21_30` |  | +0.01 ± 0.07 |  |  |
| `rsi_50` |  | -0.01 ± 0.05 |  |  |
| `rsi_far_from_ema` | +0.07 ± 0.10 | +0.02 ± 0.04 | -0.05 ± 0.07 |  |
| `three_averages` |  | -0.01 ± 0.06 |  |  |
| `three_sigma_band` | +0.01 ± 0.07 | -0.03 ± 0.05 |  |  |
| `turn_and_candle` | -0.06 ± 0.04 | -0.02 ± 0.02 | -0.03 ± 0.04 | -0.04 ± 0.07 |
| `valid_pullback` | -0.06 ± 0.07 | +0.01 ± 0.03 | +0.06 ± 0.06 | +0.01 ± 0.10 |
| `volume_break` | +0.01 ± 0.04 |  |  |  |
| `vwap_band` | -0.00 ± 0.03 |  |  |  |
| `vwap_ema9` | -0.01 ± 0.05 |  |  |  |
| `vwap_pullback` | -0.02 ± 0.05 |  |  |  |
| `yesterday_break` | +0.00 ± 0.02 | -0.01 ± 0.07 | -0.00 ± 0.01 | -0.00 ± 0.02 |
| `yesterday_fade` | -0.02 ± 0.09 | +0.01 ± 0.08 |  | +0.01 ± 0.08 |

**By themselves,** on one common entry, against a stop of 2 ATR and an objective of twice that:

| Rule | Crypto | Currencies | Indices | Metals |
|---|---|---|---|---|
| `add half at 1 R` | -0.03 ± 0.02 | -0.00 ± 0.01 | +0.02 ± 0.03 | -0.01 ± 0.03 |
| `exit at the EMA of 20` | -0.03 ± 0.05 | +0.00 ± 0.02 | -0.01 ± 0.04 | +0.00 ± 0.10 |
| `exit at the EMA of 50` | -0.03 ± 0.05 | +0.03 ± 0.03 | -0.01 ± 0.05 | +0.02 ± 0.11 |
| `stop to the entry at 1 R` | -0.01 ± 0.02 | +0.01 ± 0.01 | +0.01 ± 0.02 | -0.01 ± 0.03 |
| `three quarters at 1 R` | -0.02 ± 0.03 | +0.00 ± 0.01 | -0.01 ± 0.03 | -0.03 ± 0.03 |

On random entries the same exits add between −0.01 and +0.01 R, as they should if prices have no direction. **A stop, an objective or a partial close changes how often a trade wins and how much, and not what it earns on average.** They do limit the loss of a trade, which this measure does not reward. In crypto, adding to a winner took 0.03 R away.

### Trying to break the confirmed break

`confirmed_break` in crypto: a close beyond a zone of two swings on 1h, and the next bar closes further. 15,552 trades, +0.070 R over chance, 0.047 of cost and +0.026 net (error 0.011).

| Check | Over chance | Net |
|---|---|---|
| 2020, 2021, 2022 | +0.061, +0.094, +0.054 | +0.009, +0.058, +0.007 |
| Longs, shorts | +0.075, +0.065 | −0.017, +0.069 |
| Bitcoin, ether, the rest | +0.093, +0.103, +0.063 | +0.024, +0.067, +0.020 |
| Without the three best months | +0.061 | +0.015 |
| Without the best coin (ether) | +0.066 | +0.021 |
| Entry one bar later | +0.064 | +0.017 |
| Costs half as large again | | +0.003 |

- **The effect holds,** in every year, coin group and side, and it appears in three groups of markets. Its 1,708 trades in bitcoin were repeated with separate code, minute by minute, with the same results. In EURUSD 202 of 5,154 differ, where hours are missing, by −0.0003 R on average.
- **The profit does not.** It comes from 2021 and from shorts, and the cost is the median slippage, a lower bound for an order just after a break. Selected among 160 cells, its true size is probably smaller: two thirds of it would leave nothing.
- **Its exit is worse than none:** the same trades held without stop or objective gave 0.038 R more, not a discovery.

**What follows.** The registration asks for a strategy proposal on years left unread: crypto from 2023 to March 2026, with the same definition and costs. It is proposed and not registered. With two thirds of the effect it would earn nothing, so the expected result is a rejection. No other rule goes on.

**Closed on 30 December 2026, without a test.** Its costs in 2023-2026, read in the minute of each order, are 0.061 R a trade: 0.042 of fees, 0.018 of slippage and 0.002 of funding. Two thirds of the effect are 0.047 R. The chance of meeting every criterion is 0 % with that, and 0.4 % with the whole effect, where 50 % was required
([PROTOCOL.md](PROTOCOL.md) §44, [DATA.md](DATA.md) §44). An order just after a break pays almost the same as at any other moment, so the fee is what closes it. The gain of the rule in those years was not looked at. **The effect of 2020-2022 stands as measured; what is closed is trading it.**

### What it can and cannot rule out

- Among the cells that enter, every interval leaves out 0.2 R. An advantage of a few hundredths of R is not ruled out, but costs are from 0.05 to 0.3 R.
- Each rule is one reading of what was taught. The blind exam (PROTOCOL §36) asks the other question, whether an eye sees what rules do not.
- Rules with few signals cannot be known here: the three falls, the start and the end of the month in US stocks, the turtles, weekly boxes, deep falls of a coin, and the oversold RSI above an average of 185, which almost never happens.

## H40: the trades that a trader announces, registered and not scored

**1 January 2027.** Registered in `986da60`; validation on the same commit, clean tree, `H40.random` in the registry.

**Status: stopped after the validation, as its entry says.** On moved dates the test gives more false alarms than allowed. **The result of the trades on their own dates has not been computed, nor its sign.** Nothing is known yet about whether that trader does better than chance.

| On moved dates | Result | Limit |
|---|---|---|
| False alarms at 5 % | **7.6 %** of 646 maps | `stats.sequential` between 5 % and 7.5 %: **fails** |
| The same with the second control, described | 7.4 % | |
| Mean of the maps | −0.02 R | |
| Noise of the mean from map to map | 0.147 R | |
| Advantage that this noise lets see 80 % of the time | 0.41 R | |

**What was scored in those maps:** 349 trades in 144 positions and 16 quarters. Of the 371 that the list allowed (DATA §45), 17 lack history in their coin and five show on the chart a price more than 5 % away from the market's.

**What may explain it, not tested.** On made-up prices the same test gave 5.0 %. Real coins have long calm and wild spells that those prices lacked, and a trade may last 60 days, so neighbouring quarters are not independent. A sound test would fail this validation about 2 % of the time.

**The failure stands.** The same test is not run again. A variant with another way to get the p-value would be a new entry, decided as such, and would have the advantage that no result has been seen.

## H40.b: the same trades, against the same ones on other dates

**Run:** 2 January 2027, commit `598bfa6`, clean tree. Registered in `8b88f1c`, before any trade was scored on its own dates. Score run once, `H40.b` in the registry.

**Status: `cannot be known`, and nothing points to an advantage.** The announced trades earned 0.24 R less than the same ones on other days, which chance can give (p = 0.29). What the test does rule out is an advantage above 0.24 R for each trade.

| 349 trades, 144 positions, 16 quarters | Announced | Same trades, other days |
|---|---|---|
| Ended with a gain | 28.4 % | 35.1 % |
| Mean result before costs | −0.22 R | +0.02 R |
| Mean result after costs | −0.24 R | |
| **Difference** | **−0.24 R** | |
| Its 95 % interval | −0.59 to +0.24 R | |
| Its 80 % interval, a hint | −0.45 to +0.05 R | |

**Validation** (`H40.b.random`): 4.4 % of false alarms in 503 markets without direction, and `stats.sequential` decided that it passes.

**None of the four conditions of a useful advantage holds:** against days with the same trend the difference is −0.26 R; 5 of the 15 complete quarters are positive; without the coin with most trades it is −0.29 R; and it does not pay.

**Described, deciding nothing:**

| Cut | Trades | Difference, R | 95 % interval |
|---|---|---|---|
| Only the first trade of each position | 128 | −0.16 | −0.45 to 0.23 |
| Every position counts the same | 144 | −0.20 | −0.46 to 0.14 |
| Without those that may enlarge another | 236 | −0.26 | −0.69 to 0.33 |
| Without levels read by eye | 169 | −0.23 | −0.58 to 0.26 |
| Buys | 166 | −0.14 | −0.56 to 0.53 |
| Sells | 183 | −0.33 | −0.78 to 0.31 |
| First objective only | 349 | −0.25 | −0.55 to 0.18 |
| Last objective only | 349 | −0.25 | −0.63 to 0.30 |
| Stops that ask for a close, at the daily close | 349 | −0.28 | −0.68 to 0.21 |
| First third of the quarters | 129 | −0.02 | −0.55 to 0.44 |
| Last third | 58 | −0.30 | −0.85 to 0.18 |
| Move of the next 28 days, in volatilities, with or without levels | 408 | −0.17 | −0.51 to 0.18 |

Every one is below zero and none is far enough from it. They are the same trades seen in other ways, so they do not add up as separate evidence. Without the three best months the difference is −0.45 R, which says only that the gains came together: taking away the best of anything makes it worse.

**Checked apart:** the results of the 349 trades were computed again from the raw files by another program, bar by bar. They are the same.

### What it can and cannot say

- **It is not shown that the trader does worse than chance.** The interval still admits an advantage of up to 0.24 R, which would be worth having.
- **It measures the entries with their first plan,** and not what the trader earned. Stops moved and parts sold later are not used.
- **81 trades have no free price,** most of them purchases of coins of small exchanges, many of which died. Nothing is known about them.
- The list misses about 18 % of the trades, and those deleted at once leave no trace.
- Funding is left out.

**The line is closed,** as registered: no other ways to measure chance, exits, limits, coins or subsets. The messages from April 2026 on stay unread.

## What each test could detect

A rejection says that no effect was found, not how large an effect could have gone unnoticed. The
minimum detectable effect answers that: the true effect that a cell detects with 80 % probability.
It is 2.49 standard errors for a one-sided test at 5 % (H1, H2) and 2.80 for a two-sided one (H3,
H4), with each cell's standard error taken from its bootstrap interval, whose width is 3.92 of
them. The table gives the median over the cells of each timeframe, converted to basis points at
the timeframe's median ATR: 133 bps at 1h, 282 at 4h and 777 at 1d. It is computed from the logged
intervals and adds no trial.

| Test | Effect | 1h | 4h | 1d |
|---|---|---|---|---|
| H1, TD Sequential | Return, bps | 22 | 62 | 223 |
| H2a, retracement depth | Share of retracements, percentage points | 0.3 | 0.5 | |
| H2b, Fibonacci touches | Return difference, bps | 2.2 | 8.3 | |
| H3.0, RSI of the event's timeframe | Slope, bps per 10 RSI points | 14 | 46 | 225 |
| H3.1, RSI of the next timeframe up | Slope, bps per 10 RSI points | 11 | 35 | |
| H4.0, momentum against volatility | Return, bps | 7.5 | 15 | 39 |
| H4.1, momentum against the R0 cell | Return, bps | 7.4 | 14 | 37 |

These are single-test figures. Within a family, the first discovery must also clear the
Benjamini-Hochberg threshold q/m, which raises them by about 40 % for 27 cells and 60 % for 54.

- **At 1h the rejections are informative.** H2b, H3 and H4 resolve effects of 2 to 14 bps, close
  to the 12.5 bps that a random market round trip costs (ENGINE.md §8): an effect small enough to
  go unnoticed would hardly pay for a trade per event. H1, with fewer events, resolves 22 bps.
- **At 1d they are not.** The tests resolve 37 to 39 bps for momentum and over 200 bps for TD
  Sequential and RSI. The daily TD buy setups are of that size: setup 9 and perfected setup 9
  return +0.29 and +0.33 ATR over five bars, with p = 0.0025, in four or five of the five years
  and about two thirds of the assets, and fall short of the threshold of 0.0009 for the first of
  54 cells. Their rejection means that the effect is not established, not that it is absent, and
  the same holds for momentum at 1d. A family of 54 independent cells without any effect would
  also produce a p-value this low about once in eight runs.
- **Strategies face the same limit.** A strategy's t-statistic is about its annualised Sharpe
  ratio times the square root of the number of years. Over the 5.7 years here, a single
  pre-registered strategy needs a true Sharpe ratio of about 1.0 to pass a one-sided test at 5 %
  with 80 % probability, and about 1.65 to be the first discovery among 27 two-sided cells.
  Diversified trend-following, over more than a century of data, has a Sharpe ratio below 1 after
  costs (Hurst, Ooi & Pedersen, 2017). A grid of cells cannot establish a slow signal on this
  sample; a single pre-registered test of the strategy itself keeps the most power.
