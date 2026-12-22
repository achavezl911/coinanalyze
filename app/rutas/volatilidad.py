"""T24-A · GET /api/volatilidad[?symbol=BTC]: la σ de hoy a 1, 3 y 9 días, con qué se hizo, qué dio el estudio y qué da en vivo.

Solo lee lo que escribió la pasada diaria (app/volatilidad_pasada.py); aquí no se pronostica. Es una medida de amplitud:
no dice hacia dónde. Sin pronóstico de hoy, `sigma_pct` es null y `motivo` dice por qué; nunca se sirve el de ayer."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg
from fastapi import APIRouter, Request

from app import volatilidad as v
from app.config import WS_SYMBOL_MAP
from app.datos import volatilidad as datos
from app.rutas.comun import SETTINGS, _utc_iso, rechaza_parametros_desconocidos, validate_symbol

router = APIRouter()

NOTA = ("1 día es el día UTC en curso, de 00:00Z a 24:00Z, no las próximas 24 h; 3 y 9 días lo incluyen. σ = raíz de la suma "
        "de las varianzas pronosticadas de esos días. QLIKE: error del pronóstico de varianza de 1 día; menos es mejor.")


def _entrada(retornos: Sequence[int], dia: date) -> dict[str, Any]:
    completos = sum(n == v.RETORNOS_DIA for n in retornos)
    usados = sum(n >= v.REGLA.retornos_min for n in retornos)
    return {
        "desde": str(dia - timedelta(days=v.HISTORIA)), "hasta": str(dia - timedelta(days=1)), "dias": v.HISTORIA,
        "completos": completos, "cortos_escalados": usados - completos, "sin_usar": v.HISTORIA - usados,
        "texto": f"{completos} de {v.HISTORIA} días completos",
        "regla": f"un día cuenta desde {v.REGLA.retornos_min} de {v.RETORNOS_DIA} retornos de 5 min, escalado; hacen falta "
                 f"{v.REGLA.dias_min} de {v.HISTORIA} días, y ayer siempre",
    }


def _por_que_no(hay_coeficientes: bool, retornos: Sequence[int], ahora: datetime) -> str:
    ayer = ahora.date() - timedelta(days=1)
    if not hay_coeficientes:
        return f"sin dato: {v.VERSION} no tiene coeficientes de este activo"
    if retornos[-1] == 0:
        if ahora < v.medianoche(ahora.date()) + v.PLAZO:
            return f"sin dato: la pasada de las 00:00Z aún no ha cerrado el {ayer}"
        return f"sin dato: el {ayer} no tiene varianza guardada (sin velas de 5 min, o la pasada diaria no ha corrido)"
    if retornos[-1] < v.REGLA.retornos_min:
        return f"sin dato: el {ayer} tiene {retornos[-1]} de {v.RETORNOS_DIA} retornos; hacen falta {v.REGLA.retornos_min}"
    usados = sum(n >= v.REGLA.retornos_min for n in retornos)
    if usados < v.REGLA.dias_min:
        return f"sin dato: {usados} de los {v.HISTORIA} días anteriores cuentan; hacen falta {v.REGLA.dias_min}"
    return "sin dato: los días están y la pasada diaria aún no ha escrito el pronóstico de hoy"


def _en_vivo(filas: Sequence[Any]) -> dict[str, Any]:
    qlike = {m: sum(v.qlike(f["varianza"], f[m]) for f in filas) / len(filas) for m in v.VERSIONES} if filas else None
    return {**v.calibracion(len(filas)), "qlike": qlike, "desde": str(filas[0]["dia"]) if filas else None,
            "hasta": str(filas[-1]["dia"]) if filas else None,
            "fuente": "pronósticos escritos antes de las 00:30Z de su día contra la varianza de ese día con sus 288 retornos"}


async def _activo(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> dict[str, Any]:
    hoy = ahora.date()
    doc = v.coeficientes()
    coef = doc["activos"].get(WS_SYMBOL_MAP[symbol])
    p = await datos.del_dia(conn, symbol, hoy, v.VERSION)
    if p is not None:
        retornos = list(p["entrada_retornos"])
    else:
        n = {f["dia"]: f["retornos"] for f in await datos.entrada(conn, symbol, hoy)}
        retornos = [n.get(hoy - timedelta(days=k), 0) for k in range(v.HISTORIA, 0, -1)]
    return {
        "symbol": symbol, "activo": WS_SYMBOL_MAP[symbol], "dia": str(hoy),
        "estado": "sin dato" if p is None else "ok",
        "motivo": _por_que_no(coef is not None, retornos, ahora) if p is None else None,
        "sigma_pct": None if p is None else {f"{h}d": 100 * v.sigma(p["f"], h) for h in v.HORIZONTES},
        "escrito": None if p is None else _utc_iso(p["escrito"]),
        "tarde": None if p is None else p["tarde"],
        "version": v.VERSION,
        "entrada": _entrada(retornos, hoy),
        "estudio": None if coef is None else {**coef["estudio"], "ajuste": coef["ajuste"], "fuente": doc["fuente_estudio"]["ruta"]},
        "en_vivo": _en_vivo(await datos.puntuables(conn, symbol, hoy, v.VERSIONES)),
    }


@router.get("/api/volatilidad")
async def volatilidad(request: Request, symbol: str | None = None) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol",))
    symbols = [validate_symbol(symbol)] if symbol is not None else list(SETTINGS.SYMBOLS)
    ahora = datetime.now(UTC)
    async with request.app.state.pool.acquire() as conn:
        activos = [await _activo(conn, s, ahora) for s in symbols]
    return {"as_of": _utc_iso(ahora), "dia_utc": str(ahora.date()), "nota": NOTA,
            "fuente": "velas de 5 min del perpetuo de Binance (ohlcv)", "activos": activos}
