"""Familia C y las cinco preguntas del banco de T48 (preregistro/C.md): ¿vale algo una zona cargada del mapa?"""

from __future__ import annotations

import numpy as np
from a_ballena import media
from lib import ACTIVOS, SEMILLA, TRAMOS, escribe_tsv, exige_preregistro, holm, remuestrea
from mapa import CUBO, EDAD, Mapa, cargadas, fria, reparte, toque, volumen
from sucesos import DIA, Serie

TR = ("ajuste", "seleccion")
BLOQUE = 14 * DIA
EDADES = (0, DIA, 3 * DIA, 7 * DIA, EDAD + 1)
NOM_EDAD = ("0-24 h", "1-3 d", "3-7 d", "7-14 d")


def cajon(edad: int) -> int:
    return int(np.searchsorted(EDADES, edad, side="right")) - 1


def nodos(S: Serie, vol: np.ndarray, tramo: str) -> list[dict]:
    """Un suceso por dia y tipo de zona (cargada, fria), con la media de sus AZAR del mismo lado y edad."""
    a, b = TRAMOS[tramo]
    dias = np.arange(max(a // DIA, 7), (b - EDAD) // DIA)
    lab = (dias + 2) % 7 < 5
    rng = np.random.default_rng(SEMILLA + 100 + ACTIVOS.index(S.activo))
    out = []
    for d in dias:
        t = int(d) * DIA
        m = Mapa(S, vol, t)
        if not m.vale:
            continue
        top = cargadas(m.h)
        f = fria(m.h, top)
        pool = dias[(lab == ((d + 2) % 7 < 5)) & (dias != d)]
        azar = [int(x) * DIA for x in rng.permutation(pool) if np.isfinite(S.sig[x]) and np.isfinite(S.c[x * DIA - 1])][:20]
        for tipo, k in (("cargada", top[0]), ("fria", f)):
            if k is None:
                continue
            lo, hi = m.zona(k)
            e = toque(S, t, lo, hi, m.s, b)
            if e is None:
                continue
            c = []
            for u in azar:
                su, pu = S.s(u), float(S.c[u - 1])
                x = toque(S, u, pu + (lo - m.p) / m.s * su, pu + (hi - m.p) / m.s * su, su, b)
                if x and x["lado"] == e["lado"] and cajon(x["edad"]) == cajon(e["edad"]):
                    c.append(x)
            r = [x for x in c if x["aguanta"] >= 0]
            ok = e["aguanta"] >= 0
            out.append({"tipo": tipo, "activo": S.activo, "lado": e["lado"], "cajon": cajon(e["edad"]), "bl": t // BLOQUE, "sin": not ok,
                        "ag": float(e["aguanta"]) if ok else np.nan, "agc": media(x["aguanta"] for x in r), "r4": e["r4"], "r4c": media(x["r4"] for x in c),
                        "min": e["min"], "minc": [x["min"] for x in c], "cruza": e["cruza"], "cruzac": [(x["cruza"], x["aguanta"]) for x in r]})
    return out


def pareado(ev: list[dict], pasa: bool = False) -> dict:
    y = np.array([x["ag"] - x["agc"] for x in ev]) * (-1 if pasa else 1)
    z = remuestrea(y, np.array([x["bl"] for x in ev]))
    k = np.isfinite(y)
    ag, agc = (np.array([x[q] for x in ev])[k] for q in ("ag", "agc"))
    z["media"], z["control"] = (1 - ag.mean(), 1 - agc.mean()) if pasa else (ag.mean(), agc.mean())
    return z


def lleno(S: Serie, vol: np.ndarray, tramo: str) -> list[dict]:
    """T48-Q2: rejilla de 4 h con la cuota del volumen que cayo donde esta el precio y si el movimiento de 24 h siguio."""
    t = np.arange(DIA, len(S.c) - 240, 240)
    q, vt = np.full(len(t), np.nan), np.full(len(t), np.nan)
    for i, x in enumerate(t):
        s, p, v = S.s(x), S.c[x - 1], vol[x - 240:x]
        if np.isfinite(s) and np.isfinite(p) and np.isfinite(v).all() and np.isfinite(S.l[x - 240:x]).all():
            vt[i] = v.sum()
            q[i] = reparte(S.l[x - 240:x], S.h[x - 240:x], v, p + np.array([-1.5, 1.5]) * CUBO * s)[0] / vt[i] if vt[i] > 0 else np.nan
    p90, p50, rel = (np.full(len(t), np.nan) for _ in range(3))
    for i in range(180, len(t)):
        h = q[i - 180:i]
        h = h[np.isfinite(h)]
        if len(h) >= 120:
            p90[i], p50[i] = np.quantile(h, (0.9, 0.5))
            rel[i] = np.log(vt[i] / np.nanmean(vt[i - 180:i]))
    sg = np.array([S.s(x) for x in t]) * np.sqrt(4 / 24)
    mov = S.c[t - 1] - S.c[np.maximum(t - 1 - DIA, 0)]
    r4 = (S.c[t + 239] - S.c[t - 1]) / sg
    y = np.sign(mov) * r4
    a, b = TRAMOS[tramo]
    en = (t >= a) & (t < b - DIA) & np.isfinite(y) & np.isfinite(rel)
    L, C = np.flatnonzero(en & (q >= p90)), np.flatnonzero(en & (q <= p50))
    out = []
    for i in L:
        c = C[(np.abs(t[C] - t[i]) <= 180 * DIA) & ((t[C] - t[i]) % DIA == 0)]
        c = c[np.argsort(np.abs(rel[c] - rel[i]), kind="stable")[:5]]
        out.append({"bl": int(t[i] // BLOQUE), "y": y[i], "yc": y[c].mean() if len(c) else np.nan, "m": abs(r4[i]), "mc": np.abs(r4[c]).mean() if len(c) else np.nan,
                    "pb": 1e4 * y[i] * sg[i]})
    return out


def huecos(S: Serie, vol: np.ndarray, tramo: str, sorteos: int = 20) -> list[dict]:
    """T48-Q5: cuantas de las 5 zonas cambian al quitar minutos, y cuantos cubos pisados parecen frios sin serlo."""
    a, b = TRAMOS[tramo]
    rng = np.random.default_rng(SEMILLA + 200 + ACTIVOS.index(S.activo))
    out = []
    for d in range(max(a // DIA, 8), b // DIA):
        for dias in (1, 7):
            t = d * DIA
            m = Mapa(S, vol, t, dias)
            if not m.vale:
                continue
            top = cargadas(m.h)

            def cambia(h: np.ndarray) -> float:
                n = cargadas(h)
                return float(np.mean([all(abs(k - x) > 1 for x in n) for k in top]))  # noqa: B023

            fila = {"bl": t // BLOQUE, "dias": dias}
            for q in (1, 5, 30, 120):
                cb, fr = [], []
                for i in rng.integers(0, dias * DIA - q + 1, sorteos):
                    x = slice(int(i), int(i) + q)
                    falta = reparte(m.lo[x], m.hi[x], m.v[x], m.bordes)
                    pisa = falta > 0
                    cb.append(cambia(np.maximum(m.h - falta, 0)))
                    if pisa.any():
                        fr.append(np.mean(falta[pisa] > 0.5 * m.h[pisa]))
                fila[f"c{q}"], fila[f"f{q}"] = float(np.mean(cb)), media(fr)
            v = Mapa(S, vol, t, dias, corre=120, bordes=m.bordes)
            fila["viejo"] = cambia(v.h) if v.vale else np.nan
            out.append(fila)
    return out


def main() -> None:
    exige_preregistro("C.md")
    SS = {a: Serie(a, "perpetuo") for a in ACTIVOS}
    V = {a: volumen(a) for a in ACTIVOS}
    filas = []
    for t in TR:
        def pon(fam, que, z, primario=0, nota=""):
            filas.append({"familia": fam, "tramo": t, "que": que, "primario": primario, **z, "nota": nota})  # noqa: B023
        ev = [x for a in ACTIVOS for x in nodos(SS[a], V[a], t)]
        car, fri = [x for x in ev if x["tipo"] == "cargada"], [x for x in ev if x["tipo"] == "fria"]
        bl = np.array([x["bl"] for x in car])
        pon("C1", "la zona mas cargada aguanta - AZAR", pareado(car), 1, f"sin resolver en 24 h: {sum(x['sin'] for x in car)} de {len(car)}")
        z = remuestrea(np.array([x["r4"] - x["r4c"] for x in car]), bl)
        z["media"], z["control"] = np.nanmean([x["r4"] for x in car]), np.nanmean([x["r4c"] for x in car])
        pon("C2", "|retorno 4 h| desde el toque - AZAR (sigmas)", z, 1)
        pon("C3", "la zona fria PASA - AZAR", pareado(fri, True), 1, f"sin resolver en 24 h: {sum(x['sin'] for x in fri)} de {len(fri)}")
        # Q1
        for a in ACTIVOS:
            pon("T48-Q1", f"aguanta - AZAR, {a}", pareado([x for x in car if x["activo"] == a]))
        g, c = [x for x in car if x["activo"] != "BTC"], [x for x in car if x["activo"] == "BTC"]
        y = [np.array([x["ag"] - x["agc"] for x in q]) for q in (g, c)]
        pon("T48-Q1", "(ETH y SOL) - BTC", remuestrea(y[0], np.array([x["bl"] for x in g]), y[1], np.array([x["bl"] for x in c])), 1)
        # Q2
        L = [x for a in ACTIVOS for x in lleno(SS[a], V[a], t)]
        bq = np.array([x["bl"] for x in L])
        z = remuestrea(np.array([x["y"] - x["yc"] for x in L]), bq)
        z["media"], z["control"] = np.mean([x["y"] for x in L]), np.nanmean([x["yc"] for x in L])
        g = remuestrea(np.array([x["pb"] for x in L]), bq)
        pon("T48-Q2", "se llena la zona: el movimiento de 24 h sigue 4 h mas - volumen repartido (sigmas)", z, 1,
            f"quedarse: la posicion que iba ganando saca {g['efecto']:+.1f} pb [{g['lo']:+.1f}, {g['hi']:+.1f}] en 4 h y la que iba perdiendo lo contrario")
        z = remuestrea(np.array([x["m"] - x["mc"] for x in L]), bq)
        z["media"], z["control"] = np.mean([x["m"] for x in L]), np.nanmean([x["mc"] for x in L])
        pon("T48-Q2", "magnitud de las 4 h siguientes - volumen repartido (sigmas)", z)
        # Q3
        com = [x for x in car if x["lado"] > 0]
        for i, n in enumerate(NOM_EDAD):
            pon("T48-Q3", f"zona de compra, edad {n}: aguanta - AZAR", pareado([x for x in com if x["cajon"] == i]))
        nu, vi = [x for x in com if x["cajon"] == 0], [x for x in com if x["cajon"] >= 2]
        pon("T48-Q3", "efecto con <= 24 h - efecto con 3-14 d", remuestrea(np.array([x["ag"] - x["agc"] for x in nu]), np.array([x["bl"] for x in nu]),
                                                                       np.array([x["ag"] - x["agc"] for x in vi]), np.array([x["bl"] for x in vi])), 1)
        # Q4
        res = [x for x in car if x["lado"] < 0]
        z = pareado(res, True)
        cr = [x for x in res if x["cruza"] and np.isfinite(x["ag"])]
        crc = [r for x in res for q, r in x["cruzac"] if q]
        pon("T48-Q4", "resistencia: PASA - AZAR", z, 1,
            f"aguanta - AZAR: IC [{-z['hi']:+.3f}, {-z['lo']:+.3f}]; refutada en este tramo: {'si' if -z['lo'] < 0.05 else 'no'}; minutos hasta resolverse (mediana) "
            f"{np.median([x['min'] for x in res]):.0f} y AZAR {np.median([m for x in res for m in x['minc']]):.0f}; tras un cierre por encima acaba pasando el "
            f"{100 * np.mean([1 - x['ag'] for x in cr]):.0f} % (n {len(cr)}) y AZAR el {100 * (1 - np.mean(crc)):.0f} %")
        # Q5
        H = [x for a in ACTIVOS for x in huecos(SS[a], V[a], t)]
        for dias in (1, 7):
            h = [x for x in H if x["dias"] == dias]
            b5 = np.array([x["bl"] for x in h])
            for q in (1, 5, 30, 120):
                pon("T48-Q5", f"mapa de {dias} d, faltan {q} min: parte de las 5 zonas que cambia", remuestrea(np.array([x[f'c{q}'] for x in h]), b5), 0,
                    f"cubos pisados en el hueco que parecerian frios sin serlo: {100 * np.nanmean([x[f'f{q}'] for x in h]):.1f} %")
            z = remuestrea(np.array([x["c120"] - x["viejo"] for x in h]), b5)
            z["media"], z["control"] = np.mean([x["c120"] for x in h]), np.nanmean([x["viejo"] for x in h])
            pon("T48-Q5", f"mapa de {dias} d: cambia por un hueco de 120 min - por envejecer 120 min", z, int(dias == 1))
        for fam in ("C", "T"):
            g = [x for x in filas if x["tramo"] == t and x["primario"] and x["familia"][0] == fam]
            assert len(g) == {"C": 3, "T": 5}[fam]
            for x, p in zip(g, holm([x["p"] for x in g]), strict=True):
                x["p_holm"] = p
    cab = ["familia", "tramo", "que", "primario", "n", "nc", "n_ef", "bloques", "media", "control", "efecto", "lo", "hi", "p", "p_holm", "nota"]
    escribe_tsv("T48_MAPAS.tsv", filas, cab)
    for x in filas:
        print("\t".join(f"{x.get(k, ''):.3g}" if isinstance(x.get(k), float) else str(x.get(k, "")) for k in cab if k not in ("nc", "bloques")))


if __name__ == "__main__":
    main()
