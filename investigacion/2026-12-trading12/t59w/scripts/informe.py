"""Rellena las tablas de INFORME.md desde tablas/*.tsv, entre <!-- tabla:X --> y <!-- fin:X -->. El texto no lo toca. Con --comprueba no escribe: sale con 1 si algo no cuadra."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).resolve().parents[1]
T = AQUI / "tablas"
CLASE = {"RUIDO": "NOISE", "SIN CALIBRAR": "UNCALIBRATED", "CANDIDATA": "CANDIDATE", "DESCRIPTOR": "DESCRIPTOR"}
TR = (("ajuste", "fit"), ("seleccion", "sel"))
MIN = 5


def lee(x: str) -> pd.DataFrame:
    return pd.read_csv(T / f"{x}.tsv", sep="\t")


def num(x, d=2, signo=True) -> str:
    return "—" if x is None or pd.isna(x) else f"{x:{'+' if signo else ''},.{d}f}"


def ic(r, t, x="x", d=2, li="li", ls="ls") -> str:
    a, b, c = (r.get(f"{k}_{t}" if t else k) for k in (x, li, ls))
    if pd.isna(a):
        return "—"
    return f"{num(a, d)} [{num(b, d)}, {num(c, d)}]" if not pd.isna(b) and casos(r, t) >= MIN else num(a, d)


def casos(r, t) -> float:
    """El grupo mas pequeno de los que se comparan. Con menos de MIN casos el remuestreo repite los mismos dos o tres meses y su intervalo engana: solo se ensena la media."""
    v = [r.get(f"{k}_{t}" if t else k) for k in ("n", "n2")]
    return min(x for x in v if x is not None and not pd.isna(x))


def pe(x) -> str:
    return "—" if pd.isna(x) else ("<0.001" if x < 0.001 else f"{x:.3f}")


def ent(x) -> str:
    return "—" if pd.isna(x) else f"{int(x):,}"


def tabla(cab: list[str], filas: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(cab) + " |", "|" + "---|" * len(cab), *("| " + " | ".join(map(str, f)) + " |" for f in filas)])


def familia(f: str, d: int = 2) -> str:
    filas = []
    for r in lee(f).to_dict("records"):
        for t, et in TR:
            filas.append([f"{r['definicion']} {r['marco']} {r['aviso']}" if t == "ajuste" else "", et, f"{ent(r[f'n_{t}'])} ({ent(r[f'n_ef_{t}'])})", ic(r, t, d=d), pe(r[f"p_{t}"] if casos(r, t) >= MIN else None), pe(r[f"holm_{t}"]),
                          num(r[f"neto_{t}"], 1) + (f" [{num(r[f'neto_li_{t}'], 0)}, {num(r[f'neto_ls_{t}'], 0)}]" if casos(r, t) >= MIN else ""), CLASE[r["clase"]] if t == "ajuste" else ""])
    return tabla(["Cell", "Sample", "n (eff.)", "Effect over control [95 % CI]", "p", "Holm", "Net bp [CI]", "Class"], filas)


def f2() -> str:
    x = lee("F2")
    filas = []
    for (d, m, a), g in x.groupby(["definicion", "marco", "aviso"], sort=False):
        g = g.set_index("desenlace")
        for t, et in TR:
            filas.append([f"{d} {m} {a}" if t == "ajuste" else "", et, f"{ent(g.loc['r1', f'n_{t}'])} ({ent(g.loc['r1', f'n_ef_{t}'])})", *(ic(g.loc[k], t) for k in ("r1", "r3", "r6")), ic(g.loc["tp"], t, d=3),
                          pe(g[f"holm_{t}"].min()), CLASE[g["clase"].iloc[0]] if t == "ajuste" else ""])
    return tabla(["Cell", "Sample", "n (eff.)", "1 candle", "3 candles", "6 candles", "Target before stop (share)", "Lowest Holm", "Class"], filas)


def f4() -> str:
    filas = []
    for r in lee("F4").to_dict("records"):
        for t, et in TR:
            filas.append([f"{r['definicion']} {r['marco']} {r['aviso']}" if t == "ajuste" else "", et, f"{ent(r[f'n_{t}'])} / {ent(r[f'n2_{t}'])}", ic(r, t), pe(r[f"p_{t}"] if casos(r, t) >= MIN else None), pe(r[f"holm_{t}"]),
                          ic(r, t, "azar", li="azar_li", ls="azar_ls"), CLASE[r["clase"]] if t == "ajuste" else ""])
    return tabla(["Cell", "Sample", "n low / high", "Low minus high volume, σ [CI]", "p", "Holm", "Same difference in random ranges", "Class"], filas)


QUE = {
    "Q1": "Springs minus random ranges, 12 candles, σ", "Q2": "Upthrusts minus random ranges, 12 candles, σ", "Q3": "Low minus high volume, σ", "Q4": "Improvement at 4h minus at 1h, σ",
    "Q6": "First touch of a border after recognition, excess of the race to the other border", "Q7": "Only the perpetual breaks minus both break, σ",
    "Q8": "Size of the move (no direction) after springs with falling OI, σ", "Q9": "Spring to the top of the range, excess of the race",
    "Q10": "Same race, ranges after a fall minus after a rise", "Q11": "Net of entering 5 min late minus on time, bp", "Q12": "Springs with the other two coins longer than usual minus the rest, σ"}


def fb() -> str:
    filas = []
    for r in lee("FB").to_dict("records"):
        d = 1 if r["pregunta"] == "Q11" else 3 if r["pregunta"] in ("Q6", "Q9", "Q10") else 2
        for t, et in TR:
            n2 = r.get(f"n2_{t}")
            filas.append([f"{r['pregunta']} · {QUE[r['pregunta']]}" if t == "ajuste" else "", et, ent(r[f"n_{t}"]) + (f" vs {ent(n2)}" if not pd.isna(n2) else "") + f" ({ent(r[f'n_ef_{t}'])})", ic(r, t, d=d),
                          pe(r[f"p_{t}"]), pe(r[f"holm_{t}"]), num(r.get(f"neto_{t}"), 1), CLASE[r["clase"]] if t == "ajuste" else ""])
    return tabla(["Question", "Sample", "n (eff.)", "Effect over control [95 % CI]", "p", "Holm", "Net bp", "Class"], filas)


def netos() -> str:
    filas = [[r["marco"], r["aviso"], dict(TR)[r["tramo"]], f"{ent(r['n'])} ({ent(r['n_ef'])})", num(r["bruto_pb"], 1), f"{num(r['neto_pb'], 1)} [{num(r['li'], 0)}, {num(r['ls'], 0)}]", num(r["estres_pb"], 1),
              num(r["neto_azar_pb"], 1), f"{100 * r['acierta']:.1f} / {100 * r['acierta_azar']:.1f}"] for r in lee("netos").to_dict("records")]
    return tabla(["Frame", "Alert", "Sample", "n (eff.)", "Gross bp", "Net bp [CI]", "Net, +2 bp stress", "Net of random ranges", "Target first %, real / random"], filas)


def control_b() -> str:
    filas = []
    for r in lee("control_b").to_dict("records"):
        for t, et in TR:
            filas.append([" ".join(str(r[k]) for k in ("definicion", "marco", "aviso") if not pd.isna(r[k])) if t == "ajuste" else "", et, f"{ent(r[f'n_{t}'])} / {ent(r[f'rupturas_{t}'])}", f"{100 * r[f'vuelve_{t}']:.0f}",
                          f"{num(r[f'dif_{t}'])} [{num(r[f'li_{t}'])}, {num(r[f'ls_{t}'])}]", num(r[f"neto_ruptura_{t}"], 1)])
    return tabla(["Cell", "Sample", "Alerts / breaks", "Breaks that return %", "Waiting minus entering at any break, σ [CI]", "Net bp of entering at the break"], filas)


def fases() -> str:
    x = lee("fases")
    filas = []
    for (m, t), g in x.groupby(["marco", "tipo"], sort=False):
        s = g.sum(numeric_only=True)
        filas.append([m, {"acumulacion": "accumulation", "distribucion": "distribution"}[t], *(f"{ent(s[k])} ({s[f'azar_{k}']:.1f})" for k in ("climax", "llega_B", "llega_C", "llega_D", "llega_E")),
                      "/".join(ent(v) for v in g["llega_E"])])
    return tabla(["Frame", "Schematic", "Climax", "Reaches B", "Reaches C", "Reaches D", "Complete (E)", "E by coin BTC/ETH/SOL"], filas)


def nombres() -> str:
    x = lee("fases_nombres")
    filas = []
    for (m, f), g in x.groupby(["marco", "fase"], sort=False):
        s = g.sum(numeric_only=True)
        if s["velas"] == 0:
            continue
        filas.append([m, f, ent(s["estructuras"]), ent(s["velas"]), *(f"{100 * s[k] / s['velas']:.0f}" for k in ("a12", "a40", "a100", "final")), f"{100 * (g['azar_final'] * g['velas']).sum() / s['velas']:.0f}"])
    return tabla(["Frame", "Label", "Structures", "Candles with the label", "Withdrawn 12 candles later %", "40 later %", "100 later %", "In the end %", "In the end, random series %"], filas)


def despues() -> str:
    filas = []
    for r in lee("fases_despues").to_dict("records"):
        pocos = r["n_ef"] < 30
        filas.append([r["marco"], r["fase"], f"{ent(r['n'])} ({ent(r['n_ef'])})", ic(r, ""), num(r["casos_por_anio"], 1, False), ent(r["casos_que_hacen_falta"]),
                      num(r["anios_que_hacen_falta"], 0, False), "UNCALIBRATED" if pocos else "exploratory"])
    return tabla(["Frame", "Phase", "n (eff.)", "12 candles after, σ over base rate [CI]", "Cases a year", "Cases needed for ½σ", "Years needed", "Status"], filas)


def climax() -> str:
    que = {"climax de venta": "selling climax", "climax de compra": "buying climax", "los dos": "both"}
    filas = [[r["marco"], que.get(r["que"], r["que"]), dict(TR)[r["tramo"]], f"{ent(r['n'])} ({ent(r['n_ef'])})", f"{num(r['menos_base'])} [{num(r['li'])}, {num(r['ls'])}]",
              f"{num(r['menos_vela_fuerte'])} [{num(r['vf_li'])}, {num(r['vf_ls'])}]", f"{num(r['seguir_neto_pb'], 1)} [{num(r['sn_li'], 0)}, {num(r['sn_ls'], 0)}]"] for r in lee("climax").to_dict("records")]
    return tabla(["Frame", "Climax", "Sample", "n (eff.)", "Turn, σ over base rate [CI]", "Turn, σ over other strong candles [CI]", "Following it with barriers, net bp [CI]"], filas)


def potencia() -> str:
    x = lee("potencia")
    filas = []
    for (d, m, a), g in x.groupby(["definicion", "marco", "aviso"], sort=False):
        g = g.set_index("efecto")
        filas.append([f"{d} {m} {a}", num(g["sigma_mediana_pb"].iloc[0], 0, False), num(g.loc["coste", "efecto_sigmas"], 2, False), num(g["casos_por_anio"].iloc[0], 0, False), num(g.loc["medio_sigma", "anios_que_hacen_falta"], 0, False),
                      num(g.loc["coste", "anios_que_hacen_falta"], 0, False)])
    return tabla(["Cell", "One σ, bp", "Cost in σ", "Cases a year", "Years to see ½σ", "Years to see an edge equal to the cost"], filas)


def vida() -> str:
    filas = [[r["definicion"], r["marco"], dict(TR)[r["tramo"]], ent(r["rangos"]), ent(r["velas_antes"]), ent(r["velas_despues"]), num(r["altura_sigmas"], 1, False)] for r in lee("vida_util").to_dict("records")]
    return tabla(["Def.", "Frame", "Sample", "Ranges", "Median candles before it can be recognised", "Median candles left after", "Distance to the far border, σ"], filas)


def usado() -> str:
    que = {"C1": "Springs, pooled", "C2": "Upthrusts, pooled", "C3": "Low minus high volume", "C4": "Upthrust D1 1h", "C5": "Turn after a 1h climax"}
    filas = [[f"{r['id']} · {que[r['id']]}", f"{ent(r['n'])} ({ent(r['n_ef'])})", ic(r, ""), pe(r["p"]), pe(r["holm"]), f"{num(r['neto_pb'], 1)} [{num(r['neto_li'], 0)}, {num(r['neto_ls'], 0)}]"] for r in lee("usado").to_dict("records")]
    return tabla(["Frozen", "n (eff.)", "Effect, σ [CI]", "p", "Holm (5)", "Net bp [CI]"], filas)


def huecos() -> str:
    x = lee("huecos")
    filas = [[ent(m), *(f"{ent(g.set_index('moneda').loc[c, 'se_pierden'])} of {ent(g.set_index('moneda').loc[c, 'alertas'])}" for c in ("BTC", "ETH", "SOL")), ent(g["aparecen"].sum())]
             for m, g in x.groupby("minutos_perdidos_al_dia")]
    return tabla(["Minutes missing, one hole a day", "Lost alerts BTC", "ETH", "SOL", "False new alerts, three coins"], filas)


def main() -> None:
    pon = {"F1": lambda: familia("F1"), "F2": f2, "F3": lambda: familia("F3", 3), "F4": f4, "FB": fb, "netos": netos, "control_b": control_b, "fases": fases, "nombres": nombres, "despues": despues, "climax": climax,
           "potencia": potencia, "vida": vida, "usado": usado, "huecos": huecos}
    p = AQUI / "INFORME.md"
    antes = p.read_text()
    texto = antes
    for k, f in pon.items():
        patron = re.compile(rf"(<!-- tabla:{k} -->\n).*?(<!-- fin:{k} -->)", re.S)
        assert len(patron.findall(texto)) == 1, k
        texto = patron.sub(lambda m, f=f: f"{m[1]}\n{f()}\n\n{m[2]}", texto)
    if "--comprueba" in sys.argv:
        sys.exit(int(texto != antes))
    p.write_text(texto)
    print(f"{len(pon)} tablas en INFORME.md")


if __name__ == "__main__":
    main()
