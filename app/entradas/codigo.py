"""La version del CODIGO que decide, y su huella (campana 135, C3).

Cada foto lleva la version del codigo que la decidio (motor.CODIGO_VERSION) y su huella: sha256
del JSON canonico de las huellas de cada pieza que decide -el motor, lo que lee (insumos), como
registra y cuando corre (registro, servicio)-, de la regla que dice que vela de 4 h o diaria esta
entera (app/datos/ohlcv.py finales) y de las funciones reutilizadas de app/interpretation.py, que
fijan los bordes de las zonas.

config/entradas/codigo.json guarda, append-only, la huella de cada version del codigo registrada.
tests/test_entradas_codigo.py la recalcula: un cambio en cualquiera de esas piezas SIN subir
CODIGO_VERSION (y registrar su huella nueva) lo para el CI. En produccion, entrada_reglamento
guarda (CODIGO_VERSION, 'codigo') con UNIQUE: la misma etiqueta con otra huella no emite nada.
"""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
from typing import Any

from app.entradas import reglamento as R

RAIZ = Path(__file__).resolve().parents[2]
REGISTRO = RAIZ / "config" / "entradas" / "codigo.json"
FUENTES = (
    "app/entradas/motor.py",
    "app/entradas/insumos.py",
    "app/entradas/registro.py",
    "app/entradas/servicio.py",
)
REUTILIZADAS = ("_barrier_candidates", "_barrier_zones", "number")


def piezas() -> dict[str, str]:
    from app import interpretation
    from app.datos import ohlcv

    partes = {
        ruta: hashlib.sha256((RAIZ / ruta).read_bytes()).hexdigest() for ruta in FUENTES
    }
    for nombre in REUTILIZADAS:
        fuente = inspect.getsource(getattr(interpretation, nombre)).encode("utf-8")
        partes[f"app/interpretation.py:{nombre}"] = hashlib.sha256(fuente).hexdigest()
    for nombre in ("BARRIER_PIVOT_WIDTH", "BARRIER_LOOKBACK_SESSIONS"):
        partes[f"app/interpretation.py:{nombre}"] = repr(getattr(interpretation, nombre))
    # La regla que dice que vela esta entera: el SQL que manda insumos.barras, no el fichero (ahi estan tambien las escrituras).
    regla = "".join(ohlcv.finales("$1", intervalo, "$5") for intervalo in ohlcv.DURACION)
    partes["app/datos/ohlcv.py:finales"] = hashlib.sha256(regla.encode("utf-8")).hexdigest()
    return partes


def contenido() -> dict[str, Any]:
    return {"piezas": piezas()}


def huella_codigo() -> str:
    return R.huella(contenido())


def registradas(ruta: str | Path | None = None) -> dict[str, str]:
    """{version del codigo: huella} de config/entradas/codigo.json."""
    datos = json.loads(Path(ruta or REGISTRO).read_text(encoding="utf-8"))
    return dict(datos["versiones"])
