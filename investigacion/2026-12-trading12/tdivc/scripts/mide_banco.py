"""Preguntas T47-Q1 a Q5 (preregistro/Q-banco-T47.md)."""
from __future__ import annotations

import gzip
import sys
from pathlib import Path

import duckdb
import familias as F
import lib as L
import mide as M
import numpy as np
import pandas as pd
from base import V2

LIQ = Path("/datos/externo/libro-produccion/liq-evento")
HUECOS = [("2026-11-16T15:30", "2026-11-18T02:06"), ("2026-12-19T19:02", "2026-12-19T22:02")]  # los declarados; los demas se buscan
# La primera corrida tomaba por hueco 30 min de silencio de UNA bolsa; en Bybit eso es calma, no hueco, y quitaba justo los ratos tranquilos.
# Se corrigio despues de ver el resultado (no cambia la conclusion) y se publican las dos.
REGLAS = {"las dos bolsas calladas 45 min": (45, True), "una bolsa callada 30 min (primera corrida)": (30, False)}
REFERENCIA = ("F2", "perp")
TODAS = [("F1", "vol3"), ("F2", "perp"), ("F2", "spot"), ("F3", "oi"), ("F4", "regular")]


def sesion(e: np.ndarray) -> np.ndarray:
    """Sesion del minuto e: finde (UTC), eeuu (09:30-16:00 de Nueva York), madrugada (00:00-06:00 de Ciudad de Mexico) o resto."""
    t = L.a_fecha(e)
    ny = t.tz_convert("America/New_York")
    mny = ny.hour.to_numpy() * 60 + ny.minute.to_numpy()
    h = t.hour.to_numpy()
    finde = t.dayofweek.to_numpy() >= 5
    return np.select([finde, (mny >= 570) & (mny < 960), (h >= 6) & (h < 12)], ["finde", "eeuu", "madrugada"], "resto")


def _bloques(d: pd.DataFrame) -> np.ndarray:
    return np.unique(d["bloque"])


def _velas(s: str, marco: str) -> dict:
    return L.velas(L.carga(s), L.MARCOS[marco])


# ------------------------------------------------------------------ Q1
def acompanadas(btc: pd.DataFrame, a: dict[str, pd.DataFrame]) -> np.ndarray:
    """Para cada suceso (j, lado) de BTC: si ETH o SOL dan una divergencia del mismo lado a +-1 vela. Se sabe al cierre de j + 1."""
    va = np.zeros(len(btc), bool)
    for s in ("ETH", "SOL"):
        x = a[s][a[s]["div"]]
        hay = {(j + k) * 2 + (y > 0) for j, y in zip(x["j"], x["lado"], strict=True) for k in (-1, 0, 1)}
        va |= np.fromiter(((j * 2 + (y > 0)) in hay for j, y in zip(btc["j"], btc["lado"], strict=True)), bool, len(btc))
    return va


def q1() -> tuple[dict, pd.DataFrame]:
    filas, prueba = [], {}
    for marco in ("15m", "1h", "4h", "1d"):
        v = {s: _velas(s, marco) for s in L.ACTIVOS}
        for fam, var in TODAS:
            a = {s: F.avisos(fam, var, v[s], marco) for s in L.ACTIVOS}
            btc = a["BTC"]
            va = acompanadas(btc, a)
            d = M.con_desenlace("BTC", marco, btc.assign(junta=va.astype(float), j0=btc["j"], j=btc["j"] + 1))
            for t in M.ABIERTOS:
                q = d[d["tramo"] == t]
                x, c = q[q["div"]], q[~q["div"]]
                todos = _bloques(q)
                r = L.contra_estratos(x["junta"], x["bloque"], x["lado"], c["junta"], c["bloque"], c["lado"], todos)
                y = x["r"] - x["r_a"]
                k = x["junta"] == 1
                w = L.contra_estratos(y[k], x["bloque"][k], x["lado"][k], y[~k], x["bloque"][~k], x["lado"][~k], todos)
                filas.append({"familia": fam, "variante": var, "marco": marco, "tramo": t, "n": len(x), "n_ef": L.n_efectivo(x["e"], 10 * L.MARCOS[marco]),
                              "juntas": x["junta"].mean(), "juntas_control": r.get("control"), "dif": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"],
                              "r_junta": y[k].mean(), "r_sola": y[~k].mean(), "r_dif": w["x"], "r_li": w["li"], "r_ls": w["ls"],
                              "neto1_junta": x["neto1"][k].mean(), "neto1_sola": x["neto1"][~k].mean()})
                if (fam, var, marco) == (*REFERENCIA, "1h"):
                    prueba[t] = r["p"]
    return prueba, pd.DataFrame(filas)


# ------------------------------------------------------------------ Q2
def q2() -> tuple[dict, pd.DataFrame]:
    filas, prueba = [], {}
    for marco in L.MARCOS:
        for var in ("solo_perp", "solo_spot", "ambas"):
            d = M.eventos("F2", var, marco)
            d = d[d["div"]]
            for t in M.ABIERTOS:
                x = d[d["tramo"] == t]
                if len(x) < 5:
                    continue
                todos = L.bloques_tramo(t, L.MARCOS[marco], min(M.primer_sigma(s) for s in L.ACTIVOS))
                r = L.media(x["neto1"] - x["neto1_a"], x["bloque"], todos)
                n1, n2 = (L.media(x[c], x["bloque"], todos) for c in ("neto1", "neto2"))
                filas.append({"clase": var, "marco": marco, "tramo": t, "n": len(x), "n_ef": L.n_efectivo(x["e"], 10 * L.MARCOS[marco]),
                              "por_semana": len(x) / M.semanas(t), "tp1": x["tp1"].mean(), "neto1": n1["x"], "neto1_li": n1["li"], "neto1_ls": n1["ls"],
                              "neto1_base": x["neto1_a"].mean(), "mejora": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"],
                              "neto2": n2["x"], "neto2_li": n2["li"], "neto2_ls": n2["ls"]})
                if (var, marco) == ("solo_perp", "1h"):
                    prueba[t] = r["p"]
    return prueba, pd.DataFrame(filas)


# ------------------------------------------------------------------ Q3
def liquidaciones_propias(minimo: int, juntas: bool) -> tuple[dict[str, np.ndarray], np.ndarray, pd.DataFrame]:
    """USD de largos liquidados por minuto y moneda, los minutos con hueco, y la lista de huecos (>= `minimo` min sin NINGUN evento)."""
    trozos = []
    for f in sorted(LIQ.glob("liq-evento-2026-*.psv.gz")):
        with gzip.open(f, "rt") as g:
            trozos.append(pd.read_csv(g, sep="|", header=None, usecols=[0, 1, 2, 3, 4], names=["ts", "sym", "venue", "lado", "usd"]))
    d = pd.concat(trozos, ignore_index=True)
    d["i"] = L.a_minuto("2020-01-01") + ((pd.to_datetime(d["ts"], utc=True, format="ISO8601") - L.ORIGEN).dt.total_seconds() // 60).astype(int)
    n = int(d["i"].max()) + 1
    n = max(n, L.a_minuto("2026-12-22"))
    malo = np.zeros(n, bool)
    filas = []
    for venue, x in d.groupby(np.where(juntas, "las dos", d["venue"])):
        i = np.unique(x["i"])
        k = np.flatnonzero(np.diff(i) > minimo)
        for a, z in zip(i[k], i[k + 1], strict=True):
            filas.append({"venue": venue, "desde": L.a_fecha(a + 1), "hasta": L.a_fecha(z), "minutos": int(z - a - 1)})
            malo[a + 1: z] = True
        malo[: i[0] + 1] = True
        malo[i[-1]:] = True
    for a, z in HUECOS:
        malo[L.a_minuto(a): L.a_minuto(z)] = True
    x = d[d["lado"] == "long"]
    largos = {s: np.bincount(g["i"], g["usd"], n) for s, g in x.groupby(x["sym"].str[:3])}
    return largos, malo, pd.DataFrame(filas)


def _q3_mide(largos: dict, malo: dict, marco: str, fam: str, var: str, desde: int, hasta: int, bloque_dia: bool) -> pd.DataFrame:
    """Una fila por vela con las 4 h siguientes limpias: liquidado / volumen en pb, sesion y si hay divergencia."""
    m, h, out = L.MARCOS[marco], 240, []
    for s in L.ACTIVOS:
        b = L.carga(s)
        usd = b["v"] * b["c"]
        e = (np.arange(len(usd) // m) + 1) * m
        e = e[(e >= desde) & (e + h <= min(hasta, len(usd), len(largos[s])))]
        ac = [np.r_[0, np.cumsum(np.nan_to_num(x))] for x in (largos[s], usd, malo[s].astype(float))]
        liq, vol, hueco = (x[e + h] - x[e] for x in ac)
        d = pd.DataFrame({"s": s, "e": e, "y": np.where((hueco == 0) & (vol > 0), liq / vol * 1e4, np.nan)})
        a = F.avisos(fam, var, L.velas(b, m), marco)
        d["div"] = d["e"].isin((a["j"][a["div"]] + 1) * m)
        out.append(d)
    d = pd.concat(out, ignore_index=True)
    d["sesion"] = sesion(d["e"].to_numpy())
    d["bloque"] = d["e"] // 1440 if bloque_dia else L.bloque_de(d["e"].to_numpy(), 1)
    return d[np.isfinite(d["y"])]


def _q3_filas(d: pd.DataFrame, cab: dict) -> tuple[list[dict], dict]:
    d = d.assign(exceso=d["y"] - d.groupby(["s", "sesion"])["y"].transform("mean"))
    a = d[d["div"]]
    filas = []
    for k, x in a.groupby("sesion"):
        q = L.media(x["exceso"], x["bloque"], _bloques(d))
        filas.append({**cab, "sesion": k, "n": len(x), "n_ef": L.n_efectivo(x["e"], 240), "liq_pb": x["y"].mean(),
                      "base_pb": (x["y"] - x["exceso"]).mean(), "exceso": q["x"], "li": q["li"], "ls": q["ls"]})
    f, u = a[a["sesion"].isin(["madrugada", "finde"])], a[a["sesion"] == "eeuu"]
    r = L.contra_estratos(f["exceso"], f["bloque"], f["s"], u["exceso"], u["bloque"], u["s"], _bloques(d))
    filas.append({**cab, "sesion": "madrugada+finde - eeuu", "n": r["n"], "n_ef": min(L.n_efectivo(x["e"], 240) for x in (f, u)) if len(f) and len(u) else 0,
                  "exceso": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"]})
    return filas, r


def q3() -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    ini, fin = L.a_minuto("2026-11-09T03:54"), L.a_minuto("2026-12-16")
    filas, p, huecos = [], np.nan, None
    for regla, (minimo, juntas) in REGLAS.items():
        largos, malo, h = liquidaciones_propias(minimo, juntas)
        huecos = h if huecos is None else huecos
        for fam, var in (("F1", "vol3"), ("F2", "perp"), ("F3", "oi"), ("F4", "regular")):
            d = _q3_mide(largos, dict.fromkeys(L.ACTIVOS, malo), "15m", fam, var, ini, fin, True)
            f, r = _q3_filas(d, {"dato": "captura propia", "hueco": regla, "familia": fam, "variante": var})
            filas += f
            if (fam, var) == REFERENCIA and juntas:
                p = r["p"]
    # los dias 1 de cada mes publicos (Binance y Bybit perpetuo)
    con = duckdb.connect()
    con.execute("SET memory_limit='4GB'; SET threads=6")
    lar, mal = {}, {}
    for s in L.ACTIVOS:
        q = con.execute(f"""select (epoch_ms(ts) - {L.ORIGEN.value // 1_000_000}) // 60000 i, sum(liq_largos_usd) x, min(cobertura_liq) c, count(*) n
            from read_parquet('{V2}/velas_1m/bolsa=b*/mercado=perpetuo/simbolo={s}/*/*.parquet', hive_partitioning=1)
            where day(ts at time zone 'UTC') = 1 and cobertura_liq = 1 group by 1""").df()
        lar[s], mal[s] = np.zeros(L.a_minuto("2026-12-16")), np.ones(L.a_minuto("2026-12-16"), bool)
        i = q["i"].to_numpy(dtype=int)
        lar[s][i], mal[s][i] = q["x"].fillna(0), False
    d = _q3_mide(lar, mal, "15m", *REFERENCIA, 0, L.a_minuto("2026-11-02"), False)
    filas += _q3_filas(d, {"dato": "dia 1 de cada mes (publico)", "familia": "F2", "variante": "perp"})[0]
    return {"captura propia": p}, pd.DataFrame(filas), huecos


# ------------------------------------------------------------------ Q4
def largos_q4(s: str, k: int) -> dict:
    """Largos cada 4 h con objetivo k sigmas de un dia, stop 1 sigma y 24 h: minuto de salida y resultado sin comision (pb, con funding)."""
    b = L.carga(s, series=["o", "h", "l", "c", "fund"])
    sig = np.load(L.SALIDA / "base" / f"{s}_sigma.npy")
    e = np.arange(0, len(b["c"]) - 1440, 240)
    sh = L.sigma_en(sig, e, 1440)
    q = np.isfinite(sh) & np.isfinite(b["o"][e])
    e, sh = e[q], sh[q]
    ix = e[:, None] + np.arange(1440)
    p = b["o"][e]
    up, dn = b["h"][ix] / p[:, None] - 1 >= (k * sh)[:, None], 1 - b["l"][ix] / p[:, None] >= sh[:, None]
    tu = np.where(up.any(1), up.argmax(1), 1440)
    td = np.where(dn.any(1), dn.argmax(1), 1440)
    sal = np.minimum(np.minimum(tu, td), 1439)
    u = L.desenlaces(b, e, 1440, sh)
    gana = f"L{k}"
    fund = np.r_[0, np.cumsum(np.nan_to_num(b["fund"]))] * 1e4
    return {"e": e, "p": p, "sal": sal, "final": u[gana + "_pb"] - u[gana + "_fund"], "o": b["o"], "fund": fund, "tramo": L.tramo_de(e, 1440)}


def q4() -> tuple[dict, pd.DataFrame]:
    filas, prueba = [], {}
    for fam, var, marco in [(*REFERENCIA, "1h")] + [(f, v, "1h") for f, v in TODAS if (f, v) != REFERENCIA] + [(*REFERENCIA, "15m"), (*REFERENCIA, "4h")]:
        m = L.MARCOS[marco]
        for k in (1, 2):
            casos, ctrl = [], []
            for s in L.ACTIVOS:
                g = largos_q4(s, k)
                a = F.avisos(fam, var, _velas(s, marco), marco)
                av = np.sort(((a["j"] + 1) * m)[a["div"] & (a["lado"] == -1)].to_numpy())
                e, sal = g["e"], g["sal"]
                i = np.searchsorted(av, e, side="right")  # primer aviso DESPUES de entrar
                t = np.where(i < len(av), av[np.minimum(i, len(av) - 1)], 10**9)
                edad = t - e

                def cierra(q, ed, g=g, s=s):
                    z = g["e"][q] + ed
                    y = (g["o"][z] / g["p"][q] - 1) * 1e4 - (g["fund"][z + 1] - g["fund"][g["e"][q] + 1])
                    tt = L.a_fecha(g["e"][q])
                    trim = tt.year.to_numpy() * 4 + (tt.month.to_numpy() - 1) // 3
                    return pd.DataFrame({"d": y - g["final"][q], "seguir": g["final"][q], "cerrar": y, "e": g["e"][q], "tramo": g["tramo"][q],
                                         "bloque": L.bloque_de(g["e"][q], 1), "estrato": (trim * 10 + L.ACTIVOS.index(s)) * 100 + ed // 60})

                q = np.flatnonzero(edad <= sal)  # sigue vivo cuando llega el aviso
                casos.append(cierra(q, edad[q]))
                for h in range(m if m >= 60 else 60, 1440, 60):
                    q = np.flatnonzero((sal >= h) & (edad > h))  # vivos a esa edad y sin aviso todavia
                    ctrl.append(cierra(q, np.full(len(q), h)))
            x, c = pd.concat(casos), pd.concat(ctrl)
            for t in M.ABIERTOS:
                a, z = x[x["tramo"] == t], c[c["tramo"] == t]
                todos = np.unique(np.r_[a["bloque"], z["bloque"]])
                r = L.contra_estratos(a["d"], a["bloque"], a["estrato"], z["d"], z["bloque"], z["estrato"], todos)
                y = L.media(a["d"], a["bloque"], todos)
                filas.append({"familia": fam, "variante": var, "marco": marco, "objetivo": k, "tramo": t, "n": len(a), "n_ef": L.n_efectivo(a["e"], 1440),
                              "seguir_neto": a["seguir"].mean() - L.COSTE, "cerrar_neto": a["cerrar"].mean() - L.COSTE, "cerrar_menos_seguir": y["x"],
                              "cms_li": y["li"], "cms_ls": y["ls"], "control": r.get("control"), "dif": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"]})
                if (fam, var, marco, k) == (*REFERENCIA, "1h", 1):
                    prueba[t] = r["p"]
    return prueba, pd.DataFrame(filas)


# ------------------------------------------------------------------ Q5
def subidas(s: str, hasta: int | None = None) -> pd.DataFrame:
    """Subidas de 4 h de una sigma o mas, vistas cada hora, separadas 24 h: minuto en que se conocen y cambio de OI."""
    b = L.carga(s, hasta, ["c", "oi"])
    sig = L.sigma_m1(b["c"])
    e = np.arange(240, len(b["c"]) + 1, 60)
    r = np.log(b["c"][e - 1] / b["c"][np.maximum(e - 241, 0)])
    sh = L.sigma_en(sig, e, 240)
    oi = L.velas({"c": b["c"], "o": b["c"], "h": b["c"], "l": b["c"], "oi": b["oi"]}, 60)["oi"]
    doi = np.log(oi[e // 60 - 1] / np.where(e // 60 - 5 >= 0, oi[np.maximum(e // 60 - 5, 0)], np.nan))
    filas, libre = [], 0
    with np.errstate(invalid="ignore"):
        sube = np.flatnonzero(r >= sh)
    for i in sube:
        if e[i] >= libre:
            libre = e[i] + 1440
            filas.append((e[i], r[i], r[i] / sh[i], doi[i]))
    return pd.DataFrame(filas, columns=["e", "ret", "tam", "doi"]).assign(s=s)


def q5() -> tuple[dict, pd.DataFrame]:
    tope, trozos = 72 * 60, []
    for s in L.ACTIVOS:
        x = subidas(s)
        b = L.carga(s, series=["l", "c"])
        x["tramo"] = L.tramo_de(x["e"].to_numpy(), tope)
        x = x[x["tramo"] != ""]
        t = []
        for e, r in zip(x["e"], x["ret"], strict=True):
            p1 = b["c"][e - 1]
            mitad = p1 - 0.5 * (p1 - p1 / np.exp(r))
            k = b["l"][e: e + tope] <= mitad
            t.append(k.argmax() + 1 if k.any() else np.inf)
        trozos.append(x.assign(minutos=t))
    d = pd.concat(trozos, ignore_index=True)
    d["horas"] = np.minimum(d["minutos"], tope) / 60
    d["censurada"] = np.isinf(d["minutos"])
    d["bloque"] = L.bloque_de(d["e"].to_numpy(), 1)
    d["cortos"] = d["doi"] < 0
    d = d[np.isfinite(d["doi"]) & (d["doi"] != 0)]
    cortes = np.quantile(d.loc[d["tramo"] == "ajuste", "tam"], [1 / 3, 2 / 3])
    d["estrato"] = d["s"].map({s: i for i, s in enumerate(L.ACTIVOS)}) * 10 + np.searchsorted(cortes, d["tam"])
    filas, prueba = [], {}
    for t in M.ABIERTOS:
        q = d[d["tramo"] == t]
        a, c = q[q["cortos"]], q[~q["cortos"]]
        r = L.contra_estratos(a["horas"], a["bloque"], a["estrato"], c["horas"], c["bloque"], c["estrato"], _bloques(q))
        prueba[t] = r["p"]
        filas.append({"tramo": t, "moneda": "todas", "grupo": "OI baja - OI sube", "n": len(q), "horas_media": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"]})
        for s in ["todas", *L.ACTIVOS]:
            for nom, g in (("OI baja", a), ("OI sube", c)):
                g = g if s == "todas" else g[g["s"] == s]
                m = L.media(g["horas"], g["bloque"], _bloques(q))
                med = float(np.median(np.minimum(g["minutos"], 1e9))) / 60
                filas.append({"tramo": t, "moneda": s, "grupo": nom, "n": len(g), "n_ef": L.n_efectivo(g["e"], tope), "horas_mediana": med, "horas_media": m["x"],
                              "li": m["li"], "ls": m["ls"], "perdida_en_24h": (g["minutos"] <= 1440).mean(), "censuradas": g["censurada"].mean(),
                              "tamano_sigmas": g["tam"].mean()})
    return prueba, pd.DataFrame(filas)


def main() -> None:
    p = {}
    p["Q1"], t = q1()
    M.escribe(t, "Q1")
    print("Q1", flush=True)
    p["Q2"], t = q2()
    M.escribe(t, "Q2")
    print("Q2", flush=True)
    p["Q3"], t, h = q3()
    M.escribe(t, "Q3")
    M.escribe(h, "Q3_huecos")
    print("Q3", flush=True)
    p["Q4"], t = q4()
    M.escribe(t, "Q4")
    print("Q4", flush=True)
    p["Q5"], t = q5()
    M.escribe(t, "Q5")
    filas = []
    for tr in M.ABIERTOS:
        ps = np.array([p[q].get(tr, p[q].get("captura propia", np.nan)) for q in p])
        filas += [{"pregunta": q, "tramo": tr, "p": x, "holm": y} for q, x, y in zip(p, ps, L.holm(ps), strict=True)]
    M.escribe(pd.DataFrame(filas), "Q_holm")
    print(pd.DataFrame(filas))


if __name__ == "__main__":
    sys.exit(main())
