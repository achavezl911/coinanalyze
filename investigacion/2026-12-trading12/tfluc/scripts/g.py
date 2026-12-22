"""T58, familia G1, sus lecturas secundarias y T58-Q5: ¿caen las liquidaciones REALES posteriores dentro de las zonas? Escribe tablas/G*.tsv."""
from __future__ import annotations

import numpy as np
import pandas as pd
import vara as V
from comun import ACTIVOS, SALIDA, TABLAS, TRAMOS, a_minuto, anota, carga
from zonas import ANCHO, ruta_ga, sigma_24h

HUECOS = [("2026-11-16T15:30", "2026-11-18T02:05"), ("2026-12-05T00:00", "2026-12-06T00:00"), ("2026-12-19T19:02", "2026-12-19T22:01")]
REGLAS = {"GA": (180, 12), "GB": (60, 50), "GC": (0, 2)}
CERCA = 0.001


def eventos(s: str) -> dict[str, pd.DataFrame]:
    d = pd.read_parquet(SALIDA / "base/liq.parquet", filters=[("s", "=", s)])
    d["m"] = d["i"]
    return {o: d[d["origen"] == o].sort_values("t", kind="stable") for o in ("publica", "propia")}


def sin_captura() -> np.ndarray:
    """Minutos de la captura propia sin escucha: los huecos dichos y todo rato de mas de 60 min sin un evento en las tres monedas."""
    i = np.sort(pd.read_parquet(SALIDA / "base/liq.parquet", columns=["i", "origen"]).query("origen == 'propia'")["i"].unique())
    malo = np.zeros(a_minuto("2026-12-23"), bool)
    malo[: i[0] + 1] = True
    malo[i[-1]:] = True
    for a, z in HUECOS:
        malo[a_minuto(a): a_minuto(z)] = True
    for j in np.flatnonzero(np.diff(i) > 60):
        malo[i[j] + 1: i[j + 1]] = True
    return malo


def horas(origen: str, h: int, malo: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Los T en punto de cada muestra y su tramo; pasado de 3 h y futuro de h minutos dentro de la escucha."""
    if origen == "propia":
        e = np.arange(a_minuto("2026-11-09"), len(malo) - h, 60)
        ac = np.r_[0, np.cumsum(malo)]
        e = e[(ac[e + h] - ac[e - 180]) == 0]
        return e, np.full(len(e), "propia", dtype=object)
    dias = pd.date_range("2020-01-01", "2026-12-01", freq="MS", tz="UTC")
    e = np.concatenate([a_minuto(d.strftime("%Y-%m-%d")) + np.arange(180, 1440 - h + 1, 60) for d in dias])
    t = np.full(len(e), "", dtype=object)
    for nom, (a, z) in TRAMOS.items():
        t[(e >= a_minuto(a)) & (e < a_minuto(z))] = nom
    return e, t


def zonas_de(regla: str, s: str, e: np.ndarray, ev: pd.DataFrame, c: np.ndarray) -> list[np.ndarray]:
    """Por T: matriz (centro, media anchura) en tanto por uno del precio, sin las que estan a menos de 10 pb."""
    px = c[e - 1]
    if regla == "GC":
        g = pd.read_parquet(SALIDA / f"gc_{s}.parquet", columns=["e", "abajo", "arriba"]).set_index("e").reindex(e).to_numpy()
        return [np.array([(z, ANCHO) for z in f if np.isfinite(z)]).reshape(-1, 2) for f in g]
    antes, cuantas = REGLAS[regla]
    m, p, u = ev["t"].to_numpy(), ev["precio"].to_numpy(), ev["usd"].to_numpy()
    t = V.ORIGEN.value / 1e6 + e * 60_000.0
    i, j = np.searchsorted(m, t - antes * 60_000), np.searchsorted(m, t)
    out = []
    for a, b, x in zip(i, j, px, strict=True):
        if a == b or not np.isfinite(x):
            out.append(np.empty((0, 2)))
            continue
        k, paso = ruta_ga(p[a:b], u[a:b], x, cuantas)
        z = k / x - 1
        out.append(np.stack([z, np.full(len(z), paso / x / 2)], 1)[np.abs(z) >= CERCA])
    return out


def dentro(q: np.ndarray, usd: np.ndarray, z: np.ndarray) -> float:
    """Parte de los USD cuyo precio (tanto por uno sobre px) cae en la union de las zonas z."""
    return float(usd[(np.abs(q[:, None] - z[None, :, 0]) <= z[None, :, 1]).any(1)].sum() / usd.sum())


def trasplantes(j: int, e: np.ndarray, zs: list, n: np.ndarray, sig: np.ndarray, azar: np.random.Generator, cuantos: int = 20) -> list[np.ndarray]:
    """Juegos de zonas de otros T' a mas de 24 h: mismo numero de zonas y volatilidad parecida; distancia reescalada en sigmas."""
    q = np.flatnonzero((np.abs(e - e[j]) >= 1440) & (n > 0) & np.isfinite(sig))
    if not len(q):
        return []
    o = np.lexsort((np.abs(np.log(sig[q] / sig[j])), np.abs(n[q] - n[j])))[:60]
    q = azar.permutation(q[o])[:cuantos]
    return [np.stack([zs[k][:, 0] * sig[j] / sig[k], zs[k][:, 1]], 1) for k in q]


def mide(regla: str, s: str, origen: str, h: int, malo: np.ndarray, azar: np.random.Generator) -> pd.DataFrame:
    ev = eventos(s)[origen]
    b = carga(s, ["h", "l", "c"])
    if origen == "propia":  # las velas publicas acaban el 2026-12-15: despues, el precio medio del libro propio (foto al empezar el minuto)
        d = pd.read_parquet(SALIDA / f"libro_{s}.parquet", columns=["i", "bolsa", "medio"]).query("bolsa == 'binance_usdm'")
        i, x = d["i"].to_numpy() - 1, d["medio"].to_numpy()
        q = (i < len(b["c"])) & ~np.isfinite(b["c"][np.minimum(i, len(b["c"]) - 1)])
        for k in "hlc":
            b[k][i[q]] = x[q]
    e, tramo = horas(origen, h, malo)
    v = np.isfinite(b["c"][e - 1])
    e, tramo = e[v], tramo[v]
    sig = sigma_24h(b["c"], e)
    zs = zonas_de(regla, s, e, ev, b["c"])
    n = np.array([len(z) for z in zs])
    t = V.ORIGEN.value / 1e6 + e * 60_000.0
    i, j = np.searchsorted(ev["t"].to_numpy(), t), np.searchsorted(ev["t"].to_numpy(), t + h * 60_000)
    p, u, px = ev["precio"].to_numpy(), ev["usd"].to_numpy(), b["c"][e - 1]
    filas = []
    for k in np.flatnonzero((n > 0) & (j > i) & np.isfinite(sig)):
        q, usd = p[i[k]: j[k]] / px[k] - 1, u[i[k]: j[k]]
        mismos = np.flatnonzero(tramo == tramo[k])
        tr = trasplantes(int(np.searchsorted(mismos, k)), e[mismos], [zs[x] for x in mismos], n[mismos], sig[mismos], azar)
        if not tr:
            continue
        hi, lo = np.nanmax(b["h"][e[k]: e[k] + h]) / px[k] - 1, np.nanmin(b["l"][e[k]: e[k] + h]) / px[k] - 1

        def tocadas(z, q=q, usd=usd, hi=hi, lo=lo):
            toca = (z[:, 0] + z[:, 1] >= lo) & (z[:, 0] - z[:, 1] <= hi)
            x = [usd[np.abs(q - c) <= a].sum() for c, a in z[toca]]
            return [toca.sum(), len(z), int(np.sum(np.array(x) > 0)), float(np.sum(x))]
        esp = zs[k] * [-1, 1]
        filas.append([s, tramo[k], e[k], n[k], 100 * dentro(q, usd, zs[k]), 100 * dentro(q, usd, esp), 100 * np.mean([dentro(q, usd, z) for z in tr]), float(usd.sum()),
                      *tocadas(zs[k]), *np.sum([tocadas(z) for z in tr], 0)])
    return pd.DataFrame(filas, columns=["s", "tramo", "e", "zonas", "real", "espejo", "trasplante", "usd", "toca", "de", "con_liq", "usd_toca", "t_toca", "t_de", "t_con_liq", "t_usd_toca"])


def main() -> None:
    malo = sin_captura()
    j = np.flatnonzero(np.diff(np.r_[0, malo[a_minuto("2026-11-09"):].astype(int), 0]))
    huecos = pd.DataFrame({"desde": V.ORIGEN + pd.to_timedelta(j[::2] + a_minuto("2026-11-09"), unit="min"), "hasta": V.ORIGEN + pd.to_timedelta(j[1::2] + a_minuto("2026-11-09"), unit="min")})
    huecos["minutos"] = j[1::2] - j[::2]
    huecos.to_csv(TABLAS / "G_huecos.tsv", sep="\t", index=False)
    filas, sec = [], []
    for regla in REGLAS:
        for origen, h in (("publica", 240), ("propia", 240), ("propia", 1440)):
            azar = np.random.default_rng(V.SEMILLA)
            d = pd.concat([mide(regla, s, origen, h, malo, azar) for s in ACTIVOS], ignore_index=True)
            d.to_parquet(SALIDA / f"g_{regla}_{origen}_{h}.parquet")
            for t, g in d.groupby("tramo", sort=False):
                for celda, q in [("tres monedas", g)] + [(s, g[g["s"] == s]) for s in ACTIVOS]:
                    dia = (q["e"] // 1440).to_numpy()
                    todos = np.unique((g["e"] // 1440).to_numpy())
                    junta = celda == "tres monedas"
                    for con in ("espejo", "trasplante"):
                        r = V.media(q["real"] - q[con], dia, todos)
                        fam = "G1" if junta and h == 240 else "T58-Q" if regla == "GC" and con == "trasplante" and h == 240 else "G1-sec"
                        filas.append({"familia": fam, "hipotesis": ("Q5 " if fam == "T58-Q" else "") + f"{regla}: parte de lo liquidado dentro de la zona menos {con}", "celda": f"{celda} {h // 60} h", "tramo": t,
                                      "estado": "secundario" if fam == "G1-sec" else "preregistrado", "n": r["n"], "n_ef": V.n_efectivo(q["e"], h), "valor": q["real"].mean(), "control": q[con].mean(),
                                      "efecto": r["x"], "li": r["li"], "ls": r["ls"], "p": r["p"], "unidad": "puntos de %",
                                      "nota": f"dias {len(np.unique(dia))}; minimo visible al 80 % {2.8 * (r['ls'] - r['li']) / 3.92:.2f}; zonas medias {q['zonas'].mean():.1f}"})
                x = g[["toca", "de", "con_liq", "usd_toca", "t_toca", "t_de", "t_con_liq", "t_usd_toca"]].sum()
                sec.append({"regla": regla, "tramo": t, "horizonte_h": h // 60, "T": len(g), "zonas": int(x["de"]), "tocadas_%": 100 * x["toca"] / x["de"], "tocadas_trasplante_%": 100 * x["t_toca"] / x["t_de"],
                            "con_liquidacion_si_toca_%": 100 * x["con_liq"] / x["toca"], "idem_trasplante_%": 100 * x["t_con_liq"] / x["t_toca"], "USD_por_zona_tocada": x["usd_toca"] / x["toca"],
                            "idem_trasplante": x["t_usd_toca"] / x["t_toca"]})
        print(regla, "hecho", flush=True)
    d = anota(filas, "G1.tsv")
    pd.DataFrame(sec).to_csv(TABLAS / "G1_tocadas.tsv", sep="\t", index=False, float_format="%.5g")
    print(d[d["estado"] == "preregistrado"].drop(columns=["estado", "unidad"]).to_string(max_colwidth=90))
    print(pd.DataFrame(sec).to_string())


if __name__ == "__main__":
    main()
