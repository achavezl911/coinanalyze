"""Rellena las tablas de INFORME.md (entre <!-- tabla X --> y <!-- fin -->) con lo que dejaron los programas. No se copia ninguna cifra a mano."""
from __future__ import annotations

import re
import sys

from compara import lee
from prepara import AQUI, ARBOL, T12

MUESTRA = {"ajuste": "fit", "seleccion": "sel.", "usado": "spent", "aj": "fit", "se": "sel.", "us": "spent"}
MERCADO = {"perpetuo": "perp", "spot": "spot"}


def g(x: str, d: int = 3) -> str:
    try:
        v = float(x)
    except ValueError:
        return "-"
    return "-" if v != v else (f"{v:+.{d}f}" if abs(v) < 5 else f"{v:+.2f}")


def h(x: str) -> str:
    try:
        return f"{float(x):.3f}" if float(x) >= 0.001 else f"{float(x):.4f}"
    except ValueError:
        return "-"


def n(x: str) -> str:
    try:
        return f"{round(float(x)):,}"
    except ValueError:
        return "-"


def paso(a: str, b: str) -> str:
    return a if a == b else f"{a} → {b}"


def arbol(brazo: str, ruta: str) -> list[dict]:
    return lee(ARBOL / brazo / T12 / ruta)


def bloques() -> dict:
    """Donde el programa no da n efectiva, sus bloques del remuestreo (D1 y T49-Q5)."""
    out = {(f"D1 {x['contraste']}", x["tipo"], x["tramo"]): x["bloques"] for x in arbol("nuevo", "tbalc/D1_CONTRASTES.tsv")}
    return out | {(x["pregunta"], x["tipo"], x["tramo"]): x["bloques"] for x in arbol("nuevo", "tbalc/T49_PREGUNTAS.tsv") if x["pregunta"] == "T49-Q5" and x["primario"] == "1"}


def tbal(ids: tuple[str, ...]) -> list[str]:
    bl = bloques()
    a, b = arbol("viejo", "tbalc/HIPOTESIS.tsv"), arbol("nuevo", "tbalc/HIPOTESIS.tsv")
    out = ["| Contrast | Market, sample | n | eff. n (new) | Effect, old | Effect, new [95 % CI] | Net, new (bp) | Holm | Class |", "|---|---|---|---|---|---|---|---|---|"]
    for x, y in zip(a, b, strict=True):
        assert (x["id"], x["hipotesis"], x["tipo"], x["tramo"]) == (y["id"], y["hipotesis"], y["tipo"], y["tramo"])
        if x["id"].split()[0] not in ids or "EXPLORATORIO" in y["clase"] or x["id"] == "A exp.":
            continue
        b30 = bl.get((x["id"], x["tipo"], x["tramo"]))
        ef = n(y["n_ef"]) if n(y["n_ef"]) != "-" else (f"{b30} blocks" if b30 else "-")
        que = x["hipotesis"].removeprefix("umbral de orden grande: ").split(", error de la cuota")[0]
        out.append(f"| {x['id'].split()[0]} · {que} | {MERCADO.get(x['tipo'], x['tipo'])}, {MUESTRA[x['tramo']]} | {paso(n(x['n']), n(y['n']))} | {ef} | {g(x['efecto'])} | "
                   f"{g(y['efecto'])} [{g(y['lo'])}, {g(y['hi'])}] | {g(y['neto_pb'], 1)} | {paso(h(x['p_holm']), h(y['p_holm']))} | {paso(x['clase'], y['clase'])} |")
    return out


def t52() -> list[str]:
    a, b = arbol("viejo", "tdisc/tablas/T52_contrastes.tsv"), arbol("nuevo", "tdisc/tablas/T52_contrastes.tsv")
    out = ["| Contrast | Sample | n | eff. n | Effect, old | Effect, new [95 % CI] | Holm | Class |", "|---|---|---|---|---|---|---|---|"]
    quietas = 0
    for x, y in zip(a, b, strict=True):
        if x == y:
            quietas += 1
            continue
        out.append(f"| {x['hipotesis']} · {x['que']} | {MUESTRA[x['tramo']]} | {paso(n(x['n']), n(y['n']))} | {paso(n(x['n_ef']), n(y['n_ef']))} | {g(x['efecto'])} | {g(y['efecto'])} [{g(y['li'])}, {g(y['ls'])}] | "
                   f"{paso(h(x['holm']), h(y['holm']))} | {paso(x['clase'], y['clase'])} |")
    return [*out, "", f"The other {quietas} rows of the {len(a)} are identical to the last printed digit."]


def tctx() -> list[str]:
    out = ["| Cell | Sample | n | eff. n | Raw files (old = new tape) | Tape, by the row that closes [95 % CI] | Holm | Class |", "|---|---|---|---|---|---|---|---|"]
    quietas = total = 0
    for f in ("q54_familia", "q56_familia", "b_familia"):
        v, s, c = ({(x["familia"], x["celda"]): x for x in arbol(b, f"tctxc/resultados/{f}.tsv")} for b in ("viejo", "nuevo", "con"))
        assert v == s, "sin OI de la cinta no cambia nada"
        for k in v:
            total += 1
            x, y = v[k], c[k]
            if all(x[f"est_{t}"] == y[f"est_{t}"] for t in ("aj", "se", "us")):
                quietas += 1
                continue
            for t in ("aj", "se", "us"):
                if x[f"n_{t}"] == "no mirado":
                    continue
                holm = paso(h(x["p_holm"]), h(y["p_holm"])) if t == "aj" else "-"
                ef = paso(n(x[f"n_ef_{t}"]), n(y[f"n_ef_{t}"])) if f"n_ef_{t}" in x else "-"
                out.append(f"| {k[1].replace('|', ' ')} | {MUESTRA[t]} | {paso(n(x[f'n_{t}']), n(y[f'n_{t}']))} | {ef} | {g(x[f'est_{t}'])} | {g(y[f'est_{t}'])} [{g(y[f'lo_{t}'])}, {g(y[f'hi_{t}'])}] | {holm} | "
                           f"{paso(x['clase'], y['clase'])} |")
    return [*out, "", f"The other {quietas} cells of the {total} do not read the open interest and do not move."]


def tresbolsas() -> list[str]:
    f = [r for r in lee(AQUI / "SUMAS_TCTX.tsv") if r["cambio_pct"] not in ("0", "NA")]
    out = ["| Month | BTC spot | ETH spot | SOL spot | BTC perp | ETH perp | SOL perp |", "|---|---|---|---|---|---|---|"]
    for m in sorted({r["mes"] for r in f}):
        c = {(r["moneda"], r["mercado"]): f"{float(r['cambio_pct']):+.2f} %" for r in f if r["mes"] == m}
        out.append(f"| {m} | " + " | ".join(c.get((s, k), "0") for k in ("spot", "perpetuo") for s in ("BTC", "ETH", "SOL")) + " |")
    return out


def recuento() -> list[str]:
    out = ["| Study | Figure | Study's program | Second count | Same |", "|---|---|---|---|---|"]
    return out + [f"| {r['estudio']} | {r['cifra']} | {r['programa_del_estudio']} | {r['segunda_cuenta']} | {'yes' if r['coincide'] == 'si' else 'NO'} |" for r in lee(AQUI / "CUENTA2.tsv")]


TABLAS = {"D1": lambda: tbal(("D1",)), "T49": lambda: tbal(("A1", "A2", "A3", "A4m", "A5", "A6", "T49-Q1", "T49-Q2", "T49-Q3", "T49-Q4", "T49-Q5")),
          "T48": lambda: tbal(("C1", "C2", "C3", "T48-Q1", "T48-Q2", "T48-Q3", "T48-Q4", "T48-Q5")), "T52": t52, "TCTX": tctx, "SUMAS": tresbolsas, "CUENTA2": recuento}


def main() -> None:
    p = AQUI / "INFORME.md"
    t = p.read_text(encoding="utf-8")
    puestas = []

    def pon(m: re.Match) -> str:
        puestas.append(m[1])
        return f"<!-- tabla {m[1]} -->\n" + "\n".join(TABLAS[m[1]]()) + "\n<!-- fin -->"

    t = re.sub(r"<!-- tabla (\w+) -->\n.*?<!-- fin -->", pon, t, flags=re.S)
    p.write_text(t, encoding="utf-8")
    print("tablas puestas:", puestas)
    if set(puestas) != set(TABLAS):
        sys.exit(f"faltan: {set(TABLAS) - set(puestas)}")


if __name__ == "__main__":
    main()
