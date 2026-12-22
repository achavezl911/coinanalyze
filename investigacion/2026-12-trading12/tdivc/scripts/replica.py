"""Replica independiente: una cifra principal de cada familia, recalculada desde los ficheros crudos.

Escrita a partir de los preregistros. No importa nada de base.py, lib.py, familias.py, perfil.py ni mide*.py, y usa otras herramientas: velas con
`resample`, pivotes y estados en bucle, y un desenlace por aviso. Escribe tablas/replica.tsv: publicada, replica y si caen dentro de la tolerancia
escrita antes (los conteos, identicos; las medias, a menos de 0,001 sigmas o 0,1 pb; las fracciones, a menos de 0,0001).
"""
from __future__ import annotations

import glob
import io
import math
import sys
import zipfile
from multiprocessing import Pool
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

TABLAS = Path(__file__).resolve().parents[1] / "tablas"
CERO, FIN = pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2025-07-01", tz="UTC")
CORTE = {"ajuste": (CERO, pd.Timestamp("2024-01-01", tz="UTC")), "seleccion": (pd.Timestamp("2024-01-01", tz="UTC"), FIN)}
MINUTO = pd.Timedelta(minutes=1)
COSTE = 12.5


# ------------------------------------------------------------------ crudos
def velas_crudas(s: str) -> pd.DataFrame:
    trozos = []
    for f in sorted(glob.glob(f"/datos/externo/binance-vision/klines/{s}USDT-1m-*.zip")):
        if "-2025-1" in f or "-2026-" in f or f"{s}USDT-1m-2025-0" in f and int(f.split("-1m-2025-")[1][:2]) > 6:
            continue
        with zipfile.ZipFile(f) as z:
            t = z.read(z.namelist()[0]).decode()
        filas = t if not t[0].isalpha() else t.split("\n", 1)[1]
        trozos.append(pd.read_csv(io.StringIO(filas), header=None, usecols=[0, 1, 2, 3, 4, 5, 9], names=["t", "o", "h", "l", "c", "v", "x6", "x7", "x8", "tb", "x10", "x11"]))
    d = pd.concat(trozos)
    d["t"] = d["t"].where(d["t"] < 10**14, d["t"] // 1000)
    d = d.drop_duplicates("t").set_index(pd.to_datetime(d["t"].drop_duplicates(), unit="ms", utc=True)).sort_index()
    d["cvd"] = d["tb"] - (d["v"] - d["tb"])
    return d[["o", "h", "l", "c", "v", "cvd"]].reindex(pd.date_range(CERO, FIN, freq="1min", inclusive="left"))


def derivados(s: str) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Delta de contado, OI en monedas (ambos por minuto; un OI publicado a 0 es un hueco) y pagos de funding (por su hora)."""
    con = duckdb.connect()
    con.execute("SET memory_limit='2GB'; SET threads=2; SET TimeZone='UTC'")
    raiz = "/datos/derivados/v2/velas_1m/bolsa=binance/mercado={}/simbolo=" + s + "/*/*.parquet"
    q = "select epoch_ms(ts) t, {} x from read_parquet('{}') where cobertura = 1 and ts < timestamptz '2025-07-01' order by 1"
    out = []
    for m, x in (("spot", "compra_base - venta_base"), ("perpetuo", "case when oi_base > 0 then oi_base end")):
        d = con.execute(q.format(x, raiz.format(m))).df()
        out.append(pd.Series(d["x"].to_numpy(float), index=pd.to_datetime(d["t"], unit="ms", utc=True)))
    f = con.execute(f"select distinct epoch_ms(funding_ts) t, funding_tasa x from read_parquet('{raiz.format('perpetuo')}') where funding_tasa is not null order by 1").df()
    hora = pd.to_datetime(f["t"], unit="ms", utc=True).dt.round("1min")
    return out[0], out[1], pd.Series(f["x"].to_numpy(float), index=hora)


# ------------------------------------------------------------------ sigma de M1
def sigma(c: pd.Series) -> dict:
    """HAR en ln(RV) con ayer, 7 y 30 dias; se reajusta el primer dia de cada mes con prevision posible; 365 filas como minimo."""
    c5 = c[c.index.minute % 5 == 4]
    r2 = (np.log(c5) - np.log(c5.shift(1))) ** 2
    g = r2.groupby(r2.index.floor("D"))
    ln = np.log(g.sum().where(g.count() == 288))
    x = pd.DataFrame({"a": ln.shift(1), "b": ln.shift(1).rolling(7).mean(), "c": ln.shift(1).rolling(30).mean()})
    out, mes, w = {}, None, None
    for dia in x.index:
        f = x.loc[dia]
        if f.isna().any():
            continue
        if mes != (dia.year, dia.month):
            ant = x.loc[: dia - pd.Timedelta(days=1)].assign(y=ln).dropna()
            if len(ant) < 365:
                continue
            a = np.column_stack([np.ones(len(ant)), ant[["a", "b", "c"]].to_numpy()])
            w = np.linalg.solve(a.T @ a, a.T @ ant["y"].to_numpy())
            mes = (dia.year, dia.month)
        out[dia] = math.sqrt(math.exp(w[0] + w[1] * f["a"] + w[2] * f["b"] + w[3] * f["c"]))
    return out


# ------------------------------------------------------------------ velas, pivotes y desenlaces
def agrupa(b: pd.DataFrame, minutos: int) -> pd.DataFrame:
    g = b.resample(f"{minutos}min", origin=CERO)
    d = g.agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum", "cvd": "sum", "spot": "sum"})
    vale = g["c"].count() >= 0.9 * minutos
    d.loc[~vale] = np.nan
    d.loc[g["spot"].count() < 0.9 * minutos, "spot"] = np.nan
    return d


def picos(x: np.ndarray) -> list[int]:
    """Mas alto que las tres velas de antes y no mas bajo que las tres de despues; con un hueco cerca no cuenta."""
    y = x.tolist()
    out = []
    for i in range(3, len(y) - 3):
        w = y[i - 3: i + 4]
        if any(q != q for q in w):
            continue
        if y[i] > max(w[:3]) and y[i] >= max(w[4:]):
            out.append(i)
    return out


def parejas(d: pd.DataFrame, malas: np.ndarray):
    """(lado, p1, p2) de cada par de picos seguidos, a 60 velas como mucho y sin hueco; lado -1 en maximos y +1 en minimos."""
    for lado, x in ((-1, d["h"].to_numpy()), (1, -d["l"].to_numpy())):
        p = picos(x)
        for a, z in zip(p[:-1], p[1:], strict=True):
            if z - a <= 60 and not malas[a: z + 4].any():
                yield lado, a, z, x[z] > x[a]


class Mercado:
    """Lo que hace falta para poner precio a una entrada."""

    def __init__(self, b: pd.DataFrame, sig: dict, pagos: pd.Series):
        self.o, self.h, self.l, self.c = (b[k].to_numpy() for k in "ohlc")
        self.sig, self.pagos = sig, pagos
        self.tp = ((pagos.index - CERO) / MINUTO).to_numpy()
        self.vp = pagos.to_numpy()

    def sale(self, i: int, plazo: int) -> tuple | None:
        """Retorno y recorrido de entrar a la apertura del minuto i; None si no se puede medir."""
        s = self.sig.get((CERO + i * MINUTO).floor("D"))
        if s is None or i + plazo > len(self.o) or not np.isfinite(self.o[i]):
            return None
        c = self.c[i: i + plazo]
        if np.isnan(c).sum() > 0.05 * plazo:
            return None
        return s * math.sqrt(plazo / 1440), c[np.isfinite(c)][-1] / self.o[i] - 1

    def neto(self, i: int, plazo: int, lado: int, s: float, ret: float) -> float:
        """Neto en pb de objetivo y stop a s. Las dos en el mismo minuto = stop; si abre mas alla del stop, sale a la apertura."""
        p = self.o[i]
        favor = (self.h if lado > 0 else self.l)[i: i + plazo] / p - 1
        contra = (self.l if lado > 0 else self.h)[i: i + plazo] / p - 1
        gana, pierde = np.flatnonzero(lado * favor >= s), np.flatnonzero(-lado * contra >= s)
        g, q = gana[0] if len(gana) else plazo, pierde[0] if len(pierde) else plazo
        if g < q:
            k, x = g, s
        elif q < plazo:
            k, x = q, min(-s, lado * (self.o[i + q] / p - 1)) if np.isfinite(self.o[i + q]) else -s
        else:
            k, x = plazo - 1, lado * ret
        paga = self.vp[(self.tp > i) & (self.tp <= i + k + 1)].sum()
        return 1e4 * (x - lado * paga) - COSTE


def tramo(i: int, plazo: int) -> str | None:
    a, z = CERO + i * MINUTO, CERO + (i + plazo) * MINUTO
    return next((k for k, (x, y) in CORTE.items() if a >= x and z <= y), None)


def casilla(s: str, i: int, lado: int) -> tuple:
    t = CERO + i * MINUTO
    return s, t.year, t.quarter, t.hour, t.day_of_week >= 5, lado


def estado_e(d: pd.DataFrame) -> list:
    """Estructura: los dos ultimos picos y los dos ultimos suelos que ya se conocian al cierre de cada vela."""
    h, lo, c = d["h"].to_numpy(), d["l"].to_numpy(), d["c"].to_numpy()
    altos, bajos = {p + 3: h[p] for p in picos(h)}, {p + 3: lo[p] for p in picos(-lo)}
    a, b, out = [], [], []
    for j in range(len(c)):
        if j in altos:
            a = [*a[-1:], altos[j]]
        if j in bajos:
            b = [*b[-1:], bajos[j]]
        if len(a) < 2 or len(b) < 2 or c[j] != c[j]:
            out.append(None)
        elif a[1] > a[0] and b[1] > b[0] and c[j] >= b[1]:
            out.append(1)
        elif a[1] < a[0] and b[1] < b[0] and c[j] <= a[1]:
            out.append(-1)
        else:
            out.append(0)
    return out


def estado_d(d: pd.DataFrame) -> list:
    x = np.log(d["c"])
    z = (x - x.shift(20)) / (x.diff().rolling(50).std() * math.sqrt(20))
    return [None if q != q else 1 if q > 1 else -1 if q < -1 else 0 for q in z]


# ------------------------------------------------------------------ una moneda
def moneda(s: str) -> dict:
    b = velas_crudas(s)
    spot, oi, pagos = derivados(s)
    b["spot"], b["oi"] = spot.reindex(b.index), oi.reindex(b.index)
    mk = Mercado(b, sigma(b["c"]), pagos)
    d = agrupa(b, 60)
    out = {"casos": [], "persiste": [], "giros": [], "subidas": [], "base": {}, "junta": []}
    hay = np.isfinite(d["c"].to_numpy())
    # tasa base de 1h: entrar a los dos lados en todas las horas
    for j in range(len(d)):
        i = (j + 1) * 60
        t = tramo(i, 600)
        r = mk.sale(i, 600) if t else None
        if r:
            for lado in (1, -1):
                q = out["base"].setdefault((t, *casilla(s, i, lado)), [0.0, 0])
                q[0] += lado * r[1] / r[0]
                q[1] += 1
    # divergencias de 1h: el mismo par de picos juzgado por cada indicador
    oi_h = np.array([next((x for x in b["oi"].to_numpy()[(j + 1) * 60 - 10: (j + 1) * 60][::-1] if x == x), np.nan) for j in range(len(d))])
    v3 = d["v"].rolling(3, center=True).mean().to_numpy()
    cv, sp = d["cvd"].fillna(0).cumsum().to_numpy(), d["spot"].fillna(0).cumsum().to_numpy()
    con_spot = np.isfinite(d["spot"].to_numpy())
    for fam, malas in (("vol3", ~hay), ("perp", ~hay), ("oi", ~(hay & np.isfinite(oi_h))), ("solo_perp", ~(hay & con_spot))):
        for lado, a, z, mas in parejas(d, malas):
            if not mas:
                continue
            i = (z + 4) * 60
            if fam == "vol3":
                no = v3[z] < v3[a]
            elif fam == "oi":
                no = oi_h[z] < oi_h[a]
            else:
                no = cv[z] < cv[a] if lado < 0 else cv[z] > cv[a]
                if fam == "solo_perp":
                    no &= not (sp[z] < sp[a] if lado < 0 else sp[z] > sp[a])
            if fam == "perp" and no:
                out["junta"].append((z + 3, lado))
            t = tramo(i, 600)
            r = mk.sale(i, 600) if no and t else None
            if r:
                out["casos"].append((fam, t, casilla(s, i, lado), lado * r[1] / r[0], mk.neto(i, 600, lado, *r)))
    # tendencia: persistencia de la etiqueta y numero de giros
    for m in (15, 60):
        e = d if m == 60 else agrupa(b, m)
        for nom, est in (("E", estado_e(e)), ("D", estado_d(e))):
            for t, (x, y) in CORTE.items():
                a, z = int((x - CERO) / MINUTO), int((y - CERO) / MINUTO)
                js = [j for j in range(len(est) - 10) if (j + 1) * m > a and (j + 11) * m <= z and est[j] in (1, -1) and est[j + 10] is not None]
                out["persiste"].append((nom, m, t, sum(est[j] == est[j + 10] for j in js), len(js)))
            ult = 0
            for j, q in enumerate(est):
                if q in (1, -1):
                    if ult == -q:
                        i = (j + 1) * m
                        t = tramo(i, 10 * m)
                        if t and mk.sale(i, 10 * m):
                            out["giros"].append((nom, m, t))
                    ult = q
    # POC del dia anterior
    for k in range(1, len(b) // 1440):
        w = b.iloc[(k - 1) * 1440: k * 1440]
        g = mk.sig.get(CERO + pd.Timedelta(days=k))
        if g is None or w["c"].count() < 0.95 * 1440:
            continue
        lo, hi = w["l"].min(), w["h"].max()
        vol = [0.0] * 50
        for x, y in zip(((w["h"] + w["l"] + w["c"]) / 3).to_numpy(), w["v"].to_numpy(), strict=True):
            if x == x and y == y:
                vol[min(49, max(0, int((x - lo) / (hi - lo) * 50)))] += y
        poc = lo + (vol.index(max(vol)) + 0.5) * (hi - lo) / 50
        p0 = w["c"].iloc[-1]
        if not abs(math.log(poc / p0)) / g >= 0.1:
            continue
        dia = slice(k * 1440, (k + 1) * 1440)
        toca = np.flatnonzero(mk.h[dia] >= poc) if poc > p0 else np.flatnonzero(mk.l[dia] <= poc)
        if len(toca):
            i, lado = k * 1440 + int(toca[0]) + 1, 1 if poc < p0 else -1
            t = tramo(i, 240)
            r = mk.sale(i, 240) if t else None
            if r:
                out["casos"].append(("poc", t, None, lado * r[1] / r[0], mk.neto(i, 240, lado, *r)))
    # subidas de 4 h
    libre = 0
    cc, ll = b["c"].to_numpy(), b["l"].to_numpy()
    for i in range(240, len(b) + 1, 60):
        g = mk.sig.get((CERO + i * MINUTO).floor("D"))
        if g is None or i < libre or i < 241:
            continue
        r = math.log(cc[i - 1] / cc[i - 241])
        if r >= g * math.sqrt(1 / 6):
            libre = i + 1440
            t = tramo(i, 4320)
            x = oi_h[i // 60 - 1] - oi_h[i // 60 - 5]
            if t and x == x and x != 0:
                k = np.flatnonzero(ll[i: i + 4320] <= cc[i - 1] - 0.5 * (cc[i - 1] - cc[i - 241]))
                out["subidas"].append((t, x < 0, (k[0] + 1) / 60 if len(k) else math.inf))
    out["sigma_ini"] = min(mk.sig)
    return out


def publicada(fichero: str, col: str, **k) -> float:
    d = pd.read_csv(TABLAS / f"{fichero}.tsv", sep="\t")
    for c, v in k.items():
        d = d[d[c].astype(str) == str(v)]
    assert len(d) == 1, (fichero, col, k, len(d))
    return float(d[col].iloc[0])


def main() -> None:
    with Pool(3) as p:
        r = dict(zip(("BTC", "ETH", "SOL"), p.map(moneda, ("BTC", "ETH", "SOL")), strict=True))
    base = {k: x[0] / x[1] for q in r.values() for k, x in q["base"].items()}
    casos = pd.DataFrame([c for q in r.values() for c in q["casos"]], columns=["fam", "tramo", "casilla", "r", "neto"])
    filas = []

    def pon(que, t, pub, rep, tol):
        # las tablas publicadas llevan cinco cifras: la tolerancia suma ese redondeo
        filas.append({"cifra": que, "tramo": t, "publicada": pub, "replica": rep, "diferencia": rep - pub, "vale": abs(rep - pub) <= tol + abs(pub) * 5e-5})

    for t in CORTE:
        for fam, fich, k in (("vol3", "F1", {"variante": "vol3"}), ("perp", "F2", {"variante": "perp"}), ("oi", "F3", {"variante": "oi"})):
            x, k = casos[(casos["fam"] == fam) & (casos["tramo"] == t)], {**k, "marco": "1h", "tramo": t}
            pon(f"{fich} {fam} 1h avisos", t, publicada(fich, "n", **k), len(x), 0)
            pon(f"{fich} {fam} 1h DIR sobre la base (sigmas)", t, publicada(fich, "dir_A", **k), float(np.mean([y - base[(t, *q)] for y, q in zip(x["r"], x["casilla"], strict=True)])), 1e-3)
            pon(f"{fich} {fam} 1h neto 1:1 (pb)", t, publicada(fich, "neto1", **k), x["neto"].mean(), 0.1)
        x, k = casos[(casos["fam"] == "solo_perp") & (casos["tramo"] == t)], {"clase": "solo_perp", "marco": "1h", "tramo": t}
        pon("Q2 solo futuros 1h avisos", t, publicada("Q2", "n", **k), len(x), 0)
        pon("Q2 solo futuros 1h neto 1:1 (pb)", t, publicada("Q2", "neto1", **k), x["neto"].mean(), 0.1)
        x, k = casos[(casos["fam"] == "poc") & (casos["tramo"] == t)], {"variante": "poc", "marco": "dia", "tramo": t}
        pon("F6 POC del dia toques", t, publicada("F6", "n", **k), len(x), 0)
        pon("F6 POC del dia neto 1:1 (pb)", t, publicada("F6", "neto1", **k), x["neto"].mean(), 0.1)
        for nom in ("E", "D"):
            for m, marco in ((15, "15m"), (60, "1h")):
                y = [x for q in r.values() for x in q["persiste"] if x[:3] == (nom, m, t)]
                k = {"variante": nom, "marco": marco, "tramo": t}
                pon(f"F7 {nom} {marco} misma etiqueta 10 velas despues", t, publicada("F7", "persiste", **k), sum(x[3] for x in y) / sum(x[4] for x in y), 1e-4)
                pon(f"F7 {nom} {marco} giros", t, publicada("F7", "avisos", **k), sum(x == (nom, m, t) for q in r.values() for x in q["giros"]), 0)
        for baja, grupo in ((True, "OI baja"), (False, "OI sube")):
            y = [x[2] for q in r.values() for x in q["subidas"] if x[:2] == (t, baja)]
            k = {"moneda": "todas", "grupo": grupo, "tramo": t}
            pon(f"Q5 subidas con {grupo}", t, publicada("Q5", "n", **k), len(y), 0)
            pon(f"Q5 mediana en horas, {grupo}", t, publicada("Q5", "horas_mediana", **k), float(np.median(y)), 1e-3)
    d = pd.DataFrame(filas)
    d.to_csv(TABLAS / "replica.tsv", sep="\t", index=False, float_format="%.6g")
    print(d.round(5).to_string())
    print("dentro de la tolerancia:", int(d["vale"].sum()), "de", len(d))


if __name__ == "__main__":
    sys.exit(main())
