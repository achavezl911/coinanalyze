"""FIN1-N5 · /metrics: los contadores de perdida del colector de scalp salen enteros o no salen. El latido lo escribe monitor() de
verdad, en Postgres, y lo lee la ruta de verdad."""
import re

import pytest
import test_ojo11_05 as de_la_revision
from ojo11_base import base, dsn  # noqa: F401 (las fixtures)

from app import scalp_collector as sc
from app.rutas import operacion

# ruff: noqa: F811 - las fixtures se piden por su nombre
TRES = de_la_revision.TRES
SIETE = {nombre: (metrica, 9_000_001 + i) for i, (nombre, (metrica, _)) in enumerate(de_la_revision.CONTADORES.items())}


class Cola:
    maxsize = 20_000

    def qsize(self):
        return 19_999


@pytest.mark.parametrize("retraso", [0, 9, 10, 99, 100, 99_999])
@pytest.mark.parametrize("aviso", [None, "certificacion atrasada: " + "x" * 120], ids=["al_dia", "con_aviso"])
async def test_tres_monedas_retrasos_largos_y_contadores_de_siete_cifras(monkeypatch, dsn, retraso, aviso):
    monkeypatch.setattr(de_la_revision, "CONTADORES", SIETE)
    monkeypatch.setattr(sc, "aviso_certificacion", lambda _: aviso)
    monkeypatch.setattr(sc, "LIQ_QUEUE", Cola())

    async def tamano():
        return 9_999_998, 9_999_997

    monkeypatch.setattr(sc.TRADE_STORE, "size", tamano)
    detalle, dichos = await de_la_revision.publica(monkeypatch, dsn, TRES, retraso)
    assert len(detalle) <= 500 and detalle.startswith(aviso or "symbols=" + ",".join(TRES) + ";")
    assert {k: dicho for k, (dicho, _) in dichos.items()} == {k: verdad for k, (_, verdad) in dichos.items()}, detalle
    valores = operacion._parse_heartbeat_detail(detalle)
    assert (valores["trade_buckets_rt"], valores["trade_buckets_minute"], valores["liq_queue"]) == (9_999_998, 9_999_997, 19_999)
    # cada pieza, entera: ninguna acaba en el nombre ni en medio de una cifra
    piezas = [p for p in detalle.split(";") if ":" in p and p != aviso]
    assert all(re.fullmatch(r"[a-zA-Z_]+:-?\d+s?", p) for p in piezas), detalle
    retrasos = {int(p.split(":")[1][:-1]) for p in piezas if p.startswith(("trade_binance_", "trade_bybit_", "book_"))}
    assert retrasos <= {retraso, retraso + 1, retraso + 2}, detalle
    faltan = 27 - len([p for p in piezas if not p.startswith("no_caben:")]) + (len(sc.LAST_FLUSH) - 7)
    assert faltan == int(valores.get("no_caben", 0)), "lo que no cupo se cuenta"


@pytest.mark.parametrize("largo", [499, 500, 501])
def test_piezas_enteras_en_el_borde(largo):
    piezas = ["a:1", "b" * (largo - 8) + ":2", "z"]
    piezas[1] = "b" * (largo - len("a:1;:2;z")) + ":2"
    texto = sc.piezas_enteras(piezas)
    assert len(";".join(piezas)) == largo
    assert texto == (";".join(piezas) if largo <= 500 else f"a:1;{piezas[1]};no_caben:1"[:500] if len(f"a:1;{piezas[1]};no_caben:1") <= 500
                     else "a:1;no_caben:2")
    assert len(texto) <= 500


def test_piezas_enteras_sin_nada_y_con_una_que_no_cabe():
    assert sc.piezas_enteras([]) == "" and sc.piezas_enteras(["x" * 501]) == "no_caben:1" and sc.piezas_enteras(["x" * 500]) == "x" * 500


@pytest.mark.parametrize(("largo", "dicho"), [(499, 1234.0), (500, None)])
def test_el_lector_no_se_fia_de_la_ultima_pieza_de_un_texto_lleno(largo, dicho):
    """El colector de antes del despliegue sigue latiendo con su corte: «1234» puede ser la mitad de «1234567»."""
    texto = "liq_dropped:3;" + "r" * (largo - len("liq_dropped:3;;trade_dropped_buckets:1234")) + ";trade_dropped_buckets:1234"
    assert len(texto) == largo
    v = operacion._parse_heartbeat_detail(texto)
    assert v["liq_dropped"] == 3 and v.get("trade_dropped_buckets") == dicho
    assert operacion._parse_heartbeat_detail("x" * 500) == {} and operacion._parse_heartbeat_detail(None) == {}


@pytest.mark.parametrize(("crudo", "vale"), [("12", 12), ("12s", 12), ("-1s", -1), ("0.5s", 0.5), ("", None), ("nan", None), ("inf", None),
                                             ("1e3", None), ("1_0", None), ("12ss", None), ("never", None)])
def test_el_lector_rechaza_lo_que_no_es_una_cifra_entera(crudo, vale):
    assert operacion._parse_heartbeat_detail(f"a:{crudo};b:1") == ({"b": 1} if vale is None else {"a": vale, "b": 1})
