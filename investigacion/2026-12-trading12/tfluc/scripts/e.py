"""T50, familias E1, E3, E4 y E5 (preregistro/E-quien-empuja.md) y la cobertura E6. Escribe tablas/E*.tsv."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import vara as V
from comun import (
    ACTIVOS,
    SALIDA,
    TABLAS,
    TRAMOS,
    a_minuto,
    anota,
    mes_de,
    pide,
    sesion,
    sigma_en,
    tercil,
)
from empuje import (
    DESDE,
    INTERCAMBIO,
    barajado,
    indicador,
    lider,
    meses_sin_dato,
    prepara,
    productos,
    reparto,
    series,
    sumas,
    tipifica,
    velas,
)

MARCOS = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}
SEMANA = 10080
SEMANAS_MINIMAS = 30  # enmienda 1: con menos, la celda no se lee
T, SUF = pide(sys.argv[1:])


def limites(t: str) -> tuple[int, int]:
    a, z = TRAMOS[t]
    return max(a_minuto(a), DESDE), a_minuto(z)


def _ic(x: float, bs: np.ndarray) -> dict:
    lo, hi, p = V._p(x, bs)
    return {"efecto": x, "li": lo, "ls": hi, "p": p}


def por_semana(v: dict, m: int, t: str, mascara=None, tip: bool = True):
    """Diez sumas por semana de las velas validas del tramo (tipificadas dentro de cada mes). En la lectura futura, sin los meses de la enmienda 1."""
    a, z = limites(t)
    q = v["ok"] & (v["e"] >= a) & (v["e"] + m <= z)
    if t == "futuro" and mascara is None:
        q[q] = ~np.isin(mes_de(v["e"][q]), meses_sin_dato(v, m, a, z))
    e = v["e"][q]
    y = {k: tipifica(v[k][q], mes_de(e)) if tip else v[k][q] for k in ("r", "F", "S")}
    sem = (e - a) // SEMANA
    k = int((z - a - 1) // SEMANA) + 1
    x = productos(y["r"], y["F"], y["S"])
    if mascara is None:
        return sumas(x, sem, k)
    return [sumas(x[g], sem[g], k) for g in mascara(e, v["r"][q])]


def enmienda(fila: dict, v: dict, m: int, t: str, semanas: int) -> dict:
    """En la lectura futura dice los meses que han salido por la regla del mes y, con menos de 30 semanas, deja la celda sin cifra."""
    if t != "futuro":
        return fila
    if semanas < SEMANAS_MINIMAS:
        fila |= dict.fromkeys(("valor", "control", "efecto", "li", "ls", "p"), np.nan) | {"n_ef": semanas, "nota": f"no se lee: {semanas} semanas"}
    if fuera := meses_sin_dato(v, m, *limites(t)):
        fila["nota"] += "; meses sin dato: " + ", ".join(f"{x // 12}-{x % 12 + 1:02d}" for x in fuera)
    return fila


def e1() -> None:
    filas = []
    for s in ACTIVOS:
        for precio in ("medio", "futuros", "contado"):
            z = series(s, precio=precio)
            for nom, m in MARCOS.items():
                v = velas(z, m)
                for t in T:
                    x = por_semana(v, m, t)
                    x = x[x[:, 0] > 0] if x[:, 0].any() else x[:1]  # sin una sola vela, una semana vacia: la fila sale sin cifra
                    todo, w = reparto(x.sum(0)), V.pesos(len(x))
                    bs = reparto(w @ x)["parte"] - 50
                    sw = np.random.default_rng(V.SEMILLA).random((200, len(x), 1)) < 0.5
                    azar = reparto(np.where(sw, x[None, :, INTERCAMBIO], x[None]).sum(1))["parte"] - 50
                    filas.append(enmienda({"familia": "E1" if precio == "medio" else "E1-sens", "hipotesis": "parte de futuros menos 50", "celda": f"{s} {nom} precio={precio}",
                                  "estado": "preregistrado" if precio == "medio" else "sensibilidad", "tramo": t, "n": int(x[:, 0].sum()), "n_ef": len(x), "valor": todo["parte"],
                                  "control": 50, "unidad": "puntos de %", **_ic(todo["parte"] - 50, bs),
                                  "nota": f"R2 solo futuros {todo['r2f']:.3f}; solo contado {todo['r2s']:.3f}; juntos {todo['r2']:.3f}; p95 barajado {np.quantile(np.abs(azar), .95):.1f}"}, v, m, t, int((x[:, 0] > 0).sum())))
    anota(filas, f"E1{SUF}.tsv")


def e3() -> None:
    filas = []
    for s in ACTIVOS:
        z, sig = prepara(s)
        for nom in ("5m", "1h"):
            m = MARCOS[nom]
            v = velas(z, m)

            def grupos(e, r, sig=sig, m=m):
                t3, se, g = tercil(sig, e), sesion(e), np.abs(r) > 2 * sigma_en(sig, e, m)
                return [t3 == 2, t3 == 0, se == "finde", se == "eeuu", g, ~g]
            for t in T:
                x = por_semana(v, m, t, grupos)
                for j, c in enumerate(("movido menos calma", "finde menos eeuu", "vela grande menos resto")):
                    a, b = x[2 * j], x[2 * j + 1]
                    w = V.pesos(len(a))
                    pa, pb = reparto(a.sum(0)), reparto(b.sum(0))
                    filas.append({"familia": "E3", "hipotesis": c, "celda": f"{s} {nom}", "estado": "preregistrado", "tramo": t, "n": int(a[:, 0].sum()),
                                  "n_ef": int((a[:, 0] > 0).sum()), "valor": pa["parte"], "control": pb["parte"], "unidad": "puntos de %",
                                  **_ic(pa["parte"] - pb["parte"], reparto(w @ a)["parte"] - reparto(w @ b)["parte"]),
                                  "nota": f"n del comparador {int(b[:, 0].sum())}; R2 juntos {pa['r2']:.2f} contra {pb['r2']:.2f}"})
    anota(filas, f"E3{SUF}.tsv")


def e4() -> None:
    filas = []
    for s in ACTIVOS:
        v = velas(series(s), 5)
        for t in T:
            x = por_semana(v, 5, t, tip=False)
            q = reparto(x.sum(0))
            b = reparto(V.pesos(len(x)) @ x)
            with np.errstate(all="ignore"):
                filas.append(enmienda({"familia": "E4", "hipotesis": "ln(impacto contado / impacto futuros)", "celda": f"{s} 5m", "estado": "preregistrado", "tramo": t, "n": int(x[:, 0].sum()),
                              "n_ef": len(x), "valor": q["ls"] * 1e4, "control": q["lf"] * 1e4, "unidad": "ln; valor y control en pb por MUSD",
                              **_ic(np.log(q["ls"] / q["lf"]), np.log(b["ls"] / b["lf"])), "nota": f"razon {q['ls'] / q['lf']:.2f}"}, v, 5, t, int((x[:, 0] > 0).sum())))
    anota(filas, f"E4{SUF}.tsv")


def e5() -> None:
    filas, estados, normal = [], [], []
    azar = np.random.default_rng(V.SEMILLA)
    for s in ACTIVOS:
        z, sig = prepara(s)
        e = np.arange(DESDE, len(z["r"]) - 60, 60)
        d = indicador(z, sig, e)
        real, bar = barajado(z, 5, azar)
        d["nombra"] = np.isin(indicador(real, sig, e)["estado"], ["futuros", "spot"]).astype(float)
        d["nombra_b"] = np.isin(indicador(bar, sig, e)["estado"], ["futuros", "spot"]).astype(float)
        # minutos pares e impares: el lado de A en cada mitad cuando el indicador nombra lider
        x = productos(*(np.where(z["ok"], z[k], 0.0) for k in ("r", "F", "S"))) * z["ok"][:, None]
        ac = np.stack([np.vstack([np.zeros(10), np.cumsum(np.where((np.arange(len(x)) % 2 == j)[:, None], x, 0), 0)]) for j in (0, 1)])
        mitad = [reparto(ac[j][e] - ac[j][e - 60])["parte"] for j in (0, 1)]
        d["acuerdo"] = (mitad[0] - 50) * (mitad[1] - 50) > 0
        d["lider"] = lider(d["estado"].to_numpy())
        d["s"], d["tramo"] = s, ""
        for t in TRAMOS:
            a, f = limites(t)
            q = (e >= a + 60) & (e < f)
            d.loc[q, "tramo"] = t
            if t not in T:
                continue
            g = d[q & (d["estado"] != "sin dato").to_numpy()]
            sem = ((g["e"] - a) // SEMANA).to_numpy()
            r = V.media(g["nombra"] - g["nombra_b"], sem, np.arange((f - a - 1) // SEMANA + 1))
            filas.append({"familia": "E5", "hipotesis": "fraccion de horas con lider nombrado: real menos barajado", "celda": s, "estado": "preregistrado", "tramo": t, "n": r["n"], "n_ef": r["n"],
                          "valor": 100 * g["nombra"].mean(), "control": 100 * g["nombra_b"].mean(), "efecto": 100 * r["x"], "li": 100 * r["li"], "ls": 100 * r["ls"], "p": r["p"], "unidad": "puntos de %"})
            v = g["estado"].value_counts(normalize=True) * 100
            nom = g[g["estado"].isin(["futuros", "spot"])]
            cambio = np.flatnonzero(np.diff(g["lider"].to_numpy()) != 0)
            estados.append({"moneda": s, "tramo": t, "horas": len(g), "sin_dato_horas": int(q.sum() - len(g))} | {k: v.get(k, 0.0) for k in ("sin empuje", "no se explica", "no se distingue", "los dos", "futuros", "spot")}
                           | {"acuerdo_pares_impares_%": 100 * nom["acuerdo"].mean(), "n_nombra": len(nom), "horas_medianas_con_el_mismo_lider": float(np.median(np.diff(cambio))) if len(cambio) > 1 else np.nan,
                              "R2_mediano": g["r2"].median()})
        d.to_parquet(SALIDA / f"indicador_{s}.parquet")
        # lo normal de una hora: parte de futuros (A) en las horas con movimiento y flujo que lo explica, nombre o no nombre lider
        for t in T:
            x, y, xx = d.loc[(d["tramo"] == t) & ~d["estado"].isin(["sin dato", "sin empuje", "no se explica"]), ["A", "B", "X"]].to_numpy().T
            normal.append({"moneda": s, "tramo": t, "n": len(x)} | {f"A_p{q}": np.quantile(x, q / 100) for q in (10, 25, 50, 75, 90)} | {f"X_p{q}": np.quantile(xx, q / 100) for q in (10, 50, 90)}
                          | {"B_p50": np.median(y), "A_spot_mas_de_60_%": 100 * (x <= 40).mean(), "B_spot_mas_de_60_%": 100 * (y <= 40).mean(), "los_dos_spot_mas_de_60_%": 100 * ((x <= 40) & (y <= 40)).mean(),
                             "a_mas_de_20_puntos_%": 100 * (np.abs(x - y) > 20).mean()})
    pd.DataFrame(normal).to_csv(TABLAS / f"E5_normal{SUF}.tsv", sep="\t", index=False, float_format="%.4g")
    anota(filas, f"E5{SUF}.tsv")
    pd.DataFrame(estados).to_csv(TABLAS / f"E5_estados{SUF}.tsv", sep="\t", index=False, float_format="%.4g")


def e6() -> None:
    """Captura propia: volumen por mercado, y la parte de futuros con los seis publicos y con los nueve."""
    vol, filas = [], []
    seis = ["binance_usdm", "bybit_linear", "okx_swap", "binance_spot", "bybit_spot", "okx_spot"]
    for s in ACTIVOS:
        g = np.load(SALIDA / "base" / f"propio_{s}.npz")
        ini = int(g["ini"])
        nombres = [k[2:] for k in g.files if k.startswith("v_")]
        c = np.load(SALIDA / "base" / f"{s}_c.npy")[ini:]
        r = np.r_[np.nan, np.diff(pd.Series(np.log(c)).ffill(limit=5).to_numpy())]
        vivos = np.isfinite(g["v_binance_usdm"]) & np.isfinite(g["v_binance_spot"])
        tot = {k: float(np.nansum(np.where(vivos, g["v_" + k], np.nan))) for k in nombres}
        for tipo in ("futuros", "contado"):
            q = [k for k in nombres if k.endswith("spot") == (tipo == "contado")]
            for k in q:
                vol.append({"moneda": s, "tipo": tipo, "mercado": k, "MUSD_dia": tot[k] / vivos.sum() * 1440 / 1e6, "parte_del_tipo_%": 100 * tot[k] / sum(tot[j] for j in q),
                            "minutos_con_dato_%": 100 * float(np.isfinite(g["v_" + k])[vivos].mean()), "en_la_cinta_publica": k in seis})
        for conjunto, lista in (("seis", seis), ("nueve", nombres), ("nueve sin coinbase", [k for k in nombres if k != "coinbase_spot"])):
            # un mercado sin operaciones en un minuto no tiene fila: vale 0 solo si los dos de Binance estan capturando
            f, sp = (sum(np.where(vivos, np.nan_to_num(g["d_" + k]), np.nan) for k in lista if k.endswith("spot") == b) / 1e6 for b in (False, True))
            z = {"p": np.nancumsum(r), "r": r, "F": f, "S": sp, "ok": np.isfinite(r) & np.isfinite(f) & np.isfinite(sp)}
            v = velas(z, 5)
            q = v["ok"]
            y = {k: tipifica(v[k][q], np.zeros(q.sum())) for k in ("r", "F", "S")}
            dia = v["e"][q] // 1440
            x = sumas(productos(y["r"], y["F"], y["S"]), dia, int(dia.max()) + 1)
            x = x[x[:, 0] > 0]
            todo = reparto(x.sum(0))
            filas.append({"familia": "E6", "hipotesis": "parte de futuros menos 50 (precio del perpetuo de Binance)", "celda": f"{s} 5m {conjunto} mercados", "estado": "descriptivo", "tramo": "propia",
                          "n": int(x[:, 0].sum()), "n_ef": len(x), "valor": todo["parte"], "control": 50, "unidad": "puntos de %", **_ic(todo["parte"] - 50, reparto(V.pesos(len(x)) @ x)["parte"] - 50),
                          "nota": f"R2 {todo['r2']:.3f}"})
    pd.DataFrame(vol).to_csv(TABLAS / "E6_cobertura.tsv", sep="\t", index=False, float_format="%.4g")
    anota(filas, "E6.tsv")


if __name__ == "__main__":
    TABLAS.mkdir(exist_ok=True)
    for f in (e1, e3, e4, e5, e6) if "ajuste" in T else (e1, e4, e5):
        f()
        print(f.__name__, "hecho", flush=True)
