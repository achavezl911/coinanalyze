"""C1: cada fichero del manifiesto existe, su tamano y su sha256 coinciden. Reanudable.

Salida: <control>/verificacion.tsv (una fila por fichero) y <control>/no_existe.tsv (cada 404 clasificado
como anterior al inicio real de su serie, posterior al final o hueco dentro de ella).
Reanudar: un fichero con el mismo tamano y mtime que su ultima fila no se vuelve a leer. Una tabla previa sin
mtime (formato v1) vale si el tamano coincide y el ctime del fichero es anterior a la creacion de esa tabla
(--previa-cota): entonces el fichero no cambio desde que se calculo su sha.
Binance publica un .CHECKSUM por fichero: el descargador solo anoto en el manifiesto los que casaban con
el (baja-historia.sh, rama binance), asi que para Binance el sha del manifiesto ES el publicado.
Bybit y OKX no publican sha: se calcula y se deja en la tabla.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from investigacion.historia.fuentes import HISTORIA

COLS = ['rel', 'bytes_manifiesto', 'bytes_disco', 'sha_manifiesto', 'sha_calculado', 'sha_origen', 'estado',
        'mtime_ns']


def manifiesto(raiz: Path) -> list[tuple[str, int, str]]:
    sal = []
    for linea in (raiz / '_manifiesto.tsv').read_text().splitlines():
        rel, n, sha = linea.rstrip('\n').split('\t')
        sal.append((rel, int(n), sha))
    return sal


def comprueba(raiz: Path, rel: str, n: int, sha: str) -> list[str]:
    p = raiz / rel
    origen = 'publicado(.CHECKSUM)' if rel.startswith('binance-') else 'calculado'
    if not p.exists():
        return [rel, str(n), '', sha, '', origen, 'falta', '']
    st = p.stat()
    if st.st_size != n:
        return [rel, str(n), str(st.st_size), sha, '', origen, 'tamano', str(st.st_mtime_ns)]
    calc = _sha(p)
    return [rel, str(n), str(st.st_size), sha, calc, origen, 'ok' if calc == sha else 'sha', str(st.st_mtime_ns)]


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        while trozo := fh.read(1 << 22):
            h.update(trozo)
    return h.hexdigest()


def _comprueba(args):
    return comprueba(*args)


def _ultimas(tsv: Path) -> dict[str, dict]:
    """Ultima fila de cada fichero (una repeticion posterior manda), por nombre de columna."""
    if not tsv.exists():
        return {}
    lineas = tsv.read_text().splitlines()
    cab = lineas[0].split('\t') if lineas else []
    return {c[0]: dict(zip(cab, c, strict=True)) for c in (x.split('\t') for x in lineas[1:])}


def validos(control: Path) -> set[str]:
    """Ficheros verificados (tamano y sha). Lo que no esta aqui no entra en los derivados."""
    return {rel for rel, f in _ultimas(control / 'verificacion.tsv').items() if f['estado'] == 'ok'}


def verifica(raiz: Path, control: Path, filtro: str = '', procesos: int = 4,
             previa: Path | None = None, previa_cota: float | None = None) -> dict:
    """Comprueba lo que falta; cuenta por estado y 'reutilizado' (de la tabla previa) sin leer el fichero."""
    control.mkdir(parents=True, exist_ok=True)
    tsv = control / 'verificacion.tsv'
    if not tsv.exists():
        tsv.write_text('\t'.join(COLS) + '\n')
    hechos = _ultimas(tsv)
    viejos = _ultimas(previa) if previa is not None and previa_cota else {}
    rx = re.compile(filtro) if filtro else None
    tareas, adoptadas = [], []
    for r, n, s in manifiesto(raiz):
        if rx and not rx.search(r):
            continue
        try:
            st = (raiz / r).stat()
            ahora = (str(st.st_size), str(st.st_mtime_ns))
        except FileNotFoundError:
            st, ahora = None, ('', '')
        h = hechos.get(r)
        if h is not None and (h['bytes_disco'], h.get('mtime_ns', '')) == ahora:
            continue
        v = viejos.get(r)
        if (v is not None and st is not None and v['estado'] == 'ok' and v['bytes_disco'] == ahora[0]
                and (v['bytes_manifiesto'], v['sha_manifiesto']) == (str(n), s) and st.st_ctime < previa_cota):
            adoptadas.append([v[c] for c in COLS[:-1]] + [ahora[1]])
            continue
        tareas.append((raiz, r, n, s))
    cuenta: dict[str, int] = {'reutilizado': len(adoptadas)} if adoptadas else {}
    with open(tsv, 'a') as sal:
        sal.writelines('\t'.join(f) + '\n' for f in adoptadas)
        sal.flush()
        if not tareas:
            return cuenta
        with ProcessPoolExecutor(procesos) as ex:
            for fila in ex.map(_comprueba, tareas, chunksize=4):
                sal.write('\t'.join(fila) + '\n')
                sal.flush()
                cuenta[fila[6]] = cuenta.get(fila[6], 0) + 1
    return cuenta


_FECHA = re.compile(r'(\d{4}-\d{2}(?:-\d{2})?)\.(?:zip|csv\.gz)$')


def clasifica_no_existe(raiz: Path, control: Path) -> dict:
    """Cada 404 frente al primer y ultimo fichero existente de su serie (carpeta/simbolo)."""
    existentes: dict[str, list[str]] = {}
    for rel, _, _ in manifiesto(raiz):
        existentes.setdefault(rel.rsplit('/', 1)[0], []).append(_FECHA.search(rel).group(1))
    resumen: dict[tuple[str, str], int] = {}
    filas = ['rel\tserie\tclase']
    ruta = raiz / '_no-existe.tsv'
    for linea in ruta.read_text().splitlines() if ruta.exists() else []:
        rel = linea.split('\t')[0]
        serie = rel.rsplit('/', 1)[0]
        fecha = _FECHA.search(rel).group(1)
        fechas = existentes.get(serie, [])
        if not fechas:
            clase = 'serie_sin_ficheros'
        elif fecha < min(fechas):
            clase = 'antes_del_inicio'
        elif fecha > max(fechas):
            clase = 'despues_del_final'
        else:
            clase = 'hueco'
        filas.append(f'{rel}\t{serie}\t{clase}')
        resumen[(serie, clase)] = resumen.get((serie, clase), 0) + 1
    control.mkdir(parents=True, exist_ok=True)
    (control / 'no_existe.tsv').write_text('\n'.join(filas) + '\n')
    return resumen


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--raiz', type=Path, default=HISTORIA)
    ap.add_argument('--control', type=Path, required=True)
    ap.add_argument('--filtro', default='', help='regex sobre la ruta (p. ej. 2024-03)')
    ap.add_argument('--procesos', type=int, default=4)
    ap.add_argument('--previa', type=Path, help='verificacion.tsv anterior (sin mtime) para no recalcular su sha')
    ap.add_argument('--previa-cota', type=float, help='creacion de esa tabla (s epoch); 0 o nada = no se usa')
    a = ap.parse_args(argv)
    print('verificacion:', verifica(a.raiz, a.control, a.filtro, a.procesos, a.previa, a.previa_cota))
    for (serie, clase), n in sorted(clasifica_no_existe(a.raiz, a.control).items()):
        print(f'no existe\t{serie}\t{clase}\t{n}')


if __name__ == '__main__':
    sys.exit(main())
