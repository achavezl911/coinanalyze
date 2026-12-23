"""Las preguntas del dueno (T59-Q1..Q12), familia FB con su propio Holm. Q5 es descriptiva y sale de fases.py y ficha.py."""
from __future__ import annotations

import construye as K
import contrastes as C
import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, carga

CORTOS = ("1h", "4h")  # 60 velas de 1d no caben en un bloque de un mes: la carrera al otro lado se agrupa sin 1d


def tarde(al: pd.DataFrame, retraso: int = 5) -> pd.DataFrame:
    """Neto entrando `retraso` minutos despues con las MISMAS barreras en precio y el mismo final. Si ya toco una, no se entra: 0."""
    trozos = []
    for s, g in al.groupby("moneda"):
        b = carga(s, series=["o", "h", "l", "c", "fund"])
        ac = np.r_[0, np.cumsum(np.nan_to_num(b["fund"]))] * 1e4
        sin = np.r_[0, np.cumsum(~np.isfinite(b["fund"]))]
        out = np.full(len(g), np.nan)
        for i, (e, lado, sig, m) in enumerate(zip(g["e"], g["lado"], g["s"], g["m"], strict=True)):
            fin = e + L.PLAZO * m
            p0, p = b["o"][e], b["o"][e + retraso]
            tp, sl = p0 * (1 + lado * L.TP * sig), p0 * (1 - lado * L.SL * sig)
            favor, contra = (b["h"], b["l"]) if lado > 0 else (b["l"], b["h"])
            gana, pierde = lado * (favor[e:fin] - tp) >= 0, lado * (contra[e:fin] - sl) <= 0
            if not np.isfinite(p0) or not np.isfinite(p):
                continue
            if gana[:retraso].any() or pierde[:retraso].any():
                out[i] = 0.0
                continue
            tg, tp_ = (int(np.argmax(q)) if q.any() else L.PLAZO * m for q in (gana, pierde))
            if tg == tp_ == L.PLAZO * m:
                sale, t = b["c"][fin - 1], L.PLAZO * m - 1
            else:
                t = min(tg, tp_)
                abre = b["o"][e + t]
                sale = tp if tg < tp_ else lado * min(lado * sl, lado * abre)
            z = min(e + t + 2, len(ac) - 1)
            if sin[z] == sin[e + retraso + 1]:
                out[i] = lado * (sale / p - 1) * 1e4 - lado * (ac[z] - ac[e + retraso + 1]) - L.COSTE
        trozos.append(g.assign(neto_tarde=out))
    return pd.concat(trozos)


def huecos(cada: int = 1440, largos=(1, 5, 30)) -> pd.DataFrame:
    """Un hueco de k minutos al dia, a una hora al azar: ¿que parte de las primeras alertas de 1h cambia o se pierde? (ajuste y seleccion)"""
    filas = []
    for s in ACTIVOS:
        b = carga(s, L.a_minuto(L.TRAMOS["seleccion"][1]), ["o", "h", "l", "c", "v"])

        def avisos(x):
            v = L.velas(x, 60)
            return {(d, r.lado, r.a) for d in L.DEFINICIONES for r in L.eventos(*L.rangos(v, d)).itertuples()}  # noqa: B023

        antes = avisos(b)
        for k in largos:
            rng = np.random.default_rng(L.SEMILLA + k)
            ini = np.arange(0, len(b["c"]) - cada, cada) + rng.integers(0, cada - k, len(range(0, len(b["c"]) - cada, cada)))
            ix = (ini[:, None] + np.arange(k)).ravel()
            x = {q: z.copy() for q, z in b.items()}
            for z in x.values():
                z[ix] = np.nan
            ahora = avisos(x)
            filas.append({"moneda": s, "minutos_perdidos_al_dia": k, "alertas": len(antes), "se_pierden": len(antes - ahora), "aparecen": len(ahora - antes)})
    return pd.DataFrame(filas)


def otras_largas(al: pd.DataFrame) -> np.ndarray:
    """1 si la proporcion de cuentas largas de las otras dos monedas, de media, pasa de su mediana de 30 dias; NaN si falta alguna."""
    r = {s: K.largos_de_mas(s) for s in ACTIVOS}
    out = np.full(len(al), np.nan)
    h = al["e"].to_numpy() // 60 - 1  # la ultima hora ya cerrada
    for s in ACTIVOS:
        q = (al["moneda"] == s).to_numpy()
        x = [np.where(h < len(r[o]), r[o][np.minimum(h, len(r[o]) - 1)], np.nan) for o in ACTIVOS if o != s]
        media = (x[0] + x[1]) / 2
        out[q] = np.where(np.isfinite(media), (media > 0).astype(float), np.nan)[q]
    return out


def mide(tr: str, al: pd.DataFrame, ct: pd.DataFrame, to: pd.DataFrame, tc: pd.DataFrame) -> list[dict]:
    a, c = al[al["tramo"] == tr], ct[ct["tramo"] == tr]
    ao, co = al[(al["tramo_o"] == tr) & al["marco"].isin(CORTOS)], ct[(ct["tramo_o"] == tr) & ct["marco"].isin(CORTOS)]
    to, tc = to[(to["tramo_o"] == tr) & to["marco"].isin(CORTOS)], tc[(tc["tramo_o"] == tr) & tc["marco"].isin(CORTOS)]
    filas = []

    def pon(q, que, r):
        filas.append({"pregunta": q, "que": que, **r})

    pon("Q1", "r12 springs - azar", C.contra_azar(a[a["lado"] == 1], c[c["lado"] == 1], "r12", "mes"))
    pon("Q2", "r12 upthrusts - azar", C.contra_azar(a[a["lado"] == -1], c[c["lado"] == -1], "r12", "mes"))
    pon("Q3", "r12 volumen bajo - alto", C.parte(a, c, a["vrel"] < 0, c["vrel"] < 0, a["vrel"].notna(), c["vrel"].notna(), "r12", "mes"))
    todos = np.unique(np.r_[a["mes"], c["mes"]])
    tup = [tuple(q for x in (a[a["marco"] == k], c[c["marco"] == k]) for q in (x["r12"], x["mes"], C.estrato(x))) for k in ("4h", "1h")]
    d = L.diferencia(*tup, todos)
    pon("Q4", "mejora r12 en 4h - en 1h", {**d, "n_ef": min(C.n_ef(a[a["marco"] == k], "r12") for k in ("4h", "1h"))})
    pon("Q6", "primer toque, exceso - azar", {**C.contra_azar(to, tc, "o_exceso", "mes"), "neto": to["o_neto"].mean(), "gana": to["o_gana"].mean(), "gana_azar": tc["o_gana"].mean()})
    pon("Q7", "r12 contado no rompe - si rompe", C.parte(a, None, a["contado"] == 0, None, a["contado"].notna(), None, "r12", "mes"))
    x, z = (q[(q["lado"] == 1) & (q["doi"] < 0)].assign(abs12=lambda t: t["r12"].abs()) for q in (a, c))
    pon("Q8", "|r12| springs con OI a la baja - azar igual", C.contra_azar(x, z, "abs12", "mes"))
    x, z = ao[ao["lado"] == 1], co[co["lado"] == 1]
    med = {"gana": x["o_gana"].mean(), "gana_azar": z["o_gana"].mean(), "toca_otro_lado": x["o_t_favor"].notna().mean(), "toca_azar": z["o_t_favor"].notna().mean(),
           "velas_mediana": x["o_t_favor"].median(), "velas_azar": z["o_t_favor"].median(), "neto": x["o_neto"].mean()}
    pon("Q9", "springs, exceso al techo - azar", {**C.contra_azar(x, z, "o_exceso", "mes"), **med})
    pon("Q10", "springs, exceso tras caida - tras subida", C.parte(x, None, x["previo"] < 0, None, x["previo"].notna(), None, "o_exceso", "mes"))
    h = a[a["marco"] == "1h"]
    r = L.media(h["neto_tarde"] - h["neto"], h["mes"], np.unique(h["mes"]))
    pon("Q11", "neto 5 min tarde - a tiempo", {**r, "n_ef": C.n_ef(h, "neto"), "neto": h["neto"].mean(), "neto_tarde": h["neto_tarde"].mean()})
    x = a[a["lado"] == 1]
    pon("Q12", "springs r12 otras con mas largos - resto", C.parte(x, None, x["otras"] == 1, None, x["otras"].notna(), None, "r12", "mes"))
    return filas


def main() -> None:
    al, ct = C.lee("alertas"), C.lee("alertas_c")
    al = al[al["orden"] == 1].reset_index(drop=True)
    al["otras"] = otras_largas(al)
    h = al["marco"] == "1h"
    al["neto_tarde"] = tarde(al[h])["neto_tarde"].reindex(al.index)
    to, tc = C.lee("toques"), C.lee("toques_c")
    partes = {}
    for tr in ("ajuste", "seleccion"):
        partes[tr] = pd.DataFrame(mide(tr, al, ct, to, tc)).set_index(["pregunta", "que"]).add_suffix(f"_{tr}")
    t = C.con_holm(partes["ajuste"].join(partes["seleccion"]).reset_index())
    t["clase"] = [C.clase(f) for _, f in t.iterrows()]
    C.escribe(t, "FB")
    print(t[["pregunta", "que", "clase"]].to_string())
    q = huecos()
    C.escribe(q, "huecos")


if __name__ == "__main__":
    main()
