"""MED-6 item 9 · K83 exige futuros solo donde futures_trades_agg llega a los segundos que la aplicacion exige.

La falta que escaparia: creerse la razon que publica la respuesta. Aqui la respuesta miente a proposito y el check sigue
contando en la base. El umbral es el de la aplicacion, y el borde se prueba con un segundo a cada lado."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import CHECKS, arnes, corre, esquema

from app import metrics, scalp_logic

K83 = next(CHECKS.glob("K83-*.sh")).name
SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
API = """#!/bin/sh
case "$1" in
  *cvd-matrix*) cat "$RESPUESTAS/cvd-${1##*=}.json" ;;
  *delta-matrix*) cat "$RESPUESTAS/delta-${1##*=}.json" ;;
esac
"""
HORAS = 36


async def _planta(con, faltan: dict[str, int] | None = None, tablas=("futures",)) -> datetime:
    """36 h de agregado y 13 h de realtime de los tres, a un as_of de 20 s pasado el minuto; de cada simbolo se quitan
    los `faltan` segundos en las ultimas 24 h: minutos sin fila, y el resto en uno corto. En 24 h el agregado debe 1439."""
    t = datetime.now(UTC).replace(second=20, microsecond=0) - timedelta(minutes=1)
    for tabla in tablas:
        # las columnas de tamano se llaman distinto en cada tabla, y ninguna cuenta aqui
        en_agg, en_rt = (("large_buy_usd, large_sell_usd", "large_buy_usd, large_sell_usd") if tabla == "futures" else
                         ("inst_buy_usd, inst_sell_usd, mid_buy_usd, mid_sell_usd, retail_buy_usd, retail_sell_usd",
                          "inst_buy_usd, inst_sell_usd"))
        for s in SIMBOLOS:
            quien = s if tabla == "futures" else s.split("USDT")[0]
            await con.execute(
                f"INSERT INTO {tabla}_trades_agg(ts, symbol, exchange, interval, buy_vol_usd, sell_vol_usd, {en_agg}, "
                f"trade_count, covered_seconds, venue_count) SELECT g, $1, 'combined', '1min', 2, 1{', 0' * len(en_agg.split())}, "
                "5, 60, 2 FROM generate_series($2::timestamptz, $3::timestamptz, interval '1 min') g",
                quien, t.replace(second=0) - timedelta(hours=HORAS), t.replace(second=0) - timedelta(minutes=1))
            await con.execute(
                f"INSERT INTO {tabla}_trades_realtime(ts, symbol, exchange, buy_vol_usd, sell_vol_usd, {en_rt}, "
                "trade_count, last_px, last_event_ms, venue_count) SELECT g, $1, 'combined', 2, 1, 0, 0, 5, "
                "100, (extract(epoch FROM g) * 1000)::bigint, 2 FROM (SELECT generate_series($2::timestamptz - interval "
                "'13 hours', $2 - interval '1 min', interval '1 min') UNION ALL SELECT generate_series(date_trunc('minute',$2), $2 + interval "
                "'20 min', interval '1 second')) x(g)", quien, t)
    for s, seg in (faltan or {}).items():
        minutos, resto = divmod(seg, 60)
        a = t.replace(second=0) - timedelta(hours=20)
        await con.execute("DELETE FROM futures_trades_agg WHERE symbol=$1 AND ts >= $2 AND ts < $3", s, a,
                          a + timedelta(minutes=minutos))
        await con.execute("UPDATE futures_trades_agg SET covered_seconds=$3 WHERE symbol=$1 AND ts=$2", s,
                          a + timedelta(minutes=minutos), 60 - resto)
    return t


def _respuestas(tmp_path, t: datetime, callan: tuple = (), cvd: dict | None = None, delta: dict | None = None,
                razon="insufficient_retention"):
    """Las dos respuestas de cada simbolo; los de `callan` publican la ventana de 24 h con el futuro a null."""
    iso = t.isoformat()
    for s in SIMBOLOS:
        nulo = s in callan
        ventanas = {lab: {"window_seconds": seg, "spot": -5.0, "futures": 7.0, "futures_status": {"reason": None}}
                    for lab, seg in (("4h", 14400), ("8h", 28800), ("24h", 86400))}
        ventanas["3d"] = {"window_seconds": 259200, "spot": None, "futures": None, "futures_status": {"reason": razon}}
        if nulo:
            ventanas["24h"].update(futures=None, futures_status={"reason": razon})
        filas = [{"window": w, "as_of": iso, "spot_delta": -5.0, "fut_delta": None if nulo and w == "1d" else 7.0,
                  "futures_coverage_status": "partial" if nulo else "complete"} for w in ("4h", "8h", "1d")]
        (tmp_path / f"cvd-{s}.json").write_text(json.dumps({"as_of": iso, "windows": ventanas, **(cvd or {})}))
        (tmp_path / f"delta-{s}.json").write_text(json.dumps([{**f, **(delta or {})} for f in filas]))


def _corre(tmp_path, dsn):
    return corre(tmp_path, K83, dsn=dsn, RESPUESTAS=str(tmp_path))


TABLAS = ("futures_trades_agg", "futures_trades_realtime")


async def test_todo_servido_es_verde_y_no_habla_de_segundos(tmp_path):
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS) as (con, dsn):
        _respuestas(tmp_path, await _planta(con))
        rc, sale = _corre(tmp_path, dsn)
    assert rc == 0 and "las 3 ventanas elegibles" in sale and "98 %" not in sale, sale


async def test_la_noche_del_22_no_se_acusa(tmp_path):
    """Futuro al 96.67 % de sus segundos y null: es lo que tiene que hacer. Con las otras dos servidas, VERDE y lo dice;
    con las tres cortas no queda nada que juzgar: NO MEDIDO con la cobertura."""
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS) as (con, dsn):
        corto = {SIMBOLOS[0]: 2875}  # 86340 - 2875 = 96.67 %
        _respuestas(tmp_path, await _planta(con, corto), callan=SIMBOLOS[:1])
        rc, sale = _corre(tmp_path, dsn)
        assert rc == 0 and "las 2 ventanas elegibles" in sale and "BTC 24h 96.67 %" in sale, sale
        for t in TABLAS:
            await con.execute(f"DELETE FROM {t}")
        _respuestas(tmp_path, await _planta(con, dict.fromkeys(SIMBOLOS, 2875)), callan=SIMBOLOS)
        rc, sale = _corre(tmp_path, dsn)
    assert rc == 2 and "le faltan segundos dentro" in sale and sale.count("24h 96.67 %") == 3, sale


@pytest.mark.parametrize("razon", ["insufficient_retention", "insufficient_coverage", None])
async def test_el_defecto_original_es_rojo_diga_lo_que_diga_la_respuesta(tmp_path, razon):
    """La base tiene los segundos y la respuesta calla: ROJO, tambien si la respuesta jura que le falta cobertura."""
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS) as (con, dsn):
        _respuestas(tmp_path, await _planta(con), callan=SIMBOLOS[1:2], razon=razon)
        rc, sale = _corre(tmp_path, dsn)
    assert rc == 1 and "cvd_matrix de ETH calla futuros en 24h" in sale, sale
    assert "la matriz de delta que PINTA el panel calla futuros en 1d" in sale, sale


@pytest.mark.parametrize(("faltan", "exigible"), [(1726, True), (1727, False)])
async def test_el_borde_del_98_es_el_de_la_aplicacion(tmp_path, faltan, exigible):
    """0.98 x 1439 min = 84613.2 s: con 1726 de menos se exige y con 1727 no. La aplicacion decide lo mismo."""
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS) as (con, dsn):
        t = await _planta(con, {SIMBOLOS[0]: faltan})
        _respuestas(tmp_path, t, callan=SIMBOLOS[:1])
        rc, sale = _corre(tmp_path, dsn)
        suya = await scalp_logic.futures_flow_windows(con, SIMBOLOS[0], (("24h", 86400),), t)
    assert suya["24h"]["combined"]["complete"] is exigible
    assert rc == (1 if exigible else 0), sale


async def test_un_minuto_repetido_en_otro_venue_o_sin_marca_no_suma(tmp_path):
    """Solo cuenta lo combinado de los dos venues, y un covered_seconds NULL son 0 segundos, como en la aplicacion."""
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS) as (con, dsn):
        t = await _planta(con, {SIMBOLOS[0]: 1680})
        a = t.replace(second=0) - timedelta(hours=20)
        await con.execute(
            "INSERT INTO futures_trades_agg SELECT g, $1, 'binance', '1min', 1, 1, 0, 0, 1, 60, 1 FROM "
            "generate_series($2::timestamptz, $2 + interval '27 min', interval '1 min') g", SIMBOLOS[0], a)
        await con.execute("UPDATE futures_trades_agg SET covered_seconds=NULL WHERE symbol=$1 AND ts=$2 AND "
                          "exchange='combined'", SIMBOLOS[0], a - timedelta(minutes=5))
        _respuestas(tmp_path, t, callan=SIMBOLOS[:1])
        rc, sale = _corre(tmp_path, dsn)
    assert rc == 0 and "BTC 24h 97.98 %" in sale, sale  # 1680 + 60 de 86340


async def test_servir_lo_que_no_tiene_segundos_rompe_el_control_negativo(tmp_path):
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS) as (con, dsn):
        _respuestas(tmp_path, await _planta(con, {SIMBOLOS[0]: 2875}))
        rc, sale = _corre(tmp_path, dsn)
    assert rc == 2 and "CONTROL NEGATIVO ROTO en BTC -- 24h sirve futuros con el 96.67 % de sus segundos" in sale, sale


@pytest.mark.parametrize("roto", [{"cvd": {"as_of": None}}, {"cvd": {"as_of": "now()'; --"}}, {"delta": {"as_of": None}}])
async def test_sin_as_of_no_se_sabe_que_contar(tmp_path, roto):
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS) as (con, dsn):
        _respuestas(tmp_path, await _planta(con), **roto)
        rc, sale = _corre(tmp_path, dsn)
    assert rc == 2 and "as_of" in sale and "no se sabe que ventana contar" in sale, sale


async def test_con_la_forma_de_verdad_de_las_dos_rutas(tmp_path):
    """Las respuestas las escribe la aplicacion sobre la misma base: con los segundos sirve (VERDE) y sin ellos calla y
    no se le acusa. Es la forma real de cvd-matrix y delta-matrix, no la que yo supongo."""
    arnes(tmp_path, api=API)
    async with esquema(*TABLAS, "spot_trades_agg", "spot_trades_realtime") as (con, dsn):
        t = await _planta(con, {SIMBOLOS[2]: 2875}, tablas=("futures", "spot"))
        for s in SIMBOLOS:
            cvd = await scalp_logic.cvd_matrix(con, s, t)
            delta = await scalp_logic.delta_matrix(con, s, [("4h", 14400), ("8h", 28800), ("1d", 86400)], t)
            (tmp_path / f"cvd-{s}.json").write_text(json.dumps(cvd, default=str))
            (tmp_path / f"delta-{s}.json").write_text(json.dumps(delta, default=str))
        rc, sale = _corre(tmp_path, dsn)
    assert rc == 0 and "SOL 24h 96.67 %" in sale and "las 2 ventanas elegibles" in sale, sale


def test_el_umbral_del_check_es_el_de_la_aplicacion():
    texto = (CHECKS / K83).read_text(encoding="utf-8")
    assert float(re.search(r"^COBERTURA_MINIMA=([0-9.]+)$", texto, re.M)[1]) == metrics.COBERTURA_MINIMA
