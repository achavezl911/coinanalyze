# TCONF-F: the wrapper of the future reading, over the study repeated on the repaired tape

1. **The wrapper is finished and every long test passes** (`../tconf/tablas/PRUEBAS.tsv`: 122 rows, 0 FALLA). Clean, it gives the same verdicts and figures as `confirma.py` alone: 30 of 30 cells in 2027 and 4 of 4 in 2028. With each kind of hole, and with all of them together, it gives the figures counted by hand.
2. **34 cells wait for new days:** 30 on 2027-09-24 and 4 on 2028-12-24. Nothing after 2026-11-12 was measured, and no class was given or taken away.
3. **Needs a decision: the month rule leaves two frozen cells without a valid fit.** Applied to 2023, C9 (ETH 15 min) keeps 27 weeks and C10 (ETH 1 h) 23, under the minimum of 30. That is the reason C11 and C12 left. Both stay frozen for now: the amendment, written before measuring, neither gives nor removes classes.
4. **The derived tape carries the early open-interest label too.** From 2026-07-21 to 2026-11-12 its open interest equals the bad copy in 99,016 of 99,016 comparable readings and the republished files in 0. The study reads open interest from the tape, so downloading the daily files again does not cure it. No frozen cell reads those days.
5. **Your base is rebuilt from one copy**, 357 files downloaded again. All 2,592 readings of 11-13 to 11-15 change, and 99,071 more since 07-21. **Frozen cells that change: 0 of 34.**
6. **Your two rules are in the study's code**, with a new freeze, before any reading. The month rule moves nothing in the selection or in the used sample; in the 2023 fit it touches 9 of 19 cells. The open-interest rule recovers BTC 19, ETH 9 and SOL 140 readings, as the audit said.
7. **The rehearsal gives REP-1's figure in 32 of 34 cells, C24 included (-4.79).** C35 and C36 move by 0.06 and 0.21 points because the random placebo is drawn again; not one zone of the selection changed.
8. **The two FALLA rows are gone.** The fault was in the test, as the former session said. With a two-hour hole `confirma.py` alone reads the bad day (61 days instead of 60) and the wrapper does not.
9. **The 2028 scenarios had never finished.** The test itself crashed after about 20 minutes: its leak detector looked at the 21st cell of a reading that has 4. Fixed in the test; the wrapper did not change.
10. **`cinta.py:77` is now guarded:** without that line, or with it one day late, a test goes red.

## The nine cells the month rule would touch

Fit 2023; points of futures share over 50 [95 % CI]. This is exploratory: it was asked for and decides nothing. The selection (2024-01 to 2025-06) and the used sample lose no month in any of the 19 cells. Net does not apply: these cells explain a candle, they predict nothing.

| Cell | n before → with the rule | Weeks | Effect before | Effect with the rule | Read with 30 weeks? |
|---|---|---|---|---|---|
| C3 BTC 15m | 25,183 → 22,213 | 53 → 41 | +14.2 [12.6; 16.0] | +13.8 [12.1; 15.8] | yes |
| C4 BTC 1h | 6,102 → 5,548 | 53 → 41 | +15.1 [12.9; 17.5] | +14.3 [12.0; 16.5] | yes |
| C5 BTC 4h | 1,421 → 1,340 | 51 → 41 | +16.4 [12.9; 19.9] | +16.3 [12.6; 19.9] | yes |
| C6 BTC 1d | 221 → 186 | 43 → 31 | +17.2 [9.5; 24.8] | +19.4 [11.3; 27.5] | yes, by one week |
| C8 ETH 5m | 73,145 → 59,611 | 53 → 37 | +23.4 [21.3; 25.8] | +23.2 [20.9; 25.9] | yes |
| **C9 ETH 15m** | 20,691 → 16,190 | 53 → 27 | +20.5 [18.0; 23.8] | +17.9 [16.1; 19.7] | **no** |
| **C10 ETH 1h** | 4,647 → 3,592 | 53 → 23 | +16.3 [13.4; 20.0] | +13.8 [11.3; 16.8] | **no** |
| (C11) ETH 4h | 1,043 → 892 | 41 → 23 | no figure | +11.8 [8.2; 15.3] | no |
| (C12) ETH 1d | 164 → 148 | 29 → 23 | no figure | +20.9 [12.7; 31.3] | no |

ETH 4 h gives 61.8 with 23 weeks, the figure the audit announced. C20 (E4) loses no month. Full table: `tablas/REGLA_MES.tsv`. Class: no cell changes class here.

## The open-interest rule

| Coin | Binance readings recovered | Of them in 2021-2022 / selection / 2026 | Bybit, all in 2021 | Funding payments recovered |
|---|---|---|---|---|
| BTC | 19 | 13 / 0 / 6 | 1,398 | 0 |
| ETH | 9 | 3 / 0 / 6 | 385 | 0 |
| SOL | 140 | 3 / 0 / 137 | 216 | 1 |

- The audit counted Binance only; the rule as written also covers Bybit, and I applied it to both. No recovered reading is 0.
- "As with funding" was not true in the study's `base.py`, only in REP-1's own loader. I made it true. It adds one payment, in SOL, and no frozen cell reads funding.
- Effect on the zone cells, selection, three bases:

| Cell | Published (old tape) | Repaired tape, without the rule | Repaired tape, with the rule |
|---|---|---|---|
| C35 (n 6,872, n_ef 429) | -3.00 [-5.18; -0.70] | -3.09 [-5.34; -0.76] | -2.94 [-5.11; -0.65] |
| C36 (n 6,872, n_ef 429) | -3.56 [-5.36; -1.37] | -3.33 [-5.30; -1.16] | -3.35 [-5.05; -1.47] |

The raw rate is 62.0 in the three. Ten BTC zones of 14,566 differ in the fit at each step and none in the selection. The study draws its placebos in sequence through coins and samples, so a few different zones in the fit hand other random numbers to the selection. The published figure is the first column; REP-1 did not repeat these two
cells, so there is no newer one to return.

## Point 0.3, line by line

| Line | Held? |
|---|---|
| `estudio/tfluc.json:27` new hash e0ba34d4, C11 and C12 out, the other 15 hashes stay | Yes, with `estudio.py sella`. Later the amendment moved three more: `base.py`, `empuje.py`, `e.py` |
| `test_lectura.py:59` 32 → 30, `:186` C16 and C17, `:195` 30 → 28 | Yes |
| `compara.py:1`, `mutantes.py:18` | Yes |
| `DISENO.md:11` and `:26`, `HIPOTESIS.tsv:2`, `RESPUESTAS.md:16` and `:61` | Yes |
| `PROTOCOLO.md:33` as an amendment | Yes: added at the end, the original text is untouched |
| `PRUEBAS.tsv` rows made again | Yes, all of them, not only the seven listed |
| Rehearsal against the `*_ahora` columns | Yes for the 32 cells that REP-1 repeated or that did not move; C35 and C36 above |
| No change in `envoltorio.py`, `huecos.py`, `cuentas.py` | **Two held, one did not.** `cuentas.py` counts the cases of each cell and had to learn the month rule. It calls the study's own function, so the count and the reading cannot disagree |

One line the list did not have: `RESPUESTAS.md:10` still quoted 46 % and 12 of 2,985 rises; it now says 45 % and 11 of 2,755, as in REP-1.

## What was tested

| What | Result |
|---|---|
| 2027 scenarios: clean, tape, price, seconds, **month (new)**, all together | 6 of 6; six cells against a hand count (C6, one-day candles, is new) |
| 2028 scenarios: clean, open interest, price window, all together | 4 of 4; C35 against a hand count, and the four cells against `confirma.py` with the open interest cleaned by hand |
| Clean, both through the real `base.py` from invented source files | 30 of 30 cells identical |
| New month scenario: 16 days of a 31-day month lose 80 minutes each | The month leaves the one-day cell (n 275 → 244) and no other frame |
| Quick tests | `tconff` 12, `tconf` 30, `tfluc` 41, `rep1` 17: all pass |
| Planted faults | 11 of 11 in the amendment and 15 of 15 in the wrapper are caught. One survived the first time (a candle that does not fit in the window); I added its test |

Times on a busy machine: 2027 scenarios, 4 to 7 minutes each. The 2028 ones take 23 to 59, so I split them in four steps (`larga.py oi:mira`, `:lee`, `:solo`, `:cuenta`).

## What could not be measured, and from when

| What | Why | From when |
|---|---|---|
| The 30 cells of the first reading | the days do not exist | 2027-09-24 |
| The 4 cells of the second | same | 2028-12-24 |
| How many days the holes will take | the gap list is still empty and nobody writes it yet | from the first monthly look, January 2027 |

## What to distrust

- **I added the scope of the month rule.** The accepted text says "that cell" and "that frame". I read it as the cells measured candle by candle (E1 and E4) and only in the future reading. It is written in `../tfluc/preregistro/ENMIENDA-1.md`, committed before the code and before measuring.
- **One short cell still stops the whole reading.** The window has 39 weeks and each month that leaves takes about 4, so two bad months in one frame are enough to stop it. The rule says that cell is not read; it does not say the other 29 may be. The frozen rules do not allow it. This is the second decision in `DISENO.md`.
- **The invented future is made of days already used.** It proves the machine, not the market.
- **I wrote outside this folder** because decisions 1, 5 and 6 require it: `../tconf` (tests, documents, one count) and `../tfluc` (three scripts, the amendment, its registers).
- `mira` in the first half of a month counts that month as missing, so it can only run short, never long.
