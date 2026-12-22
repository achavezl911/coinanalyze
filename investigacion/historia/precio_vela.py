"""El precio de los minutos sin dato de la cinta, tomado de la vela publicada. Una tabla APARTE: no es cinta.

Un minuto con cobertura 0 en velas_1m no tiene volumen ni precio. El volumen no lo trae nadie, pero la bolsa publica la
vela de ese minuto, y con ella un estudio de toques no pierde la ventana entera. Nada de esto se escribe en velas_1m.

Salida: <salida>/precio_vela/datos.parquet, una fila por minuto: bolsa, mercado, simbolo, ts, apertura, maximo, minimo,
cierre y fuente ('binance_klines_1m' o 'bybit_kline_1m'; con '_sin_operaciones' si la vela dice que en ese minuto no
hubo volumen: su precio es el ultimo anterior, repetido por la bolsa). El minuto que la bolsa no publica NO tiene fila.
Y _control/precio_vela.tsv, por serie y mes: minutos sin dato, con precio y sin precio en ninguna parte.
Solo Binance y Bybit. Reanudable: un minuto que ya esta en la tabla no se vuelve a pedir.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from investigacion.historia import fuentes as F
from investigacion.historia import velas as V

MIN_US = 60_000_000
ESQUEMA = pa.schema([('bolsa', pa.string()), ('mercado', pa.string()), ('simbolo', pa.string()),
                     ('ts', pa.timestamp('us', 'UTC')), ('apertura', pa.float64()), ('maximo', pa.float64()),
                     ('minimo', pa.float64()), ('cierre', pa.float64()), ('fuente', pa.string())])


def sin_dato(derivados: Path) -> dict[tuple[str, str, str, str], np.ndarray]:
    """{(bolsa, mercado, simbolo, mes): minutos con cobertura 0, en us} de Binance y Bybit."""
    sal = {}
    con = duckdb.connect(config={'threads': 2})
    for p in sorted((derivados / 'velas_1m').glob('*/*/*/*/datos.parquet')):
        k = tuple(x.split('=', 1)[1] for x in p.parts[-5:-1])
        if k[0] not in ('binance', 'bybit'):
            continue
        t = con.execute('SELECT epoch_us(ts) t FROM read_parquet(?) WHERE cobertura = 0 ORDER BY 1', [str(p)]).fetchnumpy()['t']
        if len(t):
            sal[k] = np.asarray(t, np.int64)
    return sal


def _binance(mercado: str, simbolo: str, dia: dt.datetime, locales: Path | None) -> list[tuple]:
    """Las velas del dia: del fichero diario; si no existe, del mensual."""
    par = f'{simbolo}USDT'
    base = f'{V.VISION}/{V.RUTA_VISION[mercado]}'
    datos = V.baja_con_suma(f'{base}/daily/klines/{par}/1m/{par}-1m-{dia:%Y-%m-%d}.zip')
    if datos is None:
        nombre = f'{par}-1m-{dia:%Y-%m}.zip'
        local = locales / nombre if locales is not None and mercado == 'perpetuo' else None
        datos = local.read_bytes() if local is not None and local.exists() else V.baja_con_suma(
            f'{base}/monthly/klines/{par}/1m/{nombre}')
    if datos is None:
        return []
    t_us, t = V.crudo_klines(datos)
    return list(zip(t_us.tolist(), *(t.column(c).to_numpy().astype(float).tolist() for c in 'ohlcv'), strict=True))


def _bybit(mercado: str, simbolo: str, dia: dt.datetime, _locales=None) -> list[tuple]:
    a = int(dia.timestamp()) * 1_000_000
    return [(int(v[0]) * 1000, *map(float, v[1:6])) for x in V.filas_bybit(mercado, simbolo, a, a + V.DIA_US, 60) for v in x]


def precios(clave: tuple[str, str, str, str], minutos, locales: Path | None = None) -> list[tuple]:
    """Una fila por minuto pedido que la bolsa publique, dia a dia. Una vela imposible (precio <= 0, o maximo y minimo
    que no encierran a los otros dos) no es un precio: se queda sin fila."""
    bolsa, mercado, simbolo, _ = clave
    quiero, sal = set(int(x) for x in minutos), {}
    for d in sorted({x // V.DIA_US for x in quiero}):
        dia = dt.datetime.fromtimestamp(d * 86400, F.UTC)
        for t, ap, hi, lo, ci, v in (_binance if bolsa == 'binance' else _bybit)(mercado, simbolo, dia, locales):
            if t in quiero and t not in sal and 0 < lo <= min(ap, ci) and max(ap, ci) <= hi:
                fuente = 'binance_klines_1m' if bolsa == 'binance' else 'bybit_kline_1m'
                sal[t] = (bolsa, mercado, simbolo, t, ap, hi, lo, ci, fuente + ('' if v > 0 else '_sin_operaciones'))
    return [sal[t] for t in sorted(sal)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--derivados', type=Path, required=True, help='la cinta: de ella salen los minutos sin dato')
    ap.add_argument('--salida', type=Path, default=None, help='por omision, la misma carpeta')
    ap.add_argument('--locales', type=Path, default=None, help='mensuales de 1 min del perpetuo de Binance ya bajados')
    a = ap.parse_args(argv)
    salida = a.salida or a.derivados
    p = salida / 'precio_vela' / 'datos.parquet'
    hay: dict[tuple, dict] = {}
    if p.exists():
        t = pq.read_table(p)
        cols = [t.column(c).to_pylist() if c != 'ts' else t.column(c).cast(pa.int64()).to_pylist() for c in ESQUEMA.names]
        for f in zip(*cols, strict=True):
            mes = f'{dt.datetime.fromtimestamp(f[3] / 1e6, F.UTC):%Y-%m}'
            hay.setdefault((*f[:3], mes), {})[f[3]] = f
    filas, cuenta, errores = [], [], 0
    for k, minutos in sin_dato(a.derivados).items():
        ya = hay.get(k, {})
        try:
            nuevas = precios(k, [m for m in minutos.tolist() if m not in ya], a.locales)
        except Exception as e:  # un mes que no se puede pedir no quita los demas; rc 1 y se repite
            errores += 1
            nuevas = []
            print('ERROR', *k, repr(e), flush=True)
        de = {**ya, **{f[3]: f for f in nuevas}}
        x = [de[m] for m in minutos.tolist() if m in de]
        filas += x
        quietos = sum(f[8].endswith('_sin_operaciones') for f in x)
        cuenta.append((*k, len(minutos), len(x), quietos, len(minutos) - len(x)))
        print(*cuenta[-1], flush=True)
    cols = list(zip(*filas, strict=True)) if filas else [[] for _ in ESQUEMA.names]
    t = pa.table([pa.array(c, pa.int64()).cast(f.type) if f.name == 'ts' else pa.array(c, f.type)
                  for c, f in zip(cols, ESQUEMA, strict=True)], schema=ESQUEMA)
    V._guarda(t, p)
    q = salida / '_control' / 'precio_vela.tsv'
    q.parent.mkdir(parents=True, exist_ok=True)
    q.write_text('bolsa\tmercado\tsimbolo\tmes\tminutos_sin_dato\tcon_precio\tde_ellos_sin_operaciones\tsin_precio\n'
                 + ''.join('\t'.join(map(str, f)) + '\n' for f in cuenta))
    print(f'{len(filas)} minutos con precio de {sum(f[4] for f in cuenta)} sin dato: {p}')
    return 1 if errores else 0


if __name__ == '__main__':
    sys.exit(main())
