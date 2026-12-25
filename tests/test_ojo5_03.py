"""OJO5-03. El informe semanal se da por enviado ANTES de mandarlo y nadie lo repite: si Telegram lo rechaza una vez, no llega
nunca, /estado dice «llego y se envio» y el interruptor (que mira si hay fila, no si `enviada`) no avisa."""

import pathlib
from datetime import UTC, datetime

import httpx
import pytest
from comun import ENTORNO, Mundo, base, sv  # noqa: F401

from app.bot import vigia


def _sem() -> str:
    return sv.semana_iso(datetime.now(UTC))


async def _lunes(db, tmp_path, rechaza: list):
    """Tres minutos con el informe ya en su carpeta; `rechaza`: las respuestas malas de Telegram, por orden."""
    (tmp_path / f"{_sem()}.txt").write_text("el bot hizo su trabajo", encoding="utf-8")
    mundo = Mundo([])
    malas = list(rechaza)
    mundo.falla.append(lambda ruta, r: malas.pop(0) if ruta.endswith("/sendMessage") and malas else None)
    bot = sv.Bot(ENTORNO | {"BOT_INFORMES": str(tmp_path)}, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    for _ in range(3):
        await bot.tic_informe()
    return bot, [x for x in mundo.textos if x.startswith("INFORME SEMANAL")]


async def _lo_ve_el_vigia(db) -> bool:
    """La consulta y la regla del interruptor (vigia.pasada y vigia.problemas), con todo lo demas sano."""
    fuente = (vigia.__file__)
    assert "tipo = 'informe' AND detalle->>'semana' = $1" in pathlib.Path(fuente).read_text(encoding="utf-8")
    hay = await db.fetchval("SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'informe' AND detalle->>'semana' = $1)", _sem())
    n = datetime.now(UTC).replace(hour=23)
    p = vigia.problemas(n, {"ActiveState": "active", "SubState": "running", "Result": "success"}, None, None, n, True, hay, None)
    return any(k.startswith("informe:") for k in p)


async def test_control_con_telegram_sano_llega_una_vez(base, tmp_path):  # noqa: F811
    bot, llegados = await _lunes(base, tmp_path, [])
    assert len(llegados) == 1 and bot.estado_informe() == f"el de {_sem()} llego y se envio"


@pytest.mark.parametrize("mala", [httpx.Response(429, json={"parameters": {"retry_after": 1}}), httpx.Response(502, text="bad gateway")])
async def test_un_rechazo_de_telegram_no_pierde_el_informe(base, tmp_path, mala):  # noqa: F811
    _bot, llegados = await _lunes(base, tmp_path, [mala])
    assert len(llegados) == 1, "tres minutos con el informe en su carpeta y no llego nunca"


async def test_estado_no_dice_que_se_envio_lo_que_telegram_rechazo(base, tmp_path):  # noqa: F811
    bot, llegados = await _lunes(base, tmp_path, [httpx.Response(502, text="bad gateway")])
    if not llegados:
        assert await base.fetchval("SELECT enviada FROM bot_evento WHERE tipo = 'informe'") is False
        assert "se envio" not in bot.estado_informe(), f"/estado: {bot.estado_informe()}; llegados: {llegados}"


async def test_el_interruptor_ve_que_no_llego(base, tmp_path):  # noqa: F811
    _bot, llegados = await _lunes(base, tmp_path, [httpx.Response(502, text="bad gateway")])
    if not llegados:
        assert await _lo_ve_el_vigia(base), "el informe no llego y el interruptor no avisa"
