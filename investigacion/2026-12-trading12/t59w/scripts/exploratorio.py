"""Tablas de apoyo: control (b), cuanto falta para ver algo, monedas y anios por separado, y los rasgos de lado. Nada de aqui decide."""
from __future__ import annotations

import contrastes as C
import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS

TR = ("ajuste", "seleccion")


def dif(uno: pd.DataFrame, otro: pd.DataFrame, y: str = "r12") -> dict:
    todos = np.unique(np.r_[uno["mes"], otro["mes"]])
    return L.contra_estratos(uno[y], uno["mes"], C.estrato(uno), otro[y], otro["mes"], C.estrato(otro), todos)


def control_b(al: pd.DataFrame, ru: pd.DataFrame) -> pd.DataFrame:
    """La alerta (tras la vuelta) contra entrar en TODA primera ruptura del rango al cierre de la vela que rompe. n = alertas; n_rupturas = todas."""
    filas = []
    grupos = [(d, k, lado) for d in L.DEFINICIONES for k in ("1h", "4h") for lado in (1, -1)] + [("D1+D2", "1h+4h+1d", lado) for lado in (1, -1)]
    for d, k, lado in grupos:
        f = {"definicion": d, "marco": k, "aviso": C.LADOS[lado]}
        for tr in TR:
            a, r = (x[(x["tramo"] == tr) & (x["lado"] == lado) & ((x["definicion"] == d) | (d == "D1+D2")) & ((x["marco"] == k) | (k == "1h+4h+1d"))] for x in (al, ru))
            x = dif(a, r)
            f |= {f"n_{tr}": len(a), f"rupturas_{tr}": len(r), f"vuelve_{tr}": r["volvio"].mean(), f"r12_alerta_{tr}": a["r12"].mean(), f"r12_ruptura_{tr}": r["r12"].mean(),
                  f"dif_{tr}": x["x"], f"li_{tr}": x["li"], f"ls_{tr}": x["ls"], f"p_{tr}": x["p"], f"neto_ruptura_{tr}": r["neto"].mean()}
        filas.append(f)
    return pd.DataFrame(filas)


def vuelta(rg: pd.DataFrame, rc: pd.DataFrame) -> pd.DataFrame:
    """¿Vuelve dentro mas a menudo una ruptura de un rango de verdad que la de una caja puesta al azar? ¿Y por donde acaba saliendo despues?"""
    filas = []
    for d in L.DEFINICIONES:
        for k in L.MARCOS:
            for tr in TR:
                for lado, nom, rompe in ((1, "spring", "rompe_abajo"), (-1, "upthrust", "rompe_arriba")):
                    f = {"definicion": d, "marco": k, "tramo": tr, "aviso": nom}
                    for et, x in (("", rg), ("azar_", rc)):
                        x = x[(x["definicion"] == d) & (x["marco"] == k) & (x["tramo"] == tr)]
                        b = x[x[rompe]]
                        con = x[x[nom] & (x["motivo"] == 1)]
                        f |= {et + "rangos": len(x), et + "rompe": len(b), et + "vuelve": b[nom].mean(), et + "sale_a_favor": (con["lado_fin"] == lado).mean()}
                    filas.append(f)
    return pd.DataFrame(filas)


def coste_en_sigmas(al: pd.DataFrame, f1: pd.DataFrame) -> pd.DataFrame:
    """Lo que hace falta para pagar (12,5 pb en sigmas medianas) frente a la mejora mas alta que deja el intervalo, y casos y anios para ver esa mejora."""
    filas = []
    for _, r in f1.iterrows():
        a = al[(al["definicion"] == r["definicion"]) & (al["marco"] == r["marco"]) & (al["lado"].map(C.LADOS) == r["aviso"])]
        s, sd = a["s"].median() * 1e4, a["r12"].std(ddof=1)
        anios = (a["e"].max() - a["e"].min()) / 525_960
        # error medido (con las monedas y las fechas juntas), pasado a casos sueltos: cuantos casos como estos harian falta para ver ese tamano con potencia del 80 %
        ee = (r["ls_ajuste"] - r["li_ajuste"]) / 3.92
        for nom, efecto in (("coste", L.COSTE / s), ("medio_sigma", 0.5)):
            casos = r["n_ajuste"] * (ee * 2.8 / efecto) ** 2
            filas.append({"definicion": r["definicion"], "marco": r["marco"], "aviso": r["aviso"], "sigma_mediana_pb": s, "sd_r12": sd, "efecto": nom, "efecto_sigmas": efecto,
                          "ls_ajuste": r["ls_ajuste"], "ls_seleccion": r["ls_seleccion"], "casos_por_anio": len(a) / anios, "casos_que_hacen_falta": casos, "anios_que_hacen_falta": casos / (len(a) / anios)})
    return pd.DataFrame(filas)


def partes(al: pd.DataFrame, ct: pd.DataFrame) -> pd.DataFrame:
    """r12 menos azar, partido por moneda, por anio, por orden de la alerta, por OI, por quien golpea, por volatilidad y por sesion."""
    al, ct = al.copy(), ct.copy()
    for x in (al, ct):
        t = L.a_fecha(x["e"].to_numpy())
        x["anio"] = t.year.astype(str)
        x["sesion"] = np.where(t.day_of_week >= 5, "fin de semana", np.where((t.hour >= 13) & (t.hour < 21), "EE. UU. (13-21Z)", "resto del dia"))
        x["oi"] = np.where(x["doi"].isna(), None, np.where(x["doi"] < 0, "OI baja", "OI sube"))
        x["golpe"] = np.where(x["golpea"].isna(), None, np.where(x["golpea"] * x["lado"] < 0, "golpean a favor de la ruptura", "golpean en contra"))
        x["volatilidad"] = x["terc"].map({1: "baja", 2: "media", 3: "alta"})
        x["hondo"] = np.where(x["fondo"] < 1, "menos de 1 sigma", "1 sigma o mas")
        x["rapida"] = np.where(x["tarda"] == 0, "vuelve en la misma vela", "en 1 o 2 velas mas")
    uno = al[al["orden"] == 1]
    filas = []
    for por in ("moneda", "anio", "sesion", "oi", "golpe", "volatilidad", "hondo", "rapida"):
        for val in sorted(uno[por].dropna().unique()):
            for lado in (1, -1):
                a, c = (x[(x[por] == val) & (x["lado"] == lado) & x["tramo"].isin(TR)] for x in (uno, ct))
                if len(a) > 1:
                    x = dif(a, c)
                    filas.append({"por": por, "valor": val, "aviso": C.LADOS[lado], "n": x["n"], "n_ef": C.n_ef(a, "r12"), "x": x["x"], "li": x["li"], "ls": x["ls"], "p": x["p"], "neto": a["neto"].mean()})
    for orden in (1, 2, 3):
        for lado in (1, -1):
            a = al[(al["orden"] == orden) & (al["lado"] == lado)]
            x = dif(a, ct[ct["lado"] == lado])
            filas.append({"por": "orden en su rango", "valor": str(orden), "aviso": C.LADOS[lado], "n": x["n"], "n_ef": C.n_ef(a, "r12"), "x": x["x"], "li": x["li"], "ls": x["ls"], "p": x["p"], "neto": a["neto"].mean()})
    return pd.DataFrame(filas)


def celda_por_anio(al: pd.DataFrame, ct: pd.DataFrame, d: str = "D1", k: str = "1h", lado: int = -1) -> pd.DataFrame:
    """La celda que mas cerca se quedo, por anio y por moneda: ¿sale de un solo sitio?"""
    a, c = (x[(x["definicion"] == d) & (x["marco"] == k) & (x["lado"] == lado)] for x in (al[al["orden"] == 1], ct))
    filas = []
    for et, q in [("todo", None)] + [(s, s) for s in ACTIVOS] + [(str(y), y) for y in range(2020, 2026)]:
        f = lambda x, q=q: x if q is None else x[x["moneda"] == q] if isinstance(q, str) else x[L.a_fecha(x["e"].to_numpy()).year == q]  # noqa: E731
        u, w = f(a), f(c)
        x = dif(u, w)
        filas.append({"grupo": et, "n": x["n"], "x": x["x"], "li": x["li"], "ls": x["ls"], "p": x["p"], "bruto_12_velas_pb": (u["r12"] * u["s"]).mean() * 1e4, "con_barreras_pb": u["pb"].mean(), "neto_barreras_pb": u["neto"].mean()})
    return pd.DataFrame(filas)


def vida_util(rg: pd.DataFrame) -> pd.DataFrame:
    """Cuanto del rango queda por delante cuando ya se puede llamar rango: velas antes y despues de confirmarse."""
    g = rg[rg["motivo"] == 1].assign(antes=lambda t: t["j0"] - t["ini"] + 1, despues=lambda t: t["fin"] - t["j0"] - (L.VUELTA - 1))
    t = g.groupby(["definicion", "marco", "tramo"]).agg(rangos=("antes", "size"), velas_antes=("antes", "median"), velas_despues=("despues", "median"), altura_sigmas=("dS", "median"))
    return t.reset_index()


def netos(al: pd.DataFrame, ct: pd.DataFrame) -> pd.DataFrame:
    """La operacion con barreras en pb: bruto, neto y estres (2 pb mas), y cuantas veces toca +1,5 antes que -1 sigma, con el azar al lado."""
    filas = []
    for k in ("1h", "4h", "1d", "todos"):
        for lado, nom in C.LADOS.items():
            for tr in TR:
                a, c = (x[(x["lado"] == lado) & (x["tramo"] == tr) & ((x["marco"] == k) | (k == "todos"))] for x in (al, ct))
                n = L.media(a["neto"], a["mes"], np.unique(a["mes"]))
                filas.append({"marco": k, "aviso": nom, "tramo": tr, "n": len(a), "n_ef": C.n_ef(a, "r12"), "bruto_pb": a["pb"].mean(), "neto_pb": n["x"], "li": n["li"], "ls": n["ls"], "estres_pb": n["x"] - L.ESTRES,
                              "acierta": a["tp"].mean(), "acierta_azar": c["tp"].mean(), "a_favor_12_velas": (a["r12"] > 0).mean(), "a_favor_azar": (c["r12"] > 0).mean(), "neto_azar_pb": c["neto"].mean()})
    return pd.DataFrame(filas)


def main() -> None:
    al, ct, ru = C.lee("alertas"), C.lee("alertas_c"), C.lee("rupturas")
    rg, rc = C.lee("rangos"), C.lee("rangos_c")
    f1 = pd.read_csv(C.AQUI / "tablas" / "F1.tsv", sep="\t")
    for nom, t in (("netos", netos(al[al["orden"] == 1], ct)), ("control_b", control_b(al[al["orden"] == 1], ru)), ("vuelta", vuelta(rg, rc)), ("potencia", coste_en_sigmas(al[al["orden"] == 1], f1)),
                   ("partes", partes(al, ct)), ("celda_cercana", celda_por_anio(al, ct)), ("vida_util", vida_util(rg))):
        C.escribe(t, nom)
        print(nom, t.round(3).to_string(index=False), sep="\n")


if __name__ == "__main__":
    main()
