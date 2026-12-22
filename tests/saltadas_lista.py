"""L18 · La regla de tests/saltadas-permitidas.tsv, sin pytest: la usan tests/saltadas.py (en la CI) y K134 (en verify).

La lista: prueba<TAB>motivo<TAB>caduca. `prueba` es el id entero de pytest (tests/test_x.py::test_y[z]) o un
fichero (tests/test_x.py), que cubre todos sus saltos. `caduca` es AAAA-MM-DD en UTC: ese dia aun vale, al
siguiente no.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date

NOMBRE = "saltadas-permitidas.tsv"
# Lo dicen la CI (tests/saltadas.py) y K134 en verify. Quitar una linea caducada solo cambia el fallo por «fuera de la lista».
QUE_HACER = (f"Que hacer con tests/{NOMBRE}: que la prueba corra en la CI (dependencia en pyproject.toml, dato pequeno en el "
             "repo) o una linea con motivo y fecha; si una linea caduco y la prueba sigue saltandose, renueva la fecha a "
             "proposito, con su razon; una linea que sobra, porque ya no hay salto, se quita.")
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Linea:
    prueba: str
    motivo: str
    caduca: date

    @property
    def fichero(self) -> str:
        return self.prueba.split("::", 1)[0]


@dataclass
class Veredicto:
    permitidas: list[str] = field(default_factory=list)
    fallos: list[str] = field(default_factory=list)
    sin_juzgar: list[str] = field(default_factory=list)


def lee(texto: str) -> tuple[list[Linea], list[str]]:
    """Las lineas validas y los errores de escritura."""
    lineas: dict[str, Linea] = {}
    errores: list[str] = []
    for n, cruda in enumerate(texto.splitlines(), 1):
        if not cruda.strip() or cruda.startswith("#"):
            continue
        campos = [c.strip() for c in cruda.split("\t")]
        if len(campos) != 3 or not all(campos):
            errores.append(f"{NOMBRE}:{n}: se espera prueba<TAB>motivo<TAB>caduca")
            continue
        prueba, motivo, caduca = campos
        try:
            dia = date.fromisoformat(caduca) if _FECHA.fullmatch(caduca) else None
        except ValueError:
            dia = None
        if dia is None:
            errores.append(f"{NOMBRE}:{n}: la fecha {caduca!r} no es AAAA-MM-DD")
        elif prueba in lineas:
            errores.append(f"{NOMBRE}:{n}: {prueba} esta repetida")
        else:
            lineas[prueba] = Linea(prueba, motivo, dia)
    return list(lineas.values()), errores


def caducadas(lineas: Iterable[Linea], hoy: date) -> list[str]:
    return [f"caducada el {ln.caduca}: {ln.prueba} ({ln.motivo})" for ln in lineas if ln.caduca < hoy]


def juzga(saltos: dict[str, str], lineas: list[Linea], hoy: date, le_toca: Callable[[Linea], bool]) -> Veredicto:
    """`saltos` es id -> motivo; `le_toca` dice si esta corrida puede juzgar que una linea sobra."""
    v = Veredicto(fallos=caducadas(lineas, hoy))
    por_prueba = {ln.prueba: ln for ln in lineas}
    usadas: set[str] = set()
    for prueba, motivo in sorted(saltos.items()):
        # el id entero manda sobre su fichero: una linea de fichero que no cubre nada propio sobra
        linea = por_prueba.get(prueba) or por_prueba.get(prueba.split("::", 1)[0])
        if linea is None:
            v.fallos.append(f"saltada y fuera de la lista: {prueba} ({motivo})")
        else:
            usadas.add(linea.prueba)
            v.permitidas.append(f"{prueba} ({motivo})")
    for ln in lineas:
        if ln.prueba in usadas:
            continue
        if le_toca(ln):
            v.fallos.append(f"sobra en la lista, no corresponde a ningun salto: {ln.prueba}")
        else:
            v.sin_juzgar.append(ln.prueba)
    return v
