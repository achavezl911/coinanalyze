"""T4 B · el guardian comun (app/guardian.py). El nucleo con el reloj plantado, sin red ni base (P7); el borde contra
un socket AF_UNIX de verdad y un bucle de verdad que se bloquea; y los seis colectores lo arrancan antes del pool."""

from __future__ import annotations

import ast
import asyncio
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.ai_context as ai_context
import app.api as api
import app.db as db
from app import guardian as g
from app.db import HEARTBEAT_MAX_AGES, INGEST_COMPONENT_MAX_AGES
from app.rutas import operacion as rutas_operacion

REPO = Path(__file__).resolve().parents[1]
T0 = 1000.0
X = {"x": 150.0}
INGEST = {"ingest:ohlcv_1m": 240.0, "ingest:metrics_5m": 480.0}

# (caso, ahora, pulso, progresos, vivos, parando, presupuesto) -> (salida, avisa)
CASOS = [
    ("todo fresco", T0 + 400, T0 + 398, {"x": T0 + 395}, X, None, None, (None, True)),
    ("pulso viejo", T0 + 361, T0 + 300, {"x": T0 + 360}, X, None, None, (71, False)),
    ("pulso justo en 60 s", T0 + 360, T0 + 300, {"x": T0 + 359}, X, None, None, (None, True)),
    ("progreso viejo", T0 + 351, T0 + 350, {"x": T0 + 200}, X, None, None, (70, False)),
    ("progreso justo en vivo_s", T0 + 350, T0 + 349, {"x": T0 + 200}, X, None, None, (None, True)),
    ("pulso y progreso viejos: manda el pulso", T0 + 400, T0 + 300, {"x": T0 + 100}, X, None, None, (71, False)),
    ("arranque lento de 200 s", T0 + 200, T0 + 198, {"x": None}, X, None, None, (None, True)),
    ("arranque de 301 s sin un ciclo", T0 + 301, T0 + 300, {"x": None}, X, None, None, (70, False)),
    ("arranque de daily: manda su vivo_s", T0 + 3000, T0 + 2999, {"daily": None}, {"daily": 3960.0}, None, None,
     (None, True)),
    ("daily sin un ciclo en 3961 s", T0 + 3961, T0 + 3960, {"daily": None}, {"daily": 3960.0}, None, None,
     (70, False)),
    ("ingest: un canal viejo basta", T0 + 900, T0 + 899, {"ingest:ohlcv_1m": T0 + 880, "ingest:metrics_5m": T0 + 419},
     INGEST, None, None, (70, False)),
    ("ingest: los dos dentro", T0 + 900, T0 + 899, {"ingest:ohlcv_1m": T0 + 880, "ingest:metrics_5m": T0 + 421},
     INGEST, None, None, (None, True)),
    ("sin canales (scalp sin simbolos)", T0 + 5000, T0 + 4999, {}, {}, None, None, (None, True)),
    ("apagando dentro del presupuesto", T0 + 430, T0 + 300, {"x": T0}, X, T0 + 400, 35.0, (None, False)),
    ("apagado que pasa del presupuesto", T0 + 436, T0 + 430, {"x": T0 + 430}, X, T0 + 400, 35.0, (1, False)),
    ("apagando sin presupuesto: lo acota systemd", T0 + 9000, T0, {"x": T0}, X, T0 + 400, None, (None, False)),
]


@pytest.mark.parametrize("caso", CASOS, ids=[c[0] for c in CASOS])
def test_a_nucleo_con_reloj_plantado(caso):
    _, ahora, pulso, progresos, vivos, parando, presupuesto, (salida, avisa) = caso
    d = g.decide(ahora, pulso, progresos, T0, vivos, parando, presupuesto)
    assert (d.salida, d.avisa) == (salida, avisa), d.motivo


def test_vivo_s_es_el_umbral_de_latido_mas_60_y_no_baja_de_dos_ciclos():
    # Remate R1 (F-2): daily y metrics_5m pasan de 3960/480 s a 2 x cadencia + 60 = 7260/660 s.
    assert {s: g.vivo_s(s) for s in ("ws", "scalp", "daily", "orderflow", "libro", "ws:0/2")} == {
        "ws": 150.0, "scalp": 150.0, "daily": 7260.0, "orderflow": 180.0, "libro": 180.0, "ws:0/2": 150.0}
    assert {c: g.vivo_s(f"ingest:{c}") for c in INGEST_COMPONENT_MAX_AGES} == {"ohlcv_1m": 240.0, "metrics_5m": 660.0}
    assert HEARTBEAT_MAX_AGES["daily"] == 3900.0 and INGEST_COMPONENT_MAX_AGES["metrics_5m"] == 420.0  # healthz igual


# --- Remate R1 · R1-2: escritor vivo que retiene frente a escritor atascado (ws: vivo_s 150, tope 1200 s)
WS, TOPE = {"ws": 150.0}, {"ws": 1200.0}
SI = g.Intento  # (cuando, base_contesta, retenido)
CASOS_R12 = [
    ("intento fresco, base contesta, retiene, dentro del tope", T0 + 600, {"ws": T0}, {"ws": SI(T0 + 598, True, True)},
     None),
    ("justo en el tope", T0 + 1200, {"ws": T0}, {"ws": SI(T0 + 1199, True, True)}, None),
    ("pasado el tope", T0 + 1201, {"ws": T0}, {"ws": SI(T0 + 1199, True, True)}, 70),
    ("sin intento: 70 a los vivo_s, como hoy", T0 + 151, {"ws": T0}, {}, 70),
    ("intento viejo (mas de vivo_s): atascado", T0 + 600, {"ws": T0}, {"ws": SI(T0 + 449, True, True)}, 70),
    ("base que no contesta: 70 a los vivo_s", T0 + 151, {"ws": T0}, {"ws": SI(T0 + 150, False, True)}, 70),
    ("nada retenido: 70 a los vivo_s", T0 + 151, {"ws": T0}, {"ws": SI(T0 + 150, True, False)}, 70),
    ("dentro de vivo_s el intento no importa", T0 + 150, {"ws": T0}, {"ws": SI(T0, False, False)}, None),
    ("arranque sin progreso, reteniendo", T0 + 900, {"ws": None}, {"ws": SI(T0 + 899, True, True)}, None),
    ("arranque sin progreso, pasado el tope", T0 + 1201, {"ws": None}, {"ws": SI(T0 + 1200, True, True)}, 70),
]


@pytest.mark.parametrize("caso", CASOS_R12, ids=[c[0] for c in CASOS_R12])
def test_r12_nucleo_retenido_con_reloj_plantado(caso):
    _, ahora, progresos, intentos, salida = caso
    d = g.decide(ahora, ahora, progresos, T0, WS, intentos=intentos, topes=TOPE)
    assert d.salida == salida, d.motivo


def test_r12_sin_tope_el_intento_no_cambia_nada():
    # ingest, daily y orderflow no retienen: sin tope declarado, un intento fresco no los salva.
    d = g.decide(T0 + 151, T0 + 151, {"ws": T0}, T0, WS, intentos={"ws": SI(T0 + 150, True, True)})
    assert d.salida == 70


def test_r12_borde_intento_y_topes_de_su_sitio(monkeypatch):
    reloj, salidas = _Reloj(T0), []
    gu = g.Guardian("ws", salir=salidas.append, reloj=reloj, notify="", topes=TOPE, entorno={})
    gu.progreso()
    for t in range(5, 1201, 5):  # un intento fallido cada 5 s con la base contestando
        reloj.t = gu.pulso = T0 + t
        gu.intento(True, True)
        assert gu.revisa().salida is None, t
    reloj.t = gu.pulso = T0 + 1205
    gu.intento(True, True)
    assert gu.revisa().salida == 70 and salidas == [70]


# --- Remate R1 · F-2 y F-3: ciclos largos (salida pegada del guion de rev2, con el vivo_s nuevo)
def _sale_en(progresos_fn, vivos, desde, hasta, inicio=0.0):
    for t in range(int(desde), int(hasta) + 1):
        d = g.decide(float(t), float(t), progresos_fn(t), inicio, vivos)
        if d.salida is not None:
            return t
    return None


@pytest.mark.parametrize("d", [10, 60, 119])
def test_f2_metrics_un_ciclo_que_falla_no_mata_antes_del_siguiente(d):
    # ciclo n en :15 confirma a 15+D; el n+1 (315) falla por la base; el n+2 arranca en 615 y confirma a 615+D.
    v = {c: g.vivo_s(c) for c in ("ingest:ohlcv_1m", "ingest:metrics_5m")}
    assert _sale_en(lambda t: {"ingest:ohlcv_1m": t, "ingest:metrics_5m": 15 + d}, v, 15 + d, 615 + d) is None


@pytest.mark.parametrize("d", [30, 300])
def test_f2_daily_un_ciclo_que_falla_no_mata_antes_del_siguiente(d):
    v = {"daily": g.vivo_s("daily")}
    assert _sale_en(lambda t: {"daily": 45 + d}, v, 45 + d, 7245 + d) is None


@pytest.mark.parametrize("d", [20, 60])
def test_f3_arranque_lento_de_200_s_no_sale_en_ninguna_de_las_300_fases(d):
    from app.ingest import seconds_until_aligned_run

    v = {"ingest:metrics_5m": g.vivo_s("ingest:metrics_5m")}
    salidas = 0
    for fase in range(300):
        inicio = 1_000_000_200.0 + fase  # el reloj de pared al arrancar el guardian
        primero = inicio + 200 + seconds_until_aligned_run(inicio + 200, 300, 15) + d
        if _sale_en(lambda t: {"ingest:metrics_5m": None}, v, inicio, primero, inicio) is not None:
            salidas += 1
    assert salidas == 0


# --- Remate R1 · F-5: el interruptor
def test_f5_interruptor_la_70_solo_se_registra_y_la_71_sigue():
    viejo = g.decide(T0 + 351, T0 + 350, {"x": T0 + 200}, T0, X, vigila_progreso=False)
    assert (viejo.salida, viejo.avisa) == (None, True) and "GUARDIAN_PROGRESO=off" in viejo.motivo
    sin_pulso = g.decide(T0 + 361, T0 + 300, {"x": T0 + 100}, T0, X, vigila_progreso=False)
    assert sin_pulso.salida == 71


def test_f5_interruptor_por_entorno_en_el_borde(tmp_path, caplog):
    ruta = str(tmp_path / "notify")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as srv:
        srv.bind(ruta)
        srv.settimeout(2)
        reloj, salidas = _Reloj(T0), []
        gu = g.Guardian("ws", salir=salidas.append, reloj=reloj, notify=ruta, entorno={"GUARDIAN_PROGRESO": "off"})
        reloj.t = gu.pulso = T0 + 5000
        assert gu.revisa().salida is None and salidas == [] and srv.recv(64) == b"WATCHDOG=1"
        assert "GUARDIAN_PROGRESO=off" in caplog.text
        reloj.t = T0 + 5061
        assert gu.revisa().salida == 71 and salidas == [71]
    assert g.Guardian("ws", notify="", entorno={"GUARDIAN_PROGRESO": "on"}).vigila_progreso
    assert g.Guardian("ws", notify="", entorno={}).vigila_progreso


# --- Remate R1 · R1-3: que es un error de BASE, con las excepciones que asyncpg construye desde el SQLSTATE
DE_BASE = ["08000", "08003", "08006", "57P01", "57P02", "57P03", "53000", "53100", "53200", "53300", "55P03", "57014",
           "40P01"]
DE_DATOS = ["22003", "22012", "22P02", "23505", "23503", "21000", "42P01", "42601", "42703"]


def _pg(sqlstate):
    import asyncpg

    return asyncpg.PostgresError.new({"C": sqlstate, "M": "x", "S": "ERROR"})


@pytest.mark.parametrize("sqlstate", DE_BASE)
def test_r13_error_de_base(sqlstate):
    assert isinstance(_pg(sqlstate), g.ERRORES_DE_BASE), type(_pg(sqlstate)).__name__


@pytest.mark.parametrize("sqlstate", DE_DATOS)
def test_r13_error_de_datos_no_es_de_base(sqlstate):
    assert not isinstance(_pg(sqlstate), g.ERRORES_DE_BASE), type(_pg(sqlstate)).__name__


def test_r13_interface_error_es_de_base():
    import asyncpg

    assert isinstance(asyncpg.InterfaceError("x"), g.ERRORES_DE_BASE)
    assert isinstance(asyncpg.exceptions.ConnectionDoesNotExistError("x"), g.ERRORES_DE_BASE)


# PR 30 (T14b) · una sola tabla de umbrales de edad (app/db.py): health() y data_confidence la leen. Los nombres nuevos se
# leen por db.<nombre> dentro de cada prueba, para que (c) corra igual sobre la base de antes del cambio.
# (a) mira TODO literal numerico de estas funciones (R1: asignado, comparado, en un dict, argumento o suelto); quality_score
# entra porque data_confidence_row la llama y su nota sale en la misma respuesta.
_FUNCIONES_SIN_EDADES = {"app/rutas/operacion.py": ("health",), "app/ai_context.py": ("data_confidence_row", "quality_score")}
_VENUES = r"\w+\.get\('(spot|futures|book)_venues_live'\) or 0"
# Lo que NO es edad, por posicion: (funciones, la expresion que contiene al literal, que es). Corta a proposito.
PERMITIDOS = (
    (("health",), r"s\.split\(':', 1\)(\[0\])?", "maxsplit 1 y parte 0: el servicio antes del primer «:»"),
    (("data_confidence_row",), r"\('8h', 28800\)", "la ventana de flujo de 8 h que se pide, no una edad maxima"),
    (("data_confidence_row", "quality_score"), _VENUES, "un contador de venues que no llega cuenta 0"),
    (("data_confidence_row", "quality_score"), rf"int\({_VENUES}\) (==|>=|<) 2", "dos venues (binance y bybit)"),
    (("quality_score",), r"score -?= \d+", "puntos de la nota: parte de 100 y resta por fallo"),
    (("quality_score",), r"max\(0, min\(100, score\)\)|min\(100, score\)", "la nota se recorta a 0..100"),
)


def _literales_no_permitidos(raiz: Path) -> tuple[list[tuple[str, object, str]], set[int]]:
    """Cada literal numerico de _FUNCIONES_SIN_EDADES que no case con PERMITIDOS, y las entradas de PERMITIDOS usadas."""
    malos, usados = [], set()
    for fichero, nombres in _FUNCIONES_SIN_EDADES.items():
        arbol = ast.parse((raiz / fichero).read_text())
        for f in (n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                  and n.name in nombres):
            padres = {hijo: n for n in ast.walk(f) for hijo in ast.iter_child_nodes(n)}
            for c in ast.walk(f):
                if not (isinstance(c, ast.Constant) and isinstance(c.value, int | float)
                        and not isinstance(c.value, bool)):
                    continue
                contexto = ast.unparse(padres[c])
                i = next((i for i, (fs, patron, _) in enumerate(PERMITIDOS)
                          if f.name in fs and re.fullmatch(patron, contexto)), None)
                if i is None:
                    malos.append((f.name, c.value, contexto))
                else:
                    usados.add(i)
    return malos, usados


# Los mutantes de la auditoria del 12-14: una edad ligada a un nombre, o metida en un dict como argumento.
MUTANTES = {
    "health_limite": ("app/rutas/operacion.py", (
        ("    required = healthz_required_max_ages()\n", "    limite = 180\n    required = healthz_required_max_ages()\n"),
        ('float(row["lag_seconds"]) > EDADES_MAX_S["metrics_snapshot"]', 'float(row["lag_seconds"]) > limite'),
    ), [("health", 180, "limite = 180")]),
    "data_confidence_tope": ("app/ai_context.py", (
        ('    snapshot_ok = snapshot_lag is not None and snapshot_lag <= EDADES_MAX_S["metrics_snapshot"]',
         "    tope = 180\n    snapshot_ok = snapshot_lag is not None and snapshot_lag <= tope"),
    ), [("data_confidence_row", 180, "tope = 180")]),
    "data_confidence_scalp_en_dict": ("app/ai_context.py", (
        ("required_heartbeat_failures(collector_heartbeats, required_heartbeats)",
         'required_heartbeat_failures(collector_heartbeats, {**required_heartbeats, "scalp": 180.0})'),
    ), [("data_confidence_row", 180.0, "{**required_heartbeats, 'scalp': 180.0}")]),
}


def test_t14b_a_health_y_data_confidence_sin_literales_de_edad(tmp_path):
    """Red secundaria: las formas que este escaner no ve (constante de modulo, f-string, PERMITIDOS) las caza (b)."""
    malos, usados = _literales_no_permitidos(REPO)
    assert malos == []
    assert usados == set(range(len(PERMITIDOS))), "una entrada de PERMITIDOS que ya no se usa sobra"
    for nombre, (fichero, cambios, cazados) in MUTANTES.items():  # sobre una copia en tmp, nunca sobre el repo
        for f in _FUNCIONES_SIN_EDADES:
            (tmp_path / nombre / f).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / nombre / f).write_text((REPO / f).read_text())
        texto = (tmp_path / nombre / fichero).read_text()
        for viejo, nuevo in cambios:
            assert texto.count(viejo) == 1, (nombre, viejo)
            texto = texto.replace(viejo, nuevo)
        (tmp_path / nombre / fichero).write_text(texto)
        assert _literales_no_permitidos(tmp_path / nombre)[0] == cazados, nombre


REQUERIDOS = ("ingest", "ingest:ohlcv_1m", "ingest:metrics_5m", "ws", "scalp", "daily", "api")


class _Conn:
    def __init__(self, lags: dict[str, float], snapshot_lag: float = 0.0, book_lag: float = 1.0) -> None:
        ahora = datetime.now(UTC)
        self.latidos = [{"service": s, "status": "ok", "updated_at": ahora, "detail": None, "release": "r",
                         "lag_seconds": lag} for s, lag in lags.items()]
        self.snapshot_lag, self.book_lag = snapshot_lag, book_lag

    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def fetchval(self, _q, *_a):
        return 1.0

    async def fetch(self, q, *_a):
        if "pipeline_heartbeat" in q:
            return self.latidos
        assert "metrics_snapshot" in q, q
        return [{"symbol": s, "latest_snapshot": None, "lag_seconds": self.snapshot_lag} for s in api.SETTINGS.SYMBOLS]

    async def fetchrow(self, _q, *_a):
        return {"symbol": "BTCUSDT_PERP.A", "snapshot_lag_seconds": self.snapshot_lag, "spot_venues_live": 2,
                "futures_venues_live": 2, "book_venues_live": 2, "combined_book_lag_seconds": self.book_lag}


@pytest.fixture
def healthz(monkeypatch):
    async def nada(*_a, **_k):
        return None

    monkeypatch.setattr(rutas_operacion, "heartbeat", nada)

    async def llama(conn):
        monkeypatch.setattr(api.app.state, "pool", conn, raising=False)
        return await rutas_operacion.health(SimpleNamespace(app=api.app))

    return llama


@pytest.fixture
def confianza(monkeypatch):
    async def completa(*_a, **_k):
        return {"8h": {"combined": {"complete": True, "source": "test", "end_gap_seconds": 1}}}

    monkeypatch.setattr(ai_context, "spot_flow_windows", completa)
    monkeypatch.setattr(ai_context, "futures_flow_windows", completa)

    async def llama(conn):
        return await ai_context.data_confidence_row(conn, "BTCUSDT_PERP.A")

    return llama


# R2 · (b) manda, por COMPORTAMIENTO: cada entrada de las tablas que leen health() y data_confidence_row, con cada salida
# que la usa; el dato se planta a 0,5 s por encima del umbral, la entrada se mueve +1 s y la salida tiene que cambiar.
# Las entradas salen de las tablas; que latidos mueve cada una, de healthz_required_max_ages y
# ai_context_required_max_ages. Solo las edades de DATO (no de latido) de EDADES_MAX_S dicen a mano donde se plantan.
SALIDAS = ("healthz.status", "data_confidence.collectors_stale", "data_confidence.status",
           "data_confidence.quality_score")
DATOS = {  # clave de EDADES_MAX_S -> (lo que se planta, las salidas que la leen)
    "metrics_snapshot": ("snapshot_lag", ("healthz.status", "data_confidence.status", "data_confidence.quality_score")),
    "metrics_snapshot_tramo": ("snapshot_lag", ("data_confidence.quality_score",)),
    "libro_combinado": ("book_lag", ("data_confidence.status", "data_confidence.quality_score")),
}


def _entradas() -> list[tuple[str, str]]:
    hz = db.healthz_required_max_ages()
    return ([("EDADES_MAX_S", k) for k in db.EDADES_MAX_S]
            + [("HEARTBEAT_MAX_AGES", k) for k in db.HEARTBEAT_MAX_AGES if k in hz])


def _mueve(mp, tabla: str, clave: str, valor: float) -> None:
    mp.setitem(getattr(db, tabla), clave, valor)
    if tabla == "HEARTBEAT_MAX_AGES" and clave.startswith("ingest:"):  # copia de INGEST_COMPONENT_MAX_AGES, que es
        mp.setitem(db.INGEST_COMPONENT_MAX_AGES, clave.split(":", 1)[1], valor)  # la que leen las dos rutas


def _casos(monkeypatch) -> list[tuple[str, str, str, _Conn]]:
    """(tabla, clave, salida, conexion con el dato en el borde) de cada par; falla si una entrada o salida queda sin caso."""
    requeridos = (db.healthz_required_max_ages, db.ai_context_required_max_ages)
    sano = dict.fromkeys({s for f in requeridos for s in f()}, 0.0)
    casos, plantados = [], set()
    for tabla, clave in _entradas():
        antes = [f() for f in requeridos]
        with monkeypatch.context() as mp:
            _mueve(mp, tabla, clave, getattr(db, tabla)[clave] + 1)
            movidos = [{s: u for s, u in a.items() if f()[s] != u} for f, a in zip(requeridos, antes, strict=True)]
        pares = [(s, {**sano, **{k: u + 0.5 for k, u in m.items()}})
                 for salidas, m in zip((SALIDAS[:1], SALIDAS[1:]), movidos, strict=True) if m for s in salidas]
        plantados |= {s for m in movidos for s in m}
        casos += [(tabla, clave, s, _Conn(lags)) for s, lags in pares]
        if tabla == "EDADES_MAX_S" and clave in DATOS:
            dato, salidas = DATOS[clave]
            casos += [(tabla, clave, s, _Conn(sano, **{dato: db.EDADES_MAX_S[clave] + 0.5})) for s in salidas]
    assert set(DATOS) <= set(db.EDADES_MAX_S)
    assert {(t, c) for t, c, _, _ in casos} == set(_entradas()), "una entrada de la tabla sin caso"
    assert {s for _, _, s, _ in casos} == set(SALIDAS), "una salida sin caso"
    assert plantados == set(sano), "un latido requerido sin caso"
    return casos


async def test_t14b_b_healthz_y_data_confidence_siguen_a_la_tabla(monkeypatch, healthz, confianza):
    async def lee(salida, conn):
        if salida == "healthz.status":
            return (await healthz(conn))["status"]
        return (await confianza(conn))[salida.split(".")[1]]

    casos, fallos = _casos(monkeypatch), []
    for tabla, clave, salida, conn in casos:
        antes = await lee(salida, conn)
        with monkeypatch.context() as mp:
            _mueve(mp, tabla, clave, getattr(db, tabla)[clave] + 1)
            despues = await lee(salida, conn)
        if despues == antes:
            fallos.append(f"{tabla}[{clave}] -> {salida}: {antes!r} no cambia")
    # 9 entradas: 4 de EDADES_MAX_S y 5 de HEARTBEAT_MAX_AGES; ws y scalp mueven ahora healthz y data_confidence (PAN4-N4)
    assert len(casos) == 24
    assert not fallos, "\n".join(fallos)


# Los 7 mutantes de la auditoria de R1 (12-14): la misma cifra que la tabla, en una forma que (a) no ve. Cada uno sobre
# una copia del arbol en tmp, con (b) corriendo alli en otro proceso; tiene que caer y por el par que se dice.
_SNAP, _LIBRO = 'EDADES_MAX_S["metrics_snapshot"]', 'EDADES_MAX_S["libro_combinado"]'
_HEALTH, _DCR, _QS = '@router.get("/api/healthz")\n', "async def data_confidence_row(", "def quality_score("
MUTANTES_B = {
    "health_constante": ([("app/rutas/operacion.py", _HEALTH, "SNAP_S = 180.0\n\n\n" + _HEALTH),
                          ("app/rutas/operacion.py", f'float(row["lag_seconds"]) > {_SNAP}', 'float(row["lag_seconds"]) > SNAP_S')],
                         "EDADES_MAX_S[metrics_snapshot] -> healthz.status"),
    "dc_libro_constante": ([("app/ai_context.py", _DCR, "LIBRO_S = 30.0\n\n\n" + _DCR),
                            ("app/ai_context.py", f"book_lag <= {_LIBRO}", "book_lag <= LIBRO_S")],
                           "EDADES_MAX_S[libro_combinado] -> data_confidence.status"),
    "dc_snapshot_constante": ([("app/ai_context.py", _DCR, "SNAP_S = 180.0\n\n\n" + _DCR),
                               ("app/ai_context.py", f"snapshot_lag <= {_SNAP}", "snapshot_lag <= SNAP_S")],
                              "EDADES_MAX_S[metrics_snapshot] -> data_confidence.status"),
    "qs_tramo_constante": ([("app/ai_context.py", _QS, "TRAMO_S = 90.0\n\n\n" + _QS),
                            ("app/ai_context.py", 'snapshot_lag > EDADES_MAX_S["metrics_snapshot_tramo"]',
                             "snapshot_lag > TRAMO_S")],
                           "EDADES_MAX_S[metrics_snapshot_tramo] -> data_confidence.quality_score"),
    "health_fstring": ([("app/rutas/operacion.py", f'float(row["lag_seconds"]) > {_SNAP}',
                         'float(row["lag_seconds"]) > float(f"180")')],
                       "EDADES_MAX_S[metrics_snapshot] -> healthz.status"),
    "dc_fstring": ([("app/ai_context.py", f"snapshot_lag <= {_SNAP}", 'snapshot_lag <= float(f"180")')],
                   "EDADES_MAX_S[metrics_snapshot] -> data_confidence.status"),
    "permitidos": ([("app/ai_context.py", f"book_lag > {_LIBRO}", "book_lag > 30"),
                    ("tests/test_guardian.py", "PERMITIDOS = (\n",
                     'PERMITIDOS = (\n    (("quality_score",), r"book_lag > 30", "dos venues por libro, 15 de margen"),\n')],
                   "EDADES_MAX_S[libro_combinado] -> data_confidence.quality_score"),
}


def test_t14b_a2_los_mutantes_de_la_auditoria_caen_por_b(tmp_path):
    entorno = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "TEST_DATABASE_URL"))}
    prueba = "tests/test_guardian.py::test_t14b_b_healthz_y_data_confidence_siguen_a_la_tabla"

    def corre(nombre):
        raiz = tmp_path / nombre
        shutil.copytree(REPO / "app", raiz / "app", ignore=shutil.ignore_patterns("__pycache__"))
        (raiz / "static").mkdir()  # app.api la monta al importarse
        for f in ("pyproject.toml", "tests/test_guardian.py"):
            (raiz / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / f, raiz / f)
        for fichero, viejo, nuevo in MUTANTES_B[nombre][0]:
            texto = (raiz / fichero).read_text()
            assert texto.count(viejo) == 1, (nombre, viejo)
            (raiz / fichero).write_text(texto.replace(viejo, nuevo))
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", prueba], cwd=raiz,
                           env=entorno, capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout + r.stderr

    with ThreadPoolExecutor(4) as hilos:
        salidas = dict(zip(MUTANTES_B, hilos.map(corre, MUTANTES_B), strict=True))
    for nombre, (rc, texto) in salidas.items():
        assert rc == 1 and MUTANTES_B[nombre][1] in texto, (nombre, texto[-3000:])


async def test_t14b_c_las_cifras_no_cambian(monkeypatch, healthz, confianza):
    """Cifras de origin/impl/f2-lote-1 (7fd6bcd), escritas a mano: esta prueba pasa igual antes y despues del cambio."""
    vistos = []

    def espia(modulo):
        original = modulo.required_heartbeat_failures

        def f(filas, umbrales, **k):
            vistos.append(dict(umbrales))
            return original(filas, umbrales, **k)

        monkeypatch.setattr(modulo, "required_heartbeat_failures", f)

    espia(rutas_operacion)
    h = await healthz(_Conn({**dict.fromkeys(REQUERIDOS, 0.0), "orderflow": 0.0, "libro": 0.0}))
    assert vistos[0] == {"ingest": 420.0, "ingest:ohlcv_1m": 180.0, "ingest:metrics_5m": 420.0, "ws": 90.0,
                         "scalp": 90.0, "daily": 3900.0, "api": 180.0}
    assert {i["service"]: i["max_age_seconds"] for i in h["informative_services"] if i["service"] != "vigia"} == {
        "orderflow": 900.0, "libro": 900.0}
    assert h["status"] == "ok"
    assert (await healthz(_Conn(dict.fromkeys(REQUERIDOS, 0.0), snapshot_lag=180.0)))["status"] == "ok"
    assert (await healthz(_Conn(dict.fromkeys(REQUERIDOS, 0.0), snapshot_lag=180.5)))["status"] == "degraded"

    assert {s: g.vivo_s(s) for s in ("ws", "scalp", "daily", "orderflow", "libro", "ingest", "ingest:ohlcv_1m",
                                     "ingest:metrics_5m")} == {
        "ws": 150.0, "scalp": 150.0, "daily": 7260.0, "orderflow": 180.0, "libro": 180.0, "ingest": 960.0,
        "ingest:ohlcv_1m": 240.0, "ingest:metrics_5m": 660.0}

    vistos.clear()
    espia(ai_context)
    sano = dict.fromkeys(REQUERIDOS, 0.0)
    assert (await confianza(_Conn(sano, snapshot_lag=180.0, book_lag=30.0)))["status"] == "ok"
    assert vistos == [{"ws": 90.0, "scalp": 90.0, "ingest": 420.0, "ingest:ohlcv_1m": 180.0,
                       "ingest:metrics_5m": 420.0}]
    assert (await confianza(_Conn(sano, snapshot_lag=180.5, book_lag=30.0)))["status"] == "degraded"
    assert (await confianza(_Conn(sano, snapshot_lag=180.0, book_lag=30.5)))["status"] == "degraded"


class _Reloj:
    def __init__(self, t: float) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_borde_avisa_a_un_socket_de_ruta_y_sale_con_70(tmp_path):
    ruta = str(tmp_path / "notify")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as srv:
        srv.bind(ruta)
        srv.settimeout(2)
        reloj, salidas = _Reloj(T0), []
        gu = g.Guardian("ws", salir=salidas.append, reloj=reloj, notify=ruta)
        reloj.t = T0 + 10
        gu.pulso = reloj.t
        gu.progreso()
        assert gu.revisa().avisa and srv.recv(64) == b"WATCHDOG=1" and gu.avisos == 1
        reloj.t = T0 + 10 + 151
        gu.pulso = reloj.t
        assert gu.revisa().salida == 70 and salidas == [70]


def test_borde_avisa_al_espacio_abstracto():
    nombre = f"coinalyze-guardian-test-{time.monotonic_ns()}"
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as srv:
        srv.bind("\0" + nombre)
        srv.settimeout(2)
        assert g.avisa_systemd("@" + nombre)
        assert srv.recv(64) == b"WATCHDOG=1"


def test_borde_sin_notify_socket_decide_igual_y_no_manda(monkeypatch):
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    salidas: list[int] = []
    gu = g.Guardian("ws", salir=salidas.append)
    assert gu.notify is None and gu.revisa().avisa and gu.avisos == 0 and salidas == []


async def test_borde_un_bucle_bloqueado_sale_con_71_desde_el_hilo(monkeypatch):
    monkeypatch.setattr(g, "PULSO_MAX_S", 0.3)
    monkeypatch.setattr(g, "PULSO_CADA_S", 0.05)
    salidas: list[int] = []
    gu = g.Guardian("ws", vivos={}, cada=0.05, salir=salidas.append, notify="").arranca()
    try:
        await asyncio.sleep(0.2)
        assert salidas == []
        time.sleep(1.0)  # el bucle no gira: su pulso envejece y solo un hilo de fuera lo ve
        assert salidas == [71]
    finally:
        gu.cierra()


COLECTORES = ("ingest", "ws_collector", "scalp_collector", "daily_agg", "orderflow", "libro", "derivados")


@pytest.mark.parametrize("modulo", COLECTORES)
def test_cada_colector_arranca_el_guardian_antes_del_pool_y_marca_progreso(modulo):
    fuente = (REPO / "app" / f"{modulo}.py").read_text()
    assert "def guardian(" not in fuente, "una sola implementacion (C3)"
    if modulo == "daily_agg":  # su orden manual (--acorta-retencion) coge el cerrojo por su cuenta y va antes: aqui se juzga el servicio
        fuente = fuente[fuente.index("async def run("):]
    assert ".arranca()" in fuente, f"{modulo} no arranca el guardian"
    arranca = fuente.index(".arranca()")
    assert arranca < fuente.index("await acquire_service_lock(") < fuente.index("await create_pool(")
    assert ".progreso(" in fuente, f"{modulo} no marca progreso"
