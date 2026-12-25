"""CAP-10 · f: un minuto del libro sin sus fotos no dice que se oyo entero; la cinta no tiene ese fallo. Con PostgreSQL de verdad."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
from cap9_util import Base
from test_cap9_libro import VENUES, _libros, _salud

from app import libro as lb
from app import orderflow as of


async def _escribe(fotos: dict[int, int], minutos: int) -> tuple[dict, list]:
    """Libros validos todo el rato; `fotos`: minuto -> cuantas de sus 12 llego a hacer el fotografo (si no sale, las 12)."""
    async with Base() as base:
        pool = await base.pool()
        m = int(datetime.now(UTC).timestamp()) // 60 * 60 - 7200
        libros, alm = _libros(m - 30.0), lb.Almacen(m)
        for k in range(minutos):
            for g in range(m + 60 * k, m + 60 * k + 5 * fotos.get(k, 12), lb.FOTO_S):
                for lib in libros:
                    lib.ts_ms = lib.rx_ms = g * 1000
                lb.fotografia(libros, alm, g)
        await lb.vuelca(pool, None, alm, libros, m + 60 * minutos + 3.0, m, _salud())
        cob = {(int(f["ts"].timestamp()) - m) // 60: (f["segundos"], f["fotos"]) for f in await base.conn.fetch(
            "SELECT * FROM libro_cobertura WHERE venue = $1", VENUES[0])}
        huecos = await base.conn.fetch("SELECT (extract(epoch FROM start_ts)::bigint - $1) / 60 AS k, evidence_type, detection_reason, "
                                       "(extract(epoch FROM end_ts)::bigint - $1) / 60 AS fin FROM data_gap "
                                       "WHERE feed = 'libro' AND exchange = $2 ORDER BY 1", m, VENUES[0])
        await pool.close()
        return cob, [tuple(h) for h in huecos]


async def test_f_los_minutos_que_salto_el_reloj_no_dicen_60_segundos():
    """El reloj salta una hora: los libros siguen validos y el fotografo no hizo ni una foto de esos minutos. En la base, 60 s y sin hueco."""
    cob, huecos = await _escribe({1: 0, 2: 0, 3: 0}, 5)
    assert cob == {0: (60, 12), 1: (0, 0), 2: (0, 0), 3: (0, 0), 4: (60, 12)}
    assert [(h[0], h[3], h[1]) for h in huecos] == [(1, 4, "collector_outage")]  # los tres, en un hueco seguido
    assert all("0 fotos de 12: el reloj del servidor salto adelante o no se fotografio" in h[2] for h in huecos)


@pytest.mark.parametrize(("n", "segundos"), [(12, 60), (11, 55), (1, 5), (0, 0)])
async def test_f_el_borde_de_las_doce_fotos(n, segundos):
    cob, huecos = await _escribe({0: n}, 1)
    assert cob == {0: (segundos, n)} and len(huecos) == (n < 12)


@pytest.mark.parametrize(("segundos", "fotos", "da"), [(60, 12, 60), (60, 13, 60), (60, 11, 55), (60, 0, 0), (59, 0, 59), (0, 0, 0), (31, 12, 31)])
def test_f_solo_cambia_el_minuto_que_decia_60(segundos, fotos, da):
    assert lb.con_fotos(segundos, fotos) == da


@pytest.mark.parametrize("salto", [3600, 90, 0])
def test_f_control_la_cinta_no_tiene_ese_fallo(salto):
    """Su cobertura va en la hora de la bolsa: los minutos que salto el reloj salen con 0 s."""
    t0, venue = 1_800_000_000 // 60 * 60, "okx_swap"
    alm = of.Almacen({a: D(10) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), t0)
    alm.abre(venue, t0 - 5, t0 - 6)
    for s in range(-4, 400):
        t = t0 + s
        reloj = t + (salto if s >= 150 else 0)
        ops = [of.Op("BTC", int((t - 0.05) * 1000), D(80000), D("0.01"), D(800), True, str(s + 10), s + 10, 0)]
        alm.anade(venue, ops, reloj, alm.lee(venue, ops, reloj))
    seg = [alm.segundos(venue, "BTC", t0 + 60 * k, t0 + 400 + salto) for k in range(75)]
    assert seg[0] == seg[1] == 60 and not any(seg[8:])


@pytest.mark.parametrize(("fotos", "sale"), [(12, [60]), (11, [55]), (0, [])])
def test_f_la_reposicion_del_minuto_sin_fotos_tampoco_dice_60(fotos, sale):
    """libro_reposicion lleva sus propios segundos: los del mismo minuto, con la misma regla."""
    from test_l67_reposicion import LARGO_A, LARGO_B, T, _bybit, _Uno
    u, alm = _Uno(), lb.Almacen(T)
    u.manda(_bybit("snapshot", 1, LARGO_B, LARGO_A), T - 5.0)
    alm.n_fotos[u.lib.venue, u.lib.activo, T] = fotos
    lb.recoge_reposicion(alm, [u.lib], T, T + 122.0, {})
    assert [x[3] for x in alm.reposicion] == sale
