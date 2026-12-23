"""T53-B · 1.000 casos al azar contados aparte: moneda, hora y X -> cuántos recorridos del ajuste llegan a X con la σ de esa hora.

No importa nada de app/ ni de scripts/: lee las velas crudas y hace otra vez la σ paso a paso, el perfil horario y la cuenta, un caso
cada vez y a fuerza bruta sobre todos los recorridos. tests/test_colas.py exige que /api/colas dé lo mismo en los 1.000.

  python investigacion/2026-12-colas/cuenta_aparte.py [cinta]     escribe CUENTA_APARTE.tsv"""

import math
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import numpy as np

CINTA = Path(sys.argv[1] if len(sys.argv) > 1 else "/datos/derivados/v2")
CERO = datetime(2020, 1, 1, tzinfo=UTC)
DIAS = (datetime(2026, 11, 13, tzinfo=UTC) - CERO).days
AJUSTE_FIN = (datetime(2024, 1, 1, tzinfo=UTC) - CERO).days
EQUIS = (0.5, 1.0, 2.0, 3.0, 5.0, 10.0)
random.seed(53)


def lee(moneda):
    """Apertura, máximo, mínimo y cierre por minuto: la vela de la cinta si está completa; si no, los cuatro de la publicada."""
    x = np.full((DIAS * 1440, 4), np.nan)
    precios = "epoch(ts)::bigint as s, apertura, maximo, minimo, cierre"
    for consulta in (f"select {precios} from '{CINTA}/precio_vela/datos.parquet' where bolsa='binance' and mercado='perpetuo' and simbolo='{moneda}'",
                     f"select {precios} from '{CINTA}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={moneda}/*/*.parquet' where cobertura=1 "
                     "and conocido_ts = ts + interval '1 minute' and cierre is not null"):
        t = duckdb.sql(consulta).fetchall()
        for s, *cuatro in t:
            k = (s - int(CERO.timestamp())) // 60
            if 0 <= k < len(x) and None not in cuatro:
                x[k] = cuatro
    return x


def finde(dia):
    return (CERO + timedelta(days=dia)).weekday() > 4


def prepara(x):
    """Por día: el cuadrado de cada retorno de 5 min (NaN si falta un cierre) y la σ con pesos de cada mes."""
    c5 = x[4::5, 3]
    r2 = np.append(np.nan, np.log(c5[1:] / c5[:-1]) ** 2).reshape(DIAS, 288)
    hay = (~np.isnan(r2)).sum(1)
    con = [math.log(np.nansum(r2[d]) * 288 / hay[d]) if hay[d] >= 276 else None for d in range(DIAS)]
    entero = [con[d] if hay[d] == 288 else None for d in range(DIAS)]
    filas = {}
    for d in range(30, DIAS):
        atras = entero[d - 30:d]
        if entero[d] is not None and None not in atras:
            filas[d] = ([1.0, atras[-1], sum(atras[-7:]) / 7, sum(atras) / 30], entero[d])
    sigma, pesos, de_mes = {}, None, None
    for d in range(30, DIAS):
        atras = con[d - 30:d]
        if atras[-1] is None or sum(v is not None for v in atras) < 27:
            continue
        mes = (CERO + timedelta(days=d)).strftime("%Y%m")
        if mes != de_mes:
            usa = [filas[k] for k in filas if k < d]
            if len(usa) < 365:
                continue
            A, b = np.array([f[0] for f in usa]), np.array([f[1] for f in usa])
            pesos, de_mes = np.linalg.solve(A.T @ A, A.T @ b), mes
        s7, s30 = [v for v in atras[-7:] if v is not None], [v for v in atras if v is not None]
        sigma[d] = math.sqrt(math.exp(pesos[0] + pesos[1] * atras[-1] + pesos[2] * sum(s7) / len(s7) + pesos[3] * sum(s30) / len(s30)))
    return r2, sigma


class Horas:
    """El perfil horario de los 90 días anteriores a uno."""

    def __init__(self, r2):
        self.h = r2.reshape(DIAS, 24, 12).sum(2)
        self.fin = np.array([finde(d) for d in range(DIAS)])
        self.hecho = {}

    def de(self, dia):
        if dia not in self.hecho:
            w, f = self.h[dia - 90:dia], self.fin[dia - 90:dia]
            self.hecho[dia] = None
            celdas = [[w[f == k, h][~np.isnan(w[f == k, h])] for h in range(24)] for k in (False, True)]
            if min(len(c) for c in celdas[0]) >= 45 and min(len(c) for c in celdas[1]) >= 18:
                media = np.nanmean(w)
                self.hecho[dia] = [[c.mean() / media for c in fila] for fila in celdas]
        return self.hecho[dia]

    def factor(self, minuto, plazo):
        if plazo == 1440:
            return 1.0
        dia, hora = divmod(minuto // 60, 24)
        p = self.de(dia)
        if p is None:
            return None
        v = [p[bool(self.fin[dia + (hora + k) // 24])][(hora + k) % 24] for k in range(plazo // 60)]
        return sum(v) / len(v)


def main():
    salida = [("moneda", "entrada", "minutos", "x_pct", "sigma_d", "factor", "n", "llegan")]
    for moneda in ("BTC", "ETH", "SOL"):
        x = lee(moneda)
        r2, sigma = prepara(x)
        horas = Horas(r2)

        def sigma_de(e, plazo, sigma=sigma, horas=horas):
            f = horas.factor(e, plazo) if e // 1440 in sigma else None
            return None if f is None else sigma[e // 1440] * math.sqrt(plazo / 1440 * f)

        pasados = {}
        for plazo in (60, 240, 1440):
            v = []
            for e in range(0, AJUSTE_FIN * 1440 - plazo + 1, plazo):
                s, w = sigma_de(e, plazo), x[e:e + plazo]
                if s is not None and not np.isnan(w).any():
                    v.append(max(w[:, 1].max() / w[0, 0] - 1, 1 - w[:, 2].min() / w[0, 0]) / s)
            pasados[plazo] = np.array(v)
        faltan = 334 if moneda == "BTC" else 333
        while faltan:
            plazo = random.choice((60, 240, 1440))
            e = random.randrange(AJUSTE_FIN * 24, DIAS * 24) * 60
            e -= e % 1440 if plazo == 1440 else 0
            s = sigma_de(e, plazo)
            if s is None:
                continue
            equis = random.choice(EQUIS)
            llegan = sum(1 for r in pasados[plazo] if r >= equis / 100 / s)
            salida.append((moneda, (CERO + timedelta(minutes=e)).strftime("%Y-%m-%dT%H:%MZ"), plazo, equis, repr(float(sigma[e // 1440])),
                           repr(float(horas.factor(e, plazo))), len(pasados[plazo]), llegan))
            faltan -= 1
        print(moneda, {k: len(v) for k, v in pasados.items()}, flush=True)
    (Path(__file__).parent / "CUENTA_APARTE.tsv").write_text("".join("\t".join(map(str, f)) + "\n" for f in salida))


if __name__ == "__main__":
    main()
