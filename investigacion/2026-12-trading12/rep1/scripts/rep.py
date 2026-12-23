"""REP-1: el estudio «quien empuja» (../tfluc) otra vez sobre la cinta reparada. Aqui se elige el BRAZO y se cargan sus programas SIN copiarlos.

Brazos (variable REP_BRAZO):
- antes: la cinta de antes del cambio y las reglas de entonces. Solo sirve para probar que la maquinaria es la misma.
- nuevo: la cinta reparada. Dos cambios mandados: el OI se lee en la fila que cierra y el pago de funding cuenta aunque su minuto no tenga dato.
- foto: como `nuevo` pero con el OI leido como lo leia el estudio (fila T + 4). Solo para medir aparte ese cambio.
- mes90: como `nuevo` y ademas fuera cada mes de moneda con menos del 90 % de sus minutos.

El codigo del estudio lee sus carpetas del entorno al importarse: por eso este modulo se importa SIEMPRE antes que los suyos.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

REP = Path(__file__).resolve().parents[1]
ESTUDIO = REP.parent / "tfluc"
DATOS = Path(os.environ.get("REP_DATOS", "/datos/investigacion/trading12/rep1"))
CIEGO = "2026-11-13"  # de aqui en adelante no se abre nada: la base queda vacia
MINIMO_MES = 0.9
BRAZOS = ("antes", "nuevo", "foto", "mes90")
BRAZO = os.environ.get("REP_BRAZO", "nuevo")
assert BRAZO in BRAZOS, BRAZO
CINTA = "antes" if BRAZO == "antes" else "nuevo"
VUELTA = os.environ.get("REP_VUELTA", "")  # "-2" = segunda corrida entera, para comparar bytes

SALIDA = DATOS / f"{BRAZO if BRAZO == 'mes90' else CINTA}{VUELTA}"  # mes90 deja aqui SU indicador; la base es la misma, por enlace
if BRAZO == "mes90" and not (SALIDA / "base").exists():
    SALIDA.mkdir(parents=True, exist_ok=True)
    (SALIDA / "base").symlink_to(DATOS / f"{CINTA}{VUELTA}" / "base")
os.environ["TFLU_SALIDA"] = str(SALIDA)
os.environ["TFLU_TABLAS"] = str(DATOS / f"tablas{VUELTA}" / BRAZO)
os.environ.pop("TFLU_FIN", None)  # la rejilla mide lo mismo que la del estudio: sus numeros al azar dependen de su largo
sys.path.insert(0, str(ESTUDIO / "scripts"))


def meses_flojos(ok: np.ndarray, mes: np.ndarray, desde: int = 0) -> dict[int, float]:
    """Meses (ano * 12 + mes - 1) con menos de MINIMO_MES de sus minutos validos, contando desde el minuto `desde`."""
    ok, mes = ok[desde:], mes[desde:]
    a = int(mes.min())
    f = np.bincount(mes - a, ok) / np.maximum(np.bincount(mes - a), 1)
    return {a + i: float(x) for i, x in enumerate(f) if x < MINIMO_MES}


def _mes_de_minuto(n: int) -> np.ndarray:
    import comun as C

    dia = C.mes_de(np.arange(0, n, 1440))
    return np.repeat(dia, 1440)[:n]


def instala() -> None:
    """Pone en los modulos del estudio lo que cambia en este brazo. Los ficheros de ../tfluc no se tocan."""
    import comun as C
    import empuje as E

    if BRAZO in ("nuevo", "mes90"):
        import eq
        import f as F

        def carga_cierre(s, series, hasta=None, _carga=C.carga):
            """El estudio lee `oi[T + 4]` (la foto con marca T, que se sabe en T + 5). Con la serie corrida 5 filas, esa misma linea lee
            la fila T - 1: la que cierra en T. Nada se sabe cinco minutos antes."""
            b = _carga(s, series, hasta)
            if "oi" in b:
                b["oi"] = np.r_[np.full(5, np.nan), b["oi"][:-5]]
            return b
        eq.carga = F.carga = carga_cierre
    if BRAZO == "mes90":
        import e
        import eq
        import f as F
        import r

        entera = E.series

        def series(s, hasta=None, precio="medio"):
            z = entera(s, hasta, precio)
            mes, fin = _mes_de_minuto(len(z["ok"])), C.a_minuto(CIEGO)  # el ultimo mes se juzga hasta donde llega la cinta
            z["ok"] = z["ok"] & ~np.isin(mes, list(meses_flojos(z["ok"][:fin], mes[:fin], E.DESDE)))
            return z
        for m in (E, e, eq, F, r):
            m.series = series
