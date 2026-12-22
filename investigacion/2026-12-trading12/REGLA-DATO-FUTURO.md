# Rule for the data of every confirmation of trading12 · fixed on 2026-12-22, before the first future day (2026-12-23T00:00Z)

Applies to everything frozen in investigacion/2026-12-trading12/ (tbalc, tdivc, tctxc, tdisc, tfluc). It was written by the operator with no future datum at hand, because the past tape turned out to have days
counted 2 to 4 times, empty days marked as covered and open interest printed as 0. No frozen definition, threshold, horizon or class rule changes.

## 1. Which code confirms
The confirmation runs from these commits, whole folders, builders of the data included (`rejilla.py`, `base.py` or the like), whether or not `confirma.py` checks their sha256:

| study | commit |
|---|---|
| tbalc | 0d11dfb8823d685b0b1bbeb67d58660f9de2a314 |
| tdivc | fc9f3cfae6bab61c20197050e5b532a089bfbc37 |
| tctxc | eb5b7a057ffce8b21cd7e271fae4a4aa8daeda6e |
| tdisc | 880333bed9d48bb4e3fb9f450afb3eec93d365fe |
| tfluc | the tip of its delivery; if it comes after 2026-12-23T00:00Z, its future data start on the first whole UTC day after that commit |

If an audit in progress on 2026-12-22 asks for a repair, the repaired commit replaces the one above only if it is on GitHub before 2026-12-23T00:00Z, or if it changes no frozen definition, and the reason is written here below.
Any other change of code makes a new hypothesis with new data.

## 2. Which days count
A UTC day of one venue, market and coin is VALID for anything that uses volume, side, number of trades, large orders, bursts or volume profile only if all of this holds:
1. Base volume of the tape divided by the base volume of the 1-minute candles that the same exchange publishes for that day: between 0.995 and 1.005. If the exchange publishes no candles to compare with, the day counts and the
   report says how many days were not compared.
2. No trade number (or trade id) appears twice in the day.
3. At most 7 minutes (0.5 % of the day) are marked as covered with volume 0 while the candle of that minute has volume.
Prices (open, high, low, close) of a day that fails 1 or 2 because trades are repeated are still valid; a day that fails because trades are missing is not valid for anything.

## 3. Open interest
A reading of 0 or less is a failure of the source: dropped, never filled. After a run of such readings, the readings of the next 30 minutes that differ by more than 10 % from the last valid one before the run are dropped too.

## 4. How it is applied
- A day not valid for what a study uses becomes a HOLE in its data, between the script that builds the data and `confirma.py`: the quantities of section 2 are set to «no datum» (never 0), and the prices too when the day is
  not valid for prices. The frozen code is not touched: it applies its own rules for holes, to the signals, to the waiting times, to the outcomes and to the random controls it draws.
- If a study has no rule for a hole in one of those places, there the window that touches the hole is left out, and counted. A control or reference drawn at random that touches a hole is left out by itself; it does not take
  the signal with it.
- Where a study adds several venues, a day not valid in one of them is a hole for that coin and market in all of them, for the quantities that are added. Prices are a hole only when the venue they are read from is the
  one with missing trades.
- Whatever is fitted on the whole past (the volatility forecast, for example) is not a window: it is fitted as the frozen code does, with the holes in place.
- The list of days covers the look-back the study needs before its first future day, not only the future days. For tbalc it starts on 2026-11-13. A day before 2026-12-23 can only enter the list by sections 2 and 3.
- Committed together, BEFORE any outcome of the future sample is read: the list of days, the script that makes the holes, the commit of investigacion/historia that extends the tape (its base is main 572ca7b4) and the sha256 of
  each tape file used. The list comes from the tape and the candles only.
- The result that decides is the one with the holes. The one with all the days is published next to it, and does not decide.
- Nothing else is excluded after 2026-12-23T00:00Z for any reason that depends on the data. If the capture or the public files have another defect, it is reported and the days stay in, or the confirmation is declared void.

## 5. tbalc, in detail
The holes are written in TBAL_DATOS after `rejilla.py`: buys and sells = NaN in `min/`, that day = 0 in `d1_hist.npz` (its own mark of «no histogram»), and prices = NaN too only when the venue with missing trades is Binance, the only one whose prices tbalc reads; for
a futures day that includes the price the forecast uses. Its rules then drop the 7
days without a threshold and draw the random controls from the days that remain. Tested by the auditor on 2026-12-22 on an invented tape with two days masked: the code of 0d11dfb8, untouched, runs F1, F2 and F3.

## 6. Changes of text after the audits, and the count of the carry
- tctxc is confirmed from b3d86f46 or eb5b7a05: only INFORME.md, RESPUESTAS.md and DISENO.md differ. tdisc, from the tip of its branch on 2026-12-22 or 880333be: only INFORME.md, RESPUESTAS.md and their two rows of HASHES.tsv differ.
  No script, threshold, definition nor pre-registration changes.
- tdisc, `carry_7d_neto`: its 14 past cases were 7-day windows of only 3 episodes. Its figure is read when there are 30 windows that do not overlap AND they come from at least 10 episodes (an episode ends when the 3-day funding
  stays under the threshold for 7 days). Stricter than what was frozen; nothing else of the rule changes.

Version 2 of this file, 2026-12-22, still before the first future day: section 4 rewritten after the audit of tbalc (version 1 left out more than half of the signals of one study for one bad day).
Version 3, same day: it says from which venue a price becomes a hole.
Version 4, same day: section 6.
