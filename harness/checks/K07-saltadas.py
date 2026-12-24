"""K07 · ayudante: que pruebas se salto una corrida de la CI, contra la lista de su mismo commit.

Uso: K07-saltadas.py <tests/saltadas-permitidas.tsv del commit que probo la CI> < el log de esa corrida
Escribe pasan<TAB>saltan<TAB>lineas de la lista<TAB>lo que esta mal; con 2, solo el motivo.
Salida: 0 bien · 1 ROJO · 2 NO MEDIDO (al log o a la lista les falta algo).

Del log se leen el resumen de pytest («N passed, M skipped») y el apartado «pruebas saltadas (L18)» que escribe
tests/saltadas.py, con el nombre y el motivo de cada salto. Es ROJO:
  · un salto que tiene que ver con la base (de_la_base): la persistencia sigue sin ejecutarse, este o no en la lista;
  · un salto que no esta en la lista de ese commit, o una linea de la lista que no corresponde a ningun salto;
  · mas saltos en el resumen de pytest que nombres en el apartado: alguno no se sabe cual es.
El apartado puede traer mas que el resumen: xdist junta los saltos de modulo que comparten sitio y motivo.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

RESUMEN = re.compile(r"(\d+) passed(?:, (\d+) skipped)?")
APARTADO = re.compile(r"=+ pruebas saltadas \(L18\) =+$")
SALTO = re.compile(r"(?:permitida|FALLO: saltada y fuera de la lista): (tests/.+)$")
CUENTA = re.compile(r"(\d+) saltada\(s\): \d+ permitida\(s\), \d+ fallo\(s\)$")
COLOR = re.compile(r"\x1b\[[0-9;]*m")
FICHERO = re.compile(r"tests/[^:]*_postgres\.py$")
BASE = re.compile(r"TEST_DATABASE_URL|postgres|psql|\bbases? de (?:datos|pruebas)\b|\bpg_ctl\b|\binitdb\b|crear (?:roles|bases)", re.I)
# Lo que falta NO es la base, aunque la prueba tenga que ver con ella: la muestra de mercado, el arbol de otra rama, root o
# un rol que cree roles. Solo vale si ademas esta en la lista. Una prueba que dice «falta TEST_DATABASE_URL» no cae aqui.
OTRA_COSA = re.compile(r"MUESTRA_MERCADO|RUTAS_BASE|L42_BASE|pide root|no puede crear roles")


def lee_log(lineas) -> tuple[int | None, int, list[str], int | None]:
    """(pasan, saltan, los saltos del ultimo apartado L18 como «prueba (motivo)», los que ese apartado dice que son)."""
    pasan, saltan, saltos, dichos, dentro = None, 0, [], None, False
    for cruda in lineas:
        linea = COLOR.sub("", cruda).rstrip()
        for m in RESUMEN.finditer(linea):
            pasan, saltan = int(m[1]), int(m[2] or 0)
        if APARTADO.search(linea):
            saltos, dichos, dentro = [], None, True
        elif dentro and (m := CUENTA.search(linea)):
            dichos, dentro = int(m[1]), False
        elif dentro and (m := SALTO.search(linea)):
            saltos.append(m[1])
    return pasan, saltan, saltos, dichos


def casa(salto: str, pruebas: set[str]) -> tuple[str, str]:
    """(la linea de la lista que lo cubre o "", el motivo). La prueba entera manda sobre su fichero, como en la CI."""
    for p in pruebas:
        if "::" in p and salto.startswith(f"{p} ("):
            return p, salto[len(p) + 2:-1]
    prueba, _, motivo = salto.partition(" (")
    fichero = prueba.split("::", 1)[0]
    return (fichero if fichero in pruebas else ""), motivo.removesuffix(")")


def de_la_base(salto: str, motivo: str, en_lista: bool) -> bool:
    fichero = re.split(r"::| \(", salto, maxsplit=1)[0]
    return bool(FICHERO.match(fichero) or BASE.search(motivo)) and not (en_lista and OTRA_COSA.search(motivo))


def juzga(log, pruebas: set[str]) -> tuple[int, str]:
    pasan, saltan, saltos, dichos = lee_log(log)
    if pasan is None:
        return 2, "no trae resumen de pytest"
    if dichos is None:
        return 2, "no trae el apartado «pruebas saltadas (L18)»: no se sabe que se salto"
    if dichos != len(saltos):
        return 2, f"trae {len(saltos)} saltos con nombre y dice que son {dichos}: el log esta cortado"
    fallos, base, fuera, usadas = [], [], [], set()
    for salto in saltos:
        linea, motivo = casa(salto, pruebas)
        usadas.add(linea)
        if de_la_base(salto, motivo, bool(linea)):
            base.append(salto)
        elif not linea:
            fuera.append(salto)
    sobran = sorted(pruebas - usadas)
    for cuales, que in ((base, "de la base: la persistencia sigue sin ejecutarse"), (fuera, "fuera de la lista de su commit"),
                        (sobran, "de la lista de su commit sin ningun salto")):
        if cuales:
            fallos.append(f"{len(cuales)} {que} ({cuales[0][:160]}{', ...' if len(cuales) > 1 else ''})")
    if saltan > len(saltos):
        fallos.append(f"pytest cuenta {saltan} saltos y solo {len(saltos)} tienen nombre")
    return int(bool(fallos)), f"{pasan}\t{saltan}\t{len(pruebas)}\t{'; '.join(fallos)}"


def main() -> int:
    spec = importlib.util.spec_from_file_location("saltadas_lista", Path(__file__).resolve().parents[2] / "tests/saltadas_lista.py")
    regla = importlib.util.module_from_spec(spec)
    sys.modules["saltadas_lista"] = regla  # dataclass mira sys.modules
    spec.loader.exec_module(regla)
    lineas, errores = regla.lee(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if errores:
        print(f"la lista de su commit no se deja leer: {errores[0]}")
        return 2
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    rc, texto = juzga(sys.stdin, {ln.prueba for ln in lineas})
    print(texto)
    return rc


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - un fallo de este ayudante no acusa a la CI: 1 seria ROJO
        print(f"no se pudo juzgar ({type(exc).__name__}: {str(exc)[:100]})")
        sys.exit(2)
