# REP-1: who pushes the price, again, on the repaired tape

1. **Two classes change, both down.** E1 (futures share of the explained move) in ETH at 4 h and at 1 day goes from DESCRIPTOR to **SIN CALIBRAR**: 2023 no longer gives a figure there. Both cells leave the 2027 freeze. No other verdict of the study moves, and there are still 0 CANDIDATA. (A robustness check, R4 in BTC 5m, now passes; by its own rules it creates no class.)
2. **The answer stands: futures explain more than spot in all three coins.** Futures' share of the part both explain: BTC 61-68 % (was 60-68), ETH 64-73 % (was 64-75), SOL 56-74 % (same).
3. **What moves is 2023, and mostly ETH.** ETH 1 h: 71.5 → 66.3 % (n 8,756 → 4,647). BTC rises 0.9 to 2.8 points; SOL moves less than 1. From 2024 on, no share moves more than 0.5 points.
4. **ETH in 2023 depends on how the 90 % rule is read.** Applied to each candle, as the study does and as I preregistered, ETH 1 m to 1 h stays DESCRIPTOR. Applied to whole months, seven ETH months drop out, 23 weeks remain (minimum 30) and all six ETH cells become SIN CALIBRAR. The operator has to choose (section "Two readings").
5. **The premise needs a correction.** What touched this study is not spot volume counted several times. It is Bybit spot trades that were MISSING, in minutes given as whole: 31,678 minutes in BTC and 94,373 in ETH, 2023-02 to 2023-10. From 2023 on not one flow value in the fit changed; minutes were only removed.
6. **"The long leans on spot" is still almost never proven:** 11 of 2,755 four-hour rises (was 13 of 2,989); shuffled flow would give about 140. The study said 170, which was one lucky draw.
7. **Per dollar, spot moves BTC 2.7 times as much as futures in 2023** (was 3.1), 1.4 in the selection. Still DESCRIPTOR.
8. **The live indicator is unchanged:** it names a leader in 11-17 % of hours (6-9 % shuffled), and "futures 70 %" is still an ordinary hour.
9. **The open-interest label did look five minutes ahead.** Reading the row that closes changes two questions, T50-Q3 (+3.3 → +5.0 and +5.0 → +2.4 points) and T55-Q1 (+3.4 → +0.7). Both were RUIDO and stay RUIDO. The whole change is the label, not the tape.
10. **The funding fix moves no published figure:** one single payment falls in a minute without data (SOL, 2026-06-06 00:00Z).
11. Proof: the old tape returns 324 of 324 published rows; a separate recount matches in 12 of 12 figures; two full runs from the tape give the same bytes in 102 of 102 files; look-ahead tests pass, and the one on open interest fails, as it should, with the old label.

## Two readings of "less than 90 % of its minutes is left out"

`nuevo` (decides) applies it to the period being measured, which the study already did more strictly: a candle needs 95 % of its minutes with all six markets, an indicator hour 54 of 60. `mes90` (shown beside, preregistered as not deciding)
also drops every coin-month below 90 %: BTC 2023-05, 06, 07 and ETH 2023-03 to 09 (`tablas/MESES.tsv`; the worst, ETH 2023-06, keeps 50 %).

| Cell | Before | `nuevo` | `mes90` |
|---|---|---|---|
| E1 ETH 1m, 5m, 15m, 1h | DESCRIPTOR | DESCRIPTOR | **SIN CALIBRAR** (23 weeks) |
| E1 ETH 4h, 1d | DESCRIPTOR | **SIN CALIBRAR** | **SIN CALIBRAR** (23 weeks) |
| E3 ETH weekend and large candle, 5m and 1h | RUIDO | RUIDO | SIN CALIBRAR |
| Every BTC and SOL cell, E4, E5, T50-Q | - | no change | same as `nuevo` |

**Why it matters.** A half-empty month does not lose minutes at random. In ETH 2023-06 the minutes that remain are the quiet ones (54 k USD on average against 91 k; tape audit, F3), so what is left is a biased sample. In `mes90` the ETH fit shares are lower still (1 h: 63.8 %), but
they stay above 50 with room to spare. My recommendation: for ETH, quote only 2024 onwards (79 and 72 weeks, untouched by the repair) and treat 2023 as illustrative.

**The two cells without a figure.** The study standardises flows within each month. In ETH one candle survives in 2023-05 (4 h) and one in 2023-07 (1 day); one value has no standard deviation, and the gap empties the whole cell. The
program then prints RUIDO, because an empty p is not below 0.05; by the written rule ("sin ajuste/selección") it is SIN CALIBRAR, and `ENMIENDA-1.md` says so (written after seeing fit and selection, before the used
sample). The audit announced RUIDO for ETH 4 h: that was this artefact. Dropping that one candle gives +14.7 [10.3; 19.5] (n 1,042, 40 weeks), but that rule was thought of after the cell fell, so it is exploratory and **not adopted**. ETH 1 day has
only 28-29 weeks either way.

## What changed in the data

| Coin | Fit 2023: minutes lost, with all six markets | Selection | Used sample |
|---|---|---|---|
| BTC | 31,625 of 525,600 (6.0 %) | 1 | 27 |
| ETH | 94,373 (18.0 %) | 0 | 51 |
| SOL | 3 | 0 | 652 |

- Everything in the fit is Bybit spot, plus 3 to 8 OKX minutes per series. Candles, spot close and account ratios are identical minute by minute. The double counting the audit found is Binance perpetual in 2022, before this
  study's cross-market sample starts (`tablas/SERIES_CAMBIADAS.tsv`).
- Values that changed rather than vanished: 5 minutes of Binance spot BTC (2026-02-11) and 8 of the SOL perpetual (2025-07-16, sizes ×100), all in the used sample.
- So the 2023 differences come only from WHICH minutes remain. Bad data removed and a different mix of minutes cannot be told apart with this data.
- Left out, fit 2023, before → now: BTC 1 h candles 4 → 2,658 of 8,760; ETH 1 h 4 → 4,113; BTC 4 h 2 → 769 of 2,190; ETH 4 h 2 → 1,147; BTC days 1 → 144; ETH days 1 → 201; E5 hours BTC 3 → 3,265, ETH 3 → 4,751. Every figure and sample: `tablas/FUERA.tsv`.

## E1 · Futures share minus 50 points

Percentage points over an even split [95 % CI]. Net does not apply: it explains the same candle, it predicts nothing. n in effective weeks: fit 53 (BTC 4 h 51, BTC 1 day 43, ETH 4 h 41, ETH 1 day 29), selection 79, used 72.

| Cell | Fit n, before → now | Fit before | Fit now | Selection (same) | Used now | Class now |
|---|---|---|---|---|---|---|
| BTC 1m | 525,452 → 493,827 | +9.8 [7.8; 11.6] | +10.7 [9.2; 12.3] | +13.4 [12.3; 14.4] | +12.1 [10.5; 13.7] | DESCRIPTOR |
| BTC 5m | 105,089 → 87,825 | +12.2 [10.1; 14.1] | +14.1 [12.5; 15.9] | +14.9 [13.9; 15.9] | +16.4 [14.7; 18.0] | DESCRIPTOR |
| BTC 15m | 35,029 → 25,183 | +12.5 [10.4; 14.4] | +14.2 [12.6; 16.0] | +14.8 [13.7; 15.8] | +17.3 [15.8; 18.9] | DESCRIPTOR |
| BTC 1h | 8,756 → 6,102 | +12.6 [11.2; 14.2] | +15.1 [12.9; 17.5] | +13.3 [12.0; 14.6] | +16.9 [15.1; 18.9] | DESCRIPTOR |
| BTC 4h | 2,188 → 1,421 | +13.6 [11.1; 16.2] | +16.4 [12.9; 19.9] | +12.1 [10.1; 14.2] | +17.6 [14.4; 20.9] | DESCRIPTOR |
| BTC 1d | 364 → 221 | +16.3 [11.4; 21.6] | +17.2 [9.5; 24.8] | +15.3 [11.1; 19.5] | +17.7 [12.5; 23.1] | DESCRIPTOR |
| ETH 1m | 525,452 → 431,079 | +20.8 [18.8; 22.6] | +19.4 [17.6; 21.1] | +15.9 [14.6; 17.2] | +17.8 [16.1; 19.6] | DESCRIPTOR |
| ETH 5m | 105,089 → 73,145 | +23.5 [20.8; 26.0] | +23.4 [21.3; 25.8] | +15.5 [14.4; 16.6] | +19.3 [17.3; 21.6] | DESCRIPTOR |
| ETH 15m | 35,029 → 20,691 | +23.0 [19.8; 26.2] | +20.5 [18.0; 23.8] | +14.2 [12.8; 15.6] | +20.8 [18.3; 23.4] | DESCRIPTOR |
| ETH 1h | 8,756 → 4,647 | +21.4 [17.7; 25.3] | +16.3 [13.4; 20.0] | +13.5 [11.7; 15.3] | +22.0 [19.3; 24.7] | DESCRIPTOR |
| **ETH 4h** | 2,188 → 1,043 | +20.8 [17.1; 24.5] | **no figure** | +15.7 [13.3; 18.1] | not re-read (was +25.2) | **DESCRIPTOR → SIN CALIBRAR** |
| **ETH 1d** | 364 → 164 | +23.4 [18.4; 28.8] | **no figure** | +17.5 [13.2; 21.9] | not re-read (was +21.1) | **DESCRIPTOR → SIN CALIBRAR** |
| SOL 1m | 525,452 → 525,449 | +24.3 [22.4; 26.4] | +24.4 [22.5; 26.5] | +17.5 [16.8; 18.2] | +19.2 [17.7; 20.9] | DESCRIPTOR |
| SOL 5m | 105,089 → 105,087 | +23.6 [21.3; 26.3] | +24.4 [22.3; 26.7] | +16.6 [15.6; 17.5] | +19.6 [18.0; 21.3] | DESCRIPTOR |
| SOL 15m | 35,029 → 35,027 | +22.7 [19.5; 26.4] | +23.5 [20.8; 26.9] | +13.8 [12.2; 15.2] | +16.8 [15.0; 18.8] | DESCRIPTOR |
| SOL 1h | 8,756 → 8,756 | +22.0 [18.5; 25.7] | +22.0 [18.7; 25.7] | +10.2 [8.1; 12.2] | +14.9 [12.3; 17.5] | DESCRIPTOR |
| SOL 4h | 2,188 → 2,188 | +21.7 [15.9; 29.1] | +21.8 [16.0; 29.2] | +7.0 [3.1; 11.1] | +15.4 [11.8; 18.9] | DESCRIPTOR |
| SOL 1d | 364 → 364 | +23.5 [14.4; 33.5] | +23.5 [14.3; 33.5] | +6.4 [-2.7; 15.8] | never frozen | RUIDO |

- **Of the whole move** (all frames and samples), before → now: futures 28-62 → 28-55 %, spot 13-31 → 13-28 %, neither 12-60 → 18-59 %. By cell, with the used sample: `tablas/QUIEN_EMPUJA.tsv`.
- **The share still depends on the order of entry:** futures first 88.5-99.5 % (was 88.5-99.9), futures last 23-50 % (was 23-51). The even split between both orders is a convention, not a measurement.
- 36 sensitivity rows (price of futures or of spot instead of the midpoint) move with their cell: `HIPOTESIS.tsv`, family `E1-sens`.

## E3 · When does the share change? (points of futures share)

| Hypothesis (6 cells each: 3 coins, 5m and 1h) | Fit before | Fit now | Selection (same) | Class |
|---|---|---|---|---|
| Busy minus calm | -10.1 to +5.3 | -6.4 to +4.2, 11-27 weeks | -3.8 to +4.0 | SIN CALIBRAR, same |
| Weekend minus US hours | -0.8 to +7.4 | -1.0 to +6.8 | -3.7 to +5.3 | RUIDO, same |
| Large candle minus the rest | -10.1 to -15.3 | -8.0 to -14.0 | -7.9 to -14.5 | RUIDO, same |

- The largest single change is ETH 1 h busy vs calm, -10.1 [-17.3; -1.7] → -6.1 [-14.4; 2.1], as the audit announced. BTC 1 h weekend grows to +6.8 [2.8; 10.8] in the fit and is -0.1 in the selection: nothing there.
- **R4** (what is left of "large candle" after removing what keeping only large candles does by itself) now passes in BTC 5m: +1.6 → **+3.9 [2.0; 5.7]** in the fit and +5.6 → +5.7 [4.1; 7.2] in the selection. The program prints DESCRIPTOR. R4 is a robustness
  check and its preregistration says it creates no class; its sign is also the opposite of E3's. So "spot weighs more in large candles" stays knocked down. If anybody wants "futures weigh more in large BTC candles", it is a new hypothesis for new data.

## E4 and E5

| Hypothesis | Fit n, before → now | Fit before | Fit now | Selection (same) | Used, before → now | Class |
|---|---|---|---|---|---|---|
| E4 ln(spot impact / futures impact) per USD, BTC 5m | 105,089 → 87,825 | +1.12 [0.73; 1.40] (3.1×) | +1.00 [0.53; 1.30] (2.7×) | +0.35 [0.04; 0.60] (1.4×) | +0.85 → +0.85 [0.61; 1.09] | DESCRIPTOR |
| E4 ETH | 105,089 → 73,145 | +0.15 [-0.32; 0.58] | -0.17 [-0.59; 0.18] | +0.78 [0.49; 1.02] | - | RUIDO |
| E4 SOL | 105,089 → 105,087 | -2.52 [-4.65; -0.55] | -3.17 [-4.76; -0.66] | +0.46 [0.28; 0.63] | - | RUIDO: opposite signs |
| E5 hours with a named leader minus shuffled, BTC | 8,756 → 5,494 | +4.3 [3.3; 5.3] pts | +4.4 [3.2; 5.7] | +4.3 [3.1; 5.4] | +3.7 → +3.7 [2.9; 4.6] | DESCRIPTOR |
| E5 ETH | 8,756 → 4,008 | +4.6 [3.5; 5.7] | +5.1 [3.2; 7.0] | +6.9 [5.9; 7.9] | +5.4 → +5.5 [4.6; 6.5] | DESCRIPTOR |
| E5 SOL | 8,756 → 8,756 | +8.4 [7.0; 9.8] | +8.1 [6.7; 9.5] | +7.8 [6.7; 8.7] | +7.2 → +7.7 [6.6; 8.7] | DESCRIPTOR |

- **SOL's per-dollar figure should not be quoted.** Two five-minute candles left the fit and it went from -2.52 to -3.17; removing one other candle (2023-01-02 07:10Z, +18 %) would take it to -2.24. In BTC no single candle moves it more than 0.03 (`tablas/VELAS_SUELTAS.tsv`).
- What the indicator calls normal (median futures in a moving hour): BTC 68-72 % (was 69-72), ETH 73-78 (was 73-77), SOL 73-80 (same). It says "no push" in 46-57 % of hours and "cannot tell" in 29-37 %.

## T50 · The five bank questions

| Question | Fit n (eff.), before → now | Fit before | Fit now | Selection, before → now | Net | Class |
|---|---|---|---|---|---|---|
| **Q1** rises that lean on spot minus shuffled | 720 → 490 (339) | -5.3 [-7.0; -3.7] pts | -4.5 [-6.5; -3.0] | n 1,232 (728): -7.0 → -4.8 [-5.9; -3.7] | - | DESCRIPTOR (negative) |
| **Q2** second burst's impact minus the first's | 268 → 185 (152) | -9 % [-24; 7] | -14 % [-29; 4] | n 463 (374): -9 % [-22; 4], same | - | RUIDO |
| **Q3** rises with OI falling, Sunday minus US, net of quiet hours | 2,353 → 2,352 (1,446) | +3.3 [-3.1; 9.8] pts | +5.0 [-1.3; 11.4] | n 1,868 → 1,871 (1,054): +5.0 → +2.4 [-3.2; 7.6] | - | RUIDO |
| **Q4** long: exit when spot hands over to futures, minus exit at the same age | 52 → 40 (18) | -31 [-70; 116] bp | -18 [-69; 165] | n 61 (31): -40 [-185; 53], same | -23 / -68 bp vs holding (fit was -18) | SIN CALIBRAR |
| **Q5** short against crowded longs, 1 day | 238 (210), same | +36 [-32; 111] bp | same | n 321 (230): +12 [-51; 44], same | +5 / -16 bp | RUIDO |
| **Q5** same, 3 days | 236 (98), same | +115 [2; 230] bp | same | n 321 (96): +65 [-145; 193], same | +60 / -2 bp | RUIDO |

- **Q1, the used sample:** -3.2 → -4.4 [-5.9; -2.8], n 1,037 → 1,033. The selection changes although its data did not: the study draws one shuffle across coins and samples in a row, so a shorter fit hands other random numbers to what follows. The exact value of
  the shuffle, with no luck, is 5.08 % (all 256 splits), and with it the selection effect is -5.0 before and now (`tablas/Q1_EXACTO.tsv`, exploratory).
- **What would knock the phrase down:** futures clearly ahead, 45 % of rises (was 46). What would support it: spot above about two thirds of the explained part; its median is 35-38 %.
- **Q3 raw:** OI fell in 52 % and 47 % of Sunday rises (n 783, 603) and in 55 % and 53 % of those in US hours (n 1,569, 1,268).
- **Q4:** 101 cases in two and a half years (was 113), about 49 that do not overlap.
- Two T55 questions read this data too. **T55-Q1** (loaded book, busy tercile): fit +3.4 [0.3; 5.3] → +0.7 [-4.6; 3.9] (n 153), selection -2.5 → -3.3 [-6.6; -0.1] (n 677 → 678, Holm 0.13): RUIDO, same. **T55-Q4** (ask refills after a buy burst): fit +0.9 → +3.3 [-17.1; 22.8] bp (n 229 → 164), selection
  +5.6 [-3.2; 14.1] (n 535), same: RUIDO, same.

## The two rule changes, measured apart

- **Open interest from the row that closes** (`tfluc/scripts/eq.py:144`, `f.py:132`). With the new tape and the OLD label, Q3 and T55-Q1 give the published figures again (one descriptive cell differs by 0.003). With the closing row they give the ones above: the whole
  change is the label. The sign of the OI change differs in 9-10 % of 1 h windows and about 4 % of 4 h ones (`tablas/OI_ETIQUETA.tsv`, `OI_SIGNO.tsv`).
- **Funding in minutes without data:** read from its row. One payment in the whole series is affected and nothing measured in that sample reads funding. No figure moves.
- Not changed, but the operator should know: the study's loader (`tfluc/scripts/base.py:96`, `cobertura = 1`) also discards the open interest of minutes without data. That loses 19 readings in BTC, 9 in ETH and 140 in SOL; ETH loses 36 more that the repaired tape no longer carries. I kept it, because no other rule could be touched.

## What was not repeated, and why

| What | Why |
|---|---|
| E2, R3 (second by second, BTC) | built from raw monthly trade files, not from the tape |
| E6, F3, R5, T55-Q3, T55-Q5 | our own capture, not repaired |
| F1, F2, R1, T55-Q2 | published candles and depth; BTC funding is identical |
| G1, T58-Q, R2 (liquidation zones) | out of the order. They read OI: the zone differs in 20 of 29,164 BTC fit hours, 0 selection hours, and 147 (ETH) and 72 (SOL) of about 12,000 used hours (`tablas/ZONAS.tsv`) |

Every figure of the study, repeated or not, old → new with n and class: `tablas/ANTES_AHORA.tsv` (434 rows). The sealed expectations of the first study were not touched.

## The freeze for 2027

`tfluc/preregistro/CONGELADO.tsv` loses two lines, C11 (E1 ETH 4 h) and C12 (E1 ETH 1 day), and gains none: 34 cells remain for future readings (30 on 2027-09-24, 4 on 2028-12-24) and 6 used-sample cells. No threshold changed. New hash
`e0ba34d4e6a1a50235e80e060e72aeddfdfd177ca34a4020bd8781482c020de9`, noted in `tfluc/PREREGISTROS.tsv` and `tfluc/HASHES.tsv`. The base is blank from 2026-11-13T00:00Z on: nothing later was opened.

To settle before 2027-09-24 (none is mine to change):
1. `tfluc/tests/test_libro_y_confirma.py`, lines 79 and 82, still expects 36 frozen cells and as many DESCRIPTOR in the study's table: it is red now. It needs 34, and to discount C11 and C12.
2. The confirmation wrapper on its own branch pins the old hash and lists 36 cells (`tconf/estudio/tfluc.json`).
3. Its rehearsal expects the published digits. From my tables (I did not run it) C24 will not match (-6.98 against -4.79, the random draw) and C1, C2, C20 and C21 move in the last digits.
4. `base.py:96` drops OI in minutes without data, and one month with a single valid candle empties an E1 cell. Either can blank a future reading; decide the rule now, before there is data.

## What could not be measured, and from when

| What | Why | From when |
|---|---|---|
| E1 ETH 4 h and 1 day in 2023 | 18 % of the year's minutes are missing (half of 2023-06), and one gap is enough to lose a long candle | only if those trades are recovered. Otherwise, new data: the 2027-09-24 reading, if the operator freezes a rule for them before |
| ETH 2023 under the monthly reading | 23 weeks, 30 needed | same |
| Exit when spot hands over (Q4) | about 49 separate cases in 2.5 years | years, not months |
| Busy vs calm in the fit | 11-27 busy weeks in 2023 | never for 2023; older cross-market data does not exist |

## What to distrust

- **I knew the answer.** The first study and the audit's ETH figures were in front of me; the preregistration lists them. The guard is that programs and rules are the study's own, unedited.
- **The fit is now a thinner year.** 2023 keeps 94 % of BTC minutes and 82 % of ETH's, but only 70 % and 53 % of the 1 h candles, and 61 % and 45 % of the days.
- **The used sample decides nothing.** It was re-read once per arm, after the new freeze, only for cells still in it.
- **Tried:** 56 of the study's contrasts (E1 18, E3 18, E4 3, E5 3, T50-Q 6, R4 6, T55-Q 2) plus its 36 sensitivity and 6 descriptive cells; the same 98 again in `mes90`; 4 with the old OI label; 3 exploratory. No new hypothesis. All in `HIPOTESIS.tsv`, with their arm.
