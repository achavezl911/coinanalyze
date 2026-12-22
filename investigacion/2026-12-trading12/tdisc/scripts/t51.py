"""T51 · rejilla simulada de entradas con su contexto y banco T51-Q1..Q5 (preregistro/T51.md y T51b.md). Pide antes `t52.py avisos`."""
from __future__ import annotations

import cambios as K
import comun as C
import numpy as np
import pandas as pd
import t52
import t53

DECIDE = ("ajuste", "seleccion")
MULT = {"BTC": 0.8568739775, "ETH": 0.670029306, "SOL": 0.4642450935}  # k de 24 h, MULTIPLICADORES.tsv
MUESTRA = "/home/impl/muestra-mercado/20261214-1425"
Z2 = (1.959964 + 0.841621) ** 2  # 5 % bilateral y potencia del 80 %
NULA = "nula por construccion"  # el corte no mira el lado y la rejilla entra en los dos: la media es -coste siempre (T51b.md)


def ns(s) -> np.ndarray:
    return pd.Series(s).map({x: i for i, x in enumerate(C.ACTIVOS)}).to_numpy()


def contexto(px: C.Precio, e: np.ndarray) -> pd.DataFrame:
    """Lo que se sabia al entrar en cada e (marcas horarias)."""
    av, ra = pd.read_parquet(t52.AVISOS), pd.read_parquet(t52.RANGOS)
    ten = av[(av["s"] == px.s) & (av["clase"] == "tendencia_4h")].sort_values("e")
    emp = t53.empuje(px.s, np.arange(1440, px.n + 1, 60), 240).set_index("e").reindex(e)
    f, c = emp["z_fut"].to_numpy(), emp["z_con"].to_numpy()
    with np.errstate(invalid="ignore"):
        con = np.abs(c) > np.abs(f)
        mayor = np.where(con, c, f)
        quien = np.where(~np.isfinite(f + c), "sin dato", np.where(np.abs(mayor) < 0.5, "nadie", np.where(con, "contado", "futuros")))
    return pd.DataFrame({"s": px.s, "e": e, "sig": C.sigma_en(px.sig, e, 1440), "ter": C.tercil(px.sig, e), "sesion": C.sesion(e), "tend": K.estado_en(ten, e),
                         "rango": K.en_rango(ra[ra["s"] == px.s].reset_index(drop=True), e), "quien": quien, "signo": np.where(np.isfinite(mayor), np.sign(mayor), 0)})


def rejilla(precios: dict, tramos=DECIDE) -> pd.DataFrame:
    tro = []
    for s, px in precios.items():
        d = contexto(px, np.arange(1440, px.n, 60))
        d["tramo"] = C.tramo_de(d["e"], 1440)
        d = d[np.isin(d["tramo"], tramos) & np.isfinite(d["sig"])].reset_index(drop=True)
        for lado in (1, -1):
            b = MULT[s] * d["sig"]
            o = C.posiciones(px, d["e"], lado, b, b, 1440)
            tro.append(pd.concat([d.assign(lado=lado), o[["sal", "res", "pb", "fund", "neto", "mae", "mfe"]]], axis=1))
    d = pd.concat(tro, ignore_index=True)
    d["mae_sig"], d["mfe_sig"], d["horas"] = d["mae"] / d["sig"], d["mfe"] / d["sig"], (d["sal"] + 1) / 60
    d["n_s"], d["l"], d["tri"], d["hora"] = ns(d["s"]), (d["lado"] + 1) // 2, C.trimestre_de(d["e"]) - 8000, d["e"] % 1440 // 60
    d["volatilidad"] = d["ter"].map({**t53.TERCIL, -1: "sin historia"})
    d["tendencia"] = np.select([d["tend"] * d["lado"] > 0, d["tend"] * d["lado"] < 0], ["a favor", "en contra"], "sin tendencia")
    d["rango"] = np.where(d["rango"] >= 0, "dentro", "fuera")
    va = d["signo"] * d["lado"]
    d["empuje"] = np.where(np.isin(d["quien"], ["nadie", "sin dato"]), d["quien"], np.where(va > 0, "a favor", "en contra"))
    return d


def resumen(w: pd.DataFrame, todos: np.ndarray) -> dict:
    r = C.media(w["neto"], C.mes_de(w["e"]), todos)
    v = w["neto"].dropna()
    return {"n": r["n"], "n_ef": C.n_efectivo(w["e"], 1440), "gana": (w["res"] == 1).mean(), "stop": (w["res"] == -1).mean(), "acierto_neto": (v > 0).mean(), "bruto_pb": w["pb"].mean(),
            "neto_pb": r["x"], "li": r["li"], "ls": r["ls"], "neto_estres_pb": r["x"] - C.ESTRES, "desv_pb": v.std(), "mae_sig": w["mae_sig"].mean(), "mfe_sig": w["mfe_sig"].mean(),
            "horas": w["horas"].mean()}


def por_celda(dif: float, sa: float, sb: float) -> float:
    """Operaciones por celda para separar dos medias con diferencia `dif` (80 % de potencia, 5 % bilateral)."""
    return np.ceil(Z2 * (sa**2 + sb**2) / dif**2) if dif else np.inf


def principal(d: pd.DataFrame, reg: C.Registro, tramos=DECIDE) -> None:
    hip = {"tendencia": ("tendencia", "a favor", "en contra"), "volatilidad": ("volatilidad", "movido", "tranquilo"), "rango": ("rango", "dentro", "fuera"),
           "empuje": ("empuje", "a favor", "en contra")}
    celdas, pot = [], []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        for h, (col, x, y) in hip.items():
            t = C.a_fecha(g["e"]).year if h == "volatilidad" else g["tri"]
            est = pd.Series(C.estratos(g["n_s"], g["l"], t, g["hora"]), index=g.index)
            a, b = g[g[col] == x], g[g[col] == y]
            r = C.contra(a["neto"], C.mes_de(a["e"]), est[a.index], b["neto"], C.mes_de(b["e"]), est[b.index], todos)
            reg.pon("T51", h, tramo, r, min(C.n_efectivo(a["e"], 1440), C.n_efectivo(b["e"], 1440)), "pb netos", f"rejilla simulada: {x} - {y}",
                    estado=NULA if h in ("volatilidad", "rango") else "preregistrada")
            sa, sb = a["neto"].std(), b["neto"].std()
            vista = np.nan if h in ("volatilidad", "rango") else r["x"]
            pot.append({"tramo": tramo, "comparacion": f"{x} - {y} ({h})", "diferencia_vista_pb": vista, "desv_a_pb": sa, "desv_b_pb": sb,
                        "por_celda_para_la_vista": por_celda(vista, sa, sb), **{f"por_celda_para_{q:g}_pb": por_celda(q, sa, sb) for q in (12.5, 25, 50)}})
        celdas.append({"tramo": tramo, "corte": "todo", "celda": "todo", **resumen(g, todos)})
        for col in ("s", "lado", "sesion", "volatilidad", "tendencia", "rango", "quien", "empuje", "hora"):
            celdas += [{"tramo": tramo, "corte": col, "celda": v, **resumen(w, todos)} for v, w in g.groupby(col)]
    C.escribe(pd.DataFrame(celdas), "T51_celdas", 4)
    C.escribe(pd.DataFrame(pot), "T51_potencia", 4)


def soportes(b: dict, sig: np.ndarray) -> pd.DataFrame:
    """Minimos de pivote de 4 h confirmados: nace (minuto en que existe), nivel y sigma del dia en que nace."""
    v = C.velas(b, 240, ("h", "l", "c"))
    p = C.pivotes(-v["l"], 3)
    nace = (p + 4) * 240
    ok = nace <= len(b["c"])
    d = pd.DataFrame({"nace": nace[ok], "nivel": v["l"][p[ok]], "sig": C.sigma_en(sig, nace[ok], 1440)})
    return d[np.isfinite(d["sig"])].reset_index(drop=True)


def toques(b: dict, niveles: pd.DataFrame, dura: int = 30 * 1440) -> pd.DataFrame:
    """(nivel, orden, e): cada toque desde arriba, con el minuto siguiente como entrada. Muere con un cierre 0,25 sigma por debajo."""
    out = []
    n = len(b["c"])
    for k, (nace, L, s) in enumerate(niveles[["nace", "nivel", "sig"]].to_numpy()):
        a, z = int(nace), min(int(nace) + dura, n)
        h, lo, c = (b[x][a:z] for x in ("h", "l", "c"))
        with np.errstate(invalid="ignore"):
            muere = np.flatnonzero(c < L * (1 - 0.25 * s))
            fin = muere[0] if len(muere) else z - a
            lejos, cerca = np.flatnonzero(h[:fin] >= L * (1 + 0.5 * s)), np.flatnonzero(lo[:fin] <= L * (1 + 0.1 * s))
        t, orden = -1, 0
        while True:
            i = np.searchsorted(lejos, t, side="right")
            if i == len(lejos):
                break
            j = np.searchsorted(cerca, lejos[i], side="right")
            if j == len(cerca):
                break
            t, orden = int(cerca[j]), orden + 1
            out.append((k, orden, a + t + 1))
    return pd.DataFrame(out, columns=["k", "orden", "e"])


def q1(precios: dict, reg: C.Registro, tramos=DECIDE) -> None:
    rng = np.random.default_rng(C.SEMILLA)
    tro = []
    for s, px in precios.items():
        r = soportes(px.b, px.sig)
        falso = r.loc[r.index.repeat(2)].reset_index(drop=True)
        falso["nivel"] *= 1 + rng.choice([-1, 1], len(falso)) * rng.uniform(0.3, 1.0, len(falso)) * falso["sig"]
        for que, x in (("soporte", r), ("falso", falso)):
            t = toques(px.b, x)
            t = t[t["e"] < px.n].drop_duplicates("e").reset_index(drop=True)  # dos niveles tocados en el mismo minuto son una entrada
            e = t["e"].to_numpy()
            sig = C.sigma_en(px.sig, e, 1440)
            o = C.posiciones(px, e, 1, 0.5 * sig, 0.5 * sig, 1440)
            tro.append(pd.DataFrame({"s": s, "que": que, "orden": t["orden"], "e": e, "tramo": C.tramo_de(e, 1440), "ter": C.tercil(px.sig, e), "neto": o["neto"], "pb": o["pb"], "res": o["res"],
                                     "mae": o["mae"] / sig, "mfe": o["mfe"] / sig}))
    d = pd.concat(tro, ignore_index=True)
    d["est"] = C.estratos(ns(d["s"]), C.trimestre_de(d["e"]), d["ter"] + 1)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        x = {(q, k): g[(g["que"] == q) & (g["orden"] == k)] for q in ("soporte", "falso") for k in (1, 2)}
        for nom, a, b in (("a_segundo-primero", ("soporte", 2), ("soporte", 1)), ("b_primero-falso", ("soporte", 1), ("falso", 1)), ("c_segundo-falso", ("soporte", 2), ("falso", 2))):
            a, b = x[a], x[b]
            r = C.contra(a["neto"], C.mes_de(a["e"]), a["est"], b["neto"], C.mes_de(b["e"]), b["est"], todos)
            reg.pon("T51-Q", f"Q1{nom}", tramo, r, C.n_efectivo(a["e"], 1440), "pb netos", "largo en el toque del soporte, rejilla simulada")
        g = g.assign(toque=np.where(g["orden"] >= 3, "3 o mas", g["orden"].astype(str)))
        for (que, k), w in g.groupby(["que", "toque"]):
            r = C.media(w["neto"], C.mes_de(w["e"]), todos)
            det.append({"tramo": tramo, "nivel": que, "toque": k, "n": r["n"], "objetivo": (w["res"] == 1).mean(), "stop": (w["res"] == -1).mean(), "bruto_pb": w["pb"].mean(), "neto_pb": r["x"], "li": r["li"],
                        "ls": r["ls"], "mae_sig": w["mae"].mean(), "mfe_sig": w["mfe"].mean()})
    C.escribe(pd.DataFrame(det), "T51_Q1", 4)


def q2(d: pd.DataFrame, reg: C.Registro, tramos=DECIDE) -> None:
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        est = pd.Series(C.estratos(g["n_s"], g["l"], g["tri"]), index=g.index)
        b = g[g["sesion"] == "eeuu"]
        for nom, x in (("a_madrugada", "madrugada"), ("b_finde", "finde")):
            a = g[g["sesion"] == x]
            r = C.contra(a["neto"], C.mes_de(a["e"]), est[a.index], b["neto"], C.mes_de(b["e"]), est[b.index], todos)
            reg.pon("T51-Q", f"Q2{nom}-eeuu", tramo, r, C.n_efectivo(a["e"], 1440), "pb netos", "misma entrada de la rejilla en otra sesion", estado=NULA)
            c, b2 = a[a["tendencia"] == "a favor"], b[b["tendencia"] == "a favor"]
            r = C.contra(c["neto"], C.mes_de(c["e"]), est[c.index], b2["neto"], C.mes_de(b2["e"]), est[b2.index], todos)
            reg.pon("T51-Q", f"Q2{nom[0]}_con_lado", tramo, r, C.n_efectivo(c["e"], 1440), "pb netos", f"a favor de la tendencia de 4 h: {x} - eeuu")
            r = C.contra(a["mae_sig"], C.mes_de(a["e"]), est[a.index], b["mae_sig"], C.mes_de(b["e"]), est[b.index], todos)
            reg.pon("T51-Q", f"Q2{nom[0]}_mae", tramo, r, C.n_efectivo(a["e"], 1440), "sigmas", f"maximo en contra hasta salir: {x} - eeuu")


def q3() -> None:
    """Minutos de la muestra de mercado con algun campo del contexto ausente, viejo o escrito tarde."""
    import duckdb

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")

    def lee(tabla: str, quien: str, donde: str = "true") -> pd.DataFrame:
        return con.execute(f"select {quien} as s, epoch(ts)::bigint // 60 as t from read_csv('{MUESTRA}/{tabla}.csv.gz', sample_size = 100000) where {donde} order by 1, 2").df()

    fuentes = {"precio": (lee("ohlcv", "symbol[1:3]", "interval = '1min'"), 1, 2), "contado": (lee("spot_trades_agg", "symbol[1:3]"), 1, 2), "futuros": (lee("futures_trades_agg", "symbol[1:3]"), 1, 2),
               "OI": (lee("open_interest", "symbol[1:3]"), 5, 10), "funding": (lee("funding_rate", "symbol[1:3]"), 5, 10), "funding previsto": (lee("predicted_funding_rate", "symbol[1:3]"), 5, 10)}
    a, z = (int(pd.Timestamp(x, tz="UTC").timestamp() // 60) for x in ("2026-12-07 15:00", "2026-12-14 14:25"))
    m = np.arange(a, z)
    filas, total = [], []
    for s in C.ACTIVOS:
        mal = np.zeros(len(m), dtype=bool)
        for nom, (d, dura, tope) in fuentes.items():
            fin = np.unique(d.loc[d["s"] == s, "t"].to_numpy()) + dura  # el periodo se conoce al cerrar
            k = np.searchsorted(fin, m, side="right") - 1
            edad = np.where(k >= 0, m - fin[np.maximum(k, 0)], 10**6)
            x = edad > tope
            mal |= x
            filas.append({"moneda": s, "campo": nom, "minutos": len(m), "ausente_o_viejo": x.mean(), "edad_p99_min": np.quantile(edad, 0.99), "peor_edad_min": int(edad.max())})
        for nom, tabla, desde in (("order-flow, alguna bolsa", "orderflow_cobertura", a - 1), ("libro, alguna bolsa", "libro_cobertura", z - 3 * 1440)):
            d = con.execute(f"select venue, epoch(ts)::bigint // 60 as t, segundos, epoch(escrito) - epoch(ts) - 60 as tarda from read_csv('{MUESTRA}/{tabla}.csv.gz', sample_size = 100000)"
                            f" where symbol = '{s}'").df()
            x = np.zeros(len(m), dtype=bool)
            for _, g in d.groupby("venue"):
                bien = np.arange(a - 1, z) < desde  # antes de `desde` un minuto sin fila es uno completo ya borrado (app/libro.py:1031)
                g = g[(g["t"] >= a - 1) & (g["t"] < z)]
                bien[g["t"].to_numpy() - (a - 1)] = (g["segundos"] >= 30).to_numpy()
                x |= ~bien[: len(m)]
            mal |= x
            filas.append({"moneda": s, "campo": nom, "minutos": len(m), "ausente_o_viejo": x.mean(), "tarda_mediana_s": d["tarda"].median(), "tarda_p99_s": d["tarda"].quantile(0.99), "bolsas": d["venue"].nunique()})
        total.append({"moneda": s, "campo": "al menos uno", "minutos": len(m), "ausente_o_viejo": mal.mean()})
    C.escribe(pd.DataFrame(filas + total), "T51_Q3", 4)


def q4(d: pd.DataFrame, reg: C.Registro, tramos=DECIDE) -> None:
    det = []
    d = d[(d["empuje"] == "a favor") & d["ter"].isin([0, 2])]
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        est = pd.Series(C.estratos(g["n_s"], g["l"], C.a_fecha(g["e"]).year), index=g.index)
        x = {(q, t): g[(g["quien"] == q) & (g["ter"] == t)] for q in ("contado", "futuros") for t in (0, 2)}
        a, b = x["contado", 0], x["futuros", 2]
        r = C.contra(a["neto"], C.mes_de(a["e"]), est[a.index], b["neto"], C.mes_de(b["e"]), est[b.index], todos)
        reg.pon("T51-Q", "Q4_contado_tranquilo-futuros_movido", tramo, r, min(C.n_efectivo(w["e"], 1440) for w in (a, b)), "pb netos", "quien empuja va a favor de la entrada")
        for (q, t), w in x.items():
            det.append({"tramo": tramo, "empuja": q, "mercado": t53.TERCIL[t], **resumen(w, todos)})
        sa, sb = a["neto"].std(), b["neto"].std()
        det.append({"tramo": tramo, "empuja": "OPERACIONES POR CELDA", "mercado": "para separar 12,5 / 25 / 50 pb y la diferencia vista", "n": por_celda(12.5, sa, sb), "n_ef": por_celda(25, sa, sb),
                    "gana": por_celda(50, sa, sb), "stop": por_celda(r["x"], sa, sb), "neto_pb": r["x"]})
    C.escribe(pd.DataFrame(det), "T51_Q4", 5)


def tercio(px: C.Precio, e: np.ndarray) -> np.ndarray:
    """+1 si el precio de entrada esta en el tercio de abajo del rango vivo, -1 en el de arriba, 0 en medio."""
    ra = pd.read_parquet(t52.RANGOS)
    ra = ra[ra["s"] == px.s].reset_index(drop=True)
    k = K.en_rango(ra, e)
    lo, hi = (ra[x].to_numpy()[np.maximum(k, 0)] for x in ("lo", "hi"))
    p = (C.ultimo(px.b["c"], 2)[e] - lo) / (hi - lo)
    return np.where((k >= 0) & (p < 1 / 3), 1, np.where((k >= 0) & (p > 2 / 3), -1, 0))


def q5(precios: dict, d: pd.DataFrame, reg: C.Registro, nombre: str, que: str, estado: str, tabla: str, tramos=DECIDE) -> None:
    tro = []
    cortes = [240, 480, 720, 1440, 2880]
    for s, px in precios.items():
        g = d[(d["s"] == s) & (d["rango"] == "dentro")]
        g = g[(C.tramo_de(g["e"], 4320) == g["tramo"])][["s", "e", "lado", "sig", "tramo"]].reset_index(drop=True)
        b = MULT[s] * g["sig"]
        largo = C.posiciones(px, g["e"], g["lado"], b, b, 4320)
        g["sin_corte"], g["sal"] = largo["neto"], largo["sal"]
        for m in cortes:
            g[f"c{m}"] = C.posiciones(px, g["e"], g["lado"], b, b, m)["neto"]
        tro.append(g)
    x = pd.concat(tro, ignore_index=True)
    det = []
    for tramo in tramos:
        g, todos = x[x["tramo"] == tramo], C.bloques(tramo)
        det.append({"tramo": tramo, "corte_horas": "sin corte", "n": len(g), "neto_pb": g["sin_corte"].mean(), "desv_pb": g["sin_corte"].std(), "p5_pb": g["sin_corte"].quantile(0.05)})
        for m in cortes:
            bl = C.mes_de(g["e"])
            r = C.media(g[f"c{m}"] - g["sin_corte"], bl, todos)
            reg.pon("T51-Q", nombre.format(m // 60), tramo, r, C.n_efectivo(g["e"], 4320), "pb netos", que, estado=estado)
            v = g[g["sal"] >= m]
            q = C.media(v["sin_corte"] - v[f"c{m}"], C.mes_de(v["e"]), todos)
            det.append({"tramo": tramo, "corte_horas": m // 60, "n": r["n"], "neto_pb": g[f"c{m}"].mean(), "desv_pb": g[f"c{m}"].std(), "p5_pb": g[f"c{m}"].quantile(0.05), "corte-sin_corte": r["x"], "li": r["li"], "ls": r["ls"],
                        "siguen_abiertas": len(v) / len(g), "les_queda_pb": q["x"], "queda_li": q["li"], "queda_ls": q["ls"]})
    C.escribe(pd.DataFrame(det), tabla, 4)


def con_lado(d: pd.DataFrame, reg: C.Registro, tramos=DECIDE) -> None:
    """T51b: volatilidad y rango con la entrada a favor de la tendencia de 4 h, que si tiene lado."""
    det = []
    d = d[d["tendencia"] == "a favor"]
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        for h, col, x, y, t in (("volatilidad_con_lado", "volatilidad", "movido", "tranquilo", C.a_fecha(g["e"]).year), ("rango_con_lado", "rango", "dentro", "fuera", g["tri"])):
            est = pd.Series(C.estratos(g["n_s"], g["l"], t), index=g.index)
            a, b = g[g[col] == x], g[g[col] == y]
            r = C.contra(a["neto"], C.mes_de(a["e"]), est[a.index], b["neto"], C.mes_de(b["e"]), est[b.index], todos)
            reg.pon("T51", h, tramo, r, min(C.n_efectivo(a["e"], 1440), C.n_efectivo(b["e"], 1440)), "pb netos", f"a favor de la tendencia de 4 h: {x} - {y}")
        for col in ("sesion", "volatilidad", "rango", "s", "lado"):
            det += [{"tramo": tramo, "corte": col, "celda": v, **resumen(w, todos)} for v, w in g.groupby(col)]
    C.escribe(pd.DataFrame(det), "T51_a_favor", 4)


def main() -> None:
    precios = {s: C.Precio(s) for s in C.ACTIVOS}
    reg = C.Registro("T51")
    d = rejilla(precios)
    print("rejilla", len(d), flush=True)
    principal(d, reg)
    q1(precios, reg)
    q2(d, reg)
    q3()
    q4(d, reg)
    q5(precios, d, reg, "Q5_corte_{}h", "cerrar por tiempo - no hacerlo, los dos lados dentro de un rango", NULA, "T51_Q5_dos_lados")
    con_lado(d, reg)
    vuelta = np.concatenate([tercio(precios[s], d.loc[d["s"] == s, "e"].to_numpy()) for s in C.ACTIVOS])
    q5(precios, d[vuelta == d["lado"]], reg, "Q5_vuelta_{}h", "vuelta al centro del rango: cerrar por tiempo - no hacerlo, la misma operacion", "preregistrada", "T51_Q5")
    t = reg.escribe("T51_contrastes")
    print(t.drop(columns=["tarea", "que", "estado", "neto"]).to_string())


if __name__ == "__main__":
    main()
