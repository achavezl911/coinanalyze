"""Lista de lo que poner_en_sitio.sh cambia: cada fichero reparado frente al que hay hoy en los derivados.

Salida: <nuevo>/_control/cambios.tsv con ruta, sha256 nuevo y sha256 de hoy («-» = no existe). Lo identico no va en
la lista. Entran las cuatro tablas, precio_vela, las marcas _hecho, ESQUEMA.md y las listas de _control; nada mas de <nuevo>.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from investigacion.historia.verificar import _sha

DENTRO = ('velas_1m/', 'velas_1h/', 'histograma/', 'grandes/', 'precio_vela/', '_hecho/', 'ESQUEMA.md',
          '_control/dias_no_validos.tsv', '_control/contraste_dias.tsv', '_control/meses_sin_dato.tsv', '_control/precio_vela.tsv')


def lista(nuevo: Path, viejo: Path) -> list[tuple[str, str, str]]:
    sal = []
    for p in sorted(nuevo.rglob('*')):
        rel = p.relative_to(nuevo).as_posix()
        if not p.is_file() or not rel.startswith(DENTRO) or p.name.startswith('.'):
            continue
        q = viejo / rel
        a, b = _sha(p), _sha(q) if q.exists() else '-'
        if a != b:
            sal.append((rel, a, b))
    return sal


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--nuevo', type=Path, required=True)
    ap.add_argument('--viejo', type=Path, required=True)
    a = ap.parse_args(argv)
    filas = lista(a.nuevo, a.viejo)
    p = a.nuevo / '_control' / 'cambios.tsv'
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('ruta\tsha256_nuevo\tsha256_viejo\n' + ''.join('\t'.join(f) + '\n' for f in filas))
    print(f'{len(filas)} ficheros en {p}')
    return 0 if filas else 1


if __name__ == '__main__':
    sys.exit(main())
