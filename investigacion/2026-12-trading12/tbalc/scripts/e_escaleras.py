"""EXPLORATORIO (preregistro/E.md, aparte): escaleras de ordenes iguales en el libro propio por minuto, 2026-12-06..12-21.

Una escalera es la unica huella que deja el lado PASIVO: varios niveles grandes con el mismo tamano, en una bolsa y un lado. Que sea
de una sola mano se supone, no se sabe. Contraste de azar: los mismos niveles con tamanos sacados de otros minutos de su bolsa.
"""

from __future__ import annotations

import csv

import numpy as np
from a_explora import LIBROS, conexion
from lib import ACTIVOS, AQUI, SEMILLA, escribe_tsv

IGUAL = 1.08  # el mayor no pasa de 1,08 veces el menor
PELDANOS = 5
PAUSA = 10  # minutos sin escalera que cierran un episodio
UN_DIA = 1440


def escalera(tam: np.ndarray) -> np.ndarray | None:
    """Indices del grupo mas numeroso de tamanos iguales (dentro de IGUAL); None con menos de PELDANOS. Empate: el de mas tamano."""
    if len(tam) < PELDANOS:
        return None
    o = np.argsort(tam, kind="stable")
    x = tam[o]
    n = np.searchsorted(x, x * IGUAL, side="right") - np.arange(len(x))
    k = len(x) - 1 - int(np.argmax(n[::-1]))
    return np.sort(o[k:k + n[k]]) if n[k] >= PELDANOS else None


def umbrales() -> dict[tuple[str, str], float]:
    with open(AQUI / "D2_VIGENTES.tsv", encoding="utf-8") as f:
        return {(x["activo"], x["tipo"]): float(x["U_orden_grande_usd"]) for x in csv.DictReader(f, delimiter="\t")}


def episodios(minuto: np.ndarray, hay: np.ndarray, toca) -> list[tuple[int, int, str]]:
    """(primera, ultima, final) sobre las fotos en orden. final: «hueco» si tras la ultima no hay foto en PAUSA minutos; si no, lo que diga toca(a, b)."""
    k = np.flatnonzero(hay)
    if not len(k):
        return []
    corte = np.flatnonzero(np.diff(minuto[k]) > PAUSA)
    out = []
    for a, b in zip(np.r_[k[0], k[corte + 1]], np.r_[k[corte], k[-1]], strict=True):
        sigue = b + 1 < len(minuto) and minuto[b + 1] - minuto[b] <= PAUSA
        out.append((int(a), int(b), toca(int(a), int(b)) if sigue else "hueco"))
    return out


def caso(con) -> list[dict]:
    """La escalera que se ve en mapas/1-libro.png: compras de 145 a 175 BTC en Binance spot, peldano a peldano, y si el precio llego antes de que se fuera."""
    r = con.execute(f"SELECT epoch(ts)::BIGINT AS t, cn, cs, paso FROM {LIBROS} WHERE symbol = 'BTC' AND venue = 'binance_spot' AND "
                    "ts BETWEEN '2026-12-20 02:00+00' AND '2026-12-20 12:00+00' ORDER BY t").fetchall()
    fotos = [(t, cn, dict(zip((cn - q * np.arange(len(x))).tolist(), x.tolist(), strict=True)), cn - q * (len(x) - 1))
             for t, cn, cs, q in r for x in [np.array(cs.strip("{}").split(","), float)]]
    pasos = sorted({p for _, _, n, _ in fotos for p, s in n.items() if 145 <= s <= 175}, reverse=True)
    hora = lambda t: str(np.datetime64(int(t), "s"))[11:16] + "Z"  # noqa: E731
    out = []
    for p in pasos:
        vista = [i for i, f in enumerate(fotos) if 145 <= f[2].get(p, 0) <= 175]
        falta = next((i for i in range(vista[-1] + 1, len(fotos)) if fotos[i][3] <= p), None)  # primera foto que llega a ese precio y ya no la tiene
        m = min(f[1] for f in fotos[:(falta if falta is not None else len(fotos) - 1) + 1])
        out.append({"peldano": p, "btc": fotos[vista[0]][2][p], "usd": p * fotos[vista[0]][2][p], "primera_vista": hora(fotos[vista[0]][0]), "ultima_vista": hora(fotos[vista[-1]][0]),
                    "primera_falta": hora(fotos[falta][0]) if falta is not None else "", "mejor_compra_minima_hasta_entonces": m,
                    "final": "sin saber" if falta is None else "retirada sin que el precio llegara" if m > p else "el precio llego"})
    return out


def main() -> None:
    U, con, rng = umbrales(), conexion(), np.random.default_rng(SEMILLA)
    acum: dict[tuple[str, str], dict] = {}
    detalle = []
    for a in ACTIVOS:
        filas = con.execute(f"SELECT venue, epoch(ts)::BIGINT // 60 AS m, paso, cn, cs, vn, vs FROM {LIBROS} WHERE symbol = '{a}' ORDER BY venue, m").fetchall()
        for venue in sorted({x[0] for x in filas}):
            tipo = "spot" if "spot" in venue else "perpetuo"
            r = acum.setdefault((a, tipo), {"fotos": 0, "con": 0, "azar": 0, "ep": [], "bolsas": set(), "dias": set()})
            fs = [x for x in filas if x[0] == venue]
            mins = np.array([x[1] for x in fs])
            r["bolsas"].add(venue)
            r["dias"] |= set((mins // UN_DIA).tolist())
            for lado, (n0, col) in ((1, (3, 4)), (-1, (5, 6))):
                grandes, info = [], []
                for x in fs:
                    s = np.array(x[col].strip("{}").split(","), float) if len(x[col]) > 2 else np.zeros(0)
                    p = x[n0] - lado * np.arange(len(s)) * x[2]
                    k = s * p >= U[a, tipo]
                    grandes.append(s[k])
                    info.append((p[k], x[n0], p[-1] if len(p) else np.nan))
                hay = np.zeros(len(fs), bool)
                quien: dict[int, tuple] = {}
                bolsa_t = np.concatenate(grandes) if grandes else np.zeros(0)
                for i, s in enumerate(grandes):
                    if len(s) < PELDANOS:
                        continue
                    g = escalera(s)
                    r["azar"] += escalera(rng.choice(bolsa_t, len(s))) is not None
                    if g is not None:
                        hay[i] = True
                        p = info[i][0][g]
                        quien[i] = (float(p.max() if lado > 0 else p.min()), len(g), float((s[g] * p).sum()), float(np.median(s[g])), float(p.min()), float(p.max()))
                r["fotos"] += len(fs)
                r["con"] += int(hay.sum())
                mejor = np.array([y[1] for y in info])

                def toca(i: int, f: int) -> str:
                    primero = quien[i][0]  # noqa: B023
                    x = mejor[i:f + 2]  # noqa: B023
                    if x.min() <= primero if lado > 0 else x.max() >= primero:  # noqa: B023
                        return "llego"
                    hondo, fondo = quien[f][4 if lado > 0 else 5], info[f + 1][2]  # noqa: B023
                    # el libro guarda 80 niveles: si el precio se aleja, el peldano mas hondo sale de lo guardado y no se sabe si sigue
                    return "retirada" if (fondo <= hondo if lado > 0 else fondo >= hondo) else "sin alcance"  # noqa: B023

                for i, f, fin in episodios(mins, hay, toca):
                    q = quien[i]
                    r["ep"].append((int(mins[f] - mins[i]) + 1, q[2], fin, q[1]))
                    detalle.append({"activo": a, "bolsa": venue, "lado": "compra" if lado > 0 else "venta", "desde": str(np.datetime64(int(mins[i]) * 60, "s")) + "Z",
                                    "minutos": r["ep"][-1][0], "peldanos": q[1], "usd": q[2], "monedas_por_peldano": q[3], "precio_bajo": q[4], "precio_alto": q[5], "final": fin})
    out = []
    for (a, tipo), r in acum.items():
        e = r["ep"]
        d = len(r["dias"])
        fin = [x[2] for x in e]
        largos = [x for x in e if x[0] >= 30]
        out.append({"activo": a, "tipo": tipo, "bolsas": len(r["bolsas"]), "dias": d, "fotos_por_lado": r["fotos"], "pct_con_escalera": 100 * r["con"] / r["fotos"],
                    "pct_azar": 100 * r["azar"] / r["fotos"], "episodios": len(e), "episodios_30min": len(largos), "minutos_p50": float(np.median([x[0] for x in e])) if e else np.nan,
                    "usd_p50": float(np.median([x[1] for x in e])) if e else np.nan, "llego": fin.count("llego"), "retirada": fin.count("retirada"), "sin_alcance": fin.count("sin alcance"), "hueco": fin.count("hueco"),
                    "llego_30min": sum(x[2] == "llego" for x in largos), "retirada_30min": sum(x[2] == "retirada" for x in largos), "clase": "SIN CALIBRAR"})
    escribe_tsv("E_ESCALERAS.tsv", out)
    detalle.sort(key=lambda x: -x["usd"] * x["minutos"])
    escribe_tsv("E_ESCALERAS_MAYORES.tsv", detalle[:20])
    c = caso(con)
    escribe_tsv("E_ESCALERA_CASO.tsv", c)
    for x in out + detalle[:5] + c:
        print({k: (round(v, 2) if isinstance(v, float) else v) for k, v in x.items()})


if __name__ == "__main__":
    main()
