"""MED-6 item 14 · las vistas de K109 en produccion se CALCULAN de la base y cada una trae su hueco, su minuto corto y su USD.

La falta que escaparia: una vista sin hueco (o sin minuto corto, o sin USD) deja un brazo sin nada que juzgar y sale
VERDE. Aqui se plantan cortes de varios tamanos y lo elegido se vuelve a contar con otra aritmetica."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import CHECKS, arnes, ejecutable, esquema

TABLAS = ("orderflow_cobertura", "orderflow_celda")
PERP = ("binance_usdm", "bybit_linear", "okx_swap", "bitget_usdt")
SPOT = ("binance_spot", "bybit_spot", "okx_spot")
QUIENES = [("BTC", v) for v in PERP] + [("ETH", "deribit_perp")] + [("SOL", v) for v in SPOT]


def _carga(tmp_path, monkeypatch, dsn: str = "", **env):
    monkeypatch.setenv("K109_HARNESS", str(arnes(tmp_path)))
    monkeypatch.setenv("BANCO_DSN", dsn)
    for k, v in {"K109_BASE": "", "K109_DB": "", **env}.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location(f"k109_{uuid.uuid4().hex[:6]}", CHECKS / "K109-footprint.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    if RELOJ:
        de_verdad = m.sql
        monkeypatch.setattr(m, "sql", lambda q: de_verdad(q.replace("now()", f"'{RELOJ:%Y-%m-%dT%H:%M:%SZ}'::timestamptz")))
    return m


RELOJ: datetime | None = None  # la hora que creen que es la prueba y la base; None, la de verdad


@pytest.fixture(params=[None, "19:24", "19:40", "19:59", "20:00"])
def reloj(request, monkeypatch):
    """La prueba, ahora y a esas horas de ayer. De 19:24 a 20:00Z lo de «hace 20 h» acaba al filo de la medianoche, y estas pruebas
    caian cada dia a esa hora: el corte se quedaba fuera del dia del TPO, y el check de verdad tampoco lo encontraba. (A las 19:20, 20:01,
    20:05, 23:35 y 00:00 tambien pasan: no se repiten aqui porque son dos minutos y medio de suite.)"""
    if request.param:
        ayer = datetime.now(UTC) - timedelta(days=1)
        monkeypatch.setitem(globals(), "RELOJ", ayer.replace(hour=int(request.param[:2]), minute=int(request.param[3:]), second=0, microsecond=0))


def _hace(**k) -> datetime:
    return (RELOJ or datetime.now(UTC)).replace(second=0, microsecond=0) - timedelta(**k)


def _hace_20_h() -> datetime:
    """Donde vuelve el corte. A las 00:00 en punto no: el corte entero es de un dia y su minuto corto del siguiente, y ninguna vista de un
    solo dia trae los dos."""
    t = _hace(hours=20)
    return t - timedelta(hours=1) if f"{t:%H%M}" == "0000" else t


async def _planta(con, *cortes: tuple[datetime, int], corto: int = 12, usd: int = 5, venues=None, dias: int = 3) -> None:
    """`dias` dias de cobertura entera y una celda por minuto; cada corte (vuelve, minutos) quita filas y deja corto el
    minuto en que vuelve. Con `venues`, el corte solo es de esos."""
    a, b = _hace(days=dias), _hace(minutes=2)
    for simbolo, venue in QUIENES:
        await con.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) SELECT g, "
                          "$1, $2, 60, 9, true FROM generate_series($3::timestamptz, $4, interval '1 min') g", venue, simbolo, a, b)
        await con.execute("INSERT INTO orderflow_celda SELECT g, $1, $2, 100, 1, 1, $5, 0, 1, 1 FROM "
                          "generate_series($3::timestamptz, $4, interval '1 min') g", venue, simbolo, a, b, usd)
    for vuelve, minutos in cortes:
        for t in TABLAS:
            await con.execute(f"DELETE FROM {t} WHERE ts >= $1 AND ts < $2 AND ($3::text[] IS NULL OR venue = ANY($3))",
                              vuelve - timedelta(minutes=minutos), vuelve, venues)
        await con.execute("UPDATE orderflow_cobertura SET segundos = $2 WHERE ts = $1", vuelve, corto)


async def _cuenta(con, m, vista: str) -> dict:
    """Lo que la vista tiene, contado minuto a minuto y sin usar que_le_falta."""
    e = m.lee_vista(vista)
    paso = {"1m": 1, "5m": 5, "15m": 15}[e["marco"]]
    h = datetime.fromisoformat(e["hasta"].replace("Z", "+00:00"))
    assert int(h.timestamp()) % (paso * 60) == 0, vista  # la pagina ignora un hasta que no cae en su vela
    if e.get("modo") == "tpo":
        inicio = e.get("sesion", "00:00-").split("-")[0]
        d = h.replace(hour=int(inicio[:2]), minute=0)
        d = d if d < h else d - timedelta(days=1)
    else:
        d = h - timedelta(minutes=paso * int(re.search(r"/ver=(\d+)", vista)[1]))
    venues = sorted(m.FAMILIAS[e["familia"]])
    filas = await con.fetch("SELECT ts, segundos FROM orderflow_cobertura WHERE symbol=$1 AND venue=ANY($2) AND ts>=$3 AND "
                            "ts<$4", e["activo"], venues, d, h)
    con_fila = {f["ts"] for f in filas}
    velas = [d + timedelta(minutes=paso * i) for i in range(int((h - d) / timedelta(minutes=paso)))]
    usd = await con.fetchval("SELECT sum(compra_usd + venta_usd) FROM orderflow_celda WHERE symbol=$1 AND venue=ANY($2) AND "
                             "ts>=$3 AND ts<$4", e["activo"], venues, d, h)
    return {"huecos": sum(not any(v + timedelta(minutes=k) in con_fila for k in range(paso)) for v in velas),
            "cortos": sum(f["segundos"] < 60 for f in filas), "usd": usd or 0, "hasta": h}


async def test_con_un_corte_de_dos_horas_salen_las_nueve_y_cada_una_trae_lo_suyo(tmp_path, monkeypatch, reloj):
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, (_hace_20_h(), 126))
        m, nomed, info = _carga(tmp_path, monkeypatch, dsn), [], []
        vistas = m.vistas_de_la_base(nomed, info)
        assert not nomed and len(vistas) == len(m.MOLDES) == len(m.VISTAS_BANCO) == 9, nomed
        for vista, fija in zip(vistas, m.VISTAS_BANCO, strict=True):
            c = await _cuenta(con, m, vista)
            assert c["huecos"] and c["cortos"] and c["usd"] > 0 and c["hasta"] <= _hace(minutes=29), (vista, c)
            nueva, vieja = m.lee_vista(vista), m.lee_vista(fija)  # el mismo activo, marco, familia, unidad y capas
            for x in (nueva, vieja):
                for k in ("hasta", "fijo", "sesion"):
                    x[k] = bool(x.get(k))
            assert nueva == vieja
    assert [x for x in info if x.startswith("(vista)")] == info and len(info) == 9


async def test_una_vista_sin_hueco_se_rechaza(tmp_path, monkeypatch):
    """EL CONTROL. La misma ventana corrida fuera del corte, sin su minuto corto o sin USD: se dice lo que falta."""
    async with esquema(*TABLAS) as (con, dsn):
        vuelve = _hace(hours=20)
        await _planta(con, (vuelve, 126))
        m = _carga(tmp_path, monkeypatch, dsn)
        b = int(vuelve.timestamp())
        hueco, corto = "una vela de 1m entera sin fila de cobertura", "un minuto de menos de 60 s"
        ventanas = [(b - 540, b + 540), (b, b + 540), (b + 60, b + 600), (b - 540, b), (b - 60, b + 60)]
        assert m.que_le_falta("BTC", "perp", "1m", ventanas) == [
            [], [hueco], [hueco, corto], [corto, "USD"], []]
        await con.execute("UPDATE orderflow_celda SET compra_usd = 0, venta_usd = 0")
        assert m.que_le_falta("BTC", "perp", "1m", ventanas[:1]) == [["USD"]]
        assert m.que_le_falta("BTC", "perp", "1m", []) == []


async def test_sin_ningun_corte_se_miran_igual_y_los_brazos_sin_sujeto_son_sin_ocasion(tmp_path, monkeypatch):
    """CER-2: antes no se miraba ninguna. Ahora las nueve, de lo mas reciente ya acabado, y el hueco nunca sale aprobado."""
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con)
        m, nomed, info = _carga(tmp_path, monkeypatch, dsn), [], []
        vistas = m.vistas_de_la_base(nomed, info)
        assert len(vistas) == 9
        for vista in vistas:
            c = await _cuenta(con, m, vista)
            assert c["usd"] > 0 and not c["huecos"] and not c["cortos"] and _hace(hours=6) < c["hasta"] <= _hace(minutes=29), (vista, c)
    assert [x.split(":")[0] for x in nomed] == ["(vista) SIN OCASION las velas", "(vista) SIN OCASION el TPO"], nomed
    assert all("una vela entera sin cobertura" in x and "menos de 60 s" in x for x in nomed)
    assert all("SIN JUZGAR en ella" in x for x in info) and len(info) == 9


async def test_un_corte_de_tres_minutos_da_para_1m_y_no_para_5m(tmp_path, monkeypatch, reloj):
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, (_hace(hours=20).replace(minute=33), 3))
        m, nomed, info = _carga(tmp_path, monkeypatch, dsn), [], []
        vistas = m.vistas_de_la_base(nomed, info)
        for vista in vistas:  # CER-2: las de 5 y 15 min se miran sin su hueco, que ya juzgan las de 1 min
            c = await _cuenta(con, m, vista)
            assert c["huecos"] == (3 if m.lee_vista(vista)["marco"] == "1m" else 0) and c["cortos"] and c["usd"] > 0, (vista, c)
    assert len(vistas) == 9 and not nomed, nomed
    sin = [x for x in info if "SIN JUZGAR en ella: una vela de" in x]
    assert len(sin) == 4 and not [x for x in sin if " 1m " in x.split("]")[0]], sin


async def test_el_ultimo_minuto_corto_y_el_usd_tambien_se_exigen(tmp_path, monkeypatch, reloj):
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, (_hace(hours=20), 126), corto=60)
        m, nomed = _carga(tmp_path, monkeypatch, dsn), []
        assert len(m.vistas_de_la_base(nomed, [])) == 9 and len(nomed) == 2, nomed
        assert all("SIN OCASION" in x and x.endswith("trae un minuto de menos de 60 s") for x in nomed), nomed
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, (_hace(hours=20), 126), usd=0)
        m, nomed = _carga(tmp_path, monkeypatch, dsn), []
        assert m.vistas_de_la_base(nomed, []) == [] and len(nomed) == 9 and all("SIN VISTA" in x and "USD" in x for x in nomed)


async def test_se_toma_el_corte_mas_reciente_que_sirve(tmp_path, monkeypatch):
    """Uno de ayer entero y otro de hace 20 min: el segundo aun se escribe. Con uno de hace 6 h y de 126 min, ese."""
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, (_hace(hours=40), 126), (_hace(minutes=20), 60))
        m = _carga(tmp_path, monkeypatch, dsn)
        vista = m.vistas_de_la_base([], [])[0]
        assert abs((await _cuenta(con, m, vista))["hasta"] - _hace(hours=40)) < timedelta(minutes=15), vista
        for t in TABLAS:
            await con.execute(f"DELETE FROM {t}")
        await _planta(con, (_hace(hours=40), 126), (_hace(hours=6), 126))
        vista = m.vistas_de_la_base([], [])[0]
        assert abs((await _cuenta(con, m, vista))["hasta"] - _hace(hours=6)) < timedelta(minutes=15), vista


async def test_que_calle_un_solo_venue_no_es_un_hueco(tmp_path, monkeypatch):
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, (_hace(hours=20), 126), venues=["okx_swap", "okx_spot"])
        m, nomed = _carga(tmp_path, monkeypatch, dsn), []
        for vista in m.vistas_de_la_base(nomed, []):
            assert not (await _cuenta(con, m, vista))["huecos"], vista
        assert len(nomed) == 2 and all("una vela entera sin cobertura" in x for x in nomed), nomed


def _k102(tmp_path) -> None:
    (tmp_path / "K102-mesa.py").write_text(
        "class SystemExit2(Exception):\n    pass\n\n\ndef binario_chromium():\n    return 'doble'\n", encoding="utf-8")


def _sonda(m, tmp_path, monkeypatch) -> list[str]:
    """juzga() entera con la pagina doblada: solo se mira QUE vistas abre y que dice."""
    _k102(tmp_path)
    vistas = []

    async def mira(_K, vista, _cab):
        vistas.append(vista)
        return {"pintado": {}, "peticiones": [], "excepciones": []}
    monkeypatch.setattr(m, "AQUI", tmp_path)
    monkeypatch.setattr(m, "cabecera", dict)
    monkeypatch.setattr(m, "raiz", lambda: "https://140")
    monkeypatch.setattr(m, "hay_pagina", lambda *_: 200)
    monkeypatch.setattr(m, "mira", mira)
    monkeypatch.setattr(m, "juzga_vista", lambda *_: {})
    return vistas


async def test_el_check_entero_en_produccion_mira_las_calculadas_y_sin_ellas_es_no_medido(tmp_path, monkeypatch, capsys, reloj):
    import asyncio
    async with esquema(*TABLAS) as (con, dsn):
        await _planta(con, (_hace(hours=20), 126))
        m = _carga(tmp_path, monkeypatch, dsn)
        miradas = _sonda(m, tmp_path, monkeypatch)
        assert await asyncio.to_thread(m.juzga) == 0 and len(miradas) == 9
        assert not [v for v in miradas if "2026-10-17" in v], "mira las fijas, sin celdas en 140 desde el 2026-11-16"
        for t in TABLAS:
            await con.execute(f"DELETE FROM {t}")
        await _planta(con)  # CER-2: sin ningun corte se miran las nueve, y ni asi es VERDE
        capsys.readouterr()
        miradas.clear()
        assert await asyncio.to_thread(m.juzga) == 2 and len(miradas) == 9
        assert capsys.readouterr().out.startswith("SIN OCASION: K109 · las velas: ninguna vista")
        monkeypatch.setattr(m, "juzga_vista", lambda _v, _w, rojos, *_: rojos.append("(F) mal"))
        assert await asyncio.to_thread(m.juzga) == 1, "un rojo no lo tapa la falta de ocasion"
        monkeypatch.setattr(m, "juzga_vista", lambda _v, _w, _r, nomed, _i: nomed.append("(P) la sonda no pudo"))
        capsys.readouterr()
        assert await asyncio.to_thread(m.juzga) == 2 and capsys.readouterr().out.startswith("NO MEDIDO: K109 · ")
        await con.execute("DELETE FROM orderflow_celda")
        capsys.readouterr()
        miradas.clear()
        assert await asyncio.to_thread(m.juzga) == 2 and not miradas
        assert capsys.readouterr().out.startswith("NO MEDIDO: K109 · (vista) [BTC 1m perp] SIN VISTA")
        ejecutable(tmp_path / "harness/bin/prodsql", "#!/bin/sh\necho 'ssh: caido' >&2\nexit 255\n")
        assert await asyncio.to_thread(m.juzga) == 2
        assert "NO MEDIDO (CANAL): no se pudieron calcular las vistas" in capsys.readouterr().out


def test_el_banco_sigue_con_las_nueve_fijas_de_sus_celdas(tmp_path, monkeypatch):
    m = _carga(tmp_path, monkeypatch, K109_BASE="http://127.0.0.1:1")
    miradas = _sonda(m, tmp_path, monkeypatch)
    m.juzga()
    assert len(miradas) == 9
    assert hashlib.sha256(json.dumps(miradas).encode()).hexdigest()[:16] == "51bc2d050608e661"


@pytest.mark.parametrize("b", ["2026-12-22T00:10:00Z", "2026-12-22T12:06:00Z", "2026-12-21T23:59:00Z"])
def test_la_sesion_a_medida_rodea_la_vuelta_tambien_de_noche(tmp_path, monkeypatch, b):
    m = _carga(tmp_path, monkeypatch)
    t = m.epoch(b)
    molde = next(x for x in m.MOLDES if "{s0}" in x["hash"])
    ((vista, desde, hasta),) = m.candidatas(molde, [(t - 7200, t)], t + 5 * 86400)
    assert desde < t < hasta == desde + 4 * 3600 and m.iso_s(hasta) in vista, vista
