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


def test_vivo_s_es_el_umbral_de_latido_mas_60():
    assert {s: g.vivo_s(s) for s in ("ws", "scalp", "daily", "orderflow", "libro", "ws:0/2")} == {
        "ws": 150.0, "scalp": 150.0, "daily": 3960.0, "orderflow": 180.0, "libro": 180.0, "ws:0/2": 150.0}
    assert {c: g.vivo_s(f"ingest:{c}") for c in INGEST_COMPONENT_MAX_AGES} == {"ohlcv_1m": 240.0, "metrics_5m": 480.0}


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


COLECTORES = ("ingest", "ws_collector", "scalp_collector", "daily_agg", "orderflow", "libro")


@pytest.mark.parametrize("modulo", COLECTORES)
def test_cada_colector_arranca_el_guardian_antes_del_pool_y_marca_progreso(modulo):
    fuente = (REPO / "app" / f"{modulo}.py").read_text()
    assert ".arranca()" in fuente, f"{modulo} no arranca el guardian"
    arranca = fuente.index(".arranca()")
    assert arranca < fuente.index("await acquire_service_lock(") < fuente.index("await create_pool(")
    assert ".progreso(" in fuente, f"{modulo} no marca progreso"
    assert "def guardian(" not in fuente, "una sola implementacion (C3)"
