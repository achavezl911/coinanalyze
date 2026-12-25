"""OJO5-14. El aviso de retraso inventa la hora de la ultima vela de un activo que no tiene ninguna en la ventana que mira el
centinela: dice la del borde de su propia consulta (Bot.tic_centinela, `dias[0] - CALIENTA - 1`), y lo mismo /estado."""

import re

import pytest
from comun import ENTORNO, Mundo, base, sv  # noqa: F401
from test_bot import _filas

from app.bot import centinela as cen

DIA = 29_870_000 // 1440 * 1440


async def _aviso(db, monkeypatch, ultima_sol: int):
    """BTC y ETH al dia; la ultima vela de SOL es la de `ultima_sol`. El tic, a las 12:00Z. -> (el aviso, su hora de verdad)."""
    ahora = DIA + 720
    filas = _filas(DIA - 2 * 1440, 2 * 1440 + 720)
    await db.executemany(
        "INSERT INTO ohlcv VALUES (to_timestamp($1::bigint * 60), $2, '1min', $3, $4, $5, $6::float8 + $7::float8, $6)",
        [(m, cen.SIMBOLO[a], *x) for a, f in filas.items() for m, x in f.items() if a != "SOLUSDT" or m <= ultima_sol])
    mundo = Mundo([])
    bot = sv.Bot(ENTORNO, db, mundo.http())
    monkeypatch.setattr(sv.time, "time", lambda: ahora * 60 + 20)
    await bot.tic_centinela()
    aviso, = [x for x in mundo.textos if x.startswith("SOL: velas de 1 min con")]
    minutos, hora = re.search(r"con (\d+) min de retraso \(la ultima, (\d\d:\d\d)Z\)", aviso).groups()
    assert bot.estado["datos"]["activos"]["SOLUSDT"]["ultima_vela"] == hora + "Z"  # y /estado dice la misma
    return int(minutos), hora, f"{ultima_sol // 60 % 24:02d}:{ultima_sol % 60:02d}", ahora - ultima_sol - 1


async def test_control_la_ultima_dentro_de_la_ventana(base, monkeypatch):  # noqa: F811
    minutos, hora, real, retraso = await _aviso(base, monkeypatch, DIA + 100)
    assert (minutos, hora) == (retraso, real)


@pytest.mark.parametrize("hace", [600, 1000])
async def test_la_ultima_fuera_de_la_ventana(base, monkeypatch, hace):  # noqa: F811
    """BOT-1, decision del operador: fuera de lo que mira no busca la hora, dice «mas de N min» y ninguna hora. La revision
    pedia la de verdad, y su forma sigue en `_aviso`, que ya no encuentra ninguna que comprobar."""
    with pytest.raises(AttributeError):  # el aviso no trae «N min de retraso (la ultima, HH:MMZ)»
        await _aviso(base, monkeypatch, DIA - hace)
    texto = await base.fetchval("SELECT detalle->>'texto' FROM bot_evento WHERE tipo = 'vigia'")
    minutos = int(re.search(r"^SOL: velas de 1 min con mas de (\d+) min de retraso:", texto).group(1))
    assert minutos <= hace + 720 - 1 and not re.search(r"\d\d:\d\d", texto), texto
