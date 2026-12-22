"""Pone en INFORME.md las tablas que salen de tablas/*.tsv, entre las marcas <!-- X --> y <!-- /X -->. El texto es a mano."""
from __future__ import annotations

import re

import lib as L
import numpy as np
import pandas as pd
import resumen as R

SIN_SITIO = ("3d", "9d")  # todas sin calibrar: van solo en tablas/tablas.md


def con_ic(f: pd.Series, k: str, d: int = 3) -> str:
    if k not in f or not np.isfinite(f[k]):
        return "·"
    return f"{f[k]:+.{d}f} [{f[k + '_li']:+.{d}f}, {f[k + '_ls']:+.{d}f}]"


def par(t: pd.DataFrame, **k) -> tuple[pd.Series, pd.Series]:
    for c, v in k.items():
        t = t[t[c] == v]
    return tuple(t[t["tramo"] == x].iloc[0] for x in ("ajuste", "seleccion"))


def familia(fam: str) -> str:
    t = R.lee(fam)
    out = ["| variant · frame | n fit / sel (n eff) | alerts per week and coin | DIR over base, fit | DIR over base, sel | DIR over control B, fit | DIR over control B, sel "
           "| net 1:1, bp, fit | net 1:1, bp, sel | class |", "|" + "---|" * 10]
    for v, m in t[["variante", "marco"]].drop_duplicates().to_numpy():
        if m in SIN_SITIO:
            continue
        a, s = par(t, variante=v, marco=m)
        out.append(f"| {v} · {m} | {a['n']} / {s['n']} ({a['n_ef']} / {s['n_ef']}) | {a['por_semana']:.1f} / {s['por_semana']:.1f} | "
                   + " | ".join(con_ic(f, k) for k in ("dir_A", "dir_B") for f in (a, s)) + " | "
                   + " | ".join(con_ic(f, "neto1", 0) for f in (a, s)) + f" | {a['clase']} |")
    return "\n".join(out)


def f7() -> str:
    t, d = R.lee("F7"), R.lee("F7_descriptivo")
    h = R.hipotesis()
    h = h[h["familia"] == "F7"].drop_duplicates(["variante", "marco", "hipotesis"]).set_index(["variante", "marco", "hipotesis"])["clase"]
    u = R.lee("usado_corregido").set_index(["variante", "marco"])
    giros = d.groupby(["variante", "marco"])["giros_semana"].mean()
    out = ["| definition · frame | n eff of turns fit / sel | turns per week and coin | same label 10 bars later: real / chance, fit | real / chance, sel | S1, fit | S1, sel | S1, used tail "
           "| S2 (price after the turn, σ over base), fit / sel | net 1:1 at the turn, bp, fit / sel | class S1 · S2 |", "|" + "---|" * 11]
    for v in ("E", "D"):
        for m in L.MARCOS:
            a, s = par(t, variante=v, marco=m)
            us = con_ic(u.loc[(v, m)], "S1") if (v, m) in u.index else "not opened"
            out.append(f"| {v} · {m} | {a['n_ef']} / {s['n_ef']} | {giros[v, m]:.2f} | " + " | ".join(f"{100 * f['persiste']:.1f} % / {100 * f['persiste_azar']:.1f} %" for f in (a, s))
                       + f" | {con_ic(a, 'S1')} | {con_ic(s, 'S1')} | {us} | {R._n(a['dir_A'])} / {R._n(s['dir_A'])} | {R._n(a['neto1'], 0)} / {R._n(s['neto1'], 0)} | "
                       f"{h[v, m, 'S1']} · {h[v, m, 'S2']} |")
    c = R.lee("F7_confluencia")
    out += ["", "| confluence (E) | turns with / against the two upper frames, fit; sel (n eff) | difference in σ, fit | difference in σ, sel | net 1:1 with both in favour, bp | class |", "|" + "---|" * 6]
    for m in c["marco"].unique():
        a, s = par(c, marco=m)
        f = [f"{x['dif']:+.3f} [{x['li']:+.3f}, {x['ls']:+.3f}]" for x in (a, s)]
        out.append(f"| {m} | {a['n']} / {a['n_contra']}; {s['n']} / {s['n_contra']} ({a['n_ef']}; {s['n_ef']}) | {f[0]} | {f[1]} | {a['neto1_favor']:+.0f} / {s['neto1_favor']:+.0f} | {h['C', m, 'C']} |")
    return "\n".join(out)


UNIDAD = {"Q1": ("share of BTC alerts also seen in ETH or SOL within ±1 bar, minus random pivots", 100, "pp"),
          "Q2": ("net 1:1 of futures-only divergences over the base rate of the same hours", 1, "bp"),
          "Q3": ("long liquidations in the 4 h after the alert (over volume): early morning + weekend minus US hours", 1, "bp of volume"),
          "Q4": ("closing the long at the alert minus holding, over closing at a random time of the same age", 1, "bp"),
          "Q5": ("hours until half the rise is lost: OI down minus OI up", 1, "h")}


def banco() -> str:
    h = R.lee("Q_holm").set_index(["pregunta", "tramo"])["holm"]
    out = ["| question | what is compared | n fit / sel (n eff) | effect, fit | effect, sel | Holm fit / sel | class |", "|" + "---|" * 7]
    for q, filas in R.banco().items():
        nom, k, uni = UNIDAD[q]
        a, s = ({f["tramo"]: f for f in filas}[x] for x in ("ajuste", "seleccion"))
        ef = [f"{k * f['x']:+.1f} [{k * f['li']:+.1f}, {k * f['ls']:+.1f}] {uni}" for f in (a, s)]
        una = q == "Q3"
        out.append(f"| {q} | {nom} | " + (f"{a['n']} ({a['n_ef']:.0f}), one sample" if una else f"{a['n']} / {s['n']} ({a['n_ef']:.0f} / {s['n_ef']:.0f})")
                   + f" | {ef[0]} | {'same sample' if una else ef[1]} | {h[q, 'ajuste']:.3f} / {h[q, 'seleccion']:.3f} | {a['clase']} |")
    return "\n".join(out)


def potencia() -> str:
    t = R.lee("POTENCIA")
    out = ["| frame | cells | half-width of the 95 % CI of DIR, σ, fit / sel | half-width of the CI of the net, bp, fit / sel | median net 1:1, bp | cells whose whole net CI is below 0 | above 0 |", "|" + "---|" * 7]
    for m in t["marco"].unique():
        a, s = par(t, marco=m)
        out.append(f"| {m} | {a['celdas']} / {s['celdas']} | {a['semiancho_r_sigmas']:.3f} / {s['semiancho_r_sigmas']:.3f} | {a['semiancho_neto_pb']:.1f} / {s['semiancho_neto_pb']:.1f} | "
                   f"{a['neto1_mediano']:+.1f} / {s['neto1_mediano']:+.1f} | {a['celdas_neto_todo_negativo']} / {s['celdas_neto_todo_negativo']} | {a['celdas_neto_todo_positivo']} / {s['celdas_neto_todo_positivo']} |")
    return "\n".join(out)


def retraso() -> str:
    p, d = R.lee("retraso_pivote").set_index("marco"), R.lee("F7_descriptivo")
    g = d.drop_duplicates(["variante", "marco", "moneda"]).groupby(["variante", "marco"])["retraso_pct_mediana"].median()
    out = ["| frame | a pivot is known after | price already moved by then, median (1 in 10 more than) | turn of trend D known: moved from the extreme, median of the three coins | turn of trend E |", "|" + "---|" * 5]
    for m, f in p.iterrows():
        h = f["horas_hasta_el_aviso"]
        out.append(f"| {m} | {f'{h:.0f} h' if h >= 1 else f'{60 * h:.0f} min'} | {f['recorrido_pct_mediana']:.1f} % ({f['recorrido_pct_p90']:.1f} %) | {g['D', m]:.1f} % | {g['E', m]:.1f} % |")
    return "\n".join(out)


def main() -> None:
    ruta = R.AQUI / "INFORME.md"
    t = ruta.read_text()
    piezas = {**{f: familia(f) for f in ("F1", "F2", "F3", "F4", "F5", "F6")}, "F7": f7(), "BANCO": banco(), "POTENCIA": potencia(), "RETRASO": retraso()}
    for k, x in piezas.items():
        t, n = re.subn(rf"<!-- {k} -->.*?<!-- /{k} -->", lambda _, k=k, x=x: f"<!-- {k} -->\n{x}\n<!-- /{k} -->", t, flags=re.S)
        if n != 1:
            raise SystemExit(f"{k}: {n} marcas en INFORME.md")
    ruta.write_text(t)


if __name__ == "__main__":
    main()
