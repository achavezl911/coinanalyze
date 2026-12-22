# TBALC · passive whale, heat maps, one definition of whale, micro range (T49, T48, T39)
1. **Nothing here is an advantage.** 52 pre-registered contrasts in two samples, no CANDIDATA. The maps and the green dot show where money was, not where price goes.
2. **One definition of «whale» is ready to build** (`BALLENA.md`): the top 10 % of the money of its kind in the last 7 closed days, per coin and market, recomputed daily.
3. **Today's weekly rule** captures 11.5–12.7 % instead of 10 %, is backdated to Monday 00:00Z and rarely has its seven days. The new one captures 9.3–10.4 % in every regime.
4. **The owner's example is ordinary**: 1 M USD absorbed inside 100 USD of BTC happens 21–33 times a day in futures. A passive whale is ~40 M USD net in 5 minutes.
5. **Following the green dot does not pay.** In spot it is production's absorption signal under another name (88 / 84 %) and we stop there. In futures it mostly is not (42 / 40 %), so direction was measured: no effect at 4 h or 24 h, net −7 to −23 bp.
6. **Its zone holds like a random one**: 62.1 % vs 61.3 % (futures, n = 3,083). The estimated inventory adds nothing, and OI falls slightly more at a dot than at equal flow in both samples, distinguishable from zero only in 2020-23.
7. **Nobody can be told apart**: block size, 1 ms groups, size with its cadence, and venue. None shows up after a purchase more than *before* it in both samples. The plain inventory stays.
8. **A wall in the book is not a purchase**: on 2026-12-20, five of eight equal bids of ~7 M USD vanished from Binance spot before price reached them (closest minute average: 271 USD away; the minimum is not measured). One case, SIN CALIBRAR.
9. **A mute venue looks like a whale leaving**: one silent venue of three hides 57–59 % of futures dots (Binance 71–73 %). The screen must name the missing venue.
10. **The most loaded zone of the map holds like a random level** (60.2 % vs 59.0 %, n = 2,688), in the three coins; no age up to 14 days shows an effect in both samples.
11. **Holes must be striped, never cold**: two lost hours change 8–9 % of the top zones of a one-day map and make 12 % of the prices visited meanwhile look cold.
12. **No label tells where a micro range breaks.** Six labels and their vote do no better than the price position inside it (lower third: up 28–29 %; upper third: 71–73 %).
13. **What a dot does announce is movement**: the next 4 h move 0.17–0.22 sigmas more than the same hour of another day; not proven against equally large flow.
14. **Start capturing now** what is added to and removed from the book each minute (~6 MB a day, estimate). And nothing in the app reads `libro_minuto` yet.
15. **Frozen for future data**: three descriptors, one look each, dates fixed (`preregistro/CONGELADO.md`, `scripts/confirma.py`).

## How to read this

Fit 2020-01..2023-12, selection 2024-01..2025-06. The stretch 2025-07..2026-11-12 is **already spent** («tramo ya usado») and was looked at once, for the frozen items only.
BTC, ETH and SOL pooled unless said; three venues. s = daily sigma forecast (M1, previous data only). Block bootstrap 14 days (30 in D, 42 in the 7-day range), 10,000 replicas,
seed 32052, 95 % CI; Holm at 5 % per family and sample. «Holm» shows fit / selection. n eff = independent observations that would give the same uncertainty.
The three coins move together: read n eff, not n. DESCRIPTOR = passes Holm with the same sign in both samples. Full list, discarded variants included: `HIPOTESIS.tsv`
(217 rows: 104 pre-registered tests, 5 in the spent stretch, 108 exploratory).

## D · One definition of whale → `BALLENA.md` (own commit `389d6121`)

| Contrast (error of the captured share; negative = better) | Type | Fit | Selection | Holm | Class |
|---|---|---|---|---|---|
| **Daily, 7 days, exact cut − weekly ladder** | perp | −0.106 [−0.123, −0.090] · n 4,095 | −0.076 [−0.092, −0.061] · n 1,641 | 0.001 / 0.001 | DESCRIPTOR, adopted |
| | spot | −0.050 [−0.060, −0.040] · n 4,123 | −0.053 [−0.064, −0.043] · n 1,641 | 0.001 / 0.001 | DESCRIPTOR, adopted |
| Volatility factor on top | perp / spot | −0.002 / −0.000 | +0.000 / +0.000 | 0.22, 0.69 / 1, 1 | RUIDO |

BTC on 2026-11-12: large order 2.36 M USD futures, 491k spot; passive whale 39.9 M futures, 19.4 M spot. 0.5–1.3 dots per coin and day (SOL futures 2.7 in 2021).
Inventory of the 17 places that use some «whale» or «large», with file:line, in `BALLENA.md` §4.

## A · Passive whale and inventory by zone (T49)

**Gate first (decision 5).** Production's absorption rule was rebuilt on the same flow (`A0_IDENTIDAD.tsv`); the registered gate was «≥ 80 % of the dots are production absorption».
- **Spot passes**: 88 % in fit, 84 % in selection, three coins together (by coin 79.6–91.8 %). The spot dot is that signal under another name, and its direction is not tested again.
- **Futures do not**: 42 % and 40 % (by coin 32–49 %). There the dot is a different, looser size cut, so direction was measured in section E: nothing.
- That every dot meets production's *price* rule (98.7–100 %; the rest lacks the ATR) is true by construction and proves nothing: a price that did not follow the flow also moved less than 0.1 ATR with it.
- It is not the OI-price quadrant, because OI is not an input. But a dot's side is by construction the sign of its own 5-minute candle (or a flat one): delta only picks which candles count.

| Contrast | Type | Fit: effect [CI] · n / n eff | Selection: effect [CI] · n / n eff | Holm | Class |
|---|---|---|---|---|---|
| A1 zone holds − random (proportion) | perp | +0.008 [−0.011, +0.028] · 3,083 / 2,411 | +0.002 [−0.033, +0.036] · 1,001 / 835 | 1 / 1 | RUIDO |
| | spot | +0.006 [−0.013, +0.025] · 2,908 / 2,620 | +0.005 [−0.020, +0.031] · 1,115 / 1,115 | 1 / 1 | RUIDO |
| A2 hold with ≥ 50 % inventory left − less, net of random | perp | −0.039 [−0.086, +0.004] · 2,432 | −0.013 [−0.130, +0.093] · 833 | 0.34 / 1 | RUIDO |
| | spot | +0.059 [−0.001, +0.120] · 2,326 | −0.044 [−0.150, +0.064] · 898 | 0.27 / 1 | RUIDO |
| A3 4 h magnitude − equal flow that moved price (s) | perp | +0.080 [+0.011, +0.151] · 3,879 / 1,069 | +0.101 [+0.018, +0.185] · 1,258 / 638 | 0.15 / 0.13 | RUIDO |
| | spot | +0.009 [−0.066, +0.092] · 3,674 / 1,005 | +0.046 [−0.037, +0.133] · 1,400 / 613 | 1 / 1 | RUIDO |
| A4m 4 h magnitude − random hour (s) | perp | +0.202 [+0.133, +0.273] · 3,879 / 967 | +0.173 [+0.096, +0.253] · 1,258 / 646 | 0.001 / 0.001 | DESCRIPTOR |
| | spot | +0.216 [+0.138, +0.300] · 3,674 / 825 | +0.182 [+0.096, +0.272] · 1,400 / 536 | 0.001 / 0.001 | DESCRIPTOR |
| A5 OI change in contracts − equal flow (%) | perp | −0.084 [−0.138, −0.032] · 1,878 / 1,589 | −0.024 [−0.069, +0.021] · 1,256 / 1,036 *(first version, OI zeros read as data: +0.103 [+0.017, +0.194], n eff 1,256)* | 0.013 / 1 *(first: 0.13)* | RUIDO: negative in both, only the fit differs from 0 |
| A6 repeated buy size returns in sells − yesterday's size | perp | +0.140 [+0.096, +0.184] · 4,236 / 1,886 | +0.136 [+0.079, +0.189] · 2,142 / 1,226 | 0.001 / 0.001 | DESCRIPTOR, not identity |
| | spot | +0.285 [+0.156, +0.410] · 776 / 192 | +0.143 [+0.066, +0.225] · 1,160 / 516 | 0.001 / 0.005 | DESCRIPTOR, not identity |

- **The block size does not identify anyone** (exploratory, `A_EXPLORATORIO.tsv`). In futures the same size is over-represented by +0.110 / +0.126 in the sells of the 6 h *before*, and by
  +0.136 / +0.141 in the buys after. After minus before: futures +0.029 [+0.005, +0.053] and +0.010 [−0.011, +0.026]; spot +0.052 [−0.003, +0.150] and +0.043 [+0.012, +0.079]. In neither
  market do both samples exclude 0. 28–59 % of those sizes are round lots. So yesterday's size, the registered control of A6, was too weak; section E uses the past as control. Also a hard
  limit: on the tape the size belongs to the aggressor; the passive side shows only in the book.
- Passive sale above a live inventory: OI falls in 40 % (n = 35) and 30 % (n = 27) of cases, no more than elsewhere (55 %, 48 %). It does not show closing. The second n is below 30: SIN CALIBRAR.
- **Refilled orders**, own book 2026-12-06..21 (exploratory): 30 absorbed windows against 1,052 that moved price. Hit over prior depth within 10 bp: no difference (ln −0.000 [−0.107, +0.090]).
  Depth after / before: +0.072 [−0.039, +0.154]. Sixteen days: **SIN CALIBRAR**.

### E · What A left open: direction in futures and three more fingerprints (family of 8; `E_CONTRASTES.tsv`)

Registered at 16:52:34Z (`preregistro/E.md`, which lists what had already been seen). For the fingerprints, the value is how much more often the purchase's mark shows up in the sells *after* it than
in the sells *before* it: someone who buys and later sells must give > 0. BTC on Binance, 6 h each side, odd months; venue: three coins, next against previous opposite dot, 7 days.

| Contrast | Type | Fit: effect [CI] · n / n eff | Selection: effect [CI] · n / n eff | Holm | Net bp, fit / selection | Class |
|---|---|---|---|---|---|---|
| E1 dots that are not production absorption: signed 4 h − random (s) | perp | −0.034 [−0.088, +0.020] · 2,246 / 2,204 | +0.016 [−0.067, +0.100] · 754 / 754 | 1 / 1 | −15.2 [−27.5, −3.0] / −7.0 [−18.0, +4.7] | RUIDO |
| E2 all dots: signed 24 h − random (s) | perp | −0.056 [−0.115, −0.001] · 3,873 / 2,491 | −0.035 [−0.115, +0.042] · 1,258 / 1,122 | 0.43 / 1 | −22.8 [−53.7, +10.7] / −20.3 [−44.1, +3.3] | RUIDO |
| E3 total of a 1 ms group | perp | −0.009 [−0.028, +0.010] · 9,485 | −0.020 [−0.040, +0.004] · 5,096 | 1 / 0.50 | — | RUIDO |
| E4 total of a 1 ms group | spot | −0.003 [−0.023, +0.018] · 5,619 | +0.015 [−0.027, +0.060] · 2,610 / 1,758 | 1 / 1 | — | RUIDO |
| E5 size with its cadence | perp | +0.010 [−0.005, +0.025] · 11,591 | +0.021 [+0.002, +0.040] · 6,122 | 1 / 0.24 | — | RUIDO |
| E6 size with its cadence | spot | +0.000 [−0.026, +0.025] · 2,623 | −0.032 [−0.054, −0.009] · 2,487 | 1 / 0.05 | — | RUIDO |
| E7 dominant venue | perp | −0.040 [−0.084, +0.005] · 552 (40 % vs 44 %) | −0.002 [−0.072, +0.063] · 408 (33 % vs 34 %) | 0.58 / 1 | — | RUIDO |
| E8 dominant venue | spot | −0.008 [−0.053, +0.032] · 389 (51 % vs 52 %) | +0.026 [−0.036, +0.086] · 572 / 436 (44 % vs 41 %) | 1 / 1 | — | RUIDO |

n eff is given only where it is below n. **The plain inventory stays**, as a subtraction of anonymous figures (decision 3). No other fingerprint or cut was tried.

**The only trace of the passive side is in the book: ladders of equal orders** (exploratory, own book 2026-12-06..21, SIN CALIBRAR; `E_ESCALERAS.tsv`, `E_ESCALERA_CASO.tsv`). The dark stripes
at the bottom of `mapas/1-libro.png` are eight bids of 150–157 BTC (~7 M USD each, 56 M in total), 30–50 USD apart, on Binance spot.
- **They were withdrawn, not filled**: between 05:17Z and 05:52Z on 2026-12-20 five of the eight disappeared. In the book photos, one per minute, the best bid had never gone below 46,270; the average traded price of 03:08Z was 46,250.87, 271 USD above the first one. The minimum is not measured.
- **But equal sizes are not a signature in general.** Five or more large levels within 8 % appear in 6.7 % of BTC spot snapshots against 5.1 % with sizes drawn at random from the same venue; in the
  other five groups, 0.2–17.5 % against 0.4–15.9 %. The random draw includes the ladders themselves, so it is a demanding control.
- Of the 165 BTC spot ladders that lasted 30 minutes or more, price reached 132 and 28 went away first. A snapshot per minute cannot say how many of the 132 were filled.

### Bank questions T49 (family of 5; `T49_PREGUNTAS.tsv`)

| Question, primary contrast | Fit | Selection | Holm | Class |
|---|---|---|---|---|
| Q1 signed 4 h effect, moved − calm days (s) | +0.081 [−0.031, +0.195] · n 1,009 vs 1,427 | +0.222 [+0.031, +0.415] · n 483 vs 353 | 0.16 / 0.07 | RUIDO |
| Q2 dots per day, real − shuffled returns | −11.6 [−12.3, −10.8] · n 3,918 coin-days (1.1 vs 12.6) | −11.7 [−12.5, −10.8] · n 1,641 (0.8 vs 12.5) | 0.0005 / 0.0005 | DESCRIPTOR: chance gives *more* dots |
| Q3 dots lost muting one venue − shrinking flow alike | −0.040 [−0.055, −0.025] · n 796 (57 % vs 61 %) | −0.050 [−0.061, −0.039] · n 1,323 (59 % vs 64 %) | 0.0005 / 0.0005 | DESCRIPTOR |
| Q4 P(half distributed before +1 s) − random | +0.035 [+0.003, +0.072] · n 2,400 (27 % vs 23 %) | −0.000 [−0.036, +0.035] · n 774 (17 % vs 17 %) | 0.15 / 1 | RUIDO |
| Q5 big spot buys at lows: weekend and night − US hours (ln) | +0.043 [−0.001, +0.088] · n 10,747 h | −0.029 [−0.079, +0.024] · n 4,327 h | 0.15 / 0.53 | RUIDO |

Net of costs (11 + 1.5 bp + funding), following a futures dot for 4 h: calm −15.0 / −21.7 bp, normal −7.6 / −14.6, moved −11.2 / +3.4 (fit / selection). The stress of +2 bp turns the only
positive one into +1.4, n = 483, not separable from 0. Muting a venue rarely fakes a «half distributed» zone (0.4–0.8 % in futures); it more often hides a real one (6.7–6.8 %). To +2 s, Q4 gives
46 % vs 42 % and 34 % vs 35 %. In Q5 big buys weigh *less* at lows than elsewhere in every session (4.1 % vs 5.1 %; 4.0 % vs 5.3 %).
Q1 in spot, not the primary contrast: +0.014 [−0.099, +0.128] in fit and +0.317 [+0.129, +0.494] in selection. It appears in one sample only, so it stays EXPLORATORY and is not frozen.

## C · Heat maps (T48)

Map = Binance futures volume of the 7 previous closed days by price, buckets of 0.05 s. «Zone» = 3 buckets (`T48_MAPAS.tsv`).

| Contrast | Fit: effect [CI] · n / n eff | Selection | Holm | Class |
|---|---|---|---|---|
| C1 most loaded zone holds − random level | +0.012 [−0.013, +0.037] · 2,688 / 1,940 | +0.004 [−0.036, +0.044] · 1,107 / 699 | 0.32 / 0.85 | RUIDO |
| C2 4 h magnitude after the touch − random (s) | −0.107 [−0.168, −0.043] · 2,697 / 1,500 | −0.064 [−0.169, +0.061] · 1,112 / 341 | 0.003 / 0.56 | RUIDO |
| C3 cold zone is crossed − random | +0.021 [−0.005, +0.047] · 2,706 / 1,830 | +0.029 [−0.011, +0.073] · 1,152 / 637 | 0.23 / 0.51 | RUIDO |
| Q1 hold effect, (ETH, SOL) − BTC | −0.000 [−0.048, +0.048] · 1,744 vs 944 | +0.056 [−0.024, +0.132] · 714 vs 393 | 1 / 0.65 | RUIDO |
| Q2 zone fills: the 24 h move goes on 4 h − spread volume (s) | +0.003 [−0.038, +0.047] · 2,506 / 2,130 | +0.018 [−0.073, +0.112] · 1,033 / 405 | 1 / 0.94 | RUIDO |
| Q3 buy zone: effect ≤ 24 h − effect 3–14 d | −0.034 [−0.131, +0.065] · 752 vs 257 | −0.052 [−0.188, +0.091] · 301 vs 126 | 1 / 0.94 | RUIDO |
| Q4 resistance is crossed − random | −0.029 [−0.067, +0.010] · 1,392 / 799 | +0.041 [−0.023, +0.102] · 544 / 292 | 0.54 / 0.65 | RUIDO |
| Q5 top-5 zones changed by a 120 min hole − by ageing 120 min | −0.049 [−0.055, −0.042] · 3,992 (8.4 % vs 13.3 %) | −0.042 [−0.054, −0.031] · 1,641 (9.2 % vs 13.4 %) | 0.0005 / 0.0005 | DESCRIPTOR of the map |

- **Q3.** No age shows an effect in both samples, so there is no expiry to publish. One bucket of eight (7–14 days, selection, n = 34) reads +0.31; fit reads −0.01 (n = 79).
- **Q4, refutation stated beforehand**: a resistance exists if it stops price at least 5 points more than a random level. Upper CI: +6.7 points in fit, +2.3 in selection. **Refuted in selection only**, so by the
  registered rule it is neither refuted nor shown. Time inside: 84 vs 80 min and 99 vs 87. After a 1-minute close beyond it, it ends up crossed 70 % vs 71 % and 68 % vs 66 %.
- **Q2, exploratory**: after the zone fills, the next 4 h move *less* (−0.061 [−0.093, −0.028] and −0.138 [−0.184, −0.091] s). Net of nothing: staying or leaving pays the same fee.
- **Q5.** On the one-day map: 1 min lost changes 0.1 % of top zones, 5 min 0.5–0.6 %, 30 min 2.8–2.9 %, 120 min 8.4–9.2 %. On the 7-day map 120 min changes 3 %.

**Which maps have data** (prototypes in `mapas/`, BTC, Spanish, Mexico City time, holes striped «sin dato»):

| Map | Prototype | Source and real resolution | Retention | Verdict |
|---|---|---|---|---|
| Resting orders by price and time | `1-libro.png` | book snapshot, 5 s and per minute; useful reach 1.5 % only in Binance, Bybit and Coinbase spot; futures 10–50 bp (OKX ~10 bp) | 3 days / 400 days | Worth it as a record; third state «book does not reach» |
| Executed volume: buys, sells, net | `2-ejecutado.png` | price × minute | 30 days (400 by hour) | Worth it; best covered |
| Real liquidations | `3-liquidaciones.png` | one by one, Binance and Bybit only | 400 days, from 2026-11-09 | Worth it; no route serves it by price |
| Large orders | `4-ordenes-grandes.png` | one by one | 400 days | Worth it with the new threshold |
| Estimated passive inventory | `5-inventario.png` | derived | to be created | Only with its «estimated» text and the 62 % vs 61 % |

The day was picked by coverage and for having a hole to show (own capture down 19:02–22:01Z), not by its price. On the book map the gap starts earlier (16:10Z) because Coinbase was already missing.
Maps 1–3 and 5 are 2026-12-19; map 4 is 2026-12-13, the last whole day with individual orders in the sample.

## B · Range and micro range (T39)

Confirmed at an hour t with earlier data only: width ≤ 1.2 s√(L/24) and at least 3 swings between outer thirds; edges then stay fixed. Micro = 24 h (median width 3.8 % / 3.2 %), range = 7 days.
Hit = breaks on the side of the label. Control = the 20 ranges with the most similar price position. #41 (48 h ranges) is cited, not repeated; it reached the same conclusion.

| Contrast | Fit: effect [CI] · n | Selection · n | Holm | Net bp per trade, fit / selection | Class |
|---|---|---|---|---|---|
| B1 spot flow | −0.016 [−0.041, +0.011] · 1,227 | +0.010 [−0.030, +0.048] · 503 | 1 / 1 | −22.0 / −13.2 | RUIDO |
| B2 futures flow | −0.003 [−0.032, +0.025] · 1,227 | +0.025 [−0.008, +0.062] · 503 | 1 / 1 | −10.0 / −6.2 | RUIDO |
| B3 passive buys − sells | −0.004 [−0.040, +0.032] · 700 | −0.031 [−0.083, +0.024] · 282 | 1 / 1 | −16.9 / −18.1 | RUIDO |
| B4 OI in contracts × futures flow | +0.001 [−0.029, +0.032] · 825 *(first version: 828)* | −0.010 [−0.063, +0.044] · 503 | 1 / 1 | −10.4 / −15.0 | RUIDO |
| B5 funding against the crowd | −0.001 [−0.039, +0.036] · 1,005 | +0.020 [−0.016, +0.056] · 448 | 1 / 1 | −16.4 / −7.5 | RUIDO |
| B6 inventory inside the range | +0.020 [−0.010, +0.051] · 1,029 | +0.020 [−0.023, +0.059] · 422 | 1 / 1 | −2.1 [−21, +16] / +2.4 [−17, +22] | RUIDO |
| B7 vote of the six, micro | −0.003 [−0.037, +0.031] · 921 *(first version: [−0.036, +0.031] · 922)* | +0.014 [−0.032, +0.056] · 390 | 1 / 1 | −16.7 / −6.3 *(first: −16.5)* | RUIDO |
| B8 vote of the six, 7 days | −0.012 [−0.093, +0.063] · 140 | −0.093 [−0.283, +0.106] · 52 | 1 / 1 | +80 [−64, +234] / −185 [−403, +50] | RUIDO |
| B9 micro range lasts longer − random band (ln hours) | +0.155 [+0.074, +0.240] · 1,228 (6.8 vs 5.8 h) | +0.209 [+0.098, +0.323] · 504 (6.5 vs 5.3 h) | 0.001 / 0.002 | — | DESCRIPTOR |
| B10 7-day range lasts longer | +0.024 [−0.165, +0.201] · 183 | +0.050 [−0.383, +0.381] · 73 | 1 / 1 | — | RUIDO |

- **B9 is only calm that lasts** (exploratory, `B_EXPLORATORIO.tsv`): with bands scaled by the *real* volatility of the previous 24 h the advantage disappears, −0.126 [−0.204, −0.047] and −0.080 [−0.193, +0.033].
- **The owner's example** (12-06 06:00 to 12-09 01:30, Mexico City; `B_EJEMPLO.tsv`, exploratory): 8.2 % wide, 1.5 times the sigma of its length and a single swing, so by this definition it was a move, not a range. Futures bought net
  +1.6 % of volume, spot sold net −1.9 %, no green dot. A 24 h micro range inside it was confirmed on 12-08 at 09:00 and broke downwards within the hour.

## Frozen, and the spent stretch

| Frozen | «Tramo ya usado» 2025-07..2026-11-12, one look | Future look (one, date fixed) |
|---|---|---|
| F1 daily threshold beats weekly | −0.069 [−0.083, −0.053] perp, −0.044 [−0.060, −0.029] spot | data to 2027-03-31 |
| F2 more movement in the 4 h after a dot | +0.100 [+0.028, +0.173] perp (n 1,109), +0.152 [+0.039, +0.300] spot (n 1,203) | to 2027-08-31 |
| F3 micro range lasts longer than a random band | +0.163 [+0.034, +0.290] (n 503) | to 2028-06-30 |

`scripts/confirma.py futuro` refuses to give figures before those dates, with less than 95 % coverage, or if the frozen code changed.

## What could not be measured, and from when

| What | Why | From when |
|---|---|---|
| Refill of a passive order | own book per minute only since 2026-12-06; 30 cases | ~300 cases by mid-May 2027 at the present rate |
| Refill cadence below one minute, cancellations | one snapshot per minute; changes are not stored | only from the day it is captured (`DISENO.md`, CAP-1) |
| Whether buyer and later seller are the same | anonymous data; the four fingerprints fail (A6, E3 to E8) | never with public data |
| Liquidations as a range label | own events since 2026-11-09, with holes | ~300 micro ranges by October 2027 |
| Long history of book maps | same as the first row | grows by one day a day |
| The nine production venues | the long tape has three | U and Q recomputed in production from the first day of D-1 |

## Method notes a reviewer should know

- R1 is tested at 20 random T per family (`tests/`), with the data cut at T: dots, Q and U, sigma, live inventory, dominant venue, map and its zones, «zone fills» alerts, ranges and their labels.
- Real times: a dot is known when its 5-minute window closes; live, about 90 s later, and that delay is not charged in the 4 h and 24 h results. Thresholds rule from 01:15Z; OI is read 5 min after the window closes; a range is confirmed on the hour.
- One deviation from plan B: in B9/B10 a range with no exit counts as the limit, in both arms, instead of being dropped. It affects 2 ranges of 1,988.
- Not independent: A1 and A2 share events; the seven micro labels share ranges. Holm covers it, conservatively.
- The holding rule needs price to leave the zone and come back: about a fifth of the dots are not in A1 because it did not happen within 7 days or was not resolved. The random arm has the same rule.
- The first session read the 80 % gate of plan A as passed in both markets. It was passed only in spot; plan E, written before measuring, covers what that left open in futures.
- Two sessions. The first did D, A, C, B, the bank questions and the freeze. The second re-ran all of it from raw data into an empty folder (every table and map came out byte-identical), added E, the ladders, four tests and `HASHES.tsv`, and corrected the gate.

## Notes of the operator's audit (2026-12-22)

- **What «no effect» means here.** With the audit's placebo, a planted edge comes out CANDIDATA from about +30 bp at 4 h (+25 is missed) and +60 bp at 24 h (+50 is missed). A smaller edge would not be seen.
- **A2 futures, 2020-23 (fit; selection is −0.013):** the published −0.039 depends on the draw of random controls; other seeds give −0.028 to +0.014. RUIDO in all of them.
- **Whale inventory, missing consumer:** `daily_session_agg.inst_delta_usd` (`app/daily_agg.py:158`) stores use #1 per day.
- `scripts/hipotesis.py` could never write CANDIDATA. Fixed: it now does when Holm passes with a positive effect in both samples and the net CI stays above 0 in both. No class of the published table changes.

## Correction of 2026-12-22: open interest read as 0

The public tape holds OI = 0 in 481 BTC, 215 ETH and 201 SOL readings (Binance futures, one every 5 minutes; none negative). That is a failure of the source, and the first version read it as data:
a window ending on a zero counted as −100 %, and a range could take a zero as its last known OI.
- **What is done now.** `scripts/rejilla.py` drops every OI ≤ 0 when the series is born and never fills it; an instant without OI is «no datum». A5 and the range label also refuse a non-positive OI.
  As before, the label takes the last reading within the previous hour; with none in that hour there is no label.
- **Five partial readings** (BTC, 2021-05-22 05:19–05:39Z: 2,772 to 25,848 against about 28,000), right after ten zeros, are the source coming back piece by piece. They are dropped too, by their date and
  not by a threshold, because a threshold would be a new definition. No published figure touches them: with or without them every dot, control and range is the same.
- **Left as they are:** the ETH readings 15–19 % low on 2026-10-15. They fall after both samples and nothing here reads OI there.
- **What moved** (`OI_CORREGIDO.tsv`, both versions side by side): three rows of 104, A5 in selection, B4 in fit and B7 in fit. No class changes. In A5 no dot was wrong: one false −100 % among the controls of 8 dots (the audit's count) carried the whole +0.103.
- **What rests on OI and did not move:** A5 in fit, B4 and B7 in selection, B8 in both, the passive sales above a live inventory, and the share of dots with OI rising (passive buys 39 % and 43 %, passive sales 46 % and 53 %, fit and selection).
- Every other published table and the five maps, redone from the raw tape in an empty folder, came out byte for byte the same.
- **Days with a defective tape left out (second audit):** no class moves in 217 rows; a few 2020-2023 figures move by 1 in 100 or by 0.01 %.
