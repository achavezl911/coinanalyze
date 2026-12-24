"""PROV-1 · la corrida entera de recupera_huecos (run) con lo que publica la bolsa, y lo que K04 dice de lo que no se rellena."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from l62_apoyo import BTC
from l76a_base import esquema, k04, nombre  # noqa: F401 -- las fixtures
from prov1_apoyo import Reloj

import scripts.recupera_huecos as R
from app.data_gaps import record_data_gap

H, M5 = timedelta(hours=1), timedelta(minutes=5)


@pytest.fixture
def corrida(monkeypatch, tmp_path):
    """run() con la base, el proveedor y las dos mitades de mentira: `hace(publico)` es lo que pasa dentro de recupera."""
    hechos: list = []
    reloj, topes = Reloj(), []

    class Dentro:
        def __init__(self, *_a) -> None: ...

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a) -> None: ...

        acquire = property(lambda _s: Dentro)

        async def close(self) -> None: ...

    async def crea(*_a, **_k):
        return Dentro()

    async def archiva(*_a, tope_s, **_k):
        hechos.append("archiva")
        topes.append(tope_s)
        return {"cursor": 0, "pasada": None}

    monkeypatch.setenv("RECUPERA_ARCHIVA", "1")
    monkeypatch.delenv("RECUPERA_PUBLICO", raising=False)
    for k, v in {"LATIDO": tmp_path / "latido.json", "time": SimpleNamespace(monotonic=reloj), "CoinalyzeClient": Dentro, "create_pool": crea, "archiva_lo_agotado": archiva,
                 "PostgresSlidingWindowRateLimiter": lambda *_: None,
                 "get_settings": lambda: SimpleNamespace(COINALYZE_RATE_LIMIT_UNITS=35, COINALYZE_BASE_URL="x", API_KEY="x", SYMBOLS=[BTC],
                                                         DERIVADOS_RETENTION_DAYS=90)}.items():
        monkeypatch.setattr(R, k, v)

    async def corre(hace=lambda _p: {}):
        async def recupera(*_a, publico, **_k):
            hechos.append(publico)
            return {"pedidas": 0, **hace(publico)}
        monkeypatch.setattr(R, "recupera", recupera)
        hechos.clear()
        resumen = await R.run(60)
        return resumen, hechos[0], hechos[1:] == ["archiva"]
    return SimpleNamespace(corre=corre, carpeta=tmp_path, reloj=reloj, topes=topes)


def _frena(p):
    p.red.frenados.add("binance")
    return {}


def _agota(p):
    p.red.agotado = True
    return {}


@pytest.mark.parametrize("hace,archiva", [
    (lambda _p: {}, True), (lambda _p: {"publico_aplazado": 1}, False), (lambda _p: {"publico_ocupado": True}, False),
    (_frena, False), (_agota, False),
])
async def test_no_se_archiva_lo_que_aun_se_puede_rellenar(corrida, hace, archiva) -> None:
    """Archivada, una fila ya no se rellena: si a la bolsa no se le pudo pedir todo, el archivo espera a la corrida siguiente."""
    assert (await corrida.corre(hace))[2] is archiva


@pytest.mark.parametrize("lleva,deja", [(107, 480), (360, 480), (500, 340), (1000, -160)])
async def test_el_archivo_se_queda_con_lo_que_sobra(corrida, lleva, deja) -> None:
    """Con su ultimo grupo dentro, la corrida acaba antes de TOPE_CORRIDA_S, y la unidad la mata a los 20 min. Sin sitio no se mira nada."""
    unidad = (Path(R.__file__).parents[1] / "deploy/140/coinalyze-recupera.service").read_text()
    assert "\nTimeoutStartSec=20min\n" in unidad and R.TOPE_CORRIDA_S == 18 * 60

    def tarda(_p):
        corrida.reloj.duerme(lleva)
        return {}
    await corrida.corre(tarda)
    assert corrida.topes == [deja] and lleva + max(deja, 0) + R.TOPE_GRUPO_S * (deja > 0) <= R.TOPE_CORRIDA_S


async def test_el_interruptor_y_lo_que_pasa_de_una_corrida_a_otra(corrida, monkeypatch) -> None:
    ahora = datetime.now(UTC)
    contraste = {"iguales": 3, "difieren": 1, "vistos": [7]}
    R.escribe_latido(R.LATIDO, {"contraste_publico": contraste})

    def apunta(p):
        p.malos.update({"nuevo": ahora.isoformat(), "viejo": (ahora - 7 * H).isoformat()})
        return {}
    _, p, _ = await corrida.corre(apunta)
    assert p.contraste == contraste
    assert json.loads((corrida.carpeta / "publico-malos.json").read_text()) == {"nuevo": ahora.isoformat()}  # pasadas 6 h se olvida
    _, p, _ = await corrida.corre()
    assert p.malos == {"nuevo": ahora.isoformat()}
    monkeypatch.setenv("RECUPERA_PUBLICO", "0")
    _, p, archiva = await corrida.corre()
    assert p is None and archiva


def test_ninguna_prueba_sale_a_la_bolsa_sin_pedirlo() -> None:
    """Lo apaga tests/conftest.py: las que corren run() entero (test_l76a_archivo, test_l76ar_respuestas) bajaban ficheros de Binance."""
    assert not R.publico_activado()


@pytest.mark.parametrize("texto", ["", "{", "[]", "3", '{"contraste_publico": 4}'])
def test_un_fichero_roto_no_para_la_corrida(tmp_path, texto) -> None:
    (tmp_path / "f").write_text(texto)
    assert R.contraste_del_latido(tmp_path / "f") is None and R.contraste_del_latido(tmp_path / "no") is None
    assert R.lee_malos(tmp_path / "no") == {}
    malos = R.lee_malos(tmp_path / "f")
    assert not R.Publico(malos=malos).es_malo("x", datetime.now(UTC))


# --------------------------------------------------------------------------------------------- K04


@pytest.mark.parametrize("feed,exchange,edad,lo_dice", [
    ("funding_rate", "binance", 30 * H, True), ("open_interest_5min", "bybit", 30 * H, True), ("open_interest_5min", "binance", 30 * H, False),
    ("long_short_ratio", "binance", 30 * H, False), ("ohlcv_5min", "binance", 30 * H, False), ("funding_rate", "binance", 23 * H, False),
])
async def test_k04_dice_las_que_nadie_rellena(esquema, k04, feed, exchange, edad, lo_dice) -> None:  # noqa: F811
    _, c = esquema
    ini = datetime.now(UTC).replace(second=0, microsecond=0) - edad
    await record_data_gap(c, feed=feed, feed_class="cadence", exchange=exchange, market="perpetual", symbol=BTC, granularity="5min",
                          start=ini, end=ini + 2 * H, evidence_type="missing_interval", detection_reason="r", detection_source="a",
                          expected_cadence=M5)
    rc, sale = k04()
    assert rc == (1 if edad > 24 * H else 0), sale
    assert ("1 fila(s) son del funding pagado o del interes abierto de Bybit" in sale) is lo_dice, sale
