"""PAN3-N6 · los niveles de sesion de /api/reference-levels van con las horas de /flujo, que son las de cada plaza en su fecha, y una sesion
esta en curso solo entre su principio y su fin. Los bordes se comparan con lo escrito a mano en tests/js/fixtures/sesiones_plazas.json."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from slc_base import MIN, SEG, S, mercado

from app import orderflow_lectura
from app import scalp_logic as sl

PLAZAS = json.loads((Path(__file__).parent / "js/fixtures/sesiones_plazas.json").read_text(encoding="utf-8"))
# Los dias en que cambia Londres, con el de antes y el de despues, y las dos semanas en que Nueva York ya ha cambiado y Londres no
DIAS = [date(2026, 3, d) for d in (7, 8, 10, 27, 28, 29, 30)] + [date(2026, 10, d) for d in (24, 25, 26, 28, 31)] + [date(2026, 11, 1), date(2026, 11, 2), date(2026, 12, 25)]
HORAS = {date(2026, 3, 10): ("08:00-17:00", "13:30-20:00"), date(2026, 3, 28): ("08:00-17:00", "13:30-20:00"), date(2026, 3, 29): ("07:00-16:00", "13:30-20:00"),
         date(2026, 10, 24): ("07:00-16:00", "13:30-20:00"), date(2026, 10, 25): ("08:00-17:00", "13:30-20:00"), date(2026, 11, 2): ("08:00-17:00", "14:30-21:00")}


def _a_la_hora(monkeypatch, hora):
    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return hora.astimezone(tz)

    monkeypatch.setattr(sl, "datetime", Reloj)


def _escrita(plaza: str, dia: date) -> list[datetime]:
    if plaza == "asia":
        horas = ("00:00", "08:00")
    else:
        horas = [x for x in PLAZAS[plaza] if x[0] <= dia.isoformat()][-1][1:]
    return [datetime.fromisoformat(f"{dia}T{h}").replace(tzinfo=UTC) for h in horas]


async def _siembra(c, dia: date) -> None:
    """Una vela por minuto de ese dia UTC: su maximo es 1000 + el minuto, y su minimo 5000 - el minuto."""
    await c.execute("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) SELECT $2::timestamptz + k * interval '1 minute', $1,"
                    " '1min', 500, 1000 + k, 500 - 0.01 * k, 500, 10, 5, 1, 1 FROM generate_series(0, 1439) k", S, datetime(dia.year, dia.month, dia.day, tzinfo=UTC))


@pytest.mark.asyncio
@pytest.mark.parametrize("dia", DIAS, ids=str)
async def test_cada_sesion_con_las_horas_de_su_plaza_ese_dia(monkeypatch, dia):
    _a_la_hora(monkeypatch, datetime(dia.year, dia.month, dia.day, 23, 59, tzinfo=UTC))
    async with mercado("ohlcv") as c:
        await _siembra(c, dia)
        ses = (await sl.reference_levels(c, S))["sessions_today_utc"]
    for nombre, plaza in (("asia", "asia"), ("london", "europa"), ("new_york", "eeuu")):
        ini, fin = _escrita(plaza, dia)
        dura, primero = int((fin - ini).total_seconds() // 60), ini.hour * 60 + ini.minute
        assert ses[nombre] == {
            "high": 1000.0 + primero + dura - 1, "low": 500 - 0.01 * (primero + dura - 1), "window_utc": f"{ini:%H:%M}-{fin:%H:%M}",
            "velas": dura, "velas_posibles": dura, "duracion_min": dura, "en_curso": False}, nombre
        # y es la misma sesion que sirve /flujo
        if nombre != "asia":
            assert orderflow_lectura.instancias(orderflow_lectura.sesion_de(plaza), ini, fin) == [(ini, fin)]
    if dia in HORAS:
        assert (ses["london"]["window_utc"], ses["new_york"]["window_utc"]) == HORAS[dia]


@pytest.mark.asyncio
@pytest.mark.parametrize("dia", [date(2026, 3, 28), date(2026, 3, 29), date(2026, 10, 25), date(2026, 12, 25)], ids=str)
@pytest.mark.parametrize("nombre", ["london", "new_york"])
async def test_en_curso_solo_entre_su_principio_y_su_fin(monkeypatch, dia, nombre):
    """El caso de produccion del 2026-12-25 02:29Z: Londres, sin una vela y sin haber abierto, decia que estaba en curso."""
    ini, fin = _escrita({"london": "europa", "new_york": "eeuu"}[nombre], dia)
    for hora, dentro in ((ini - 3 * 60 * MIN, False), (ini - SEG, False), (ini, True), (ini + SEG, True), (fin - SEG, True), (fin, False), (fin + SEG, False)):
        _a_la_hora(monkeypatch, hora)
        async with mercado("ohlcv") as c:
            s = (await sl.reference_levels(c, S))["sessions_today_utc"][nombre]
        assert s["en_curso"] is dentro, (hora, s)
        assert (s["velas_posibles"] == 0) is (hora < ini + MIN)


def test_una_sola_tabla():
    """Quitar una hora de aqui la quita de los dos sitios."""
    from app import sesiones_plaza

    assert orderflow_lectura.SESIONES is sesiones_plaza.SESIONES and not hasattr(sl, "_SESSIONS_UTC")
    for dia in (date(2026, 1, 1) + timedelta(days=k) for k in range(730)):
        for nombre, (ini, fin) in sesiones_plaza.de_hoy(dia).items():
            assert ini.date() == dia == (fin - SEG).date(), nombre  # las tres caben en su dia UTC
            assert (ini, fin) == orderflow_lectura._sesion_del(orderflow_lectura.sesion_de(sesiones_plaza.NIVELES[nombre]), dia)
