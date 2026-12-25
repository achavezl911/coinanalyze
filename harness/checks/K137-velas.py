"""K137: lo que mide y por que, en K137-las-velas-cuadran.sh. Solo la biblioteca de Python: corre en 143."""
from __future__ import annotations

import csv
import io
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ARNES = os.environ.get("K137_HARNESS", "/srv/coinanalyze/harness")
VISION = os.environ.get("K137_VISION", "https://data.binance.vision/data/futures/um/daily/klines/")
PAUSA_S = float(os.environ.get("K137_PAUSA", "2"))
PARES = {"BTCUSDT_PERP.A": "BTCUSDT", "ETHUSDT_PERP.A": "ETHUSDT", "SOLUSDT_PERP.A": "SOLUSDT"}
APERTURA, VOLUMEN = 0.0005, 0.01
CAPTURAS = 0.001                               # lo que pueden apartarse las dos capturas y seguir diciendo lo mismo
DIAS_OIDO = 7                                  # futures_trades_agg guarda 168 h
MUESTRA_OIDO = 12                              # las cortas que se dicen, empezando por la ultima
MUESTRA = 3                                    # cuantas se dicen por pareja: prodsql corta a los 8000 bytes

# Una vela gruesa se mira cuando lleva dos horas cerrada: la de 4hour y la daily las completa la pasada horaria.
SUMAS_SQL = """
WITH pares(fina, gruesa, paso, n, desde) AS (VALUES
  ('1min', '5min', interval '5 minutes', 5, now() - interval '8 days'),
  ('5min', '4hour', interval '4 hours', 48, '-infinity'::timestamptz),
  ('5min', 'daily', interval '1 day', 288, '-infinity'::timestamptz),
  ('4hour', 'daily', interval '1 day', 6, '-infinity'::timestamptz)
), juntas AS (
  SELECT p.fina, p.gruesa, p.n, g.symbol, g.ts, f.n AS hay,
         array_remove(ARRAY[
           CASE WHEN abs(f.volume - g.volume) > {volumen} * g.volume THEN 'volume=' || g.volume || ' y suman ' || f.volume END,
           CASE WHEN abs(f.buy_volume - g.buy_volume) > {volumen} * g.volume THEN 'buy_volume=' || g.buy_volume || ' y suman ' || f.buy_volume END,
           CASE WHEN abs(f.open - g.open) > {apertura} * g.open THEN 'open=' || g.open || ' y es ' || f.open END,
           CASE WHEN abs(f.close - g.close) > {apertura} * g.close THEN 'close=' || g.close || ' y es ' || f.close END,
           CASE WHEN f.high <> g.high THEN 'high=' || g.high || ' y es ' || f.high END,
           CASE WHEN f.low <> g.low THEN 'low=' || g.low || ' y es ' || f.low END], NULL) AS mal
    FROM pares p CROSS JOIN LATERAL (
           SELECT o.symbol, date_bin(p.paso, o.ts, 'epoch') AS ts, count(*) AS n, sum(o.volume) AS volume, sum(o.buy_volume) AS buy_volume,
                  max(o.high) AS high, min(o.low) AS low,
                  (array_agg(o.open ORDER BY o.ts))[1] AS open, (array_agg(o.close ORDER BY o.ts DESC))[1] AS close
             FROM ohlcv o WHERE o.interval = p.fina AND o.ts >= p.desde AND o.ts = date_bin(p.paso / p.n, o.ts, 'epoch') GROUP BY 1, 2) f
    JOIN ohlcv g ON g.symbol = f.symbol AND g.interval = p.gruesa AND g.ts = f.ts AND g.ts + p.paso <= now() - interval '2 hours'
), dichas AS (
  SELECT *, row_number() OVER (PARTITION BY fina, gruesa ORDER BY ts, symbol) AS orden FROM juntas WHERE hay = n AND cardinality(mal) > 0
)
SELECT 'CUENTA|' || p.fina || '|' || p.gruesa || '|' || count(*) FILTER (WHERE j.hay = j.n) || '|' || count(*) FILTER (WHERE j.hay <> j.n)
       || '|' || count(*) FILTER (WHERE j.hay = j.n AND cardinality(j.mal) > 0)
       || '|' || coalesce(to_char(min(j.ts) FILTER (WHERE j.hay = j.n AND cardinality(j.mal) > 0) AT TIME ZONE 'UTC', 'YYYY-MM-DD'), '-')
       || '|' || coalesce(to_char(max(j.ts) FILTER (WHERE j.hay = j.n AND cardinality(j.mal) > 0) AT TIME ZONE 'UTC', 'YYYY-MM-DD'), '-')
  FROM pares p LEFT JOIN juntas j USING (fina, gruesa) GROUP BY p.fina, p.gruesa
UNION ALL
SELECT 'MAL|' || fina || '|' || gruesa || '|' || symbol || '|' || to_char(ts AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"') || '|' || array_to_string(mal, '; ')
  FROM dichas WHERE orden <= {muestra}
"""
GUARDADAS_SQL = """
SELECT 'VELA|' || symbol || '|' || interval || '|' || extract(epoch FROM ts)::bigint || '|' || open || '|' || high || '|' || low || '|' || close
       || '|' || volume || '|' || buy_volume
  FROM ohlcv WHERE symbol IN ({symbols}) AND interval IN ('4hour', 'daily') AND ts >= to_timestamp({ini}) AND ts < to_timestamp({fin})
"""
# orderflow_minuto es la suma de las celdas de orderflow, en monedas y en USD; futures_trades_agg, lo que oyo scalp por su cuenta, solo en USD.
# Las dos con sus 60 s. Mas alla de 7 dias la segunda ya no esta.
OIDO_SQL = """
WITH oido AS (
  SELECT o.symbol, o.ts, o.volume, m.compra_base + m.venta_base AS base, m.compra_usd + m.venta_usd AS usd,
         abs(f.buy_vol_usd + f.sell_vol_usd - (m.compra_usd + m.venta_usd)) <= {capturas} * (m.compra_usd + m.venta_usd) AS iguales
    FROM ohlcv o
    JOIN futures_trades_agg f ON f.symbol = o.symbol AND f.exchange = 'binance' AND f.interval = '1min' AND f.ts = o.ts AND f.covered_seconds = 60
    JOIN orderflow_cobertura c ON c.symbol = left(o.symbol, 3) AND c.venue = 'binance_usdm' AND c.ts = o.ts AND c.segundos = 60 AND c.definitivo
    JOIN orderflow_minuto m ON m.symbol = c.symbol AND m.venue = c.venue AND m.ts = c.ts
   WHERE o.interval = '1min' AND o.symbol IN ({symbols})
     AND o.ts >= now() - interval '{dias} days' AND o.ts < now() - interval '2 hours'
     AND f.ts >= now() - interval '{dias} days' AND c.ts >= now() - interval '{dias} days' AND m.ts >= now() - interval '{dias} days'
), cortas AS (
  SELECT *, row_number() OVER (ORDER BY ts DESC, symbol) AS orden FROM oido WHERE iguales AND base - volume > {volumen} * base
)
SELECT 'OIDO|' || s.symbol || '|' || count(o.ts) FILTER (WHERE o.iguales) || '|' || count(o.ts) FILTER (WHERE NOT o.iguales)
  FROM unnest(ARRAY[{symbols}]) AS s(symbol) LEFT JOIN oido o USING (symbol) GROUP BY s.symbol
UNION ALL
SELECT 'CORTAS|' || count(*) || '|' || count(DISTINCT ts) || '|' || coalesce(round(sum(usd * (1 - volume / base)::numeric)), 0) FROM cortas
UNION ALL
SELECT 'CORTA|' || symbol || '|' || to_char(ts AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"') || '|' || volume || '|' || base
       || '|' || round((100 * (1 - volume / base))::numeric, 1) FROM cortas WHERE orden <= {muestra}
"""


class NoMedido(Exception):
    pass


def base(sql: str, marca: str) -> list[list[str]]:
    p = subprocess.run([f"{ARNES}/bin/prodsql", sql], capture_output=True, text=True, timeout=180)
    if p.returncode:
        raise NoMedido(f"prodsql no contesto (rc={p.returncode}) {p.stderr.strip()[:200]}")
    return [x.split("|") for x in p.stdout.splitlines() if re.match(marca, x)]


def sumas() -> tuple[list[str], str]:
    """(lo que no suma, lo que se midio)."""
    filas = base(SUMAS_SQL.format(muestra=MUESTRA, volumen=VOLUMEN, apertura=APERTURA), "(CUENTA|MAL)[|]")
    cuentas = [f for f in filas if f[0] == "CUENTA"]
    if len(cuentas) != 4 or any(len(f) != 8 for f in cuentas):
        raise NoMedido("la consulta de las sumas no trajo sus cuatro cuentas")
    if vacias := [f"{f[1]} con {f[2]}" for f in cuentas if f[3] == "0"]:
        raise NoMedido(f"ni una pareja entera que comparar: {', '.join(vacias)}")
    mal = []
    for f in cuentas:
        if f[5] != "0":
            mal.append(f"{f[5]} velas de {f[2]} no son lo que suman sus {f[1]}, del {f[6]} al {f[7]}")
            mal += [f"  {x[3]} {x[2]} {x[4]}: {x[5]}" for x in filas if x[0] == "MAL" and x[1:3] == f[1:3]]
    return mal, ", ".join(f"{f[1]}/{f[2]} {f[3]}" + (f" ({f[4]} sin todas las finas)" if f[4] != "0" else "") for f in cuentas)


def oido() -> tuple[list[str], str]:
    """La vela de 1min contra lo que oyeron orderflow y scalp en ese minuto. Solo donde las dos dicen lo mismo: si no, no se sabe quien falla."""
    filas = base(OIDO_SQL.format(symbols=", ".join(f"'{s}'" for s in PARES), dias=DIAS_OIDO, capturas=CAPTURAS, volumen=VOLUMEN,
                                 muestra=MUESTRA_OIDO), "(OIDO|CORTAS|CORTA)[|]")
    vistos = {f[1]: (int(f[2]), int(f[3])) for f in filas if f[0] == "OIDO"}
    total = [f for f in filas if f[0] == "CORTAS"]
    if set(vistos) != set(PARES) or len(total) != 1:
        raise NoMedido("la consulta de las velas de 1min contra lo oido no vino entera")
    if ciegas := sorted(s for s, (iguales, _) in vistos.items() if not iguales):
        raise NoMedido(f"velas de 1min de {', '.join(ciegas)}: ni un minuto que las dos capturas oyeran entero e igual en {DIAS_OIDO} dias")
    _, cuantas, minutos, usd = total[0]
    mal = []
    if cuantas != "0":
        suyas = [f for f in filas if f[0] == "CORTA"]
        mal = [f"{cuantas} velas de 1min cortas en {minutos} minutos: las dos capturas oyeron lo mismo y mas que la vela ({int(usd):,} USD en total)"]
        mal += [f"  {f[1]} 1min {f[2]}: volume={float(f[3]):.10g} y oido {float(f[4]):.10g} (falta el {f[5]} %)" for f in suyas]
        if int(cuantas) > len(suyas):
            mal.append(f"  ... y {int(cuantas) - len(suyas)} mas, de antes")
    return mal, (f"{sum(x for x, _ in vistos.values())} velas de 1min de {DIAS_OIDO} dias contra lo que oyeron orderflow y scalp"
                 f" ({sum(x for _, x in vistos.values())} minutos sin juzgar: no oyeron lo mismo)")


def baja(par: str, dia: date) -> dict[int, tuple[float, ...]] | None:
    """Los minutos de un dia, o None si ese fichero no esta publicado."""
    nombre = f"{par}-1m-{dia}"
    pide = urllib.request.Request(f"{VISION}{par}/1m/{nombre}.zip", headers={"User-Agent": "python-urllib"})
    try:
        with urllib.request.urlopen(pide, timeout=60) as r:
            crudo = r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise NoMedido(f"{nombre}.zip: el servidor contesto {e.code}") from None
    except OSError as e:
        raise NoMedido(f"{nombre}.zip: no se pudo bajar ({type(e).__name__})") from None
    ini = int(datetime(dia.year, dia.month, dia.day, tzinfo=UTC).timestamp())
    try:
        with zipfile.ZipFile(io.BytesIO(crudo)) as z:
            filas = list(csv.reader(io.TextIOWrapper(z.open(f"{nombre}.csv"), encoding="ascii")))
        minutos = {int(f[0]) // 1000: tuple(map(float, (*f[1:6], f[9]))) for f in filas if f[0] != "open_time"}
        if not minutos or any(not ini <= t < ini + 86_400 or t % 60 for t in minutos) or not all(map(math.isfinite, sum(minutos.values(), ()))):
            raise ValueError("no son los minutos de ese dia")
    except (KeyError, ValueError, IndexError, EOFError, zipfile.BadZipFile) as e:
        raise NoMedido(f"{nombre}.zip: no vale ({type(e).__name__})") from None
    return minutos


def ayer() -> tuple[list[str], str]:
    pedido = os.environ.get("K137_DIA")
    dia = date.fromisoformat(pedido) if pedido else datetime.now(UTC).date() - timedelta(days=1)
    publico: dict[str, dict[int, tuple[float, ...]]] = {}
    for symbol, par in PARES.items():
        minutos = baja(par, dia)
        if minutos is None and not publico and not pedido:       # el de ayer sale entrada la manana (UTC)
            time.sleep(PAUSA_S)
            dia -= timedelta(days=1)
            minutos = baja(par, dia)
        if minutos is None:
            raise NoMedido(f"{par}-1m-{dia}.zip: sin publicar")
        publico[symbol] = minutos
        time.sleep(PAUSA_S)
    ini = int(datetime(dia.year, dia.month, dia.day, tzinfo=UTC).timestamp())
    filas = base(GUARDADAS_SQL.format(symbols=", ".join(f"'{s}'" for s in PARES), ini=ini, fin=ini + 86_400), "VELA[|]")
    nuestras = {(f[1], f[2], int(f[3])): tuple(map(float, f[4:])) for f in filas}
    mal, cortas, mayor = [], 0, 0.0
    for symbol, minutos in publico.items():
        for intervalo, paso in (("daily", 86_400), ("4hour", 14_400)):
            for t in range(ini, ini + 86_400, paso):
                suyos = [minutos[x] for x in range(t, t + paso, 60) if x in minutos]
                nuestra = nuestras.get((symbol, intervalo, t))
                quien = f"{symbol} {intervalo} {datetime.fromtimestamp(t, UTC):%Y-%m-%dT%H:%MZ}"
                if not suyos:
                    continue
                if nuestra is None:
                    mal.append(f"  {quien}: la bolsa la tiene y nosotros no")
                    continue
                suya = (suyos[0][0], max(x[1] for x in suyos), min(x[2] for x in suyos), suyos[-1][3], math.fsum(x[4] for x in suyos),
                        math.fsum(x[5] for x in suyos))
                aparta = [abs(a - b) / max(b, 1e-9) for a, b in zip(nuestra, suya, strict=True)]
                topes = (APERTURA, 0, 0, 0, VOLUMEN, VOLUMEN)
                cifras = [f"{c}={a:.10g} y la bolsa {b:.10g}" for c, a, b, x, tope in
                          zip(("open", "high", "low", "close", "volume", "buy_volume"), nuestra, suya, aparta, topes, strict=True) if x > tope]
                if cifras:
                    mal.append(f"  {quien}: {'; '.join(cifras)}")
                elif aparta[4] > 1e-5:                            # por debajo, las dos cuentas de la propia bolsa ya difieren
                    cortas, mayor = cortas + 1, max(mayor, aparta[4])
    if mal:
        mal.insert(0, f"{len(mal)} velas del {dia} no son las del fichero de la bolsa")
    return mal, f"las del {dia} contra la bolsa" + (f" ({cortas} con algo menos de volumen, {mayor:.2%} la que mas)" if cortas else "")


def main() -> int:
    mal, medido, sin = [], [], []
    for que in (sumas, oido, ayer):
        try:
            suyo, dice = que()
            mal += suyo
            medido.append(dice)
        except (NoMedido, subprocess.TimeoutExpired, OSError) as e:
            sin.append(str(e))
    if mal:
        print("ROJO: velas que no cuadran")
        print("\n".join(mal))
        print(f"  medido: {'; '.join(medido)}")
        print("  La de 1min corta de las ultimas 48 h la corrige sola la ingesta (app/vela_contraste.py), si las ordenes de la bolsa la prueban: el latido")
        print("  ingest:velas dice cuantas esperan. Lo demas se compara y se pone con coin-op repone-velas --desde A --hasta B --intervalo I (docs/OPERATIONS.md)")
    for x in sin:
        print(f"NO MEDIDO: {x}")
    if not mal and not sin:
        print(f"VERDE: {'; '.join(medido)}")
    return 1 if mal else 2 if sin else 0


if __name__ == "__main__":
    sys.exit(main() if Path(ARNES).is_dir() else print("NO MEDIDO: no hay arnes en", ARNES) or 2)
