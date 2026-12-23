"""T53-B y T53-C · GET /api/colas y GET /api/excursion: cuánto se mueve el precio con la volatilidad prevista, y cuánto suele ir en
contra una entrada. La cuenta, en app/colas.py (pura); aquí, el pronóstico de hoy, el perfil horario, el tercil y las 3 últimas horas.

El pronóstico es el de GET /api/volatilidad, y sin él no hay cifra: se da su mismo motivo. Nunca se usa el de ayer. Todo sale de datos
cerrados: el pronóstico, de los días anteriores a hoy; el perfil, de los 90 anteriores; las 3 horas, hasta la última en punto; la
tabla, de 2021-2023.

/api/excursion contesta a dos preguntas distintas -una entrada que hoy cumple una edad, o una que se abre ahora- y quien pregunta dice
cuál: sin eso no se elige por él."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app import colas as c
from app import volatilidad as v
from app.datos import colas as datos
from app.rutas import volatilidad as pronostico
from app.rutas.comun import _utc_iso, rechaza_parametros_desconocidos, validate_symbol

router = APIRouter()

FUENTE = "movimientos de las velas de 1 min del perpetuo de Binance en 2021-2023, por la σ prevista para hoy; etiquetas medidas en 2024-01..2025-06"
NOTA = ("A 1 y 4 horas, desde el comienzo de la hora en curso; a 1 día, el día entero que empezó a las 18:00 (CDMX), no las próximas 24 h. Cada X se "
        f"cuenta si el precio llega a alejarse eso en algún momento del plazo, hacia arriba o hacia abajo, aunque vuelva. {c.FRECUENCIA}")
NOMBRES = {"probabilidad": "de probabilidad", "movimiento": "del movimiento máximo"}


class Perfiles:
    """El perfil horario de cada moneda, que cuesta 72-81 ms y solo cambia una vez al día: se lee una vez por día UTC y versión, y quien
    lo pide mientras se lee espera a esa lectura sin ocupar una conexión. Se guarda solo si ayer tiene sus 24 horas enteras: antes
    podría faltarle una vela que aún está por llegar. Vive en el proceso y con él se pierde."""

    def __init__(self) -> None:
        self._hechos: dict[str, tuple[tuple[date, str, str], dict]] = {}
        self._en_curso: dict[tuple, asyncio.Task] = {}

    async def horas(self, pool: Any, symbol: str, dia: date) -> dict[tuple[bool, int], tuple[int, float]]:
        clave = (dia, c.VERSION, v.VERSION)
        hecho = self._hechos.get(symbol)
        if hecho is not None and hecho[0] == clave:
            return hecho[1]
        tarea = self._en_curso.get((symbol, clave))
        if tarea is None:
            tarea = self._en_curso[symbol, clave] = asyncio.create_task(self._lee(pool, symbol, clave))
            tarea.add_done_callback(lambda t: (self._en_curso.pop((symbol, clave), None), t.cancelled() or t.exception()))
        return await asyncio.shield(tarea)  # que se vaya quien la pidió primero no deja sin perfil a los demás

    async def _lee(self, pool: Any, symbol: str, clave: tuple[date, str, str]) -> dict[tuple[bool, int], tuple[int, float]]:
        async with pool.acquire() as conn:
            horas, de_ayer = await datos.horas(conn, symbol, clave[0])
        if de_ayer == 24:
            self._hechos[symbol] = (clave, horas)
        return horas


PERFILES = Perfiles()


def _tabla() -> tuple[dict[str, Any] | None, str | None]:
    """(la tabla, por qué no vale). La que se hizo para otra σ no vale: su cola saldría mal."""
    try:
        t = c.tabla()
    except ValueError as exc:
        return None, f"sin dato: la tabla de colas no se puede leer ({exc})"
    if t["sigma_version"] != v.VERSION:
        return None, f"sin dato: {t['version']} se hizo para la σ {t['sigma_version']} y el pronóstico que se sirve es {v.VERSION}"
    return t, None


def _desde(sigmas: list[tuple[date, float]], limites: list[float], hoy: date) -> tuple[date | None, bool]:
    """(el primer día seguido en el tercil de hoy, si puede venir de antes porque falta el pronóstico anterior)."""
    dia, de_hoy = None, None
    for n, (d, s) in enumerate(sigmas):
        t = c.tercil(s, limites)
        if d != hoy - timedelta(days=n):
            return dia, True
        de_hoy = de_hoy or t
        if t != de_hoy:
            return dia, False
        dia = d
    return dia, True


def _ritmo(cierres: list[float], sigma: float | None, perfil: c.Perfil | None, hora: datetime) -> dict[str, Any]:
    """Lo que se han movido las 3 últimas horas cerradas contra lo previsto para ellas, o por qué no se sabe."""
    minutos = 60 * c.HORAS_RITMO
    r, motivo = None, None
    if sigma is None:
        motivo = "sin dato: no hay volatilidad prevista con la que comparar"
    elif len(cierres) != minutos + 1:
        motivo = f"sin dato: hay {len(cierres)} de las {minutos + 1} velas de 1 min de las 3 últimas horas y la anterior"
    elif perfil is None:
        motivo = "sin dato: no hay perfil horario con el que comparar"
    else:
        r = c.cociente(c.varianza(cierres), sigma, perfil, hora)
    return {"desde": _utc_iso(hora - timedelta(minutes=minutos)), "hasta": _utc_iso(hora), "cociente": r, "grupo": None if r is None else c.RITMOS[c.grupo_cociente(r)],
            "velas": len(cierres), "motivo": motivo, "fuente": "velas de 1 min del perpetuo de Binance (ohlcv), en retornos de 5 min, contra la σ prevista"}


async def _hoy(pool: Any, symbol: str, ahora: datetime) -> tuple[dict[str, Any], dict[str, Any] | None, c.Hoy]:
    """(la cabecera de la respuesta, la tabla de la moneda, lo que se sabe hoy). Sin σ, su motivo va en los dos sitios."""
    hora = ahora.replace(minute=0, second=0, microsecond=0)
    tabla, motivo = _tabla()
    async with pool.acquire() as conn:
        p = await pronostico._activo(conn, symbol, ahora)
        sigmas = await datos.sigmas(conn, symbol, v.VERSION, ahora.date(), ahora)
        cierres = await datos.cierres(conn, symbol, hora, 60 * c.HORAS_RITMO + 1)
    a = None if tabla is None else tabla["activos"].get(p["activo"])
    if tabla is not None and a is None:
        motivo = f"sin dato: {tabla['version']} no tiene {p['activo']}"
    motivo = motivo or p["motivo"]
    sigma = None if motivo or p["sigma_pct"] is None else p["sigma_pct"]["1d"] / 100
    cabeza: dict[str, Any] = {
        "symbol": symbol, "activo": p["activo"], "as_of": _utc_iso(ahora), "hora": _utc_iso(ahora.replace(minute=0, second=0, microsecond=0)),
        "dia": p["dia"], "estado": "sin dato" if sigma is None else "ok", "motivo": motivo,
        "sigma_d_pct": None if sigma is None else 100 * sigma, "sigma_version": p["version"], "sigma_escrita": p["escrito"], "sigma_tarde": p["tarde"],
        "tercil": None, "tercil_desde": None, "tercil_desde_antes": None, "tercil_limites": None,
        "medicion": c.MEDICION, "version": tabla and tabla["version"], "fuente": FUENTE,
    }
    horas = {} if sigma is None else await PERFILES.horas(pool, symbol, ahora.date())
    perfil, enteras = c.perfil(horas), sum(n for n, _ in horas.values())
    sin_perfil = None if perfil is not None or sigma is None else (
        f"sin dato: el perfil horario pide {c.PERFIL_MIN[0]} horas enteras por hora laborable y {c.PERFIL_MIN[1]} por hora de fin de semana en los "
        f"{c.PERFIL_DIAS} días anteriores; hay {enteras} de {24 * c.PERFIL_DIAS} en total")
    ritmo = _ritmo(cierres, sigma, perfil, hora)
    cabeza |= {
        "sigma_prevista": None if sigma is None else c.prevista(datetime.fromisoformat(p["escrito"]), ahora),
        "ultimas_horas": ritmo,
        "perfil": None if sigma is None else {
            "dias": c.PERFIL_DIAS, "desde": str(ahora.date() - timedelta(days=c.PERFIL_DIAS)), "hasta": str(ahora.date() - timedelta(days=1)),
            "horas_enteras": enteras, "horas": 24 * c.PERFIL_DIAS, "motivo": sin_perfil, "fuente": "velas de 5 min del perpetuo de Binance (ohlcv)"}}
    if sigma is not None and a is not None:
        limites = a["terciles"]["limites"]
        dia, antes = _desde(sigmas, limites, ahora.date())
        cabeza |= {"tercil": c.tercil(sigma, limites), "tercil_desde": None if dia is None else str(dia), "tercil_desde_antes": antes,
                   "tercil_limites": {"pct": [100 * x for x in limites], "desde": a["terciles"]["desde"], "hasta": a["terciles"]["hasta"], "n": a["terciles"]["n"]}}
    return cabeza, a, c.Hoy(p["activo"], sigma, perfil, hora, ritmo["cociente"], cabeza["sigma_prevista"] or "",
                            tabla["avisa"] if tabla else {}, motivo, sin_perfil)


@router.get("/api/colas")
async def colas(request: Request, symbol: str) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol",))
    symbol, ahora = validate_symbol(symbol), datetime.now(UTC)
    cabeza, a, hoy = await _hoy(request.app.state.pool, symbol, ahora)
    if a is None:
        return {**cabeza, "medido": None, "horizontes": [], "maximo": [], "nota": NOTA}
    return {
        **cabeza, "medido": c.que_es_medido(c.tabla()["medidas"], NOMBRES),
        "horizontes": [{**f, "desde": _utc_iso(f["desde"]), "hasta": _utc_iso(f["hasta"])} for f in c.horizontes(a, hoy)],
        "maximo": c.maximo(a, hoy),
        "nota": NOTA,
    }


@router.get("/api/excursion")
async def excursion(
    request: Request, symbol: str, lado: str, horas: Annotated[float, Query(gt=0, allow_inf_nan=False)], pregunta: str | None = None,
    contra_pct: Annotated[float | None, Query(gt=0, le=100, allow_inf_nan=False)] = None,
) -> dict[str, Any]:
    rechaza_parametros_desconocidos(request, ("symbol", "lado", "horas", "pregunta", "contra_pct"))
    symbol, ahora = validate_symbol(symbol), datetime.now(UTC)
    if lado not in c.LADOS:
        raise HTTPException(status_code=422, detail=f"lado: uno de {', '.join(c.LADOS)}")
    elige = HTTPException(status_code=422, detail="pregunta: son dos cuentas distintas, hay que decir cuál. " + "; ".join(
        f"{k} = {que}" for k, que in c.PREGUNTAS.items()))
    if pregunta is None:  # en su propia línea: de aquí lee K20 que es obligatoria (harness/checks/K20-rellena.py)
        raise elige
    if pregunta not in c.PREGUNTAS:
        raise elige
    cabeza, a, hoy = await _hoy(request.app.state.pool, symbol, ahora)
    cuales, fuera = c.edades(horas)
    if hoy.sigma_d is None or a is None:
        cuales = ()
    elif fuera is not None:
        cabeza |= {"estado": "sin dato", "motivo": fuera}
    aviso = None if len(cuales) < 2 else (f"a {horas:g} horas no se ha medido: van las dos edades de alrededor, {cuales[0]} y {cuales[1]} horas, sin interpolar"
                                          ).replace(".", ",")
    desde = c.entrada(pregunta, ahora, horas) if cuales else hoy.hora
    filas = [c.a_su_edad(a, hoy, pregunta, lado, h, desde, contra_pct) for h in cuales] if a is not None else []
    return {**cabeza, "medido": None if a is None else c.que_es_medido(c.tabla()["medidas"], {"contra": "del recorrido en contra"}),
            "pregunta": pregunta, "que_pregunta": c.PREGUNTAS[pregunta], "lado": lado, "horas": horas, "contra_pct": contra_pct,
            "edades_medidas_h": list(c.EDADES_H), "aviso": aviso, "edades": [{**f, "entrada": _utc_iso(f["entrada"])} for f in filas], "nota": c.SIMULADAS}
