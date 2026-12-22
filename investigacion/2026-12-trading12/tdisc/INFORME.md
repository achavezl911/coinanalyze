# TDIS · size and tails (T53), funding by venue (T57), «what changed» feed (T52), trade log (T51)

What was found, most useful first. Fit = 2020-01..2023-12, selection = 2024-01..2025-06, «used» = 2025-07..2026-12-15 (one look, frozen items only).
1. **No entry came out of this: 0 CANDIDATA in 105 hypotheses** (9 of them void, see 9). No alert, context or level touch pays its costs beyond what luck explains (corrected after the audit: see the operator's notes at the end). Only 1 of the 105 could have come out CANDIDATA: 7 are net hypotheses and 6 of them have fewer than 30 separate cases.
2. **The tail panel works if it is built on forecast volatility, not on a frequency table.** P(move > 1 % in 1 h, > 2 % in 4 h, > 5 % in 1 d) beats the past frequency in fit, selection and used (Brier -0.025, -0.027, -0.018 in selection). The table «frequency by volatility tercile» says 49 % where 34 % is seen: do not show it.
3. **Two sigmas against you in 24 h is more common in a calm market than in a fast one**: 12.8 % against 6.7 % of simulated entries in selection. A reading in sigmas needs the tercile next to it.
4. **A stop behind a high-volume zone is touched as often as one at the same distance without a zone** (-0.0 points [-1.9, 2.8] in selection; +2.3 in fit). When it is touched, price goes on 0.09 daily sigmas less in the next hour. This held in the three samples.
5. **High funding: the carry (spot + short) paid +67 bp net in 7 days in fit and +28 in selection, but its 14 separate cases in selection are 7-day windows of only 3 episodes, and there are zero since July 2025.** SIN CALIBRAR. The short alone lost about 3 % per episode: the price rise ate the funding.
6. **The feed can stay below 8 alerts per week, coin and kind if every kind has hysteresis. The 1-min burst does not (8 to 17 per week) and is out.** The alerts inform; none has direction.
7. **Opposite alerts within the same hour happen more often than by chance** (10 per month and coin against 8.7). The largest group (45 % in fit) is the 1 h trend against a 1 h divergence: show both.
8. **Trade log: to tell two contexts apart by 25 bp per trade you need 960 to 1,700 trades in each.** The bot does not store the entry time or side in the trades table: that is the first fix.
9. One design error of mine, found while measuring: a grid that enters long and short at once cannot compare contexts that ignore the side. Corrected and re-registered (T51b).
10. No data: OKX funding (not one payment anywhere) and the quarterly basis (its capture entered main on 2026-12-22).

Everything about trades is «rejilla simulada» (simulated grid). No trade of the owner was used or asked for. Costs: 11 bp + 1 spread + 0.5 slippage + real funding; stress = 2 bp more.
CI 95 %, month blocks (quarter for 30 d), 10,000 replicas, seed 32052. Holm per family and sample. `n_ef` = cases that do not overlap. Fit / selection are written «a / b».

## T53 · tails and size

| what | n (n_ef) selection | effect over control, fit / selection | CI selection | Holm fit / sel. | used (1 look) | class |
|---|---|---|---|---|---|---|
| sigma model - past frequency, 1 h > 1 % (Brier) | 39,384 (13,128) | -0.054 / -0.018 | [-0.023, -0.014] | 0.0008 / 0.0008 | | DESCRIPTOR |
| same, 4 h > 2 % | 9,846 (3,282) | -0.055 / -0.020 | [-0.026, -0.014] | 0.0008 / 0.0008 | | DESCRIPTOR |
| same, 1 d > 5 % | 1,641 (547) | -0.045 / -0.018 | [-0.027, -0.009] | 0.0008 / 0.0008 | -0.048, holds | DESCRIPTOR |
| frequency by tercile - past frequency, 1 h / 4 h / 1 d | same | -0.030, -0.030, -0.028 / -0.002, -0.001, -0.006 | contain 0 except 1 d | 0.0008 / 0.89, 0.89, 0.16 | | RUIDO |
| hour-of-day profile - plain sigma, 1 h | same | +0.0001 / -0.0073 | [-0.0089, -0.0058] | 0.94 / 0.0008 | | RUIDO (rule) |
| same, 4 h | same | -0.0031 / -0.0073 | [-0.0101, -0.0046] | 0.15 / 0.0008 | | RUIDO (rule) |

Frozen model: sigma with the hour profile at 1 h and 4 h, plain sigma at 1 d (best mean Brier in fit). Against the past frequency it gives -0.025 / -0.027 / -0.018 in selection and
-0.043 / -0.046 / -0.048 in used. Reliability by tercile, said and seen:

| horizon, X | calm: selection | medium | fast | calm: used | medium | fast |
|---|---|---|---|---|---|---|
| 1 h, 1 % | 16.3 → 17.6 | 24.6 → 24.0 | 35.5 → 34.5 | 11.7 → 11.1 | 21.2 → 19.1 * | 31.8 → 31.7 |
| 4 h, 2 % | 16.9 → 20.0 * | 26.0 → 25.0 | 37.7 → 36.2 | 12.2 → 12.6 | 22.7 → 20.1 * | 34.4 → 32.3 * |
| 1 d, 5 % | 17.2 → 23.6 * | 26.4 → 26.1 | 38.8 → 39.4 | 11.5 → 12.0 | 22.7 → 23.7 | 36.9 → 34.5 * |

\* the CI of (seen - said) leaves out 0. The largest error in the used sample is 2.6 points; in selection, 6.4 points (calm, 1 d: it said too little).
At the high end (said over 70 % at 1 h) it overstates: said 75 / 84 / 94, seen 67 / 76 / 80. Label those «sin calibrar». At the low end it says too little: said 10 %, seen 11.8 / 12.7 / 14.9 % (1 h / 4 h / 1 d; n 9,562 / 2,141 / 395); BTC is right, SOL (10.9 said, 18.8 seen at 1 h, n 948) and ETH at 1 d (10.8 said, 19.6 seen, n 112) are not. Under 15 %, ETH and SOL are «sin calibrar» too.
Maximum move in 5, 15, 60, 240 and 1,440 min (p50, p90, p95, p99, in % and in sigmas, by coin and tercil): `tablas/T53_panel.tsv`; P(> 0.5 .. 10 %) with n: `T53_probabilidad.tsv`.

The size calculator is arithmetic, not a hypothesis (`scripts/calculadora.py`, tested by hand). It shows size, distance in sigmas at 1, 4 and 24 h, and the loss at the stop split into price,
fees, spread and slippage, and funding. Example with a made-up plan (68,000, stop 67,000, risk 5 USD, sigma 2 %): 311.57 USD, 1.47 % = 0.74 daily sigmas = 3.6 one-hour sigmas;
4.58 price + 0.34 fees + 0.05 spread and slippage + 0.03 funding. The automatic size change of T46 stays rejected and was not measured again.

| bank question | n (n_ef) selection | effect, fit / selection | CI selection | Holm | class |
|---|---|---|---|---|---|
| Q1a stop touched, behind a zone - without | 15,045 (547) | +2.3 / -0.0 points | [-1.9, 2.8] | 0.31 / 1 | RUIDO; the pre-written «makes no difference» (CI inside ±3) is met in selection, not in fit |
| Q1b how far beyond the stop in the next hour | 7,364 (547) | -0.084 / -0.086 sigma_d | [-0.103, -0.067] | 0.001 / 0.001 | DESCRIPTOR; used -0.076, holds |
| Q2a stop touched in a cascade, SOL - BTC | 6,548 (547) | -5.9 / -2.2 points | [-3.7, -0.8] | 0.001 / 0.022 | DESCRIPTOR, but used +0.3 [-1.1, 1.6]: **does not hold, do not show** |
| Q2a ETH - BTC | 6,544 (546) | -1.0 / +0.4 points | [-1.6, 2.4] | 0.64 / 1 | RUIDO |
| Q2b slippage proxy, ETH - BTC and SOL - BTC (share of the stop) | 3,913 / 3,852 | -0.008, -0.019 / +0.024, -0.021 | | 1, 1 / 0.02, 0.003 | RUIDO (sign or fit fails) |
| Q3a move of the next hour, futures-led - spot-led | 4,857 (3,583) | -0.06 / -0.04 one-hour sigmas | [-0.12, 0.04] | 0.45 / 1 | RUIDO |
| Q3b P(move > p95) | same | -1.0 / -0.4 points | [-1.9, 0.9] | 0.51 / 1 | RUIDO |
| Q4a P(2 sigmas against, 24 h), fast - calm | 8,172 (336) | -4.6 / -8.0 points | [-11.3, -5.2] | 0.005 / 0.001 | DESCRIPTOR; used -4.5, holds |
| Q4b same, 4 h | 8,172 (2,016) | -1.2 / -2.5 points | [-3.9, -1.2] | 0.51 / 0.006 | RUIDO (fit fails) |
| Q5a entry split in three - whole entry, at the 24 h low | 988 (303) | 0.000 / +0.030 R | [-0.008, 0.071] | 1 / 0.77 | RUIDO; both plans lose: -0.165 R whole, -0.135 R split |
| Q5b same, against any other hour | 988 | -0.005 / +0.032 R | [-0.007, 0.075] | 1 / 0.77 | RUIDO |

- Q1b stays after matching, exploratory, by how fast price arrived and by age: -0.083 / -0.064. It describes what happens after you are out; it does not reduce the loss at the stop.
- Q2: share of touched stops that fell in a cascade, selection: BTC 13.5 %, ETH 13.8 %, SOL 9.6 %; more for longs than for shorts (17 against 10 in BTC). «Cascade» is a sharp fall of open
  interest. Exploratory check against our own liquidations (2026-11-19..12-14): in those marks liquidations are 16 to 53 times the usual median, but they catch only 11 to 20 % of the
  biggest 1 % of liquidation spikes. It is a rough proxy.
- Q3: raw figures do differ (p95 of BTC 2.46 % spot-led and 2.60 % futures-led in fit). The difference goes away once the move of the previous hour is matched.
- Q4: table by tercile, coin and age (1, 4, 12, 24, 72 h) with p50, p80, p95 and p99: `T53_Q4.tsv`.

## T57 · funding by venue and carry

Facts (`T57_hechos.tsv`): every payment put in % per 8 h with its real interval. The interval was not 8 h only in SOL in 2022 (9 % of Binance payments, 33 % of Bybit).

| yearly average, % per year | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (Binance to 11-30, Bybit to 12-15) |
|---|---|---|---|---|---|---|
| BTC Binance / Bybit | 30.6 / 38.3 | 4.2 / 2.9 | 7.9 / 8.9 | 11.9 / 12.0 | 5.1 / 5.1 | 3.4 / 2.8 |
| ETH Binance / Bybit | 37.5 / 43.0 | 0.8 / 1.9 | 8.3 / 8.6 | 13.0 / 12.5 | 4.9 / 4.8 | 2.2 / 2.4 |
| SOL Binance / Bybit | 28.6 / 36.6 | -106 / -93 | 1.3 / 4.5 | 13.6 / 14.0 | 0.4 / 1.9 | -0.3 / 0.2 |

Since 2023 the two venues pay almost the same on average (SOL apart by up to 3 points a year); payment by payment they differ by 0.003 to 0.006 % per 8 h and have the opposite sign 10 to 25 % of the time (`T57_diferencia.tsv`).
The years 2025 and 2026 include the used sample: these are descriptive averages, with no hypothesis on them.

| rule | n (n_ef) fit / selection | net bp of one leg, fit / selection | CI selection | against other payments | class |
|---|---|---|---|---|---|
| spot + short, 3-day funding ≥ 0.02 % per 8 h, 7 d | 2,237 (63) / 479 (14) | +67.2 / +28.5 (stress +65.2 / +26.5) | [0.6, 44.1] | +78.9 / +43.8 | SIN CALIBRAR; used: 0 cases |
| same, 30 d | 2,195 (20) / 479 (4) | +333.7 / +159.9 | [45.8, 198.3] | +228 / +107 | SIN CALIBRAR |
| short where funding is higher, long where lower, 7 d | 1,961 (104) / 236 (18) | +4.0 / -11.9 | [-17.5, -7.3] | +23.8 / +9.8 | SIN CALIBRAR; net loss in selection |

Costs: 33 bp for the two legs in and out; 24 bp for the cross-venue one (its basis between venues is not included: no 1-min Bybit price here). Capital: spot in full plus 1/3 for the short (3x). On that
capital the 7 d rule is 26 % a year in fit and 11 % in selection, only while the rule is on. In 16 % / 7 % of those windows price rose 28 % or more: the 3x short needs more margin or is closed.
With any other payment the same carry loses 36 / 20 bp in 7 d: with normal funding it does not cover its costs.

| bank question | n (n_ef) selection | effect, fit / selection | CI selection | Holm | class |
|---|---|---|---|---|---|
| Q1a prior 7-day low holds 72 h, high funding - normal | 11 (8) | +21.8 / -26.2 points | [-71, 18] | - | SIN CALIBRAR |
| Q1b same, negative funding | 94 (48) | +7.6 / +3.0 points | [-3.7, 11.7] | 0.94 / 1 | RUIDO |
| Q2 missing venue: use the other - repeat its last payment (error, bp per 8 h) | 9,846 (1,641) | +0.07 / +0.01 | [-0.01, 0.03] | 1 / 1 | RUIDO |
| Q3 venue spread high - not high, later 24 h move | 962 (316) | +0.08 / +0.13 sigma_d | [0.01, 0.23] | 0.74 / 0.15 | RUIDO; by tercile 0.02, 0.15, 0.16, none passes |
| Q4a short alone after extreme funding, net | 42 (11) | -307 / -359 bp | [-797, 229] | - | SIN CALIBRAR |
| Q4b short + spot, net | 42 (11) | +40 / +26 bp | [-3, 54] | - | SIN CALIBRAR |
| Q5a open interest in contracts while funding is negative | 691 (490) | -0.01 / -0.46 % in 8 h | [-0.73, -0.16] | 1 / 0.013 | RUIDO (fit fails) |
| Q5b aggressive flow | 691 (490) | -0.0005 / -0.0036 | [-0.008, -0.001] | 1 / 0.25 | RUIDO |

- Q1 duration until funding is back at its median (Kaplan-Meier, median hours, fit / selection): high, Binance 80 / 200 and Bybit 64 / 160; negative, Binance 40 / 88 and Bybit 32 / 40. Many are censored:
  `T57_Q1_duracion.tsv`.
- Q2: only two venues have history, so one of two was dropped, not one of three. Using the other venue misses by 0.24 bp per 8 h when the level is 1.0, and gets the sign wrong 8 % of the time.
- Q4: funding collected 65 / 56 bp per episode. The price result of the short alone has a p5 of -34 % / -21 %.
- Predicted funding, exploratory, 312 payments of 2026-08-18..12-15 (used sample): one hour before, it misses by 0.0008 % (BTC) to 0.0011 % (SOL) per 8 h; repeating the last payment misses by 0.0026 to 0.0046 %.
  At seven hours it is barely better than repeating (`T57_previsto.tsv`).

## T52 · «what changed»

A change = a state with hysteresis moves to another state and stays long enough to be confirmed; the notice is dated at the minute in which it was confirmed. Definitions in `preregistro/T52.md`; code in
`scripts/cambios.py`, checked equal to `app/rafagas.py:69-117`, `app/scalp_logic.py:941` and `app/scalp_logic.py:6167`.

| kind | alerts per week, BTC / ETH / SOL, selection | later 24 h move against control (sigma_d), fit / selection | direction, fit / selection | class |
|---|---|---|---|---|
| burst, 1 min | 14.4 / 14.1 / 8.0 (17.3 in fit) | not tested | not tested | **discarded: above 10** |
| 1 h, 4 h, 1 d trend turn | 6.3, 1.6, 0.3 / 6.1, 1.5, 0.3 / 5.7, 1.7, 0.2 | -0.01, -0.06, -0.14 / +0.03, 0.00, -0.24 | -0.03, 0.00, 0.01 / -0.01, 0.04, -0.01 | RUIDO |
| whale flow, 1 h net above p99.9 | 1.8 / 1.6 / 1.4 | **+0.32** / +0.21 [0.04, 0.39] | +0.12 / +0.07 | RUIDO (Holm 0.003 / 0.38) |
| open interest jump | 2.2 / 2.4 / 2.2 | **+0.23** / +0.10 [0.01, 0.19] | no side | RUIDO (Holm 0.003 / 0.66) |
| passive flow 1 h, 4 h | 4.6, 0.5 / 4.4, 0.3 / 2.7, 0.2 | +0.04, -0.06 / +0.06, +0.10 | +0.02, -0.10 / +0.05, +0.12 | RUIDO |
| passive flow 8 h | 0.1 / 0.1 / 0 | - | - | SIN CALIBRAR (n_ef 5 / 13) |
| divergence 1 h, 4 h | 4.1, 0.9 / 4.6, 1.3 / 5.3, 1.4 | -0.04, -0.04 / -0.07, -0.10 | **+0.09**, +0.04 / +0.06, -0.02 | RUIDO (1 h: Holm 0.024 / 1) |
| who pushes (spot or futures) | 6.0 / 6.0 / 7.2 | +0.04 / +0.01 | no side | RUIDO |
| volatility regime | 1.8 / 1.5 / 2.1 | -0.10 / -0.01 | no side | RUIDO |
| enters a range | 3.8 / 3.7 / 4.5 | -0.07 / **-0.14** [-0.18, -0.09] | no side | RUIDO (Holm 0.07 / 0.003) |
| leaves the range | 3.8 / 3.7 / 4.5 | +0.02 / -0.04 | 0.00 / +0.02 | RUIDO |
| funding changes sign, Binance, Bybit | 1.8, 2.8 / 1.6, 2.8 / 3.8, 3.4 | -0.01, -0.05 / -0.11, -0.14 | no side | RUIDO |
| extreme funding, Binance, Bybit | 0.3, 0.5 / 0.2, 0.6 / 0.4, 0.7 | +0.07, +0.04 / -0.10, -0.17 | no side | RUIDO |
| data gap (order flow, 5 min) | 1.3 per venue; Deribit 2.4 | - | - | fact, 2026-11-19..12-15 |

In the used sample every kept kind stays below 8 per week and coin (`CONFIRMA_usado_frecuencia.tsv`). Worst week in 20: «who pushes» reaches 12 or 13, passive 1 h in SOL 21 (fit): the feed also needs a cap.
Net results were not computed as trades for each kind because none has direction in both samples. The one that was traded is Q5.

| bank question | n (n_ef) selection | effect, fit / selection | CI selection | Holm | class |
|---|---|---|---|---|---|
| Q1 bullish burst fails (1 sigma of 4 h against before for) - long at any hour | 1,391 (799) | +4.5 / +3.4 points | [0.1, 6.8] | - | EXPLORATORIO |
| Q2a bearish alerts, short 4 h later - any hour | 3,176 (1,627) | +0.011 / +0.034 sigmas | [0.002, 0.065] | 1 / 0.21 | RUIDO |
| Q2b same, 24 h | 3,172 (468) | +0.021 / +0.032 | [-0.003, 0.063] | 0.60 / 0.26 | RUIDO |
| Q3 opposite alerts within 60 min - chance, per month and coin | 54 months, 554 | +1.7 / +1.5 | [0.6, 2.5] | 0.0006 / 0.007 | DESCRIPTOR; used +2.2, holds |
| Q4 hours the second change of leader lasts - first | 973 (444) | -0.5 / -1.5 h | [-3.9, 1.3] | 1 / 0.84 | RUIDO |
| Q5a accumulation notice inside a range, long, net | 255 (140) | -26.9 / -24.3 bp | [-42.3, -5.8] | 0.39 / 0.07 | RUIDO, negative |
| Q5b same - any other hour of that range | 255 | +4.3 / -5.4 bp | [-16.0, 5.8] | 1 / 0.84 | RUIDO |
| Q5c, Q5d 4 h notice alone | 36 (30); fit 18 (17) | -80 / -27 bp; -30 / -9 bp | | - | SIN CALIBRAR |

- Q1, exploratory: 29.5 % / 29.6 % of the bursts failed, 30.3 % / 30.8 % worked and the rest did neither. Compared with any hour, they fail more in US hours (+8.2 / +8.3 points) and in the medium tercile (+8.0 / +6.3).
  «A datum was missing» happened 24 times in fit (before open interest existed) and never in selection: not measurable. Bursts are computed on Binance only, so there is no split by venue.
- Q3: 362 of 812 opposite pairs in fit are 1 h trend against 1 h divergence, 4 times chance: a bearish divergence needs a new high, and a new high is what an up trend is made of.

## T51 · trade log, on the simulated grid

Every hour, long and short, three coins, T46 barriers (0.86, 0.67 and 0.46 daily sigmas), 24 h. On average an entry nets -12.6 / -12.5 bp: the cost. 137,626 entries in fit, 78,630 in selection.

| context at entry, net bp | n (n_ef) selection | fit / selection | CI selection | Holm | class |
|---|---|---|---|---|---|
| with the 4 h trend - against | 39,315 (547) | -8.5 / -4.7 | [-20.7, 8.6] | 0.61 / 1 | RUIDO |
| with who pushes - against | 24,293 (542) | +6.3 / +0.0 | [-8.1, 7.0] | 0.66 / 1 | RUIDO |
| fast - calm, entering with the trend | 16,344 (241) | +15.3 / +14.6 | [-6.0, 33.2] | 0.66 / 0.48 | RUIDO |
| inside a range - outside, with the trend | 14,241 (413) | -5.9 / -13.4 | [-26.5, 0.2] | 0.66 / 0.20 | RUIDO |
| volatility, range, hours, time stop with both sides at once (9 contrasts) | | 0 by construction | | - | SIN INFORMACION |

Trades per cell to see a difference with 80 % power (5 %, two sides), with the spread seen in each cell, fit / selection: 12.5 bp, 6,030 to 6,721 / 3,838 to 4,184; 25 bp, 1,508 to 1,681 / 960 to 1,046;
50 bp, 377 to 421 / 240 to 262 (`T51_potencia.tsv`). These treat trades as independent; trades that overlap count less.

| bank question | n (n_ef) selection | effect, fit / selection | CI selection | Holm | class |
|---|---|---|---|---|---|
| Q1a second touch of a support - first, net | 321 (146) | +7.0 / -9.9 bp | [-30.9, 8.2] | 1 / 1 | RUIDO |
| Q1b first touch, real level - fake level | 748 (216) | -10.8 / -20.0 bp | [-33.0, -5.0] | 0.64 / 0.053 | RUIDO |
| Q1c second touch, real - fake | 320 (146) | -6.1 / -13.6 bp | [-38.1, 9.2] | 1 / 1 | RUIDO |
| Q2a, Q2b with the trend: early morning - US hours; weekend - US hours | 7,020 (390); 11,232 (156) | +5.2, -6.9 / +2.8, +2.2 bp | [-7.3, 14.0]; [-17.8, 19.7] | all 1 | RUIDO |
| Q2 worst point against (MAE), same pairs | 14,040; 22,464 | +0.013, -0.011 / +0.004, -0.028 sigma_d | [-0.003, 0.010]; [-0.039, -0.018] | 0.001, 0.055 / 1, 0.001 | RUIDO (each fails in one sample) |
| Q4 spot-led and calm - futures-led and fast | 2,931 (225) | -5.1 / +0.0 bp | [-19.6, 25.7] | 1 / 1 | RUIDO |
| Q5 inside a range, back to the centre: close at 4 h - do not | 7,497 (161) | -7.4 / +14.3 bp | [5.6, 23.0] | 1 / 0.012 | RUIDO: opposite sign |
| same at 8, 12, 24, 48 h | same | -6.3, -3.4, -0.3, -0.6 / +10.0, +7.9, +4.8, +0.5 | | 1 / 0.20 to 1 | RUIDO |

- Q1: longs at a support lose in the four cells: first touch -29.8 / -30.0 bp, second -18.2 / -36.3 bp.
- Q3, one week of the production sample (2026-12-07T15:00Z..12-14T14:25Z, 10,045 minutes per coin): 0.19 % BTC, 0.30 % ETH and 0.22 % SOL of the minutes had at least one field absent or old. That week had no
  outage; from 11-19 to 12-15, 3.4 % of the minutes of every venue are missing (mostly the power cut of 12-04T23:19Z..12-05T15:50Z). The final order-flow minute is written 70 s after it closes and the book 3 s after.
- Q4 table, net bp in selection: spot and calm -6.6 (n 2,931), spot and fast -19.2 (5,615), futures and calm -1.5 (3,293), futures and fast -21.1 (4,821). For 25 bp: 1,790 / 1,020 trades per cell; for 50 bp: 448 / 255.
- Real trades: `scripts/sql/operaciones.sql`, read-only, aggregates of 5 or more trades. It rebuilds the 4 h trend with the same rule. Its volatility tercile is a substitute made with 4 h candles: same tercile as this report 67 to 69 %
  of the time, opposite 3 %. Tested on a scratch database with invented trades (`tests/test_sql.py`); not run on production.

## What could not be measured, why, and from when

| what | why | from when |
|---|---|---|
| OKX funding | no payment in the files or in our capture | from the day it is captured; 30 separate weeks after that |
| perpetual - quarterly basis | the capture (`app/derivados.py:460-560`, L68) entered main at 2026-12-22T04:15Z; no quarterly row in the inputs, which end on 12-15 | first row: ask production, `SELECT min(ts) FROM derivados_vivo WHERE symbol NOT IN ('BTC','ETH','SOL')`. First expiry 2026-12-25T08:00Z. Level and range: a month later. Against funding with 30 separate weeks: about 2027-07-20 |
| carry rule | 14 separate windows (3 episodes) in selection, 0 since 2025-07 | when it reaches 30 windows from at least 10 episodes; `confirma.py` checks the count twice a year from 2028-01-01 |
| the owner's trades by context | they are not here; the bot leaves entry time and side empty (`app/bot/servicio.py:1204`) | aggregate SQL now, for trades the bot evaluated; full context from the day it is stored |
| worst point against (MAE) of past real trades | 1-min candles live 14 days in production | from the day it is computed at the close of each trade |
| spot after 2026-11-12, cross-venue price basis | not in the public files used | with our own capture |
| real slippage at a stop | there is no fill data; a one-minute proxy was used | with the bot's fills |

Capture holes, order flow, all venues, beyond the ones in the brief: 11-23T14:01..15:40Z, 12-01T10:02..10:12Z, 12-04T22:45..23:00Z and 12-05T17:27..18:58Z. Deribit also on 11-20 and 11-27. Liquidation events: 11-13T15:55..17:56Z.

## Method notes

- **No look-ahead.** `tests/test_r1.py` and `tests/test_t51.py` cut the data at 20 random T and recompute: all alerts, forecasts, touches and context up to T are identical. A random T rarely falls next to a notice, so there is a harder cut too:
  T = the minute of the notice itself, 6 notices of each kind, which must already be there. A notice known at the close of minute i-1 enters at the open of i.
- **Pre-registration.** `PREREGISTROS.tsv` (sha256 and UTC), committed before each first result. Three deviations: T51b (above); T52-Q1 repeated because entries without a volatility forecast counted as «did not fail»; data gaps
  measured from 11-19 and not 10-17, because before that date the coverage table keeps only odd rows. T51-Q3 also changed twice: once before measuring (its source) and once after, because `libro_cobertura` deletes complete minutes after
  3 days and a first reading gave a false 57 %.
- **Confirmation.** `scripts/confirma.py` with `preregistro/CONGELADO.md`: eight frozen items, data from 2026-12-23T00:00Z, read once on 2027-07-01 (tails) and 2028-01-01 (rest). It refuses before the date.
- **The used sample** was looked at once: six of eight hold, SOL's cascades do not, the carry had no cases. Other studies had already spent it: a warning, not a proof.
- Not measured again: direction at 15 to 60 min from flow, open interest or funding (excluded, already found not to pay in consultation #32), and the automatic size by volatility (T46, in
  `investigacion/2026-12-revision/NEGATIVOS.md`).
- **Repeated from the raw files.** `scripts/COMANDOS.sh` was run again whole, in another folder: the 53 data files and 50 of the 51 tables came out identical byte for byte; the other table is `X_tiempo.tsv`, which holds run times. The used look
  was not repeated.
- **Second count.** Three figures were counted again with other code, straight from the raw files and without the shared modules (`scripts/segunda_colas.py`, `scripts/segunda_carry.py`): Brier of the 1 h tail in selection (-0.0180,
  n 39,384) and Q4a at 24 h in selection (-0.080, n 8,172) are identical; the 7-day carry is identical in selection (+28.5, n 479) and +67.2 with n 2,247 instead of 2,237 in fit, because the short code does not reject old prices.
- Data oddities seen and left in: the spot market shows zero volume while the venue was stopped (12 stops of 90 to 354 min in 2020-21, one of 152 min on 2023-03-24); open interest repeats the same value for 12 h once in BTC. Zero open
  interest is treated as missing.
- Limits: three coins that move together, so `n_ef` is what counts; Binance price only; slippage is assumed, not seen; the Holm rule asks for both samples, so an effect of one regime only is called RUIDO.

## Operator's notes after the audit (2026-12-22)
- **Alerts traded by the auditor:** 11 kinds with a side, 6 exits each. 5 of the 66 cells are net positive in both samples (whales 72 h +82 [24, 137] and +5 [-79, 82] bp; whales 8 h +12 and +14; burst 48 h +0.6 and +6), and in selection every one of those intervals contains 0.
- **What the study could not see:** a planted edge needs a median of 18 to 36 bp in most T51 contexts and about 33 to 92 bp for the 1 h trend, 1 h divergence and whale alerts. One that just pays the 12.5 bp would be missed.
- **Carry:** selection is 3 episodes; without the best two it gives -1.1 bp. The count that opens its reading is in episodes too: 30 windows from at least 10 episodes (REGLA-DATO-FUTURO.md, section 6).
- **Counts overlap:** 15,045 zone cases are 547 separate, 7,020 entries are 390.
- **Repeated and empty days of the tape were not left out.** Only the whale alerts read them: fit effect 0.319 -> 0.296, selection and classes equal.
- **The bot:** the columns `lado` and `abierta` are not written (`app/bot/servicio.py:1204`), but side and opening time can be recovered from `bot_evaluacion` for the trades it evaluated.
- **scripts/calculadora.py is not ready for a screen:** no warning when liquidation comes before the stop, unknown funding still adds up to the full risk, a stop on the wrong side turns the trade round, and NaN is answered.
