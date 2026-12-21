"""L19 · /api/libro/fotos sin desde, hasta ni cada: el cada por defecto (hallazgo Z4-21).

(a) Z4-21: un venue repetido da el mismo cada que una vez, y con tope 2 el calculo termina (forma cerrada).
(b) GET con 2001 venues (desconocidos, o uno valido repetido) y con un tope que ni un instante por venue cabe: la
    respuesta llega en menos de 1 s (422 con su motivo, o 200 con el cada de un venue); en la base, un bucle sin fin.
(c) repetido = una vez; y la forma cerrada da el cada del bucle de antes (el del panel) para todo n de 1 a 9.
(d) un venue desconocido o la lista vacia: el MISMO 422 que la lectura con desde/hasta (tambien junto a otro fallo).
(e) con cada, o con desde/hasta: no se calcula nada y la lectura recibe lo de antes.

Sin base: la conexion falsa apunta los argumentos de la consulta de fotos y no devuelve filas.
"""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import libro_lectura
from app.libro import FOTO_S, VENUES
from app.rutas import libro as rutas_libro

UNO = next(iter(VENUES))
HORA = timedelta(hours=1)
D, H = "2026-12-21T10:00:00Z", "2026-12-21T11:00:00Z"


class _Conn:
    def __init__(self) -> None:
        self.consultas: list[tuple] = []

    async def fetch(self, _sql, *args):
        self.consultas.append(args)
        return []


class _Pool:
    def __init__(self) -> None:
        self.conn = _Conn()

    def acquire(self):
        conn = self.conn

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *_):
                return False

        return _Ctx()


@pytest.fixture
def cliente():
    app = FastAPI()
    app.include_router(rutas_libro.router)
    app.state.pool = _Pool()
    return TestClient(app), app.state.pool.conn


def _get_con_reloj(cliente: TestClient, params: dict, tope_s: float = 5.0):
    """El GET en un hilo aparte: en la base el calculo no termina y la prueba tiene que caer, no colgarse."""
    salida: dict = {}

    def corre():
        t0 = time.perf_counter()
        salida["r"] = cliente.get("/api/libro/fotos", params=params)
        salida["s"] = time.perf_counter() - t0

    hilo = threading.Thread(target=corre, daemon=True)
    hilo.start()
    hilo.join(tope_s)
    assert not hilo.is_alive(), f"/api/libro/fotos no respondio en {tope_s} s"
    return salida["r"], salida["s"]


def _cada_del_bucle(n: int, segundos: int, tope: int) -> int:
    """La regla de antes (y la del panel, libro-calculo.js cadaPara), con guarda: solo para n <= tope."""
    cada = FOTO_S
    while n * -(-segundos // cada) > tope:
        cada += FOTO_S
    return cada


# (a) -------------------------------------------------------------------------------------------- Z4-21
def test_a_z4_21_repetido_da_el_cada_de_una_vez():
    assert rutas_libro.cada_para(",".join([UNO] * 3), HORA) == rutas_libro.cada_para(UNO, HORA)


def test_a_z4_21_con_tope_pequeno_el_calculo_termina(monkeypatch):
    monkeypatch.setattr(libro_lectura, "TOPE_FOTOS", 2)

    class Ventana:
        llamadas = 0

        def total_seconds(self):
            self.llamadas += 1
            if self.llamadas > 5:
                pytest.fail("el calculo sigue tras agotar los pasos utiles")
            return 10

    assert rutas_libro.cada_para(",".join([UNO] * 3), Ventana()) == 5


# (b) -------------------------------------------------------------------------------------------- sin colgarse
def test_b_2001_venues_desconocidos_dan_422_en_menos_de_un_segundo(cliente):
    c, conn = cliente
    r, s = _get_con_reloj(c, {"venues": ",".join(f"v{i}" for i in range(2001))})
    assert r.status_code == 422 and r.json()["detail"].startswith("venues desconocidos: v0, v1, v10"), r.text[:200]
    assert s < 1.0, s
    assert conn.consultas == []


def test_b_2001_veces_el_mismo_venue_cuentan_uno(cliente):
    c, conn = cliente
    r, s = _get_con_reloj(c, {"venues": ",".join([UNO] * 2001)})
    assert r.status_code == 200, r.text[:200]
    assert s < 1.0, s
    assert r.json()["venues"] == [UNO] and r.json()["cada"] == rutas_libro.cada_para(UNO, HORA) == FOTO_S
    assert conn.consultas[0][1] == [UNO] and conn.consultas[0][4] == FOTO_S


def test_b_un_tope_que_no_cabe_ni_con_un_instante_es_422_con_su_motivo(cliente, monkeypatch):
    monkeypatch.setattr(libro_lectura, "TOPE_FOTOS", 2)
    c, conn = cliente
    r, s = _get_con_reloj(c, {"venues": ",".join(list(VENUES)[:3])})
    assert r.status_code == 422 and r.json() == {
        "detail": "mas de 2 fotos aun con un solo instante: pide menos venues"}
    assert s < 1.0, s
    assert conn.consultas == []
    r, _ = _get_con_reloj(c, {"venues": ",".join(list(VENUES)[:2])})  # dos venues, un instante cada uno: cabe
    assert r.status_code == 200 and r.json()["cada"] == 3600


# (c) -------------------------------------------------------------------------------------------- la regla
def test_c_repetido_y_desordenado_da_el_cada_de_los_distintos():
    tres = list(VENUES)[:3]
    assert rutas_libro.cada_para(",".join(tres * 4), HORA) == rutas_libro.cada_para(",".join(tres), HORA)
    assert rutas_libro.cada_para(f" {tres[2]} ,{tres[0]},,{tres[2]}", HORA) == rutas_libro.cada_para(
        f"{tres[0]},{tres[2]}", HORA)
    assert rutas_libro.cada_para(None, HORA) == rutas_libro.cada_para(",".join(VENUES), HORA) == 20


@pytest.mark.parametrize("tope", [1, 2, 7, 9, 10, 1999, 2000])
def test_c_la_forma_cerrada_es_el_bucle_de_antes(monkeypatch, tope):
    monkeypatch.setattr(libro_lectura, "TOPE_FOTOS", tope)
    for n in range(1, len(VENUES) + 1):
        venues = ",".join(list(VENUES)[:n])
        for segundos in (0, 1, 4, 5, 6, 59, 60, 61, 3599, 3600, 3601, 86400, 7 * 86400):
            ventana = timedelta(seconds=segundos)
            if n > tope:
                with pytest.raises(libro_lectura.Peticion, match="aun con un solo instante"):
                    rutas_libro.cada_para(venues, ventana)
            else:
                assert rutas_libro.cada_para(venues, ventana) == _cada_del_bucle(n, segundos, tope), (n, segundos)


# (d) -------------------------------------------------------------------------------------------- el 422 de la lectura
@pytest.mark.parametrize("extra", [
    {"venues": "kraken"},
    {"venues": f"{UNO},kraken,,kraken"},
    {"venues": ","},
    {"venues": " "},
    {"venues": "kraken", "symbol": "NOEXISTE"},
    {"venues": "kraken", "hora": "1"},
])
def test_d_el_mismo_422_que_la_lectura(cliente, extra):
    c, conn = cliente
    por_defecto, _ = _get_con_reloj(c, extra)
    con_ventana, _ = _get_con_reloj(c, {**extra, "desde": D, "hasta": H})
    assert por_defecto.status_code == con_ventana.status_code == 422
    assert por_defecto.json() == con_ventana.json(), (por_defecto.json(), con_ventana.json())
    assert conn.consultas == []


# (e) -------------------------------------------------------------------------------------------- lo explicito
@pytest.mark.parametrize("params, cada", [
    ({"cada": 60}, 60),
    ({"cada": 60, "venues": ",".join([UNO] * 2001)}, 60),
    ({"desde": D, "hasta": H}, FOTO_S),
    ({"desde": D, "hasta": H, "venues": ",".join([UNO] * 2001)}, FOTO_S),
    ({"desde": D, "hasta": H, "cada": 15}, 15),
])
def test_e_con_cada_o_ventana_no_se_calcula(cliente, monkeypatch, params, cada):
    def no_toca(*_a):
        raise AssertionError("cada_para no se llama con cada o con ventana")

    monkeypatch.setattr(rutas_libro, "cada_para", no_toca)
    c, conn = cliente
    r, _ = _get_con_reloj(c, params)
    assert r.status_code == 200, r.text[:200]
    assert r.json()["cada"] == cada and conn.consultas[0][4] == cada


async def test_e_la_llamada_directa_sin_parametros_sigue_igual(monkeypatch):
    pool = _Pool()
    pet = SimpleNamespace(query_params={}, app=SimpleNamespace(state=SimpleNamespace(pool=pool)))
    r = await rutas_libro.libro_fotos(pet)
    assert r["symbol"] == "BTC" and r["venues"] == list(VENUES) and r["cada"] == 20
    with pytest.raises(HTTPException) as exc:
        await rutas_libro.libro_fotos(SimpleNamespace(query_params={"venues": "kraken"}, app=pet.app),
                                      venues="kraken")
    assert exc.value.status_code == 422 and exc.value.detail.startswith("venues desconocidos: kraken.")
