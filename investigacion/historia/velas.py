"""Velas publicadas por cada bolsa: la fuente independiente contra la que se contrasta la cinta.

Salida: <velas>/<bolsa>_<mercado>_<simbolo>_<mes>.parquet, una fila por vela: t_us (inicio, UTC), seg (duracion),
base (volumen en moneda base), usd, n (operaciones) y compra_base (NULL si la bolsa no lo publica), cierre.
- Binance: velas de 1 min, ficheros mensuales de data.binance.vision con su .CHECKSUM; donde al mensual le
  faltan minutos se prueba el fichero diario. Los minutos que no trae ninguno NO estan en la salida (no son 0).
- OKX y Bybit: velas de 1 h de su API publica sin clave (la de 1 min, solo de los dias que se piden con --minutos).
  La vela de OKX trae el volumen ya en moneda base (volCcy), sin pasar por el valor del contrato.
Reanudable: un mes ya escrito y completo no se vuelve a pedir. Solo BTC, ETH y SOL (fuentes.SIMBOLOS).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.csv as pcsv
import pyarrow.parquet as pq

from investigacion.historia import fuentes as F

VISION = 'https://data.binance.vision/data'
RUTA_VISION = {'perpetuo': 'futures/um', 'spot': 'spot'}
OKX = 'https://www.okx.com/api/v5/market/history-candles'
BYBIT = 'https://api.bybit.com/v5/market/kline'
DIA_US = 86_400_000_000
ESQUEMA = pa.schema([('t_us', pa.int64()), ('seg', pa.int32()), ('base', pa.float64()), ('usd', pa.float64()),
                     ('n', pa.int64()), ('compra_base', pa.float64()), ('cierre', pa.float64())])


def pide(url: str, intentos: int = 6) -> bytes | None:
    """El cuerpo; None si no existe (404). Reintenta lo pasajero (429, 5xx, red)."""
    for i in range(intentos):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'curl/8'}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == intentos - 1 or (e.code != 429 and e.code < 500):
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == intentos - 1:
                raise
        time.sleep(1.5 * 2**i)
    return None


def pide_json(url: str, clave: str, intentos: int = 6) -> dict:
    """La respuesta de una API; reintenta tambien el error propio que llega con HTTP 200 (p. ej. Bybit 10016)."""
    r = {}
    for i in range(intentos):
        r = json.loads(pide(url) or b'{}')
        if str(r.get(clave)) == '0':
            return r
        time.sleep(1.5 * 2**i)
    raise ValueError(f'{url}: {r.get(clave)} {r.get("retMsg") or r.get("msg")}')


def baja_con_suma(url: str) -> bytes | None:
    """Fichero de data.binance.vision comprobado con su .CHECKSUM; None si no existe."""
    datos = pide(url)
    if datos is None:
        return None
    suma = pide(url + '.CHECKSUM')
    if suma is None or suma.split()[0].decode() != hashlib.sha256(datos).hexdigest():
        raise ValueError(f'no casa con su CHECKSUM: {url}')
    return datos


def crudo_klines(datos: bytes) -> tuple[np.ndarray, pa.Table]:
    """(inicio en us, columnas t o h l c v t1 q n cb cq x) de un zip de Binance (con o sin cabecera; ms, o us en el spot desde 2025)."""
    z = zipfile.ZipFile(io.BytesIO(datos))
    crudo = z.read(z.namelist()[0])
    cols = ['t', 'o', 'h', 'l', 'c', 'v', 't1', 'q', 'n', 'cb', 'cq', 'x']
    t = pcsv.read_csv(io.BytesIO(crudo), read_options=pcsv.ReadOptions(
        column_names=cols, skip_rows=0 if crudo[:1].isdigit() else 1))
    return F._a_us(t.column('t').to_numpy())[0], t


def lee_klines(datos: bytes) -> pa.Table:
    """Velas de 1 min de un zip de Binance."""
    t_us, t = crudo_klines(datos)
    return _tabla(t_us, 60, *(t.column(c).to_numpy() for c in ('v', 'q', 'n', 'cb', 'c')))


def _tabla(t_us, seg, base, usd, n, compra, cierre) -> pa.Table:
    k = len(t_us)
    return pa.table([pa.array(t_us, pa.int64()), pa.array(np.full(k, seg), pa.int32()),
                     pa.array(np.asarray(base, dtype=float)), pa.array(np.asarray(usd, dtype=float)),
                     pa.nulls(k, pa.int64()) if n is None else pa.array(np.asarray(n, dtype=np.int64)),
                     pa.nulls(k, pa.float64()) if compra is None else pa.array(np.asarray(compra, dtype=float)),
                     pa.array(np.asarray(cierre, dtype=float))], schema=ESQUEMA)


def _unica(tablas: list[pa.Table], a: int, b: int) -> pa.Table:
    """Junta, una fila por vela (la primera que aparece manda), solo [a, b), en orden."""
    t = pa.concat_tables(tablas) if tablas else ESQUEMA.empty_table()
    clave = t.column('t_us').to_numpy() * 1000 + t.column('seg').to_numpy() // 60
    _, i = np.unique(clave, return_index=True)
    t = t.take(pa.array(i))
    x = t.column('t_us').to_numpy()
    return t.filter(pa.array((x >= a) & (x < b)))


def filas_bybit(mercado: str, simbolo: str, a: int, b: int, seg: int):
    """Las paginas de velas de [a, b), de la mas nueva a la mas vieja: listas de [ms, apertura, maximo, minimo, cierre, base, usd]."""
    cat = 'linear' if mercado == 'perpetuo' else 'spot'
    hasta = b // 1000 - 1
    while hasta >= a // 1000:
        x = pide_json(f'{BYBIT}?category={cat}&symbol={simbolo}USDT&interval={seg // 60}&limit=1000'
                      f'&start={a // 1000}&end={hasta}', 'retCode')['result']['list']
        if not x:
            break
        yield x
        hasta = int(x[-1][0]) - 1
        time.sleep(0.12)


def binance(mercado: str, simbolo: str, a: int, b: int, locales: Path | None) -> pa.Table:
    """Mes [a, b) en us: el mensual (local si lo hay) y, para los dias que no trae enteros, el diario."""
    par = f'{simbolo}USDT'
    base = f'{VISION}/{RUTA_VISION[mercado]}'
    m0 = dt.datetime.fromtimestamp(a / 1e6, F.UTC)
    nombre = f'{par}-1m-{m0:%Y-%m}.zip'
    local = locales / nombre if locales is not None and mercado == 'perpetuo' else None
    datos = local.read_bytes() if local is not None and local.exists() else baja_con_suma(
        f'{base}/monthly/klines/{par}/1m/{nombre}')
    trozos = [lee_klines(datos)] if datos else []
    dias = np.concatenate([t.column('t_us').to_numpy() // DIA_US for t in trozos]) if trozos else np.array([], np.int64)
    for d in range(a // DIA_US, b // DIA_US):
        if int((dias == d).sum()) < 1440:
            dia = dt.datetime.fromtimestamp(d * 86400, F.UTC)
            x = baja_con_suma(f'{base}/daily/klines/{par}/1m/{par}-1m-{dia:%Y-%m-%d}.zip')
            if x:
                trozos.append(lee_klines(x))
    return _unica(trozos, a, b)


def okx(mercado: str, simbolo: str, a: int, b: int, seg: int) -> pa.Table:
    inst = f'{simbolo}-USDT' + ('-SWAP' if mercado == 'perpetuo' else '')
    trozos, hasta = [], b // 1000
    while hasta > a // 1000:
        x = pide_json(f'{OKX}?instId={inst}&bar={"1H" if seg == 3600 else "1m"}&limit=300&after={hasta}', 'code')['data']
        if not x:
            break
        trozos.append(_tabla([int(v[0]) * 1000 for v in x], seg, [v[6] if mercado == 'perpetuo' else v[5] for v in x],
                             [v[7] for v in x], None, None, [v[4] for v in x]))
        hasta = int(x[-1][0])
        time.sleep(0.12)  # tope publico: 20 peticiones cada 2 s
    return _unica(trozos, a, b)


def bybit(mercado: str, simbolo: str, a: int, b: int, seg: int) -> pa.Table:
    trozos = [_tabla([int(v[0]) * 1000 for v in x], seg, [v[5] for v in x], [v[6] for v in x], None, None, [v[4] for v in x])
              for x in filas_bybit(mercado, simbolo, a, b, seg)]
    return _unica(trozos, a, b)


def ruta(velas: Path, bolsa: str, mercado: str, simbolo: str, mes: str) -> Path:
    return velas / f'{bolsa}_{mercado}_{simbolo}_{mes}.parquet'


def _guarda(t: pa.Table, p: Path):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f'.{p.name}.{os.getpid()}')
    pq.write_table(t, tmp, compression='zstd')
    os.replace(tmp, p)


def _mes_us(mes: str) -> tuple[int, int]:
    a, m = map(int, mes.split('-'))
    return tuple(int(x.timestamp()) * 1_000_000 for x in
                 (dt.datetime(a, m, 1, tzinfo=F.UTC), dt.datetime(a + m // 12, m % 12 + 1, 1, tzinfo=F.UTC)))


def baja_mes(velas: Path, bolsa: str, mercado: str, simbolo: str, mes: str, tope_us: int,
             locales: Path | None = None) -> int | None:
    """Las velas del mes hasta tope_us (excluido); None si ya estaban hasta ahi."""
    a, b = _mes_us(mes)
    b = min(b, tope_us)
    p = ruta(velas, bolsa, mercado, simbolo, mes)
    if a >= b or (p.exists() and (pq.read_schema(p).metadata or {}).get(b'hasta_us') == str(b).encode()):
        return None
    if bolsa == 'binance':
        t = binance(mercado, simbolo, a, b, locales)
    else:
        t = (okx if bolsa == 'okx' else bybit)(mercado, simbolo, a, b, 3600)
    _guarda(t.replace_schema_metadata({'hasta_us': str(b)}), p)
    return t.num_rows


def baja_minutos(velas: Path, bolsa: str, mercado: str, simbolo: str, dia: str) -> int:
    """Anade al mes las velas de 1 min de un dia de OKX o Bybit (Binance ya las trae)."""
    p = ruta(velas, bolsa, mercado, simbolo, dia[:7])
    a = int(dt.datetime.fromisoformat(dia).replace(tzinfo=F.UTC).timestamp()) * 1_000_000
    viejo = pq.read_table(p)
    t = (okx if bolsa == 'okx' else bybit)(mercado, simbolo, a, a + DIA_US, 60)
    meta = viejo.schema.metadata
    viejo = viejo.replace_schema_metadata(None)
    _guarda(_unica([viejo, t], *_mes_us(dia[:7])).replace_schema_metadata(meta), p)
    return t.num_rows


def lee_velas(velas: Path, bolsa: str, mercado: str, simbolo: str, mes: str) -> pa.Table | None:
    p = ruta(velas, bolsa, mercado, simbolo, mes)
    return pq.read_table(p) if p.exists() else None


def main(argv=None):
    from investigacion.historia.derivar import meses
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--velas', type=Path, required=True)
    ap.add_argument('--locales', type=Path, help='carpeta con los mensuales de 1 min del perpetuo de Binance ya bajados')
    ap.add_argument('--desde', default='2020-01')
    ap.add_argument('--hasta', default='2026-11')
    ap.add_argument('--tope', default=f'{F.CORTE_PUBLICO:%Y-%m-%d}', help='primer dia que ya no se pide')
    ap.add_argument('--serie', action='append', help='bolsa/mercado (repetible); por omision las seis')
    ap.add_argument('--minutos', type=Path, help='tsv con bolsa, mercado, simbolo y dia: velas de 1 min de esos dias')
    a = ap.parse_args(argv)
    if a.minutos:
        # de dias_no_validos.tsv, los dias en los que falla la cinta (columna 6): donde no hay vela no hay que pedir
        filas = [x.split('\t') for x in a.minutos.read_text().splitlines()[1:]]
        for b, m, s, d in sorted({tuple(f[:4]) for f in filas if f[0] != 'binance' and f[5:6] in ([], ['cinta'])}):
            print(b, m, s, d, baja_minutos(a.velas, b, m, s, d), flush=True)
        return 0
    tope = int(dt.datetime.fromisoformat(a.tope).replace(tzinfo=F.UTC).timestamp()) * 1_000_000
    series = [tuple(s.split('/')) for s in a.serie] if a.serie else list(F.CARPETAS)
    errores = 0

    def una(b, m, s):
        mal = 0
        for mes in meses(a.desde, a.hasta):
            try:
                n = baja_mes(a.velas, b, m, s, mes, tope, a.locales)
                if n is not None:
                    print(b, m, s, mes, n, flush=True)
            except Exception as e:  # un mes que falla no para los demas: queda sin escribir y se repite
                mal += 1
                print('ERROR', b, m, s, mes, repr(e), flush=True)
        return mal

    # una sola hebra por bolsa con API (tope de peticiones); Binance, una por serie
    def tanda(lista):
        return sum(una(*x) for x in lista)

    trabajos = [[(b, m, s)] for b, m in series if b == 'binance' for s in F.SIMBOLOS]
    trabajos += [[(b, m, s) for b, m in series if b == api for s in F.SIMBOLOS] for api in ('okx', 'bybit')]
    with ThreadPoolExecutor(8) as ex:
        errores = sum(ex.map(tanda, trabajos))
    return 1 if errores else 0


if __name__ == '__main__':
    sys.exit(main())
