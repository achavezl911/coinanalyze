"""T51 · EL CIERRE DE UNA OPERACION: que salio, contado una vez, mientras las velas de 1 min aun estan (14 dias).

  neto_pb   el resultado de la bolsa (closed-pnl, con sus comisiones; el funding va aparte) entre el nominal de entrada de
            sus ordenes de cierre: en una entrada ampliada, su entrada media
  r         ese resultado entre lo que se perdia al stop de la primera lectura, con comisiones (app/bot/calc.py)
  mae, mfe  lo maximo en contra y a favor desde esa entrada media, entre la sigma de un dia del contexto. Solo cuentan las
            velas ENTERAS entre abrir y cerrar: las de los minutos de los bordes mezclan precios de fuera. Con velas que
            faltan son «al menos» y minutos_sin_dato dice cuantas; sin ninguna, no hay cifra.
  control   la misma operacion -moneda, lado y duracion- desde cada una de las 12 marcas de 5 min de la MISMA hora en que se
            abrio, con la apertura de su vela y la comision de los dos lados: la rejilla a las mismas horas, no la media del
            mercado. Se guarda aqui porque las velas se borran; hay que esperar a que acabe su ultima marca.

Con la apertura sin saber (app/registro/apertura.py) quedan el resultado y el motivo; duracion, mae, mfe y control, sin dato.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from app.bot.calc import TAKER, perdida_al_stop
from app.registro.contexto import MINUTO, NO_VISTA, finito, iso, lee, moneda, partes, utc

VERSION = "cierre-1"
MOTIVOS = ("stop", "objetivo", "liquidacion", "otro", "sin_dato")
ESPERA_VELAS = timedelta(hours=24)  # si faltan velas, lo que se espera a que se repongan antes de contarlas como hueco
LISTAS = timedelta(seconds=90)  # la ultima vela que hace falta, cerrada y ya escrita
MARCAS = 12  # de 5 min: una hora de rejilla
CERCA = 0.001  # la salida a 10 pb o menos del stop (o pasado) se cuenta como stop; igual el objetivo

ORDENES_SQL = """
SELECT orden, cantidad, entrada, salida, cerrada, detalle->>'execType' AS tipo
  FROM bot_operacion WHERE orden = ANY($1::text[]) ORDER BY cerrada, orden"""
VELAS_SQL = """
SELECT count(*) AS n, max(high) AS alto, min(low) AS bajo FROM ohlcv
 WHERE symbol = $1 AND interval = '1min' AND ts >= $2 AND ts < $3"""
STOP_SQL = """
SELECT detalle->>'stopLoss' AS stop FROM bot_crudo
 WHERE tipo = 'posicion' AND symbol = $1 AND detalle->>'side' = $2 AND detalle->>'size' <> '0'
   AND ts >= $3::timestamptz - interval '10 seconds' AND ts <= $4
 ORDER BY ts DESC LIMIT 1"""
# el objetivo de la lectura con que se evaluo: solo para el motivo de la salida cuando el plan de la entrada no se sabe
OBJETIVO_SQL = """
SELECT detalle->'posicion'->>'objetivo' FROM bot_evaluacion
 WHERE tipo = 'veredicto' AND posicion = $1 AND detalle->>'motivo' LIKE 'posicion nueva%' ORDER BY ts LIMIT 1"""
CONTROL_SQL = """
SELECT ts, open FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts = ANY($2::timestamptz[])"""


def dura(abierta: datetime, cerrada: datetime) -> tuple[float, int]:
    """(segundos, minutos de la operacion simulada del control). Los dos relojes de la bolsa difieren hasta 8 s (vidas.py, S1)."""
    s = max((cerrada - abierta).total_seconds(), 0.0)
    return s, max(round(s / 60), 1)


def lista_en(abierta: datetime, cerrada: datetime, conocida: bool) -> datetime:
    """Desde cuando se puede apuntar un cierre: acabada la ultima marca de su control, si la apertura se sabe."""
    if not conocida:
        return cerrada + LISTAS
    acaba = abierta.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=5 * (MARCAS - 1) + dura(abierta, cerrada)[1] + 1)
    return max(cerrada, acaba) + LISTAS


def enteros(abierta: datetime, cerrada: datetime) -> tuple[datetime, datetime, int]:
    """[desde, hasta) y cuantos minutos ENTEROS caben entre abrir y cerrar."""
    desde = abierta.replace(second=0, microsecond=0)
    desde += MINUTO if desde < abierta else timedelta(0)
    hasta = cerrada.replace(second=0, microsecond=0)
    return desde, hasta, max(int((hasta - desde) / MINUTO), 0)


def recorrido(entrada: float, lado: int, alto: float, bajo: float) -> tuple[float, float]:
    """(maximo en contra, maximo a favor) en pb de la entrada, nunca negativos."""
    sube, baja = (alto - entrada) / entrada * 1e4, (entrada - bajo) / entrada * 1e4
    contra, favor = (baja, sube) if lado > 0 else (sube, baja)
    return max(contra, 0.0), max(favor, 0.0)


def como_salio(lado: int, tipos: list, salida: float | None, stop: float | None, objetivo: float | None) -> str:
    """El motivo, deducido: la bolsa solo dice la liquidacion (execType BustTrade); el resto, por el precio de la ultima salida
    contra el ultimo stop leido y el objetivo de la entrada."""
    if "BustTrade" in tipos:
        return "liquidacion"
    if salida is None:
        return "sin_dato"
    if stop is not None and lado * (salida - stop) <= CERCA * stop:
        return "stop"
    if objetivo is not None and lado * (salida - objetivo) >= -CERCA * objetivo:
        return "objetivo"
    return "otro"


async def _control(conn: Any, simbolo: str, lado: int, abierta: datetime, minutos: int) -> dict:
    hora = abierta.replace(minute=0, second=0, microsecond=0)
    marcas = [(m, m + minutos * MINUTO) for m in (hora + 5 * k * MINUTO for k in range(MARCAS))]
    abre = {f["ts"]: f["open"] for f in await conn.fetch(CONTROL_SQL, simbolo, sorted({x for m in marcas for x in m}))}
    netos = [1e4 * (lado * (abre[b] / abre[a] - 1) - 2 * TAKER) for a, b in marcas if a in abre and b in abre]
    c = {"fuente": "ohlcv 1min: la misma operación desde las 12 marcas de 5 min de esa hora, menos 11 pb de comisión",
         "hora": iso(hora), "n": len(netos), "minutos": minutos, "neto_pb": None}
    return c | ({"neto_pb": round(math.fsum(netos) / len(netos), 4)} if netos else {"motivo": "sin velas en esas marcas"})


async def calcula(conn: Any, posicion: str, ordenes: list[str], pnl: float | None, nota: str | None, datos: dict,
                  ahora: datetime, abierta: datetime | None = None, conocida: bool = True) -> dict | None:
    """La fila de operacion_cierre de una vida, o None si todavia no toca (la rejilla no ha acabado, o faltan velas y aun
    pueden reponerse). `datos`: su contexto ya guardado; `abierta` y `conocida`, las de app/registro/apertura.py."""
    par, lado, ms = partes(posicion)
    abierta, mercado, sin = abierta or utc(ms), moneda(par), {}
    del_plan, sigma = lee(datos, "plan"), lee(datos, "sigma_d")
    filas = await conn.fetch(ORDENES_SQL, ordenes)
    fila = {"cerrada": None, "neto_pb": None, "r": None, "mae_sigmas": None, "mfe_sigmas": None, "duracion_min": None,
            "motivo": "sin_dato", "minutos_sin_dato": None}
    detalle: dict = {"ordenes": len(ordenes), "sin": sin,
                     "fuente": "bot_operacion (closed-pnl), ohlcv 1min y el contexto de la entrada"}
    if nota:
        detalle["nota"] = nota
    if not filas or len(filas) != len(set(ordenes)):
        sin["cierre"] = "faltan sus filas de closed-pnl: no se sabe cuándo ni a cuánto cerró"
        return fila | {"detalle": detalle}
    cerrada = max(f["cerrada"] for f in filas)
    if ahora < lista_en(abierta, cerrada, conocida):
        return None
    pnl, plan = finito(pnl), (del_plan["valor"] if del_plan["estado"] == "ok" else None)
    cantidades, entradas = [finito(f["cantidad"]) for f in filas], [finito(f["entrada"]) for f in filas]
    nominal = None if None in cantidades + entradas else math.fsum(q * e for q, e in zip(cantidades, entradas, strict=True))
    media = nominal / math.fsum(cantidades) if nominal and nominal > 0 else None
    salida = finito(filas[-1]["salida"])
    detalle |= {"nominal_usd": nominal, "entrada_media": media, "parciales": len(filas) - 1,
                "ampliada": (max(entradas) - min(entradas) > 1e-9 * max(entradas)
                             or bool(plan) and math.fsum(cantidades) > plan["cantidad"] * (1 + 1e-6)) if media else None}
    if pnl is None:
        sin["neto_pb"] = "la bolsa no permite separar con certeza qué filas son de esta operación" if nota else "sin importe"
    elif media is None:
        sin["neto_pb"] = "sin cantidad o entrada en sus filas"
    else:
        fila["neto_pb"] = round(pnl / nominal * 1e4, 4)
    riesgo = None
    if plan is None:
        sin["r"] = del_plan["motivo"]
    elif plan["stop"] is None:
        sin["r"] = "sin stop puesto al abrir"
    elif (riesgo := perdida_al_stop(plan["cantidad"], plan["entrada"], plan["stop"], lado)) <= 0:
        sin["r"], riesgo = "el stop ya estaba en ganancia al abrir: sin riesgo", None
    elif pnl is None:
        sin["r"] = sin["neto_pb"]
    else:
        fila["r"] = round(pnl / riesgo, 4)
    detalle["perdida_stop_usd"] = riesgo
    desde, hasta, esperados = enteros(abierta, cerrada)
    duracion, minutos = dura(abierta, cerrada)
    fila |= {"cerrada": cerrada, "duracion_min": round(duracion / 60, 4) if conocida else None}
    detalle["minutos_enteros"] = esperados if conocida else None
    if not conocida:
        sin["duracion"] = sin["mae"] = NO_VISTA
        detalle["control"] = {"n": 0, "neto_pb": None, "motivo": NO_VISTA}
    elif mercado is None:
        sin["mae"] = "la base no sigue esta moneda"
        detalle["control"] = {"n": 0, "neto_pb": None, "motivo": sin["mae"]}
    else:
        v = await conn.fetchrow(VELAS_SQL, mercado[0], desde, hasta)
        faltan = max(esperados - v["n"], 0)
        if faltan and ahora < cerrada + ESPERA_VELAS:
            return None
        fila["minutos_sin_dato"] = faltan
        if not esperados:
            sin["mae"] = "no cabe ningún minuto entero entre abrir y cerrar"
        elif not v["n"]:
            sin["mae"] = "sin velas de 1 min entre abrir y cerrar"
        elif media is None:
            sin["mae"] = "sin entrada en sus filas"
        else:
            contra, favor = recorrido(media, lado, v["alto"], v["bajo"])
            detalle |= {"mae_pb": round(contra, 4), "mfe_pb": round(favor, 4), "al_menos": faltan > 0}
            if sigma["estado"] == "ok":
                detalle |= {"sigma_d_pct": sigma["valor"], "sigma_clase": sigma.get("clase")}
                fila |= {"mae_sigmas": round(contra / 100 / sigma["valor"], 6), "mfe_sigmas": round(favor / 100 / sigma["valor"], 6)}
            else:
                sin["mae"] = f"sin sigma del día: {sigma['motivo']}"
        detalle["control"] = await _control(conn, mercado[0], lado, abierta, minutos)
    leido = await conn.fetchrow(STOP_SQL, par, "Buy" if lado > 0 else "Sell", abierta, cerrada)
    # el ultimo leido manda aunque diga que ya no hay stop: uno que se quito no saco a nadie
    stop = finito(leido["stop"]) if leido else (plan or {}).get("stop")
    objetivo = plan["objetivo"] if plan else finito(await conn.fetchval(OBJETIVO_SQL, posicion))
    fila["motivo"] = como_salio(lado, [f["tipo"] for f in filas], salida, stop, objetivo)
    return fila | {"detalle": detalle}
