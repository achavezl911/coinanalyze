# T54, T56 and T34b: events, seasonality, correlation and lead between assets
1. Nothing here pays or predicts direction. 293 contrasts, 0 CANDIDATA. What survives describes how much the price moves, not where it goes.
2. CPI, payrolls (NFP) and the Fed multiply BTC volatility by 3.4, 2.8 and 3.7 in the first 5 minutes; the excess is gone after about 2 h, 30-60 min and 4 h. In the first hour BTC moves a median of 65, 45 and 106 bp, against 28-29 bp in the same weekday and hour without event (n 66, 66, 43); ETH moves 96, 59 and 85 bp, SOL 181, 87 and 157. BTC goes up in 50, 52 and 58 % of cases, which cannot be told from a coin toss.
3. There is no calm before an event (84 cells, none passes), and JOLTS and the monthly option expiry do nothing measurable.
4. Holding a position through CPI: the stop is touched within one hour either side in 11.7 % of cases against 3.2 % without CPI (+8.5 points, 95 % CI 3.8 to 13.6; 61 CPIs). The worst 5 % of outcomes is no worse, and the average result cannot be told apart from zero.
5. Owner's hypothesis, "dollar and Nasdaq falling = BTC falling" (538 days): the Nasdaq half holds (same-day correlation +0.50); the dollar half does not: taken alone it runs the other way (-0.21, BTC tends to rise when the dollar falls). With the Nasdaq down BTC lost 82 bp when the dollar fell too and 149 bp when it rose, but that gap is not established (+66 bp, 95 % CI -3 to +135). Neither says anything about the next day.
6. No asset leads another in a usable way. At one second the correlation is already 0.62-0.66 for BTC-ETH, it is gone after about 3 s, and the leader changes from month to month. When BTC falls through futures, ETH is already half way in 46-48 % of cases; the median time to half way is 1 to 3 s.
7. After a BTC jump ETH closes the gap within 60 min in 74.5 % of cases, against 61 % at ordinary times, but it travels the same distance the other way in 72.8 %. That is volatility, not "ETH completes the move".
8. The BTC-ETH correlation holds when heavy volume comes in: 0.84 against 0.87 in hours with equal BTC variance. The raw figure (0.85 against 0.83) says the opposite, because it is biased upwards.
9. The last 30 days predict next week's correlation better than the whole history (mean error 0.030 against 0.039 for BTC-ETH, 0.058 against 0.092 for BTC-SOL). A panel should show 30 days, with its n.
10. When BTC and SOL rise together, SOL open interest falls in 55 % of hours, against 37 % when SOL rises alone: more closing of positions, although spot buys in about 85 % of both.
11. The hour and the day of the week do describe volume and volatility, and last year's profile works the next year (BTC: 14 UTC x1.35 volume, 05 UTC x0.55, Saturday x0.49). Net flow by hour or day is not stable.
12. The official calendar looks right: 37 of 386 dates look quiet, 10 % against about 33 % if dates were arbitrary. The production table `macro_event` has 4 wrong rows (section 6).
13. For every other study that uses the shared tape `/datos/derivados/v2`: the Binance perpetual has days counted 2 to 4 times and days that are empty but marked as covered (section 8). This study is not affected.

Classes and figures follow. Fit = 2020-01..2023-12, selection = 2024-01..2025-06, spent tail = 2025-07..2026-12-15 («tramo ya usado», read only for what had passed). `DESCRIPTOR*` = passes Holm in fit and repeats the sign in selection, but selection has n < 30. CI = 95 %, 10,000 block resamples, seed 32052. Every cell is in `HIPOTESIS.tsv` and `resultados/`. A second program, with other code and other candles, gives the same 39 headline figures (section 7).

## 1. T54, events
Effect = ln(volatility at the event) minus the mean over the same weekday and New York hour, 1 to 8 weeks before and after, with no listed event in the window. A value of 0.69 means twice the volatility. There is about one event of each type per month, so effective n is close to n: at least 92 % of it in every cell after the event and 90 % before it (the lowest are JOLTS in SOL, 36 of 39 and 35 of 39).

| Cell | n fit / sel / tail | Fit [CI] | Selection | Spent tail | Class |
|---|---|---|---|---|---|
| CPI, BTC, 0-60 min | 48 / 18 / 17 | +0.61 [0.39, 0.83] | +0.80 | +0.62 | DESCRIPTOR* |
| CPI, BTC, 0-15 min | 48 / 18 / 17 | +0.86 [0.58, 1.15] | +1.28 | +1.12 | DESCRIPTOR* |
| CPI, ETH, 0-60 min | 48 / 18 / 17 | +0.55 [0.34, 0.78] | +0.77 | +0.63 | DESCRIPTOR* |
| CPI, SOL, 0-60 min | 39 / 18 / 17 | +0.67 [0.40, 0.94] | +0.78 | +0.61 | DESCRIPTOR* |
| NFP, BTC, 0-15 min | 48 / 18 / 17 | +0.66 [0.51, 0.82] | +1.01 | +0.97 | DESCRIPTOR* |
| NFP, BTC, 0-60 min | 48 / 18 / 17 | +0.32 [0.19, 0.45] | +0.65 | +0.66 | DESCRIPTOR* |
| Fed, BTC, 0-60 min | 31 / 12 / 12 | +0.93 [0.70, 1.15] | +0.79 | +1.02 | DESCRIPTOR* |
| Fed, BTC, 0-240 min | 31 / 12 / 12 | +0.66 [0.53, 0.79] | +0.54 | +0.64 | DESCRIPTOR* |
| Fed, SOL, 0-60 min | 27 / 12 / - | +0.80 [0.58, 1.02] | +0.75 | not read | SIN CALIBRAR |
| PPI, ETH, 0-15 min | 48 / 17 / 16 | +0.32 [0.15, 0.50] | +0.43 | +0.68 | DESCRIPTOR* |
| PPI, BTC, 0-15 min | 48 / 17 / - | +0.32 [0.14, 0.51] | +0.45 | not read | RUIDO (Holm 0.0504) |
| JOLTS, BTC, 0-15 min | 48 / 18 / - | +0.03 [-0.12, 0.19] | +0.14 | not read | RUIDO |
| Monthly expiry, BTC, 0-60 min | 32 / 12 / - | +0.20 [0.00, 0.40] | -0.08 | not read | RUIDO |
| Quarterly expiry, BTC, 0-60 min | 16 / 6 / - | +0.08 [-0.04, 0.21] | +0.06 | not read | SIN CALIBRAR |
| Any type, 0-24 h | - | - | - | - | none passes |
| Before: 60 min before CPI, BTC | 48 / 18 / - | +0.06 [-0.07, 0.19] | +0.03 | not read | RUIDO |
| Before: 60 min before the Fed, BTC | 31 / 12 / - | +0.23 [0.01, 0.47] | +0.03 | not read | RUIDO (Holm 1) |

Size and duration for BTC, fit and selection together (`a_movimiento.tsv`, `a1_duracion.tsv`):

| Event (n) | Median move at 15 min, 60 min, 4 h, 24 h (bp) | Same hour without event (bp) | Volatility ratio at 0-5, 5-15, 15-30, 30-60 min, 1-2 h, 2-4 h |
|---|---|---|---|
| CPI (66) | 52, 65, 135, 179 | 17, 29, 74, 153 | 3.4, 1.9, 1.6, 1.3, 1.14, 1.06 |
| NFP (66) | 47, 45, 78, 100 | 15, 29, 91, 119 | 2.8, 1.5, 1.3, 1.1, 1.0, 1.06 |
| Fed (43) | 41, 106, 184, 256 | 15, 28, 52, 161 | 3.7, 2.0, 1.55, 2.1, 1.6, 1.35 |

ETH and SOL, median move at 60 min against the same hour without event: ETH 96 vs 39 bp (CPI), 59 vs 31 (NFP), 85 vs 34 (Fed); SOL 181 vs 64, 87 vs 55 and 157 vs 59 (n 57, 56, 39 in SOL). These sizes are descriptive, with no test of their own.

The Fed has a second burst at 30-60 min, when the press conference takes place. NFP cannot be told from its control at 4 h and 24 h (mean difference -4 bp [-32, +27] and +15 bp [-48, +90]).

Direction (A3, the only event family that could give a CANDIDATA): follow the first 15 minutes, out at 1 h, 4 h or 24 h; 36 cells. None passes; the lowest Holm value is 0.45. The largest figure is Fed, BTC, 24 h: net +141 bp in fit with n 29, +90 bp [-101, 270] in selection with n 11. That is SIN CALIBRAR and I did not pursue it.

## 2. T54 bank questions (own Holm family, m = 5, BTC)
| Question | n | Effective n fit / sel | Effect over the control [CI] | Net / remark | Class |
|---|---|---|---|---|---|
| Q1 futures lead at CPI and Fed | 108 events | 71 / 24 | 51 % vs 59 %: -7.7 points [-18.7, +2.8]; vs weekend -4.8 [-15.1, +5.2] | both markets push harder (z 1.5 and 1.6 vs 0.6 and 0.4); futures share of volume 86 % vs 83.5 % | RUIDO |
| Q2 hold through CPI, worst 5 % | 394 positions, 61 CPIs | 48 / 18 | -1.31 vs -1.30 sigmas: -0.01 [-0.17, +0.15] | stop touched within ±1 h: 11.7 % vs 3.2 %, +8.5 points [3.8, 13.6] | RUIDO (tail); stop rate is a secondary |
| Q3 longs leaving, calm minus agitated | 17 in fit | 17 / 3 | open interest drop -0.44 points [-1.51, +0.72] | excess over control: calm +0.32 (n 20), middle +0.38 (25), agitated +0.71 (26) | SIN CALIBRAR |
| Q4 open interest in the range before an event | 149 | 103 / 45 | +0.97 % vs +1.55 %: -0.58 points [-1.06, -0.09]; fit alone -0.60 [-1.23, +0.06] | net spot buying the same (+0.39 points [-0.55, +1.26]) | RUIDO (Holm 0.25) |
| Q5 failed breaks | 65 breaks in 175 events | 48 / 18 | 49 % vs 47 %: +2.6 points [-13, +18] | breaks are 2.7 times more frequent (37 % vs 13.5 %) | RUIDO |

- Q2: ETH 11.6 % vs 2.8 %, SOL 13.9 % vs 3.0 %. Longs and shorts are both in the grid with symmetric barriers, so the target is touched as often as the stop by construction. EXPLORATORY: the minute that touches the stop closes further beyond it, median 17 bp vs 11 (BTC), 26 vs 14 (ETH), 28 vs 11 (SOL).
- Q3 with real liquidations, only 11 events since 2026-08-18: longs 29 bp of volume vs 9 in BTC, 54 vs 15 in ETH, 38 vs 10 in SOL. SIN CALIBRAR.
- Q5, EXPLORATORY: failed breaks came earlier (minute 11 vs 20 in BTC, 9 vs 18 in SOL, 12 vs 14 in ETH).

## 3. T56, correlation and lead
| Cell | n fit / sel / tail | Effective n fit / sel | Fit [CI] | Selection [CI] | Spent tail | Net | Class |
|---|---|---|---|---|---|---|---|
| C1 error of 30 days minus error of all history (Fisher z), BTC-ETH | 196 / 78 / 75 weeks | 94 / 74 | -0.033 [-0.053, -0.015] | -0.044 [-0.072, -0.019] | -0.075 | - | DESCRIPTOR |
| C1 BTC-SOL | 157 / 78 / 75 | 56 / 30 | -0.081 [-0.121, -0.044] | -0.047 [-0.083, -0.013] | -0.132 | - | DESCRIPTOR |
| C1 ETH-SOL | 157 / 78 / 75 | 57 / 47 | -0.081 [-0.122, -0.043] | -0.042 [-0.070, -0.013] | -0.159 | - | DESCRIPTOR |
| C2 lead BTC over ETH, 1 min | 1461 / 547 days | 698 / 436 | -0.003 [-0.006, +0.001] | -0.005 [-0.009, -0.002] | not read | - | RUIDO |
| C2 lead BTC over ETH, 1 s | 181 / 92 days (6 / 3 months) | 10 / 16 | -0.014 [-0.044, +0.012] | -0.031 [-0.045, -0.014] | not read | - | RUIDO |
| C2 lead BTC over SOL, 1 s | 181 / 92 (6 / 3 months) | 8 / see below | +0.025 [-0.008, +0.073] | -0.026 [-0.032, -0.022] | not read | - | RUIDO |
| C2 lead ETH over SOL, 60 min | 39 / 18 months | 39 / 18 | -0.035 [-0.058, -0.013] | -0.024 [-0.056, +0.010] | -0.013, does not hold | - | DESCRIPTOR*, falls in the tail |
| C3 enter ETH after a BTC jump, 1 min | 1472 / 460 alerts | 1246 / 460 | gross +3.9 bp [1.4, 6.5] | +2.2 [-0.3, 5.0] | not read | -8.6 / -10.3 bp | RUIDO (does not pay) |
| C3 other 7 cells (ETH, SOL; 1-60 min) | 460-1895 | 460-1895 | gross -3.2 to +6.2 bp | -3.4 to +3.2 bp | not read | -16 to -6 bp | RUIDO |

C2 has 15 cells, the others are RUIDO as well. Negative = the second asset goes first. A lead of 1 s is shorter than deciding and sending an order, so it would be a descriptor at best. Shuffling the days gives 0 at every scale, 1 s included (`c2_control_barajado.tsv`). At 1 s the sample is 6 months in fit and 3 in selection, fixed beforehand: with 3 blocks the selection interval says little, and the effective n the formula gives for BTC over SOL (92) is an artefact. By year, SOL did lag at 1 minute in 2020 (+0.05 behind BTC, +0.06 behind ETH, 108 days) and slightly in 2021 (+0.01); since 2022 there is nothing or the opposite sign.

Yearly correlation: BTC-ETH 0.80-0.88, BTC-SOL 0.62 (2021) to 0.83 (2026), ETH-SOL 0.63 to 0.86. The weekend is a little lower (BTC-ETH 0.83 vs 0.86). These yearly tables include the spent tail. Error of the forecast in correlation units, fit and selection together: BTC-ETH 0.030 with 30 days and 0.039 with all history (274 weeks), BTC-SOL 0.058 and 0.092 (235), ETH-SOL 0.058 and 0.090 (235) (`c1_error.tsv`).

### T56 bank questions (own Holm family, m = 5)
| Question | n fit / sel | Effective n | Effect over the control [CI] | Remark | Class |
|---|---|---|---|---|---|
| Q1 ETH closes the gap in 60 min | 1970 / 624 | 1964 / 624 | +13.6 points [11.6, 15.6] / +10.4 [7.2, 13.7]; tail +6.2 | the mirror decides: +3.4 [0.9, 5.9] / -3.1 [-7.0, +0.6], RUIDO | DESCRIPTOR of volatility |
| Q2 range of ETH after a BTC fall with cascade | 627 / 288 pairs | 627 / 286 | ratio 0.93 [0.88, 0.98] / 0.97 [0.89, 1.05] | 135 bp vs 145 over 60 min; SOL 196 vs 211 | RUIDO |
| Q3 what is left to save in ETH 5 s after the alert | 754 / 321 | 593 / 208 | -0.5 bp [-5.2, +3.1] / -0.7 [-10.4, +7.8] | getting out costs 6.25 bp; random times -0.1 / +3.8 bp | RUIDO |
| Q4 correlation in volume bursts, bias removed | 2942 / 1263 pairs | 1396 / 296 | z -0.123 [-0.140, -0.106] / -0.137 [-0.169, -0.101]; tail -0.159 | 0.839 vs 0.873; the three terciles agree; below 0.5 in 0.7 % of bursts vs 1.3 % | DESCRIPTOR |
| Q5 SOL open interest falling, joint rises minus lone rises | 477 / 335 pairs | 435 / 308 | +19.3 points [12.7, 25.5] / +15.8 [7.7, 23.8]; tail +20.5 | 55 % vs 37 %; 49 % of all hours; ETH replica RUIDO (n 174 in fit) | DESCRIPTOR |

- Q1: at the alert ETH had already done its part in 46 % of 5245 cases. The weekend is the same (73.6 % vs 74.8 %). By session, closed vs random times vs the mirror: Asia 72, 57, 67 % (n 504); Europe 76, 63, 72 % (449); United States 77, 65, 76 % (925); 20-24 UTC 72, 55, 73 % (265); weekend 74, 61, 73 % (693). In none of them does closing beat the mirror. SOL is the same: 70, 60, 69 % (2716). The preregistered control leaves out hours with another alert in the next 2 h, which looks ahead and flatters the effect; without that the gain is +12.2 and +8.3 points (`q56_1_control.tsv`). The reading does not change, because the mirror decides it.
- Q2: the cascade is inferred from the open interest drop, and that is a poor stand-in for liquidations: rank correlation -0.03 to 0.13; 20-22 % overlap of the top tenth against 10 % by chance. With real liquidations (EXPLORATORY) the ratios run from 1.00 to 1.14 and all CIs include 1.
- Q4: the textbook variance-bias formula expects 0.96 in bursts. It assumes that ETH's own noise does not grow in a burst, and it does, so the matched pairs decide.

## 4. T34b, dollar and Nasdaq (one sample, 2024-10-16 to 2026-12-15, 538 days, blocks of 20 market days)
There is no separate fit and selection, and about two thirds of the days lie in the spent tail. The sign had to hold in the 4 consecutive parts. Effective n: 27 blocks for the intervals. Power: with 538 days, 80 % for |correlation| >= 0.12.

| Test | n | Estimate [CI] | Four parts | Class |
|---|---|---|---|---|
| BTC and Nasdaq, same day | 538 | +0.50 [0.44, 0.55] | 0.50, 0.49, 0.53, 0.52 | DESCRIPTOR |
| BTC and broad dollar, same day | 538 | -0.21 [-0.33, -0.06] | -0.14, -0.12, -0.23, -0.37 | DESCRIPTOR |
| BTC on days with both falling, minus the rest | 92 vs 446 | -88 bp [-149, -27] | -17, -90, -214, -61 | DESCRIPTOR |
| Dollar once the Nasdaq is in the model | 538 | -0.11 [-0.18, -0.03] | -0.09, -0.14, +0.04, -0.23 | RUIDO (sign fails) |
| BTC over the next 24 h and the Nasdaq | 537 | -0.06 [-0.15, +0.02] | -0.16, -0.06, +0.04, -0.05 | RUIDO |
| BTC over the 7 days after the dollar is published | 111 | -0.03 [-0.21, +0.17] | -0.23, +0.16, +0.28, -0.14 | RUIDO |
| BTC over the next 24 h with both falling, minus the rest | 116 vs 413 | +44 bp [-17, +111] | 106, -14, 11, 95 | RUIDO |

| Same day | Dollar falls | Dollar rises |
|---|---|---|
| Nasdaq falls | -82 bp [-143, -26], BTC down 65 % (n 92) | -149 bp [-196, -103], BTC down 76 % (n 149) |
| Nasdaq rises | +117 bp [81, 157], BTC down 31 % (n 170) | +39 bp [-4, +81], BTC down 45 % (n 127) |

The third row of the first table passes because of the Nasdaq, not because of both together. Dollar falling minus dollar rising, EXPLORATORY: +66 bp [-3, +135] on the 241 days with the Nasdaq down, +78 bp [22, 142] on the 297 with the Nasdaq up. So nothing supports «BTC falls because the dollar falls», and the opposite is only suggested. Lags: the Nasdaq close is used from 00:00 UTC of the next day; the broad dollar is published weekly, so the value of a day is taken as known on Tuesday 00:00 UTC of the following week, 4 to 8 days late. If the dollar were known only on Wednesday, the two next-day rows stay RUIDO (+0.04 [-0.13, +0.22] and +20 bp [-44, +89]). Values are as read on 2026-12-22 and may include later revisions. Descriptive, same day: S&P +0.46, VIX -0.43, stablecoin supply +0.29, 2-year yield +0.09, 10-year real yield +0.01. ETH/BTC against BTC has no stable sign (-0.18 in 2023, +0.42 in 2025).

Rolling correlation with BTC, same day, 60 market days (`r_rodante.tsv`, descriptive; the windows overlap: only 9 of them are independent, 42 for ETH/BTC):

| Series | Days | Windows | Minimum | Median | Maximum | Windows with the opposite sign |
|---|---|---|---|---|---|---|
| Nasdaq | 544 | 485 | 0.25 | 0.52 | 0.71 | 0 % |
| S&P 500 | 544 | 485 | 0.23 | 0.49 | 0.70 | 0 % |
| VIX | 560 | 501 | -0.67 | -0.42 | -0.18 | 0 % |
| Broad dollar | 541 | 482 | -0.52 | -0.22 | +0.08 | 6 % |
| ETH/BTC, every day since 2020 | 2540 | 2481 | -0.52 | 0.14 | 0.75 | 34 % |

## 5. T54, seasonality
Effect = share of the squared error removed by last year's profile, tested on the following year. Control = a constant. Effective n = months: 36 in fit (24 for B2 in SOL, 12 for ETH open interest) and 18 in selection.

| Cell | Days fit / sel / tail | Fit [CI] | Selection | Spent tail | Class |
|---|---|---|---|---|---|
| BTC volume by hour | 1095 / 547 / 533 | 0.113 [0.100, 0.125] | 0.152 | 0.130 | DESCRIPTOR |
| BTC volume by day | 1095 / 547 / 533 | 0.092 [0.069, 0.114] | 0.168 | 0.182 | DESCRIPTOR |
| BTC volatility by hour | 1095 / 547 / 533 | 0.064 [0.048, 0.080] | 0.126 | 0.104 | DESCRIPTOR |
| BTC volatility by day | 1095 / 547 / 533 | 0.076 [0.053, 0.101] | 0.168 | 0.176 | DESCRIPTOR |
| ETH volume and volatility, by hour and day | 1095 / 547 / 533 | 0.048 to 0.110 | 0.088 to 0.117 | 0.109 to 0.141 | DESCRIPTOR (4 of 4) |
| SOL volume by hour and day, volatility by hour | 1090 / 547 / 533 | 0.024 to 0.056 | 0.074 to 0.114 | 0.104 to 0.133 | DESCRIPTOR (3 of 3) |
| SOL volatility by day | 1090 / 547 / - | 0.016 [0.004, 0.029] | 0.070 | not read | RUIDO (Holm 0.058) |
| Open interest change by hour, ETH | 365 / 547 / 533 | 0.020 [0.011, 0.029] | 0.016 | 0.013 | DESCRIPTOR |
| Open interest change by hour, BTC | 1095 / 547 / 533 | 0.027 [0.021, 0.033] | 0.023 | -0.019 | DESCRIPTOR, does not hold in the tail |
| Net flow by hour or day, 3 assets | 1090-1095 / 547 | -0.014 to -0.001 | -0.001 to 0.000 | not read | RUIDO (6 of 6) |
| New York clock instead of UTC (6 cells) | 518-781 / 391 | -0.004 to 0.000 | -0.016 to 0.000 | not read | RUIDO |

BTC, against the mean of the previous 30 days: 14 UTC volume x1.35 and volatility x1.15; 05 UTC x0.55 and x0.69; Saturday volume x0.49, Sunday x0.56. The order of the hours repeats from year to year (rank correlation 0.75-0.98); the typical change in one hour is 4-18 %. The shape is the same in calm, middle and agitated markets.

By session, BTC, 2020 to mid-2025, mean over the previous 30 days for volume and volatility (`b_sesiones.tsv`, descriptive; ETH and SOL are in the file):

| Session (UTC) | Hours, weekdays / weekend | Effective n | Volume, weekdays / weekend | Volatility, weekdays / weekend | Open interest per hour, weekdays |
|---|---|---|---|---|---|
| Asia 00-08 | 11325 / 4544 | 882 / 261 | x0.71 / x0.45 | x0.84 / x0.62 | +0.10 % |
| Europe 07-16 | 12742 / 5112 | 1344 / 282 | x1.08 / x0.56 | x1.00 / x0.65 | +0.16 % |
| United States 14-20 | 8493 / 3406 | 668 / 414 | x1.26 / x0.61 | x1.16 / x0.73 | -0.11 % |
| Night 20-24 | 5662 / 2271 | 772 / 489 | x0.71 / x0.54 | x0.94 / x0.77 | -0.25 % |

Effective n is that of volume; open interest has 5,017 to 11,309 hours per row. Net aggressive flow is slightly negative on average in every session (BTC -0.1 to -0.7 % of volume, ETH -0.4 to -1.1 %, SOL about -2 %), so it tells no session apart. The open interest pattern of BTC did not hold in the tail. Direction by hour or day was not repeated: 0 of 279 in `investigacion/2026-12/NEGATIVOS.md`.

## 6. Calendar check
CPI 6 of 83 look wrong, NFP 4 of 83, PPI 8 of 82, JOLTS 18 of 83, Fed 1 of 55. If the dates were arbitrary, 29-36 % would. "Looks wrong" = volume and volatility of minutes 0-4 both below the median of their controls. All those of CPI, NFP, PPI and the Fed are from 2020-2022; since 2024 only 4 JOLTS. The dates moved by the 2025 closure react as they should (CPI of 2025-10-24: volume x15.7).

`macro_event` as exported from production has 4 wrong rows: a written vote of 2025-08-22 stored as a Fed decision, a meeting of 2027-12-08 that the official page no longer lists, and two NFP rows (2025-03-20 and 2026-04-28) that are not in the official list. The Fed parser (`app/external_macro.py:217`) also skips meetings whose month reads "Apr/May" or "Jan/Feb"; no future meeting is affected today.

## 7. Replication and robustness
Registered before calculating (`preregistro/R-robustez.md`). It is EXPLORATORY: it could lower a figure or warn, never raise a class.
- **Replication** (`scripts/verifica.py`, imports nothing from the study): candles built from the public trades instead of the published candles, Fed dates typed by hand. 39 of 39 headline figures coincide (`v_replica.tsv`). Where the trades lack the day of an event, the comparison is made against the range that event could give.
- **False breaks with a level at the same distance in sigmas** instead of any earlier level: BTC +1.6 points [-11, +15] (n 65), ETH -6.5 [-20, +8] (56), SOL -4.7 [-18, +9] (59). Still RUIDO. Breaks remain more frequent at events: +22, +18 and +20 points, all CIs above 0.
- **Volume bursts paired within the same 4 h of the day**: z -0.110 [-0.130, -0.091] in fit (n 2403) and -0.147 [-0.183, -0.109] in selection (986). The descriptor holds.
- **Each control date counted once** (one date can serve several events): stop around CPI +8.5 points in BTC [3.8, 13.6], +8.8 in ETH [4.4, 13.7], +10.5 in SOL [5.0, 16.2]. Same reading.
- **Dollar**: see section 4. This is the only point where the wording of the first session had to come down.

## 8. Defects of the shared tape
Candles of `/datos/derivados/v2`, Binance perpetual, compared day by day with the candles the exchange publishes (`v_dias.tsv`, 2,508 days in BTC and ETH, 2,246 in SOL):
- Counted more than once: BTC 2022-09-12 and 13 (x2); ETH and SOL 2022-09-11 (x2), 12 and 13 (x4); SOL 2025-07-16 (x1.72). In ETH the raw file repeats the same trade numbers. 2022-09-13 was a CPI day.
- Empty but marked as covered: BTC 15 days of 2020 and 8 of 2022 (08-28, 29, 30, 09-01, 09-10, 10-29, 11-07, 11-14); ETH and SOL the same days of 2022 except 09-10.
- Incomplete: BTC 2020-04-13, 05-08 and 11-08 (9 to 29 % of the volume); ETH and SOL 2022-09-06 (96 %).
- Spot matches on every day compared.

Here volume comes from the published candles, and the 1-second bars are used only for prices and for the sign of 30 s of flow. Any study that adds up volume, flow or CVD of the perpetual from that tape should leave those days out.

## 9. Not measured, why, and from when
| What | Why | From |
|---|---|---|
| Real liquidations at events | aggregated only since 2026-08-18 (11 events), own capture since 2026-11-09 (4) | n 30: end of July 2027 (aggregated), mid-October 2027 (own) |
| Q3, liquidations in calm vs agitated markets | about 4 calm falling events a year | n 30 about 2028, counting the old sample |
| Surprise (published figure against forecast) | no forecast is stored | when a source is chosen and captured |
| Quarterly expiry | 4 a year; 16 in fit | n 30 in total in mid-2027, no separate selection |
| Size of the options that expire | hourly photo exists (`app/opciones_oi.py`), not used here | 30 monthly expiries: 2.5 years of photos |
| Dollar and Nasdaq within the day | only daily values are stored | when an intraday source is captured |
| First published value of external series | each refresh overwrites it (`app/external_macro.py:735`) | the day the capture in DISENO.md starts |
| Lead between exchanges | their clocks are not comparable at seconds | not planned |

## 10. Deviations and limits
- Until this delivery the secondary intervals used 2,000 or 4,000 replicas; all of them have 10,000 now. No class changed; the bounds moved in the third digit.
- The shuffled control at 1 s, promised in the pre-registration of C, was missing. It is in and gives 0.
- Purge between samples fell short in two places. C1 looks 7 days ahead with a purge of 1 day, so one week of fit reaches one day into selection; with 7 days BTC-ETH stays at -0.033 [-0.052, -0.015]. The T56 bank questions had no purge; with one day they lose 0 to 6 cases per sample, and no estimate moves enough to change a class (`q56_purga.tsv`).
- The spent tail was seen beyond its single reading in three places: first versions of `c2_regimen` and `q56_3_curva` included it before I restricted them; `c1_correlacion` and `c4_ethbtc` have yearly rows for 2025 and 2026; T34b is one sample that overlaps it. None of these changed a threshold.
- Implementation variants found wrong and replaced are listed in `HIPOTESIS.tsv` (9). One of them, the random control of T56-Q3, looked ahead.
- The 1-second bars come from Binance trades in `/datos/historia`, a folder that is not in the DATA list of the brief. I read it because decision 5 asks for seconds. 12 months fixed beforehand; gaps over 60 s count as missing.
- The controls do not know about weekly jobless claims, PCE, GDP, retail sales, Fed minutes or speeches. That shrinks the event effects.
- Costs: 11 bp round trip + 1 spread + 0.5 slippage (assumed, as in T46) + real Binance funding; stress +2 bp in `a3_direccion.tsv` and `c3_cobrar.tsv`.
- PPI of 2025-01-14 has no valid controls. 2022-09-01 is missing in the seconds of the three futures, 2022-09-10 in BTC.
- R1: `tests/test_corte.py` cuts the data at 20 random T per detector and compares every alert; a detector that looks 15 min ahead is caught in 20 of 20 cuts.

## 11. Confirmation
31 cells are frozen in `preregistro/CONGELADO.tsv`, with one reading date each, set before any future data exists. `scripts/confirma.py` shows nothing before that date. First readings 2028-01-01; those that need more data to have 80 % power wait until 2028-2032 (for example, the dollar 2031). None of the 31 says where the price will go.

## Operator's notes after the audit (2026-12-22)
- **The stop figure needs its distance.** 11.7 % against 3.2 % (394 positions, 61 CPIs) is for a stop at one typical daily move (median 3.1 %). At half that distance 28.4 % against 12.4 %; at double 3.3 % against 0.7 %.
- **The averages hide the period.** 2020-21 / 2022-23 / 2024 to mid-2025, first 5 minutes of BTC: CPI x1.2 / x7.3 / x5.1, payrolls x1.8 / x3.3 / x4.0, Fed x3.0 / x5.0 / x3.3. Stop at CPI: 4.3 % against 3.7, 20.7 against 3.1, 9.6 against 2.8.
- **«No direction» means none larger than what the test can see:** a planted BTC edge comes out from about 45 bp gross at 1 h (Fed 95), 95-140 at 4 h and 185-275 at 24 h.
- **SOL 2025-07-16 is not trades counted twice.** No trade number is repeated: the source has sizes about 100 times too large from 17:00 to 17:05Z. Section 8 says otherwise, and so does the repair proposed in DISENO.md.
- **HIPOTESIS.tsv leaves out 10 secondary tables with intervals (212 rows)**, `q54_2_aguantar` among them. None is directional.
- **T34b was recomputed apart by the operator** from the published candles and the same external file: 538 days, correlations +0.496 and -0.205, and the four cells of the table equal (-82, -149, +117, +39 bp).
