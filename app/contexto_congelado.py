"""T56-B · lo medido en el estudio y congelado: config/contexto/<version>.json, que escribe scripts/contexto_congela.py. Aquí solo se lee."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CARPETA = Path(__file__).resolve().parents[1] / "config/contexto"
PERFIL, CORRELACION = "perfil-hora-1", "correlacion-1"


@lru_cache(maxsize=4)
def congelado(version: str, carpeta: Path = CARPETA) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads((carpeta / f"{version}.json").read_text(encoding="utf-8"))
    if doc.get("version") != version:
        raise ValueError(f"{version}.json dice ser {doc.get('version')}")
    return doc
