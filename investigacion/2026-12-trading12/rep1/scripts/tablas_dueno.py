"""Las tablas de RESPUESTAS.md, hechas desde tablas/QUIEN_EMPUJA.tsv para no copiar ninguna cifra a mano. Las imprime; tests/test_piezas.py exige que esten tal cual."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

REP = Path(__file__).resolve().parents[1]
PLAZO = {"1m": "1 minuto", "5m": "5 minutos", "15m": "15 minutos", "1h": "1 hora", "4h": "4 horas", "1d": "1 día"}
MONEDAS = ["BTC", "ETH", "SOL"]


def miles(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def parte(r, b: str) -> str:
    """Parte de futuros con su margen; sin cifra se dice, nunca un 0 ni un 50."""
    if r is None or pd.isna(r[f"n_{b}"]):
        return "sin leer"
    if pd.isna(r[f"valor_{b}"]):
        return "sin dato"
    return f"{r[f'valor_{b}']:.0f} ({r[f'li_{b}']:.0f}-{r[f'ls_{b}']:.0f})"


def tablas() -> dict[str, list[str]]:
    d = pd.read_csv(REP / "tablas/QUIEN_EMPUJA.tsv", sep="\t").set_index(["tramo", "marco", "moneda"])

    def fila(t, m, s):
        return d.loc[(t, m, s)] if (t, m, s) in d.index else None

    out = {}
    for s in MONEDAS:
        out[s] = ["| Plazo | 2023 antes | 2023 ahora | 2024 a jun 2025 | jul 2025 a nov 2026 |", "|---|---|---|---|---|"]
        for m, nom in PLAZO.items():
            a, b, c = (fila(t, m, s) for t in ("ajuste", "seleccion", "usado"))
            assert parte(b, "antes") == parte(b, "ahora"), (s, m, "la seleccion cambia: hace falta otra columna")
            out[s].append(f"| {nom} | {parte(a, 'antes')} | {parte(a, 'ahora')} | {parte(b, 'ahora')} | {parte(c, 'ahora')} |")
    out["todo"] = ["| Plazo | " + " | ".join(MONEDAS) + " |", "|---|---|---|---|"]
    out["n"] = list(out["todo"])
    for m, nom in PLAZO.items():
        r = [fila("seleccion", m, s) for s in MONEDAS]
        out["todo"].append(f"| {nom} | " + " | ".join(" / ".join(f"{x[f'todo_{k}_ahora']:.0f}" for k in ("futuros", "contado", "nadie")) for x in r) + " |")
        r = [fila("ajuste", m, s) for s in MONEDAS]
        out["n"].append(f"| {nom} | " + " | ".join(miles(x["n_antes"]) + ("" if x["n_antes"] == x["n_ahora"] else f" → {miles(x['n_ahora'])}") for x in r) + " |")
    return out


if __name__ == "__main__":
    for k, t in tablas().items():
        print(f"\n[{k}]")
        print("\n".join(t))
    d = pd.read_csv(REP / "tablas/QUIEN_EMPUJA.tsv", sep="\t")
    u = d[d.tramo != "ajuste"]
    print("\nfuera de 2023, lo que mas cambia (puntos):", (u.valor_ahora - u.valor_antes).abs().max())
