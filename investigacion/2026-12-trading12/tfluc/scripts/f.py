"""T55: familia F1 (profundidad publica por bandas, BTC), F2 (banda de 0,2 %), F3 (libro propio) y banco T55-Q1 a Q5. Ver preregistro/F-libro.md."""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd
import vara as V
from comun import (
    ACTIVOS,
    COSTE,
    SALIDA,
    TABLAS,
    TRAMOS,
    a_minuto,
    anota,
    carga,
    celda,
    mes_de,
    meses,
    pide,
    sigma_diaria,
    sigma_en,
    tercil,
    tramo_de,
)
from empuje import DESDE, series
from eq import FILAS, empujones, estrato, fila, salir_o_seguir

T, SUF = pide(sys.argv[1:])
MES30 = 30 * 288


def fotos(hasta: int | None = None) -> pd.DataFrame:
    d = pd.read_parquet(SALIDA / "base/prof_BTC.parquet")
    return d if hasta is None else d[d["t"] < hasta * 60]


def en_rejilla(d: pd.DataFrame, e: np.ndarray, col: list[str], atras: int = 120) -> np.ndarray:
    """Ultima foto anterior al minuto e y de los `atras` segundos previos; NaN si no la hay."""
    t = d["t"].to_numpy()
    j = np.searchsorted(t, e * 60.0) - 1
    x = d[col].to_numpy(float)[np.maximum(j, 0)]
    x[(j < 0) | (e * 60.0 - t[np.maximum(j, 0)] > atras)] = np.nan
    return x


def estados(d: pd.DataFrame, banda: str, fin: int) -> pd.DataFrame:
    """Cada 5 min: I de la banda, estado contra los percentiles 10 y 90 de los 30 dias anteriores y aviso (entrar tras 60 min fuera)."""
    e = np.arange(DESDE, fin + 1, 5)
    x = en_rejilla(d, e, ["c" + banda, "v" + banda])
    i = pd.Series((x[:, 0] - x[:, 1]) / (x[:, 0] + x[:, 1]))
    r = i.shift().rolling(MES30, min_periods=int(0.8 * MES30))
    alto, bajo = (i > r.quantile(0.9)).to_numpy(), (i < r.quantile(0.1)).to_numpy()
    out = {"e": e, "I": i.to_numpy(), "listo": np.isfinite(r.quantile(0.5).to_numpy()) & np.isfinite(i.to_numpy())}
    for nom, q in (("compras", alto), ("ventas", bajo)):
        antes = pd.Series(q.astype(float)).shift().rolling(12, min_periods=1).sum().fillna(0).to_numpy()
        out[nom] = q & (antes == 0)
    return pd.DataFrame(out)


def f1(b: dict, sig: np.ndarray, est: dict) -> None:
    for banda, x in est.items():
        for h, nom in ((5, "5 min"), (60, "1 h"), (240, "4 h")):
            g = x[x["listo"] & (x["e"] + h < len(b["o"]))]
            e = g["e"].to_numpy()
            r = np.log(b["o"][e + h] / b["o"][e]) * 1e4
            af = np.r_[0, np.cumsum(np.nan_to_num(b["fund"]))] * 1e4
            fu, m, c, mag = af[e + h] - af[e + 1], mes_de(e), celda(e).astype(np.int64), np.abs(r) / 1e4 / sigma_en(sig, e, h)
            co, ve = g["compras"].to_numpy(), g["ventas"].to_numpy()
            tr = tramo_de(e, h)
            for t in (T if banda != "02" else ["usado"] if "usado" in T else []):
                q = tr == t
                todos = meses(t, "2026-01-01") if banda == "02" else meses(t, "2023-01-01")
                a, z = q & co, q & ve
                y = np.r_[r[a], -r[z]]
                es = np.r_[c[a] * 2, c[z] * 2 + 1]
                k = V.contra_estratos(y, np.r_[m[a], m[z]], es, np.r_[r[q], -r[q]], np.r_[m[q], m[q]], np.r_[c[q] * 2, c[q] * 2 + 1], todos)
                neto = V.media(y - np.r_[fu[a], -fu[z]] - COSTE, np.r_[m[a], m[z]], todos)
                nota = f"compras {a.sum()}, ventas {z.sum()}; neto {neto['x']:.1f} [{neto['li']:.1f}; {neto['ls']:.1f}]"
                ne = V.n_efectivo(e[a | z], h)
                fila("direccion: a favor del lado cargado menos su hora", f"BTC {banda} % a {nom}", t, k, valor=np.nanmean(y), control=np.nanmean(y) - k["x"], n_ef=ne, unidad="pb por aviso", nota=nota, neto=neto)
                w = a | z
                k = V.contra_estratos(mag[w], m[w], c[w], mag[q], m[q], c[q], todos)
                fila("magnitud: |cambio| con el libro cargado menos su hora", f"BTC {banda} % a {nom}", t, k, valor=np.nanmean(mag[w]), control=np.nanmean(mag[w]) - k["x"], n_ef=ne, unidad="sigmas")
    for f in FILAS:
        f["familia"], f["estado"] = ("F2", "secundario") if " 02 %" in f["celda"] else ("F1", "preregistrado")


def f3() -> None:
    """Libro propio: alcance, acuerdo entre bolsas, duracion del signo y relacion con el precio siguiente (16 dias, descriptivo)."""
    filas, acuerdo = [], []
    for s in ACTIVOS:
        d = pd.read_parquet(SALIDA / f"libro_{s}.parquet")
        w = d.pivot_table(index="i", columns="bolsa", values="medio").reindex(np.arange(d["i"].min(), d["i"].max() + 1))
        p = np.log(w["binance_usdm"].to_numpy())
        for ve, g in d.groupby("bolsa"):
            x = g.set_index("i").reindex(w.index)
            f = {"moneda": s, "bolsa": ve, "minutos": len(g), "alcance_mediano_pb": 1e4 * float(np.minimum(g["alc_c"], g["alc_v"]).median())}
            for k, nom in (("01", "0,1"), ("05", "0,5"), ("1", "1")):
                i = x["I" + k].to_numpy(float)
                ok = np.isfinite(i)
                f[f"minutos_{nom}_%"] = 100 * float(ok.sum()) / len(g)
                if ok.sum() < 1440:
                    continue
                sg = np.sign(i[ok])
                f[f"minutos_seguidos_mismo_signo_{nom}"] = float(len(sg) / max(1, (np.diff(sg) != 0).sum() + 1))
                for h in (5, 60):
                    r = np.r_[p[h:] - p[:-h], np.full(h, np.nan)]
                    q = ok & np.isfinite(r)
                    f[f"corr_con_precio_{h}min_{nom}"] = float(pd.Series(i[q]).corr(pd.Series(r[q]), method="spearman"))
            filas.append(f)
        for k in ("01", "05"):
            m = np.sign(d.pivot_table(index="i", columns="bolsa", values="I" + k))
            for i, a in enumerate(m.columns):
                for c in m.columns[i + 1:]:
                    q = m[a].notna() & m[c].notna()
                    if q.sum() > 1440:
                        acuerdo.append({"moneda": s, "banda": k, "bolsa_a": a, "bolsa_b": c, "minutos": int(q.sum()), "mismo_signo_%": 100 * float((m[a] == m[c])[q].mean())})
    pd.DataFrame(filas).to_csv(TABLAS / "F3_libro.tsv", sep="\t", index=False, float_format="%.3g")
    pd.DataFrame(acuerdo).to_csv(TABLAS / "F3_acuerdo.tsv", sep="\t", index=False, float_format="%.3g")


# ------------------------------------------------------------------ banco T55
def q1(b: dict, sig: np.ndarray, x: pd.DataFrame, z: dict) -> None:
    g = x[x["listo"] & (x["e"] + 245 < len(z["F"]))]
    e = g["e"].to_numpy()
    ac = np.r_[0, np.cumsum(np.nan_to_num(z["F"]))]
    malo = np.r_[0, np.cumsum(~np.isfinite(z["F"]))]
    flujo = np.where(malo[e + 240] - malo[e] <= 12, ac[e + 240] - ac[e], np.nan)
    oi = np.where(b["oi"] > 0, b["oi"], np.nan)
    d_oi = oi[e + 244] / oi[e + 4] - 1  # foto en T = fila T + 4
    y = np.where(np.isfinite(flujo + d_oi), (d_oi > 0) & (flujo > 0), np.nan)
    t3, c, m, tr, co = tercil(sig, e), celda(e), mes_de(e), tramo_de(e, 240), g["compras"].to_numpy()
    for t in T:
        for k, nom in ((2, "movido"), (1, "medio"), (0, "calma")):
            q = (tr == t) & (t3 == k)
            a = q & co
            r = V.contra_estratos(y[a], m[a], c[a], y[q], m[q], c[q], meses(t, "2023-01-01"))
            fila("Q1 tras un libro cargado de compras: OI sube y flujo comprador en 4 h, menos su hora", f"BTC {nom}", t, r, "preregistrado" if k == 2 else "descriptivo", 100 * np.nanmean(y[a]) if a.any() else np.nan,
                 100 * (np.nanmean(y[a]) - r["x"]) if a.any() else np.nan, V.n_efectivo(e[a], 240), "puntos de %", escala=100)


def q2(b: dict, sig: np.ndarray, x: pd.DataFrame) -> None:
    av = x.loc[x["ventas"], "e"].to_numpy()
    e = np.arange(DESDE + 31 * 1440, len(b["o"]) - 1440, 240)

    def avisa(e, sal):
        j = np.searchsorted(av, e, side="right")
        y = np.where(j < len(av), av[np.minimum(j, len(av) - 1)], -1)
        return np.where(y <= sal, y, -1)
    c, k = salir_o_seguir(b, e, 1, sig, avisa)
    for w in (c, k):
        w["est"], w["mes"], w["tramo"] = estrato("BTC", w["e"], w["edad"]), mes_de(w["e"]), tramo_de(w["e"], 1440)
    for t in T:
        g, h = c[c["tramo"] == t], k[k["tramo"] == t]
        r = V.contra_estratos(g["d"], g["mes"], g["est"], h["d"], h["mes"], h["est"], meses(t, "2023-01-01"))
        fila("Q2 largo: salir cuando el libro se voltea a ventas menos seguir, contra salir a la misma edad", "BTC", t, r, valor=g["d"].mean(), control=g["d"].mean() - r["x"], n_ef=V.n_efectivo(g["x"], 1440), unidad="pb",
             nota=f"edad mediana del aviso {g['edad'].median():.0f} h; seguir deja {g['seguir'].mean() - COSTE:.1f} pb netos", neto=V.media(g["d"], g["mes"], meses(t, "2023-01-01")))


def q4(b: dict, d: pd.DataFrame, z: dict) -> None:
    k, v = empujones(z)
    e = k[k * 5 >= DESDE] * 5
    e = e[e + 71 < len(b["o"])]
    antes, fin, luego = (en_rejilla(d, e + a, ["v1"])[:, 0] for a in (0, 5, 10))
    r = np.log(b["o"][e + 70] / b["o"][e + 10]) * 1e4
    ok = np.isfinite(antes + fin + luego + r)
    vuelve, tr, m = luego >= antes, tramo_de(e, 70), mes_de(e)
    for t in T:
        a, c = ok & (tr == t) & vuelve, ok & (tr == t) & ~vuelve
        k = V.contra_estratos(r[a], m[a], m[a] // 3, r[c], m[c], m[c] // 3, meses(t, "2023-01-01"))
        q = a | c
        fila("Q4 empujon de compra: la hora siguiente si reponen la venta menos si no", "BTC", t, k, valor=r[a].mean(), control=r[a].mean() - k["x"], n_ef=V.n_efectivo(e[a], 60), unidad="pb",
             nota=f"empujones {q.sum()}, repuestos {100 * a.sum() / q.sum():.0f} %; venta a 1 % al acabar {100 * (np.median(fin[q] / antes[q]) - 1):+.1f} % y 5 min despues {100 * (np.median(luego[q] / antes[q]) - 1):+.1f} % (mediana)")


def muros() -> pd.DataFrame:
    d = pd.concat([pd.read_parquet(SALIDA / f"muros_{s}.parquet") for s in ACTIVOS], ignore_index=True)
    d["banda"] = np.digitize(d["dist_pb"], [10, 25, 50, 100])
    d["est"] = pd.factorize(d["bolsa"] + d["s"] + d["cual"] + d["banda"].astype(str))[0]
    d["bl"] = d["i"] // 360
    fin = np.minimum(np.minimum(d["desaparece"], d["tocado"]), d["perdido"])
    # al empatar manda el toque: pudo ejecutarse; perderlo de vista antes de nada = censurado
    d["fin"] = np.select([fin > 60, d["tocado"] == fin, d["desaparece"] == fin], ["sigue", "tocado", "desaparece"], "censurado")
    return d


def q3(d: pd.DataFrame) -> None:
    azar = np.random.default_rng(V.SEMILLA)
    g = d[d["fin"] != "censurado"]
    a, c = g[g["muro"]], g[~g["muro"]]
    c = c.iloc[azar.permutation(len(c))]
    c = c[c.groupby("est").cumcount() < 20 * c["est"].map(a["est"].value_counts()).fillna(0)]
    todos = np.unique(d["bl"])
    y = [(x["fin"] == "desaparece").astype(float).to_numpy() for x in (a, c)]
    r = V.contra_estratos(y[0], a["bl"], a["est"], y[1], c["bl"], c["est"], todos)
    fila("Q3 el muro desaparece en 60 min sin que lo toquen, menos un nivel corriente", "nueve bolsas, tres monedas", "propia", r, valor=100 * y[0].mean(), control=100 * (y[0].mean() - r["x"]), n_ef=a["bl"].nunique(),
         unidad="puntos de %", escala=100, nota=f"corrientes {len(c)}; censurados {100 * (d.loc[d['muro'], 'fin'] == 'censurado').mean():.0f} % de los muros")
    filas = []
    for (s, tipo), q in d.assign(tipo=np.where(d["bolsa"].str.endswith("spot"), "contado", "futuros")).groupby(["s", "tipo"]):
        for nom, w in (("muro", q[q["muro"]]), ("corriente", q[~q["muro"]])):
            filas.append({"moneda": s, "tipo": tipo, "nivel": nom, "n": len(w), "por_dia": len(w) / 10} | {f"{k}_%": 100 * (w["fin"] == k).mean() for k in ("desaparece", "tocado", "sigue", "censurado")}
                         | {"distancia_mediana_pb": w["dist_pb"].median(), "usd_mediana": w["usd"].median(), "vida_mediana_min_si_desaparece": w.loc[w["fin"] == "desaparece", "desaparece"].median()})
    pd.DataFrame(filas).to_csv(TABLAS / "T55Q3_muros.tsv", sep="\t", index=False, float_format="%.4g")
    w = d[d["muro"] & (d["fin"] != "censurado")].copy()
    w["d_int"] = pd.cut(w["dist_pb"], [-1, 10, 25, 50, 100, 1e4], labels=["0-10", "10-25", "25-50", "50-100", ">100"]).astype(str)
    w["vecinos"] = "x" + pd.cut(w["usd"] / w.groupby(["s", "bolsa"])["usd"].transform("median"), [0, 0.8, 1.25, 1e9], labels=["chico", "medio", "grande"]).astype(str)
    q = pd.concat([w.groupby(k)["fin"].value_counts(normalize=True).mul(100).unstack().assign(n=w.groupby(k).size(), rasgo=k).rename_axis("valor").reset_index() for k in ("d_int", "vecinos", "cual")])
    q.to_csv(TABLAS / "T55Q3_rasgos.tsv", sep="\t", index=False, float_format="%.4g")


def q5(d: pd.DataFrame) -> None:
    m = d[d["muro"]].sort_values("i", kind="stable")
    clave = ["bolsa", "s", "cual", "k"]
    ant = m.groupby(clave)[["i", "desaparece", "usd"]].shift()
    hueco = m["i"] - (ant["i"] + ant["desaparece"])
    razon = m["usd"] / ant["usd"]
    m["vuelve"] = ((ant["desaparece"] < 99999) & hueco.between(5, 1440) & razon.between(1 / 1.5, 1.5)).to_numpy()
    m["primera"] = ant["i"].isna().to_numpy()
    q = m[(m["tocado"] < 99999) & (m["tocado"] <= m[["desaparece", "perdido"]].min(axis=1)) & m["frena"].notna()]
    a, c = q[q["vuelve"]], q[q["primera"]]
    es = [pd.factorize(pd.concat([a, c])[["bolsa", "s", "cual"]].agg("".join, axis=1))[0]]
    r = V.contra_estratos(a["frena"], a["bl"], es[0][: len(a)], c["frena"], c["bl"], es[0][len(a):], np.unique(d["bl"]))
    fila("Q5 el muro que vuelve frena al precio, menos la primera vez", "nueve bolsas, tres monedas", "propia", r, valor=100 * a["frena"].mean(), control=100 * (a["frena"].mean() - r["x"]), n_ef=a["bl"].nunique(), unidad="puntos de %",
         escala=100, nota=f"primeras {len(c)}, frenan {100 * c['frena'].mean():.0f} %; muros que reaparecen {int(m['vuelve'].sum())} de {len(m)}")
    # lo mismo a igual distancia (banda) y tamano (veces la mediana de su bolsa, en cuatro tramos): sensibilidad, no decide
    x = pd.concat([a, c])
    tam = np.digitize(x["usd"] / m.groupby(["s", "bolsa"])["usd"].transform("median").reindex(x.index), [0.8, 1.25, 2])
    es = x["est"].to_numpy() * 4 + tam
    r = V.contra_estratos(a["frena"], a["bl"], es[: len(a)], c["frena"], c["bl"], es[len(a):], np.unique(d["bl"]))
    fila("Q5 lo mismo, a igual distancia y tamano", "nueve bolsas, tres monedas", "propia", r, "sensibilidad", 100 * a["frena"].mean(), 100 * (a["frena"].mean() - r["x"]), a["bl"].nunique(), "puntos de %", escala=100)


def main() -> None:
    b, sig, d = carga("BTC", ["o", "h", "l", "c", "oi", "fund"]), sigma_diaria("BTC"), fotos()
    fin = a_minuto(max(z for _, z in TRAMOS.values()))
    est = {k: estados(d, k, fin) for k in ("1", "5", "02")}
    FILAS.clear()
    f1(b, sig, est)
    x = anota(FILAS, f"F1{SUF}.tsv")
    print(x.drop(columns=["unidad"]).to_string(max_colwidth=80), flush=True)
    FILAS.clear()
    z = series("BTC")
    if "ajuste" in T:
        q1(b, sig, est["1"], z)
        q2(b, sig, est["1"])
        q4(b, d, z)
        f3()
        m = muros()
        q3(m)
        q5(m)
        for f in FILAS:
            f["familia"] = "T55-Q"
        x = anota(FILAS, "T55Q.tsv")
        print(x.drop(columns=["familia", "unidad"]).to_string(max_colwidth=140))


if __name__ == "__main__":
    main()
