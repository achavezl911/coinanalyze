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
- A window (signal, waiting time, outcome or the reference it is compared with) that touches a day not valid for what it uses is left out, and counted.
- The list of days left out is computed and committed BEFORE any outcome of the future sample is read, from the tape and the candles only.
- The result that decides is the one with those days out. The one with all the days is published next to it, and does not decide.
- Nothing else is excluded after 2026-12-23T00:00Z for any reason that depends on the data. If the capture or the public files have another defect, it is reported and the days stay in, or the confirmation is declared void.
