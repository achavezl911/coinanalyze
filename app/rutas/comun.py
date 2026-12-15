"""Lo que comparten app/api.py y las rutas de app/rutas/ (fase 2, PR 25 · T16b): el simbolo, las filas, el
enmascarado de huecos, el formato UTC, el rechazo de lo desconocido y la llamada comun del orderflow."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from fastapi import HTTPException, Request

from app import orderflow_lectura
from app.config import SUPPORTED_SYMBOLS, get_settings
from app.data_gaps import GapRequirement, blocking_requirement_keys

SETTINGS = get_settings()


def validate_symbol(symbol: str) -> str:
    if symbol not in SETTINGS.SYMBOLS or symbol not in SUPPORTED_SYMBOLS:
        raise HTTPException(status_code=404, detail="Unknown symbol")
    return symbol


def records(rows: list[asyncpg.Record]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


async def mask_gapped_series_rows(
    conn: asyncpg.Connection,
    rows: list[dict[str, Any]],
    *,
    bucket: timedelta,
    feed: str,
    exchanges: tuple[str, ...],
    market: str,
    symbol: str,
    value_keys: tuple[str, ...] = (),
    cumulative_keys: tuple[str, ...] = (),
    row_window: Callable[[dict[str, Any]], tuple[datetime, datetime] | None] | None = None,
) -> None:
    """Expose gap buckets as null and never continue an incomplete cumulative value.

    ``row_window`` resolves each row's real window when it is not ``[bucket, bucket+size)``.
    /api/daily lo necesita: su fila NO es un dia UTC sino una sesion de Nueva York, de
    09:30 a 09:30 ET (app/metrics.py:31), que ademas no siempre dura 24 h por los cambios
    de horario. Enmascararla con medianoche UTC y un tamano fijo taparia el DIA
    EQUIVOCADO, que es peor que no enmascarar: pondria a null un dia sano y dejaria
    intacto el roto.
    """
    indexed_starts: list[tuple[int, datetime, datetime]] = []
    for index, row in enumerate(rows):
        if row_window is not None:
            ventana = row_window(row)
            if ventana is None:
                continue
            inicio, fin = ventana
        else:
            candidato = row.get("bucket")
            if not isinstance(candidato, datetime):
                continue
            inicio, fin = candidato, candidato + bucket
        indexed_starts.append((index, inicio, fin))
    if not indexed_starts:
        return
    source_window_start = min(inicio for _, inicio, _ in indexed_starts)
    requirements: list[GapRequirement] = []
    for index, inicio, fin in indexed_starts:
        for exchange in exchanges:
            requirements.append(
                GapRequirement(
                    f"value:{index}",
                    feed,
                    exchange,
                    market,
                    symbol,
                    inicio,
                    fin,
                )
            )
            if cumulative_keys:
                requirements.append(
                    GapRequirement(
                        f"cumulative:{index}",
                        feed,
                        exchange,
                        market,
                        symbol,
                        source_window_start,
                        fin,
                    )
                )
    blocked = await blocking_requirement_keys(conn, requirements)
    blocked_values = {
        int(key.removeprefix("value:")) for key in blocked if key.startswith("value:")
    }
    blocked_cumulative = {
        int(key.removeprefix("cumulative:"))
        for key in blocked
        if key.startswith("cumulative:")
    }
    for index in blocked_values:
        row = rows[index]
        for value_key in value_keys:
            row[value_key] = None
    for index in blocked_cumulative:
        row = rows[index]
        for cumulative_key in cumulative_keys:
            row[cumulative_key] = None


# --- EL HUECO SE DECLARA, NO SE ADIVINA ------------------------------------------
# K02 puso a null lo que no se sabe. Un null es honrado pero es MUDO: no dice de cuando
# a cuando, ni si volvera, ni quien lo apunto. Y hay una perdida que el null ni siquiera
# puede ensenar, medida en 140 el 2026-08-25: en /api/ohlcv de BTC con interval=1hour,
# las 15:00 del 2026-08-14 traen 60 barras, las 16:00 traen 47, las 18:00 traen 47, las
# 19:00 traen 60 y LAS 17:00 NO APARECEN. La serie salta de 16 a 18 sin una fila que
# poner a null, asi que el panel dibuja una linea continua sobre una hora que no existe.
# Lo unico que lo destapa es comparar los buckets servidos contra los esperados.
#
# Asi que la respuesta lleva dos bloques, y son dos preguntas distintas:
#   coverage.served_window  cuantos buckets deberia haber en la ventana que te sirvo y
#                           cuantos hay. Aqui sale el bucket AUSENTE.
#   data_gaps               que ventanas estan declaradas como hueco, con su estado y
#                           quien las apunto. Aqui sale el POR QUE.
# El sistema ya sabia las dos cosas: data_gap las tiene desde el ingest. K03 no detecta
# nada nuevo; deja de esconderlo.
GAP_STATUS_NO_DATA = "no_data"
GAP_STATUS_CLEAN = "clean"
GAP_STATUS_DECLARED = "declared"


def _utc_iso(value: datetime | None) -> str | None:
    """El ledger no filtra la zona horaria del servidor: siempre UTC y siempre con Z."""
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def rechaza_parametros_desconocidos(request: Request, conocidos: tuple[str, ...]) -> None:
    """Un filtro que nadie reconoce no puede parecer un filtro que se honra.

    FastAPI ignora en silencio lo que no declara, asi que ?hour=15 se cae por el desague
    y la ruta devuelve OTRA ventana sin decir nada. Lo unico que salvaba al llamante era
    leerse el since/until que la respuesta declara. Aqui se le dice.
    """
    sobran = sorted(set(request.query_params) - set(conocidos))
    if sobran:
        raise HTTPException(
            status_code=422,
            detail=f"parametros no reconocidos: {', '.join(sobran)}. Admitidos: {', '.join(conocidos)}",
        )


# OF-1 · EL DATO DEL ORDER-FLOW (campana 140). La logica vive en app/orderflow_lectura.py; aqui solo se rechaza lo
# que no se reconoce y un parametro imposible se traduce a 422 con su motivo, nunca a un recorte en silencio.
async def _orderflow(
    request: Request, conocidos: tuple[str, ...], lectura: Callable[..., Any], **parametros: Any
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, conocidos)
    try:
        async with request.app.state.pool.acquire() as conn:
            respuesta = await lectura(conn, **parametros)
    except orderflow_lectura.Peticion as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**respuesta, "as_of": _utc_iso(datetime.now(UTC))}
