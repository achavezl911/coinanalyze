"""LOS RESULTADOS, GUARDADOS Y SERVIDOS (campana 139, C2).

resolutor.py decide como acabo un plan; este modulo le da lo que necesita de la base (las velas de 1 min de su
simbolo en su vida, los cobros de funding y los huecos de data_gap sin resolver) y GUARDA lo FINAL en
entrada_resultado, solo-anadir: el resultado de un DISPARADO tiene que poder leerse y auditarse cuando sus
velas ya se hayan podado. Lo provisional no se guarda: se recalcula en cada peticion con las velas que haya,
asi que un DISPARADO que ya acabo no se sirve VIVO en ninguna respuesta posterior a la llegada de la vela que
lo acaba.

QUIEN GUARDA. Quien sirve (ruta.py, vista.py) guarda lo FINAL que calcula, y la API lo hace ademas en
segundo plano (app/api.py, cada RESULTADOS_CADA_S) para que se guarde aunque nadie mire. Dos escritores no
se pisan: la clave es (registro_id, resolutor) y se inserta con ON CONFLICT DO NOTHING; y la base rechaza
una fila no asentada (EN003).

LO QUE NO SE GUARDA, Y NO TUMBA A NADIE (campana 139, remate 3). guardar() no lanza con ninguna forma de
resultado que resolver() de: lo que no se guarda lo devuelve como False, sin escribir. No se guarda lo que no
es FINAL, ni lo que no tiene salida, ni el FINAL SIN HORA de asentamiento. Ese ultimo es el plan sin stop, T1 o
nivel (convencion «plan»): entrada_resultado.asentado_en es NOT NULL y no se le inventa una hora. No depende de
ninguna vela, asi que se recalcula en cada peticion y sale siempre igual. Solo una SOMBRA llega asi (la del
barrido emparejado), y el bucle de la API la vuelve a mirar en cada vuelta sin guardarla.

EL BARRIDO EMPAREJADO (hipotesis de v2, descriptivo fijado ANTES de su registro): para cada DISPARADO de v2
que toca su stop, la SOMBRA de v1 del MISMO episodio -misma clave, mismo inicio de episodio y misma vela,
P136-10- y si su plan (mismo T1, stop con cascada) habria cruzado T1. Se sirve plan a plan: no es una
prueba, y con n < 30 no lleva ningun «n de m».
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from app.data_gaps import BLOCKING_GAP_STATUSES
from app.entradas import reglamento as R
from app.entradas import resolutor as RES

RESULTADOS_CADA_S = 300
CONVENCIONES_DOC = {"version": RES.RESOLUTOR_VERSION, "convenciones": RES.CONVENCIONES}
BARRIDO = {"version": "v2", "contra": "v1", "salidas": (RES.STOP, RES.MISMA_VELA)}
_CINCO = timedelta(minutes=5)

_VELAS = """
SELECT ts, open, high, low, close FROM ohlcv
WHERE symbol = $1 AND interval = '1min' AND ts >= $2 AND ts <= $3
ORDER BY ts
"""
_FUNDING = """
SELECT ts, fr_high, fr_low FROM funding_rate
WHERE symbol = $1 AND interval = '5min' AND ts = ANY($2::timestamptz[])
"""
_HUECOS = """
SELECT start_ts, end_ts FROM data_gap
WHERE feed = 'ohlcv_1min' AND exchange = 'binance' AND market = 'perpetual' AND symbol = $1
  AND status = ANY($4::text[]) AND start_ts < $3 AND end_ts > $2
"""
_GUARDADOS = """
SELECT registro_id, resultado::text AS resultado FROM entrada_resultado
WHERE registro_id = ANY($1::bigint[]) AND resolutor = $2
"""
_GUARDA = """
INSERT INTO entrada_resultado (registro_id, resolutor, huella_convenciones, hipotetico, salida, instante,
                               asentado_en, huella_resultado, resultado, convenciones)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::json, $10::json)
ON CONFLICT (registro_id, resolutor) DO NOTHING
"""
_SIN_GUARDAR = """
SELECT *, foto::text AS foto FROM entrada_registro r
WHERE estado = 'DISPARADO' AND NOT EXISTS (
    SELECT 1 FROM entrada_resultado x WHERE x.registro_id = r.registro_id AND x.resolutor = $1)
ORDER BY registro_id LIMIT $2
"""
_PAREJA = """
SELECT *, foto::text AS foto FROM entrada_registro
WHERE version = $1 AND estado = 'SOMBRA' AND symbol = $2 AND familia = $3 AND perfil = $4 AND lado = $5
  AND clave = $6 AND inicio_episodio = $7 AND vela_cierre = $8
ORDER BY registro_id LIMIT 1
"""
CUENTAS_SQL = """
SELECT g.familia, g.perfil, g.lado, g.version, count(*)::int AS resueltos,
       count(*) FILTER (WHERE x.salida = 'sin_entrada')::int AS sin_entrada,
       count(*) FILTER (WHERE x.salida = 'no_evaluable')::int AS no_evaluables
FROM entrada_resultado x JOIN entrada_registro g USING (registro_id)
WHERE NOT x.hipotetico AND g.estado = 'DISPARADO' AND x.resolutor = $1
GROUP BY 1, 2, 3, 4
"""


async def resolver_fila(conn, fila: dict[str, Any], ahora: datetime, cerradas: bool = False) -> dict[str, Any]:
    """El resultado de una fila con lo que la base tiene AHORA. Un DISPARADO lleva sus cobros de funding; el
    hipotetico de una SOMBRA, ninguno. `cerradas`: solo con las velas que en `ahora` ya habian cerrado."""
    desde, hasta = RES.ventana(fila)
    velas = [dict(v) for v in await conn.fetch(
        _VELAS, fila["symbol"], desde, min(hasta, ahora - RES.MINUTO) if cerradas else hasta)]
    funding = None
    if fila["estado"] == "DISPARADO":
        cobros = RES.cobros_funding(RES.entrada_t(fila), hasta)
        filas = await conn.fetch(_FUNDING, fila["symbol"], [c - _CINCO for c in cobros]) if cobros else []
        funding = {f["ts"] + _CINCO: {"fr_high": f["fr_high"], "fr_low": f["fr_low"]} for f in filas}
    huecos = [(h["start_ts"], h["end_ts"]) for h in await conn.fetch(
        _HUECOS, fila["symbol"], desde, hasta + RES.MINUTO, sorted(BLOCKING_GAP_STATUSES))]
    return RES.resolver(fila, velas, ahora, funding, huecos)


async def guardar(conn, resultado: dict[str, Any]) -> bool:
    """Guarda un resultado FINAL con su hora de asentamiento. False, sin escribir, si no es de los que se guardan
    (no FINAL, sin salida, o FINAL sin hora: ver el docstring del modulo) o si ya habia uno de esta version (gana
    el primero)."""
    if resultado.get("firmeza") != RES.FINAL or resultado.get("salida") is None or not resultado.get("asentado_en"):
        return False
    texto = R.canonico(resultado)
    hecho = await conn.execute(
        _GUARDA, resultado["registro_id"], resultado["resolutor"], resultado["huella_convenciones"],
        resultado["hipotetico"], resultado["salida"],
        RES._t(resultado["instante"]) if resultado["instante"] else None, RES._t(resultado["asentado_en"]),
        R.huella(resultado), texto, R.canonico(CONVENCIONES_DOC))
    return hecho.endswith(" 1")


async def _con_foto(conn, fila: dict[str, Any]) -> dict[str, Any]:
    """Una fila sin su foto (ruta._DISPARADOS): solo se lee la de lo que se resuelve."""
    return fila if "foto" in fila else {**fila, "foto": await conn.fetchval(
        "SELECT foto::text FROM entrada_registro WHERE registro_id = $1", fila["registro_id"])}


async def al_corte(conn, fila: dict[str, Any], r: dict[str, Any], hasta: datetime) -> dict[str, Any]:
    """`r`, el resultado que `fila` tiene ahora, sin lo que paso despues de `hasta`: solo cuenta la salida cuyo minuto
    habia CERRADO en `hasta` (instante + 1 min <= hasta); el que acabo despues sale como estaba, abierto o esperando.
    Si todas las velas que uso habian cerrado en `hasta` va tal cual, tambien su firmeza de ahora; si no, se resuelve otra
    vez con las cerradas. No se guarda."""
    corte = hasta - RES.MINUTO  # la ultima vela de 1 min cerrada en `hasta` empieza como tarde aqui
    # asentado_en = el cierre de la ultima vela que uso + ASENTAMIENTO; lo que cerro la gracia (NO EVALUABLE, o un T1 con T2 y
    # T3 sin saber: lleva sabido_hasta) se decidio en el, y antes no se sabia
    espera = RES.ASENTAMIENTO if r["instante"] and not r["sabido_hasta"] else timedelta(0)
    if r["asentado_en"] and RES._t(r["asentado_en"]) - espera <= hasta:
        return await _a_mercado_al_corte(conn, fila, r, hasta) if r["salida"] == RES.LIMITE_NO_LLENADA else r
    entonces = await resolver_fila(conn, await _con_foto(conn, fila), corte)
    parado = entonces["sabido_hasta"]
    if entonces["salida"] or not parado or RES._t(parado) > corte or parado == r["sabido_hasta"]:
        return entonces
    # Se paro en una vela que `r` si vio: ya se podo (HARD_DATA_RETENTION_DAYS) y no se puede rehacer. El T1 que ya se
    # sabia en `hasta` no se pierde (sin los T2 y T3 cruzados despues) y su motivo es el de entonces: el seguimiento iba por
    # la primera vela que faltaba. Si no habia salida, se dice.
    if r["instante"] and RES._t(r["instante"]) <= corte:
        luego = {k: {**r[k], "cruzado": None, "instante": None} for k in ("t2", "t3")
                 if r[k] and not (r[k]["instante"] and RES._t(r[k]["instante"]) <= corte)}
        falta = corte.replace(second=0, microsecond=0) + RES.MINUTO  # la primera vela que en `hasta` no habia cerrado
        falta = RES.iso(min(falta, RES._t(r["sabido_hasta"])) if r["sabido_hasta"] else falta)
        return {**r, "firmeza": RES.PROVISIONAL, "asentado_en": None, "sabido_hasta": falta,
                "motivo": f"T2 y T3 se siguen hasta el fin del plan: falta la vela de las {falta}", **luego}
    return {**entonces, "motivo": f"a las {RES.iso(hasta)} no se le conocia salida; las velas de 1 min con que rehacerlo ya "
            "no estan en la base"}


async def _a_mercado_al_corte(conn, fila: dict[str, Any], r: dict[str, Any], hasta: datetime) -> dict[str, Any]:
    """SLCR-N1: la limite no se lleno, y eso ya se sabia en `hasta`; su hipotetico a mercado sigue despues con su propia vida y
    puede no haber acabado, o no estar asentado. Va como estaba en `hasta`: con las velas cerradas y el reloj ahi."""
    fila = await _con_foto(conn, fila)
    entonces = await resolver_fila(conn, fila, hasta, cerradas=True)
    h = r["a_favor"]["hipotetico_a_mercado"]
    if entonces["salida"] == r["salida"]:
        antes = entonces["a_favor"]["hipotetico_a_mercado"]
    elif hasta >= RES.ventana(fila)[1] + RES.MINUTO + RES.ASENTAMIENTO:  # velas podadas, pero el plan entero ya estaba asentado
        return r
    else:  # velas podadas: de la salida guardada, solo la que ya se sabia
        antes = {**(h if h["instante"] and RES._t(h["instante"]) + RES.MINUTO <= hasta else dict.fromkeys(h)), "firmeza": RES.PROVISIONAL}
    return r if antes["firmeza"] == RES.FINAL else {**r, "a_favor": {**r["a_favor"], "hipotetico_a_mercado": antes}}


async def de_filas(conn, filas: list[dict[str, Any]], ahora: datetime, guarda: bool = True,
                   hasta: datetime | None = None) -> dict[int, dict]:
    """El resultado de cada fila: el GUARDADO de esta version si lo hay; si no, se resuelve ahora y se guarda lo
    que guardar() guarda (lo FINAL con hora). Lo demas se devuelve sin guardar. Con `hasta`, se devuelve el que tenia
    en ese instante (al_corte); lo que se guarda no cambia."""
    ya = {f["registro_id"]: json.loads(f["resultado"]) for f in await conn.fetch(
        _GUARDADOS, [f["registro_id"] for f in filas], RES.RESOLUTOR_VERSION)}
    salida: dict[int, dict] = {}
    for f in filas:
        r = ya.get(f["registro_id"])
        if r is None:
            r = await resolver_fila(conn, await _con_foto(conn, f), ahora)
            if guarda:
                await guardar(conn, r)
        if hasta is not None:
            r = await al_corte(conn, f, r, hasta)
        salida[f["registro_id"]] = r
    return salida


async def barrido(conn, disparados: list[dict[str, Any]], resultados: dict[int, dict],
                  ahora: datetime, guarda: bool = True, hasta: datetime | None = None) -> list[dict[str, Any]]:
    """El barrido emparejado de los DISPARADOS de BARRIDO['version'] que tocaron su stop, plan a plan. Con `hasta`, su
    pareja tambien se lee como estaba en ese instante (de_filas)."""
    lista = []
    for f in sorted(disparados, key=lambda x: x["registro_id"]):
        r = resultados.get(f["registro_id"]) or {}
        if f["version"] != BARRIDO["version"] or r.get("salida") not in BARRIDO["salidas"]:
            continue
        par = await conn.fetchrow(_PAREJA, BARRIDO["contra"], f["symbol"], f["familia"], f["perfil"], f["lado"],
                                  f["clave"], f["inicio_episodio"], f["vela_cierre"])
        item = {"registro_id": f["registro_id"], "symbol": f["symbol"], "vela_cierre": RES.iso(f["vela_cierre"]),
                "salida": r["salida"], "pareja": None,
                "motivo": f"{BARRIDO['contra']} no tiene una SOMBRA del mismo episodio en esa vela (sus episodios "
                "pueden ir desfasados, P136-10)"}
        if par is not None:
            h = (await de_filas(conn, [dict(par)], ahora, guarda, hasta))[par["registro_id"]]
            # de una pareja NO EVALUABLE (sin T1, sin stop o sin nivel, o un minuto que falto) no se sabe si T1 llego antes
            no_se_sabe = h["salida"] in (None, RES.NO_EVALUABLE)
            item["pareja"] = {"registro_id": par["registro_id"], "salida_hipotetica": h["salida"],
                              "instante": h["instante"], "firmeza": h["firmeza"],
                              "t1_antes_que_el_stop": None if no_se_sabe else h["salida"] == RES.OBJETIVO}
            item["motivo"] = (f"su SOMBRA de {BARRIDO['contra']} no es evaluable: {h.get('motivo')}"
                              if h["salida"] == RES.NO_EVALUABLE else None)
        lista.append(item)
    return lista


_PAREJA_SIN_GUARDAR = """
SELECT d.*, d.foto::text AS foto FROM entrada_registro d
JOIN entrada_resultado x ON x.registro_id = d.registro_id AND x.resolutor = $1
WHERE d.version = $2 AND d.estado = 'DISPARADO' AND x.salida = ANY($3::text[]) AND EXISTS (
    SELECT 1 FROM entrada_registro p
    WHERE p.version = $4 AND p.estado = 'SOMBRA' AND p.symbol = d.symbol AND p.familia = d.familia
      AND p.perfil = d.perfil AND p.lado = d.lado AND p.clave = d.clave AND p.inicio_episodio = d.inicio_episodio
      AND p.vela_cierre = d.vela_cierre AND NOT EXISTS (
          SELECT 1 FROM entrada_resultado y WHERE y.registro_id = p.registro_id AND y.resolutor = $1))
ORDER BY d.registro_id LIMIT $5
"""


async def asentar_pendientes(conn, limite: int = 200) -> dict[str, int]:
    """Lo que la API hace en segundo plano: resolver los DISPARADOS sin resultado FINAL guardado de esta version
    y guardar lo que ya es final; y lo mismo con la SOMBRA del barrido emparejado de los que ya lo tienen."""
    ahora = await conn.fetchval("SELECT clock_timestamp()")
    filas = [dict(f) for f in await conn.fetch(_SIN_GUARDAR, RES.RESOLUTOR_VERSION, limite)]
    filas += [dict(f) for f in await conn.fetch(
        _PAREJA_SIN_GUARDAR, RES.RESOLUTOR_VERSION, BARRIDO["version"], list(BARRIDO["salidas"]),
        BARRIDO["contra"], limite)]
    resultados = await de_filas(conn, filas, ahora)
    await barrido(conn, filas, resultados, ahora)
    return {"mirados": len(filas), "finales": sum(r["firmeza"] == RES.FINAL for r in resultados.values())}
