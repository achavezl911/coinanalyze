"""Solo para las pruebas (se carga con PYTHONPATH): comun.py apunta a los ficheros inventados de CRUDO y no a /datos. Los bytes del estudio no cambian."""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path


class _Comun(importlib.abc.MetaPathFinder):
    def find_spec(self, nombre, ruta, destino=None):
        if nombre != "comun":
            return None
        spec = importlib.machinery.PathFinder.find_spec(nombre, ruta)
        ejecuta = spec.loader.exec_module

        def con_rutas(m):
            ejecuta(m)
            d = Path(os.environ["CRUDO"])
            m.V2, m.VISION, m.OFICIAL = d / "v2", d / "vision", d / "oficiales"
        spec.loader.exec_module = con_rutas
        return spec


if os.environ.get("CRUDO"):
    sys.meta_path.insert(0, _Comun())
