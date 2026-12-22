# T50, T55, T58: who pushes the price, the book, and estimated liquidation zones

1. **Nothing here is a trade.** 80 preregistered tests (197 things tried in all, `HIPOTESIS.tsv`): 0 CANDIDATA. What survives describes who pushed and how much price moves, never where to.
2. **Futures explain more than spot**: 60-68 % in BTC, 64-75 % in ETH, 56-74 % in SOL **of the part that both flows explain**, on every frame from 1 minute to 1 day, in all three samples. Of the whole move: futures 28-62 %, spot 13-31 %, neither 12-60 %. The share depends on the order of entry (futures first 88-99.9 %, last 23-51 %).
3. **"The long leans on spot" is almost never proven**: 13 of 2,989 four-hour rises pass the test (12 of 2,985 without the broken SOL tape of 2025-07-16 17:00-17:05Z, sizes x100); shuffled flow would have passed about 170. Below ~65 % of the explained part it is not proven, and not refuted either: futures clearly lead in 46 % of the rises and 54 % are undecided.
4. **The live indicator works but is mostly silent**: it names a leader in 10-17 % of hours (6-8 % with shuffled flow). "Futures 70 %" is the normal hour, so the normal range must be shown next to it.
5. **A loaded book announces size, not direction** (BTC): the next hour moves 10-15 % more than usual, still true at equal recent volatility. Trading the loaded side loses 6-12 bp net.
6. **Estimated liquidation zones catch no more real liquidations than chance** in BTC, ETH or SOL. No rule beats both controls. Recommendation: do not build them.
7. **The two production routes do not estimate anything**: they add up liquidations already executed. The owner's idea (zones ahead of price, from OI) is not built anywhere.
8. **Cancellations cannot be seen with snapshots, but the data already reaches us**: the book service applies every change and then drops it. Two sums per level and minute (~21 MB/day) would record them. Start now.
9. **Large levels vanish**: 86 % go within an hour untouched (71 % of ordinary levels), median life 1-2 minutes, and over half show up again a few levels away. Ten days only: SIN CALIBRAR.
10. **Our own checks knocked down two positives**: "moves more after touching a zone" (any price unvisited for days does) and "spot weighs more in large candles" (the cut makes it).
11. **A swept zone is revisited slightly less** (-2 to -4 points) and holds about a fifth of the first sweep's dollars. Weaker in the used sample (not significant there).
12. **Second-by-second: spot leads futures flow by a hair** in 2023-2025 and the lead fades: in 2025-09..2026-09 it is no longer distinguishable once each flow's persistence is removed.
13. Exiting when the leader changes, exiting when the book flips, fading crowded longs, placing the target at a zone: none is distinguishable from its control.

## Method in ten lines

Minute grid in UTC; an alert at `e` uses minutes `< e` and trades at the open of `e`. Fit up to 2023-12 (cross-market from 2023-01), selection 2024-01..2025-06; 2025-07..2026-12 is **«tramo ya usado»**: opened
once, after freezing (`preregistro/CONGELADO.tsv`), only for frozen cells, and it decides nothing. Zones (G) were measured on all their samples at once, as their preregistration said. Block bootstrap of 10,000, seed
32052, 95 % CI; blocks are weeks in E, months elsewhere, days for liquidations, 6 hours for the 10-day book. Holm at 5 % per family and sample. Every family has a control: flow shuffled between markets, same
hour/quarter base rate, mirrored and transplanted zones, ordinary levels, exit at the same age. Costs 12.5 bp round trip plus funding. DESCRIPTOR = passes Holm in fit AND selection with the same sign, plus its robustness
check. In the tables, `n (eff.)` = cases (non-overlapping cases or blocks); effects are over the control.

## T50 · Who pushes (contemporary: it explains, it does not predict)

| Hypothesis | Fit: n (eff.), effect [CI] | Selection | Already used | Net | Class |
|---|---|---|---|---|---|
| E1 futures share minus 50, BTC 5m | 105,089 (53 w): +12.2 [10.1; 14.1] pts | 157,536 (79 w): +14.9 [13.9; 15.9] | +16.4 [14.7; 18.0] | - | DESCRIPTOR |
| E1 same, ETH 5m | +23.5 [20.8; 26.0] | +15.5 [14.4; 16.6] | +19.4 [17.3; 21.6] | - | DESCRIPTOR |
| E1 same, SOL 5m | +23.6 [21.3; 26.3] | +16.6 [15.6; 17.5] | +19.2 [17.3; 21.1] | - | DESCRIPTOR |
| E1 all 18 cells (3 coins x 1m..1d) | +9.8 to +24.3 | +6.4 to +17.5 | +12.1 to +25.2 | - | 17 DESCRIPTOR; SOL 1d RUIDO |
| E2a price discovery, component share minus 50, BTC 1 s | 60 days: +9.6 [-1.2; 19.7] | 92 days: +24.7 [19.1; 29.9] | - | - | RUIDO |
| E2b information share, midpoint minus 50 | +4.0 [0.4; 7.4] | +7.6 [6.3; 8.9] | - | - | RUIDO: bounds 18-90 / 18-98 identify nothing |
| E2c futures-first minus spot-first flow correlation, 1-5 s | -0.083 [-0.094; -0.073] | -0.038 [-0.043; -0.034] | -0.014 [-0.018; -0.010] | - | DESCRIPTOR |
| R3 same, persistence removed (spot-first positive) | +0.011 [0.001; 0.021] | +0.016 [0.011; 0.022] | +0.003 [-0.002; 0.009] | - | DESCRIPTOR, fading |
| E3 busy minus calm, 5m and 1h (6 cells) | -10.1 to +5.3 pts, 12-27 weeks | -3.8 to +4.0 | - | - | SIN CALIBRAR |
| E3 weekend minus US hours (6 cells) | -0.8 to +7.4 | -3.7 to +5.3 | - | - | RUIDO |
| E3 large candle minus the rest (6 cells) | -10.1 to -15.3 | -7.9 to -14.5 | - | - | RUIDO: R4, simulated flow gives the same |
| E4 ln(spot impact / futures impact) per USD, BTC | +1.12 [0.73; 1.40] (3.1x) | +0.35 [0.04; 0.60] (1.4x) | +0.85 [0.61; 1.09] (2.4x) | - | DESCRIPTOR |
| E4 same, ETH / SOL | +0.15 / -2.52 | +0.78 / +0.46 | - | - | RUIDO |
| E5 hours with a named leader minus shuffled, BTC | 8,756: +4.3 [3.3; 5.3] pts | 13,127: +4.3 [3.1; 5.4] | +3.7 [2.9; 4.6] | - | DESCRIPTOR |
| E5 same, ETH / SOL | +4.6 / +8.4 | +6.9 / +7.8 | +5.4 / +7.2 | - | DESCRIPTOR |
| **Q1** rises that lean on spot minus shuffled | 720 (419): -5.3 [-7.0; -3.7] pts | 1,232 (728): -7.0 [-8.4; -5.6] | -3.2 [-4.5; -1.9] | - | DESCRIPTOR (negative) |
| **Q2** second burst's impact minus the first's | 268 (209): -9 % [-24; 7] | 463 (374): -9 % [-22; 4] | - | - | RUIDO |
| **Q3** rises with OI falling, Sunday minus US, net of quiet hours | 2,353 (1,447): +3.3 [-3.1; 9.8] pts | 1,868 (1,052): +5.0 [-0.2; 10.1] | - | - | RUIDO |
| **Q4** long: exit when spot hands over to futures, minus exit at the same age | 52 (22): -31 [-70; 116] bp | 61 (31): -40 [-185; 53] | - | -18 / -68 bp vs holding | SIN CALIBRAR |
| **Q5** short against crowded longs, 1 day, minus other days | 238 (210): +36 [-32; 111] bp | 321 (230): +12 [-51; 44] | - | +5 / -16 bp | RUIDO |
| **Q5** same, 3 days | 236 (98): +115 [2; 230] | 321 (96): +65 [-145; 193] | - | +60 / -2 bp | RUIDO |

- **Per dollar, spot moves BTC more; in total, futures explain more**, because far more futures dollars trade. Both statements are true; the first one is probably what "spot leads" feels like.
- **Two methods, and why the indicator is quiet.** The variance split has a median of 57 % futures in a BTC hour; the push in USD, 86 %. They differ by more than 20 points in about two of three moving hours. As
  the brief ordered, it then says «no se distingue» (30-37 % of all hours; 46-57 % are «sin empuje»). "Spot" by either method alone: 2-8 % of moving hours; by both: under 0.6 %. No retuning was done.
- **Coverage** (own capture, 43 days, nine markets): the six markets of the long history hold 79-92 % of futures volume and 78-80 % of spot (Coinbase, 20-22 % of spot, is
  the big absentee). With nine
  markets the futures share drops from 78 to 73 % in BTC, 75 to 72 in ETH, 75 to 74 in SOL. The conclusion stands; the exact figure belongs to the markets named.
- Bybit futures 2021-12-07..2022-12-20 only has whole seconds: outside every sub-minute measurement; E2 uses Binance only and fixed months from 2023-03. At 1-4 h the account ratio is study #34c: not repeated.

## T58 · Liquidation zones

**Audit.** `/api/liquidation-map` (`app/rutas/contexto.py:293`, `app/scalp_logic.py:3783-3893`): executed liquidations of the last 180 minutes in 10 bp buckets, top 12. `/api/scalp/liquidation-levels`
(`app/rutas/scalp.py:386-456`): last 60 minutes, top 50. No leverage, OI or funding anywhere: the premise that they estimate ahead is wrong. Both were reproduced as they are (GA, GB). One forward rule was written before
measuring (GC: every OI increase opens a long and a short at 10/25/50/100x, 0.5 % maintenance, 7-day expiry; one 0.3 % band on each side) and never adjusted.

Share of the USD really liquidated in the next 4 h (Binance + Bybit) that falls inside the zones, minus the control, in points:

| Rule and control | Fit (47 days) | Selection (18) | Already used (18) | Own capture (41) | Smallest visible effect, own | Class |
|---|---|---|---|---|---|---|
| GA vs mirror | -1.0 [-2.4; 0.5] | -1.4 [-3.5; 0.7] | +0.5 [-1.5; 2.5] | -2.4 [-3.8; -1.0] | 2.0 | RUIDO |
| GA vs transplant | +2.0 [0.6; 3.4] | +0.7 [-1.2; 2.7] | +4.0 [1.2; 7.2] | -1.2 [-2.2; -0.2] | 1.4 | RUIDO |
| GB vs mirror | +0.5 [-0.8; 1.8] | +0.3 [-1.1; 1.8] | -0.8 [-2.2; 0.5] | -3.2 [-4.3; -2.1] | 1.6 | RUIDO |
| GB vs transplant | +3.8 [2.6; 5.0] | +3.4 [2.0; 4.6] | +3.9 [2.1; 5.8] | +0.7 [-0.3; 1.7] | 1.4 | RUIDO: needed both controls |
| GC vs mirror | -0.1 [-1.0; 0.9] | -0.7 [-1.9; 0.4] | +1.7 [0.8; 2.6] | +1.3 [0.6; 2.1] | 1.1 | RUIDO |
| GC vs transplant | -0.0 [-1.1; 1.1] | -0.2 [-1.0; 0.5] | +0.4 [-0.7; 1.5] | +0.5 [-0.3; 1.3] | 1.2 | RUIDO |

n = 2,265 / 972 / 972 / 2,733 coin-hours for GA (GC: 1,573 / 972 / 972 / 2,403). Raw hit rates in the own capture: GA 20.4 % (mirror 22.8), GB 20.9 % (24.1), GC 4.2 % (transplant 3.7).
**Power of the 43 days:** 41 usable (36 for GC, which needs 7 days of OI). They would show, 80 % of the time, a GC advantage of 1.2 points over a base of 3.7, that is one third better than chance. A smaller edge would be missed.
New holes found in the own capture: 2026-11-09 before 03:54Z and 2026-11-13 15:56-17:56Z, on top of the known ones (`tablas/G_huecos.tsv`); every window touching a hole is out.

| Bank question (zones GC) | Fit: n (eff.), effect [CI] | Selection | Already used | Net | Class |
|---|---|---|---|---|---|
| **Q1** target at the zone minus same distance without zone | 32,584 (1,214): -0.5 [-2.6; 1.6] bp | 19,542 (544): +2.7 [-0.5; 6.0] | - | -12.8 / -10.4 bp | RUIDO |
| **Q2** touches with nothing liquidated (exploratory) | own capture: 1 of 506 touches | - | - | - | no cases to study |
| **Q3** move in the hour after the touch, minus placebo | 11,131 (3,487): +0.09 [0.05; 0.13] σ | 7,324 (1,919): +0.10 [0.04; 0.15] | - | - | RUIDO after R2: -0.03 / +0.02 |
| **Q4** swept zone touched again in 24 h, minus placebo | 11,420 (857): -2.5 [-3.9; -1.1] pts | 6,872 (429): -3.0 [-5.2; -0.7] | 5,375 (367): -2.6 [-5.3; 0.2] | - | DESCRIPTOR (small) |
| R2 same, at equal time unvisited and volatility | -2.3 [-4.0; -0.4] | -3.6 [-5.4; -1.4] | -2.3 [-5.0; 0.7] | - | DESCRIPTOR |
| **Q5** GC vs transplant, BTC / ETH / SOL | -0.1 / -0.5 / +0.7 pts | -0.3 / -0.1 / -0.3 | +0.9 / -0.4 / +0.8 | own: +1.1 / +0.6 / -0.3 | RUIDO in all three |

Second sweep (own capture, 276 zones, 34 days): 22 % of the first sweep's dollars; in 8 % nothing at all.

## T55 · The book

**Data first.** The public ±0.2 % band exists only since 2026-01-15; ±1 % to ±5 % since 2023-01-01; one bad file (2024-04-04); BTC only.

| Hypothesis (BTC perpetual, public depth) | Fit: n (eff.), effect [CI] | Selection | Already used | Net | Class |
|---|---|---|---|---|---|
| F1a direction, 1 % band, 5 min / 1 h / 4 h | 2,018: +0.7 / +1.5 / +1.5 bp | 2,978: +0.7 / +2.9 / +1.5 | - | -11.8 to -9.8 bp | RUIDO |
| F1a direction, 5 % band, 5 min / 1 h / 4 h | 580: +1.0 / +6.8 / +6.3 bp | 967: +0.3 / +3.5 / +2.7 | - | -12.3 to -5.6 bp | RUIDO |
| F1b size, 1 %, 5 min | 2,018: +0.25 [0.21; 0.28] σ | 2,978: +0.16 [0.12; 0.20] | +0.18 [0.12; 0.22] | - | DESCRIPTOR |
| F1b size, 1 %, 1 h | +0.11 [0.07; 0.14] | +0.11 [0.07; 0.13] | +0.08 [0.04; 0.10] | - | DESCRIPTOR |
| F1b size, 1 %, 4 h | +0.05 [0.03; 0.07] | +0.06 [0.04; 0.09] | +0.06 [0.03; 0.08] | - | DESCRIPTOR |
| F1b size, 5 %, 5 min / 1 h | 580: +0.50 / +0.23 | 967: +0.41 / +0.20 | +0.28 / +0.11 | - | DESCRIPTOR |
| F1b size, 5 %, 4 h | +0.11 [0.06; 0.15] | +0.11 [0.05; 0.18] | - | - | RUIDO after R1 |
| R1 size at equal volatility of the previous hour, 1 %, 5 min / 1 h / 4 h | +0.22 / +0.09 / +0.03 | +0.15 / +0.10 / +0.06 | +0.15 / +0.06 / +0.04 | - | DESCRIPTOR |
| F2 0.2 % band, direction 5 min / 1 h / 4 h | no data | no data | 3,407: +0.1 / +0.7 / +0.6 bp | -12 bp | SIN CALIBRAR (no fit sample) |
| F2 0.2 % band, size 5 min / 1 h / 4 h | no data | no data | +0.08 / +0.04 / +0.01 σ | - | SIN CALIBRAR |
| **Q1** loaded with bids, busy tercile: OI up and net buying in 4 h, minus its hour | 153 (109): +3.4 [0.3; 5.3] pts | 677 (476): -2.5 [-5.7; 0.5] | - | - | RUIDO |
| **Q2** long: exit when the book flips, minus exit at the same age | 1,353 (242): +6.3 [-4.3; 17.3] bp | 2,087 (367): +6.2 [-3.4; 15.6] | - | -2.8 / +2.9 bp vs holding | RUIDO |
| **Q4** buy burst: next hour if the ask refills minus if not | 615 bursts: +0.9 [-9.6; 11.9] bp | 1,099: +5.6 [-3.2; 14.1] | - | - | RUIDO |

| Own book, nine venues, three coins | One sample, 2026-12-06..15 | Class |
|---|---|---|
| **Q3** wall gone within 60 min untouched, minus ordinary level | 85.7 vs 70.7 %: +15.0 [13.9; 15.9] pts, n 1,235,420 (40 blocks) | SIN CALIBRAR |
| **Q5** touched wall holds 15 min: reappeared minus first time | 19.3 vs 12.8 %: +6.5 [4.6; 8.4] pts, n 55,332 / 5,742; at equal distance and size +7.0 [5.2; 9.3] | SIN CALIBRAR |
| Touched wall holds, minus touched ordinary level | 19.3 vs 16.8 %: +2.5 [0.9; 4.1] | descriptive |
| Vanished wall with a twin appearing within 5 levels in the same photo | 56 % (22 % thirty photos later), n 200,000 | descriptive |

- Untouched disappearance by distance: 36 % below 10 bp, 79 % at 10-25, 94 % at 25-50, 98 % beyond. Bids and asks alike. **Disappearing is not cancelling**: with one photo per minute a fill, a move and a cancel look the
  same. No order is called spoofing here.
- "Wall" uses the weekly T41 threshold in force on 2026-11-12. It was built for single orders; 8-27 % of stored levels reach it (~136,000 sudden appearances a day). It is not a rare event and should not be drawn as one.
- Stored reach in BTC: 9 bp in OKX futures, 21 in Bitget, 23 in Binance futures, 27 in OKX spot, 45 in Bybit futures; only Binance, Bybit and Coinbase spot and Deribit pass 1 %. The 0.5 % and 1 % imbalance cannot be computed
  for the main futures books. At 0.1 % the sign flips every 2-4 minutes, venues agree 46-67 % of the time, and the rank correlation with the next 5 and 60 minutes stays within ±0.07 (up to 0.14 at 1 h in two ETH and SOL spot books at
  wider bands: 16 days of overlapping hours, descriptive; `tablas/F3_*.tsv`).

## What could not be measured, why, and from when

| What | Why | From when |
|---|---|---|
| Cancellations, and any spoofing suspicion | only photos are stored | 90 days after capture A starts (2027-04-05 if it starts 2027-01-04) |
| 0.2 % band with fit and selection | public since 2026-01-15 | 18 months of data: 2027-07-15 |
| Book imbalance in ETH and SOL | no public depth here; own book since 2026-12-06 | first look with 90 days, 2027-03-06; fit and selection, 2028-06 |
| Live "loaded book" at 1 % in Binance futures | our stored book reaches 0.23 % | needs capture B, then a check against the public band |
| Walls on more than 10 days | 1-minute candles end 2026-12-15 here; book since 12-06 | same script once candles are extended; 90 days, 2027-03-06 |
| Zones with a small edge (under ~1 point) | 36-41 usable days of full liquidations; the public file is day 1 of each month | ~180 days would halve the visible effect: 2027-05-08 |
| All Binance liquidations | the feed gives at most one per second and coin | never from this source: USD are undercounted |
| Real leverage per position, or who owns an order | nobody publishes it | never |
| Exit when spot hands over to futures | 53 independent cases in 2.5 years | years, not months |
| Busy vs calm in fit | 2023 has only 12-27 busy weeks with six markets | with older cross-market data, which does not exist |

## What to distrust

- E1 depends on which markets are in: it is the share among six (or nine) venues, not of the whole world.
- E2, R3 and the second-by-second grid read the 1-second files built by the sibling context study (T54/T56); their hashes are in `HASHES.tsv`.
- GC beats the mirror in the last two samples (+1.7, +1.3) and not the transplant: price drifted towards one side, and the mirror looks at the other. That is why both controls were required.
- Open interest of zero is a source failure, not a reading: 481 minutes in BTC, 215 in ETH, 201 in SOL, now empty at the source, with five partial BTC readings (2021-05-22 05:19-05:39Z) that followed a run of
  zeros. Finding the partial ones moved 6 rows of 434, by 0.015 at most, and no class. ETH open interest jumping between 1.9 and 2.3 million on 2026-10-15 was left as published: it only touches the used sample.
- "Reappeared walls hold more" may only say that some levels (round prices) always attract orders.
- The robustness checks R1-R5 were written after seeing the first results, to try to break them; they only ever lower a class.

**Reproduce:** `LIQ=<folder> scripts/COMANDOS.sh` (25 minutes on a free machine, 57 on a busy one), run in full three times: every table identical, except what the open-interest fix above moved and the timing table.
Tests: 41 (look-ahead with 20 random cuts per family, hand-computed arithmetic, every rule that decides a figure, the closed protocol). 34 deliberate one-line errors were planted: five escaped at first, each got its own test, and now all 34 are caught.
**Confirmation:** `scripts/confirma.py`, future data only, from 2026-12-23T00:00Z: 32 cells on 2027-09-24 and 4 on 2028-12-24, one reading each; it refuses to run before the date, twice, or if a script or the frozen list has changed. Its rehearsal on the selection sample returns the 36 published figures.
**Design:** `DISENO.md`. **Owner's answers:** `RESPUESTAS.md`.
