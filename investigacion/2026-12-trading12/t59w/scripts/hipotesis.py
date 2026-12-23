"""HIPOTESIS.tsv: todo lo que se probo, una fila por hipotesis y tramo, salga como salga. No calcula nada: junta lo que ya esta en tablas/."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parents[1]
T = AQUI / "tablas"
TRAMOS = ("ajuste", "seleccion")


def lee(x: str) -> pd.DataFrame:
    return pd.read_csv(T / f"{x}.tsv", sep="\t")


def main() -> None:
    filas: list[dict] = []

    def pon(ident, tipo, que, tramo, r, x, li="li", ls="ls", p="p", n="n", nef="n_ef", unidad="sigmas de una vela", holm=None, clase="sin clase: exploratoria"):
        filas.append({"id": ident, "tipo": tipo, "hipotesis": que, "tramo": tramo, "n": r.get(n), "n_ef": r.get(nef), "efecto": r.get(x), "ic_li": r.get(li), "ic_ls": r.get(ls),
                      "p": r.get(p), "holm": r.get(holm) if holm else None, "unidad": unidad, "clase": clase})

    # Lo preregistrado: 95 contrastes.
    for f in ("F1", "F2", "F3", "F4"):
        for r in lee(f).to_dict("records"):
            que = f"{r['definicion']} {r['marco']} {r['aviso']}: {r['desenlace']} menos rango al azar"
            u = "proporcion" if r["desenlace"] in ("tp", "o_exceso") else "sigmas de una vela"
            for t in TRAMOS:
                pon(f"{f}-{r['definicion']}-{r['marco']}-{r['aviso']}-{r['desenlace']}".replace(" ", "-"), "preregistrada", que, t, r, f"x_{t}", f"li_{t}", f"ls_{t}", f"p_{t}", f"n_{t}",
                    f"n_ef_{t}", u, f"holm_{t}", r["clase"])
    unidad = {"Q6": "proporcion", "Q9": "proporcion", "Q10": "proporcion", "Q11": "pb"}
    for r in lee("FB").to_dict("records"):
        for t in TRAMOS:
            pon(f"FB-{r['pregunta']}", "preregistrada", r["que"], t, r, f"x_{t}", f"li_{t}", f"ls_{t}", f"p_{t}", f"n_{t}", f"n_ef_{t}", unidad.get(r["pregunta"], "sigmas de una vela"),
                f"holm_{t}", r["clase"])

    # Lo exploratorio: sin Holm y sin clase; ninguna puede ser un hallazgo.
    e = "exploratoria"
    for r in lee("control_b").to_dict("records"):
        for t in TRAMOS:
            pon(f"X-b-{r['definicion']}-{r['marco']}-{r['aviso']}", e, f"{r['definicion']} {r['marco']} {r['aviso']}: esperar a la vuelta menos entrar en cualquier ruptura (r12)", t, r, f"dif_{t}",
                f"li_{t}", f"ls_{t}", f"p_{t}", f"n_{t}")
    for r in lee("netos").to_dict("records"):
        pon(f"X-neto-{r['marco']}-{r['aviso']}", e, f"{r['marco']} {r['aviso']}: neto con barreras distinto de 0", r["tramo"], r, "neto_pb", p="", unidad="pb")
    for r in lee("partes").to_dict("records"):
        pon(f"X-parte-{r['por']}-{r['valor']}-{r['aviso']}".replace(" ", "_"), e, f"{r['aviso']}, por {r['por']} = {r['valor']}: r12 menos rango al azar", "los dos juntos", r, "x")
    for r in lee("celda_cercana").to_dict("records"):
        pon(f"X-cercana-{r['grupo']}".replace(" ", "_"), e, f"upthrust D1 1h, {r['grupo']}: r12 menos rango al azar", "los dos juntos", r, "x")
    for r in lee("climax").to_dict("records"):
        q = f"{r['que']}, {r['marco']}"
        pon(f"X-climax-base-{r['marco']}-{r['que']}".replace(" ", "_"), e, f"{q}: r12 hacia el giro menos tasa base", r["tramo"], r, "menos_base")
        pon(f"X-climax-vela-{r['marco']}-{r['que']}".replace(" ", "_"), e, f"{q}: r12 hacia el giro menos otras velas fuertes", r["tramo"], r, "menos_vela_fuerte", "vf_li", "vf_ls", "vf_p")
        pon(f"X-climax-seguir-{r['marco']}-{r['que']}".replace(" ", "_"), e, f"{q}: seguir el movimiento con barreras, neto", r["tramo"], r, "seguir_neto_pb", "sn_li", "sn_ls", "", unidad="pb")
    for r in lee("climax_pb").to_dict("records"):
        pon(f"X-12h-{r['que']}-{r['lado']}-{r['moneda']}".replace(" ", "_"), e, f"{r['que']}, {r['lado']}, {r['moneda']}: 12 velas de 1h sin barreras, bruto", r["tramo"], r, "bruto_pb", unidad="pb")
    for r in lee("fases_despues").to_dict("records"):
        pon(f"X-fase-{r['marco']}-{r['fase']}", e, f"{r['marco']}: r12 tras entrar en la fase {r['fase']}, menos tasa base", "los dos juntos", r, "x")
    for r in lee("usado").to_dict("records"):
        pon(f"U-{r['id']}", "congelada, leida una vez", f"{r['id']} de CONGELADO.md", "tramo ya usado", r, "x", holm="holm", clase="no decide")

    h = pd.DataFrame(filas)
    pocos = ~(h["n"] >= 2)  # con un caso el remuestreo da un intervalo de anchura cero, que no es un intervalo
    h[["ic_li", "ic_ls", "p"]] = h[["ic_li", "ic_ls", "p"]].astype(float).mask(pocos)
    h.loc[h["n_ef"].lt(30) & h["tipo"].eq(e), "clase"] = "SIN CALIBRAR: exploratoria"
    assert h[h["tipo"] == "preregistrada"]["id"].nunique() == 95
    assert not h.duplicated(["id", "tramo"]).any(), h[h.duplicated(["id", "tramo"], keep=False)]
    h.to_csv(AQUI / "HIPOTESIS.tsv", sep="\t", index=False, float_format="%.5g")
    print(h.drop_duplicates("id")["tipo"].value_counts().to_string())
    print(h.drop_duplicates("id").groupby(["tipo", "clase"]).size().to_string())
    x = h[h["tipo"] == "exploratoria"]
    print("exploratorias con p < 0,05 en algun tramo:", x[x["p"].astype(float) < 0.05]["id"].nunique(), "de", x["id"].nunique())


if __name__ == "__main__":
    main()
