"""T52 · frecuencia, valor y banco de los avisos de «que cambio» (preregistro/T52.md). Uso: t52.py avisos | mide."""
from __future__ import annotations

import sys

import cambios as K
import comun as C
import numpy as np
import pandas as pd
import t53

DECIDE = ("ajuste", "seleccion")
TOPE_SEMANA = 10
AVISOS = C.SALIDA / "avisos.parquet"
RANGOS = C.SALIDA / "rangos.parquet"


def construye() -> None:
    av, ra = [], []
    for s in C.ACTIVOS:
        t = K.todos(s)
        ra.append(t.pop("_rangos").assign(s=s))
        av += [d.assign(s=s, clase=k) for k, d in t.items()]
        print(s, {k: len(d) for k, d in t.items()}, flush=True)
    pd.concat(av, ignore_index=True).to_parquet(AVISOS)
    pd.concat(ra, ignore_index=True).to_parquet(RANGOS)


def avisos(tramos=DECIDE) -> pd.DataFrame:
    d = pd.read_parquet(AVISOS)
    d["tramo"] = C.tramo_de(d["e"])
    return d[np.isin(d["tramo"], tramos)].reset_index(drop=True)


def frecuencia(d: pd.DataFrame, tramos=DECIDE) -> list[str]:
    """Avisos por semana y moneda, desde el primero de cada clase y moneda. Devuelve las clases que quedan."""
    filas = []
    for (c, s), g in pd.read_parquet(AVISOS).groupby(["clase", "s"]):
        ini = g["e"].min()
        for tramo in tramos:
            a, z = (C.a_minuto(x) for x in C.TRAMOS[tramo])
            w = g[(g["e"] >= a) & (g["e"] < z)]
            sem = (z - max(a, ini)) / 10080
            por = np.bincount(((w["e"] - max(a, ini)) // 10080).to_numpy(dtype=int), minlength=int(sem) + 1) if len(w) else np.zeros(1)
            filas.append({"clase": c, "tramo": tramo, "moneda": s, "avisos": len(w), "por_semana": len(w) / sem, "semana_p95": np.quantile(por, 0.95)})
    t = pd.DataFrame(filas)
    tope = t.groupby("clase")["por_semana"].max()
    t["descartada"] = np.where(t["clase"].map(tope) > TOPE_SEMANA, "si", "no")
    C.escribe(t, "T52_frecuencia", 4)
    print(t.pivot_table(index="clase", columns=["tramo", "moneda"], values="por_semana").round(2).to_string(), flush=True)
    return [c for c in K.CLASES if c in tope.index and tope[c] <= TOPE_SEMANA]


def marcas(px: C.Precio, e: np.ndarray, tramos=DECIDE, plazos=(120, 240, 480, 1440, 2880, 4320)) -> pd.DataFrame:
    """Desenlaces de cada e: recorrido maximo de 24 h en sigma_d y retorno a cada plazo en sigmas del plazo (NaN si cruza el tramo)."""
    d = pd.DataFrame({"s": px.s, "e": e, "tramo": C.tramo_de(e)})
    d = d[np.isin(d["tramo"], tramos)].reset_index(drop=True)
    e = d["e"].to_numpy()
    sig = C.sigma_en(px.sig, e, 1440)
    ult = C.ultimo(px.b["c"], 5)
    p0 = px.entra(e)
    for m in plazos:
        v = (C.tramo_de(e, m) == d["tramo"]) & (e + m <= px.n)
        d[f"r{m}"] = np.where(v, (ult[np.minimum(e + m, px.n)] / p0 - 1) / C.sigma_en(px.sig, e, m), np.nan)
    sube, baja = t53.recorrido_max(px, e, 1440)
    d["mag"] = np.where(C.tramo_de(e, 1440) == d["tramo"], np.maximum(sube, baja) / sig, np.nan)
    hi, lo = C.extremo_movil(px.b["h"], 240, False)[e], C.extremo_movil(px.b["l"], 240, True)[e]
    d["antes"] = np.log(hi / lo) / C.sigma_en(px.sig, e, 240)
    return d


def estratos_de(d: pd.DataFrame, cortes: dict) -> pd.DataFrame:
    q = np.full(len(d), -1)
    for s, c in cortes.items():
        k = (d["s"] == s).to_numpy()
        q[k] = np.where(np.isfinite(d["antes"][k]), np.searchsorted(c, d["antes"][k]), -1)
    ns = d["s"].map({s: i for i, s in enumerate(C.ACTIVOS)}).to_numpy()
    tri = C.trimestre_de(d["e"])
    return d.assign(quintil=q, est_mag=((ns * 1000 + tri % 1000) * 4 + (d["e"].to_numpy() % 1440) // 360) * 6 + q + 1, est_dir=ns * 10_000_000 + C.celda(d["e"]))


def universo(precios: dict, av: pd.DataFrame, tramos=DECIDE) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(todas las marcas horarias, los avisos) con sus desenlaces y estratos; los quintiles se cortan con el ajuste."""
    u = pd.concat([marcas(px, np.arange(1440, px.n, 60), tramos) for px in precios.values()], ignore_index=True)
    cortes = {s: np.nanquantile(g.loc[g["tramo"] == "ajuste", "antes"], [0.2, 0.4, 0.6, 0.8]) for s, g in u.groupby("s")} if "ajuste" in tramos else pd.read_pickle(C.SALIDA / "cortes_t52.pkl")
    if "ajuste" in tramos:
        pd.to_pickle(cortes, C.SALIDA / "cortes_t52.pkl")
    a = []
    for s, g in av.groupby("s"):
        x, inv = np.unique(g["e"], return_inverse=True)
        m = marcas(precios[s], x, tramos).set_index("e").reindex(x).reset_index()
        a.append(pd.concat([g.reset_index(drop=True), m.iloc[inv].reset_index(drop=True).drop(columns=["s", "e", "tramo"])], axis=1))
    return estratos_de(u, cortes), estratos_de(pd.concat(a, ignore_index=True), cortes)


def contrastes(u: pd.DataFrame, a: pd.DataFrame, quedan: list[str], reg: C.Registro, tramos=DECIDE) -> None:
    det = []
    for tramo in tramos:
        gu, ga, todos = u[u["tramo"] == tramo], a[a["tramo"] == tramo], C.bloques(tramo)
        bu = C.mes_de(gu["e"])
        for c in quedan:
            w = ga[ga["clase"] == c]
            b, n = C.mes_de(w["e"]), C.n_efectivo(w.loc[w["mag"].notna(), "e"], 1440)
            r = C.contra(w["mag"], b, w["est_mag"], gu["mag"], bu, gu["est_mag"], todos)
            reg.pon("T52", f"MAG_{c}", tramo, r, n, "sigma_d", "recorrido de 24 h, contra marcas con el mismo movimiento previo")
            fila = {"clase": c, "tramo": tramo, "n": r["n"], "n_ef": n, "MAG": w["mag"].mean(), "MAG_contra_control": r["x"], "MAG_li": r["li"], "MAG_ls": r["ls"]}
            r = C.contra(w["mag"], b, w["est_dir"], gu["mag"], bu, gu["est_dir"], todos)
            fila |= {"MAG_contra_misma_hora": r["x"]}
            if c in K.CON_LADO:
                r = lado_contra(w, gu, 1440, todos)
                reg.pon("T52", f"DIR_{c}", tramo, r, n, "sigma_d", "retorno a 24 h desde el lado del aviso, contra la misma hora")
                fila |= {"DIR": (w["lado"] * w["r1440"]).mean(), "DIR_contra_control": r["x"], "DIR_li": r["li"], "DIR_ls": r["ls"]}
            det.append(fila)
    C.escribe(pd.DataFrame(det), "T52_valor", 4)


def lado_contra(w: pd.DataFrame, gu: pd.DataFrame, m: int, todos: np.ndarray) -> dict:
    """Retorno desde el lado del aviso menos el de tomar ese mismo lado en todas las marcas de su celda."""
    col = f"r{m}"
    uu = pd.concat([gu.assign(l=x) for x in (1, -1)])
    return C.contra(w["lado"] * w[col], C.mes_de(w["e"]), w["est_dir"] * 2 + (w["lado"] > 0), uu["l"] * uu[col], C.mes_de(uu["e"]), uu["est_dir"] * 2 + (uu["l"] > 0), todos)


def q1(precios: dict, av: pd.DataFrame, reg: C.Registro, tramos=DECIDE) -> None:
    """EXPLORATORIO: en que fallan las rafagas alcistas, contra entrar en largo a cualquier hora del mismo grupo."""
    tro = []
    for s, px in precios.items():
        r = av[(av["s"] == s) & (av["clase"] == "rafaga") & (av["lado"] == 1)]["e"].to_numpy()
        for que, e in (("rafaga", r), ("cualquiera", np.arange(1440, px.n, 60))):
            tr = C.tramo_de(e, 240)
            e, tr = e[np.isin(tr, tramos)], tr[np.isin(tr, tramos)]
            con_sigma = np.isfinite(C.sigma_en(px.sig, e, 240))  # sin sigma no hay barreras y no se podria fallar
            e, tr = e[con_sigma], tr[con_sigma]
            sig = C.sigma_en(px.sig, e, 240)
            o = C.posiciones(px, e, 1, sig, sig, 240)
            b = C.carga(s, ["dspot", "oi"])
            falta = ~np.isfinite(C.suma_movil(b["dspot"], 60, 1.0)[e]) | ~np.isfinite(C.ultimo(b["oi"], 10)[e])
            h = e // 60 * 60
            lid = t53.empuje(s, np.arange(1440, px.n + 1, 60)).set_index("e")["lider"].reindex(h).to_numpy()
            tro.append(pd.DataFrame({"s": s, "que": que, "e": e, "tramo": tr, "falla": np.where(np.isfinite(o["res"]), o["res"] == -1, np.nan), "acierta": np.where(np.isfinite(o["res"]), o["res"] == 1, np.nan),
                                     "neto": o["neto"], "sesion": C.sesion(e), "volatilidad": [t53.TERCIL.get(x, "sin historia") for x in C.tercil(px.sig, e)],
                                     "empujaba": lid, "dato": np.where(falta, "faltaba algo", "completo")}))
    d = pd.concat(tro, ignore_index=True)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        for grupo in ("todo", "sesion", "volatilidad", "empujaba", "dato", "s"):
            for v, w in ([("todo", g)] if grupo == "todo" else g.groupby(grupo)):
                a, b = w[w["que"] == "rafaga"], w[w["que"] == "cualquiera"]
                r = C.contra(a["falla"], C.mes_de(a["e"]), C.estratos(a["s"].map({x: i for i, x in enumerate(C.ACTIVOS)}), C.trimestre_de(a["e"]) - 8000), b["falla"], C.mes_de(b["e"]),
                             C.estratos(b["s"].map({x: i for i, x in enumerate(C.ACTIVOS)}), C.trimestre_de(b["e"]) - 8000), todos) if len(a) and len(b) else dict(C.NADA)
                if grupo == "todo":
                    reg.pon("T52-Q", "Q1_fallos", tramo, r, C.n_efectivo(a["e"], 240), "fraccion", "fallos de la rafaga alcista contra largo a cualquier hora", estado="exploratoria")
                det.append({"tramo": tramo, "grupo": grupo, "valor": v, "n": r["n"], "falla": a["falla"].mean(), "acierta": a["acierta"].mean(), "neto_pb": a["neto"].mean(),
                            "falla_cualquier_hora": b["falla"].mean(), "diferencia": r["x"], "li": r["li"], "ls": r["ls"]})
    C.escribe(pd.DataFrame(det), "T52_Q1", 4)


def q2(u: pd.DataFrame, a: pd.DataFrame, quedan: list[str], reg: C.Registro, tramos=DECIDE) -> None:
    det = []
    clases = [c for c in quedan if c in K.CON_LADO]
    for tramo in tramos:
        gu, todos = u[u["tramo"] == tramo], C.bloques(tramo)
        w = a[(a["tramo"] == tramo) & (a["lado"] == -1) & a["clase"].isin(clases)]
        for c, x in [("todos", w), *w.groupby("clase")]:
            for m in (120, 240, 480, 1440, 2880, 4320):
                r = lado_contra(x, gu, m, todos)
                if c == "todos" and m in (240, 1440):
                    reg.pon("T52-Q", f"Q2{'a_4h' if m == 240 else 'b_24h'}", tramo, r, C.n_efectivo(x["e"], m), "sigmas del plazo", "avisos bajistas: corto contra corto a la misma hora")
                det.append({"tramo": tramo, "clase": c, "horas": m // 60, "n": r["n"], "n_ef": C.n_efectivo(x["e"], m), "corto_sig": -x[f"r{m}"].mean(), "contra_control": r["x"], "li": r["li"], "ls": r["ls"]})
    C.escribe(pd.DataFrame(det), "T52_Q2", 4)


def choques(ea: np.ndarray, la: np.ndarray, eb: np.ndarray, lb: np.ndarray, m: int = 60) -> np.ndarray:
    """Minutos (el del segundo aviso) de las parejas a <= m minutos y de lado opuesto."""
    out = []
    for s in (1, -1):
        a, b = np.sort(ea[la == s]), np.sort(eb[lb == -s])
        i, j = np.searchsorted(b, a - m, side="left"), np.searchsorted(b, a + m, side="right")
        for x, p, q in zip(a, i, j, strict=True):
            out += [max(x, y) for y in b[p:q]]
    return np.array(out, dtype=np.int64)


def q3(av: pd.DataFrame, quedan: list[str], reg: C.Registro, tramos=DECIDE) -> None:
    rng = np.random.default_rng(C.SEMILLA)
    clases = [c for c in quedan if c in K.CON_LADO]
    pares, meses = [], []
    for s, g in av[av["clase"].isin(clases)].groupby("s"):
        for tramo in tramos:
            w = g[g["tramo"] == tramo]
            a0, z0 = (C.a_minuto(x) for x in C.TRAMOS[tramo])
            a0 = max(a0, int(g.groupby("clase")["e"].min().max()))
            w = w[w["e"] >= a0]
            dias = (z0 - a0) // 1440
            todos = C.bloques(tramo, a0)
            obs, esp = np.zeros(len(todos)), np.zeros(len(todos))
            datos = {c: x[["e", "lado"]].to_numpy().T for c, x in w.groupby("clase")}
            for i, c1 in enumerate(clases):
                for c2 in clases[i + 1:]:
                    if c1 not in datos or c2 not in datos:
                        continue
                    (ea, la), (eb, lb) = datos[c1], datos[c2]
                    k = choques(ea, la, eb, lb)
                    np.add.at(obs, np.searchsorted(todos, C.mes_de(k)), 1)
                    azar = 0
                    for d in rng.integers(7, dias - 7, 200):
                        x = choques(ea, la, a0 + (eb - a0 + d * 1440) % (dias * 1440), lb)
                        azar += len(x)
                        np.add.at(esp, np.searchsorted(todos, C.mes_de(x)), 1 / 200)
                    pares.append({"tramo": tramo, "moneda": s, "aviso_1": c1, "aviso_2": c2, "contradicciones": len(k), "esperadas_al_azar": azar / 200})
            meses.append(pd.DataFrame({"tramo": tramo, "s": s, "mes": todos, "y": obs - esp, "obs": obs, "esp": esp}))
    p = pd.DataFrame(pares)
    t = p.groupby(["tramo", "aviso_1", "aviso_2"], as_index=False)[["contradicciones", "esperadas_al_azar"]].sum()
    t["veces_el_azar"] = t["contradicciones"] / t["esperadas_al_azar"]
    C.escribe(t.sort_values(["tramo", "contradicciones"], ascending=[True, False]), "T52_Q3", 4)
    m = pd.concat(meses)
    for tramo in tramos:
        w = m[m["tramo"] == tramo]
        r = C.media(w["y"], w["mes"], np.unique(w["mes"]))
        r["control"] = w["esp"].mean()
        reg.pon("T52-Q", "Q3_contradicciones", tramo, r, int(w["obs"].sum()), "por mes y moneda", "avisos de lado opuesto en 60 min, menos los del azar")


def q4(av: pd.DataFrame, reg: C.Registro, tramos=DECIDE) -> None:
    tro = []
    for _, g in av[av["clase"] == "empuja"].groupby("s"):
        g = g.sort_values("e").reset_index(drop=True)
        sig, ant = g["e"].shift(-1), g["e"].shift()
        g["horas"] = np.minimum((sig - g["e"]) / 60, 72)
        g["segundo"] = (g["e"] - ant) <= 1440
        tro.append(g[ant.notna() & sig.notna()])
    d = pd.concat(tro, ignore_index=True)
    d = d[C.tramo_de(d["e"], 4320) == d["tramo"]]
    d["est"] = C.estratos(d["s"], C.trimestre_de(d["e"]), (d["estado"] + 1) // 2)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        a, b = g[g["segundo"]], g[~g["segundo"]]
        r = C.contra(a["horas"], C.mes_de(a["e"]), a["est"], b["horas"], C.mes_de(b["e"]), b["est"], todos)
        reg.pon("T52-Q", "Q4_segundo-primero", tramo, r, C.n_efectivo(a["e"], a["horas"] * 60), "horas", "lo que dura el estado nuevo de quien empuja")
        for nom, w in (("segundo en 24 h", a), ("primero", b)):
            for est, x in [("los dos", w), ("empuja contado", w[w["estado"] == 1]), ("empujan futuros", w[w["estado"] == -1])]:
                det.append({"tramo": tramo, "cambio": nom, "estado_nuevo": est, "n": len(x), "horas_media": x["horas"].mean(), "horas_mediana": x["horas"].median(), "dura_menos_de_4h": (x["horas"] < 4).mean()})
    C.escribe(pd.DataFrame(det), "T52_Q4", 4)


def q5(precios: dict, av: pd.DataFrame, reg: C.Registro, tramos=DECIDE) -> None:
    ra, tro = pd.read_parquet(RANGOS), []
    for ns, (s, px) in enumerate(precios.items()):
        r = ra[ra["s"] == s].reset_index(drop=True)
        for que in ("marca", *K.PASIVOS):
            e = np.arange(1440, px.n, 60) if que == "marca" else av[(av["s"] == s) & (av["clase"] == que) & (av["lado"] == 1)]["e"].to_numpy()
            k, tr = K.en_rango(r, e), C.tramo_de(e, 1440)
            v = (k >= 0) & np.isin(tr, tramos)
            sig = C.sigma_en(px.sig, e[v], 1440)
            o = C.posiciones(px, e[v], 1, 0.5 * sig, 0.5 * sig, 1440)
            tro.append(pd.DataFrame({"s": s, "que": que, "e": e[v], "rango": ns * 100_000 + k[v], "tramo": tr[v], "neto": o["neto"], "pb": o["pb"], "res": o["res"], "mae": o["mae"] / sig, "mfe": o["mfe"] / sig}))
    d = pd.concat(tro, ignore_index=True)
    det = []
    for tramo in tramos:
        g, todos = d[d["tramo"] == tramo], C.bloques(tramo)
        b = g[g["que"] == "marca"]
        for nom, cual, (x, y) in (("los tres marcos", list(K.PASIVOS), "ab"), ("solo 4h", ["pasivo_4h"], "cd")):
            a = g[g["que"].isin(cual)]
            n = C.n_efectivo(a["e"], 1440)
            r0 = C.media(a["neto"], C.mes_de(a["e"]), todos)
            reg.pon("T52-Q", f"Q5{x}_neto", tramo, r0, n, "pb", f"largo al aviso de acumulacion dentro de un rango, {nom}", neto=True)
            r = C.contra(a["neto"], C.mes_de(a["e"]), a["rango"], b["neto"], C.mes_de(b["e"]), b["rango"], todos)
            reg.pon("T52-Q", f"Q5{y}_contra", tramo, r, n, "pb", f"contra otra hora del mismo rango, {nom}")
            for que, w in ((nom, a), ("cualquier hora del rango", b)):
                det.append({"tramo": tramo, "que": que, "n": int(w["neto"].notna().sum()), "bruto_pb": w["pb"].mean(), "neto_pb": w["neto"].mean(), "neto_estres_pb": w["neto"].mean() - C.ESTRES,
                            "objetivo": (w["res"] == 1).mean(), "stop": (w["res"] == -1).mean(), "mae_sig": w["mae"].mean(), "mfe_sig": w["mfe"].mean()})
    C.escribe(pd.DataFrame(det).drop_duplicates(), "T52_Q5", 4)


def huecos() -> None:
    """Huecos de la captura propia por bolsa y moneda: cinco minutos seguidos sin fila o con menos de 30 s cubiertos."""
    import duckdb

    ruta = "/datos/corte-produccion-20261215/orderflow_cobertura.csv.gz"
    # antes del 19 de noviembre la tabla solo guarda excepciones sueltas: contar ahi las filas que faltan daria huecos que no hubo
    d = duckdb.connect().execute(f"select venue, symbol as s, epoch(ts)::bigint // 60 as t, segundos from read_csv('{ruta}') where ts >= '2026-11-19T00:00:00Z' order by 1, 2, 3").df()
    filas = []
    for (v, s), g in d.groupby(["venue", "s"]):
        t0, t1 = int(g["t"].min()), int(g["t"].max())
        malo = np.ones(t1 - t0 + 1, dtype=bool)
        malo[(g["t"] - t0).to_numpy()[(g["segundos"] >= 30).to_numpy()]] = False
        est = K.confirma(np.where(malo, 1, -1), 5)
        n = int(((est[1:] == 1) & (est[:-1] != 1)).sum())
        filas.append({"bolsa": v, "moneda": s, "semanas": len(malo) / 10080, "huecos": n, "por_semana": n / (len(malo) / 10080), "minutos_malos": malo.mean()})
    C.escribe(pd.DataFrame(filas), "T52_huecos", 4)


def main() -> None:
    if sys.argv[1:] == ["avisos"]:
        construye()
        return
    precios = {s: C.Precio(s) for s in C.ACTIVOS}
    av = avisos()
    quedan = frecuencia(av)
    print("quedan:", quedan, flush=True)
    reg = C.Registro("T52")
    u, a = universo(precios, av)
    contrastes(u, a, quedan, reg)
    print("contrastes hecho", flush=True)
    q1(precios, av, reg)
    q2(u, a, quedan, reg)
    q3(av, quedan, reg)
    q4(av, reg)
    q5(precios, av, reg)
    huecos()
    d = reg.escribe("T52_contrastes")
    print(d.drop(columns=["tarea", "que", "estado", "neto"]).to_string())


if __name__ == "__main__":
    main()
