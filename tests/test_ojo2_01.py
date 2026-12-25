"""OJO2-1 · «nada encoge sin declarar» (K18) y «ningun dia cerrado encogio» (K104) son VERDE con una tabla entera vacia o ausente.

PostgreSQL de verdad con sql/schema.sql: una base hace de espejo y otra de produccion. Las seis tablas con ventana se dejan con
una fila de hace una hora (no son el sujeto) y pipeline_heartbeat con sus 12."""

import pytest
from banco_ojo2 import RAIZ, arnes, bases, canal, corre, de_verdad, ejecutable, psql

VENTANAS = ("futures_trades_realtime", "orderbook_snapshot", "liquidations_realtime", "scalp_signal_snapshot",
            "spot_trades_realtime", "futures_trades_agg")
ENTORNO = ("LIQ_REALTIME_RETENTION_DAYS=30\nREALTIME_RETENTION_HOURS=24\nSCALP_MINUTE_RETENTION_HOURS=24\n"
           "SCALP_ORDERBOOK_RETENTION_HOURS=24\nSCALP_SIGNAL_RETENTION_HOURS=24\nSCALP_TRADE_RETENTION_HOURS=24\n")
K18, K104 = "K18-borrado.sh", "K104-el-dia-cerrado-que-encoge.sh"
LINEAS = ("INSERT INTO metric_baseline(symbol, metric, window_label, window_seconds, source_interval, sample_count, p50, p75, p90, p95, "
          "mad) SELECT 'BTCUSDT_PERP.A', 'm' || g, '1m', 60, '1min', 500, 1, 2, 3, 4, 1 FROM generate_series(1, {}) g")
SIMBOLO = "INSERT INTO market_assets(base_asset) VALUES ('BTC') ON CONFLICT DO NOTHING"


@pytest.fixture(scope="module")
def par():
    with bases(2) as (espejo, prod):
        for d in (espejo, prod):
            psql(d, *[f"DROP TABLE {t} CASCADE" for t in VENTANAS],
                 *[f"CREATE TABLE {t}(ts timestamptz)" for t in VENTANAS],
                 *[f"INSERT INTO {t} VALUES (now() - interval '20 hours')" for t in VENTANAS],
                 "INSERT INTO pipeline_heartbeat(service, updated_at, status) SELECT 's' || g, now(), 'ok' FROM generate_series(1, 12) g",
                 SIMBOLO, "INSERT INTO symbols(symbol, base_asset) VALUES ('BTCUSDT_PERP.A', 'BTC') ON CONFLICT DO NOTHING",
                 LINEAS.format(500), "ANALYZE")
        yield espejo, prod


def _k18(tmp, espejo, prod, *, roto=False):
    h = arnes(tmp, prodsql=de_verdad(prod), prod=canal(tmp, "prod", [("/environ", 0, ENTORNO), ("Field", 0, "")]))
    ejecutable(h / "bin/espejosql", "#!/bin/sh\necho 'FATAL: no existe la base' >&2\nexit 2\n" if roto else de_verdad(espejo))
    return corre(tmp, K18)


def test_control_una_tabla_que_pierde_el_ochenta_por_ciento_es_rojo(tmp_path, par):
    espejo, prod = par
    psql(prod, "TRUNCATE metric_baseline", LINEAS.format(100), "ANALYZE metric_baseline")
    rc, sale = _k18(tmp_path, espejo, prod)
    assert rc == 1 and "metric_baseline(encoge_sin_declarar:500->100)" in sale, sale


def test_la_misma_tabla_vacia_del_todo_no_puede_ser_verde(tmp_path, par):
    espejo, prod = par
    psql(prod, "TRUNCATE metric_baseline", "ANALYZE metric_baseline")
    rc, sale = _k18(tmp_path, espejo, prod)
    assert rc == 1, f"500 -> 0 filas y K18 dice rc={rc}: {sale}"


def test_sin_espejo_no_se_puede_decir_que_nada_encoge(tmp_path, par):
    espejo, prod = par
    psql(prod, "TRUNCATE metric_baseline", LINEAS.format(100), "ANALYZE metric_baseline")
    rc, sale = _k18(tmp_path, espejo, prod, roto=True)
    assert rc != 0, f"espejosql falla en todas y K18 dice rc={rc}: {sale}"


# ---- K104 · la tabla que ya no esta en el catalogo
@pytest.fixture
def censo(tmp_path):
    with bases(1) as (dsn,):
        psql(dsn, "INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, "
                  "expected_cadence, evidence_type, detection_reason, detection_source, detected_at) "
                  "SELECT 'ohlcv_1min', 'cadence', 'coinalyze', 'futures', 'BTCUSDT_PERP.A', '1min', t, t + interval '1 min', "
                  "interval '1 min', 'missing_interval', 'p', 'p', t FROM generate_series(now() - interval '6 days', "
                  "now() - interval '3 days', interval '1 hour') t")
        arnes(tmp_path, prodsql=de_verdad(dsn))
        ret = tmp_path / "ret"
        tabla = (RAIZ / "harness/checks/K104-tablas.tsv").read_text(encoding="utf-8")
        vs = {c.split("\t")[2].split(":")[1].split("@")[0] for c in tabla.splitlines()
              if c.count("\t") > 1 and c.split("\t")[2].startswith(("horas:", "dias:"))}
        ret.write_text("".join(f"{v}=400\n" for v in vs if not v.isdigit()), encoding="utf-8")

        def pasa():
            return corre(tmp_path, K104, K104_TABLAS=str(RAIZ / "harness/checks/K104-tablas.tsv"),
                         K104_CENSO=str(tmp_path / "censo.tsv"), K104_RETENCIONES=str(ret))
        assert pasa()[0] == 2  # siembra
        rc, sale = pasa()
        assert rc == 0, sale
        yield dsn, pasa


def test_control_k104_la_tabla_vaciada_es_rojo(censo):
    dsn, pasa = censo
    psql(dsn, "TRUNCATE data_gap CASCADE")
    rc, sale = pasa()
    assert rc == 1 and "data_gap" in sale, sale


def test_k104_la_tabla_que_desaparece_no_puede_ser_verde(censo, tmp_path):
    dsn, pasa = censo
    psql(dsn, "DROP TABLE data_gap CASCADE")
    rc, sale = pasa()
    quedan = (tmp_path / "censo.tsv").read_text(encoding="utf-8").count("data_gap")
    assert rc == 1, f"data_gap ya no existe y K104 dice rc={rc}, con {quedan} dias suyos en la marca de agua: {sale[:160]}"
