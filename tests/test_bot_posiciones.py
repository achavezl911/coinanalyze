"""BOT · las posiciones ABIERTAS, legibles con el rol de lectura (orden del dueno, 2026-12-07). El bot publica en
bot_estado (clave 'bot') `posiciones`: la ultima lista BUENA de position/list con la hora de su lectura, y solo los campos
de PUBLICOS. harness/bin/posiciones la lee por prodsql. Sin red y sin 140: Bybit de mentira y un doble de prodsql."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_bot import _EnFila, _espera, base  # noqa: F401
from test_bot_r3 import ENTORNO, _mundo, _pos

from app.bot import bybit as bb
from app.bot import servicio as sv

RAIZ = Path(__file__).resolve().parents[1]
CAMPOS = {"symbol", "lado", "cantidad", "entrada", "marca", "liquidacion", "stop", "objetivo", "apalancamiento",
          "pnl_abierto", "actualizada", "abierta"}
T = 1796601600000  # 2026-12-07T00:00:00Z
CON_TP_SL = _pos(100000, T, stopLoss="98000", takeProfit="104000", markPrice="101000", liqPrice="91000",
                 unrealisedPnl="4.2", positionIM="8.08", positionIdx=0, riskId=1, seq=77, positionValue="400")
CORTO = _pos(3000, T, symbol="ETHUSDT", side="Sell", size="0.5", stopLoss="3100", takeProfit="")


def test_publica_la_lista_con_tp_y_sl_y_nada_mas():
    p = sv.posiciones_publicas(bb.posiciones({"retCode": 0, "result": {"list": [CON_TP_SL, CORTO]}}), "2026-12-07T00:00:05Z", True)
    print(json.dumps(p, ensure_ascii=False))
    assert set(p) == {"leida", "lista"} and p["leida"] == "2026-12-07T00:00:05Z"
    assert [set(x) for x in p["lista"]] == [CAMPOS, CAMPOS]
    a, b = p["lista"]
    assert (a["lado"], a["stop"], a["objetivo"], a["marca"], a["liquidacion"], a["pnl_abierto"]) == \
        ("largo", 98000.0, 104000.0, 101000.0, 91000.0, 4.2)
    assert a["actualizada"] == "2026-12-07T00:00:00Z" and a["cantidad"] == 0.004 and a["apalancamiento"] == 50.0
    assert (b["symbol"], b["lado"], b["stop"], b["objetivo"]) == ("ETHUSDT", "corto", 3100.0, None)
    texto = json.dumps(p)
    for prohibido in ("margen", "positionIM", "8.08", "clave", "trade_mode", "seq", "riskId", "positionValue"):
        assert prohibido not in texto, prohibido


# T41-R1 C6 (revision externa 2026-12-12): una list ausente o null, o una posicion sin size numerico, es una lectura
# FALLIDA (ValueError: el bot sigue con la ultima buena, servicio.tic_bybit), no «sin posiciones» con la edad fresca.
SIN_SIZE = {k: v for k, v in CORTO.items() if k != "size"}


@pytest.mark.parametrize("d", [
    {"retCode": 0, "result": {}},
    {"retCode": 0, "result": {"list": None}},
    {"retCode": 0, "result": {"list": [CON_TP_SL, SIN_SIZE]}},
    {"retCode": 0, "result": {"list": [CON_TP_SL, CORTO | {"size": "abc"}]}},
    {"retCode": 0, "result": {"list": [CORTO | {"size": None}]}},
    {"retCode": 0, "result": {"list": [CORTO | {"size": "NaN"}]}},
], ids=["sin_list", "list_null", "sin_size", "size_texto", "size_null", "size_nan"])
def test_r1_c6_lectura_fallida(d):
    with pytest.raises(ValueError):
        bb.posiciones(d)


def test_r1_c6_la_lista_vacia_presente_es_sin_posiciones():
    assert bb.posiciones({"retCode": 0, "result": {"list": []}}) == []
    assert [p["clave"] for p in bb.posiciones({"retCode": 0, "result": {"list": [CORTO | {"size": "0"}, CON_TP_SL]}})] \
        == [f"{CON_TP_SL['symbol']}:{CON_TP_SL['side']}"]


def test_sin_clave_y_sin_lectura():
    assert sv.posiciones_publicas([{"symbol": "X"}], "t", False) == {"leida": None, "lista": [], "motivo": "sin clave de Bybit"}
    assert sv.posiciones_publicas(None, None, True) == {"leida": None, "lista": []}


# F2 PR 10 (e): «abierta» = la apertura de la VIDA que el bot asigna (su id <symbol>:<side>:<ms>); sin vida, null
def test_e_abierta_es_la_apertura_de_su_vida_y_sin_vida_null():
    lista = bb.posiciones({"retCode": 0, "result": {"list": [CON_TP_SL, CORTO]}})
    pos = {f"BTCUSDT:Buy:{T + 1}": lista[0] | {"id": f"BTCUSDT:Buy:{T + 1}"}}
    assert sv.aperturas(pos) == {"BTCUSDT:Buy": T + 1}
    assert sv.aperturas({"ETHUSDT:Sell:x": lista[1], "BTCUSDT:Buy:5": lista[1]}) == {}  # id ilegible o de otra clave
    a, b = sv.posiciones_publicas(lista, "2026-12-07T00:00:05Z", True, sv.aperturas(pos))["lista"]
    assert (a["symbol"], a["abierta"]) == ("BTCUSDT", "2026-12-07T00:00:00Z")
    assert (b["symbol"], b["abierta"]) == ("ETHUSDT", None)


async def test_e_el_bot_publica_la_apertura_de_su_vida_y_null_en_suspenso(base, monkeypatch):  # noqa: F811
    bot = sv.Bot(ENTORNO, _EnFila(base), _mundo([[CON_TP_SL]], [], {}))
    await bot.tic_bybit()
    await _espera(bot)
    await bot.latido()
    (vida,) = bot.pos
    ms = int(vida.rsplit(":", 1)[1])
    p = await _publicado(base)
    print(vida, p["lista"][0]["abierta"])
    assert p["lista"][0]["abierta"] == datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert p["lista"][0]["abierta"] == "2026-12-07T00:00:00Z"  # la de CON_TP_SL: su updatedTime, la primera vez que la ve

    def rompe(*_):
        raise RuntimeError("plantada")

    otro = sv.Bot(ENTORNO, _EnFila(base), _mundo([[CON_TP_SL]], [], {}))
    monkeypatch.setattr(otro.libro, "lee", rompe)  # el libro de vidas cae: la posicion queda en suspenso, sin vida
    await otro.tic_bybit()
    await _espera(otro)
    await otro.latido()
    p = await _publicado(base)
    assert otro.pos == {} and [x["abierta"] for x in p["lista"]] == [None]


async def _publicado(db) -> dict:
    return json.loads(await db.fetchval("SELECT estado->'posiciones' FROM bot_estado WHERE clave = 'bot'"))


async def test_el_bot_publica_y_un_fallo_conserva_la_anterior(base, monkeypatch):  # noqa: F811 - el fixture `base` de test_bot
    db, cuenta = _EnFila(base), {}
    # la segunda lectura no se entiende (result.list no es una lista): es una lectura FALLIDA (B4)
    bot = sv.Bot(ENTORNO, db, _mundo([[CON_TP_SL], "rota"], [], cuenta))
    # las horas plantadas salen del reloj REAL: latido() poda los errores con datetime.now(UTC) (errores_vigentes,
    # CADUCA_H); una fecha fija caducaba el error de la segunda lectura a las ~7 h de esa fecha (CI de main 47769852909)
    t0 = datetime.now(UTC).replace(microsecond=0)
    h0, h1 = (t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in (t0, t0 + timedelta(minutes=1)))
    monkeypatch.setattr(sv, "ahora_iso", lambda: h0)
    await bot.tic_bybit()
    await _espera(bot)
    await bot.latido()
    p = await _publicado(base)
    assert p["leida"] == h0 and [x["objetivo"] for x in p["lista"]] == [104000.0]
    assert set(p["lista"][0]) == CAMPOS
    monkeypatch.setattr(sv, "ahora_iso", lambda: h1)
    await bot.tic_bybit()
    await _espera(bot)
    await bot.latido()
    assert cuenta["list"] == 2 and "position/list" in json.dumps(bot.estado["errores"])
    assert await _publicado(base) == p  # la anterior, con su «leida» antigua: se ve que envejece


async def test_sin_clave_el_bot_lo_dice(base):  # noqa: F811 - el fixture `base` de test_bot
    e = {k: v for k, v in ENTORNO.items() if not k.startswith("BYBIT_")}
    bot = sv.Bot(e, _EnFila(base), _mundo([[]], [], {}))
    await bot.latido()
    assert await _publicado(base) == {"leida": None, "lista": [], "motivo": "sin clave de Bybit"}


# ---- harness/bin/posiciones con un doble de prodsql ----------------------------------------------------------------
AHORA = "2026-12-07T00:10:00.123456+00:00"
BUENA = {"leida": "2026-12-07T00:08:00Z", "lista": sv.posiciones_publicas(
    bb.posiciones({"result": {"list": [CON_TP_SL]}}), "x", True)["lista"]}


def _posiciones(tmp: Path, salida: str, rc: int = 0) -> subprocess.CompletedProcess:
    b = tmp / "harness" / "bin"
    b.mkdir(parents=True)
    (b / "posiciones").write_bytes((RAIZ / "harness" / "bin" / "posiciones").read_bytes())
    (tmp / "salida").write_text(salida)
    (b / "prodsql").write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" > '{tmp}/sql'\ncat '{tmp}/salida'\nexit {rc}\n")
    (b / "prodsql").chmod(0o755)
    return subprocess.run(["sh", str(b / "posiciones")], capture_output=True, text=True, timeout=30)


def _fila(p) -> str:
    return json.dumps({"ahora": AHORA, "p": p}) + "\n"


def test_posiciones_buena(tmp_path):
    r = _posiciones(tmp_path, _fila(BUENA))
    print(r.stdout)
    assert r.returncode == 0, r.stderr
    assert "estado->'posiciones'" in (tmp_path / "sql").read_text()
    assert "hace 120 s · 1 abierta(s)" in r.stdout
    assert "BTCUSDT largo 0.004 x50" in r.stdout and "SL 98000 (-2.97 %)" in r.stdout and "TP 104000 (+2.97 %)" in r.stdout


def test_posiciones_vieja(tmp_path):
    r = _posiciones(tmp_path, _fila(BUENA | {"leida": "2026-12-06T23:59:00Z"}))
    assert r.returncode == 1 and "VIEJA: 660 s" in r.stderr and "BTCUSDT" in r.stdout


def test_posiciones_vacia(tmp_path):
    r = _posiciones(tmp_path, _fila({"leida": "2026-12-07T00:09:30Z", "lista": []}))
    assert r.returncode == 0 and "sin posiciones abiertas" in r.stdout


@pytest.mark.parametrize("salida, rc, codigo, motivo", [
    ("ERROR:  permission denied for table bot_estado\n", 3, 3, "no se puede leer"),
    ("", 0, 3, "0 filas"),
    ("{no es json\n", 0, 3, "no se entiende"),
    (_fila({"leida": "ayer", "lista": []}), 0, 3, "no se entiende"),
    (_fila(None), 0, 3, "no publica"),
    (_fila({"leida": None, "lista": []}), 0, 3, "lectura buena"),
    (_fila({"leida": None, "lista": [], "motivo": "sin clave de Bybit"}), 0, 2, "sin clave de Bybit"),
])
def test_posiciones_ilegible_o_sin_clave_no_calla(tmp_path, salida, rc, codigo, motivo):
    r = _posiciones(tmp_path, salida, rc)
    assert r.returncode == codigo and motivo in r.stderr, (r.returncode, r.stderr)
