"""HIPOTESIS.tsv: todo lo que se ha vuelto a contar, brazo a brazo, y si decide. No mide: junta lo que dejaron compara.py y los brazos exploratorios.

Deciden `nuevo` en TBAL y T52, y `con` en TCTX. Lo demas (el brazo `nuevo` de TCTX, `completo` y `estricto`) es para separar causas.
"""
from __future__ import annotations

from collections import Counter

from compara import contraste, escribe, lee
from prepara import AQUI, ARBOL, T12

CAB = ["estudio", "contraste", "tipo", "tramo", "brazo", "decide", "n", "efecto", "lo", "hi", "p_holm", "clase"]


def main() -> None:
    filas = []
    for r in lee(AQUI / "CONTRASTES.tsv"):
        k = [r["estudio"], r["contraste"], r["tipo"], r["tramo"]]
        lados = [("nuevo", "nueva")] + ([("con", "nueva_con_OI_de_la_cinta")] if r["estudio"] == "tctxc" else [])
        for brazo, col in lados:
            v = [r[f"{c}_{col}"] for c in ("n", "efecto", "lo", "hi", "holm", "clase")]
            manda = brazo == ("con" if r["estudio"] == "tctxc" else "nuevo") and "EXPLORATORIO" not in v[5] and v[0] != "no mirado"
            filas.append([*k, brazo, "si" if manda and r["tramo"] in ("ajuste", "seleccion") else "no", *v])
    base = ARBOL / "completo" / T12 / "tbalc"
    for x in lee(base / "HIPOTESIS.tsv"):
        if x["id"].startswith(("D1", "T49", "A")) and x["id"] != "A exp.":  # a_explora.py no se corrio en este brazo
            c = contraste("tbalc", x)
            filas.append(["tbalc", *c[:3], "completo", "no", *c[3:8], "EXPLORATORIO"])
    for x in lee(ARBOL / "estricto" / T12 / "tbalc" / "D1_CONTRASTES.tsv"):
        filas.append(["tbalc", f"D1 {x['contraste']}", x["tipo"], x["tramo"], "estricto", "no", x["n_dias"], x["efecto_L"], x["lo"], x["hi"], x["p_holm"], "EXPLORATORIO"])
    escribe("HIPOTESIS.tsv", CAB, filas)
    si = [f for f in filas if f[5] == "si"]
    print(len(filas), "filas;", len(si), "deciden;", len({tuple(f[:3]) for f in si}), "hipotesis distintas;", Counter((f[0], f[-1]) for f in si))


if __name__ == "__main__":
    main()
