"""C7: contrasta cada dia de los derivados con las velas que publica la propia bolsa (velas.py) y con sus ids.

verificar.py solo dice que el fichero es el que la bolsa publico; no que venga entero. Esto falla (rc 1) si en un dia:
- hay ids de operacion repetidos contados en la cinta;
- el volumen de los minutos cubiertos se separa mas de TOLERANCIA (0,5 %) del de la vela (el n.º de operaciones,
  que solo publica Binance, sirve para decir la causa);
- hay mas de MINUTOS_CERO (7) minutos cubiertos a 0 donde la vela tiene volumen;
- hay un OI <= 0, o filas cubiertas antes de que la serie empezara a cotizar.

Salidas en --salida: dias_no_validos.tsv (una fila por serie y dia que falla, con la causa y quien esta mal, la cinta
o la vela) y contraste_dias.tsv (todos los dias, con sus cifras). Vale para unos dias sueltos (--desde/--hasta).
La vela es la mala solo si se prueba: tiene menos volumen que la cinta y los ids del dia son seguidos y sin repetir,
asi que en la cinta no sobra nada. Un dia sin vela queda «sin_comparar», que no es ni bueno ni malo, y se dice.
Un dia con cobertura 0 no falla: no afirma nada; su hueco se cuenta en la columna minutos_cubiertos.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb
import numpy as np

from investigacion.historia import fuentes as F
from investigacion.historia.velas import RUTA_VISION, VISION, baja_con_suma, ruta
from investigacion.historia.verificar import validos

TOLERANCIA = 0.005
MINUTOS_CERO = 7
DIA_US = 86_400_000_000
COLS = ['bolsa', 'mercado', 'simbolo', 'dia', 'causa', 'culpable', 'razon_volumen', 'razon_operaciones',
        'minutos_cubiertos', 'minutos_comparados', 'minutos_a_cero_con_vela', 'ids_repetidos', 'oi_no_positivo', 'volumen_cinta',
        'volumen_vela', 'detalle']

SQL = """
WITH c AS (
  SELECT epoch_us(ts) t, epoch_us(ts) // {dia} d, cobertura, coalesce(volumen_base, 0) vb, coalesce(n_operaciones, 0) n,
    coalesce(n_partes, 0) np, oi_base <= 0 AS oi_mal
  FROM read_parquet('{cinta}')
), v AS (  -- donde hay velas de 1 min del dia, mandan sobre las de 1 h
  SELECT * FROM read_parquet('{velas}') WHERE true
  QUALIFY seg = min(seg) OVER (PARTITION BY t_us // {dia})
), ct AS (  -- la cinta sumada en los tramos de las velas de ese dia
  SELECT c.t // (s.seg * 1000000) * (s.seg * 1000000) t_us, any_value(c.d) d, sum(vb) vb, sum(np) np, sum(n) n,
    sum(cobertura) cub
  FROM c JOIN (SELECT t_us // {dia} d, min(seg)::BIGINT seg FROM v GROUP BY 1) s USING (d) GROUP BY 1
), i AS (  -- un tramo cuenta si la cinta cubre todos sus minutos (WHERE de iv)
  SELECT ct.*, v.seg, v.base, v.n nv FROM ct JOIN v USING (t_us)
), iv AS (
  SELECT d, sum(vb) vol_c, sum(base) vol_v, sum(np) np, sum(nv) nv, sum(cub)::BIGINT comparados, min(seg) seg,
    coalesce(sum(cub) FILTER (n = 0 AND base > 0), 0)::BIGINT cero,
    count(*) FILTER ({valor} <> 1 AND base > 0 AND (abs(vb / base / {valor} - 1) < {tol_u} OR abs(vb / base * {valor} - 1) < {tol_u})) unidad
  FROM i WHERE cub * 60 = seg GROUP BY d
), pv AS (SELECT min(t_us) FILTER (base > 0) primera FROM v),
cd AS (
  SELECT d, count(*) filas, sum(cobertura)::BIGINT cub, sum(vb) vol, sum(n)::BIGINT n,
    count(*) FILTER (oi_mal) oi_mal,
    count(*) FILTER (cobertura = 1 AND n = 0 AND {primer_mes} 
      AND t < (SELECT min(t) FROM c WHERE n > 0) AND t < coalesce((SELECT primera FROM pv), t + 1)) antes
  FROM c GROUP BY d
)
SELECT cd.d, cd.filas, cd.cub, cd.vol, cd.n, cd.oi_mal, cd.antes, iv.vol_c, iv.vol_v, iv.np, iv.nv,
  coalesce(iv.comparados, 0) comparados, iv.seg, coalesce(iv.cero, 0) cero,
  coalesce(iv.unidad, 0) >= 2 unidad
FROM cd LEFT JOIN iv USING (d) WHERE cd.d >= {d0} AND cd.d < {d1} ORDER BY cd.d
"""


def _dia(d: int) -> str:
    return str(np.datetime64(int(d), 'D'))


def lee_ids(fichs, raiz: Path, d0: int, d1: int, vela=None) -> tuple[dict, dict, np.ndarray]:
    """(ids distintos por dia, filas repetidas por dia, tramos de ids) de los ficheros crudos que tocan [d0, d1)."""
    n, rep, tramos = defaultdict(int), defaultdict(int), []
    for f in fichs:
        if int(f.hasta.timestamp()) <= d0 * 86400 or int(f.desde.timestamp()) >= d1 * 86400:
            continue
        est = F.Estadistica()
        for b in F.lee(f, raiz, est=est, vela=vela):
            for d, k in zip(*np.unique(b.column('t_us').to_numpy() // DIA_US, return_counts=True), strict=True):
                n[int(d)] += int(k)
        for d, k in est.repetidos_dia.items():
            rep[int(np.datetime64(d, 'D').astype(int))] += k
        tramos += est.tramos
    return n, rep, F.une_tramos(np.array(tramos, np.int64).reshape(-1, 4))


def _completo(d: int, tramos: np.ndarray) -> bool:
    """Ningun salto de ids toca el dia, y la cadena llega a sus dos bordes."""
    if not len(tramos):
        return False
    a, b = d * DIA_US, (d + 1) * DIA_US
    return (not any(y >= a and x < b for x, y, _ in F.faltan(tramos))
            and tramos[0, 2] < a + 60_000_000 and tramos[-1, 3] >= b - 60_000_000)


def _casi(x: float | None) -> bool:
    return x is not None and abs(x - 1) <= TOLERANCIA + 1e-9  # el borde exacto vale


def juzga(r: dict, repetidos: int, distintos: int | None, completo: bool) -> tuple[list[str], str, str]:
    """(causas, culpable, detalle) de un dia; sin causas = valido. distintos = None si no se leyo lo crudo."""
    causas, notas = [], []
    rv = r['vol_c'] / r['vol_v'] if r['vol_v'] else None
    rn = r['np'] / r['nv'] if r['nv'] else None
    contados = distintos is not None and r['n'] > distintos
    if contados:
        causas.append('ids_repetidos')
        notas.append(f'{r["n"]} filas en la cinta, {distintos} ids distintos')
        if rv is not None and abs(rv * distintos / r['n'] - 1) > 0.05:  # ni quitandolas casa el volumen
            causas.append('tamano')
    elif r['comparados'] and r['cero'] and not r['vol_c']:
        causas.append('sin_operaciones')
    elif r['cero'] > MINUTOS_CERO:
        causas.append('minutos_sin_operaciones')
    elif rv is not None and not _casi(rv):
        # las mismas operaciones y otro volumen: el tamano. Si no, faltan o sobran segun el volumen, no segun el n.º
        if rn is not None and rn > 0.9999 and abs(rv - 1) > 5 * abs(rn - 1):
            causas.append('tamano')
        elif r['unidad']:
            causas.append('unidad')
        else:
            causas.append('faltan_operaciones' if rv < 1 else 'sobran_operaciones')
    elif rv is None and r['vol_c']:
        causas.append('sobran_operaciones')
    culpable = 'cinta' if causas else ''
    if completo and causas == ['sobran_operaciones']:
        culpable = 'vela'
        notas.append('ids seguidos y sin repetir en la cinta: a la vela le faltan operaciones')
    elif completo and causas and rv < 1:
        notas.append('ids seguidos: la fuente no lista esas operaciones')
    if repetidos and not contados:
        notas.append(f'{repetidos} filas repetidas en la fuente, no contadas')
    if r['antes']:
        causas.append('antes_de_cotizar')
        notas.append(f'{r["antes"]} minutos cubiertos antes de la primera vela con volumen')
        culpable = 'cinta'
    if r['oi_mal']:
        causas.append('oi_no_positivo')
        culpable = 'cinta'
    if not causas and r['cub'] and not r['comparados']:
        return ['sin_vela' if r['cub'] == r['filas'] else 'cubierto_a_trozos'], 'sin_comparar', 'ni una vela en minutos cubiertos'
    return causas, culpable, '; '.join(notas)


def contrasta_mes(derivados: Path, velas: Path, bolsa: str, mercado: str, simbolo: str, mes: str, d0: int, d1: int,
                  raiz: Path | None = None, fichs=(), primer_mes: bool = False) -> list[dict]:
    """Una fila por dia del mes en [d0, d1). Lee lo crudo (fichs) solo si algo no casa o si al derivar hubo repetidos."""
    cinta = derivados / f'velas_1m/bolsa={bolsa}/mercado={mercado}/simbolo={simbolo}/mes={mes}/datos.parquet'
    v = ruta(velas, bolsa, mercado, simbolo, mes)
    if not cinta.exists():
        return []
    con = duckdb.connect(config={'threads': 1, 'memory_limit': '2GB'})
    if not v.exists():
        raise FileNotFoundError(f'sin velas publicadas de {bolsa}/{mercado}/{simbolo}/{mes}: {v} (velas.py)')
    # tramos en los que cinta y vela difieren justo en el valor del contrato: la unidad de OKX
    valor = F.OKX_VALOR_CONTRATO[simbolo] if (bolsa, mercado) == ('okx', 'perpetuo') else 1
    q = con.sql(SQL.format(cinta=cinta, velas=v, dia=DIA_US, d0=d0, d1=d1, valor=valor, tol_u=F.TOLERANCIA_UNIDAD,
                           primer_mes='true' if primer_mes else 'false'))
    filas = [dict(zip(q.columns, x, strict=True)) for x in q.fetchall()]
    # los que hay que mirar en lo crudo: fallan por algo que no es solo el OI
    malos = {r['d'] for r in filas if juzga({**r, 'oi_mal': 0}, 0, None, False)[1] == 'cinta'}
    hecho = derivados / f'_hecho/{bolsa}_{mercado}_{simbolo}_{mes}.json'
    dup = True  # sin marca de la derivacion no se sabe: se mira
    if hecho.exists():
        dup = any(f.get('duplicados', 1) and not f.get('dobles_lado') for f in json.loads(hecho.read_text())['ficheros'].values())
    n, rep, tramos = {}, {}, np.zeros((0, 4), np.int64)
    leidos = set()
    if raiz is not None and fichs and (dup or malos):
        quiero = {r['d'] for r in filas} if dup else malos
        n, rep, tramos = lee_ids(fichs, raiz, min(quiero), max(quiero) + 1)
        leidos = {d for d in quiero if n.get(d)}
    sal = []
    for r in filas:
        d = r['d']
        causas, culpable, detalle = juzga(r, rep.get(d, 0), n[d] if d in leidos else None,
                                          d in leidos and _completo(d, tramos))
        sal.append({'bolsa': bolsa, 'mercado': mercado, 'simbolo': simbolo, 'dia': _dia(d), 'causa': '+'.join(causas),
                    'culpable': culpable, 'razon_volumen': r['vol_c'] / r['vol_v'] if r['vol_v'] else None,
                    'razon_operaciones': r['np'] / r['nv'] if r['nv'] else None, 'minutos_cubiertos': r['cub'],
                    'minutos_comparados': r['comparados'], 'minutos_a_cero_con_vela': r['cero'], 'ids_repetidos': rep.get(d, 0), 'oi_no_positivo': r['oi_mal'],
                    'volumen_cinta': r['vol_c'], 'volumen_vela': r['vol_v'], 'detalle': detalle})
    return sal


def _txt(x) -> str:
    return '' if x is None else f'{x:.6g}' if isinstance(x, float) else str(x)


def escribe(filas: list[dict], p: Path):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('\t'.join(COLS) + '\n' + ''.join('\t'.join(_txt(f[c]) for c in COLS) + '\n' for f in filas))


def baja_diarios(no_validos: list[dict], complemento: Path) -> int:
    """Los diarios de Binance de los dias cuya cinta falla, con su CHECKSUM, anotados en _manifiesto.tsv y _origen.tsv."""
    complemento.mkdir(parents=True, exist_ok=True)
    man = complemento / '_manifiesto.tsv'
    hay = {x.split('\t')[0] for x in man.read_text().splitlines()} if man.exists() else set()
    n = 0
    for f in no_validos:
        if f['bolsa'] != 'binance' or f['culpable'] != 'cinta' or f['causa'] in ('oi_no_positivo', 'antes_de_cotizar'):
            continue
        par = f'{f["simbolo"]}USDT'
        nombre = f'{par}-aggTrades-{f["dia"]}.zip'
        rel = f'{F.CARPETAS[("binance", f["mercado"])]}/{par}/{nombre}'
        if rel in hay:
            continue
        url = f'{VISION}/{RUTA_VISION[f["mercado"]]}/daily/aggTrades/{par}/{nombre}'
        datos = baja_con_suma(url)
        if datos is None:
            print('no existe', url, flush=True)
            continue
        (complemento / rel).parent.mkdir(parents=True, exist_ok=True)
        (complemento / rel).write_bytes(datos)
        fila = f'{rel}\t{len(datos)}\t{hashlib.sha256(datos).hexdigest()}'
        with open(man, 'a') as h, open(complemento / '_origen.tsv', 'a') as o:
            h.write(fila + '\n')
            o.write(f'{fila}\t{url}\n')
        n += 1
        print('bajado', rel, len(datos), flush=True)
    return n


def _uno(args):
    return contrasta_mes(*args)


def main(argv=None):
    from investigacion.historia.derivar import meses
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--derivados', type=Path, required=True)
    ap.add_argument('--velas', type=Path, required=True)
    ap.add_argument('--salida', type=Path, required=True, help='carpeta de los dos tsv')
    ap.add_argument('--raiz', type=Path, default=F.HISTORIA, help='ficheros crudos, para mirar los ids')
    ap.add_argument('--complemento', type=Path, default=None, help='los que faltan en --raiz (con su _control)')
    ap.add_argument('--control', type=Path, default=None, help='por omision, <derivados>/_control')
    ap.add_argument('--desde', default='2020-01-01', help='primer dia')
    ap.add_argument('--hasta', default=f'{F.CORTE_PUBLICO - dt.timedelta(days=1):%Y-%m-%d}', help='ultimo dia (incluido)')
    ap.add_argument('--serie', action='append', help='bolsa/mercado (repetible); por omision las seis')
    ap.add_argument('--simbolo', action='append')
    ap.add_argument('--procesos', type=int, default=4)
    ap.add_argument('--baja-diarios', type=Path, default=None,
                    help='ademas, baja a esta carpeta los diarios de Binance de los dias que fallan (--complemento de derivar.py)')
    a = ap.parse_args(argv)
    d0, d1 = (int(np.datetime64(x, 'D').astype(int)) for x in (a.desde, a.hasta))
    man = a.raiz / '_manifiesto.tsv'
    rels = [x.split('\t')[0] for x in man.read_text().splitlines()] if man.exists() else []
    ok = validos(a.control or a.derivados / '_control')
    rels = [r for r in rels if r in ok]
    rels_c = sorted(validos(a.complemento / '_control')) if a.complemento else []
    series = [tuple(s.split('/')) for s in a.serie] if a.serie else list(F.CARPETAS)
    tareas = []
    for b, m in series:
        for s in a.simbolo or F.SIMBOLOS:
            fichs = F.ficheros(rels, b, m, s, a.complemento, rels_c)
            for mes in meses(a.desde[:7], a.hasta[:7]):
                m0 = dt.datetime.fromisoformat(mes + '-01').replace(tzinfo=F.UTC)
                m1 = (m0 + dt.timedelta(days=32)).replace(day=1)
                # un dia de mas por cada lado: la cadena de ids tiene que llegar a los dos bordes del mes
                toca = [f for f in fichs if f.hasta >= m0 and f.desde <= m1]
                primero = not any(f.desde < m0 for f in fichs)
                tareas.append((a.derivados, a.velas, b, m, s, mes, d0, d1 + 1, a.raiz, toca, primero))
    with ProcessPoolExecutor(a.procesos) as ex:
        dias = [f for r in ex.map(_uno, tareas, chunksize=2) for f in r]
    malos = [f for f in dias if f['causa']]
    escribe(dias, a.salida / 'contraste_dias.tsv')
    escribe(malos, a.salida / 'dias_no_validos.tsv')
    cuenta = defaultdict(int)
    for f in malos:
        cuenta[f['bolsa'], f['mercado'], f['simbolo'], f['culpable'], f['causa']] += 1
    for k, n in sorted(cuenta.items()):
        print(*k, n, sep='\t')
    de_cinta = sum(f['culpable'] == 'cinta' for f in malos)
    a_medias = sum(0 < f['minutos_comparados'] < f['minutos_cubiertos'] for f in dias)
    print(f'dias comparados solo en parte (a la vela le faltan minutos): {a_medias}')
    print(f'dias mirados {len(dias)}; no validos por la cinta {de_cinta}; vela mala '
          f'{sum(f["culpable"] == "vela" for f in malos)}; sin comparar {sum(f["culpable"] == "sin_comparar" for f in malos)}')
    if a.baja_diarios is not None:
        print('diarios bajados:', baja_diarios(malos, a.baja_diarios))
    return 1 if de_cinta or not dias else 0


if __name__ == '__main__':
    sys.exit(main())
