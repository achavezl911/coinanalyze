"""VEL-3 · lo que ve de la correccion lo de alrededor: las velas de 4 horas y del dia, K137, la regla de REV-4, healthz, el vigia del bot y el
release anterior si se vuelve a el."""

from __future__ import annotations

import asyncio
import importlib.util
import re
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest
import vel3_bolsa as B
from test_l5b_vuelta_atras import ROOT, _corre, _healthz, _sql, _vuelve, anterior, api, dsn  # noqa: F401 · fixtures
from test_vel3_contraste import _hoy, m  # noqa: F401 · fixtures
from test_vel3_ingesta import _sin_red, bolsa  # noqa: F401 · fixtures
from vel3_bolsa import ETH, MIN

from app import vela_contraste as V
from app.bot import vigia
from app.datos import ohlcv

CUATRO = timedelta(hours=4)


async def _cuatro_horas(m, *, en_el_maximo: bool, atras: int = 1) -> tuple[datetime, datetime]:  # noqa: F811
    """La ultima vela de 4 horas cerrada (o la de antes: `atras` 2), entera, y la que esta en curso. A uno de sus minutos le faltan ordenes; con `en_el_maximo`, tambien la
    del precio mas alto de las cuatro horas."""
    ahora = datetime.now(UTC)
    grande = ahora.replace(hour=ahora.hour // 4 * 4, minute=0, second=0, microsecond=0) - atras * CUATRO
    t = grande + timedelta(minutes=100)
    minutos = {grande + i * MIN: m.bolsa.opera(ETH, grande + i * MIN, 50.0, n=8) for i in range(240)}
    suyas = m.suyas(ETH, t)
    quitada = suyas[3]
    if en_el_maximo:
        quitada["p"] = "151.50"
        minutos[t] = m.bolsa.publica(ETH, t)
    for q in minutos:
        await B.oyen(m.c, ETH, q, m.suyas(ETH, q))
    minutos[t] = B.de([x for x in suyas if x is not quitada])
    await B.guarda(m.c, ETH, minutos)
    await m.c.execute("DELETE FROM ohlcv WHERE interval = 'daily'")  # solo tiene parte del dia
    await m.c.execute(B.VELA_SQL, grande + atras * CUATRO, ETH, "4hour", 100.0, 101.0, 99.0, 100.0, 1.0, 0.5, 2, 1)
    return grande, t


async def _no_suman(m) -> list[str]:  # noqa: F811
    """La primera cuenta de K137, con su consulta: las gruesas que no son lo que suman las finas."""
    guion = importlib.util.spec_from_file_location("k137", ROOT / "harness/checks/K137-velas.py")
    k137 = importlib.util.module_from_spec(guion)
    guion.loader.exec_module(k137)
    filas = [f[0] for f in await m.c.fetch(k137.SUMAS_SQL.format(muestra=k137.MUESTRA, volumen=k137.VOLUMEN, apertura=k137.APERTURA))]
    assert any(f.startswith("CUENTA|5min") and f.split("|")[3] != "0" for f in filas), filas  # hubo pareja que comparar
    return [f for f in filas if f.startswith("MAL|")]


async def test_la_de_4_horas_se_queda_con_su_volumen_de_menos_y_a_nadie_le_importa(m):  # noqa: F811
    """Menos del 1 % de su volumen: ni K137 ni la pasada de `daily` (REV-4) la tocan."""
    grande, _ = await _cuatro_horas(m, en_el_maximo=False)
    antes = await m.vela(t=grande, intervalo="4hour")
    assert (await m.v.pasada()).corregidas == 1
    assert (await ohlcv.rehechas(m.c, ETH, "4hour", datetime.now(UTC)))[1] == [] and await m.vela(t=grande, intervalo="4hour") == antes


@pytest.mark.parametrize("en_el_maximo", [False, True])
async def test_k137_solo_dice_la_gruesa_si_lo_que_faltaba_era_su_maximo(m, en_el_maximo):  # noqa: F811
    grande, _ = await _cuatro_horas(m, en_el_maximo=en_el_maximo, atras=2)
    assert await _no_suman(m) == []  # corta en todos los intervalos a la vez: cuadran
    antes = await m.vela(t=grande, intervalo="4hour")
    assert (await m.v.pasada()).corregidas == 1 and await m.vela(t=grande, intervalo="4hour") == antes
    malas = await _no_suman(m)
    assert len(malas) == en_el_maximo and all("4hour" in x for x in malas), malas


async def test_si_le_faltaba_el_maximo_a_la_ultima_cerrada_la_rehace_la_pasada_de_daily(m):  # noqa: F811
    """REV-4: `daily_agg.asienta` rehace cada hora la ultima cerrada en la que no caben nuestros tramos de 5 minutos."""
    grande, t = await _cuatro_horas(m, en_el_maximo=True)
    antes = await m.vela(t=grande, intervalo="4hour")
    assert antes[1] < 151.5 and (await ohlcv.rehechas(m.c, ETH, "4hour", datetime.now(UTC)))[1] == []
    assert (await m.v.pasada()).corregidas == 1 and (await m.vela(t=t))[1] == 151.5
    assert await m.vela(t=grande, intervalo="4hour") == antes  # esta pasada no la toca
    _, filas = await ohlcv.rehechas(m.c, ETH, "4hour", datetime.now(UTC))
    assert len(await ohlcv.pon_rehechas(m.c, filas)) == 1 and (await m.vela(t=grande, intervalo="4hour"))[1] == 151.5


# ------------------------------------------------------------------------------------------ healthz, el vigia y la vuelta atras
def _late(dsn: str, hace: str) -> None:  # noqa: F811
    async def corre():
        async with asyncpg.create_pool(dsn, min_size=1, max_size=2, server_settings={"timezone": "UTC"}) as pool:
            await (V.Contraste(pool, list(B.TRES)).late() if hace == "late" else V.despide(pool, None))
    asyncio.run(corre())


def test_el_latido_nuevo_no_mueve_healthz_ni_al_vigia_y_se_puede_volver_atras(anterior, dsn, api, tmp_path):  # noqa: F811
    """Con la API del release anterior, que vigila toda fila de latido. Vivo: ok y el vigia no tiene nada que decir. Parado bien, el anterior
    arranca en ok. El control: con la ingesta muerta sin parar la fila se queda, y la orden del manual lo cura."""
    _corre(ROOT, dsn, "entera")
    _sql(dsn, "DELETE FROM pipeline_heartbeat WHERE service = 'api'")
    _late(dsn, "late")
    h = _healthz(api)
    assert h["status"] == "ok" and V.LATIDO in {s["service"] for s in h["services"]} and vigia.fallan_healthz(h) == [], h
    _late(dsn, "despide")
    h, r = _vuelve(anterior, dsn, api, "30", tmp_path)
    assert h["status"] == "ok" and r.returncode == 0 and vigia.fallan_healthz(h) == [], (r.stderr, h)
    _late(dsn, "late")
    h, r = _vuelve(anterior, dsn, api, "30", tmp_path)
    assert h["status"] == "degraded" and r.returncode != 0 and V.LATIDO in r.stderr
    _sql(dsn, re.search(r"`(DELETE FROM pipeline_heartbeat [^`]+)`", (ROOT / "docs/OPERATIONS.md").read_text().split("(VEL-3)\n")[1]).group(1))
    assert _healthz(api)["status"] == "ok"
