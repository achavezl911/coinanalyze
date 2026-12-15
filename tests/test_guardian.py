"""T4 B · el guardian comun (app/guardian.py). El nucleo con el reloj plantado, sin red ni base (P7); el borde contra
un socket AF_UNIX de verdad y un bucle de verdad que se bloquea; y los seis colectores lo arrancan antes del pool."""

from __future__ import annotations

import ast
import asyncio
import socket
import time
from pathlib import Path

import pytest

from app import guardian as g
from app.db import HEARTBEAT_MAX_AGES, INGEST_COMPONENT_MAX_AGES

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


def test_los_literales_de_healthz_son_los_de_la_tabla():
    """P5 a medias: app/api.py esta fuera del PR 9 y sus umbrales siguen en literales. Este test los ata a
    HEARTBEAT_MAX_AGES: el dia que uno cambie sin el otro, cae. orderflow y libro no estan en esos literales
    (informativos): sus 120 s de la tabla no cambian lo que healthz dice de ellos."""
    arbol = ast.parse((REPO / "app/api.py").read_text())
    health = next(n for n in ast.walk(arbol) if isinstance(n, ast.AsyncFunctionDef) and n.name == "health")
    required = next(n.value for n in ast.walk(health) if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "required" for t in n.targets))
    literales = {k.value: v.value for k, v in zip(required.keys, required.values, strict=True)
                 if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)}
    assert {k: literales[k] for k in ("ws", "scalp", "daily")} == {k: HEARTBEAT_MAX_AGES[k] for k in ("ws", "scalp",
                                                                                                    "daily")}
    assert "orderflow" not in literales and "libro" not in literales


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
    assert ".arranca()" in fuente, f"{modulo} no arranca el guardian"
    arranca = fuente.index(".arranca()")
    assert arranca < fuente.index("await acquire_service_lock(") < fuente.index("await create_pool(")
    assert ".progreso(" in fuente, f"{modulo} no marca progreso"
    assert "def guardian(" not in fuente, "una sola implementacion (C3)"
