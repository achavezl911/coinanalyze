"""UN SOLO CORTE PARA TODA LA RESPUESTA (E6, L28): lo que se responde a un corte T no cambia con dato posterior a T.

Para CADA ruta que acepta `hasta` o `as_of` -la lista sale de la app; una ruta nueva sin su peticion aqui cae- y para
CADA lectora publica de app/scalp_logic.py con `as_of`:
  1. se siembra lo conocido en T, en todas las tablas (tests/corte_unico_siembra.py), y se pregunta con corte T;
  2. se siembra lo que solo existe despues de T, en todas las tablas que la respuesta leyo (se mira en pg_locks, no en
     una lista a mano: una tabla leida sin siembra cae);
  3. se vuelve a preguntar lo mismo: el cuerpo tiene que ser IDENTICO, salvo los campos de RELOJ, uno a uno y con motivo.
Que la prueba muerde: con un corte posterior la respuesta SI cambia, y una fuga plantada sale.

CONOCIDOS_*: lo que hoy falla y no se arregla aqui, con sus cortes, sus campos y su causa. Solo puede encoger: un campo
que no este en la lista cae, y uno de la lista que ya no falla tambien, para que se quite.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
import httpx
import pytest
from conftest import _borra, _con_base, _copia
from corte_unico_siembra import ACTIVO, PERP, PISADAS, SEMBRADAS, siembra
from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder

from app import api, scalp_logic

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
from contrato_rutas import _parametros, rutas_montadas  # noqa: E402

A = "/" + "api" + "/"  # partido: un camino entero escrito en tests/ contaria como consumidor de la ruta en ARQUITECTURA/
CORTE = ("hasta", "as_of")

# --------------------------------------------------------------------------------------------------- los cortes
NY = ZoneInfo("America/New_York")


def _ahora() -> datetime:
    return datetime.now(UTC)


def _limite_ny(horas_utc: int) -> datetime:
    """Las 09:30 de Nueva York (el limite de sesion) del dia mas reciente, hace al menos 10, con ese desfase de UTC:
    -5 el horario de invierno (14:30Z), -4 el de verano (13:30Z)."""
    dia = _ahora().astimezone(NY).replace(hour=9, minute=30, second=0, microsecond=0) - timedelta(days=10)
    while dia.utcoffset() != timedelta(hours=horas_utc):
        dia -= timedelta(days=1)
    return (dia - timedelta(days=3)).astimezone(UTC)


def _cierre() -> datetime:
    """El cierre de la vela de 4 h de las 16:00Z (y de todas las menores) de hace dos o tres dias: lo que se siembra
    despues tambien es pasado."""
    return (_ahora() - timedelta(hours=68)).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=20)


SEGUNDO = timedelta(seconds=1)
CORTES = {
    "cierre": _cierre,
    "cierre_menos_1s": lambda: _cierre() - SEGUNDO,
    "cierre_mas_1s": lambda: _cierre() + SEGUNDO,
    "minuto_suelto": lambda: _cierre() + timedelta(minutes=2),  # cierra una vela de 1 min dentro de una de 5
    "ny_invierno": lambda: _limite_ny(-5),
    "ny_invierno_menos_1s": lambda: _limite_ny(-5) - SEGUNDO,
    "ny_verano": lambda: _limite_ny(-4),
    "ny_verano_mas_1s": lambda: _limite_ny(-4) + SEGUNDO,
}
TODOS = frozenset(CORTES)
SUELTOS = frozenset(c for c in CORTES if c.endswith("1s"))  # 1 s antes o despues de un borde
A_MINUTO = TODOS - SUELTOS
CON_CUBO_5S = A_MINUTO | {c for c in CORTES if c.endswith("mas_1s")}  # con un cubo de 5 s abierto en el corte


# --------------------------------------------------------------------------------------------------- las peticiones
def P(horas: float, rejilla_min: int = 0, estado: int = 200, **q: Any) -> SimpleNamespace:
    """desde = T - horas. rejilla_min: la ruta solo admite cortes en ese borde (0: cualquiera); fuera, 422."""
    return SimpleNamespace(horas=horas, rejilla=rejilla_min, estado=estado, q=q)


BTC = {"symbol": ACTIVO}
PETICIONES: dict[str, list[SimpleNamespace]] = {
    "daily": [P(0, estado=400, corte="as_of", **BTC)],  # rechaza el corte: no reconstruye el pasado y lo dice
    "delta-profile": [P(2400, interval="4hour", **BTC), P(6, interval="5min", **BTC)],
    "entradas": [P(24)],
    "flow/spot-vs-perp": [P(2400, interval="4hour", **BTC), P(2400, interval="daily", **BTC)],
    "libro/cobertura": [P(4, **BTC)],
    "libro/fotos": [P(1, cada=60, **BTC)],
    "libro/honda": [P(4, **BTC)],
    "libro/mapa": [P(1, 1, marco="1m", **BTC)],
    "orderflow/cobertura": [P(4, 1, **BTC)],
    "orderflow/footprint": [P(1, 1, marco="1m", **BTC), P(1, 1, marco="1m", paso="auto", **BTC),
                            P(4, 60, marco="1h", **BTC), P(4, 60, marco="1h", paso="auto", **BTC)],
    "orderflow/grandes": [P(4, 1, **BTC)],
    "orderflow/grandes-capa": [P(2, 1, marco="1m", **BTC), P(4, 60, marco="1h", **BTC)],
    "orderflow/grandes-zona": [P(4, 60, **BTC)],
    "orderflow/indicadores": [P(1, 1, marco="1m", **BTC)],
    "orderflow/ordenes": [P(1, **BTC)],
    "orderflow/perfil": [P(4, 1, **BTC)],
    "orderflow/sesiones": [P(4, 1, **BTC)],
    "orderflow/tpo": [P(4, 1, **BTC)],
    "orderflow/vwap": [P(1, 1, marco="1m", **BTC)],
    "rango/estructura": [P(4, **BTC)],
    "zone/analysis": [P(2400, low=94_000, high=106_000, **BTC)],
}
FLUJO_RT = "futures_trades_realtime"
VENTANAS = [("1m", 60), ("15m", 900), ("1h", 3600)]
# lectora publica de app/scalp_logic.py con as_of -> sus argumentos ademas de (conn, symbol)
LECTORAS: dict[str, dict[str, Any]] = {
    "cross_asset": {}, "cvd_matrix": {}, "delta_matrix": {"windows": VENTANAS}, "feed_quality_view": {},
    "futures_flow_windows": {"windows": VENTANAS}, "horizon_structure": {}, "load_baselines": {}, "macro_context": {},
    "market_impact": {}, "market_structure": {},
    "max_internal_gap": {"table": FLUJO_RT, "exchange": "combined", "seconds": 900}, "passive_flow": {},
    "scalp_absorption": {}, "scalp_context": {}, "spot_con_guarda": {"symbol": ACTIVO, "windows": VENTANAS},
    "spot_flow_windows": {"symbol": ACTIVO, "windows": VENTANAS}, "structure_detail": {}, "swing_score": {},
    "trend_matrix": {}, "volume_profile": {},
}

# ------------------------------------------------------------------------------- lo que puede cambiar, y lo que falla
# campo (nombre de la hoja) -> por que lo mueve el reloj de la maquina y no el dato
RELOJ = {
    "as_of": "el instante en que se contesto (sella_respuesta, _orderflow, estructura_de_rango, entradas)",
    "edad_s": "ahora menos el ultimo dato de la ventana",
    "generated_at": "el instante en que se armo la vista de calidad (feed_quality)",
}
ECO = {"desde", "hasta", "parametros", "ventana_servida", "ventana"}  # repiten lo pedido: que cambien no prueba nada
# tablas de configuracion: sin instante, nada que sembrar despues de T
SIN_INSTANTE = {"orderflow_paso": "el paso base de cada activo", "symbols": "el catalogo de simbolos"}

Fallos = dict[str, list[tuple[frozenset[str], frozenset[str], str]]]


def F(cortes: frozenset[str] | set[str], campos: str, causa: str) -> tuple[frozenset[str], frozenset[str], str]:
    return frozenset(cortes), frozenset(campos.split()), causa


UMBRAL_HASTA = ("orderflow_umbral.hasta se escribe al llegar el U siguiente (app/orderflow_lectura.py _umbral_json): el "
                "pasado se sirve con un fin que en T no existia")
CUBO_5S = ("Z3-27: los cubos de 5 s de *_trades_realtime entran con ts <= corte aunque su ultimo suceso (last_event_ms) "
           "sea posterior")
MINUTO_AGG = ("los minutos de *_trades_agg entran con ts <= corte aunque cierren despues (mismo arreglo que Z3-27, en las "
              "mismas consultas: _flow_windows y _cvd_src)")
CONOCIDOS_RUTAS: Fallos = {
    "entradas": [F(TODOS, "cuentas generador papel por_lado reglamento resultados",
                   "app/entradas/ruta.py: el rango solo acota la lista de la ventana; vivos, cuentas, latidos, papel y el "
                   "resultado de cada plan son el estado de AHORA")],
    "libro/cobertura": [
        F(SUELTOS, "venues[].filas venues[].fotos venues[].segundos",
          "app/libro_lectura.py: la ruta admite un corte a mitad de minuto y suma entero ese minuto (ts < hasta)"),
        F({"ny_invierno_menos_1s"}, "venues[].huecos_declarados[]",
          "un hueco abierto en T no esta en data_gap hasta que acaba (aqui, a las 14:30:00): se declara despues")],
    "orderflow/grandes-capa": [
        F(A_MINUTO, "umbrales[].hasta", UMBRAL_HASTA),
        F(A_MINUTO - {"cierre"}, "fuentes[] ultimo_dato",
          "app/orderflow_lectura.py _fuentes: la hora abierta en T sale de la cinta y, cuando se marca despues, de "
          "orderflow_orden; mismas celdas, otra procedencia")],
    "orderflow/grandes-zona": [
        F({"cierre"}, "umbrales[].hasta", UMBRAL_HASTA),
        F({"cierre"}, "ultima_hora", "app/orderflow_lectura.py: es la ultima hora marcada de todo el activo, no la de "
                                     "la ventana pedida")],
    "orderflow/indicadores": [
        F({"minuto_suelto"}, " ".join(f"series.{x}.cubos[]" for x in (
            "funding", "funding_predicho", "largos_cortos", "liquidaciones", "oi_binance", "oi_bybit")),
          "Z4-06: el cubo de 5 min que contiene el corte se sirve entero (app/orderflow_lectura.py, inicios[-1] + cubo)"),
        F(A_MINUTO, "liquidaciones_barrido.hasta", "el latido del barrido es una sola fila que se pisa: dice hasta donde "
                                                   "certifica AHORA, no lo que certificaba en T")],
    "rango/estructura": [
        F(SUELTOS | {"minuto_suelto"}, "pruebas ventana",
          "Z3-22: app/rango.py _ventana toma toda vela con ts < corte aunque cierre despues (1 min y 5 min)"),
        F(SUELTOS, "veredicto", "Z3-22: el veredicto sale de esas mismas cifras")],
}
CONOCIDOS_LECTORAS: Fallos = {
    "cvd_matrix": [F(TODOS, "windows", f"{CUBO_5S}; y {MINUTO_AGG}")],
    "delta_matrix": [F(CON_CUBO_5S, " ".join(f"[].{m}_{x}" for m in ("fut", "spot") for x in (
        "delta", "imbalance", "net_rate_usd_per_min", "trades", "volume")) + " [].fut_delta_ratio [].fut_delta_context.band"
        " [].fut_delta_context.robust_z [].futures_end_gap_seconds [].spot_end_gap_seconds", CUBO_5S)],
    "feed_quality_view": [F(CON_CUBO_5S, "metrics[].latency_seconds metrics[].value", f"por delta_matrix. {CUBO_5S}")],
    "futures_flow_windows": [F(TODOS, "1m 15m 1h", f"{MINUTO_AGG}; y {CUBO_5S}")],
    "market_structure": [F(CON_CUBO_5S, "layers[].components.cvd15m layers[].components.cvd1h layers[].bias layers[].votes_up",
                           f"por _cvd_fut_window. {CUBO_5S}")],
    "passive_flow": [F(CON_CUBO_5S, " ".join(f"horizons.{h}.{x}" for h in ("15m", "1h", "4h", "8h") for x in (
        "absorbed_usd_per_pct", "directional_ratio", "fut_delta_usd", "spot_delta_usd"))
        + " horizons.15m.absorption horizons.15m.flow_state horizons.1h.flow_state", CUBO_5S)],
    "scalp_absorption": [F(CON_CUBO_5S, "[].absorption [].context.band [].context.robust_z [].coverage [].delta_ratio"
                           " [].fut_delta [].fut_volume [].price_move_pct [].score", CUBO_5S)],
    "scalp_context": [F(TODOS, " ".join(f"liq_{v}_{x}" for v in ("binance", "bybit") for x in (
        "healthy_since", "status", "updated_at")),
        "market_feed_health guarda una sola fila por feed, que se pisa: el estado del socket en T no se conserva")],
    "spot_con_guarda": [F(TODOS, "1m 15m 1h", f"por _flow_windows. {MINUTO_AGG}; y {CUBO_5S}")],
    "spot_flow_windows": [F(TODOS, "1m 15m 1h", f"{MINUTO_AGG}; y {CUBO_5S}")],
    "trend_matrix": [F(CON_CUBO_5S, " ".join(f"timeframes.{h}.{m}_delta_usd" for h in ("15m", "1h", "4h", "8h")
                                             for m in ("fut", "spot")) + " " + " ".join(
        f"timeframes.{h}.{x}" for h in ("15m", "1h") for x in ("bias", "flow_state", "votes_down", "votes_up")), CUBO_5S)],
}
# (corte, campo) conocidos por nombre. SOLO BAJA: al arreglar uno se quita de arriba y se baja aqui; subirla es anadir
# una mirada al futuro.
TOPE = {
    "entradas": 48, "libro/cobertura": 13, "orderflow/grandes-capa": 10, "orderflow/grandes-zona": 2,
    "orderflow/indicadores": 10, "rango/estructura": 14, "cvd_matrix": 8, "delta_matrix": 90, "feed_quality_view": 12,
    "futures_flow_windows": 24, "market_structure": 24, "passive_flow": 114, "scalp_absorption": 54,
    "scalp_context": 48, "spot_con_guarda": 24, "spot_flow_windows": 24, "trend_matrix": 96,
}

# --------------------------------------------------------------------------------------------------- el banco
def rutas_con_corte(app: FastAPI) -> set[str]:
    """De todas las montadas, con cualquier metodo y tambien los websocket: las que tienen un parametro de corte."""
    return {camino.removeprefix(A) for camino, ruta in rutas_montadas(app) if hasattr(ruta, "dependant")
            and any(p["alias"] in CORTE or p["nombre"] in CORTE for p in _parametros(ruta))}


def lectoras_con_corte(modulo: Any) -> set[str]:
    return {n for n, f in vars(modulo).items() if inspect.iscoroutinefunction(f) and f.__module__ == modulo.__name__
            and not n.startswith("_") and {"as_of", "symbol"} <= set(inspect.signature(f).parameters)}


def difieren(a: Any, b: Any, donde: str = "") -> set[str]:
    """Los caminos JSON en que a y b no son identicos, sin los indices de las listas."""
    if isinstance(a, dict) and isinstance(b, dict):
        return {x for k in a.keys() | b.keys() for x in (
            difieren(a[k], b[k], f"{donde}.{k}".lstrip(".")) if k in a and k in b else {f"{donde}.{k}".lstrip(".")})}
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return {donde + "[]"}
        return {x for i, j in zip(a, b, strict=True) for x in difieren(i, j, donde + "[]")}
    return set() if a == b and type(a) is type(b) else {donde}


def sin_reloj(campos: set[str]) -> set[str]:
    return {c for c in campos if c.split(".")[-1] not in RELOJ}


class PoolEspia:
    """El pool de la app sobre una sola conexion. Cada uso va en una transaccion que se deshace, y al acabar pg_locks
    dice que tablas toco: tambien las que lee una funcion SQL, que en el texto de la consulta no salen."""

    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn, self.tablas = conn, set()

    @contextlib.asynccontextmanager
    async def acquire(self):
        tr = self.conn.transaction(isolation="repeatable_read")
        await tr.start()
        try:
            yield self.conn
            self.tablas |= {f["t"] for f in await self.conn.fetch(
                """SELECT DISTINCT coalesce(p.relname, c.relname)::text AS t
                     FROM pg_locks l JOIN pg_class c ON c.oid = l.relation LEFT JOIN pg_inherits i ON i.inhrelid = c.oid
                     LEFT JOIN pg_class p ON p.oid = i.inhparent
                    WHERE l.pid = pg_backend_pid() AND l.locktype = 'relation' AND c.relkind IN ('r', 'p')
                      AND c.relnamespace = 'public'::regnamespace""")}
        finally:
            await tr.rollback()


@contextlib.asynccontextmanager
async def banco(t: datetime):
    """Una base propia con el esquema, las particiones de T y lo conocido en T."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"corte_unico_{uuid.uuid4().hex[:10]}"
    await _copia(dsn, httpx.URL(dsn).path.lstrip("/"), nombre)
    try:
        conn = await asyncpg.connect(_con_base(dsn, nombre), server_settings={"timezone": "UTC"})
        try:
            await conn.execute("SELECT ensure_temporal_partitions($1::timestamptz, 3, 2)", t)
            await siembra(conn, t, False)
            await conn.execute("ANALYZE")
            yield conn
        finally:
            await conn.close()
    finally:
        await _borra(dsn, nombre)


@contextlib.asynccontextmanager
async def cliente(pool: PoolEspia, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(api.app.state, "pool", pool, raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                 headers={"X-Internal-Token": "t"}, timeout=120) as c:
        yield c


async def pregunta(c: httpx.AsyncClient, pool: PoolEspia, ruta: str, p: SimpleNamespace, t: datetime,
                   desde: datetime | None = None) -> tuple[Any, set[str]]:
    q = {k: v for k, v in p.q.items() if k != "corte"}
    if p.q.get("corte") == "as_of":
        q["as_of"] = t.date().isoformat()
    else:
        q |= {"desde": (desde or t - timedelta(hours=p.horas)).isoformat(), "hasta": t.isoformat()}
    pool.tablas = set()
    r = await c.get(A + ruta, params=q)
    fuera = p.rejilla and (t - datetime(2000, 1, 1, tzinfo=UTC)) % timedelta(minutes=p.rejilla)
    assert r.status_code == (422 if fuera else p.estado), (ruta, q, r.status_code, r.text[:300])
    return r.json(), pool.tablas


async def mide_rutas(corte: str, monkeypatch: pytest.MonkeyPatch) -> dict[str, set[str]]:
    """Por ruta, los campos del cuerpo (sin los de reloj) que cambian al llegar lo posterior al corte."""
    t = CORTES[corte]()
    cambian: dict[str, set[str]] = {}
    async with banco(t) as conn:
        pool = PoolEspia(conn)
        async with cliente(pool, monkeypatch) as c:
            casos = [(r, i, p) for r, ps in PETICIONES.items() for i, p in enumerate(ps)]
            antes = {(r, i): await pregunta(c, pool, r, p, t) for r, i, p in casos}
            for r, i, p in casos:  # sin sembrar nada, solo se mueve el reloj
                otra, _ = await pregunta(c, pool, r, p, t)
                assert not sin_reloj(difieren(antes[r, i][0], otra)), r
            await siembra_despues(conn, t)
            for r, i, p in casos:
                despues, tablas = await pregunta(c, pool, r, p, t)
                sin_siembra = (tablas | antes[r, i][1]) - SEMBRADAS - set(SIN_INSTANTE)
                assert not sin_siembra, f"{r} lee {sorted(sin_siembra)}, que no tiene siembra"
                cambian.setdefault(r, set()).update(sin_reloj(difieren(antes[r, i][0], despues)))
                if corte == "cierre" and p.estado == 200:  # la prueba muerde: con el corte 4 h mas tarde, otra cosa
                    assert tablas, r
                    luego, _ = await pregunta(c, pool, r, p, t + timedelta(hours=4),
                                              desde=t - timedelta(hours=p.horas) if p.horas > 24 else None)
                    assert {x for x in sin_reloj(difieren(antes[r, i][0], luego)) if x.split(".")[0] not in ECO}, (
                        f"{r}: ni con otro corte cambia: no mide nada")
    return cambian


async def mide_lectoras(corte: str) -> dict[str, set[str]]:
    """Lo mismo para las lectoras de app/scalp_logic.py, que no tienen ruta con corte."""
    t = CORTES[corte]()

    async def lee(nombre: str, cuando: datetime) -> tuple[Any, set[str]]:
        pool.tablas = set()
        async with pool.acquire() as con:
            r = await getattr(scalp_logic, nombre)(con, **{"symbol": PERP, "as_of": cuando, **LECTORAS[nombre]})
        return jsonable_encoder(r), pool.tablas

    cambian = {}
    async with banco(t) as conn:
        pool = PoolEspia(conn)
        antes = {n: await lee(n, t) for n in LECTORAS}
        await siembra_despues(conn, t)
        for n in LECTORAS:
            despues, tablas = await lee(n, t)
            sin_siembra = (tablas | antes[n][1]) - SEMBRADAS - set(SIN_INSTANTE)
            assert not sin_siembra, f"{n} lee {sorted(sin_siembra)}, que no tiene siembra"
            cambian[n] = sin_reloj(difieren(antes[n][0], despues))
            if corte == "cierre":
                luego, _ = await lee(n, t + timedelta(hours=26))
                assert sin_reloj(difieren(antes[n][0], luego)), f"{n}: ni con otro corte cambia: no mide nada"
    return cambian


async def siembra_despues(conn: asyncpg.Connection, t: datetime) -> None:
    """Lo posterior a T, y que de verdad ha entrado en todas las tablas."""
    filas = {x: await conn.fetchval(f"SELECT count(*) FROM {x}") for x in SEMBRADAS - PISADAS}
    await siembra(conn, t, True)
    quietas = [x for x, n in filas.items() if await conn.fetchval(f"SELECT count(*) FROM {x}") <= n]
    assert not quietas, f"sin dato posterior a T: {quietas}"


def juzga(corte: str, cambian: dict[str, set[str]], conocidos: Fallos) -> list[str]:
    """Lo que hay que decir de los campos que han cambiado: los que sobran y los conocidos que ya no fallan. Un campo de
    CONOCIDOS_* cubre lo que cuelga de el (`papel` cubre `papel.v2.n`)."""
    dice = []
    for nombre, campos in cambian.items():
        esperados = {c for cortes, cs, _ in conocidos.get(nombre, []) if corte in cortes for c in cs}
        sobran = {c for c in campos if not any(c == e or c.startswith((e + ".", e + "[")) for e in esperados)}
        faltan = {e for e in esperados if not any(c == e or c.startswith((e + ".", e + "[")) for c in campos)}
        if sobran:
            dice.append(f"{nombre} [{corte}] cambia con dato posterior al corte: {sorted(sobran)}")
        if faltan:
            dice.append(f"{nombre} [{corte}] ya no falla en {sorted(faltan)}: quitalo de CONOCIDOS")
    return dice


# --------------------------------------------------------------------------------------------------- las pruebas
def test_a_cada_ruta_y_cada_lectora_con_corte_tiene_su_peticion():
    assert rutas_con_corte(api.app) == set(PETICIONES), "una ruta con hasta/as_of sin su siembra (o al reves)"
    assert lectoras_con_corte(scalp_logic) == set(LECTORAS), "una lectora con as_of sin sus argumentos (o al reves)"
    assert set(CONOCIDOS_RUTAS) <= set(PETICIONES) and set(CONOCIDOS_LECTORAS) <= set(LECTORAS)


def test_b_una_ruta_nueva_con_corte_y_sin_peticion_cae():
    nueva = FastAPI()

    @nueva.get(A + "nueva")
    async def _nueva(symbol: str, hasta: str | None = None) -> dict[str, str]:
        return {}

    @nueva.post(A + "nueva-por-post")
    async def _por_post(as_of: str) -> dict[str, str]:
        return {}

    @nueva.get(A + "sin-corte")
    async def _sin_corte(symbol: str) -> dict[str, str]:
        return {}

    assert rutas_con_corte(nueva) - set(PETICIONES) == {"nueva", "nueva-por-post"}


@pytest.mark.parametrize("corte", CORTES)
def test_c_ninguna_ruta_ve_lo_posterior_a_su_corte(corte, monkeypatch):
    dice = juzga(corte, asyncio.run(mide_rutas(corte, monkeypatch)), CONOCIDOS_RUTAS)
    assert not dice, "\n".join(dice)


@pytest.mark.parametrize("corte", CORTES)
def test_d_ninguna_lectora_ve_lo_posterior_a_su_corte(corte):
    dice = juzga(corte, asyncio.run(mide_lectoras(corte)), CONOCIDOS_LECTORAS)
    assert not dice, "\n".join(dice)


def test_e_una_fuga_plantada_sale(monkeypatch):
    """La misma ruta con una lectura que mira 4 h de mas: el cuerpo cambia al llegar lo posterior."""
    from app.rutas import estructura

    t, real = CORTES["cierre"](), estructura.delta_profile

    async def con_fuga(conn, symbol, interval, days, price, a, b):
        return await real(conn, symbol, interval, days, price, a, b + timedelta(hours=4))

    async def corre() -> list[set[str]]:
        async with banco(t) as conn:
            pool = PoolEspia(conn)
            async with cliente(pool, monkeypatch) as c:
                vistos = []
                p = PETICIONES["delta-profile"][0]
                antes, _ = await pregunta(c, pool, "delta-profile", p, t)
                monkeypatch.setattr(estructura, "delta_profile", con_fuga)
                antes_fuga, _ = await pregunta(c, pool, "delta-profile", p, t)
                await siembra(conn, t, True)
                vistos.append(difieren(antes_fuga, (await pregunta(c, pool, "delta-profile", p, t))[0]))
                monkeypatch.setattr(estructura, "delta_profile", real)
                vistos.append(difieren(antes, (await pregunta(c, pool, "delta-profile", p, t))[0]))
                return vistos

    con, sin = asyncio.run(corre())
    assert {"total_volume_usd", "net_delta_usd"} <= con and not sin


def test_f_una_tabla_leida_sin_siembra_cae(monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "SEMBRADAS", SEMBRADAS - {"ohlcv"})
    monkeypatch.setattr(sys.modules[__name__], "PETICIONES", {"delta-profile": PETICIONES["delta-profile"]})
    with pytest.raises(AssertionError, match="ohlcv.*no tiene siembra"):
        asyncio.run(mide_rutas("cierre", monkeypatch))


def test_g_un_campo_nuevo_cae_y_uno_conocido_que_ya_no_falla_tambien():
    conocidos: Fallos = {"r": [F({"c"}, "papel[].n x", "causa")]}
    assert juzga("c", {"r": {"papel[].n.usd", "x"}}, conocidos) == []
    assert "cambia con dato posterior al corte: ['papel[].nuevo']" in juzga("c", {"r": {"papel[].n", "x", "papel[].nuevo"}}, conocidos)[0]
    assert "ya no falla en ['x']" in juzga("c", {"r": {"papel[].n"}}, conocidos)[0]
    assert len(juzga("otro", {"r": {"x"}}, conocidos)) == 1  # conocido en un corte no es conocido en los demas


def test_h_la_lista_de_conocidos_solo_encoge():
    cuenta: dict[str, int] = {}
    for conocidos in (CONOCIDOS_RUTAS, CONOCIDOS_LECTORAS):
        for nombre, casos in conocidos.items():
            for cortes, campos, causa in casos:
                assert cortes and cortes <= TODOS and campos and len(causa) > 40, nombre
                cuenta[nombre] = cuenta.get(nombre, 0) + len(cortes) * len(campos)
    assert cuenta == TOPE, "solo puede bajar"
    assert all(len(motivo) > 10 for motivo in (*RELOJ.values(), *SIN_INSTANTE.values()))
