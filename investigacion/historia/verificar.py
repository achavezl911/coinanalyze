"""C1: cada fichero del manifiesto existe, su tamano y su sha256 coinciden. Reanudable.

Salida: <control>/verificacion.tsv (una fila por fichero) y <control>/no_existe.tsv (cada 404 clasificado
como anterior al inicio real de su serie, posterior al final o hueco dentro de ella).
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

COLS = ['rel', 'bytes_manifiesto', 'bytes_disco', 'sha_manifiesto', 'sha_calculado', 'sha_origen', 'estado']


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
        return [rel, str(n), '', sha, '', origen, 'falta']
    disco = p.stat().st_size
    if disco != n:
        return [rel, str(n), str(disco), sha, '', origen, 'tamano']
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        while trozo := fh.read(1 << 22):
            h.update(trozo)
    calc = h.hexdigest()
    return [rel, str(n), str(disco), sha, calc, origen, 'ok' if calc == sha else 'sha']


def _comprueba(args):
    return comprueba(*args)


def validos(control: Path) -> set[str]:
    """Ficheros verificados (tamano y sha). Lo que no esta aqui no entra en los derivados."""
    tsv = control / 'verificacion.tsv'
    if not tsv.exists():
        return set()
    sal = set()
    for linea in tsv.read_text().splitlines():
        c = linea.rstrip('\n').split('\t')
        if c[0] != 'rel' and c[-1] == 'ok':
            sal.add(c[0])
    return sal


def verifica(raiz: Path, control: Path, filtro: str = '', procesos: int = 4) -> dict:
    control.mkdir(parents=True, exist_ok=True)
    tsv = control / 'verificacion.tsv'
    hechos = set()
    if tsv.exists():
        hechos = {linea.split('\t')[0] for linea in tsv.read_text().splitlines()}
    else:
        tsv.write_text('\t'.join(COLS) + '\n')
    rx = re.compile(filtro) if filtro else None
    tareas = [(raiz, r, n, s) for r, n, s in manifiesto(raiz) if r not in hechos and (not rx or rx.search(r))]
    cuenta: dict[str, int] = {}
    with open(tsv, 'a') as sal, ProcessPoolExecutor(procesos) as ex:
        for fila in ex.map(_comprueba, tareas, chunksize=4):
            sal.write('\t'.join(fila) + '\n')
            sal.flush()
            cuenta[fila[-1]] = cuenta.get(fila[-1], 0) + 1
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
    a = ap.parse_args(argv)
    print('verificacion:', verifica(a.raiz, a.control, a.filtro, a.procesos))
    for (serie, clase), n in sorted(clasifica_no_existe(a.raiz, a.control).items()):
        print(f'no existe\t{serie}\t{clase}\t{n}')


if __name__ == '__main__':
    sys.exit(main())
