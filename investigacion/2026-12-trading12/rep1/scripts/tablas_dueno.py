"""Las tablas de RESPUESTAS.md, hechas desde tablas/QUIEN_EMPUJA.tsv para que ninguna cifra se copie a mano. `tablas_dueno.py` las imprime; un test exige que esten."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

REP = Path(__file__).resolve().parents[1]
PLAZO = {"1m": "1 minuto", "5m": "5 minutos", "15m": "15 minutos", "1h": "1 hora", "4h": "4 horas", "1d": "1 día"}
MONEDAS = ["BTC", "ETH", "SOL"]


def miles(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def parte(r, b: str) -> str:
    if pd.isna(r[f"n_{b}"]):
        return "no se volvió a leer"
    if pd.isna(r[f"valor_{b}"]):
        return "sin dato bastante"
    return f"{r[f'valor_{b}']:.0f} ({r[f'li_{b}']:.0f}-{r[f'ls_{b}']:.0f})"


def tablas() -> dict[str, list[str]]:
    d = pd.read_csv(REP / "tablas/QUIEN_EMPUJA.tsv", sep="\t").set_index(["tramo", "marco", "moneda"])
    cab = ["| Plazo | " + " | ".join(MONEDAS) + " |", "|---|---|---|---|"]

    def matriz(tramo, celda):
        def una(m, s):
            return celda(d.loc[(tramo, m, s)]) if (tramo, m, s) in d.index else "no se midió"
        return cab + [f"| {PLAZO[m]} | " + " | ".join(una(m, s) for s in MONEDAS) + " |" for m in PLAZO]

    def cambio(r):
        a, b = parte(r, "antes"), parte(r, "ahora")
        return a if a == b else f"{a} → {b}"

    def todo(r):
        return " / ".join(f"{r[f'todo_{k}_ahora']:.0f}" for k in ("futuros", "contado", "nadie"))

    def casos(r):
        a, b = miles(r["n_antes"]), miles(r["n_ahora"])
        return a if a == b else f"{a} → {b}"
    return {"2023": matriz("ajuste", cambio), "2024": matriz("seleccion", lambda r: parte(r, "ahora")), "usado": matriz("usado", lambda r: parte(r, "ahora")),
            "todo": matriz("seleccion", todo), "n2023": matriz("ajuste", casos), "n2024": matriz("seleccion", lambda r: miles(r["n_ahora"])),
            "nusado": matriz("usado", lambda r: miles(r["n_ahora"]) if pd.notna(r["n_ahora"]) else "—")}


if __name__ == "__main__":
    for k, t in tablas().items():
        print(f"\n[{k}]")
        print("\n".join(t))
