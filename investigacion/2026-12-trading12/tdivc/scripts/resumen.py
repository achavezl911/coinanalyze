"""De las tablas por familia a lo que se lee: HIPOTESIS.tsv, POTENCIA.tsv, COBERTURA.tsv y las tablas en markdown del informe."""
from __future__ import annotations

import lib as L
import numpy as np
import pandas as pd
from mide import AQUI

T = AQUI / "tablas"
FAMILIAS = ["F7", "F3", "F2", "F6", "F4", "F1", "F5"]


def lee(n: str) -> pd.DataFrame:
    return pd.read_csv(T / f"{n}.tsv", sep="\t")


def hipotesis() -> pd.DataFrame:
    """Una fila por hipotesis y tramo: las preregistradas (deciden) y las exploratorias (no deciden), tambien las descartadas."""
    out = []

    def pon(fam, var, marco, hip, estado, f, ef, li, ls, p, holm, clase, b=np.nan):
        out.append({"familia": fam, "variante": var, "marco": marco, "hipotesis": hip, "estado": estado, "tramo": f["tramo"], "n": f.get("n"),
                    "n_ef": f.get("n_ef"), "efecto_A": ef, "li": li, "ls": ls, "efecto_B": b, "p": p, "holm": holm, "clase": clase})

    for fam in ["F1", "F2", "F3", "F4", "F5", "F6"]:
        for f in lee(fam).to_dict("records"):
            for h, n in (("DIR", "dir"), ("MAG", "mag")):
                pon(fam, f["variante"], f["marco"], h, "preregistrada", f, f[f"{n}_A"], f[f"{n}_A_li"], f[f"{n}_A_ls"], f[f"p_{n}"], f[f"h_{n}"], f["clase"], f[f"{n}_B"])
    f7 = lee("F7")
    for f in f7.to_dict("records"):
        g = f7[(f7["variante"] == f["variante"]) & (f7["marco"] == f["marco"])]
        for h, x, p, q, n in (("S1", "S1", "p_s1", "h_s1", f["n"]), ("S2", "dir_A", "p_dir", "h_s2", f["avisos"])):
            pasa = (g[q] < 0.05).all() and abs(np.sign(g[x]).sum()) == 2
            c = "SIN CALIBRAR" if not f["calibrada"] else "DESCRIPTOR" if pasa else "RUIDO"
            pon("F7", f["variante"], f["marco"], h, "preregistrada", {**f, "n": n}, f[x], f[x + "_li"], f[x + "_ls"], f[p], f[q], c)
    c7 = lee("F7_confluencia")
    for f in c7.to_dict("records"):
        g = c7[c7["marco"] == f["marco"]]
        c = "SIN CALIBRAR" if not f["calibrada"] else "DESCRIPTOR" if (g["h"] < 0.05).all() else "RUIDO"
        pon("F7", "C", f["marco"], "C", "preregistrada", f, f["dif"], f["li"], f["ls"], f["p"], f["h"], c)
    q = lee("Q_holm").set_index(["pregunta", "tramo"])
    for nom, x in banco().items():
        for f in x:
            h = q.loc[(nom, f["tramo"])]
            pon("Q", nom, f["marco"], nom, "preregistrada", f, f["x"], f["li"], f["ls"], h["p"], h["holm"], f["clase"])
    for f in lee("exploratorio_div").to_dict("records"):
        for h, n in (("DIR", "dir"), ("MAG", "mag")):
            pon(f["familia"], f["variante"], f["marco"], h, "exploratoria", f, f[f"{n}_A"], f[f"{n}_A_li"], f[f"{n}_A_ls"], f[f"p_{n}"], np.nan, "EXPLORATORIO", f[f"{n}_B"])
    for f in lee("exploratorio_votos").to_dict("records"):
        pon("votos", f["votos"], f["marco"], "DIR", "exploratoria", f, f["dir_A"], f["li"], f["ls"], np.nan, np.nan, "EXPLORATORIO")
    for f in lee("exploratorio_marco_arriba").to_dict("records"):
        pon(f["familia"], f["variante"], f["marco"], "marco de arriba", "exploratoria", f, f["dif_r"], f["li"], f["ls"], f["p"], np.nan, "EXPLORATORIO")
    for f in lee("B24").to_dict("records"):  # la lectura literal de las barreras: familia propia, preregistrada en la continuacion
        pon("B24 " + f["familia"], f["variante"], f["marco"], "DIR 24 h", "preregistrada", f, f["dir_A"], f["dir_A_li"], f["dir_A_ls"], f["p_dir"], f["h_dir"], f["clase"], f.get("dir_B", np.nan))
    for f in lee("F5_ultimo_pivote").to_dict("records"):
        pon("F5", f["variante"], f["marco"], "solo el ultimo pivote", "exploratoria", f | {"n": f["n_ultimo"]}, f["dir_A"], f["li"], f["ls"], np.nan, np.nan, "EXPLORATORIO")
    for f in lee("Q1_literal").to_dict("records"):
        pon("Q", "Q1 contra cualquier pivote", "1h", "sensibilidad de Q1", "exploratoria", f, f["dif"], f["li"], f["ls"], f["p"], np.nan, "EXPLORATORIO")
    for f in lee("Q4_patron").to_dict("records"):
        pon("Q", f"Q4 contra maximo confirmado, objetivo {f['objetivo']}", "1h", "sensibilidad de Q4", "exploratoria", f, f["dif"], f["li"], f["ls"], f["p"], np.nan, "EXPLORATORIO")
    for nom, ef, ley in (("Q1", "dif", ["familia", "variante", "marco"]), ("Q2", "mejora", ["clase", "marco"]), ("Q4", "dif", ["familia", "variante", "marco", "objetivo"])):
        for f in lee(nom).to_dict("records"):
            pon("Q", nom + " " + " ".join(str(f[k]) for k in ley if k != "marco"), f["marco"], "descriptiva de " + nom, "exploratoria", f, f[ef], f["li"], f["ls"], f["p"], np.nan, "EXPLORATORIO")
    return pd.DataFrame(out)


def banco() -> dict[str, list[dict]]:
    """La hipotesis de cada pregunta, con su clase."""
    q1, q2, q3, q4, q5 = (lee(f"Q{i}") for i in range(1, 6))
    h = lee("Q_holm")
    a = q1[(q1["familia"] == "F2") & (q1["variante"] == "perp") & (q1["marco"] == "1h")].assign(x=lambda d: d["dif"])
    b = q2[(q2["clase"] == "solo_perp") & (q2["marco"] == "1h")].assign(x=lambda d: d["mejora"])
    c = q3[(q3["dato"] == "captura propia") & q3["hueco"].str.startswith("las dos") & (q3["variante"] == "perp") & q3["p"].notna()]
    c = pd.concat([c.assign(tramo=t) for t in ("ajuste", "seleccion")]).assign(x=lambda d: d["exceso"], marco="15m")
    d = q4[(q4["familia"] == "F2") & (q4["variante"] == "perp") & (q4["marco"] == "1h") & (q4["objetivo"] == 1)].assign(x=lambda d: d["dif"])
    e = q5[q5["moneda"].eq("todas") & q5["p"].notna()].assign(x=lambda d: d["horas_media"], marco="4h")
    g = q5[q5["moneda"].eq("todas") & q5["p"].isna()].groupby("tramo")["n_ef"].min()
    e["n_ef"] = e["tramo"].map(g)
    out = {}
    for nom, x in (("Q1", a), ("Q2", b), ("Q3", c), ("Q4", d), ("Q5", e)):
        y = h[h["pregunta"] == nom]
        clase = "SIN CALIBRAR" if x["n_ef"].min() < 30 else "DESCRIPTOR" if (y["holm"] < 0.05).all() else "RUIDO"
        out[nom] = x.assign(clase=clase).to_dict("records")
    return out


def potencia() -> pd.DataFrame:
    """Lo que esta medida habria podido ver: semiancho del IC 95 % por marco, en sigmas y en pb, y el neto."""
    a = pd.concat([lee(f) for f in ("F1", "F2", "F3", "F4", "F5")])
    a = a[a["n_ef"] >= 30].copy()
    a["semi_r"] = (a["dir_A_ls"] - a["dir_A_li"]) / 2
    a["semi_neto"] = (a["neto1_ls"] - a["neto1_li"]) / 2
    g = a.groupby(["tramo", "marco"])
    t = pd.DataFrame({"celdas": g.size(), "semiancho_r_sigmas": g["semi_r"].median(), "neto1_mediano": g["neto1"].median(),
                      "semiancho_neto_pb": g["semi_neto"].median(), "celdas_neto_todo_negativo": g["neto1_ls"].apply(lambda x: int((x < 0).sum())),
                      "celdas_neto_todo_positivo": g["neto1_li"].apply(lambda x: int((x > 0).sum()))}).reset_index()
    t["orden"] = t["marco"].map(list(L.MARCOS).index)
    return t.sort_values(["tramo", "orden"]).drop(columns="orden")


def cobertura() -> pd.DataFrame:
    """Dias con dato por ano, moneda y serie."""
    filas = []
    for s in L.ACTIVOS:
        b = L.carga(s, series=["c", "vspot", "oi", "oi_bybit", "vperp3", "vspot3"])
        sig = np.load(L.SALIDA / "base" / f"{s}_sigma.npy")
        for ano in range(2020, 2027):
            i, j = L.a_minuto(f"{ano}-01-01"), min(L.a_minuto(f"{ano + 1}-01-01"), len(b["c"]))
            f = {"moneda": s, "ano": ano, "sigma_M1": int(np.isfinite(sig[i // 1440: j // 1440]).sum())}
            for k, nom in (("c", "perpetuo_binance"), ("vspot", "contado_binance"), ("oi", "oi_binance"), ("oi_bybit", "oi_bybit"),
                           ("vperp3", "perpetuo_3_bolsas"), ("vspot3", "contado_3_bolsas")):
                x = np.isfinite(b[k][i:j]).reshape(-1, 1440)
                f[nom] = int((x.sum(1) >= (250 if k.startswith("oi") else 1296)).sum())
            filas.append(f)
    return pd.DataFrame(filas)


def _n(x, d=3, signo=True):
    if not np.isfinite(x):
        return "·"
    return f"{x:+.{d}f}" if signo else f"{x:.{d}f}"


def markdown() -> str:
    out = []
    for fam in ("F3", "F2", "F6", "F4", "F1", "F5"):
        t = lee(fam)
        out += [f"\n### {fam}\n", "| variant · frame | n fit/sel (n eff) | per week and coin | DIR over A fit/sel | DIR over B fit/sel | MAG over A fit/sel | MAG over B fit/sel "
                "| P(TP first) 1:1 (base) fit/sel | net 1:1 bp [95 % CI] fit | net 1:1 bp [95 % CI] sel | class |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for (v, m), g in t.groupby(["variante", "marco"], sort=False):
            a, s = (g[g["tramo"] == k].iloc[0] for k in ("ajuste", "seleccion"))
            if min(a["n"], s["n"]) < 5:
                out.append(f"| {v} · {m} | {a['n']}/{s['n']} ({a['n_ef']}/{s['n_ef']}) | {a['por_semana']:.2f} | · | · | · | · | · | · | · | {a['clase']} |")
                continue
            par = [f"{_n(a[k])} / {_n(s[k])}" for k in ("dir_A", "dir_B", "mag_A", "mag_B")]
            tp = f"{100 * a['tp1']:.0f} % ({100 * a['tp1_base']:.0f}) / {100 * s['tp1']:.0f} % ({100 * s['tp1_base']:.0f})"
            ne = [f"{_n(x['neto1'], 1)} [{_n(x['neto1_li'], 0)}, {_n(x['neto1_ls'], 0)}]" for x in (a, s)]
            out.append(f"| {v} · {m} | {a['n']}/{s['n']} ({a['n_ef']}/{s['n_ef']}) | {a['por_semana']:.2f} / {s['por_semana']:.2f} | {' | '.join(par)} | {tp} | {ne[0]} | {ne[1]} | {a['clase']} |")
    return "\n".join(out)


def main() -> None:
    h = hipotesis()
    h.to_csv(AQUI / "HIPOTESIS.tsv", sep="\t", index=False, float_format="%.5g", na_rep="NA")
    potencia().to_csv(T / "POTENCIA.tsv", sep="\t", index=False, float_format="%.4g", na_rep="NA")
    cobertura().to_csv(T / "COBERTURA.tsv", sep="\t", index=False)
    (T / "tablas.md").write_text(markdown() + "\n")
    u = h.drop_duplicates(["familia", "variante", "marco", "hipotesis", "estado"])
    print(u.groupby(["estado", "familia", "clase"]).size().to_string())
    print("total", u.groupby("estado").size().to_dict(), len(u))
    print(potencia().round(3).to_string(index=False))


if __name__ == "__main__":
    main()
