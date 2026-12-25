"""OJO2-3 · tres checks en los que UNA de sus consultas falla y el veredicto es VERDE afirmando lo que esa consulta tenia que decir:
K25 (deuda sin contrato), K23 (libro de origen) y K09 (resultado del respaldo).

El canal contesta por el texto de la consulta con la forma de harness/bin/prodsql: si falla, nada por stdout y rc != 0."""

import json

import pytest
from banco_ojo2 import arnes, canal, corre

SIM, HORA = "BTCUSDT_PERP.A", "2026-12-25T01:00:00Z"
TIEMPO = "ERROR:  canceling statement due to statement timeout\n"
VENTANA = ("HAVING count(*) BETWEEN 20 AND", 0, f"{SIM}|{HORA}|20\n")


# ---- K25
def _k25(tmp, deuda):
    from app.signal_visibility import _CERTIFICATION_CONTRACT
    (evidencia, resultado), visibilidad = max(_CERTIFICATION_CONTRACT.items())
    fin, visto = "2026-12-25T01:10:00+00:00", "2026-12-25T01:10:05+00:00"
    origen = "".join(f"{i}|evaluated|2026-12-25T01:10:00.000000+00|{resultado}|{evidencia}|60\n" for i in range(1, 21))
    sql = canal(tmp, "prodsql", [
        ("'viva' ELSE 'termina'", 0, f"{evidencia}:{resultado}:viva\n99:{resultado}:viva\n"),
        ("WITH corte AS", *deuda), VENTANA,
        ("count(DISTINCT v.visibility_version)", 0, "20|20|1|20|0|1\n"),
        ("min(so.outcome_id)", 0, "0|-\n"), ("SELECT v.outcome_id, so.status", 0, origen)])
    certs = [{"final_visibility_id": i, "outcome_id": i, "observation_id": i, "symbol": SIM, "horizon_minutes": 60,
              "visibility_version": visibilidad, "outcome_version": resultado, "source_status": "evaluated",
              "source_finalized_at": fin, "verified_visible_at": visto, "created_at": visto} for i in range(1, 21)]
    arnes(tmp, prodsql=sql, api=canal(tmp, "api", [("/api/signals/visibility", 0, json.dumps({"certificates": certs}))]))
    return corre(tmp, "K25-visibilidad-de-lo-final.sh")


def test_control_k25_la_deuda_viva_es_roja(tmp_path):
    rc, sale = _k25(tmp_path, (0, "99 con resultado 2|500|60|t\n"))
    assert rc == 1 and "500 outcomes finales sin CONTRATO" in sale, sale


def test_k25_si_la_consulta_de_la_deuda_se_cancela_no_puede_ser_verde(tmp_path):
    rc, sale = _k25(tmp_path, (3, TIEMPO))
    assert rc == 2, f"la consulta de la deuda se cancelo y K25 dice rc={rc}: {sale[:150]}"


# ---- K23
def _k23(tmp, origen):
    filas = [{"execution_snapshot_id": i, "observation_id": i, "exchange": "binance", "status": "valid", "book_ts": HORA,
              "best_bid_px": 99.0, "best_ask_px": 101.0, "mid_px": 100.0, "spread_bps": 200.0, "levels_reported": 20,
              "cost_curve": {"1000": {"buy": {"avg_price": 101.0, "filled_usd": 1000.0, "shortfall_usd": 0.0, "insufficient_depth": False,
                                              "slippage_bps_vs_best": 0.0, "market_cost_bps_vs_mid": 100.0}}}} for i in range(1, 21)]
    sql = canal(tmp, "prodsql", [VENTANA, ("sum(s.levels_reported)", 0, "20|1|20|20|400|4000.000000\n"),
                                 ("JOIN orderbook_snapshot b", *origen)])
    arnes(tmp, prodsql=sql, api=canal(tmp, "api", [("/api/signals/execution", 0, json.dumps({"snapshots": filas}))]))
    return corre(tmp, "K23-coste-de-ejecucion.sh")


def test_control_k23_un_tope_que_no_es_el_del_libro_es_rojo(tmp_path):
    rc, sale = _k23(tmp_path, (0, "".join(f"{i}|94990.1|94990.2\n" for i in range(1, 21))))
    assert rc == 1 and "el libro dice" in sale, sale


@pytest.mark.parametrize("origen", [(3, TIEMPO), (0, "")], ids=["cancelada", "sin_filas"])
def test_k23_sin_libro_de_origen_no_puede_ser_verde(tmp_path, origen):
    rc, sale = _k23(tmp_path, origen)
    assert rc == 2, f"ni un libro con el que comparar y K23 dice rc={rc}: {sale[:150]}"


# ---- K09
def _k09(tmp, resultado):
    units = "".join(f"coinalyze-{n}\t{{ path=/opt/coinalyze/current/.venv/bin/python ; argv[]=x }}\n"
                    for n in ("api", "ws", "daily", "scalp", "backup"))
    arnes(tmp, prod=canal(tmp, "prod", [("coinalyze-backup.service -p Result", *resultado), ("basename", 0, units)]))
    return corre(tmp, "K09-systemd.sh")


def test_control_k09_un_respaldo_que_acabo_mal_es_rojo(tmp_path):
    rc, sale = _k09(tmp_path, (0, "exit-code\n"))
    assert rc == 1 and "exit-code" in sale, sale


def test_k09_si_no_se_pudo_preguntar_por_el_respaldo_no_puede_decir_success(tmp_path):
    rc, sale = _k09(tmp_path, (255, "ssh: connect to host: No route to host\n"))
    assert rc == 2 and "success" not in sale, f"no se pudo preguntar y K09 dice rc={rc}: {sale[:130]}"
