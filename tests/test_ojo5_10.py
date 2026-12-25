"""OJO5-10. Bot.carga solo recuerda los veredictos de los ultimos 30 dias: una posicion abierta hace mas se evalua (se paga)
otra vez al reiniciar como «posicion nueva», y al cerrar se puntua con ese veredicto tardio y no con el de la apertura."""

import time

import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401


async def _reinicia(db, monkeypatch, dias: int):
    t = int(time.time() * 1000) // M * M
    abierta = t - dias * 86_400_000
    mundo = Mundo([pos(150, abierta, marca=151, stop=140)])
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    bot.cargado = True
    await tic(bot, monkeypatch, t - 2 * M)
    await bot.latido()
    assert await db.fetchval("SELECT count(*) FROM bot_evaluacion WHERE tipo = 'veredicto'") == 1
    # el veredicto se dio al abrir, hace `dias`: la fila es solo-anadir, asi que se le cambia la hora sin su disparador
    await db.execute("ALTER TABLE bot_evaluacion DISABLE TRIGGER USER")
    await db.execute("UPDATE bot_evaluacion SET ts = now() - make_interval(days => $1)", dias)
    await db.execute("ALTER TABLE bot_evaluacion ENABLE TRIGGER USER")
    pagadas = mundo.cuenta.get("messages", 0)
    for n in range(2):  # dos reinicios
        bot = sv.Bot(ENTORNO, db, mundo.http())
        await bot.carga()
        bot.cargado = True
        await tic(bot, monkeypatch, t + n * M)
        await bot.latido()
    motivos = [r[0] for r in await db.fetch("SELECT detalle->>'motivo' FROM bot_evaluacion WHERE tipo = 'veredicto' ORDER BY ts")]
    return motivos, mundo.cuenta.get("messages", 0) - pagadas


async def test_control_a_los_29_dias_no_se_repite(base, monkeypatch):  # noqa: F811
    assert await _reinicia(base, monkeypatch, 29) == (["posicion nueva"], 0)


@pytest.mark.parametrize("dias", [31])
async def test_a_los_31_dias_tampoco(base, monkeypatch, dias):  # noqa: F811
    motivos, pagadas = await _reinicia(base, monkeypatch, dias)
    assert pagadas == 0, f"la misma posicion, evaluada {len(motivos)} veces como {motivos}; {pagadas} llamadas pagadas de mas"
