"""HAL-3 · K59: «no hay con que probar el voto» no es «el voto esta roto».

La cinta se planta en spot_trades_agg, los snapshots los calcula y escribe EL PROGRAMA (app/metrics.py) sobre ella, y el check
corre tal cual con su SQL contra Postgres. Los mutantes son del programa: el check tiene que seguir viendolos."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import SQL_DE_VERDAD, arnes, corre, esquema

from app import metrics
from app.config import WHALE_THRESHOLD_MAP, WS_SYMBOL_MAP
from app.datos import data_gap, spot_trades_agg

K59 = "K59-whale-vota-cero.sh"
TABLAS = ("spot_trades_agg", "metrics_snapshot", "data_gap")
MINUTOS = 27 * 60
SIMBOLO = {base: simbolo for simbolo, base in WS_SYMBOL_MAP.items()}
# importe grande por minuto y bolsa: BTC ninguno (como en produccion), ETH y SOL de sobra
SOBRADO = {"BTC": 0.0, "ETH": WHALE_THRESHOLD_MAP["ETH"] / 200, "SOL": WHALE_THRESHOLD_MAP["SOL"] / 200}
CORTE = (15 * 60, 17 * 60 + 6)  # los 126 min del 2026-12-22, vistos desde la noche del 23: entre 15 y 17 h antes


async def _cinta(con, base: str, por_minuto: float, sin: tuple[int, int] | None = None) -> None:
    """Un minuto por bolsa y su combinada, escrita con la consulta del colector. `sin`: minutos hacia atras que faltan."""
    a, b = sin or (0, 0)
    await con.execute(
        "INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,"
        " mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds) "
        "SELECT date_trunc('minute', now()) - make_interval(mins => n), $1, x, CASE x WHEN 'combined' THEN 2 ELSE 1 END, '1min',"
        " ($2::float8+3)*k, 2*k, $2*k, 0, 0, 0, 3*k, 2*k, 5*k, 60 "
        "FROM generate_series(1, $3::int) n, (VALUES ('binance',1),('bybit',1),('combined',2)) e(x,k) WHERE NOT (n > $4 AND n <= $5)",
        base, por_minuto, MINUTOS, a, b)


async def _snapshots(con, minutos=(29, 20, 10, 1)) -> None:
    """Los del programa, con su hora: compute_snapshot e insert_snapshot de verdad."""
    ahora = datetime.now(UTC)
    for hace in minutos:
        for simbolo, base in WS_SYMBOL_MAP.items():
            t = ahora - timedelta(minutes=hace)
            await metrics.insert_snapshot(con, await metrics.compute_snapshot(con, simbolo, base, t))
            await con.execute("UPDATE metrics_snapshot SET ts=$1 WHERE ts > $2 AND symbol=$3", t, ahora, simbolo)


async def _corre(tmp_path, *, importes=SOBRADO, sin=None, toca=None, despues=None, minutos=(29, 20, 10, 1)):
    arnes(tmp_path)
    async with esquema(*TABLAS) as (con, dsn):
        for base in WHALE_THRESHOLD_MAP:
            if base in importes:
                await _cinta(con, base, importes[base], sin)
        if toca:
            await toca(con)
        await _snapshots(con, minutos)
        if despues:
            await despues(con)
        votos = {b: [r["whale_intensity"] for r in await con.fetch(
            "SELECT whale_intensity FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts", SIMBOLO[b])] for b in WHALE_THRESHOLD_MAP}
        return *corre(tmp_path, K59, dsn=dsn), votos


# --- los originales ----------------------------------------------------------------------------------------------------------
async def test_la_noche_del_corte_de_luz_no_es_roja(tmp_path):
    """2026-12-23: 126 min sin cinta dentro de las 24 h. El programa calla el voto, y hace bien; el check lo llamo roto."""
    rc, sale, votos = await _corre(tmp_path, sin=CORTE)
    assert set(votos["ETH"]) == {None}
    assert "CONTROL POSITIVO ROTO" not in sale, sale
    assert rc == 2 and sale.startswith("NO MEDIDO: "), sale
    assert f"{SIMBOLO['ETH']} (sin medicion: 7560 s de contado sin cubrir en 24 h, tope 1728; su NULL es el que toca)" in sale


async def test_por_la_tarde_con_el_corte_ya_fuera_es_verde(tmp_path):
    rc, sale, votos = await _corre(tmp_path, sin=(24 * 60 + 35, 26 * 60 + 41))
    assert rc == 0 and all(votos["ETH"]), sale


async def test_mercado_quieto_a_siete_decimas_del_umbral_no_es_rojo(tmp_path):
    """La base sumaba la fila de cada bolsa Y la combinada: 0,7 umbrales le parecian 1,4 «garantizados»."""
    quieto = {**SOBRADO, "ETH": WHALE_THRESHOLD_MAP["ETH"] * 0.7 / 1440 / 2}
    rc, sale, votos = await _corre(tmp_path, importes=quieto)
    assert set(votos["ETH"]) == {None}
    assert rc == 0, sale
    assert f"SIN VOTO: {SIMBOLO['BTC']}, {SIMBOLO['ETH']}. Con actividad y VOTANDO: {SIMBOLO['SOL']}." in sale


# --- diferencial: cinta entera, la misma frase que la base -------------------------------------------------------------------
async def test_con_la_cinta_entera_dice_lo_mismo_que_antes(tmp_path):
    rc, sale, _ = await _corre(tmp_path)
    assert (rc, sale) == (0, f"VERDE: 12 snapshots, 12 replicados desde sus cinco entradas. Sin actividad y por tanto SIN VOTO: "
                             f"{SIMBOLO['BTC']}. Con actividad y VOTANDO: {SIMBOLO['ETH']}, {SIMBOLO['SOL']}.\n")


# --- el programa roto sigue siendo rojo --------------------------------------------------------------------------------------
@pytest.mark.parametrize(("pieza", "valor", "dice"), [
    ("whale_classification", lambda *_: (None, "x"), "CONTROL POSITIVO ROTO: {ETH} tiene"),
    ("COBERTURA_MINIMA", 1.01, "CONTROL POSITIVO ROTO: {ETH} tiene"),
    ("whale_classification", lambda *_: (0.0, "x"), "snapshots traen whale_intensity 0.0 en TODOS"),
    ("whale_classification", lambda *_: (0.0, "x"), "{BTC}: 4 de 4 snapshots traen whale_intensity NO nula (4 de ellos 0.0 exacto)"),
])
async def test_mutantes_del_programa_con_la_cinta_entera(tmp_path, monkeypatch, pieza, valor, dice):
    monkeypatch.setattr(metrics, pieza, valor)
    rc, sale, _ = await _corre(tmp_path)
    assert rc == 1 and sale.startswith("ROJO: ") and dice.format(**SIMBOLO) in sale, sale


async def test_mutante_que_vota_sobre_la_cinta_a_medias(tmp_path, monkeypatch):
    """La noche del corte con la puerta de cobertura quitada: ahi el numero es la falta, y no hay NO MEDIDO que la tape."""
    monkeypatch.setattr(metrics, "cobertura_suficiente", lambda *_: True)
    rc, sale, votos = await _corre(tmp_path, sin=CORTE)
    assert all(votos["ETH"])
    assert rc == 1 and f"{SIMBOLO['ETH']}: 4 de 4 snapshots traen whale_intensity con 7560 s de contado sin cubrir" in sale, sale


async def test_un_score_que_no_se_replica_es_rojo_tambien_sin_control_positivo(tmp_path):
    async def falsea(con):
        await con.execute("UPDATE metrics_snapshot SET regime_score = 12 WHERE symbol = $1", SIMBOLO["SOL"])

    rc, sale, _ = await _corre(tmp_path, sin=CORTE, despues=falsea)
    assert rc == 1 and "4 de 12 scores NO se replican" in sale, sale


async def test_una_nula_suelta_entre_muchas_sigue_siendo_roja(tmp_path):
    async def anula(con):
        await con.execute("UPDATE metrics_snapshot SET whale_intensity = NULL WHERE symbol = $1 AND ts = "
                          "(SELECT max(ts) FROM metrics_snapshot WHERE symbol = $1)", SIMBOLO["SOL"])

    rc, sale, _ = await _corre(tmp_path, despues=anula)
    assert rc == 1 and "1 de 4 snapshots traen whale_intensity nula" in sale, sale


# --- borde: 1728 s es lo que tolera el programa ------------------------------------------------------------------------------
def test_la_vara_es_la_del_programa():
    texto = (arnes.__globals__["CHECKS"] / K59).read_text(encoding="utf-8")
    assert f"\nCOBERTURA_MINIMA = {metrics.COBERTURA_MINIMA}\n" in texto


def _faltan(segundos: int):
    """Segundos que faltan, repartidos en minutos que dicen cuanto cubren, a media ventana."""
    async def toca(con):
        await con.execute("UPDATE spot_trades_agg SET covered_seconds = 0 WHERE ts >= date_trunc('minute', now()) - interval '10 hours' "
                          "AND ts < date_trunc('minute', now()) - interval '10 hours' + make_interval(mins => $1)", segundos // 60)
        await con.execute("UPDATE spot_trades_agg SET covered_seconds = $1 WHERE ts = date_trunc('minute', now()) - interval '11 hours'",
                          60 - segundos % 60)
    return toca


@pytest.mark.parametrize(("segundos", "vota", "rc_esperado", "dice"), [
    (1608, True, 0, "Con actividad y VOTANDO: {ETH}, {SOL}."),
    (1609, True, 2, "{ETH} (le faltan de 1609 a 1729 s de contado segun la ventana, y el voto pide no pasar de 1728)"),
    (1728, True, 2, "{ETH} (le faltan de 1728 a 1848 s"),
    (1729, False, 2, "{ETH} (sin medicion: 1729 s de contado sin cubrir en 24 h, tope 1728"),
])
async def test_borde_de_la_cobertura(tmp_path, segundos, vota, rc_esperado, dice):
    rc, sale, votos = await _corre(tmp_path, toca=_faltan(segundos))
    assert all(v is not None for v in votos["ETH"]) is vota, votos
    assert rc == rc_esperado and dice.format(**SIMBOLO) in sale, sale


# --- ausente, tarde, repetido, fuera de orden ---------------------------------------------------------------------------------
async def test_segundos_sin_declarar_no_son_segundos_cubiertos(tmp_path):
    async def calla(con):
        await con.execute("UPDATE spot_trades_agg SET covered_seconds = NULL WHERE symbol = 'ETH' AND ts < now() - interval '20 hours'")

    rc, sale, votos = await _corre(tmp_path, toca=calla)
    assert set(votos["ETH"]) == {None}
    assert rc == 0 and f"VOTANDO: {SIMBOLO['SOL']}. No juzgados: {SIMBOLO['ETH']} (sin medicion: " in sale, sale


async def test_un_simbolo_sin_ningun_minuto_no_es_actividad_cero(tmp_path):
    rc, sale, _ = await _corre(tmp_path, importes={"BTC": 0.0, "SOL": SOBRADO["SOL"]})
    assert rc == 0, sale
    assert f"SIN VOTO: {SIMBOLO['BTC']}. " in sale and f"{SIMBOLO['ETH']} (sin medicion: 86400 s de contado" in sale


async def test_el_minuto_de_una_sola_bolsa_no_cuenta(tmp_path):
    """Sin la combinada el programa no lo lee: sus importes sueltos no garantizan nada."""
    async def descombina(con):
        await con.execute("DELETE FROM spot_trades_agg WHERE symbol = 'ETH' AND exchange = 'combined' AND ts < now() - interval '4 hours'")

    rc, sale, votos = await _corre(tmp_path, toca=descombina)
    assert set(votos["ETH"]) == {None}
    assert rc == 0 and "CONTROL POSITIVO ROTO" not in sale, sale


@pytest.mark.parametrize(("hace", "juzgado"), [(0, False), (120, True)])
async def test_contado_repuesto_dentro_del_arco(tmp_path, hace, juzgado):
    """Lo repuesto con los snapshots ya escritos: ellos vieron el hueco y la tabla de ahora no. Repuesto antes, se juzga."""
    async def quita(con):
        await con.execute("UPDATE spot_trades_agg SET covered_seconds = 0 WHERE ts >= date_trunc('minute', now()) - interval '17 hours' "
                          "AND ts < date_trunc('minute', now()) - interval '15 hours'")

    async def repone(con):
        await con.execute("UPDATE spot_trades_agg SET covered_seconds = 60")
        for base in WHALE_THRESHOLD_MAP:
            await con.execute(data_gap.MARCA_SPOT_SQL, "binance", base, datetime.now(UTC) - timedelta(hours=17),
                              datetime.now(UTC) - timedelta(hours=15), "spot_repone", "{}", *data_gap.MOTIVO_SPOT)
        await con.execute("UPDATE data_gap SET recovered_at = now() - make_interval(mins => $1)", hace)

    rc, sale, votos = await _corre(tmp_path, toca=quita, despues=repone)
    assert set(votos["ETH"]) == {None}
    if juzgado:  # la cinta ya estaba entera cuando se calcularon: ese NULL no tiene excusa
        assert rc == 1 and f"CONTROL POSITIVO ROTO: {SIMBOLO['ETH']}" in sale, sale
    else:
        assert rc == 2 and f"{SIMBOLO['ETH']} (1 tramo(s) de contado repuestos dentro del arco)" in sale, sale


async def test_snapshots_repetidos_y_en_desorden_dan_el_mismo_juicio(tmp_path):
    rc, sale, _ = await _corre(tmp_path, minutos=(1, 20, 10, 29, 20.01, 1.01))
    assert rc == 0 and sale.startswith("VERDE: 18 snapshots, 18 replicados"), sale


async def test_si_la_consulta_de_las_cotas_falla_no_hay_color(tmp_path):
    falla = SQL_DE_VERDAD.replace("exec psql", 'case "$1" in *spot_trades_agg*) echo "psql: caido"; exit 3;; esac\nexec psql')
    async with esquema(*TABLAS) as (con, dsn):
        for base, importe in SOBRADO.items():
            await _cinta(con, base, importe)
        await _snapshots(con)
        arnes(tmp_path, prodsql=falla)
        rc, sale = corre(tmp_path, K59, dsn=dsn)
    assert rc == 2 and sale.startswith("NO MEDIDO: 140 no devolvio las cotas de spot_trades_agg (rc=3). psql: caido"), sale


def test_la_combinada_que_se_planta_es_la_del_colector():
    """Las bolsas suman la combinada y venue_count es 2: lo que el doble de cinta da por hecho."""
    assert "'combined',2,'1min'" in spot_trades_agg.COMBINADA_SQL.replace(" ", "").replace("\n", "")
