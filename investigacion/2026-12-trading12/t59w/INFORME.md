# T59-W · Wyckoff measured

1. **Negative result.** Of 95 pre-registered tests, none is a CANDIDATE and none is a DESCRIPTOR: 45 are NOISE and 50 are UNCALIBRATED. In no cell and no sample is the net result above zero with an interval that leaves zero out. No other threshold was searched for.
2. **A line drawn at random does nearly the same.** After a spring the price goes up within 12 candles 54 % of the time; after a false break of a random range, also 54 % (n 1,184). Improvement −0.06σ [−0.33, +0.22] in fit, −0.20σ [−0.58, +0.17] in selection.
3. **Upthrusts looked better and did not hold.** +0.47σ [+0.18, +0.76] in fit (n 754, Holm 0.011), +0.25σ [−0.21, +0.71] in selection (n 394), −0.10σ in the tail already used. Net −8.5 and −13.3 bp per alert.
4. **Costs decide.** Net per alert with stop and target: springs −13.9 and −13.0 bp; upthrusts −8.5 and −13.3 bp. At 1h the cost alone (12.5 bp) is 0.19σ.
5. **The full A–E sequence is too rare to measure.** 14 complete cases at 1h in five and a half years over three coins, 1 at 4h, 0 at 1d. Random mirrored series give about 11 at 1h. Seeing half a σ would take about 243 years at 1h.
6. **The phase name does not last.** At 1h, 66 % of candles labelled phase A belong to a structure that is withdrawn within 40 candles, and 99 % in the end. In phase D it is 47 %.
7. **The card the app shows today changes too.** Its phase is the same 20 days later 39 % of the time. In 4,930 days with a card it said «accumulation» on 2 and «distribution» on 1,626, because 55 of its 100 points come from flows that are net selling on 75 % and 73 % of days. In production the last 30 days gave «equilibrio» 90 times of 90 (audit, 2026-12-23).
8. **A range is recognised late but not over.** At 1h, 15 candles (D1) or 40 (D2) pass before it can be named, and 9 to 24 are left. Trading from border to border then loses 7.6 and 8.4 bp per trade (n 1,354 and 674), and reaches the other side as often as chance.
9. **From a spring to the top of the range:** 50 % and 46 % get there within 60 candles, against 52 % and 53 % from random ranges. Before losing the low of the wick, only 24 % do, against 26 %.
10. **Low volume on the break has the sign the theory gives, without proof:** +0.33σ and +0.52σ, both intervals contain zero; about 1 alert in 6 has it.
11. **Five minutes late costs nothing** (+2.5 and +1.1 bp, better if anything). A 30-minute hole every day does: it deletes about 93 % of the 1h alerts, because a range with a missing candle is dropped.
12. **After a 1h climax the move tends to go on, not to turn:** −0.53σ and −0.48σ against the theory. Found after the fact, so it is frozen for new data, not a finding; following it with stop and target loses 2.9 and 7.1 bp.
13. **What would settle it:** `confirma.py`, one reading on 2029-07-01, on five hypotheses frozen before the used tail was opened.
14. 227 hypotheses were tried in all: 95 pre-registered, 127 exploratory, 5 frozen and read once in the used tail. All are in `HIPOTESIS.tsv`, whatever they gave.
15. An independent rewrite from the raw files, sharing no code, gives the same cases, moves and net in 24 of 24 cells.

## What would have proved the theory right or wrong

Written before any outcome was computed (`preregistro/PREREGISTRO.md`, section 0).

- **Right:** after a spring the price rises more, and after an upthrust it falls more, than after a false break of a line placed at random at the same distance; in fit, again in selection, and with something left after costs.
- **Wrong:** the random line does the same, and the top of the interval is below what trading costs.
- **Not known:** the interval contains both zero and the cost.

By that rule, pooled springs are at the edge of «wrong»: the top of the interval is 0.22σ in fit and 0.17σ in selection, and the cost at 1h is 0.19σ. Pooled upthrusts are «not known». The complete sequence cannot be judged.

## How to read the figures

- **Data.** Binance USDT perpetuals BTC, ETH and SOL, 1-minute candles, built into 1h, 4h and 1d in UTC. Binance spot only for Q7 and the app card. Funding and open interest in contracts from the public files; the long/short account ratio from Bybit. The six reserved coins were not touched.
- **Samples.** Fit 2020-01 to 2023-12, selection 2024-01 to 2025-06. The tail 2025-07 to 2026-12 was already used by earlier studies: it was opened once, after freezing, and decides nothing.
- **σ** is the usual size of one candle: the root mean square of the last 100 returns, known at the close. Typical values: 64–71 bp at 1h, 143–151 at 4h, 380–440 at 1d. Every effect is positive when it agrees with the theory.
- **Control.** Each real range is copied 100 times: same two borders at the same distances in σ, placed at random closes of the same coin, frame, sample and volatility third. The same code then looks for the same break and the same return. «Effect over control» is what the real range adds to that.
- **n (eff.)** counts cases that do not overlap within 12 candles, with the three coins in one queue. Two definitions of range often see the same event, so the pooled n is larger than the evidence.
- **Intervals.** Block bootstrap by calendar month (quarter at 1d), 10,000 draws, seed 32052, 95 %. Holm at 5 % within each family and sample.
- **Net** = gross − 11 bp commission − 1 bp spread − 0.5 bp slippage − real funding. Target +1.5σ, stop −1σ, 12 candles, followed on the 1-minute path; both in the same minute counts as the stop.
- **Classes.** CANDIDATE: passes Holm in both samples, beats the base rate and is net positive with an interval above zero. DESCRIPTOR: passes Holm in both, without the rest. NOISE: the remainder. UNCALIBRATED: fewer than 30 effective cases in either sample. No class is a signal. Below 5 cases the tables show the mean without interval or p.

### The two definitions of range, closed before measuring

| | Rule | Sentence to check it on a chart | Source |
|---|---|---|---|
| D1, pivots | Last 4 confirmed pivots (3 candles each side) alternate; the 2 lows within 1σ, the 2 highs within 1σ; no close outside since the first. Exists 3 candles after the fourth pivot | «Two lows at the same height and two highs at the same height, one after the other, and no close outside» | The classic texts ask for support and resistance to be tested. The 3+3 pivots are the project's; the 1σ tolerance is mine |
| D2, width | The last 40 candles fit within 1.2 × σ × √40, with the σ from before them | «Forty candles in a row inside a box that is narrow for how the price was moving» | 1.2 from the project's query #41; 40 is the shortest window in `app/wyckoff.py:20` |

Borders are fixed when the range is recognised. A spring is a wick more than 0.2σ below support and the first close back inside within 3 candles; an upthrust is its mirror. The alert exists at that close and the entry is the open of the next minute. The texts give neither depth nor deadline: 0.2 comes from `app/wyckoff.py:233` and the 3 candles are mine. They are cited from memory, because this task had no web access. **What this spring leaves out of the classic one:** a previous fall as a condition, a long range, and the later test on less volume.

**Smallest effect these samples could see** 80 % of the time, 12 candles after, in σ, fit / selection (audit, 2026-12-23): springs pooled 0.40 / 0.52; upthrusts pooled 0.42 / 0.68; 1 h cells from 0.50 to 1.05; 4 h cells from 1.1 to 2.9. A true effect of 0.2σ would have been missed.

## Task 1 · Springs and upthrusts against random ranges (F1, F2, F3)

### F1, the main family: 12 candles after the alert, σ

<!-- tabla:F1 -->

| Cell | Sample | n (eff.) | Effect over control [95 % CI] | p | Holm | Net bp [CI] | Class |
|---|---|---|---|---|---|---|---|
| D1 1h spring | fit | 275 (236) | -0.37 [-0.78, +0.05] | 0.073 | 0.514 | -20.9 [-34, -7] | NOISE |
|  | sel | 128 (109) | +0.23 [-0.40, +0.90] | 0.487 | 1.000 | -8.5 [-23, +6] |  |
| D1 1h upthrust | fit | 220 (193) | +1.13 [+0.60, +1.71] | <0.001 | 0.002 | -4.5 [-18, +9] | NOISE |
|  | sel | 131 (114) | +0.67 [+0.09, +1.31] | 0.032 | 0.130 | -10.7 [-29, +10] |  |
| D1 4h spring | fit | 58 (53) | -0.05 [-0.98, +0.92] | 0.913 | 1.000 | +8.6 [-49, +62] | UNCALIBRATED |
|  | sel | 20 (15) | +0.13 [-1.71, +2.03] | 0.900 | — | +25.0 [-117, +158] |  |
| D1 4h upthrust | fit | 44 (40) | -1.15 [-2.87, +0.30] | 0.155 | 0.777 | -9.6 [-96, +69] | UNCALIBRATED |
|  | sel | 29 (23) | -0.55 [-2.13, +0.92] | 0.490 | — | +42.5 [-45, +121] |  |
| D1 1d spring | fit | 6 (5) | -1.66 [-4.54, +0.31] | 0.160 | — | +29.4 [-630, +709] | UNCALIBRATED |
|  | sel | 6 (6) | -0.26 [-2.44, +2.22] | 0.847 | — | +224.6 [-182, +645] |  |
| D1 1d upthrust | fit | 5 (4) | +2.21 [-0.58, +3.18] | 0.050 | — | +359.6 [-413, +775] | UNCALIBRATED |
|  | sel | 3 (3) | +0.88 | — | — | -148.8 |  |
| D2 1h spring | fit | 385 (292) | +0.06 [-0.32, +0.43] | 0.747 | 1.000 | -12.6 [-27, +0] | NOISE |
|  | sel | 159 (121) | -0.29 [-1.04, +0.40] | 0.436 | 1.000 | -13.4 [-30, +4] |  |
| D2 1h upthrust | fit | 371 (285) | +0.32 [-0.05, +0.67] | 0.076 | 0.514 | -5.2 [-16, +5] | NOISE |
|  | sel | 185 (140) | -0.10 [-0.77, +0.52] | 0.760 | 1.000 | -20.6 [-34, -7] |  |
| D2 4h spring | fit | 80 (61) | +0.42 [-0.33, +1.21] | 0.291 | 1.000 | -0.9 [-61, +71] | NOISE |
|  | sel | 48 (32) | -1.30 [-2.31, -0.46] | 0.008 | 0.047 | -66.3 [-108, -24] |  |
| D2 4h upthrust | fit | 97 (73) | +0.09 [-0.66, +0.81] | 0.814 | 1.000 | -22.2 [-75, +38] | NOISE |
|  | sel | 42 (33) | +0.95 [+0.16, +1.71] | 0.015 | 0.073 | -12.4 [-60, +30] |  |
| D2 1d spring | fit | 16 (9) | +0.82 [-1.22, +2.33] | 0.309 | — | -87.9 [-293, +32] | UNCALIBRATED |
|  | sel | 3 (3) | +1.83 | — | — | -54.1 |  |
| D2 1d upthrust | fit | 17 (11) | +1.24 [-1.02, +4.27] | 0.342 | — | -160.7 [-424, +104] | UNCALIBRATED |
|  | sel | 4 (4) | +1.04 | — | — | -73.8 |  |

<!-- fin:F1 -->

- The nearest miss is the D1 upthrust at 1h: it passes Holm in fit and not in selection (p 0.032 alone, 0.130 after Holm), and is net negative in both. Picking the best of twelve cells inflates it. In the used tail it was −0.37σ (Task 6).
- Two cells have a positive net mean in both samples: D1 springs at 4h (+8.6 and +25.0 bp, n 58 and 20) and at 1d (n 6 and 6). Both are uncalibrated, their intervals reach far to both sides of zero, and their effect over the random range is not positive in both samples.
- D2 springs at 4h change sign between samples (+0.42, then −1.30). That is what noise looks like.
- Five more draws of the random ranges change no class (`tablas/robustez.tsv`).

### F2: other horizons, and target before stop

<!-- tabla:F2 -->

| Cell | Sample | n (eff.) | 1 candle | 3 candles | 6 candles | Target before stop (share) | Lowest Holm | Class |
|---|---|---|---|---|---|---|---|---|
| D1 1h spring | fit | 275 (236) | -0.02 [-0.13, +0.09] | -0.07 [-0.30, +0.17] | -0.26 [-0.61, +0.06] | -0.027 [-0.091, +0.044] | 1.000 | NOISE |
|  | sel | 128 (109) | +0.07 [-0.12, +0.25] | -0.04 [-0.26, +0.23] | -0.02 [-0.42, +0.42] | +0.029 [-0.048, +0.107] | 1.000 |  |
| D1 1h upthrust | fit | 220 (193) | +0.05 [-0.08, +0.20] | +0.26 [-0.00, +0.54] | +0.62 [+0.26, +1.01] | +0.047 [-0.014, +0.104] | 0.080 | NOISE |
|  | sel | 131 (114) | +0.04 [-0.13, +0.23] | +0.16 [-0.09, +0.47] | +0.42 [-0.02, +0.89] | +0.023 [-0.070, +0.127] | 1.000 |  |
| D1 4h spring | fit | 58 (53) | -0.05 [-0.26, +0.16] | -0.01 [-0.40, +0.35] | -0.05 [-0.71, +0.47] | +0.031 [-0.077, +0.131] | 1.000 | UNCALIBRATED |
|  | sel | 20 (15) | -0.26 [-1.19, +0.34] | -0.17 [-1.49, +0.91] | +0.43 [-1.46, +2.07] | +0.048 [-0.303, +0.351] | — |  |
| D1 4h upthrust | fit | 44 (40) | -0.18 [-0.45, +0.06] | -0.59 [-1.24, -0.01] | -1.02 [-1.91, -0.13] | -0.024 [-0.201, +0.133] | 0.894 | UNCALIBRATED |
|  | sel | 29 (23) | +0.14 [-0.20, +0.40] | +0.25 [-0.24, +0.68] | -0.37 [-1.02, +0.24] | +0.057 [-0.177, +0.262] | — |  |
| D1 1d spring | fit | 6 (5) | -0.09 [-0.61, +0.38] | -0.73 [-1.59, -0.05] | -0.37 [-1.83, +0.52] | -0.120 [-0.534, +0.342] | — | UNCALIBRATED |
|  | sel | 6 (6) | -0.19 [-0.48, +0.17] | +0.35 [-0.63, +1.47] | -0.04 [-0.91, +1.37] | +0.079 [-0.307, +0.496] | — |  |
| D1 1d upthrust | fit | 5 (4) | +0.34 [-0.98, +0.96] | +0.65 [-0.99, +1.24] | +1.01 [-0.52, +1.64] | +0.397 [-0.423, +0.596] | — | UNCALIBRATED |
|  | sel | 3 (3) | -0.32 | -0.14 | -0.27 | -0.020 | — |  |
| D2 1h spring | fit | 385 (292) | +0.02 [-0.09, +0.12] | +0.20 [+0.04, +0.36] | +0.23 [+0.00, +0.46] | +0.020 [-0.027, +0.065] | 0.474 | NOISE |
|  | sel | 159 (121) | +0.03 [-0.17, +0.23] | -0.09 [-0.29, +0.10] | -0.12 [-0.58, +0.32] | +0.011 [-0.069, +0.102] | 1.000 |  |
| D2 1h upthrust | fit | 371 (285) | +0.10 [-0.00, +0.21] | +0.13 [-0.04, +0.28] | +0.15 [-0.09, +0.39] | +0.040 [-0.008, +0.087] | 1.000 | NOISE |
|  | sel | 185 (140) | -0.10 [-0.28, +0.04] | -0.22 [-0.61, +0.10] | -0.13 [-0.72, +0.35] | -0.040 [-0.107, +0.031] | 1.000 |  |
| D2 4h spring | fit | 80 (61) | +0.09 [-0.17, +0.34] | +0.31 [-0.09, +0.73] | +0.41 [-0.30, +1.18] | +0.085 [-0.024, +0.211] | 1.000 | NOISE |
|  | sel | 48 (32) | -0.42 [-0.76, -0.09] | -0.43 [-1.01, +0.07] | -0.81 [-1.60, -0.12] | -0.118 [-0.217, -0.011] | 0.324 |  |
| D2 4h upthrust | fit | 97 (73) | -0.15 [-0.31, -0.00] | -0.10 [-0.42, +0.24] | +0.14 [-0.34, +0.66] | +0.018 [-0.080, +0.118] | 1.000 | NOISE |
|  | sel | 42 (33) | +0.19 [-0.03, +0.44] | +0.01 [-0.27, +0.26] | +0.60 [+0.03, +1.10] | +0.051 [-0.085, +0.184] | 0.554 |  |
| D2 1d spring | fit | 16 (9) | +0.20 [-0.45, +0.70] | +0.44 [-0.34, +1.03] | +0.27 [-1.00, +1.10] | -0.007 [-0.208, +0.138] | — | UNCALIBRATED |
|  | sel | 3 (3) | -0.12 | +0.61 | +0.30 | +0.040 | — |  |
| D2 1d upthrust | fit | 17 (11) | +0.33 [-0.16, +0.91] | +0.95 [-0.60, +3.56] | +1.01 [-0.49, +3.20] | +0.016 [-0.189, +0.209] | — | UNCALIBRATED |
|  | sel | 4 (4) | -0.55 | -0.83 | -0.36 | -0.102 | — |  |

<!-- fin:F2 -->

No cell passes Holm in either sample.

### F3: race to the other border, 60 candles

The value is the result of the race minus what is fair for the two distances, so a price without direction gives 0.

<!-- tabla:F3 -->

| Cell | Sample | n (eff.) | Effect over control [95 % CI] | p | Holm | Net bp [CI] | Class |
|---|---|---|---|---|---|---|---|
| D1 1h spring | fit | 275 (183) | -0.035 [-0.089, +0.023] | 0.226 | 1.000 | -20.9 [-34, -7] | NOISE |
|  | sel | 128 (86) | +0.045 [-0.022, +0.116] | 0.195 | 0.584 | -8.5 [-23, +6] |  |
| D1 1h upthrust | fit | 220 (159) | +0.079 [+0.015, +0.143] | 0.015 | 0.118 | -4.5 [-18, +9] | NOISE |
|  | sel | 131 (86) | -0.012 [-0.082, +0.066] | 0.765 | 1.000 | -10.7 [-29, +10] |  |
| D1 4h spring | fit | 58 (42) | -0.008 [-0.098, +0.076] | 0.850 | 1.000 | +8.6 [-49, +62] | UNCALIBRATED |
|  | sel | 20 (12) | +0.166 [-0.140, +0.421] | 0.264 | — | +25.0 [-117, +158] |  |
| D1 4h upthrust | fit | 44 (33) | -0.071 [-0.230, +0.073] | 0.358 | 1.000 | -9.6 [-96, +69] | UNCALIBRATED |
|  | sel | 29 (20) | -0.056 [-0.182, +0.053] | 0.342 | — | +42.5 [-45, +121] |  |
| D1 1d spring | fit | 6 (5) | -0.116 [-0.403, +0.148] | 0.502 | — | +29.4 [-630, +709] | UNCALIBRATED |
|  | sel | 5 (5) | -0.091 [-0.412, +0.320] | 0.600 | — | +224.6 [-182, +645] |  |
| D1 1d upthrust | fit | 5 (3) | +0.518 [-0.058, +0.659] | 0.048 | — | +359.6 [-413, +775] | UNCALIBRATED |
|  | sel | 2 (2) | -0.168 | — | — | -148.8 |  |
| D2 1h spring | fit | 385 (217) | +0.008 [-0.028, +0.045] | 0.653 | 1.000 | -12.6 [-27, +0] | NOISE |
|  | sel | 159 (89) | -0.006 [-0.064, +0.047] | 0.825 | 1.000 | -13.4 [-30, +4] |  |
| D2 1h upthrust | fit | 371 (202) | +0.039 [+0.005, +0.073] | 0.026 | 0.185 | -5.2 [-16, +5] | NOISE |
|  | sel | 183 (91) | -0.037 [-0.073, -0.002] | 0.039 | 0.158 | -20.6 [-34, -7] |  |
| D2 4h spring | fit | 78 (48) | -0.019 [-0.090, +0.062] | 0.619 | 1.000 | -0.9 [-61, +71] | UNCALIBRATED |
|  | sel | 48 (23) | -0.128 [-0.219, -0.032] | 0.010 | — | -66.3 [-108, -24] |  |
| D2 4h upthrust | fit | 94 (50) | -0.003 [-0.073, +0.078] | 0.945 | 1.000 | -22.2 [-75, +38] | UNCALIBRATED |
|  | sel | 42 (20) | +0.037 [-0.040, +0.110] | 0.332 | — | -12.4 [-60, +30] |  |
| D2 1d spring | fit | 16 (6) | +0.060 [-0.178, +0.255] | 0.611 | — | -87.9 [-293, +32] | UNCALIBRATED |
|  | sel | 3 (2) | +0.155 | — | — | -54.1 |  |
| D2 1d upthrust | fit | 17 (10) | +0.003 [-0.153, +0.188] | 0.972 | — | -160.7 [-424, +104] | UNCALIBRATED |
|  | sel | 3 (3) | +0.113 | — | — | -73.8 |  |

<!-- fin:F3 -->

### Net of costs, both definitions pooled

<!-- tabla:netos -->

| Frame | Alert | Sample | n (eff.) | Gross bp | Net bp [CI] | Net, +2 bp stress | Net of random ranges | Target first %, real / random |
|---|---|---|---|---|---|---|---|---|
| 1h | spring | fit | 660 (458) | -3.4 | -16.0 [-27, -6] | -18.0 | -15.1 | 38.8 / 38.6 |
| 1h | spring | sel | 287 (182) | +1.4 | -11.2 [-22, +1] | -13.2 | -15.0 | 39.4 / 37.5 |
| 1h | upthrust | fit | 591 (411) | +7.1 | -4.9 [-14, +4] | -6.9 | -11.8 | 43.5 / 39.2 |
| 1h | upthrust | sel | 316 (211) | -4.1 | -16.5 [-27, -5] | -18.5 | -12.5 | 37.7 / 39.1 |
| 4h | spring | fit | 138 (99) | +15.7 | +3.1 [-48, +58] | +1.1 | -17.5 | 44.9 / 38.8 |
| 4h | spring | sel | 68 (42) | -26.2 | -39.5 [-92, +29] | -41.5 | -17.9 | 29.4 / 37.0 |
| 4h | upthrust | fit | 141 (94) | -8.5 | -18.2 [-58, +25] | -20.2 | -14.7 | 39.0 / 39.0 |
| 4h | upthrust | sel | 71 (51) | +21.7 | +10.0 [-39, +56] | +8.0 | -2.7 | 46.5 / 40.8 |
| 1d | spring | fit | 22 (12) | -39.7 | -55.9 [-279, +212] | -57.9 | -29.3 | 31.8 / 35.4 |
| 1d | spring | sel | 9 (8) | +147.8 | +131.7 [-249, +578] | +129.7 | -46.5 | 44.4 / 35.6 |
| 1d | upthrust | fit | 22 (14) | -42.1 | -42.4 [-344, +260] | -44.4 | -60.3 | 45.5 / 35.7 |
| 1d | upthrust | sel | 7 (7) | -94.5 | -106.0 [-462, +306] | -108.0 | -51.3 | 28.6 / 33.2 |
| todos | spring | fit | 820 (469) | -1.1 | -13.9 [-28, -0] | -15.9 | -15.8 | 39.6 / 38.6 |
| todos | spring | sel | 364 (186) | -0.2 | -13.0 [-29, +5] | -15.0 | -16.4 | 37.6 / 37.4 |
| todos | upthrust | fit | 754 (394) | +2.8 | -8.5 [-21, +4] | -10.5 | -13.7 | 42.7 / 39.1 |
| todos | upthrust | sel | 394 (206) | -1.1 | -13.3 [-28, +4] | -15.3 | -11.4 | 39.1 / 39.3 |

<!-- fin:netos -->

No row has an interval above zero. Rows at 1d have too few cases to say anything.

### Control (b): is it worth waiting for the return?

<!-- tabla:control_b -->

| Cell | Sample | Alerts / breaks | Breaks that return % | Waiting minus entering at any break, σ [CI] | Net bp of entering at the break |
|---|---|---|---|---|---|
| D1 1h spring | fit | 275 / 432 | 63 | +0.04 [-0.27, +0.33] | -22.1 |
|  | sel | 128 / 188 | 67 | +0.29 [-0.25, +0.96] | -11.0 |
| D1 1h upthrust | fit | 220 / 408 | 52 | +0.51 [+0.12, +0.89] | -19.6 |
|  | sel | 131 / 208 | 63 | +0.22 [-0.12, +0.52] | -13.2 |
| D1 4h spring | fit | 58 / 99 | 59 | -0.01 [-0.68, +0.60] | -10.9 |
|  | sel | 20 / 35 | 57 | +0.38 [-0.79, +1.55] | -50.7 |
| D1 4h upthrust | fit | 44 / 94 | 47 | -0.93 [-2.10, +0.23] | -12.7 |
|  | sel | 29 / 52 | 56 | +0.19 [-0.96, +0.84] | -16.4 |
| D2 1h spring | fit | 385 / 579 | 66 | +0.06 [-0.21, +0.30] | -16.7 |
|  | sel | 159 / 222 | 72 | -0.04 [-0.36, +0.23] | -9.7 |
| D2 1h upthrust | fit | 371 / 624 | 59 | +0.19 [-0.09, +0.46] | -13.3 |
|  | sel | 185 / 287 | 64 | +0.01 [-0.37, +0.33] | -14.8 |
| D2 4h spring | fit | 80 / 127 | 63 | -0.17 [-0.84, +0.51] | -3.0 |
|  | sel | 48 / 66 | 73 | -0.49 [-0.88, -0.18] | -43.8 |
| D2 4h upthrust | fit | 97 / 166 | 58 | -0.10 [-0.60, +0.37] | -34.5 |
|  | sel | 42 / 78 | 54 | +0.68 [-0.00, +1.29] | -29.6 |
| D1+D2 1h+4h+1d spring | fit | 820 / 1,269 | 64 | +0.04 [-0.19, +0.24] | -20.2 |
|  | sel | 364 / 525 | 69 | +0.04 [-0.21, +0.22] | -13.2 |
| D1+D2 1h+4h+1d upthrust | fit | 754 / 1,341 | 56 | +0.21 [-0.01, +0.38] | -21.1 |
|  | sel | 394 / 639 | 62 | +0.18 [-0.12, +0.38] | -18.0 |

<!-- fin:control_b -->

Between 56 % and 69 % of broken ranges return inside within 3 candles, and random boxes do so about as often (`tablas/vuelta.tsv`). Waiting for the return adds little that can be told from zero, and both ways of entering lose after costs.

## Task 2 · Volume (F4)

The theory says a spring on low volume is better. Low means below the median of the same hour of the week over the 8 previous weeks.

<!-- tabla:F4 -->

| Cell | Sample | n low / high | Low minus high volume, σ [CI] | p | Holm | Same difference in random ranges | Class |
|---|---|---|---|---|---|---|---|
| D1 1h spring | fit | 47 / 228 | +0.88 [-0.26, +1.98] | 0.124 | 0.494 | -0.03 [-0.41, +0.31] | UNCALIBRATED |
|  | sel | 26 / 98 | +1.10 [-0.76, +3.42] | 0.281 | — | -0.20 [-0.61, +0.23] |  |
| D1 1h upthrust | fit | 45 / 175 | -0.32 [-1.44, +0.91] | 0.579 | 0.738 | -0.06 [-0.35, +0.24] | NOISE |
|  | sel | 32 / 99 | -0.42 [-3.00, +1.80] | 0.734 | 0.734 | +0.08 [-0.33, +0.48] |  |
| D1 4h spring | fit | 11 / 29 | +0.82 [-1.96, +2.95] | 0.499 | — | +0.08 [-0.58, +0.76] | UNCALIBRATED |
|  | sel | 2 / 3 | +1.19 | — | — | -0.03 |  |
| D1 4h upthrust | fit | 9 / 25 | +4.18 [+0.28, +8.24] | 0.040 | — | +0.30 [-0.19, +0.79] | UNCALIBRATED |
|  | sel | 7 / 12 | +1.73 [-4.37, +8.09] | 0.616 | — | +0.58 [-0.41, +1.35] |  |
| D1 1d spring | fit | 1 / 1 | -6.48 | — | — | +0.59 | UNCALIBRATED |
|  | sel | 0 / 6 | — | — | — | — |  |
| D1 1d upthrust | fit | 0 / 5 | — | — | — | — | UNCALIBRATED |
|  | sel | 1 / 2 | — | — | — | — |  |
| D2 1h spring | fit | 39 / 316 | +0.82 [-0.38, +1.92] | 0.164 | 0.494 | -0.05 [-0.56, +0.43] | UNCALIBRATED |
|  | sel | 21 / 118 | +0.96 [-1.04, +3.36] | 0.365 | — | -0.07 [-0.52, +0.35] |  |
| D2 1h upthrust | fit | 45 / 303 | -0.86 [-3.04, +0.78] | 0.369 | 0.738 | -0.07 [-0.36, +0.23] | UNCALIBRATED |
|  | sel | 22 / 119 | -0.35 [-4.27, +1.66] | 0.800 | — | +0.17 [-0.32, +0.59] |  |
| D2 4h spring | fit | 12 / 36 | +0.03 [-3.85, +3.76] | 0.985 | — | +0.44 [-0.28, +1.21] | UNCALIBRATED |
|  | sel | 3 / 18 | -0.89 | — | — | -0.76 |  |
| D2 4h upthrust | fit | 19 / 71 | +0.35 [-1.38, +2.22] | 0.698 | — | +0.45 [-0.12, +1.06] | UNCALIBRATED |
|  | sel | 11 / 23 | +2.89 [-0.42, +6.17] | 0.088 | — | +0.90 [+0.22, +1.47] |  |
| D2 1d spring | fit | 3 / 9 | +3.23 | — | — | +0.80 | UNCALIBRATED |
|  | sel | 1 / 2 | — | — | — | — |  |
| D2 1d upthrust | fit | 2 / 4 | +0.12 | — | — | +0.71 | UNCALIBRATED |
|  | sel | 1 / 3 | — | — | — | — |  |

<!-- fin:F4 -->

Eleven of the twelve cells are uncalibrated and the other is noise. Pooled (Q3 below) the sign agrees with the theory in fit, in selection and in the used tail (+1.28σ [−0.23, +2.29], n 101), and none of the three excludes zero. It stays frozen as C3. Net with stop and target, low volume gives −1.3 and −18.6 bp, high volume −13.1 and −12.0 bp (`tablas/llano.tsv`).

## Task 3 · The owner's questions (FB)

Q1–Q7 come with the task. Q8–Q12 were drawn from the question bank with the fixed seed. Q5 has no test and is answered under phases.

<!-- tabla:FB -->

| Question | Sample | n (eff.) | Effect over control [95 % CI] | p | Holm | Net bp | Class |
|---|---|---|---|---|---|---|---|
| Q1 · Springs minus random ranges, 12 candles, σ | fit | 820 (469) | -0.06 [-0.33, +0.22] | 0.702 | 1.000 | — | NOISE |
|  | sel | 364 (186) | -0.20 [-0.58, +0.17] | 0.299 | 1.000 | — |  |
| Q2 · Upthrusts minus random ranges, 12 candles, σ | fit | 754 (394) | +0.47 [+0.18, +0.76] | <0.001 | 0.011 | — | NOISE |
|  | sel | 394 (206) | +0.25 [-0.21, +0.71] | 0.282 | 1.000 | — |  |
| Q3 · Low minus high volume, σ | fit | 233 vs 1,197 (168) | +0.33 [-0.34, +0.97] | 0.329 | 1.000 | — | NOISE |
|  | sel | 126 vs 492 (88) | +0.52 [-0.81, +1.70] | 0.408 | 1.000 | — |  |
| Q4 · Improvement at 4h minus at 1h, σ | fit | 279 vs 1,251 (178) | -0.27 [-0.79, +0.25] | 0.307 | 1.000 | — | NOISE |
|  | sel | 139 vs 603 (83) | -0.34 [-1.02, +0.32] | 0.323 | 1.000 | — |  |
| Q6 · First touch of a border after recognition, excess of the race to the other border | fit | 1,354 (273) | +0.013 [-0.008, +0.036] | 0.229 | 1.000 | -7.6 | NOISE |
|  | sel | 674 (119) | +0.011 [-0.018, +0.040] | 0.474 | 1.000 | -8.4 |  |
| Q7 · Only the perpetual breaks minus both break, σ | fit | 95 vs 1,263 (81) | +0.14 [-1.11, +1.29] | 0.822 | 1.000 | — | UNCALIBRATED |
|  | sel | 27 vs 359 (25) | +0.16 [-1.16, +1.50] | 0.801 | — | — |  |
| Q8 · Size of the move (no direction) after springs with falling OI, σ | fit | 361 (237) | -0.40 [-0.62, -0.15] | 0.001 | 0.013 | — | NOISE |
|  | sel | 174 (114) | -0.22 [-0.58, +0.24] | 0.283 | 1.000 | — |  |
| Q9 · Spring to the top of the range, excess of the race | fit | 796 (251) | -0.010 [-0.035, +0.016] | 0.413 | 1.000 | -10.8 | NOISE |
|  | sel | 355 (105) | +0.005 [-0.036, +0.044] | 0.790 | 1.000 | -29.1 |  |
| Q10 · Same race, ranges after a fall minus after a rise | fit | 345 vs 442 (155) | +0.017 [-0.049, +0.078] | 0.612 | 1.000 | — | NOISE |
|  | sel | 161 vs 186 (67) | +0.008 [-0.095, +0.122] | 0.881 | 1.000 | — |  |
| Q11 · Net of entering 5 min late minus on time, bp | fit | 1,251 (748) | +2.5 [+0.8, +4.3] | 0.004 | 0.039 | -10.8 | NOISE |
|  | sel | 603 (335) | +1.1 [-0.3, +2.7] | 0.130 | 1.000 | -14.0 |  |
| Q12 · Springs with the other two coins longer than usual minus the rest, σ | fit | 368 vs 250 (167) | +0.15 [-0.71, +0.97] | 0.730 | 1.000 | — | NOISE |
|  | sel | 191 vs 140 (98) | -0.37 [-1.10, +0.62] | 0.401 | 1.000 | — |  |

<!-- fin:FB -->

- **Q2** and **Q8** pass Holm in fit only. Q8: after a spring with falling OI, the price moves *less* than after the same thing in a random range (2.31σ against 2.71σ in fit), not more. OI stands in for liquidations, which have no public history.
- **Q11** passes Holm in fit only, in favour of being late. The practical reading is that five minutes do not matter.
- **Q7**: only about 7 % of alerts break in the perpetual and not in spot. There are 27 in selection.
- **Q1, Q2**: their net per alert is in the pooled rows of the net table above.
- **Q4**: neither frame is better. 4h minus 1h is negative in both samples and contains zero.

### Holes in the data at 1h

<!-- tabla:huecos -->

| Minutes missing, one hole a day | Lost alerts BTC | ETH | SOL | False new alerts, three coins |
|---|---|---|---|---|
| 1 | 0 of 723 | 0 of 665 | 0 of 560 | 2 |
| 5 | 5 of 723 | 1 of 665 | 5 of 560 | 8 |
| 30 | 670 of 723 | 617 of 665 | 525 of 560 | 28 |

<!-- fin:huecos -->

A candle with a missing minute is not filled in; the range is dropped.

### How much of a range is left once it can be recognised (Q6)

<!-- tabla:vida -->

| Def. | Frame | Sample | Ranges | Median candles before it can be recognised | Median candles left after | Distance to the far border, σ |
|---|---|---|---|---|---|---|
| D1 | 1d | fit | 23 | 15 | 6 | 1.7 |
| D1 | 1d | sel | 9 | 14 | 10 | 1.7 |
| D1 | 1h | fit | 696 | 15 | 9 | 1.7 |
| D1 | 1h | sel | 301 | 16 | 12 | 1.7 |
| D1 | 4h | fit | 172 | 15 | 7 | 1.7 |
| D1 | 4h | sel | 71 | 16 | 7 | 1.8 |
| D2 | 1d | fit | 49 | 40 | 20 | 4.5 |
| D2 | 1d | sel | 18 | 40 | 19 | 4.8 |
| D2 | 1h | fit | 1,069 | 40 | 24 | 3.9 |
| D2 | 1h | sel | 434 | 40 | 22 | 4.3 |
| D2 | 4h | fit | 274 | 40 | 21 | 3.9 |
| D2 | 4h | sel | 129 | 40 | 18 | 4.6 |

<!-- fin:vida -->

## Task 4 · The full A–E sequence (descriptive)

A state machine with fixed rules (`scripts/fases.py`): climax, automatic reaction, secondary test, spring, sign of strength, last point of support, exit. In brackets, the mean of 200 series in which the direction of each candle is drawn at random, with the same volume and volatility.

<!-- tabla:fases -->

| Frame | Schematic | Climax | Reaches B | Reaches C | Reaches D | Complete (E) | E by coin BTC/ETH/SOL |
|---|---|---|---|---|---|---|---|
| 1h | accumulation | 792 (665.3) | 160 (127.9) | 56 (52.9) | 14 (13.0) | 4 (5.5) | 3/1/0 |
| 1h | distribution | 825 (667.4) | 162 (128.3) | 72 (52.6) | 24 (13.2) | 10 (5.7) | 6/2/2 |
| 4h | accumulation | 174 (163.7) | 34 (32.2) | 18 (13.3) | 8 (3.4) | 0 (1.5) | 0/0/0 |
| 4h | distribution | 202 (163.5) | 41 (32.3) | 16 (13.4) | 6 (3.2) | 1 (1.3) | 1/0/0 |
| 1d | accumulation | 23 (21.3) | 6 (4.3) | 1 (1.8) | 0 (0.4) | 0 (0.2) | 0/0/0 |
| 1d | distribution | 31 (20.8) | 4 (4.1) | 1 (1.7) | 0 (0.4) | 0 (0.2) | 0/0/0 |

<!-- fin:fases -->

At 1h there are 21 % more climaxes than in the random series. Complete sequences are 14 against a mean of 11. By coin and schematic, five of the six 1h counts fall within the central 95 % of the random series; the sixth, BTC distribution, has 6 where that range ends at 5 (`tablas/fases.tsv`).

### How often the name is withdrawn (Q5)

<!-- tabla:nombres -->

| Frame | Label | Structures | Candles with the label | Withdrawn 12 candles later % | 40 later % | 100 later % | In the end % | In the end, random series % |
|---|---|---|---|---|---|---|---|---|
| 1h | A | 1,614 | 37,652 | 31 | 66 | 84 | 99 | 99 |
| 1h | B | 322 | 6,270 | 30 | 64 | 80 | 98 | 96 |
| 1h | C | 128 | 2,166 | 31 | 58 | 82 | 87 | 82 |
| 1h | D | 38 | 1,044 | 23 | 45 | 47 | 47 | 49 |
| 4h | A | 372 | 9,780 | 26 | 59 | 80 | 100 | 99 |
| 4h | B | 75 | 1,786 | 24 | 52 | 75 | 100 | 97 |
| 4h | C | 34 | 506 | 30 | 76 | 94 | 94 | 80 |
| 4h | D | 14 | 374 | 39 | 72 | 90 | 90 | 46 |
| 1d | A | 54 | 1,465 | 27 | 63 | 82 | 100 | 99 |
| 1d | B | 10 | 117 | 70 | 91 | 100 | 100 | 97 |
| 1d | C | 2 | 30 | 53 | 100 | 100 | 100 | 78 |

<!-- fin:nombres -->

A label is withdrawn when its structure is annulled: three candles outside on the wrong side, or a fall below the middle of the range in phase D.

### What happens after each phase, and how long it would take to know

<!-- tabla:despues -->

| Frame | Phase | n (eff.) | 12 candles after, σ over base rate [CI] | Cases a year | Cases needed for ½σ | Years needed | Status |
|---|---|---|---|---|---|---|---|
| 1h | A | 1,530 (841) | -0.60 [-0.86, -0.35] | 278.8 | 734 | 3 | exploratory |
| 1h | B | 306 (274) | -0.20 [-0.74, +0.35] | 55.8 | 469 | 8 | exploratory |
| 1h | C | 122 (117) | -0.62 [-1.50, +0.23] | 22.2 | 638 | 29 | exploratory |
| 1h | D | 36 (36) | -0.78 [-2.21, +0.52] | 6.6 | 499 | 76 | exploratory |
| 1h | E | 13 (13) | +0.22 [-2.23, +2.43] | 2.4 | 576 | 243 | UNCALIBRATED |
| 4h | A | 352 (193) | -1.02 [-1.81, -0.27] | 64.5 | 939 | 15 | exploratory |
| 4h | B | 69 (63) | -0.27 [-1.86, +1.05] | 12.6 | 937 | 74 | exploratory |
| 4h | C | 30 (29) | -1.32 [-4.37, +1.26] | 5.5 | 1,400 | 255 | UNCALIBRATED |
| 4h | D | 11 (11) | -0.36 [-2.82, +2.27] | 2.0 | 631 | 313 | UNCALIBRATED |
| 4h | E | 1 (1) | +0.06 | 0.2 | 376 | 2,053 | UNCALIBRATED |
| 1d | A | 52 (34) | +0.24 [-0.89, +1.65] | 9.9 | 787 | 80 | exploratory |
| 1d | B | 9 (8) | -2.34 [-7.09, +0.36] | 1.7 | 376 | 220 | UNCALIBRATED |
| 1d | C | 2 (2) | -1.86 | 0.4 | 376 | 988 | UNCALIBRATED |

<!-- fin:despues -->

This is why the full sequence is hard to measure: each step keeps only a fraction of the previous one. Of 1,617 climaxes at 1h, 322 reach B, 128 reach C, 38 reach D and 14 finish.

### After the climax (exploratory, found after the fact)

<!-- tabla:climax -->

| Frame | Climax | Sample | n (eff.) | Turn, σ over base rate [CI] | Turn, σ over other strong candles [CI] | Following it with barriers, net bp [CI] |
|---|---|---|---|---|---|---|
| 1h | selling climax | fit | 507 (284) | -0.14 [-0.56, +0.29] | -0.39 [-0.93, +0.13] | -7.5 [-20, +5] |
| 1h | buying climax | fit | 553 (336) | -0.89 [-1.27, -0.44] | -0.90 [-1.43, -0.35] | +1.2 [-6, +9] |
| 1h | both | fit | 1,060 (596) | -0.53 [-0.80, -0.23] | -0.65 [-1.03, -0.26] | -2.9 [-8, +3] |
| 1h | selling climax | sel | 242 (124) | -0.29 [-0.85, +0.38] | -0.50 [-1.36, +0.37] | -8.0 [-23, +7] |
| 1h | buying climax | sel | 229 (132) | -0.68 [-1.14, -0.10] | -0.72 [-1.51, +0.08] | -6.1 [-17, +5] |
| 1h | both | sel | 471 (245) | -0.48 [-0.88, +0.02] | -0.61 [-1.27, +0.07] | -7.1 [-16, +3] |
| 4h | selling climax | fit | 103 (53) | -1.31 [-3.17, +0.61] | -1.59 [-3.70, +0.54] | +33.9 [-15, +88] |
| 4h | buying climax | fit | 135 (83) | -0.13 [-0.77, +0.68] | -0.26 [-1.71, +1.27] | +10.3 [-23, +47] |
| 4h | both | fit | 238 (133) | -0.64 [-1.51, +0.30] | -0.84 [-2.42, +0.78] | +20.6 [-7, +51] |
| 4h | selling climax | sel | 60 (28) | -0.90 [-1.68, +0.27] | -2.21 [-3.79, -0.60] | +32.1 [-2, +81] |
| 4h | buying climax | sel | 57 (34) | -0.85 [-1.40, +0.63] | -0.29 [-1.94, +1.79] | -9.7 [-42, +22] |
| 4h | both | sel | 117 (60) | -0.88 [-1.36, +0.07] | -1.27 [-2.58, +0.17] | +11.8 [-12, +43] |

<!-- fin:climax -->

At 1h the price goes on in the direction of the climax. Held 12 hours without a stop, following it gives a gross +34 bp [+11, +58] in fit and +19 bp [−17, +54] in selection. The buying climax carries nearly all of it (`tablas/climax_pb.tsv`). In fit the best 5 % of cases make the average: without them it is −24 bp. In the used tail the effect is −0.43σ [−1.06, +0.25]: same sign, not proven.

## Task 5 · The card the app shows today

`app/wyckoff.py` was run day by day on public daily candles, with what was known each day, for 5,464 coin-days; 4,930 had a card (`tablas/ficha_app*.tsv`).

| After | Same phase % | Same reading % |
|---|---|---|
| 1 day | 86 | 89 |
| 5 days | 69 | 84 |
| 20 days | 39 | 67 |
| 40 days | 26 | 59 |

- Reading: neutral on 3,302 days, distribution on 1,626, accumulation on 2.
- Cause: spot flow votes «seller» on 75 % of days and futures flow on 73 %. Together they are 55 of the 100 points (`app/wyckoff.py:266`), and neither is compared with its own usual level.
- On 35 % of days a border moves more than 1 % from one day to the next.
- Difference from production: here the spot flow is Binance only and cut by UTC day; production uses the sessions stored in its database. The share of «accumulation» in production should be counted there before changing anything.

## Task 6 · The used tail, opened once

Label: **tail already used**. It decides nothing.

<!-- tabla:usado -->

| Frozen | n (eff.) | Effect, σ [CI] | p | Holm (5) | Net bp [CI] |
|---|---|---|---|---|---|
| C1 · Springs, pooled | 334 (167) | +0.52 [+0.20, +0.83] | 0.002 | 0.009 | -7.2 [-19, +5] |
| C2 · Upthrusts, pooled | 422 (205) | -0.10 [-0.41, +0.23] | 0.567 | 0.587 | -18.8 [-31, -7] |
| C3 · Low minus high volume | 101 (73) | +1.28 [-0.23, +2.29] | 0.055 | 0.220 | -6.2 [-24, +14] |
| C4 · Upthrust D1 1h | 132 (113) | -0.37 [-1.06, +0.32] | 0.294 | 0.587 | -33.0 [-48, -20] |
| C5 · Turn after a 1h climax | 460 (220) | -0.43 [-1.06, +0.25] | 0.192 | 0.577 | -5.6 [-13, +1] |

<!-- fin:usado -->

The sides swap. Upthrusts, which looked good, vanish; springs, which gave nothing, come out positive. None of the five pays its costs. This is a reason not to believe either side, not a reason to change sides.

## What could not be measured, why, and from when

| What | Why | From when |
|---|---|---|
| Whether complete A–E sequences work | 14 cases at 1h in 5.5 years, and as many in random series | Not with three coins: 243 years at 1h for half a σ |
| Anything at 1d | 3 to 17 cases per cell and sample | 52 to 222 years for half a σ |
| Each 4h cell | 20 to 97 cases per cell and sample | 15 to 62 years for half a σ |
| An edge as small as the cost, at 1h | It is 0.19σ, and one alert varies by about 3.8σ | 28 to 54 years per cell |
| Springs with real liquidations (Q8) | There is no public history; OI was the substitute | End of 2028 for some 200 cases: the project archives them second by second since 2026-10-20 (`tools/archivo/archiva.sh:56`), at about 100 such springs a year |
| Perpetual breaks and spot does not (Q7) | Some 22 cases a year | About 20 years for half a σ (rough estimate) |
| Low volume (C3) | One alert in six | Read on 2029-07-01; most likely still inconclusive |
| C1, C2, C4, C5 on clean data | All earlier data have been looked at | 2029-07-01, one reading |

<!-- tabla:potencia -->

| Cell | One σ, bp | Cost in σ | Cases a year | Years to see ½σ | Years to see an edge equal to the cost |
|---|---|---|---|---|---|
| D1 1h spring | 67 | 0.19 | 77 | 5 | 35 |
| D1 1h upthrust | 64 | 0.20 | 67 | 8 | 54 |
| D1 4h spring | 151 | 0.08 | 16 | 28 | 1,004 |
| D1 4h upthrust | 150 | 0.08 | 15 | 62 | 2,242 |
| D1 1d spring | 438 | 0.03 | 3 | 95 | 29,148 |
| D1 1d upthrust | 421 | 0.03 | 3 | 52 | 14,776 |
| D2 1h spring | 71 | 0.18 | 104 | 4 | 35 |
| D2 1h upthrust | 69 | 0.18 | 106 | 4 | 28 |
| D2 4h spring | 143 | 0.09 | 26 | 15 | 490 |
| D2 4h upthrust | 145 | 0.09 | 27 | 16 | 527 |
| D2 1d spring | 383 | 0.03 | 6 | 69 | 16,234 |
| D2 1d upthrust | 413 | 0.03 | 4 | 222 | 60,781 |

<!-- fin:potencia -->

## Limits

- Three coins that move together. The effective n corrects for overlap, not for all the resemblance between them.
- D1 and D2 are two readings of a theory that gives no numbers. A negative here does not refute a trader who draws ranges by eye; it says that these two rules, which anyone can check, add nothing over a random line.
- C4 and C5 were chosen after seeing the data. That is why they are frozen and not reported as findings.
- The test method errs a little: over 40 simulated batches without effect, it says «something» at 5 % between 2.5 % and 10 % of the time depending on the outcome (`tablas/calibra.tsv`).
- One rule had been left open: when a candle is both a pivot low and a pivot high, which goes first. The study takes the low first. With the opposite order, 8 of the 12 D1 cells change by one or two alerts; both versions are published (`tablas/replica.tsv`, `tablas/replica_otro_orden.tsv`).
- Not every series starts in January 2020. SOL starts in September 2020; open interest in September 2020 for BTC and December 2021 for ETH and SOL, so Q8 rests on fewer years. Volatility thirds need 90 days of history before the first case.
- Funding files end on 2026-11-30, so the net of the used tail leaves out the last three weeks.
- 40 of the 127 exploratory tests have p < 0.05 in some sample. They are cuts of the same alerts and carry no correction, so they are not 41 facts.

## Checks

- **Nothing looks ahead.** For each family, 20 random cuts, half of them exactly at an alert, with the future deleted and with the future replaced by noise: the same alerts and the same figures (`tests/test_r1.py`). A mutant that uses the next candle's σ is caught.
- **The yardstick sees what is there.** An effect of 1.5σ planted in synthetic series is found at about its size; without an effect, and on real prices shuffled in blocks, nothing is found (`tests/test_vara.py`).
- **Edges.** A candle exactly on the border, both sides broken in the same candle, target and stop in the same minute (`tests/test_aritmetica.py`).
- **Reproduction.** On 2026-12-23 the whole chain was run again from the raw files: every table came out identical, except the milliseconds in `tablas/coste_vivo.tsv`. `scripts/COMANDOS.sh` rebuilds every table; `HASHES.tsv` lists inputs, code and outputs; the tables in this file are filled from `tablas/` by `scripts/informe.py`.
