# REP-2 · size thresholds, passive whale, liquidity map, alerts and open interest, repeated on the repaired tape

1. **No class changes.** 134 hypotheses of the four studies counted again (431 rows, one per contrast and sample, exploratory ones included): 0 change class and there is still no CANDIDATA. What was noise is noise; what described size or volatility still does.
2. **The daily size rule still beats the weekly ladder that production uses.** Error of the captured share, daily minus weekly: perp −0.112 in fit (was −0.106) and −0.076 in selection (same); spot −0.050 and −0.053 (same). With the daily rule the share stays between 9.3 and 10.4 % in all 54 cells; the weekly one takes 11.5 to 12.7 %.
3. **The green dot still says nothing about direction.** Following it for 4 h loses 15 bp net in calm hours and 21 bp in moved ones (fit; it was 15 and 11), and 21 bp lost against 4 bp won in selection. The gap moved minus calm fell from +0.081 to +0.034 sigmas in fit; it was noise and still is.
4. **The most loaded zone of the map holds as often as a random level**: +1.4 points in fit (n 2,821) and +0.6 in selection (n 1,110). Two hours of missing tape change 8 to 9 of every 100 top zones, as before.
5. **SOL open interest, read from the tape by the row that closes:** when BTC and SOL rise together it falls in 53 % of hours, against 38 % when SOL rises alone (it was 55 and 37). In selection the gap drops from +15.8 to +10.4 points [4.3, 16.2]; still DESCRIPTOR.
6. **No size threshold served by production comes from D1**, and the D1 sizes in force on 2026-11-12 are the same to the last dollar. Nothing to change on any screen (section 6).
7. **The sums of three exchanges of TCTX are read by no program**: they touch no published figure. In spot, 2023-03 to 09, up to 50 % of the minutes of ETH (June) and 19 % of BTC (June) had been summed with no Bybit datum; they are now empty, and the monthly sum falls by up to 64 % and 37 %.
8. **`t52a`: the volatility weights the app would carry are identical.** In the app's replica the whale alert changes by −3 to +12 alerts per coin in four years, and every kind of alert that was kept stays under 8 per week.
9. **Bybit's empty months are out of the period, not zero.** D1 loses 235 coin-days in perp and 442 in spot in fit, none in selection, and 37 in perp in the spent stretch. SOL has no whale flow in June 2026, and its alert is mute until about 2026-07-23, not 07-08: after the hole it needs 7 days for the cut and 15 more for the deviation.
10. The repair and the removal of months push the same way: perp, fit, −0.106 → −0.109 (repair) → −0.112 (months out).
11. Closest to the line, none crosses it: map cold zone in fit (Holm 0.226 → 0.077, but 0.59 in selection), T49-Q5 in fit (0.148 → 0.096; 0.55 in selection).
12. **Gate passed first:** on the old tape the untouched programs return 52 of the 53 published tables byte by byte; the other differs only in a column of machine time.
13. Tests: 100 random cuts with garbage after T, none moves the past; a second program recounts 28 new figures and gets the 28; two runs from empty folders give the same bytes in the 83 tables.
14. T39 and TDIV not repeated, with the count of what moved under them (section 7).
15. Not read: `/datos/derivados/CAMBIO-CINTA.txt` (access denied to this session). The tape was recognised by its `_control` files and by the count of what changed.

Fit = 2020-01..2023-12, selection = 2024-01..2025-06, spent = from 2025-07 («tramo ya usado»: the look already taken, corrected; it decides nothing). CI 95 %, 10,000 block replicas, seed 32052, Holm per original family. All of it is done by the studies' own programs, taken from their commits (TBAL b1b8e69d, TDIS 16157670, `t52a` 962cef95, TCTX b3d86f46). `CAMBIOS.tsv` lists every line changed. «Effect, old» is the published one. n is written old → new when it moves. The tables below are filled in by `scripts/informe.py`; nothing in them is typed.

## 1. TBAL D1 · size of a «large order»
Effect = |ln(captured share / 10 %)| of the rule minus that of the weekly rule in force (V1). Negative = better. V0 fixed sizes, V2 daily on the ladder, V3 daily exact cut, V4 28 days, V5 with a volatility factor. n = coin-days; effective n = blocks of 30 days.

<!-- tabla D1 -->
| Contrast | Market, sample | n | eff. n (new) | Effect, old | Effect, new [95 % CI] | Net, new (bp) | Holm | Class |
|---|---|---|---|---|---|---|---|---|
| D1 · V0-V1 | perp, fit | 4,095 → 3,860 | 49 blocks | +0.958 | +0.994 [+0.652, +1.379] | - | 0.0010 | DESCRIPTOR |
| D1 · V2-V1 | perp, fit | 4,095 → 3,860 | 49 blocks | -0.022 | -0.023 [-0.031, -0.016] | - | 0.0010 | RUIDO |
| D1 · V3-V1 | perp, fit | 4,095 → 3,860 | 49 blocks | -0.106 | -0.112 [-0.126, -0.099] | - | 0.0010 | DESCRIPTOR |
| D1 · V4-V1 | perp, fit | 4,042 → 3,744 | 48 blocks | -0.069 | -0.080 [-0.098, -0.063] | - | 0.0010 | DESCRIPTOR |
| D1 · V5-V3 | perp, fit | 4,043 → 3,808 | 48 blocks | -0.002 | -0.002 [-0.004, -0.000] | - | 0.220 → 0.139 | RUIDO |
| D1 · V0-V1 | spot, fit | 4,123 → 3,681 | 49 blocks | +2.222 | +2.274 [+1.756, +2.836] | - | 0.0010 | DESCRIPTOR |
| D1 · V2-V1 | spot, fit | 4,123 → 3,681 | 49 blocks | -0.021 | -0.023 [-0.030, -0.016] | - | 0.0010 | DESCRIPTOR |
| D1 · V3-V1 | spot, fit | 4,123 → 3,681 | 49 blocks | -0.050 | -0.050 [-0.060, -0.040] | - | 0.0010 | DESCRIPTOR |
| D1 · V4-V1 | spot, fit | 4,076 → 3,592 | 49 blocks | -0.018 | -0.017 [-0.033, +0.001] | - | 0.073 → 0.139 | RUIDO |
| D1 · V5-V3 | spot, fit | 4,043 → 3,601 | 48 blocks | -0.000 | -0.000 [-0.001, +0.001] | - | 0.691 → 0.865 | RUIDO |
| D1 · V0-V1 | perp, sel. | 1,641 | 19 blocks | +0.626 | +0.626 [+0.569, +0.682] | - | 0.0010 | DESCRIPTOR |
| D1 · V2-V1 | perp, sel. | 1,641 | 19 blocks | -0.008 | -0.008 [-0.018, +0.000] | - | 0.229 → 0.230 | RUIDO |
| D1 · V3-V1 | perp, sel. | 1,641 | 19 blocks | -0.076 | -0.076 [-0.092, -0.061] | - | 0.0010 | DESCRIPTOR |
| D1 · V4-V1 | perp, sel. | 1,641 | 19 blocks | -0.063 | -0.063 [-0.079, -0.047] | - | 0.0010 | DESCRIPTOR |
| D1 · V5-V3 | perp, sel. | 1,641 | 19 blocks | +0.000 | +0.000 [-0.002, +0.003] | - | 1.000 | RUIDO |
| D1 · V0-V1 | spot, sel. | 1,641 | 19 blocks | +0.532 | +0.532 [+0.450, +0.614] | - | 0.0010 | DESCRIPTOR |
| D1 · V2-V1 | spot, sel. | 1,641 | 19 blocks | -0.017 | -0.017 [-0.025, -0.010] | - | 0.0010 | DESCRIPTOR |
| D1 · V3-V1 | spot, sel. | 1,641 | 19 blocks | -0.053 | -0.053 [-0.064, -0.043] | - | 0.0010 | DESCRIPTOR |
| D1 · V4-V1 | spot, sel. | 1,641 | 19 blocks | -0.041 | -0.041 [-0.057, -0.025] | - | 0.0010 | RUIDO |
| D1 · V5-V3 | spot, sel. | 1,641 | 19 blocks | +0.000 | +0.001 [-0.002, +0.003] | - | 1.000 | RUIDO |
| D1 · V3-V1 | perp, spent | 1,500 → 1,463 | 18 blocks | -0.069 | -0.069 [-0.084, -0.052] | - | 0.0002 | DESCRIPTOR |
| D1 · V3-V1 | spot, spent | 1,500 | 18 blocks | -0.044 | -0.044 [-0.060, -0.029] | - | 0.0002 | DESCRIPTOR |
<!-- fin -->

- Adopted rule: V3, as before. V5 still adds nothing.
- `completo` (repaired tape, no month removed) and `estricto` (the month out for the three coins) are EXPLORATORY and give the same picture: V3−V1 in fit, perp −0.109 and −0.112, spot −0.050 and −0.051.
- After a removed stretch the weekly rule keeps its last value until a Monday with seven valid days, as production does (`app/orderflow.py:1804`, «pocos_dias»).

## 2. T49 · passive whale
A1 to A6 are the main contrasts and the Q rows are the bank questions, each with its own Holm family. Effects in sigmas or in fractions, as in `tbalc/INFORME.md`. Net only where the contrast is a trade.

<!-- tabla T49 -->
| Contrast | Market, sample | n | eff. n (new) | Effect, old | Effect, new [95 % CI] | Net, new (bp) | Holm | Class |
|---|---|---|---|---|---|---|---|---|
| A1 · la zona aguanta - AZAR (proporcion) | perp, fit | 3,083 → 3,042 | 2,481 | +0.008 | +0.009 [-0.010, +0.029] | - | 1.000 | RUIDO |
| A2 · aguante con inventario >=50 % - <50 %, neto de AZAR | perp, fit | 2,432 → 2,405 | 2,405 | -0.039 | -0.017 [-0.063, +0.030] | - | 0.341 → 1.000 | RUIDO |
| A3 · magnitud 4 h - FLUJO igual (sigmas) | perp, fit | 3,879 → 3,815 | 1,014 | +0.080 | +0.081 [+0.008, +0.154] | - | 0.150 → 0.167 | RUIDO |
| A4m · magnitud 4 h - AZAR (sigmas) | perp, fit | 3,879 → 3,815 | 910 | +0.202 | +0.199 [+0.127, +0.273] | - | 0.001 | DESCRIPTOR |
| A5 · cambio de OI en contratos en la ventana - FLUJO igual (%) | perp, fit | 1,878 → 1,886 | 1,583 | -0.084 | -0.084 [-0.140, -0.027] | - | 0.013 → 0.034 | RUIDO |
| A1 · la zona aguanta - AZAR (proporcion) | spot, fit | 2,908 → 2,675 | 2,351 | +0.006 | +0.001 [-0.019, +0.021] | - | 1.000 | RUIDO |
| A2 · aguante con inventario >=50 % - <50 %, neto de AZAR | spot, fit | 2,326 → 2,137 | 1,686 | +0.059 | +0.065 [+0.001, +0.128] | - | 0.267 → 0.222 | RUIDO |
| A3 · magnitud 4 h - FLUJO igual (sigmas) | spot, fit | 3,674 → 3,367 | 971 | +0.009 | +0.013 [-0.064, +0.096] | - | 1.000 | RUIDO |
| A4m · magnitud 4 h - AZAR (sigmas) | spot, fit | 3,674 → 3,367 | 815 | +0.216 | +0.220 [+0.142, +0.303] | - | 0.001 | DESCRIPTOR |
| A1 · la zona aguanta - AZAR (proporcion) | perp, sel. | 1,001 | 863 | +0.002 | +0.007 [-0.027, +0.039] | - | 1.000 | RUIDO |
| A2 · aguante con inventario >=50 % - <50 %, neto de AZAR | perp, sel. | 833 | 789 | -0.013 | -0.008 [-0.123, +0.097] | - | 1.000 | RUIDO |
| A3 · magnitud 4 h - FLUJO igual (sigmas) | perp, sel. | 1,258 | 644 | +0.101 | +0.100 [+0.018, +0.184] | - | 0.128 → 0.129 | RUIDO |
| A4m · magnitud 4 h - AZAR (sigmas) | perp, sel. | 1,258 | 653 | +0.173 | +0.172 [+0.096, +0.251] | - | 0.001 | DESCRIPTOR |
| A5 · cambio de OI en contratos en la ventana - FLUJO igual (%) | perp, sel. | 1,256 | 1,036 | -0.024 | -0.024 [-0.069, +0.021] | - | 1.000 | RUIDO |
| A1 · la zona aguanta - AZAR (proporcion) | spot, sel. | 1,115 | 1,115 | +0.005 | +0.007 [-0.018, +0.032] | - | 1.000 | RUIDO |
| A2 · aguante con inventario >=50 % - <50 %, neto de AZAR | spot, sel. | 898 → 897 | 590 | -0.044 | -0.052 [-0.154, +0.054] | - | 1.000 | RUIDO |
| A3 · magnitud 4 h - FLUJO igual (sigmas) | spot, sel. | 1,400 | 614 | +0.046 | +0.046 [-0.037, +0.133] | - | 1.000 | RUIDO |
| A4m · magnitud 4 h - AZAR (sigmas) | spot, sel. | 1,400 | 538 | +0.182 | +0.181 [+0.096, +0.271] | - | 0.001 | DESCRIPTOR |
| A6 · BTC: el tamano repetido en compras vuelve en ventas mas que el del dia anterior (signo medio) | perp, fit | 4,236 → 4,317 | 1,950 | +0.140 | +0.139 [+0.096, +0.183] | - | 0.001 | DESCRIPTOR |
| A6 · BTC: el tamano repetido en compras vuelve en ventas mas que el del dia anterior (signo medio) | spot, fit | 776 | 192 | +0.285 | +0.285 [+0.156, +0.410] | - | 0.001 | DESCRIPTOR |
| A6 · BTC: el tamano repetido en compras vuelve en ventas mas que el del dia anterior (signo medio) | perp, sel. | 2,142 | 1,226 | +0.136 | +0.136 [+0.079, +0.189] | - | 0.001 | DESCRIPTOR |
| A6 · BTC: el tamano repetido en compras vuelve en ventas mas que el del dia anterior (signo medio) | spot, sel. | 1,160 | 516 | +0.143 | +0.143 [+0.066, +0.225] | - | 0.005 | DESCRIPTOR |
| T49-Q1 · efecto movido - calma (sigmas) | perp, fit | 1,009 → 1,062 | 1,043 | +0.081 | +0.034 [-0.086, +0.151] | - | 0.163 → 0.580 | RUIDO |
| T49-Q1 · efecto movido - calma (sigmas) | perp, sel. | 483 → 484 | 484 | +0.222 | +0.217 [+0.028, +0.409] | - | 0.073 → 0.078 | RUIDO |
| T49-Q2 · puntos por dia y activo: reales - flujo barajado | perp, fit | 3,918 → 3,870 | 542 | -11.56 | -11.71 [-12.48, -10.96] | - | 0.0005 | DESCRIPTOR |
| T49-Q2 · puntos por dia y activo: reales - flujo barajado | perp, sel. | 1,641 | 394 | -11.67 | -11.66 [-12.49, -10.84] | - | 0.0005 | DESCRIPTOR |
| T49-Q3 · puntos perdidos al callar una bolsa - los perdidos al encoger el flujo igual | perp, fit | 796 → 795 | 795 | -0.040 | -0.041 [-0.055, -0.026] | - | 0.0005 | DESCRIPTOR |
| T49-Q3 · puntos perdidos al callar una bolsa - los perdidos al encoger el flujo igual | perp, sel. | 1,323 | 1,323 | -0.050 | -0.050 [-0.061, -0.039] | - | 0.0005 | DESCRIPTOR |
| T49-Q4 · P(mitad repartida antes de +1 sigma) - AZAR | perp, fit | 2,400 → 2,321 | 604 | +0.035 | +0.035 [+0.001, +0.072] | - | 0.148 → 0.109 | RUIDO |
| T49-Q4 · P(mitad repartida antes de +1 sigma) - AZAR | perp, sel. | 774 | 409 | -0.000 | -0.001 [-0.039, +0.035] | - | 0.995 → 0.960 | RUIDO |
| T49-Q5 · fin de semana y madrugada - EE. UU. (diferencia de ln) | spot, fit | 10,747 → 9,576 | 105 blocks | +0.043 | +0.051 [+0.005, +0.098] | - | 0.148 → 0.096 | RUIDO |
| T49-Q5 · fin de semana y madrugada - EE. UU. (diferencia de ln) | spot, sel. | 4,327 → 4,326 | 40 blocks | -0.029 | -0.029 [-0.078, +0.024] | - | 0.533 → 0.546 | RUIDO |
<!-- fin -->

Net result of following the dot 4 h, perp (`T49_PREGUNTAS.tsv`): calm −15.0 bp in fit and −21.2 in selection; middle −2.8 and −15.2; moved −21.0 and +3.6 (gross +16.4 [−3.3, +35.9]). Spot, moved, selection: +6.8 net, against −11.2 in fit. No tercile pays in both samples.

## 3. T48 · liquidity map
T48 reads the volume of the Binance perpetual only, so no month leaves. It gains cases (about 5 % in fit) because the repaired tape has price in 31 days of BTC and 10 of ETH and SOL that were empty. It does not use the thresholds of D1; only sample map 4 (large orders) draws them.

<!-- tabla T48 -->
| Contrast | Market, sample | n | eff. n (new) | Effect, old | Effect, new [95 % CI] | Net, new (bp) | Holm | Class |
|---|---|---|---|---|---|---|---|---|
| C1 · la zona mas cargada aguanta - AZAR | perp, fit | 2,688 → 2,821 | 2,321 | +0.012 | +0.014 [-0.008, +0.036] | - | 0.318 → 0.216 | RUIDO |
| C2 · |retorno 4 h| desde el toque - AZAR (sigmas) | perp, fit | 2,697 → 2,832 | 1,280 | -0.107 | -0.097 [-0.162, -0.030] | - | 0.003 → 0.013 | RUIDO |
| C3 · la zona fria PASA - AZAR | perp, fit | 2,706 → 2,828 | 2,023 | +0.021 | +0.026 [+0.002, +0.051] | - | 0.226 → 0.077 | RUIDO |
| T48-Q1 · (ETH y SOL) - BTC | perp, fit | 1,744 → 1,795 | 1,531 | -0.000 | +0.012 [-0.033, +0.056] | - | 1.000 | RUIDO |
| T48-Q2 · se llena la zona: el movimiento de 24 h sigue 4 h mas - volumen repartido (sigmas) | perp, fit | 2,506 → 2,551 | 2,170 | +0.003 | +0.002 [-0.039, +0.045] | - | 1.000 | RUIDO |
| T48-Q3 · efecto con <= 24 h - efecto con 3-14 d | perp, fit | 752 → 806 | 526 | -0.034 | -0.029 [-0.127, +0.070] | - | 1.000 | RUIDO |
| T48-Q4 · resistencia: PASA - AZAR | perp, fit | 1,392 → 1,465 | 828 | -0.029 | -0.024 [-0.060, +0.012] | - | 0.541 → 0.759 | RUIDO |
| T48-Q5 · mapa de 1 d: cambia por un hueco de 120 min - por envejecer 120 min | perp, fit | 3,992 → 4,064 | 4,064 | -0.049 | -0.047 [-0.053, -0.041] | - | 0.0005 | DESCRIPTOR |
| C1 · la zona mas cargada aguanta - AZAR | perp, sel. | 1,107 → 1,110 | 709 | +0.004 | +0.006 [-0.034, +0.045] | - | 0.849 → 0.785 | RUIDO |
| C2 · |retorno 4 h| desde el toque - AZAR (sigmas) | perp, sel. | 1,112 → 1,115 | 369 | -0.064 | -0.061 [-0.161, +0.060] | - | 0.557 → 0.593 | RUIDO |
| C3 · la zona fria PASA - AZAR | perp, sel. | 1,152 → 1,155 | 696 | +0.029 | +0.026 [-0.013, +0.068] | - | 0.511 → 0.593 | RUIDO |
| T48-Q1 · (ETH y SOL) - BTC | perp, sel. | 714 → 717 | 504 | +0.056 | +0.068 [-0.014, +0.147] | - | 0.651 → 0.385 | RUIDO |
| T48-Q2 · se llena la zona: el movimiento de 24 h sigue 4 h mas - volumen repartido (sigmas) | perp, sel. | 1,033 → 1,035 | 399 | +0.018 | +0.017 [-0.076, +0.111] | - | 0.943 → 1.000 | RUIDO |
| T48-Q3 · efecto con <= 24 h - efecto con 3-14 d | perp, sel. | 301 → 303 | 219 | -0.052 | -0.063 [-0.193, +0.074] | - | 0.943 → 1.000 | RUIDO |
| T48-Q4 · resistencia: PASA - AZAR | perp, sel. | 544 → 545 | 291 | +0.041 | +0.028 [-0.036, +0.090] | - | 0.651 → 1.000 | RUIDO |
| T48-Q5 · mapa de 1 d: cambia por un hueco de 120 min - por envejecer 120 min | perp, sel. | 1,641 | 1,478 | -0.042 | -0.042 [-0.053, -0.032] | - | 0.0005 | DESCRIPTOR |
<!-- fin -->

T48-Q4 in fit still cannot rule out the resistance (hold minus random, CI −1.2 to +6.0 points; the limit set beforehand is 5). In selection it is ruled out (−9.0 to +3.6).

## 4. T52 and `t52a` · what changed, alerts
Whale = net flow of the top 0.1 % of executions of the Binance perpetual. Only the rows that move:

<!-- tabla T52 -->
| Contrast | Sample | n | eff. n | Effect, old | Effect, new [95 % CI] | Holm | Class |
|---|---|---|---|---|---|---|---|
| MAG_ballena · recorrido de 24 h, contra marcas con el mismo movimiento previo | fit | 676 → 680 | 335 → 345 | +0.319 | +0.303 [+0.188, +0.406] | 0.003 | RUIDO |
| DIR_ballena · retorno a 24 h desde el lado del aviso, contra la misma hora | fit | 676 → 680 | 335 → 345 | +0.120 | +0.113 [+0.009, +0.191] | 0.334 → 0.407 | RUIDO |
| MAG_salto_oi · recorrido de 24 h, contra marcas con el mismo movimiento previo | fit | 758 → 763 | 348 → 351 | +0.235 | +0.231 [+0.145, +0.322] | 0.003 | RUIDO |
| Q2a_4h · avisos bajistas: corto contra corto a la misma hora | fit | 4,721 → 4,731 | 4,002 → 4,005 | +0.011 | +0.011 [-0.023, +0.042] | 1.000 | RUIDO |
| Q2b_24h · avisos bajistas: corto contra corto a la misma hora | fit | 4,718 → 4,728 | 1,205 | +0.021 | +0.018 [-0.013, +0.046] | 0.602 → 0.989 | RUIDO |
| Q3_contradicciones · avisos de lado opuesto en 60 min, menos los del azar | fit | 99 | 812 → 813 | +1.720 | +1.729 [+1.161, +2.299] | 0.0006 | DESCRIPTOR |

The other 68 rows of the 74 are identical to the last printed digit.
<!-- fin -->

- Whale alerts, fit: BTC 365 → 364, ETH 361 → 360, SOL 293 → 299. Open interest jumps, BTC fit: 355 → 360. Selection: no change in any of the 57 rows.
- `t52a`: `SIGMA4H.tsv` identical, so `app/cambios_medido.json` of that branch stays valid. In its replica of the app, whale alerts in fit move by −3 to +12 (SOL 281 → 293, BTC 357 → 364). The distance to the study goes from 5.2 % at worst to 3.7 %.
- «tramo ya usado», the frozen question on contradictions: +2.30 per month and coin over chance [1.26, 3.42] (was +2.21 [1.20, 3.32]), n 54. Holm 0.0007 with the seven other published p values, unchanged: it holds.
- «tramo ya usado», SOL whale: 84 → 86 alerts. Per week, 1.13 over the whole stretch and about 1.25 over the weeks that have data (52 days are out).

## 5. TCTX · open interest from the tape, by the row that closes
With the repaired tape and the raw files (the «without» half) not one figure of the 27 tables moves: TCTX reads public candles and raw open interest. The «with» half reads, at each instant, the row of the tape that had closed. In fit and selection that is one reading (5 minutes) older than before; from 2026-07-21 it also removes the five minutes of future of the shifted label.

<!-- tabla TCTX -->
| Cell | Sample | n | eff. n | Raw files (old = new tape) | Tape, by the row that closes [95 % CI] | Holm | Class |
|---|---|---|---|---|---|---|---|
| T54-Q3 BTC | fit | 17 | 32 | -0.442 | -0.250 [-1.326, +0.889] | - | SIN CALIBRAR |
| T54-Q3 BTC | sel. | 3 | 14 | -0.619 | -0.791 [-1.628, -0.247] | - | SIN CALIBRAR |
| T54-Q4 BTC | fit | 103 | 103 | -0.603 | -0.530 [-1.168, +0.136] | 0.253 → 0.436 | RUIDO |
| T54-Q4 BTC | sel. | 46 | 45 | -0.538 | -0.500 [-1.199, +0.139] | - | RUIDO |
| T54-Q3 ETH | fit | 8 | 18 | -0.921 | -1.027 [-2.570, +0.003] | - | SIN CALIBRAR |
| T54-Q3 ETH | sel. | 1 | - | -0.199 | -0.208 [-, -] | - | SIN CALIBRAR |
| T54-Q3 SOL | fit | 8 | 18 | -0.451 | -0.025 [-1.021, +1.018] | - | SIN CALIBRAR |
| T54-Q3 SOL | sel. | 5 | 12 | +0.244 | +0.194 [-0.475, +0.664] | - | SIN CALIBRAR |
| T54-Q4 ETH | fit | 63 | 63 | -0.660 | -0.532 [-1.312, +0.287] | 0.823 → 1.000 | RUIDO |
| T54-Q4 ETH | sel. | 46 | 36 → 37 | -0.921 | -0.894 [-1.692, -0.048] | - | RUIDO |
| T54-Q4 SOL | fit | 61 | 52 → 53 | -0.687 | -0.539 [-2.090, +1.046] | 1.000 | RUIDO |
| T54-Q4 SOL | sel. | 46 | 46 | -0.790 | -0.727 [-1.467, -0.044] | - | RUIDO |
| T56-Q2 ETH | fit | 627 | 627 → 618 | -0.070 | -0.069 [-0.126, -0.013] | 0.018 → 0.031 | RUIDO |
| T56-Q2 ETH | sel. | 288 | 286 → 288 | -0.032 | -0.034 [-0.106, +0.042] | - | RUIDO |
| T56-Q5 SOL | fit | 477 → 476 | 435 → 476 | +0.193 | +0.181 [+0.124, +0.235] | 0.0005 | DESCRIPTOR |
| T56-Q5 SOL | sel. | 335 | 308 → 335 | +0.158 | +0.104 [+0.043, +0.162] | - | DESCRIPTOR |
| T56-Q5 SOL | spent | 219 → 212 | - | +0.205 | +0.179 [+0.081, +0.270] | - | DESCRIPTOR |
| T56-Q2 SOL | fit | 622 | 622 | -0.072 | -0.072 [-0.127, -0.019] | 0.028 → 0.039 | RUIDO |
| T56-Q2 SOL | sel. | 288 | 248 → 223 | -0.042 | -0.046 [-0.132, +0.052] | - | RUIDO |
| T56-Q5 ETH | fit | 174 | 123 → 122 | +0.103 | +0.092 [-0.037, +0.223] | 0.326 → 0.524 | RUIDO |
| T56-Q5 ETH | sel. | 213 | 213 | +0.230 | +0.216 [+0.131, +0.302] | - | RUIDO |
| B1 BTC cambio_oi_pct hora | fit | 1,095 | 36 | +0.027 | +0.026 [+0.020, +0.033] | 0.002 | DESCRIPTOR |
| B1 BTC cambio_oi_pct hora | sel. | 547 | 18 | +0.023 | +0.023 [+0.008, +0.035] | - | DESCRIPTOR |
| B1 BTC cambio_oi_pct hora | spent | 533 → 500 | - | -0.019 | -0.017 [-0.038, -0.000] | - | DESCRIPTOR |
| B1 BTC cambio_oi_pct dia | fit | 1,095 | 36 | -0.001 | -0.001 [-0.003, -0.000] | 0.112 → 0.060 | RUIDO |
| B1 BTC cambio_oi_pct dia | sel. | 547 | 18 | -0.002 | -0.002 [-0.004, -0.001] | - | RUIDO |
| B1 ETH cambio_oi_pct hora | fit | 365 | 12 | +0.020 | +0.021 [+0.012, +0.029] | 0.002 | DESCRIPTOR |
| B1 ETH cambio_oi_pct hora | sel. | 547 | 18 | +0.016 | +0.017 [+0.005, +0.029] | - | DESCRIPTOR |
| B1 ETH cambio_oi_pct hora | spent | 533 → 500 | - | +0.013 | +0.016 [+0.007, +0.024] | - | DESCRIPTOR |
| B1 ETH cambio_oi_pct dia | fit | 365 | 12 | -0.001 | -0.001 [-0.002, +0.000] | 0.242 → 0.208 | RUIDO |
| B1 ETH cambio_oi_pct dia | sel. | 547 | 18 | +0.000 | +0.000 [-0.001, +0.002] | - | RUIDO |
| B1 SOL cambio_oi_pct hora | fit | 365 | 12 | +0.015 | +0.014 [+0.008, +0.020] | 0.002 | RUIDO |
| B1 SOL cambio_oi_pct hora | sel. | 547 | 18 | +0.009 | +0.010 [-0.004, +0.023] | - | RUIDO |
| B1 SOL cambio_oi_pct dia | fit | 365 | 12 | -0.004 | -0.004 [-0.006, -0.002] | 0.002 | RUIDO |
| B1 SOL cambio_oi_pct dia | sel. | 547 | 18 | -0.004 | -0.004 [-0.006, -0.002] | - | RUIDO |

The other 40 cells of the 56 do not read the open interest and do not move.
<!-- fin -->

- The tape ends on 2026-11-12: in the spent stretch the hour profile has 500 days instead of 533. Those days are «sin dato»; the raw file was not used to fill them.
- T56-Q2 already waited 5 minutes. It reads the same instants from the tape and loses 15 falls with cascade of 1,323.
- T54-Q3 is still SIN CALIBRAR (17 pairs in fit, 3 in selection).

Sums of three exchanges, 2023, change in volume (only months that move; `SUMAS_TCTX.tsv` has the minutes and the USD):

<!-- tabla SUMAS -->
| Month | BTC spot | ETH spot | SOL spot | BTC perp | ETH perp | SOL perp |
|---|---|---|---|---|---|---|
| 2023-02 | -1.20 % | -1.39 % | 0 | 0 | 0 | 0 |
| 2023-03 | -8.37 % | -24.10 % | 0 | 0 | 0 | 0 |
| 2023-04 | -17.80 % | -36.40 % | 0 | 0 | 0 | 0 |
| 2023-05 | -32.70 % | -49.20 % | 0 | 0 | 0 | 0 |
| 2023-06 | -37.10 % | -61.70 % | 0 | 0 | 0 | 0 |
| 2023-07 | -28.50 % | -64.50 % | 0 | 0 | 0 | 0 |
| 2023-08 | -23.30 % | -49.70 % | -0.41 % | -0.62 % | -1.31 % | -0.29 % |
| 2023-09 | -14.50 % | -33.70 % | 0 | 0 | 0 | 0 |
| 2023-10 | -0.00 % | -0.03 % | 0 | 0 | 0 | 0 |
<!-- fin -->

The fall is minutes that leave the sum, not volume that was false: where the repaired tape has no Bybit datum the minute is now empty, and before it counted as measured. `meses_sin_dato.tsv` lists spot 2023-03..09 for BTC and ETH: if a study ever reads these sums, those seven months must leave whole.

## 6. Decision 5 · thresholds served by production
I searched `origin/main` 19ca909a (app, sql, config, harness, tools, static, docs, tests): nothing reads D1 (`d1_umbral`, `D1_NIVELES`, `BALLENA.md`, `tbalc`). Lo que se sirve sale de estos otros sitios (la primera lista traía tres; la completó la auditoría):

| Where | What it serves | From D1? |
|---|---|---|
| `config/orderflow.json` | fixed 1 M / 400 k / 150 k USD, measured live on 2026-10-17 | no |
| `app/orderflow.py:295` and `:1804` | weekly «grande» 10 % and «muy_grande» 2 %, from production's own histogram | no |
| `sql/schema.sql:3569` | start-up steps, used until the first full week | no |
| `app/config.py:36-44` | fijos por operación suelta: «ballena» 5 M / 1 M / 200 k USD y «grande» 1 M / 400 k / 150 k; los leen `app/ws_collector.py`, `app/scalp_collector.py`, `app/metrics.py` y `app/rutas/series.py:1344` | no |
| `app/ws_collector.py:105` | fijo: tramo medio desde 10 k USD | no |
| `app/orderflow.py:207` | suelo para guardar una orden: 250 k / 100 k / 37,5 k USD en futuros y 32 k / 23 k / 11 k en spot | no |
| `app/anatomia.py:50-51` | fijos de 100 k y 1 M USD para el flujo de operaciones grandes | no |
| `static/flujo/flujo-cinta.js:18` | filtro con el que arranca la cinta en pantalla: 200 k / 200 k / 50 k USD | no |

Aparte, y tampoco de D1: los de liquidaciones (`app/liq_canal_mudo.py:40` y `:50`, `static/flujo/flujo-liq.js:11`) y los tamaños para calcular el coste de una orden (`app/rutas/scalp.py:44` y `:90`, `app/signal_execution.py:41`).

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
| SOL whale flow, 2026-06-01 to about 07-23 | la cinta reparada no guarda el histograma de junio: a 592 minutos del 2 al 5 les faltan operaciones (628 de 720 horas completas) y sale el mes entero. La cinta de antes sí lo tenía: 32 puntos verdes y 3 avisos en SOL ese mes (recuento de la auditoría) | esos 4 días, nunca; los otros 26 están completos y volverían si la cinta guardara su histograma |
| Open interest of TCTX after 2026-11-12 | the tape ends there | when the tape grows |
| Liquidations around events | 11 events with real liquidations | about end of July 2027 (30 events) |
| Clean confirmation of anything here | nothing new was frozen; the `confirma.py` of each study keep their dates | see each study |

**An older hole to decide on:** Bybit perp has no 1 ms groups from 2021-12-07 to 2022-12-20 and is not in `meses_sin_dato.tsv`. D1 has always summed two exchanges there. Plan D knew it, so I left it as registered; it is about a quarter of the fit sample.

## 9. Tests
- **Gate.** `PUERTA.tsv`. D1 was rebuilt from the old tape: the order counts are equal and the USD agree to 2 parts in 10^15 with the stored `d1_hist.npz` (the order of the sum). The old arms of TDIS and TCTX used their stored bases, read only.
- **Garbage after T.** `scripts/basura.py`, 20 random T for each of D1, T49, T48, T52 and TCTX: everything known at T is identical, and the garbage does change what comes after.
- **Changed lines.** `tests/`: 6 passed; five with cases worked by hand (month mask, whale «no data» is not 0, open interest by the row that closes) and the garbage of D1. The other four garbage families were run with the same command the test calls, not through pytest.
- **Two runs from empty folders.** `DOS_CORRIDAS.tsv`: 83 of 83 tables identical in `nuevo` and `con` (in `FRECUENCIA.tsv` the column of machine time is left out).
- **Recount** by a program that imports nothing from the studies (`scripts/cuenta2.py`), figures chosen in the plan before seeing them. Its first version differed in 3 of the rows and both causes were its own: it did not ask the map touches for a random partner, as the T48 plan does (without that step both programs give 1,100 touches and 0.6173), and it closed the 24 h of the whale alert one minute early. Corrected, all agree:

<!-- tabla CUENTA2 -->
| Study | Figure | Study's program | Second count | Same |
|---|---|---|---|---|
| D1 | BTC spot, V3, ajuste: dias | 1233 | 1233 | yes |
| D1 | BTC spot, V3, ajuste: cuota media (%) | 9.85789 | 9.85789 | yes |
| D1 | spot, ajuste, V3-V1: dias-moneda | 3681 | 3681 | yes |
| D1 | spot, ajuste, V3-V1: efecto en L | -0.0504707 | -0.0504707 | yes |
| D1 | BTC perpetuo, U del 2026-11-12 (USD) | 2.36322e+06 | 2.36322e+06 | yes |
| T49 | Q2 spot, ajuste: dias-moneda | 3553 | 3553 | yes |
| T49 | Q2 spot, ajuste: puntos por dia y moneda | 1.03462 | 1.03462 | yes |
| T49 | Q5 fin de semana, seleccion: % de compra grande en minimos | 3.86202 | 3.86202 | yes |
| T49 | Q5 fin de semana, seleccion: % de compra grande fuera | 5.16782 | 5.16782 | yes |
| T48 | Q1 BTC, ajuste: veces que se resolvio (con pareja al azar) | 1026 | 1026 | yes |
| T48 | Q1 BTC, ajuste: parte que aguanta | 0.614035 | 0.614035 | yes |
| T52 | avisos de ballena, BTC, ajuste | 364 | 364 | yes |
| T52 | avisos de ballena, BTC, seleccion | 141 | 141 | yes |
| T52 | saltos de OI, BTC, ajuste | 360 | 360 | yes |
| T52 | saltos de OI, BTC, seleccion | 175 | 175 | yes |
| T52 | avisos de ballena, ETH, ajuste | 360 | 360 | yes |
| T52 | avisos de ballena, ETH, seleccion | 124 | 124 | yes |
| T52 | saltos de OI, ETH, ajuste | 244 | 244 | yes |
| T52 | saltos de OI, ETH, seleccion | 188 | 188 | yes |
| T52 | avisos de ballena, SOL, ajuste | 299 | 299 | yes |
| T52 | avisos de ballena, SOL, seleccion | 107 | 107 | yes |
| T52 | saltos de OI, SOL, ajuste | 232 | 232 | yes |
| T52 | saltos de OI, SOL, seleccion | 169 | 169 | yes |
| T52 | ballena, ajuste: retorno a 24 h desde el lado del aviso (sigmas) | 0.1146 | 0.114623 | yes |
| TCTX | T56-Q5 SOL: subidas juntas con OI | 2485 | 2485 | yes |
| TCTX | T56-Q5 SOL: subidas solas con OI | 1024 | 1024 | yes |
| TCTX | T56-Q5 SOL: parte de todas las horas en que cae el OI | 0.491 | 0.49102 | yes |
| TCTX | B1 BTC, OI por hora, seleccion: error que quita el perfil | 0.0229857 | 0.0229857 | yes |
<!-- fin -->

## 10. Differences from the registered plan
- The plan says SOL whale loses June 2026 and 168 hours. It loses 360 hours more, because the 30-day deviation of the alert needs 15 valid days. The rule is the study's own; the plan was incomplete.
- `c_tamanos.py` first ran before the file it weighs existed. The order was corrected in `corre.sh` and it ran again; nothing else depended on it.
- The first histogram count compared exact bytes and called float noise a changed day. It now uses a tolerance of 1e-9; no study reads it.
- `completo` shares the base of `nuevo`, so it isolates the removal of months and not the repair line by line.
