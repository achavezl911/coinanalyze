"""T53-B · lo que se publica al lado de la tabla y no decide nada (PREREGISTRO.md, último apartado): EXTRAS.tsv.

  python investigacion/2026-12-colas/extras.py     con duckdb y numpy, después de scripts/colas_congela.py --tablas

Cada fila: qué se mide, moneda, plazo en minutos, detalle, valor y unidad. Los puntos son puntos porcentuales."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))
import colas_congela as K  # noqa: E402

C, G, V = K.C, K.G, K.V
FILAS: list[list] = []
DECIDE = {60: 1.0, 240: 2.0, 1440: 5.0}
FUERA = ("seleccion", "usado")


def pon(que: str, moneda: str, minutos, detalle: str, valor, unidad: str) -> None:
    FILAS.append([que, moneda, minutos, detalle, f"{valor:.5g}" if isinstance(valor, float) else valor, unidad])


def contra_m1(m: str, var: np.ndarray, n: np.ndarray) -> None:
    """La σ de aquí, con la regla del estudio, contra la de m1.py en M1_REPARADA.tsv: el mismo QLIKE en los mismos días."""
    regla, V.REGLA = V.REGLA, V.ESTUDIO
    try:
        s = K.sigmas(var, n)
    finally:
        V.REGLA = regla
    with open(RAIZ / "investigacion/2026-12-revision/M1_REPARADA.tsv", encoding="utf-8") as fh:
        suyo = {f["tramo"]: f for f in csv.DictReader(fh, delimiter="\t")
                if (f["activo"], f["fuente"], f["metrica"], f["modelo"]) == (m, "cinta", "QLIKE", "HAR")}
    for t, (a, z) in zip("ASG", G.TRAMOS_M2 and [(x[1], x[2]) for x in G.TRAMOS_M2], strict=True):
        i = np.arange(G.minuto(a) // K.DIA, G.minuto(z) // K.DIA + 1)
        i = i[np.isfinite(s[i]) & (n[i] == 288)]
        r = var[i] / s[i] ** 2
        pon("contra_m1", m, 1440, f"tramo {t}: n {len(i)} aquí, {suyo[t]['N']} allí", abs(float((r - np.log(r) - 1).mean()) - float(suyo[t]["valor"])), "diferencia de QLIKE")


def recorre(m: str, cinta: dict, doc: dict) -> None:
    a, fin = doc["activos"][m], len(cinta["c"])
    fijos = V.coeficientes()["activos"][m]["w"]
    var, n, horas = K.varianzas(cinta["c"])
    contra_m1(m, var, n)
    sig, fija, perfil = K.sigmas(var, n), K.sigmas(var, n, fijos), K.perfiles(horas)
    ter = K.terciles(sig)

    def casos(minutos: int, sigma: np.ndarray, fase: int = 0) -> tuple:
        e, sube, baja = K.recorridos(cinta, minutos, fase)
        s = sigma[e // K.DIA] * np.sqrt(minutos / K.DIA * K.factores(perfil, e, minutos))
        x = np.maximum(sube, baja)
        tr = np.where(np.isfinite(x) & np.isfinite(s), K.tramo(e, minutos), "")
        return e, x, s, tr

    # ---- los pesos fijos de har-1 en vez de los de cada mes
    for t in FUERA:
        a_, z = (G.minuto(f) // K.DIA for f in K.TRAMOS[t])
        r = fija[a_:z + 1] / sig[a_:z + 1]
        r = r[np.isfinite(r)]
        pon("pesos_fijos", m, "", f"{t}: σ de har-1 entre la de cada mes, mediana", float(np.median(r)), "cociente")
        pon("pesos_fijos", m, "", f"{t}: σ de har-1 entre la de cada mes, lo que más se aparta", float(r[np.argmax(np.abs(np.log(r)))]), "cociente")
    for h in C.PLAZOS:
        e, x, s, tr = casos(h, sig)
        c = {q: K.casos_probabilidad(x, e, w, tr, a["movimientos"][str(h)]) for q, w in (("mes", s), ("fijos", casos(h, fija)[2]))}
        for t in FUERA:
            d = 100 * (c["fijos"][t]["p"] - c["mes"][t]["p"])
            for i, X in enumerate(C.X_PCT):
                k = c["mes"][t]["x"] == i
                pon("pesos_fijos", m, h, f"{t}, X {X:g} %: media con su signo", float(d[k].mean()), "puntos")
                pon("pesos_fijos", m, h, f"{t}, X {X:g} %: lo que más se mueve", float(np.abs(d[k]).max()), "puntos")
        # ---- bloques de meses en vez de semanas
        por_mes, por_semana = K.celdas(c["mes"], fin, G.meses)[1], K.celdas(c["mes"], fin)[1]
        pares = [(x_["motivo"], y_["motivo"]) for x_, y_ in zip(por_semana, por_mes, strict=True) if x_["x"] is not None]
        for nom, f in (("MEDIDO con los dos", lambda p, q: not p and not q), ("MEDIDO solo por semanas", lambda p, q: not p and q),
                       ("MEDIDO solo por meses", lambda p, q: p and not q)):
            pon("bloques_de_meses", m, h, nom, sum(bool(f(*p)) for p in pares), f"de {len(pares)} X por celda")
        # ---- qué etiqueta lleva lo que se sirve
        for t in FUERA:
            suyas = [a["celdas"][str(h)].get(f"{g}:{C.X_PCT[i]:g}", ["sin casos"])[0] for g, i in zip(c["mes"][t]["g"], c["mes"][t]["x"], strict=True)]
            pon("respuestas_medidas", m, h, f"{t}: respuestas que llevan MEDIDO", 100 * suyas.count(C.MEDIDO) / len(suyas), "%")
        # ---- Brier con el X que decidía en tdisc
        X = DECIDE[h] / 100
        aj, i = tr == "ajuste", C.X_PCT.index(DECIDE[h])
        te = ter[e // K.DIA]
        for t in FUERA:
            k, q = tr == t, c["mes"][t]["x"] == i
            y = (x[k] >= X).astype(float)
            modelos = {"panel": c["mes"][t]["p"][q], "base": np.full(k.sum(), (x[aj] >= X).mean()),
                       "tercil": np.array([(x[aj & (te == v)] >= X).mean() if (aj & (te == v)).any() else np.nan for v in te[k]])}
            b = {nom: (p - y) ** 2 for nom, p in modelos.items()}
            for nom, v in b.items():
                pon("brier", m, h, f"{t}, X {DECIDE[h]:g} %: {nom}", float(np.nanmean(v)), f"n {k.sum()}")
            lo, hi = K.intervalo(b["panel"] - b["base"], K.semana(e[k]), K.bloques(t, fin))
            pon("brier", m, h, f"{t}, X {DECIDE[h]:g} %: panel menos base, intervalo del 95 %", f"[{lo:.4f}, {hi:.4f}]", "por semanas")
    # ---- 4 h empezando a otras horas
    for fase in range(4):
        e, x, s, tr = casos(240, sig, fase * 60)
        for t in FUERA:
            c = K.casos_probabilidad(x, e, s, tr, a["movimientos"]["240"])[t]
            k = c["x"] == C.X_PCT.index(2.0)
            pon("fase_4h", m, 240, f"{t}, X 2 %, empieza {fase} h después: visto menos dicho", 100 * float((c["y"][k] - c["p"][k]).mean()), f"puntos; dicho {100 * c['p'][k].mean():.1f}")
    # ---- los terciles: pesos de har-1 y límites que caducan
    tf = K.terciles(fija)
    k = (ter >= 0) & (tf >= 0) & (np.arange(len(ter)) >= G.minuto("2024-01-01") // K.DIA)
    pon("tercil", m, "", "días desde 2024 con el mismo tercil con los pesos de cada mes y con los de har-1", 100 * float((ter[k] == tf[k]).mean()), "%")
    inicios = [G.minuto(f"{a_}-{b:02d}-01") // K.DIA for a_ in (2024, 2025) for b in (1, 4, 7, 10)]
    for desde, hasta in ((0, 90), (90, 180), (180, 365)):
        igual = []
        for i in inicios:
            lim = K.limites(fija, i)
            igual += [C.TERCILES.index(C.tercil(float(fija[d]), lim)) == tf[d] for d in range(i + desde, min(i + hasta, len(fija))) if tf[d] >= 0]
        pon("tercil", m, "", f"límites congelados hace {desde}-{hasta} días: mismo tercil que con los de los 365 días anteriores", 100 * float(np.mean(igual)), "%")
    # ---- en contra: tercil y σ del día en que se cumple la edad, o los de la entrada
    for h in C.EDADES_H:
        e, _, baja = K.recorridos(cinta, h * 60, cada=K.CADA)
        tr, hoy, ent = K.tramo(e, h * 60), (e + h * 60) // K.DIA, e // K.DIA
        dias = {"lectura": hoy, "entrada": ent}
        for i, t in enumerate(C.TERCILES):
            v = {}
            for nom, d in dias.items():
                k = (tr == "seleccion") & (ter[d] == i) & np.isfinite(baja) & np.isfinite(sig[d])
                v[nom] = 100 * float(np.quantile(baja[k], 0.95))
            pon("en_contra", m, h * 60, f"largo, {t}, p95 en selección: tercil de la lectura {v['lectura']:.2f} %, de la entrada {v['entrada']:.2f} %",
                v["lectura"] - v["entrada"], "puntos")
    # ---- las etiquetas, si se juzgara con los pesos de har-1
    con_fijos: list[dict] = []
    K.una_moneda(cinta, fijos, con_fijos, fijos)
    con_mes: list[dict] = []
    K.una_moneda(cinta, fijos, con_mes)
    clave = lambda f: (f["que"], f["minutos"], f.get("grupo"), f.get("x"), f.get("cuantil"))  # noqa: E731
    otras = {clave(f): f["motivo"] for f in con_fijos}
    for que, quien in (("celda entera", lambda f: f["que"] == "celda" and f["x"] is None), ("X en su celda", lambda f: f["que"] == "celda" and f["x"] is not None),
                       ("cuantil", lambda f: f["que"] != "celda")):
        suyas = [f for f in con_mes if quien(f)]
        falta = object()
        medidas = [f for f in suyas if not f["motivo"]]
        pon("etiquetas_con_har-1", m, "", f"{que}: MEDIDO con los pesos de cada mes", len(medidas), f"de {len(suyas)}")
        pon("etiquetas_con_har-1", m, "", f"{que}: de esas, las que no lo serían con los de har-1", sum(otras.get(clave(f), falta) is not None for f in medidas), "")
        pon("etiquetas_con_har-1", m, "", f"{que}: SIN CALIBRAR que lo serían", sum(otras.get(clave(f), falta) is None for f in suyas if f["motivo"]), "")


def main() -> None:
    doc, publicados = C.tabla(), {}
    for m, cinta in K.lee(K.CINTA, K.HASTA, publicados).items():
        recorre(m, cinta, doc)
        print(m, "hecho", flush=True)
    texto = "\n".join("\t".join(map(str, f)) for f in [["que", "moneda", "minutos", "detalle", "valor", "unidad"], *FILAS])
    (AQUI / "EXTRAS.tsv").write_text(texto + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
