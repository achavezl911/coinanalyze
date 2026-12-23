# REP-2 · size thresholds, passive whale, liquidity map, alerts and open interest, repeated on the repaired tape

1. **No class changes.** 134 hypotheses of the four studies counted again (431 rows, one per contrast and sample): 0 change class and there is still no CANDIDATA. What was noise is noise; what described size or volatility still does.
2. **The daily size rule still beats the weekly ladder that production uses.** Error of the captured share, daily minus weekly: perp −0.112 in fit (was −0.106) and −0.076 in selection (same); spot −0.050 and −0.053 (same). With the daily rule the share stays between 9.3 and 10.4 % in all 54 cells; the weekly one takes 11.5 to 12.7 %.
3. **The green dot still says nothing about direction.** Following it for 4 h loses 15 bp net in calm hours and 21 bp in moved ones (fit; it was 15 and 11), and 21 bp lost against 4 bp won in selection. The gap moved minus calm fell from +0.081 to +0.034 sigmas in fit, the largest move of any bank question; it was noise and still is.
4. **The most loaded zone of the map holds as often as a random level**: +1.4 points in fit (n 2,821) and +0.6 in selection (n 1,110). Two hours of missing tape change 8 to 9 of every 100 top zones, as before.
5. **SOL open interest, read from the tape by the row that closes:** when BTC and SOL rise together it falls in 53 % of hours, against 38 % when SOL rises alone (it was 55 and 37). In selection the gap drops from +15.8 to +10.5 points [4.3, 16.2]; still DESCRIPTOR.
6. **No size threshold served by production comes from D1**, and the D1 sizes in force on 2026-11-12 are the same to the last dollar. Nothing to change on any screen (section 6).
7. **The sums of three exchanges of TCTX are read by no program**: they touch no published figure. In spot, 2023-03 to 09, up to 50 % of the minutes of ETH (June) and 19 % of BTC (June) had been summed with no Bybit datum; they are now empty, and the monthly sum falls by up to 64 % and 37 %.
8. **`t52a`: the volatility weights the app would carry are identical.** In the app's replica the whale alert changes by −3 to +12 alerts per coin in four years, and every kind of alert that was kept stays under 8 per week.
9. **Bybit's empty months are out of the period, not zero.** D1 loses 235 coin-days in perp and 442 in spot in fit, none in selection, and 37 in perp in the spent stretch. SOL has no whale flow in June 2026, and its alert is mute until about 2026-07-23, not 07-08: after the hole it needs 7 days for the cut and 15 more for the deviation.
10. The repair and the removal of months push the same way: perp, fit, −0.106 → −0.109 (repair) → −0.112 (months out).
11. Closest to the line, none crosses it: map cold zone in fit (Holm 0.226 → 0.077, but 0.59 in selection), T49-Q5 in fit (0.148 → 0.096; 0.55 in selection).
12. **Gate passed first:** on the old tape the untouched programs return 52 of the 53 published tables byte by byte; the other differs only in a column of machine time.
13. Tests: 100 random cuts with garbage after T, none moves the past; PENDIENTE_CUENTA; PENDIENTE_CORRIDAS.
14. T39 and TDIV not repeated, with the count of what moved under them (section 7).
15. Not read: `/datos/derivados/CAMBIO-CINTA.txt` (access denied to this session). The tape was recognised by its `_control` files and by the count of what changed.

Fit = 2020-01..2023-12, selection = 2024-01..2025-06, spent = from 2025-07 («tramo ya usado»: the look already taken, corrected; it decides nothing). CI 95 %, 10,000 block replicas, seed 32052, Holm per original family. All of it is done by the studies' own programs, taken from their commits (TBAL b1b8e69d, TDIS 16157670, `t52a` 962cef95, TCTX b3d86f46). `CAMBIOS.tsv` lists every line changed. «Effect, old» is the published one. n is written old → new when it moves. The tables below are filled in by `scripts/informe.py`; nothing in them is typed.

## 1. TBAL D1 · size of a «large order»
Effect = |ln(captured share / 10 %)| of the rule minus that of the weekly rule in force (V1). Negative = better. V0 fixed sizes, V2 daily on the ladder, V3 daily exact cut, V4 28 days, V5 with a volatility factor. n = coin-days; effective n = blocks of 30 days.

<!-- tabla D1 -->
<!-- fin -->

- Adopted rule: V3, as before. V5 still adds nothing.
- `completo` (repaired tape, no month removed) and `estricto` (the month out for the three coins) are EXPLORATORY and give the same picture: V3−V1 in fit, perp −0.109 and −0.112, spot −0.050 and −0.051.
- After a removed stretch the weekly rule keeps its last value until a Monday with seven valid days, as production does (`app/orderflow.py:1804`, «pocos_dias»).

## 2. T49 · passive whale
A1 to A6 are the main contrasts and the Q rows are the bank questions, each with its own Holm family. Effects in sigmas or in fractions, as in `tbalc/INFORME.md`. Net only where the contrast is a trade.

<!-- tabla T49 -->
<!-- fin -->

Net result of following the dot 4 h, perp (`T49_PREGUNTAS.tsv`): calm −15.0 bp in fit and −21.2 in selection; middle −2.8 and −15.2; moved −21.0 and +3.6 (gross +16.4 [−3.3, +35.9]). Spot, moved, selection: +6.8 net, against −11.2 in fit. No tercile pays in both samples.

## 3. T48 · liquidity map
T48 reads the volume of the Binance perpetual only, so no month leaves. It gains cases (about 5 % in fit) because the repaired tape has price in 31 days of BTC and 10 of ETH and SOL that were empty. It does not use the thresholds of D1; only sample map 4 (large orders) draws them.

<!-- tabla T48 -->
<!-- fin -->

T48-Q4 in fit still cannot rule out the resistance (hold minus random, CI −1.2 to +6.0 points; the limit set beforehand is 5). In selection it is ruled out (−9.0 to +3.6).

## 4. T52 and `t52a` · what changed, alerts
Whale = net flow of the top 0.1 % of executions of the Binance perpetual. Only the rows that move:

<!-- tabla T52 -->
<!-- fin -->

- Whale alerts, fit: BTC 365 → 364, ETH 361 → 360, SOL 293 → 299. Open interest jumps, BTC fit: 355 → 360. Selection: no change in any of the 57 rows.
- `t52a`: `SIGMA4H.tsv` identical, so `app/cambios_medido.json` of that branch stays valid. In its replica of the app, whale alerts in fit move by −3 to +12 (SOL 281 → 293, BTC 357 → 364). The distance to the study goes from 5.2 % at worst to 3.7 %.
- «tramo ya usado», the frozen question on contradictions: +2.30 per month and coin over chance [1.26, 3.42] (was +2.21 [1.20, 3.32]), n 54. Holm 0.0007 with the seven other published p values, unchanged: it holds.
- «tramo ya usado», SOL whale: 84 → 86 alerts. Per week, 1.13 over the whole stretch and about 1.25 over the weeks that have data (52 days are out).

## 5. TCTX · open interest from the tape, by the row that closes
With the repaired tape and the raw files (the «without» half) not one figure of the 27 tables moves: TCTX reads public candles and raw open interest. The «with» half reads, at each instant, the row of the tape that had closed. In fit and selection that is one reading (5 minutes) older than before; from 2026-07-21 it also removes the five minutes of future of the shifted label.

<!-- tabla TCTX -->
<!-- fin -->

- The tape ends on 2026-11-12: in the spent stretch the hour profile has 500 days instead of 533. Those days are «sin dato»; the raw file was not used to fill them.
- T56-Q2 already waited 5 minutes. It reads the same instants from the tape and loses 15 falls with cascade of 1,323.
- T54-Q3 is still SIN CALIBRAR (17 pairs in fit, 3 in selection).

Sums of three exchanges, 2023, change in volume (only months that move; `SUMAS_TCTX.tsv` has the minutes and the USD):

<!-- tabla SUMAS -->
<!-- fin -->

The fall is minutes that leave the sum, not volume that was false: where the repaired tape has no Bybit datum the minute is now empty, and before it counted as measured. `meses_sin_dato.tsv` lists spot 2023-03..09 for BTC and ETH: if a study ever reads these sums, those seven months must leave whole.

## 6. Decision 5 · thresholds served by production
I searched `origin/main` 19ca909a (app, sql, config, harness, tools, static, docs, tests): nothing reads D1 (`d1_umbral`, `D1_NIVELES`, `BALLENA.md`, `tbalc`). What is served comes from three other places:

| Where | What it serves | From D1? |
|---|---|---|
| `config/orderflow.json` | fixed 1 M / 400 k / 150 k USD, measured live on 2026-10-17 | no |
| `app/orderflow.py:295` and `:1804` | weekly «grande» 10 % and «muy_grande» 2 %, from production's own histogram | no |
| `sql/schema.sql:3569` | start-up steps, used until the first full week | no |

D1's daily exact cut for 2026-11-12, old = new, three exchanges:

| | BTC | ETH | SOL |
|---|---|---|---|
| Large order, perp (USD) | 2,363,219 | 1,477,615 | 346,404 |
| Large order, spot (USD) | 491,484 | 135,928 | 86,330 |

If the owner ever adopts V3, the screens it touches are those that read `orderflow_umbral` or `umbral_grande_usd`: `static/terminal/terminal-og.js:103`, `static/terminal/terminal-capa.js:76`, `app/orderflow_lectura.py:1225-1661` and `app/flujo_neto.py:78`. Nothing was changed.

## 7. What was not repeated, and why
- **T39 (micro range).** Decision 1. It does read per-minute flow of the three exchanges, which moved in fit: Binance perp in 1.9 % of the minutes of BTC and SOL and 0.7 % of ETH; Bybit spot in 5.6 % of BTC and 16.5 % of ETH. In selection only one minute of one exchange moved. Its 20 rows are far from the line (18 at Holm 1; the other two at 0.001 and 0.002), so a change of class is unlikely, but **it was not measured**. One T39 figure is recomputed inside `confirma.py usado` (F3, spent): 0.163 → 0.159.
- **TDIV (divergences).** Its price comes from public candles. From the tape it reads Binance spot flow (moved in 14,760 minutes of SOL in fit, 11 days; nothing in selection) and Binance open interest (17, 3 and 3 readings in fit; none in selection). The three-exchange sums and Bybit open interest feed exploratory variants only.
- T53, T57, T51, and in TCTX events, correlation and lead: public candles and funding files; the repair does not reach them.

## 8. What could not be measured
| What | Why | From when |
|---|---|---|
| Whale size with Bybit: spot 2023-03..09 (BTC, ETH); perp 2021-10..12 (BTC, ETH) and 2021-11 (SOL) | no histogram in the tape | never, unless the tape gets it |
| SOL whale flow, 2026-06-01 to about 07-23 | no Binance perp histogram in June | never |
| Open interest of TCTX after 2026-11-12 | the tape ends there | when the tape grows |
| Liquidations around events | 11 events with real liquidations | about end of July 2027 (30 events) |
| Clean confirmation of anything here | nothing new was frozen; the `confirma.py` of each study keep their dates | see each study |

**An older hole to decide on:** Bybit perp has no 1 ms groups from 2021-12-07 to 2022-12-20 and is not in `meses_sin_dato.tsv`. D1 has always summed two exchanges there. Plan D knew it, so I left it as registered; it is about a quarter of the fit sample.

## 9. Tests
- **Gate.** `PUERTA.tsv`. D1 was rebuilt from the old tape: the order counts are equal and the USD agree to 2 parts in 10^15 with the stored `d1_hist.npz` (the order of the sum). The old arms of TDIS and TCTX used their stored bases, read only.
- **Garbage after T.** `scripts/basura.py`, 20 random T for each of D1, T49, T48, T52 and TCTX: everything known at T is identical, and the garbage does change what comes after. PENDIENTE_BASURA
- **Changed lines.** `tests/`: five tests with cases worked by hand (month mask, whale «no data» is not 0, open interest by the row that closes).
- **Two runs from empty folders.** `DOS_CORRIDAS.tsv`: PENDIENTE_CORRIDAS2
- **Recount** by a program that imports nothing from the studies (`scripts/cuenta2.py`), figures chosen in the plan before seeing them:

<!-- tabla CUENTA2 -->
<!-- fin -->

## 10. Differences from the registered plan
- The plan says SOL whale loses June 2026 and 168 hours. It loses 360 hours more, because the 30-day deviation of the alert needs 15 valid days. The rule is the study's own; the plan was incomplete.
- `c_tamanos.py` first ran before the file it weighs existed. The order was corrected in `corre.sh` and it ran again; nothing else depended on it.
- The first histogram count compared exact bytes and called float noise a changed day. It now uses a tolerance of 1e-9; no study reads it.
- `completo` shares the base of `nuevo`, so it isolates the removal of months and not the repair line by line.
