# T47 · Divergences, structure and the trend in every time frame

1. **No divergence, structure break, chart figure or volume-profile level gives an entry that pays.** 128 cells (what × time frame), 0 CANDIDATA. At 3m, 9m and 15m the net
   result of a 1:1 trade is −10 to −15 bp in every one of the 38 divergence and structure cells, with the whole 95 % CI below zero: the gross result is zero and the cost remains.
2. **The trend label (rising or falling highs and lows) lasts LESS than pure chance gives it at 3m, 9m, 15m and 1h.** Ten bars later it is still the same 38–42 % of the time; the same
   label on a price without direction gives 43–45 %. It holds in fit, in selection and in the already used tail. From 4h up it is not shown in both samples.
3. **After a change of trend the price does not go on in the new direction** in any frame (13 calibrated cells, none passes both samples). The trend is a description of the past, not a forecast.
4. **When the change is known, much of the move is gone:** the median turn has already moved 1.4 % (E) or 3.8 % (D) from the extreme at 1h, 2.8 % or 7.7 % at 4h, 6.7 % or 20 % at 1d.
5. **Agreement between frames adds nothing.** Turns at 15m with 1h and 4h in favour did no better than with both against (−0.08 / −0.13 σ). All three frames agree only 4–6 % of the time.
6. **The point of control, the value area and the low-volume nodes work like any other price.** The bounce is the same at a false level drawn at the same distance (9 of 9 cells RUIDO).
7. **A real pivot break is followed by more movement, but so is the break of any false level at the same distance.** There is nothing special about the pivot.
8. **ETH or SOL mark the divergence with BTC about one time in three** (35 % fit, 32 % selection); random pivots coincide 21–29 % of the time. Alone or accompanied, no difference in the result was found.
9. **Closing a long when a divergence appears against it:** +12 bp in fit and +10 bp in selection over closing at a random time, and neither CI excludes zero.
10. **A rise with OI falling (short covering) loses half of itself in 4.3 h (median), against 4.9 h with OI rising.** The difference is not distinguishable from zero.
11. **Limit of all this:** an edge of 10 bp at 1h, 45 bp at 4h or 200 bp at 1d could be there without this study seeing it. "No evidence" in those frames does not mean "proved absent".
12. 3d and 9d are SIN CALIBRAR in every family, and so is most of 1d. Section 9 says from which date they could be measured.
13. 300 hypotheses pre-registered and 176 exploratory. Seven frozen (six on the life of the trend label, one trivial): `scripts/confirma.py` tests them on data from 2026-12-23 on.
14. Trend definition proposed for the screen, by the rule written before measuring: **D** (20-bar displacement). It turns half as often as E and, at 1h, it is not worse than chance.
15. One bug of ours was found after the first look at the used tail and fixed; both versions are published. In the calibrated cells it moved no figure by more than 0.006 and changed one class (section 8).

Words used here. *Fit* = 2020-01..2023-12 (in practice from 2021-02 for BTC and ETH and from 2021-10 for SOL, because the volatility forecast needs 365 days first). *Selection* =
2024-01..2025-06. *Used tail* = 2025-07..2026-12-15, «tramo ya usado»: opened once, only for what was frozen. σ = volatility forecast of M1 for the horizon, which is always 10 bars of the
frame. *DIR* = return at expiry on the side of the alert, in σ. *MAG* = the largest excursion to either side, in σ. *Net 1:1* = target at 1 σ, stop at 1 σ, minus 11 bp fees, 1 bp
spread, 0.5 bp slippage and funding; both barriers in the same minute = stop. *Base* = entering on the same side at every bar of the same coin, quarter, UTC hour and kind of day. *Control
B* = the family's own false alerts. *n eff* = alerts that do not overlap, the three coins together. CI = 95 %, block bootstrap by calendar month, 10,000 replicas, seed 32052. Intervals
in square brackets. The class needs both controls to agree and Holm at 5 % within the family, in fit AND in selection. BTC, ETH and SOL perpetuals of Binance together.
The tables here come from `tablas/*.tsv` through `scripts/informe.py`; magnitude, 2:1 and hit rates are in `tablas/tablas.md`.

## 1. F7 · The trend in each frame

**E, structure:** up if the last two confirmed highs and the last two confirmed lows rise and the close has not lost the last low; down if the opposite; otherwise no trend. **D,
displacement:** up if the close moved more than one normal 20-bar deviation up in 20 bars; down if the opposite. Both use closed bars only. A *turn* is the first bar whose state is the opposite
of the last signed state; its time is the close of that bar.

**S1** = how often the label is the same 10 bars later, minus the same count on 200 series in which each candle is mirrored or not at random (same volatility, no direction). The control is needed
because a label built with overlapping bars persists by itself. **S2** = return in the 10 bars after a turn, over the base.

<!-- F7 -->
| definition · frame | n eff of turns fit / sel | turns per week and coin | same label 10 bars later: real / chance, fit | real / chance, sel | S1, fit | S1, sel | S1, used tail | S2 (price after the turn, σ over base), fit / sel | net 1:1 at the turn, bp, fit / sel | class S1 · S2 |
|---|---|---|---|---|---|---|---|---|---|---|
| E · 3m | 25181 / 13602 | 115.28 | 40.0 % / 44.4 % | 42.0 % / 45.3 % | -0.044 [-0.050, -0.038] | -0.033 [-0.037, -0.028] | -0.044 [-0.051, -0.038] | +0.003 / -0.005 | -12 / -12 | DESCRIPTOR · RUIDO |
| E · 9m | 8498 / 4555 | 39.08 | 38.8 % / 43.6 % | 41.1 % / 44.5 % | -0.048 [-0.054, -0.043] | -0.034 [-0.043, -0.025] | -0.049 [-0.055, -0.042] | +0.004 / +0.007 | -12 / -12 | DESCRIPTOR · RUIDO |
| E · 15m | 5115 / 2776 | 23.62 | 38.4 % / 43.4 % | 39.9 % / 44.0 % | -0.050 [-0.056, -0.043] | -0.040 [-0.051, -0.029] | -0.047 [-0.057, -0.037] | -0.005 / -0.019 | -13 / -14 | DESCRIPTOR · RUIDO |
| E · 1h | 1249 / 694 | 5.88 | 38.8 % / 42.8 % | 39.3 % / 43.1 % | -0.040 [-0.053, -0.026] | -0.038 [-0.061, -0.015] | -0.031 [-0.054, -0.011] | +0.037 / -0.043 | +2 / -20 | DESCRIPTOR · RUIDO |
| E · 4h | 318 / 164 | 1.46 | 37.3 % / 43.0 % | 38.7 % / 42.8 % | -0.057 [-0.082, -0.033] | -0.040 [-0.078, -0.000] | not opened | +0.037 / +0.055 | -12 / -14 | RUIDO · RUIDO |
| E · 8h | 159 / 83 | 0.72 | 42.2 % / 43.4 % | 36.5 % / 43.2 % | -0.013 [-0.055, +0.030] | -0.067 [-0.142, +0.001] | not opened | +0.088 / -0.114 | +18 / -77 | RUIDO · RUIDO |
| E · 1d | 48 / 31 | 0.22 | 42.5 % / 43.7 % | 34.2 % / 43.5 % | -0.012 [-0.090, +0.061] | -0.093 [-0.193, -0.002] | not opened | -0.280 / -0.086 | -20 / -160 | RUIDO · RUIDO |
| E · 3d | 17 / 10 | 0.06 | 44.8 % / 44.0 % | 41.9 % / 45.8 % | +0.007 [-0.153, +0.158] | -0.039 [-0.237, +0.122] | not opened | +0.252 / +0.083 | -235 / +24 | SIN CALIBRAR · SIN CALIBRAR |
| E · 9d | 4 / 3 | 0.01 | 56.5 % / 46.1 % | 32.9 % / 43.7 % | +0.104 [-0.232, +0.406] | -0.108 [-0.377, -0.040] | not opened | -0.355 / -1.115 | -124 / -1924 | SIN CALIBRAR · SIN CALIBRAR |
| D · 3m | 13818 / 7912 | 57.97 | 35.9 % / 39.7 % | 35.5 % / 39.7 % | -0.039 [-0.045, -0.033] | -0.042 [-0.047, -0.037] | -0.036 [-0.040, -0.032] | -0.020 / -0.016 | -13 / -13 | DESCRIPTOR · RUIDO |
| D · 9m | 4574 / 2562 | 18.92 | 37.6 % / 39.8 % | 36.4 % / 39.7 % | -0.022 [-0.028, -0.016] | -0.033 [-0.043, -0.024] | -0.017 [-0.026, -0.007] | -0.019 / +0.007 | -12 / -12 | DESCRIPTOR · RUIDO |
| D · 15m | 2624 / 1546 | 11.17 | 38.9 % / 39.9 % | 37.9 % / 39.8 % | -0.010 [-0.017, -0.002] | -0.019 [-0.029, -0.010] | not opened | +0.013 / -0.007 | -11 / -13 | RUIDO · RUIDO |
| D · 1h | 652 / 383 | 2.77 | 41.4 % / 40.3 % | 40.3 % / 40.2 % | +0.011 [-0.000, +0.024] | +0.001 [-0.017, +0.017] | not opened | +0.044 / +0.021 | -0 / -10 | RUIDO · RUIDO |
| D · 4h | 161 / 93 | 0.68 | 43.2 % / 39.6 % | 41.5 % / 40.0 % | +0.035 [+0.006, +0.065] | +0.015 [-0.036, +0.070] | not opened | +0.152 / +0.223 | -7 / +35 | RUIDO · RUIDO |
| D · 8h | 85 / 54 | 0.37 | 44.6 % / 39.9 % | 38.5 % / 39.8 % | +0.048 [+0.004, +0.090] | -0.013 [-0.085, +0.057] | not opened | +0.077 / -0.046 | +32 / -17 | RUIDO · RUIDO |
| D · 1d | 29 / 19 | 0.12 | 47.2 % / 39.4 % | 44.2 % / 39.1 % | +0.078 [+0.009, +0.138] | +0.051 [-0.085, +0.168] | not opened | -0.329 / -0.187 | -287 / -241 | SIN CALIBRAR · SIN CALIBRAR |
| D · 3d | 12 / 6 | 0.03 | 50.8 % / 39.0 % | 42.8 % / 38.9 % | +0.118 [-0.059, +0.270] | +0.039 [-0.153, +0.136] | not opened | -0.283 / +0.259 | -115 / +517 | SIN CALIBRAR · SIN CALIBRAR |
| D · 9d | 2 / 2 | 0.00 | 23.7 % / 36.1 % | 42.5 % / 39.3 % | -0.124 [-0.223, -0.075] | +0.032 [-0.431, +0.085] | not opened | · / · | · / · | SIN CALIBRAR · SIN CALIBRAR |

| confluence (E) | turns with / against the two upper frames, fit; sel (n eff) | difference in σ, fit | difference in σ, sel | net 1:1 with both in favour, bp | class |
|---|---|---|---|---|---|
| 15m+1h+4h | 727 / 796; 412 / 488 (633; 374) | -0.083 [-0.212, +0.034] | -0.133 [-0.244, -0.051] | -13 / -23 | RUIDO |
| 1h+4h+1d | 145 / 177; 77 / 100 (123; 72) | -0.180 [-0.452, +0.065] | -0.207 [-0.608, +0.203] | +12 / -39 | RUIDO |
| 4h+8h+1d | 39 / 55; 19 / 34 (34; 19) | -0.416 [-0.892, +0.034] | -0.727 [-1.571, -0.035] | -78 / +59 | SIN CALIBRAR |
<!-- /F7 -->

- The label is short-lived on any price: the median trend lasts about 22 bars with E and 45 with D, and about 24 and 43 on mirrored series. At 1h that is roughly one day (E) or two (D).
- S1 < 0 is a real property (the price reverses slightly inside a day) but it is small: 3 to 5 points. It gives no trade: the turns are worth −12 bp net at 3m–15m.
- The nearest miss is the turn of D at 4h: +0.15 [−0.01, +0.34] in fit and +0.22 [+0.09, +0.35] in selection. It fails the rule in fit, so it is RUIDO and was not frozen.
- Moving the day on which the 3d and 9d bars start changes the label on 20–31 % of the days, and to the opposite sign on 1.2 % at most (`tablas/F7_anclas.tsv`).

**How late one knows.** Any alert that needs a pivot waits three more bars. This is the exact earliest time at which a live system could speak, and what it costs:

<!-- RETRASO -->
| frame | a pivot is known after | price already moved by then, median (1 in 10 more than) | turn of trend D known: moved from the extreme, median of the three coins | turn of trend E |
|---|---|---|---|---|
| 3m | 9 min | 0.3 % (0.8 %) | 0.7 % | 0.3 % |
| 9m | 27 min | 0.5 % (1.4 %) | 1.2 % | 0.5 % |
| 15m | 45 min | 0.6 % (1.8 %) | 1.6 % | 0.6 % |
| 1h | 3 h | 1.3 % (3.7 %) | 3.8 % | 1.4 % |
| 4h | 12 h | 2.7 % (7.4 %) | 7.7 % | 2.8 % |
| 8h | 24 h | 4.0 % (10.8 %) | 11.1 % | 4.4 % |
| 1d | 72 h | 7.2 % (18.4 %) | 20.3 % | 6.7 % |
| 3d | 216 h | 13.7 % (32.9 %) | 34.9 % | 16.6 % |
| 9d | 648 h | 24.7 % (51.0 %) | 47.2 % | 29.3 % |
<!-- /RETRASO -->

## 2. F3 · Price against open interest (in contracts)

`oi` = the extreme is not confirmed by the level of OI; `doi3` = contracts entering in the three bars around the pivot. Not measured at 3m and 9m: OI arrives every 5 min. Control B in F1–F4 = pairs of
pivots with the same price pattern whose indicator does confirm, matched by coin, side and distance.

<!-- F3 -->
| variant · frame | n fit / sel (n eff) | alerts per week and coin | DIR over base, fit | DIR over base, sel | DIR over control B, fit | DIR over control B, sel | net 1:1, bp, fit | net 1:1, bp, sel | class |
|---|---|---|---|---|---|---|---|---|---|
| oi · 15m | 10890 / 7033 (4976 / 2995) | 25.9 / 30.0 | +0.025 [-0.002, +0.052] | +0.010 [-0.020, +0.039] | +0.032 [+0.000, +0.066] | +0.013 [-0.024, +0.049] | -11 [-13, -10] | -13 [-15, -11] | RUIDO |
| oi · 1h | 2777 / 1688 (1233 / 712) | 6.6 / 7.2 | -0.010 [-0.049, +0.027] | +0.049 [-0.007, +0.107] | +0.046 [-0.008, +0.102] | +0.103 [+0.005, +0.187] | -16 [-23, -9] | -13 [-20, -5] | RUIDO |
| oi · 4h | 596 / 392 (290 / 174) | 1.4 / 1.7 | -0.015 [-0.134, +0.106] | -0.091 [-0.222, +0.034] | +0.019 [-0.106, +0.141] | -0.090 [-0.254, +0.086] | -26 [-55, +5] | -36 [-70, -4] | RUIDO |
| oi · 8h | 300 / 176 (140 / 82) | 0.7 / 0.8 | +0.014 [-0.103, +0.124] | +0.015 [-0.157, +0.215] | +0.065 [-0.085, +0.217] | -0.148 [-0.482, +0.185] | -64 [-134, +7] | -16 [-98, +65] | RUIDO |
| oi · 1d | 95 / 63 (44 / 27) | 0.2 / 0.3 | +0.220 [-0.029, +0.452] | -0.055 [-0.363, +0.247] | +0.210 [-0.191, +0.600] | -0.064 [-0.344, +0.411] | -15 [-260, +250] | -182 [-396, +72] | SIN CALIBRAR |
| doi3 · 15m | 11901 / 7473 (5390 / 3195) | 28.4 / 31.9 | +0.022 [-0.008, +0.050] | +0.005 [-0.021, +0.032] | +0.026 [-0.010, +0.060] | +0.006 [-0.034, +0.048] | -11 [-13, -9] | -13 [-16, -11] | RUIDO |
| doi3 · 1h | 3028 / 1818 (1336 / 750) | 7.2 / 7.8 | -0.027 [-0.068, +0.012] | +0.002 [-0.066, +0.064] | +0.006 [-0.052, +0.069] | +0.008 [-0.069, +0.088] | -18 [-25, -11] | -13 [-22, -5] | RUIDO |
| doi3 · 4h | 695 / 472 (322 / 196) | 1.7 / 2.0 | -0.023 [-0.116, +0.070] | -0.063 [-0.162, +0.012] | -0.021 [-0.128, +0.092] | -0.052 [-0.214, +0.106] | -16 [-45, +15] | -29 [-62, +4] | RUIDO |
| doi3 · 8h | 350 / 220 (161 / 96) | 0.8 / 0.9 | +0.048 [-0.058, +0.150] | +0.086 [-0.078, +0.253] | -0.036 [-0.245, +0.172] | -0.007 [-0.272, +0.266] | -59 [-125, +10] | -15 [-74, +43] | RUIDO |
| doi3 · 1d | 120 / 91 (60 / 32) | 0.3 / 0.4 | +0.206 [-0.033, +0.454] | -0.023 [-0.272, +0.225] | +0.139 [-0.296, +0.465] | -0.267 [-0.649, +0.158] | +4 [-177, +184] | -152 [-351, +46] | RUIDO |
<!-- /F3 -->

## 3. F2 · Price against CVD

`perp` = futures CVD, `spot` = spot CVD, `ambas` = both diverge at once. What is measured is the pattern (a price extreme the CVD does not confirm), not the level of the spot–futures difference, which had
already failed at 4h (#39; `investigacion/2026-12-revision/NEGATIVOS.md`).

<!-- F2 -->
| variant · frame | n fit / sel (n eff) | alerts per week and coin | DIR over base, fit | DIR over base, sel | DIR over control B, fit | DIR over control B, sel | net 1:1, bp, fit | net 1:1, bp, sel | class |
|---|---|---|---|---|---|---|---|---|---|
| perp · 3m | 28525 / 17404 (18343 / 10523) | 68.0 / 74.2 | +0.012 [+0.002, +0.022] | -0.007 [-0.023, +0.009] | +0.013 [-0.000, +0.026] | -0.015 [-0.039, +0.009] | -12 [-12, -11] | -13 [-13, -12] | RUIDO |
| perp · 9m | 10117 / 6319 (6299 / 3709) | 24.1 / 27.0 | -0.002 [-0.028, +0.024] | -0.010 [-0.038, +0.019] | -0.009 [-0.044, +0.026] | -0.016 [-0.040, +0.009] | -11 [-12, -9] | -13 [-14, -11] | RUIDO |
| perp · 15m | 6162 / 4064 (3776 / 2285) | 14.7 / 17.3 | +0.022 [-0.009, +0.054] | +0.012 [-0.022, +0.043] | +0.020 [-0.018, +0.060] | +0.005 [-0.046, +0.048] | -10 [-12, -8] | -12 [-15, -10] | RUIDO |
| perp · 1h | 1578 / 1094 (936 / 591) | 3.8 / 4.7 | +0.051 [+0.001, +0.097] | +0.025 [-0.049, +0.099] | +0.042 [-0.042, +0.131] | -0.004 [-0.108, +0.108] | -11 [-21, -2] | -9 [-23, +6] | RUIDO |
| perp · 4h | 457 / 278 (273 / 147) | 1.1 / 1.2 | +0.025 [-0.076, +0.119] | -0.023 [-0.142, +0.113] | +0.013 [-0.193, +0.207] | -0.018 [-0.251, +0.226] | +13 [-30, +57] | -24 [-69, +26] | RUIDO |
| perp · 8h | 253 / 148 (139 / 75) | 0.6 / 0.6 | +0.191 [+0.024, +0.369] | +0.113 [-0.094, +0.316] | +0.268 [-0.012, +0.548] | +0.174 [-0.355, +0.497] | +36 [-50, +127] | +0 [-73, +83] | RUIDO |
| perp · 1d | 92 / 69 (45 / 31) | 0.2 / 0.3 | +0.222 [-0.117, +0.576] | +0.127 [-0.211, +0.456] | -0.107 [-0.530, +0.399] | +0.278 [-0.545, +2.630] | +32 [-274, +351] | +121 [-142, +379] | RUIDO |
| spot · 3m | 38479 / 20006 (22525 / 11643) | 91.7 / 85.3 | -0.002 [-0.015, +0.010] | -0.002 [-0.021, +0.016] | -0.001 [-0.017, +0.013] | -0.006 [-0.026, +0.012] | -13 [-13, -12] | -13 [-14, -13] | RUIDO |
| spot · 9m | 12687 / 6832 (7395 / 3915) | 30.2 / 29.1 | +0.000 [-0.022, +0.022] | -0.029 [-0.072, +0.015] | +0.003 [-0.021, +0.029] | -0.023 [-0.064, +0.018] | -12 [-14, -10] | -14 [-16, -12] | RUIDO |
| spot · 15m | 7495 / 4250 (4356 / 2400) | 17.9 / 18.1 | +0.015 [-0.012, +0.041] | +0.002 [-0.031, +0.033] | +0.003 [-0.025, +0.031] | -0.005 [-0.045, +0.034] | -11 [-13, -8] | -13 [-16, -10] | RUIDO |
| spot · 1h | 1874 / 1122 (1060 / 600) | 4.5 / 4.8 | +0.026 [-0.028, +0.075] | +0.010 [-0.035, +0.056] | +0.031 [-0.033, +0.095] | +0.014 [-0.044, +0.073] | -14 [-22, -5] | -14 [-21, -6] | RUIDO |
| spot · 4h | 505 / 279 (279 / 150) | 1.2 / 1.2 | -0.137 [-0.307, +0.018] | +0.028 [-0.102, +0.161] | -0.206 [-0.409, +0.002] | +0.071 [-0.132, +0.258] | -12 [-53, +31] | -13 [-56, +29] | RUIDO |
| spot · 8h | 251 / 126 (144 / 72) | 0.6 / 0.5 | -0.056 [-0.197, +0.096] | -0.068 [-0.311, +0.167] | -0.150 [-0.395, +0.104] | -0.061 [-0.391, +0.296] | -57 [-125, +17] | -64 [-140, +10] | RUIDO |
| spot · 1d | 87 / 49 (50 / 25) | 0.2 / 0.2 | +0.115 [-0.176, +0.406] | +0.194 [-0.247, +0.621] | -0.322 [-0.897, +0.138] | +0.468 [-0.066, +1.208] | -45 [-282, +190] | +149 [-148, +426] | SIN CALIBRAR |
| ambas · 3m | 13823 / 8011 (10884 / 6120) | 32.9 / 34.2 | +0.005 [-0.012, +0.021] | -0.016 [-0.040, +0.009] | +0.008 [-0.015, +0.030] | -0.027 [-0.060, +0.009] | -12 [-13, -12] | -13 [-14, -13] | RUIDO |
| ambas · 9m | 4909 / 2908 (3781 / 2185) | 11.7 / 12.4 | +0.001 [-0.041, +0.044] | -0.044 [-0.091, +0.003] | -0.001 [-0.051, +0.049] | -0.040 [-0.089, +0.005] | -11 [-14, -8] | -14 [-17, -12] | RUIDO |
| ambas · 15m | 2962 / 1870 (2268 / 1367) | 7.1 / 8.0 | +0.012 [-0.034, +0.057] | -0.012 [-0.065, +0.036] | +0.022 [-0.031, +0.080] | -0.006 [-0.072, +0.055] | -11 [-14, -8] | -13 [-17, -10] | RUIDO |
| ambas · 1h | 741 / 496 (562 / 351) | 1.8 / 2.1 | +0.046 [-0.038, +0.126] | -0.026 [-0.118, +0.066] | +0.075 [-0.052, +0.202] | -0.036 [-0.177, +0.113] | -10 [-26, +5] | -25 [-37, -11] | RUIDO |
| ambas · 4h | 216 / 121 (164 / 87) | 0.5 / 0.5 | -0.040 [-0.215, +0.141] | -0.246 [-0.434, -0.025] | -0.182 [-0.449, +0.040] | -0.042 [-0.507, +0.315] | +5 [-51, +62] | -66 [-125, +3] | RUIDO |
| ambas · 8h | 115 / 52 (81 / 41) | 0.3 / 0.2 | +0.252 [-0.021, +0.549] | -0.077 [-0.464, +0.284] | +0.426 [-0.200, +0.865] | +0.204 [-0.390, +0.842] | +40 [-72, +163] | -83 [-234, +69] | RUIDO |
| ambas · 1d | 43 / 31 (28 / 21) | 0.1 / 0.1 | +0.180 [-0.244, +0.589] | +0.368 [-0.068, +0.779] | -0.138 [-0.527, +0.559] | +1.164 [+0.144, +2.638] | +22 [-347, +383] | +315 [-38, +611] | SIN CALIBRAR |
<!-- /F2 -->

After a divergence at 3m–15m the price moves a little less than at any other time and a little more than after a confirmed extreme. The two controls contradict each other, so it is not a descriptor either.

## 4. F6 · Volume profile

Levels of the closed day, week and two-day range (50 price bins, volume of 1-min candles, value area 70 %), fixed before the price touches them. `poc` = most traded price, `borde` = edges of the value area,
`lvn` = lowest-volume node inside it. The alert is the first touch and the side is the bounce. Control B = false levels at the same distance in σ. Horizons: 4 h, 24 h and 8 h.

<!-- F6 -->
| variant · frame | n fit / sel (n eff) | alerts per week and coin | DIR over base, fit | DIR over base, sel | DIR over control B, fit | DIR over control B, sel | net 1:1, bp, fit | net 1:1, bp, sel | class |
|---|---|---|---|---|---|---|---|---|---|
| poc · dia | 1379 / 762 (1012 / 560) | 3.3 / 3.3 | +0.080 [+0.007, +0.154] | +0.138 [+0.045, +0.239] | +0.005 [-0.054, +0.065] | +0.044 [-0.032, +0.116] | -3 [-9, +4] | -3 [-12, +7] | RUIDO |
| borde · dia | 2890 / 1659 (1722 / 963) | 6.9 / 7.1 | +0.011 [-0.038, +0.060] | +0.034 [-0.028, +0.097] | -0.048 [-0.086, -0.009] | -0.032 [-0.088, +0.024] | -12 [-18, -7] | -11 [-15, -6] | RUIDO |
| lvn · dia | 841 / 441 (687 / 362) | 2.0 / 1.9 | +0.071 [-0.026, +0.167] | +0.115 [-0.005, +0.246] | +0.011 [-0.059, +0.084] | +0.014 [-0.090, +0.115] | -5 [-14, +6] | -6 [-15, +4] | RUIDO |
| poc · semana | 249 / 153 (168 / 90) | 0.6 / 0.7 | -0.190 [-0.348, -0.047] | +0.040 [-0.226, +0.309] | -0.124 [-0.251, +0.003] | +0.108 [-0.112, +0.343] | -59 [-111, -11] | -30 [-74, +12] | RUIDO |
| borde · semana | 475 / 284 (256 / 152) | 1.1 / 1.2 | +0.038 [-0.139, +0.203] | +0.044 [-0.139, +0.247] | +0.055 [-0.055, +0.166] | +0.054 [-0.048, +0.158] | +4 [-26, +33] | -26 [-67, +15] | RUIDO |
| lvn · semana | 140 / 65 (108 / 48) | 0.3 / 0.3 | -0.042 [-0.297, +0.222] | +0.042 [-0.376, +0.532] | -0.020 [-0.197, +0.165] | +0.026 [-0.156, +0.241] | +22 [-15, +60] | -7 [-69, +59] | RUIDO |
| poc · rango | 278 / 158 (228 / 133) | 0.7 / 0.7 | +0.076 [-0.056, +0.206] | +0.232 [+0.070, +0.405] | +0.062 [-0.042, +0.167] | +0.138 [-0.011, +0.273] | -21 [-40, -2] | -7 [-31, +16] | RUIDO |
| borde · rango | 569 / 325 (382 / 208) | 1.4 / 1.4 | -0.038 [-0.128, +0.054] | -0.038 [-0.156, +0.074] | -0.035 [-0.112, +0.043] | -0.169 [-0.339, -0.010] | -28 [-43, -15] | -24 [-37, -12] | RUIDO |
| lvn · rango | 92 / 35 (85 / 31) | 0.2 / 0.1 | +0.139 [-0.108, +0.384] | -0.083 [-0.321, +0.185] | -0.015 [-0.261, +0.247] | -0.384 [-0.585, -0.072] | -19 [-58, +19] | -40 [-87, +9] | RUIDO |
<!-- /F6 -->

The day's POC looks good against the base (+0.08 and +0.14 σ) and disappears against false levels (+0.005 and +0.04): what bounces is the price arriving from far away, not the level. It is touched 62 and 61 %
of the time, a false one 59 and 58 %.

## 5. F4 · Price against RSI 14

`regular`, `oculta` (hidden) and `zona` (first extreme beyond 70/30).

<!-- F4 -->
| variant · frame | n fit / sel (n eff) | alerts per week and coin | DIR over base, fit | DIR over base, sel | DIR over control B, fit | DIR over control B, sel | net 1:1, bp, fit | net 1:1, bp, sel | class |
|---|---|---|---|---|---|---|---|---|---|
| regular · 3m | 27413 / 15582 (17105 / 9494) | 65.3 / 66.5 | -0.011 [-0.024, +0.001] | -0.004 [-0.026, +0.016] | -0.015 [-0.031, +0.001] | -0.010 [-0.037, +0.015] | -13 [-13, -12] | -13 [-13, -12] | RUIDO |
| regular · 9m | 8953 / 5181 (5587 / 3153) | 21.3 / 22.1 | -0.007 [-0.041, +0.024] | -0.027 [-0.063, +0.009] | -0.009 [-0.044, +0.023] | -0.028 [-0.061, +0.008] | -13 [-15, -11] | -13 [-15, -11] | RUIDO |
| regular · 15m | 5474 / 3234 (3383 / 1904) | 13.0 / 13.8 | +0.017 [-0.015, +0.051] | -0.013 [-0.051, +0.033] | +0.009 [-0.024, +0.044] | -0.029 [-0.079, +0.031] | -11 [-14, -8] | -14 [-16, -12] | RUIDO |
| regular · 1h | 1473 / 826 (880 / 481) | 3.5 / 3.5 | -0.003 [-0.073, +0.063] | +0.012 [-0.107, +0.115] | -0.007 [-0.084, +0.068] | -0.017 [-0.138, +0.102] | -18 [-30, -8] | +1 [-14, +16] | RUIDO |
| regular · 4h | 381 / 238 (231 / 141) | 0.9 / 1.0 | +0.023 [-0.142, +0.172] | +0.023 [-0.090, +0.136] | +0.032 [-0.161, +0.243] | +0.016 [-0.138, +0.177] | +17 [-35, +69] | -10 [-56, +37] | RUIDO |
| regular · 8h | 187 / 106 (108 / 60) | 0.4 / 0.5 | +0.123 [-0.054, +0.288] | -0.007 [-0.226, +0.203] | +0.074 [-0.193, +0.343] | -0.127 [-0.562, +0.411] | -5 [-94, +83] | -5 [-102, +96] | RUIDO |
| regular · 1d | 54 / 32 (32 / 23) | 0.1 / 0.1 | +0.211 [-0.054, +0.480] | +0.256 [-0.321, +0.768] | -0.099 [-0.547, +0.501] | +0.413 [-0.288, +0.998] | -88 [-418, +236] | +116 [-269, +477] | SIN CALIBRAR |
| oculta · 3m | 32958 / 18636 (19401 / 10626) | 78.5 / 79.5 | -0.003 [-0.015, +0.010] | -0.013 [-0.030, +0.003] | +0.003 [-0.012, +0.019] | -0.010 [-0.031, +0.009] | -13 [-14, -12] | -13 [-14, -13] | RUIDO |
| oculta · 9m | 11593 / 6390 (6595 / 3584) | 27.6 / 27.3 | -0.009 [-0.027, +0.009] | +0.011 [-0.011, +0.034] | +0.005 [-0.021, +0.030] | +0.008 [-0.019, +0.037] | -13 [-15, -11] | -13 [-14, -12] | RUIDO |
| oculta · 15m | 7043 / 3793 (3950 / 2105) | 16.8 / 16.2 | -0.005 [-0.031, +0.023] | -0.005 [-0.041, +0.031] | +0.014 [-0.020, +0.051] | +0.010 [-0.040, +0.058] | -13 [-16, -10] | -13 [-16, -11] | RUIDO |
| oculta · 1h | 1824 / 1006 (1005 / 541) | 4.3 / 4.3 | +0.013 [-0.048, +0.069] | +0.054 [-0.024, +0.134] | +0.041 [-0.035, +0.108] | +0.076 [-0.025, +0.171] | -17 [-28, -7] | -5 [-17, +7] | RUIDO |
| oculta · 4h | 467 / 264 (264 / 136) | 1.1 / 1.1 | -0.133 [-0.252, -0.006] | -0.156 [-0.314, +0.001] | -0.130 [-0.313, +0.060] | -0.136 [-0.341, +0.050] | -26 [-63, +12] | -46 [-100, +1] | RUIDO |
| oculta · 8h | 217 / 114 (126 / 64) | 0.5 / 0.5 | -0.122 [-0.247, +0.013] | -0.158 [-0.374, +0.070] | -0.016 [-0.210, +0.171] | -0.170 [-0.497, +0.134] | -56 [-143, +31] | -90 [-181, -8] | RUIDO |
| oculta · 1d | 72 / 46 (36 / 26) | 0.2 / 0.2 | -0.125 [-0.575, +0.292] | -0.252 [-0.540, +0.086] | +0.387 [-0.243, +1.073] | +0.217 [-0.577, +0.835] | +289 [-25, +610] | -26 [-276, +309] | SIN CALIBRAR |
| zona · 3m | 5918 / 3431 (4353 / 2513) | 14.1 / 14.6 | -0.002 [-0.037, +0.033] | -0.027 [-0.091, +0.028] | +0.030 [-0.048, +0.111] | -0.022 [-0.111, +0.065] | -13 [-15, -12] | -12 [-14, -10] | RUIDO |
| zona · 9m | 2132 / 1213 (1545 / 889) | 5.1 / 5.2 | -0.018 [-0.076, +0.040] | -0.050 [-0.117, +0.023] | -0.021 [-0.128, +0.090] | -0.007 [-0.160, +0.145] | -14 [-18, -10] | -15 [-18, -11] | RUIDO |
| zona · 15m | 1339 / 749 (963 / 547) | 3.2 / 3.2 | -0.004 [-0.060, +0.053] | -0.025 [-0.120, +0.074] | -0.093 [-0.190, +0.024] | +0.172 [-0.077, +0.427] | -13 [-19, -6] | -14 [-22, -6] | RUIDO |
| zona · 1h | 432 / 252 (310 / 168) | 1.0 / 1.1 | -0.038 [-0.165, +0.090] | -0.126 [-0.386, +0.101] | -0.074 [-0.256, +0.124] | +0.154 [-0.164, +0.664] | -29 [-51, -8] | -0 [-26, +25] | RUIDO |
| zona · 4h | 114 / 76 (78 / 54) | 0.3 / 0.3 | +0.147 [-0.131, +0.420] | +0.075 [-0.101, +0.296] | +0.161 [-0.310, +0.536] | +0.243 [-0.695, +1.226] | +67 [-13, +145] | -37 [-132, +62] | RUIDO |
| zona · 8h | 65 / 39 (42 / 24) | 0.2 / 0.2 | +0.411 [+0.173, +0.641] | +0.105 [-0.158, +0.362] | +1.032 [-0.285, +1.721] | +0.449 [-0.292, +1.421] | +106 [-47, +242] | -26 [-187, +170] | SIN CALIBRAR |
| zona · 1d | 14 / 9 (10 / 8) | 0.0 / 0.0 | +0.250 [-0.269, +0.818] | -0.329 [-1.827, +0.795] | -0.966 [-3.897, +1.429] | +0.702 [-0.590, +2.079] | -191 [-893, +553] | -108 [-1002, +797] | SIN CALIBRAR |
<!-- /F4 -->

## 6. F1 · Price against volume

`vol3` = volume of the three bars around the pivot; `volhora` = the same relative to that hour's usual volume (does not exist at 1d and above).

<!-- F1 -->
| variant · frame | n fit / sel (n eff) | alerts per week and coin | DIR over base, fit | DIR over base, sel | DIR over control B, fit | DIR over control B, sel | net 1:1, bp, fit | net 1:1, bp, sel | class |
|---|---|---|---|---|---|---|---|---|---|
| vol3 · 3m | 43932 / 25533 (23374 / 12959) | 104.7 / 108.9 | -0.004 [-0.014, +0.006] | +0.008 [-0.009, +0.024] | -0.006 [-0.019, +0.007] | +0.010 [-0.009, +0.029] | -13 [-13, -12] | -13 [-13, -12] | RUIDO |
| vol3 · 9m | 13886 / 8200 (7524 / 4155) | 33.1 / 35.0 | -0.003 [-0.023, +0.015] | -0.013 [-0.040, +0.014] | -0.006 [-0.033, +0.020] | -0.010 [-0.042, +0.022] | -13 [-15, -11] | -14 [-15, -12] | RUIDO |
| vol3 · 15m | 8189 / 4873 (4460 / 2484) | 19.5 / 20.8 | -0.010 [-0.040, +0.020] | -0.002 [-0.042, +0.040] | -0.034 [-0.067, +0.000] | -0.026 [-0.079, +0.023] | -13 [-15, -10] | -13 [-16, -10] | RUIDO |
| vol3 · 1h | 1987 / 1232 (1068 / 610) | 4.7 / 5.3 | +0.007 [-0.044, +0.060] | -0.015 [-0.081, +0.050] | +0.015 [-0.043, +0.077] | -0.029 [-0.114, +0.044] | -11 [-20, -2] | -5 [-15, +5] | RUIDO |
| vol3 · 4h | 572 / 320 (301 / 160) | 1.4 / 1.4 | +0.007 [-0.093, +0.104] | -0.014 [-0.104, +0.086] | +0.064 [-0.073, +0.195] | +0.007 [-0.152, +0.147] | +12 [-25, +49] | -14 [-53, +24] | RUIDO |
| vol3 · 8h | 306 / 165 (159 / 75) | 0.7 / 0.7 | -0.030 [-0.185, +0.136] | +0.101 [-0.147, +0.379] | -0.005 [-0.224, +0.213] | -0.113 [-0.505, +0.325] | -13 [-87, +67] | +20 [-58, +101] | RUIDO |
| vol3 · 1d | 113 / 59 (56 / 30) | 0.3 / 0.3 | +0.142 [-0.130, +0.421] | -0.016 [-0.389, +0.347] | +0.020 [-0.333, +0.494] | -0.019 [-0.551, +0.682] | -11 [-210, +197] | -19 [-202, +164] | RUIDO |
| volhora · 3m | 44749 / 26040 (23462 / 13006) | 106.6 / 111.1 | -0.004 [-0.014, +0.005] | +0.007 [-0.011, +0.025] | -0.007 [-0.020, +0.005] | +0.010 [-0.008, +0.026] | -13 [-13, -12] | -13 [-13, -12] | RUIDO |
| volhora · 9m | 14417 / 8382 (7678 / 4210) | 34.4 / 35.8 | -0.002 [-0.021, +0.017] | -0.000 [-0.026, +0.026] | -0.005 [-0.027, +0.015] | +0.009 [-0.018, +0.038] | -13 [-14, -11] | -13 [-14, -12] | RUIDO |
| volhora · 15m | 8498 / 5009 (4491 / 2514) | 20.2 / 21.4 | -0.002 [-0.033, +0.028] | +0.013 [-0.021, +0.053] | -0.021 [-0.057, +0.015] | -0.002 [-0.046, +0.043] | -12 [-15, -9] | -13 [-15, -10] | RUIDO |
| volhora · 1h | 2168 / 1295 (1132 / 630) | 5.2 / 5.5 | -0.034 [-0.088, +0.019] | -0.036 [-0.109, +0.038] | -0.044 [-0.122, +0.027] | -0.067 [-0.160, +0.036] | -15 [-25, -4] | -13 [-23, -3] | RUIDO |
| volhora · 4h | 582 / 329 (296 / 155) | 1.4 / 1.4 | +0.042 [-0.061, +0.142] | -0.039 [-0.147, +0.073] | +0.158 [+0.033, +0.275] | -0.068 [-0.279, +0.148] | +31 [-5, +68] | -13 [-49, +24] | RUIDO |
| volhora · 8h | 295 / 160 (152 / 74) | 0.7 / 0.7 | -0.002 [-0.156, +0.164] | +0.059 [-0.178, +0.303] | -0.000 [-0.202, +0.218] | -0.161 [-0.513, +0.269] | -13 [-88, +67] | +19 [-61, +97] | RUIDO |
<!-- /F1 -->

## 7. F5 · Breaks and chart figures

`bos` = close beyond a confirmed pivot with the trend; `choch` = against it; `doble` = double top or bottom; `hch` = head and shoulders, with horizontal neckline. Control B = false levels born at another
time, at the same distance. Triangles, wedges and trend lines were NOT measured: choosing the points needs human judgement and no closed rule was found that does not add free thresholds.

<!-- F5 -->
| variant · frame | n fit / sel (n eff) | alerts per week and coin | DIR over base, fit | DIR over base, sel | DIR over control B, fit | DIR over control B, sel | net 1:1, bp, fit | net 1:1, bp, sel | class |
|---|---|---|---|---|---|---|---|---|---|
| bos · 3m | 40163 / 24345 (18959 / 10820) | 95.7 / 103.8 | -0.016 [-0.033, +0.000] | -0.024 [-0.046, -0.001] | +0.006 [-0.010, +0.022] | -0.018 [-0.043, +0.009] | -13 [-13, -12] | -13 [-14, -12] | RUIDO |
| choch · 3m | 30732 / 17862 (18731 / 10468) | 73.2 / 76.2 | -0.029 [-0.044, -0.015] | +0.002 [-0.015, +0.018] | -0.010 [-0.026, +0.006] | +0.004 [-0.011, +0.019] | -13 [-14, -13] | -12 [-13, -12] | DESCRIPTOR |
| doble · 3m | 20835 / 11897 (14065 / 7813) | 49.6 / 50.7 | -0.017 [-0.036, +0.001] | -0.010 [-0.030, +0.008] | +0.001 [-0.017, +0.019] | +0.000 [-0.020, +0.019] | -13 [-14, -12] | -13 [-14, -12] | RUIDO |
| hch · 3m | 7666 / 4260 (6404 / 3556) | 18.3 / 18.2 | -0.030 [-0.056, -0.007] | +0.026 [-0.009, +0.061] | -0.009 [-0.034, +0.016] | +0.049 [+0.008, +0.085] | -13 [-14, -12] | -11 [-11, -10] | RUIDO |
| bos · 9m | 13090 / 7863 (6141 / 3544) | 31.2 / 33.5 | -0.010 [-0.038, +0.017] | -0.031 [-0.062, -0.002] | -0.006 [-0.037, +0.022] | -0.030 [-0.070, +0.008] | -13 [-14, -11] | -13 [-14, -11] | RUIDO |
| choch · 9m | 10118 / 5716 (6207 / 3373) | 24.1 / 24.4 | +0.006 [-0.015, +0.027] | -0.003 [-0.040, +0.037] | +0.011 [-0.013, +0.035] | -0.002 [-0.042, +0.038] | -12 [-13, -10] | -12 [-15, -10] | RUIDO |
| doble · 9m | 7309 / 4132 (4789 / 2647) | 17.4 / 17.6 | -0.007 [-0.044, +0.029] | +0.002 [-0.035, +0.044] | -0.003 [-0.042, +0.037] | +0.007 [-0.031, +0.049] | -12 [-14, -10] | -14 [-16, -12] | RUIDO |
| hch · 9m | 2553 / 1396 (2110 / 1153) | 6.1 / 6.0 | -0.007 [-0.051, +0.037] | -0.063 [-0.113, -0.008] | -0.005 [-0.051, +0.040] | -0.068 [-0.128, -0.003] | -11 [-15, -8] | -14 [-17, -10] | RUIDO |
| bos · 15m | 7703 / 4562 (3627 / 2095) | 18.4 / 19.5 | -0.004 [-0.041, +0.033] | -0.045 [-0.090, +0.001] | -0.014 [-0.054, +0.026] | -0.038 [-0.093, +0.014] | -15 [-18, -12] | -14 [-16, -12] | RUIDO |
| choch · 15m | 6030 / 3494 (3663 / 2032) | 14.4 / 14.9 | -0.005 [-0.036, +0.024] | -0.009 [-0.050, +0.040] | -0.030 [-0.061, -0.001] | -0.012 [-0.056, +0.039] | -13 [-16, -10] | -11 [-14, -8] | RUIDO |
| doble · 15m | 4397 / 2466 (2882 / 1606) | 10.5 / 10.5 | +0.003 [-0.032, +0.037] | -0.031 [-0.089, +0.018] | +0.001 [-0.037, +0.038] | -0.023 [-0.087, +0.038] | -12 [-15, -9] | -12 [-16, -9] | RUIDO |
| hch · 15m | 1568 / 831 (1288 / 690) | 3.7 / 3.5 | -0.025 [-0.083, +0.032] | +0.012 [-0.073, +0.091] | -0.015 [-0.086, +0.054] | +0.029 [-0.070, +0.117] | -12 [-18, -6] | -13 [-18, -7] | RUIDO |
| bos · 1h | 1933 / 1095 (902 / 518) | 4.6 / 4.7 | +0.022 [-0.035, +0.079] | -0.038 [-0.124, +0.061] | -0.013 [-0.086, +0.063] | -0.083 [-0.169, +0.011] | -9 [-19, +1] | -34 [-46, -23] | RUIDO |
| choch · 1h | 1369 / 867 (839 / 497) | 3.3 / 3.7 | +0.025 [-0.043, +0.096] | +0.026 [-0.040, +0.092] | -0.012 [-0.073, +0.053] | +0.031 [-0.040, +0.098] | -13 [-25, -1] | -1 [-11, +8] | RUIDO |
| doble · 1h | 1083 / 592 (708 / 385) | 2.6 / 2.5 | +0.028 [-0.032, +0.086] | +0.047 [-0.032, +0.136] | -0.008 [-0.084, +0.069] | +0.071 [-0.020, +0.166] | +1 [-14, +17] | -6 [-21, +10] | RUIDO |
| hch · 1h | 370 / 195 (309 / 159) | 0.9 / 0.8 | -0.029 [-0.113, +0.058] | +0.165 [+0.015, +0.315] | -0.078 [-0.198, +0.043] | +0.060 [-0.123, +0.250] | -16 [-34, +4] | +4 [-21, +27] | RUIDO |
| bos · 4h | 443 / 275 (221 / 122) | 1.1 / 1.2 | +0.107 [-0.091, +0.327] | -0.010 [-0.208, +0.223] | +0.015 [-0.174, +0.207] | -0.202 [-0.409, +0.011] | -28 [-78, +23] | -35 [-82, +14] | RUIDO |
| choch · 4h | 346 / 220 (217 / 123) | 0.8 / 0.9 | -0.079 [-0.233, +0.073] | +0.131 [-0.025, +0.284] | -0.094 [-0.231, +0.045] | -0.023 [-0.156, +0.125] | -31 [-79, +20] | -8 [-63, +44] | RUIDO |
| doble · 4h | 272 / 134 (181 / 92) | 0.6 / 0.6 | +0.010 [-0.150, +0.180] | +0.093 [-0.137, +0.319] | -0.000 [-0.158, +0.165] | +0.048 [-0.132, +0.199] | -8 [-54, +41] | +26 [-37, +85] | RUIDO |
| hch · 4h | 94 / 55 (77 / 43) | 0.2 / 0.2 | -0.018 [-0.281, +0.274] | +0.278 [-0.151, +0.696] | -0.162 [-0.488, +0.160] | +0.356 [-0.090, +0.790] | -16 [-94, +57] | +68 [-17, +138] | RUIDO |
| bos · 8h | 276 / 121 (115 / 53) | 0.7 / 0.5 | +0.136 [-0.054, +0.315] | -0.120 [-0.441, +0.176] | -0.020 [-0.136, +0.089] | -0.226 [-0.502, +0.015] | +29 [-52, +108] | -46 [-169, +77] | RUIDO |
| choch · 8h | 205 / 101 (116 / 61) | 0.5 / 0.4 | +0.061 [-0.104, +0.232] | +0.263 [+0.024, +0.541] | -0.011 [-0.203, +0.183] | +0.213 [+0.018, +0.439] | -25 [-102, +52] | +67 [-24, +161] | RUIDO |
| doble · 8h | 133 / 68 (92 / 42) | 0.3 / 0.3 | -0.078 [-0.322, +0.174] | +0.112 [-0.375, +0.645] | -0.141 [-0.334, +0.066] | +0.067 [-0.396, +0.570] | -31 [-134, +78] | +66 [-60, +182] | RUIDO |
| hch · 8h | 46 / 29 (36 / 23) | 0.1 / 0.1 | +0.082 [-0.326, +0.489] | -0.294 [-0.704, +0.129] | +0.123 [-0.311, +0.567] | -0.198 [-0.663, +0.310] | +106 [-54, +265] | -3 [-195, +217] | SIN CALIBRAR |
| bos · 1d | 78 / 39 (41 / 20) | 0.2 / 0.2 | -0.376 [-0.765, -0.056] | -0.155 [-0.373, +0.041] | -0.284 [-0.696, +0.099] | -0.097 [-0.420, +0.187] | +131 [-143, +388] | -7 [-328, +299] | SIN CALIBRAR |
| choch · 1d | 67 / 35 (34 / 20) | 0.2 / 0.1 | +0.046 [-0.122, +0.243] | -0.113 [-0.470, +0.197] | +0.043 [-0.282, +0.334] | -0.050 [-0.447, +0.267] | +138 [-116, +351] | +144 [-291, +599] | SIN CALIBRAR |
| doble · 1d | 40 / 32 (28 / 19) | 0.1 / 0.1 | +0.043 [-0.353, +0.581] | -0.289 [-0.567, -0.030] | -0.075 [-0.356, +0.280] | -0.323 [-0.746, -0.020] | -46 [-436, +357] | -215 [-520, +130] | SIN CALIBRAR |
| hch · 1d | 16 / 7 (12 / 7) | 0.0 / 0.0 | -0.521 [-1.123, +0.030] | -0.558 [-0.914, -0.268] | -0.273 [-1.079, +0.224] | -0.455 [-1.018, +0.157] | -78 [-598, +396] | -572 [-1124, +171] | SIN CALIBRAR |
<!-- /F5 -->

`choch` at 3m is the only DESCRIPTOR of the 128 cells: in the 30 minutes that follow, the largest excursion is 0.03–0.04 σ smaller than usual. That is about one basis point, and it did not
repeat in the used tail (−0.014 [−0.047, +0.019]). It has no practical use.

## 8. Bank questions T47-Q1 to Q5 (own Holm family)

<!-- BANCO -->
| question | what is compared | n fit / sel (n eff) | effect, fit | effect, sel | Holm fit / sel | class |
|---|---|---|---|---|---|---|
| Q1 | share of BTC alerts also seen in ETH or SOL within ±1 bar, minus random pivots | 545 / 324 (482 / 277) | +14.1 [+8.6, +19.9] pp | +3.1 [-2.2, +8.7] pp | 0.000 / 0.786 | RUIDO |
| Q2 | net 1:1 of futures-only divergences over the base rate of the same hours | 837 / 598 (619 / 416) | +2.8 [-10.0, +16.9] bp | +16.9 [-2.5, +35.5] bp | 1.000 / 0.388 | RUIDO |
| Q3 | long liquidations in the 4 h after the alert (over volume): early morning + weekend minus US hours | 107 (25), one sample | -5.7 [-21.5, +12.2] bp of volume | same sample | 1.000 / 0.786 | SIN CALIBRAR |
| Q4 | closing the long at the alert minus holding, over closing at a random time of the same age | 4208 / 3195 (636 / 437) | +11.9 [-1.3, +24.7] bp | +10.5 [-8.1, +29.2] bp | 0.284 / 0.786 | RUIDO |
| Q5 | hours until half the rise is lost: OI down minus OI up | 1368 / 990 (226 / 132) | -0.2 [-2.3, +1.9] h | -2.5 [-5.9, +0.5] h | 1.000 / 0.506 | RUIDO |
<!-- /BANCO -->

- **Q1.** Futures CVD at 1h, ±1 bar. With volume or RSI the three coins coincide more (37–46 % against 12–16 % by chance, at 1h); that part is descriptive.
- **Q2.** "Futures only" is read as: the futures CVD fails to confirm and the spot CVD does confirm. The net itself is −11.5 [−26, +4] bp in fit (n 837) and +4.3 [−15, +23] in selection (n 598). The
  opposite reading (spot only) gives −15.6 and −4.9; both at once, −10.4 and −24.8. None pays.
- **Q3.** Own capture, 2026-11-09..12-15: 60 alerts in US hours, 69 at weekends, 38 in the early morning. With n eff 25 it is SIN CALIBRAR. On the first day of each month (public data) the difference
  is −6.4 [−11.5, −1.6] bp, but the usual level of those days is set by a few crashes, so it is only descriptive.
- **Q4.** n = pairs of open long × alert; the effective n is 636 and 437.
- **Q5.** Rises of at least 1 σ in 4 h. 13–16 % had not lost half after 72 h (censored, counted as 72 h). Medians: 4.3 h against 4.9 h in fit; 4.2 h against 5.1 h in selection.

**What was done after seeing data, declared.**
- *Mirrored series (F7).* SOL has 5 days without candles in 2022 (02-26..28 and 04-01..02). Our mirrored series stopped being valid after the first gap, so the chance level of S1 came from BTC and ETH only.
  It was found AFTER the first look at the used tail, fixed with a test, and F7 and its five frozen rows were recomputed (`F7_primera.tsv` and `usado.tsv` keep the first version). E at 1h went from Holm
  0.13 to 0.02 in selection. It was then frozen as C7, before opening the used tail for it; there it gives −0.031 [−0.054, −0.011].
- *Holes in Q3.* The first rule called a hole 30 min of silence in one exchange and removed calm periods; it was changed to both exchanges silent for 45 min. Both are in `Q3.tsv` and the conclusion is the same.
- *The four other changes to code after it was registered* are descriptive or cosmetic (turns per week, an unused output file, the type of an empty table, comments). `PREREGISTROS.tsv` has every version.

**Exploratory, decides nothing.** The number of indicators that diverge at once (0 to 5) shows no ladder: with 4 or 5 the net at 1h is −28 bp in fit and −4 in selection. The opposite case stands out at 1h:
an extreme that all five confirm, traded as a reversal, does worse than the base in both samples (−0.11 [−0.19, −0.03] and −0.13 [−0.24, −0.02] σ). It does not appear at 15m or 4h, it is one of 15 cells,
and nobody pre-registered it. CVD of three exchanges and Bybit's OI do not change any conclusion.

## 9. What could not be measured, and since when it could

What this study was able to see:

<!-- POTENCIA -->
| frame | cells | half-width of the 95 % CI of DIR, σ, fit / sel | half-width of the CI of the net, bp, fit / sel | median net 1:1, bp | cells whose whole net CI is below 0 | above 0 |
|---|---|---|---|---|---|---|
| 3m | 12 / 12 | 0.014 / 0.019 | 0.6 / 0.6 | -12.6 / -12.7 | 12 / 12 | 0 / 0 |
| 9m | 12 / 12 | 0.027 / 0.037 | 1.8 / 1.8 | -12.4 / -13.5 | 12 / 12 | 0 / 0 |
| 15m | 14 / 14 | 0.031 / 0.042 | 2.9 / 2.7 | -12.0 / -13.2 | 14 / 14 | 0 / 0 |
| 1h | 14 / 14 | 0.058 / 0.076 | 10.4 / 11.8 | -14.1 / -7.4 | 10 / 6 | 0 / 0 |
| 4h | 14 / 14 | 0.155 / 0.143 | 45.5 / 48.0 | -10.0 / -19.2 | 0 / 1 | 0 / 0 |
| 8h | 14 / 12 | 0.170 / 0.240 | 83.3 / 83.8 | -12.9 / -10.0 | 0 / 1 | 0 / 0 |
| 1d | 9 / 3 | 0.276 / 0.334 | 254.6 / 198.3 | +3.8 / -18.5 | 0 / 0 | 0 / 0 |
<!-- /POTENCIA -->

| not measured | why | when |
|---|---|---|
| 9d, all families | 2–3 independent alerts in 18 months | not within ten years at this rate |
| 3d, all families | mostly 6–12 independent alerts in 18 months | with only new data, 30 are reached between 2030 and 2034 |
| D at 1d; `spot`, `ambas`, `oi`, RSI and the breaks at 1d | n eff 19–29 in one of the samples | with only new data, between mid-2028 and mid-2029; `zona` and `hch`, after 2031 |
| OI at 3m and 9m | OI arrives every 5 min | never with this source |
| Q3 with own liquidations | n eff 25; holes in the capture | 30 independent alerts by the first week of January 2027; a difference of 6 bp needs about ten months (autumn 2027) |
| CVD of three exchanges in fit | spot of the three only from 2022-12 | already covered from there on |
| Triangles, wedges, trend lines | no closed definition | when somebody writes one |
| The live delay of our own data | the study uses the close of the bar; production adds the arrival of the candle | when the route of DISENO.md exists |

**Coverage** (days with data per year; `tablas/COBERTURA.tsv`). Binance perpetual: complete from 2020-01-01 for BTC and ETH; SOL from 2020-09-14, with 5 days missing in 2022. Binance spot: complete until
2026-11-12. OI of Binance: BTC from 2020-09, ETH and SOL from 2021-12; OI of Bybit: BTC from 2020-07-20, ETH from 2020-10-21, SOL from 2021-06-29. Three perpetual exchanges from 2021-10 and three spot exchanges from
2022-12. Between 2021-12-07 and 2022-12-20 Bybit perpetual only has whole seconds, which does not affect 1-min bars. OKX spot starts on 2021-08-31.
**Own liquidations, holes found:** 11-13T15:56–17:56Z (not in the brief), 11-16T15:31Z–11-18T02:05Z, 11-22T19:22–20:08Z (46 min; it may be natural silence) and 12-19T19:03–22:02Z. On 12-05 there is no hole in the liquidation events.

## 10. How far to trust it

- **Nothing looks ahead:** `tests/test_r1.py` cuts the data at 20 random instants per family, recomputes, and every earlier alert is identical. It includes a deliberate leak that the test catches.
- **The yardstick can say yes and no:** `tests/test_vara.py` plants an alert with a real advantage and it comes out CANDIDATA; 20 random families come out RUIDO; S1 is zero on a random walk.
- **The arithmetic** of each metric is checked against cases worked by hand (`tests/test_aritmetica.py`).
- The bar anchor is 2020-01-01T00:00Z. Up to 1d it coincides with midnight UTC.
- The net uses 11 + 1 + 0.5 bp for every trade; with +2 bp of stress nothing changes class, because nothing passed without it.
- The rehearsal of `confirma.py` on 13 weeks of selection is in `tablas/confirma_ensayo.tsv`. It decides nothing.
