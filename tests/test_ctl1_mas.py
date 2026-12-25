"""CTL1 · los bordes de lo que curan K01b (F2), K18 y K104 (F4) y el vigia (F3), con los bancos de la revision: lo que falta, lo que
llega a medias, lo repetido, y el borde exacto. Aqui y no en tests/ porque los bancos de OJO-2 estan en esta carpeta."""

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
import ses1_mercado as m
import test_ojo2_02
import test_ojo2_07
import test_ojo2_08
from banco_checks import esquema
from banco_ojo2 import RAIZ, arnes, bases, corre, de_verdad, ejecutable, psql
from test_ojo2_01 import K18, SIMBOLO, _k18, censo, par  # noqa: F401
from test_ojo2_05 import AHORA, CHECKS, _noches, _sana, banco  # noqa: F401

from tools import vigia143 as V


# ---- F2 · K01b
@pytest.fixture(autouse=True)
def la_lista_de_k104(monkeypatch):
    """Que tablas crecen sale de K104-tablas.tsv; con «plan_registry» fuera de ella, es una que no crece."""
    monkeypatch.setenv("K01B_TABLAS", str(RAIZ / "harness/checks/K104-tablas.tsv"))


def _corre(tmp, estropea="SELECT 1", calla=""):
    return test_ojo2_08._corre(tmp, estropea, calla)


def test_k01b_140_callado_en_una_tabla_es_sin_juzgar_con_su_numero_y_su_nombre(tmp_path):
    rc, sale = _corre(tmp_path, "TRUNCATE plan_registry", calla='"plan_registry"')
    assert rc == 2 and "SIN JUZGAR: 140 no contesto por 1 tabla(s)" in sale and "plan_registry" in sale, sale
    assert "\tSIN JUZGAR\t20261225\t" in (tmp_path / "k01b.tsv").read_text(encoding="utf-8")


def test_k01b_lo_malo_manda_sobre_lo_que_no_se_pudo_mirar(tmp_path):
    rc, sale = _corre(tmp_path, "TRUNCATE plan_registry", calla="cinta_p20261221")
    assert rc == 1 and "plan_registry(0 filas en la copia y 50 en 140)" in sale and "140 no contesto por 1: cinta_p20261221" in sale, sale


@pytest.mark.parametrize(("estropea", "rc_debido"), [
    ("DELETE FROM plan_registry WHERE id = 50", 1),                      # una de menos en una que no crece
    ("DELETE FROM signal_outcome WHERE id > 1", 0),                      # crece por el final: la copia es de antes
    ("DELETE FROM signal_outcome", 1),                                   # y vacia, no: eso no es ser de antes
    ("INSERT INTO plan_registry VALUES (51, 'de mas')", 0),              # 140 puede haber borrado
    ("CREATE TABLE symbols(x int); INSERT INTO symbols VALUES (1)", 0)])  # solo esta en la copia
def test_k01b_filas_de_menos_solo_en_las_que_crecen(tmp_path, monkeypatch, estropea, rc_debido):
    monkeypatch.setattr(test_ojo2_08, "SQL", test_ojo2_08.SQL + "CREATE TABLE signal_outcome(id int, created_at timestamptz);"
                        "INSERT INTO signal_outcome SELECT i, '2026-12-24T23:59:50Z'::timestamptz + i * interval '1 s' FROM generate_series(1,18) i;")
    rc, sale = _corre(tmp_path, estropea)
    assert rc == rc_debido, sale
    assert ("no crece por el final" in sale) == ("plan_registry WHERE" in estropea), sale


@pytest.mark.parametrize("copia", ["DROP TABLE signal_outcome", "TRUNCATE signal_outcome"])
@pytest.mark.parametrize(("primera", "rc_debido"), [("2026-12-25T00:00:00Z", 0), ("2026-12-24T23:59:59Z", 1)])
def test_k01b_la_tabla_estrenada_despues_de_la_copia_se_nombra_y_no_falla(tmp_path, monkeypatch, copia, primera, rc_debido):
    """El borde es el dia de la copia: con una sola fila de antes, tenia que estar."""
    monkeypatch.setattr(test_ojo2_08, "SQL", test_ojo2_08.SQL + "CREATE TABLE signal_outcome(id int, created_at timestamptz);"
                        f"INSERT INTO signal_outcome SELECT i, '{primera}'::timestamptz + i * interval '1 h' FROM generate_series(0,8) i;")
    rc, sale = _corre(tmp_path, copia)
    assert rc == rc_debido, sale
    assert ("1 sin una fila de antes de la copia: signal_outcome" in sale) == (rc_debido == 0), sale


def test_k01b_si_no_se_sabe_de_cuando_son_sus_filas_es_sin_juzgar(tmp_path, monkeypatch):
    monkeypatch.setattr(test_ojo2_08, "SQL", test_ojo2_08.SQL + "CREATE TABLE signal_outcome(id int, created_at timestamptz);"
                        "INSERT INTO signal_outcome VALUES (1, '2026-12-01Z');")
    rc, sale = _corre(tmp_path, "TRUNCATE signal_outcome", calla='"signal_outcome" WHERE')
    assert rc == 2 and "si son de antes, no se sabe" in sale, sale


@pytest.mark.parametrize(("borra", "calla", "rc_debido"), [("DELETE FROM cinta_p20261221", "", 0), ("SELECT 1", "", 1), ("SELECT 1", "cinta_p20261221", 2)])
def test_k01b_la_particion_que_falta_solo_es_fallo_si_en_140_tiene_filas(tmp_path, monkeypatch, borra, calla, rc_debido):
    monkeypatch.setattr(test_ojo2_08, "SQL", test_ojo2_08.SQL + borra + ";")
    rc, sale = _corre(tmp_path, "DROP TABLE cinta_p20261221", calla=calla)
    assert rc == rc_debido and "cinta_p20261221" in sale, sale


def test_k01b_la_particion_del_dia_de_la_copia_no_se_exige(tmp_path):
    """La copia se hace con el dia abierto: la del 25 y las de despues no son «cerradas»."""
    rc, sale = _corre(tmp_path, "ALTER TABLE cinta_p20261221 RENAME TO cinta_p20261225")
    assert rc == 1 and "cinta_p20261221(particion cerrada" in sale and "cinta_p20261225" not in sale, sale


def test_k01b_la_linea_dice_cuantas_tablas_miro(tmp_path):
    rc, sale = _corre(tmp_path)
    assert rc == 0 and " · 1 tabla(s) mas, por su cuenta de filas" in sale, sale


# ---- F4 · K18 y K104
def test_k18_la_tabla_borrada_en_produccion_es_roja(tmp_path, par):  # noqa: F811
    espejo, prod = par
    psql(prod, "ALTER TABLE metric_baseline RENAME TO metric_baseline_vieja")
    try:
        rc, sale = _k18(tmp_path, espejo, prod)
    finally:
        psql(prod, "ALTER TABLE metric_baseline_vieja RENAME TO metric_baseline")
    assert rc == 1 and "metric_baseline(ya_no_esta_en_produccion)" in sale, sale


RETIRADAS = [f"{t}_unpartitioned_backup" for t in ("futures_trades_realtime", "liquidations_realtime", "orderbook_snapshot",
                                                    "scalp_signal_snapshot", "spot_trades_realtime")]


def test_k18_las_que_se_retiraron_a_proposito_no_son_un_borrado(tmp_path, par):  # noqa: F811
    """Las cinco de la migracion a particiones estan en el espejo de agosto y 140 las borro el 17-dic: una maquina sana."""
    espejo, prod = par
    crea = "; ".join(f"CREATE TABLE {t}(x int); INSERT INTO {t} VALUES (1),(2); ANALYZE {t}" for t in [*RETIRADAS, "otra_unpartitioned_backup"])
    borra = lambda *ts: psql(espejo, *(f"DROP TABLE IF EXISTS {t}" for t in ts))  # noqa: E731
    psql(espejo, crea)
    try:
        _, sale = _k18(tmp_path, espejo, prod)
        assert "otra_unpartitioned_backup(ya_no_esta_en_produccion)" in sale, sale  # el control: sin declarar, si se ve
        assert not [t for t in RETIRADAS if t in sale], sale
        borra("otra_unpartitioned_backup")
        _, sale = _k18(tmp_path, espejo, prod)
        assert "ya_no_esta" not in sale, sale
    finally:
        borra(*RETIRADAS, "otra_unpartitioned_backup")


@pytest.mark.parametrize(("filas", "acusa"), [(100, False), (10, True)])
def test_k18_la_tabla_que_se_partio_despues_del_espejo_se_cuenta_por_su_madre(tmp_path, par, filas, acusa):  # noqa: F811
    espejo, prod = par
    psql(espejo, "CREATE TABLE se_partio(x int); INSERT INTO se_partio SELECT generate_series(1,100); ANALYZE se_partio")
    psql(prod, "CREATE TABLE se_partio(x int) PARTITION BY RANGE (x)", "CREATE TABLE se_partio_p20261224 PARTITION OF se_partio DEFAULT",
         f"INSERT INTO se_partio SELECT generate_series(1,{filas})")
    try:
        _, sale = _k18(tmp_path, espejo, prod)
    finally:
        for dsn in par:
            psql(dsn, "DROP TABLE se_partio")
    assert "se_partio(ya_no" not in sale and ("se_partio(" in sale) == acusa, sale


def test_k18_con_lo_mismo_en_los_dos_lados_es_verde_y_en_dias_lo_que_va_en_dias(tmp_path, par):  # noqa: F811
    espejo, _ = par
    rc, sale = _k18(tmp_path, espejo, espejo)
    assert rc == 0 and "liquidations_realtime=30d" in sale and "spot_trades_realtime=24h" in sale, sale


def test_k18_una_pregunta_a_produccion_que_falla_es_no_medido_con_su_nombre(tmp_path, par):  # noqa: F811
    espejo, _ = par
    assert _k18(tmp_path, espejo, espejo)[0] == 0
    ejecutable(tmp_path / "harness/bin/prodsql", de_verdad(espejo).replace(
        "#!/bin/sh\n", "#!/bin/sh\ncase \"$1\" in *'FROM orderbook_snapshot'*) echo corte >&2; exit 6;; esac\n"))
    rc, sale = corre(tmp_path, K18)
    assert rc == 2 and sale.startswith("NO MEDIDO") and "prodsql:orderbook_snapshot" in sale, sale


def test_k104_la_tabla_ida_sigue_roja_a_la_noche_siguiente_y_vuelve_a_verde_si_vuelve(censo, tmp_path):  # noqa: F811
    dsn, pasa = censo
    psql(dsn, "ALTER TABLE data_gap RENAME TO data_gap_ida")
    dias = (tmp_path / "censo.tsv").read_text(encoding="utf-8").count("data_gap(originales)\t")  # CTR1-N10: se juzga por sus marcas originales
    assert dias
    for _ in range(2):  # antes se olvidaban sus dias y la segunda noche no quedaba con que comparar
        rc, sale = pasa()
        assert rc == 1 and "TABLA QUE YA NO ESTA" in sale and "data_gap (" in sale, sale
        assert (tmp_path / "censo.tsv").read_text(encoding="utf-8").count("data_gap(originales)\t") == dias
    psql(dsn, "ALTER TABLE data_gap_ida RENAME TO data_gap")
    assert pasa()[0] == 0


# ---- F3 · el vigia
CABEZA, PIE = "VIGIA 143 (coinalyze-vigia143) · ALERTA", "\n(aviso una vez; aviso otra cuando se arregle)"


@pytest.mark.parametrize(("sobra", "cuantos"), [(0, 1), (1, 2)])
def test_vigia_el_borde_exacto_de_los_4000(sobra, cuantos):
    largo = V.TEXTO_MAX - len(CABEZA) - len(PIE) - 2 * len("\n- ")
    m = V.mensajes({"a": "x" * (largo // 2), "b": "y" * (largo - largo // 2 + sobra)}, [], {})
    assert len(m) == cuantos and max(len(t) for t, _ in m) <= V.TEXTO_MAX == 4000
    assert [k for _, ks in m for k in ks] == ["a", "b"] and (sobra or len(m[0][0]) == 4000)


def test_vigia_una_sola_alerta_que_no_cabe_va_cortada_y_se_ve():
    (t, ks), = V.mensajes({"a": "x" * 9000}, [], {})
    assert len(t) == 4000 and "..." + PIE in t and ks == ["a"]


def test_vigia_sin_nada_que_decir_no_hay_mensaje_y_lo_resuelto_va_aparte():
    assert V.mensajes({}, [], {}) == []
    assert V.mensajes({"a": "uno"}, ["b"], {"b": "dos"}) == [(f"{CABEZA}\n- uno{PIE}", ["a"]), ("VIGIA 143 · resuelto\n- dos", ["b"])]


def test_vigia_solo_apunta_lo_entregado_y_lo_demas_se_reintenta(banco, tmp_path, monkeypatch):  # noqa: F811
    serie, noche, recibidos, pasa = banco
    _sana(serie, AHORA)
    _noches(noche, [c for c in CHECKS if c not in V.NOMED_EXPLICADOS.read_text(encoding="utf-8")][:40])
    de_veras, n = V.envia, []

    def a_medias(*a):
        n.append(1)
        return len(n) == 1 and de_veras(*a)  # el segundo mensaje no sale
    monkeypatch.setattr(V, "envia", a_medias)
    assert pasa(AHORA) == 1 and len(n) > 1
    apuntadas = {k for k in json.loads((tmp_path / "estado.json").read_text())["notificados"] if k.startswith("sin_medir")}
    dichas = set(re.findall(r"^- (sin_medir:K\w+)", recibidos[0], re.M))
    assert 0 < len(apuntadas) < 40 and {k.split("-")[0] for k in apuntadas} >= dichas
    monkeypatch.setattr(V, "envia", de_veras)
    ahora = AHORA + timedelta(minutes=5)
    _sana(serie, ahora)
    assert pasa(ahora) == 0
    todas = [k for k in json.loads((tmp_path / "estado.json").read_text())["notificados"] if k.startswith("sin_medir")]
    assert len(todas) == 40 and all(sum(k in t for t in recibidos) == 1 for k in todas)  # cada una, una vez


def test_vigia_lo_resuelto_que_no_se_entrego_tampoco_se_olvida(banco, tmp_path, monkeypatch):  # noqa: F811
    serie, _, _, pasa = banco
    dichos, vivas, falla = [], {}, [False]
    monkeypatch.setattr(V, "problemas", lambda *a: (dict(vivas), {}))
    monkeypatch.setattr(V, "envia", lambda t, c, texto, *a: not (falla[0] and "resuelto" in texto) and not dichos.append(texto))
    for k, (hay, mal, rc) in enumerate([("12", False, 0), ("23", True, 1), ("23", False, 0), ("23", False, 0)]):
        ahora = AHORA + timedelta(minutes=5 * k)
        _sana(serie, ahora)
        vivas.clear()
        vivas.update({f"p:{x}": f"p:{x}: rota" for x in hay})
        falla[0] = mal  # a la segunda sale la alerta nueva y no el «resuelto»
        assert pasa(ahora) == rc, (k, dichos)
    assert sum("resuelto\n- p:1" in t for t in dichos) == 1, dichos  # se dijo a la siguiente, y una vez


def test_vigia_dos_pasadas_ciegas_callan_la_tercera_lo_dice_una_vez_y_al_volver_se_cierra(banco):  # noqa: F811
    serie, _, recibidos, pasa = banco
    serie.mkdir()
    for k in range(6):
        assert pasa(AHORA + timedelta(minutes=5 * k)) == 0
        assert len(recibidos) == (0 if k < 2 else 1), (k, recibidos)
    assert "serie_ilegible" in recibidos[0]
    serie.rmdir()
    ahora = AHORA + timedelta(minutes=30)
    _sana(serie, ahora)
    pasa(ahora)
    assert len(recibidos) == 2 and recibidos[1].startswith("VIGIA 143 · resuelto\n- serie_ilegible"), recibidos


@pytest.mark.parametrize(("leida", "van", "quedan", "avisa"), [
    (True, 9, 0, False), (False, None, 1, False), (False, 1, 2, False), (False, 2, 3, True), (False, 3, 4, True),
    (False, "3", 1, False), (False, -5, 1, False)])
def test_vigia_la_cuenta_de_las_pasadas_ciegas(leida, van, quedan, avisa):
    n, p = V.sin_leer_la_serie(leida, van)
    assert n == quedan and bool(p) == avisa


# ---- F5 y F7 · K43 y K81, los bordes que faltaban
def test_k43_si_la_segunda_foto_no_contesta_ni_absuelve_ni_acusa(tmp_path, monkeypatch):
    """Con la foto delante, el campo que falta es ROJO (el control de la revision). Si la segunda foto, que lo decidiria, no contesta, no se sabe."""
    escribe = test_ojo2_02.ejecutable

    def con_corte(ruta, texto):
        if ruta.name != "curl":
            return escribe(ruta, texto)
        escribe(ruta.with_name("curl-de-siempre"), texto)
        return escribe(ruta, f"""#!/bin/bash
case "$*" in *ai/context*) [ ! -e {tmp_path}/una ] || {{ printf '{{}}\\n500'; exit 0; }}; touch {tmp_path}/una ;; esac
exec {ruta}-de-siempre "$@"
""")
    monkeypatch.setattr(test_ojo2_02, "ejecutable", con_corte)
    rc, sale = test_ojo2_02._corre(tmp_path, ("/api/dashboard/state", 0, json.dumps({**test_ojo2_02.ESTADO, "setup": {"campo_nuevo": 1}}) + "@200"))
    assert rc == 2 and "campo_nuevo" not in sale and "/api/ai/context(HTTP 500)" in sale, (rc, sale[:500])


def test_k81_la_sesion_viva_sin_ninguna_fila_tiene_dos_horas(tmp_path):
    """Antes, sin filas, era «no juzgado» para siempre."""
    async def caso():
        ahora = datetime.now(UTC)
        ny = ahora.astimezone(ZoneInfo("America/New_York"))
        abre = ny.replace(hour=9, minute=30, second=0, microsecond=0)
        viva = ny.date() if ny >= abre else ny.date() - timedelta(days=1)
        async with esquema("daily_session_agg", "ohlcv", "open_interest", "funding_rate", "liquidations") as (c, dsn):
            for ts in (ahora - timedelta(days=6), ahora):
                await c.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES($1,$2,'5min',1,1)", ts, m.BTC)
            for off in (1, 2):
                for s in (m.BTC, m.ETH, m.SOL):
                    await m.inserta(c, s, viva - timedelta(days=off), updated_at=ahora, long_liq_usd=1.0, short_liq_usd=1.0, liquidation_coverage_version=2,
                                    liquidation_observed_at=ahora, liquidation_source_start_at=ahora - timedelta(hours=75), liquidation_source_cutoff_at=ahora)
            arnes(tmp_path)
            return not (abre <= ny <= abre + timedelta(hours=2, minutes=1)), await asyncio.to_thread(corre, tmp_path, test_ojo2_07.K81, dsn=dsn)
    with bases(1) as (dsn,), pytest.MonkeyPatch.context() as mp:
        mp.setenv("TEST_DATABASE_URL", dsn)
        tarde, (rc, sale) = asyncio.run(caso())
    assert ("la sesion VIVA" in sale and "falta BTC,ETH,SOL" in sale and rc == 1) if tarde else "A1 NO JUZGADO" in sale, (tarde, rc, sale[:400])
