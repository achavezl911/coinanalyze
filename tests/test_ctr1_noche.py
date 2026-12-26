"""CTR1-N10, N11 y N13 · lo que el ensayo de la noche entera del 2026-12-25 dio en rojo o sin medir sin que faltase ningun dato.

K72 perdio su control al pintarse (CTR1-N14). K31 dejo sin dueno a una ruta porque su productora se llamaba como otra ruta (LEC1-N11). K104 condenaba los trozos de marca que coin-op repone-cinta parte y vuelve a juntar; K70 no cabia en los 10 s de su consulta con 7.225 huecos
del ratio; y K80 condenaba la ventana de liquidaciones que la ruta sirve sin dato, y diciendolo, porque el canal se corto dentro."""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
from banco_checks import CHECKS, ROOT, SQL_DE_VERDAD, arnes, corre, esquema
from banco_ojo2 import canal

from app import liq_escucha

K104 = next(CHECKS.glob("K104-*.sh")).name
K70 = "K70-metricas-mudas.sh"
K80 = "K80-la-matriz-cambia-de-universo.sh"
K84 = "K84-dos-matrices-una-cifra.sh"
PRODSQL = SQL_DE_VERDAD.replace('-c "$1"\n', """-c "$(printf '%s' "$1" | sed "s/nspname='public'/nspname=current_schema()/")"\n""")
PROD = "#!/bin/sh\nexit 1\n"
HACE = datetime(2026, 1, 1, tzinfo=UTC)  # lo pone al dia _instante_de_la_prueba, al empezar cada una


@pytest.fixture(autouse=True)
def _instante_de_la_prueba(monkeypatch):
    monkeypatch.setitem(globals(), "HACE", datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(days=5))


async def _marca(con, k: int, fuente: str = "app.orderflow", feed: str = "orderflow", meta: str = "{}", detectada: datetime | None = None) -> int:
    ini = HACE + timedelta(minutes=k)
    return await con.fetchval(
        "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,detected_at,evidence_type,detection_reason,"
        "detection_source,status,resolved_at,resolution_reason,recovery_metadata) VALUES ($1,'event_stream','bybit','perpetual','BTC','event',"
        "$2,$3,$4,'source_failure','prueba',$5,'unrecoverable',now(),'prueba',$6::jsonb) RETURNING id",
        feed, ini, ini + timedelta(seconds=30), detectada or HACE, fuente, meta)


async def _censo(tmp_path, dsn: str) -> tuple[int, str]:
    h = tmp_path / "harness"
    (h / "estado").mkdir(exist_ok=True)
    (h / "checks").mkdir(exist_ok=True)
    (h / "checks/K104-tablas.tsv").write_text((CHECKS / "K104-tablas.tsv").read_text(encoding="utf-8"), encoding="utf-8")
    return corre(tmp_path, K104, dsn=dsn)


async def _sembrado(con) -> list[int]:
    ids = [await _marca(con, k) for k in range(4)]
    await con.execute("UPDATE data_gap SET recovery_metadata = jsonb_build_object('partido', jsonb_build_object('id', id)) WHERE id = $1", ids[0])
    trozo = f'{{"partido": {{"id": {ids[0]}}}}}'
    ids.append(await _marca(con, 10, meta=trozo))                                                    # el trozo, con la fuente de su marca
    ids.append(await _marca(con, 11, fuente=f"scripts.orderflow_repone#{ids[0]}", meta=trozo))       # y el repuesto
    ids.append(await _marca(con, 12, fuente="tools.archivo.repone_velas", feed="ohlcv_1min"))        # la de un lote de velas
    ids.append(await _marca(con, 13, fuente="scripts.libro_parado", feed="libro"))                   # y una perdida que declaro un programa
    return ids


@pytest.mark.parametrize(("cuales", "parte"), [((4, 5), ""), ((1,), "originales"), ((0,), "originales"), ((4, 2), "originales"), ((6,), "de_programas"),
                                               ((5, 7), "de_programas")])
async def test_k104_un_trozo_que_se_junta_no_es_perdida_y_una_marca_si(tmp_path, cuales, parte):
    """CTR1-N16: las de los programas que reponen o declaran tambien se juzgan, en su parte."""
    arnes(tmp_path, prodsql=PRODSQL, prod=PROD)
    async with esquema("data_gap") as (con, dsn):
        ids = await _sembrado(con)
        rc, sale = await _censo(tmp_path, dsn)
        assert rc == 2 and "SEMBRAR la marca de agua" in sale, sale
        rc, sale = await _censo(tmp_path, dsn)
        assert rc == 0, sale
        await con.execute("DELETE FROM data_gap WHERE id = ANY($1::bigint[])", [ids[i] for i in cuales])
        rc, sale = await _censo(tmp_path, dsn)
    assert rc == bool(parte), sale
    if rc:
        cuenta = "antes 4 +ahora 3" if parte == "originales" else "antes 2 +ahora 1"
        assert re.search(rf"data_gap\({parte}\) +{HACE:%Y-%m-%d} +{cuenta} ", sale) and "1 dia(s)" in sale, sale
    else:
        assert "en 1 de 1 tablas" in sale, sale


async def test_k104_la_marca_de_agua_de_antes_no_condena_a_la_nueva(tmp_path):
    """La noche siguiente al despliegue: el censo guardado cuenta todas las filas, y el de hoy solo las originales."""
    arnes(tmp_path, prodsql=PRODSQL, prod=PROD)
    async with esquema("data_gap") as (con, dsn):
        await _sembrado(con)
        (tmp_path / "harness/estado").mkdir(exist_ok=True)
        viejo = tmp_path / "harness/estado/k104-censo-produccion.tsv"
        viejo.write_text(f"# de antes\ndata_gap\t{HACE:%Y-%m-%d}\t900\n", encoding="utf-8")
        rc, sale = await _censo(tmp_path, dsn)
        assert rc == 0, sale
        assert f"data_gap(originales)\t{HACE:%Y-%m-%d}\t4" in viejo.read_text(encoding="utf-8")
        assert "data_gap\t" not in viejo.read_text(encoding="utf-8")


async def test_k104_una_tabla_en_dos_partes_es_una_tabla_y_sus_dias_se_cuentan_una_vez(tmp_path):
    arnes(tmp_path, prodsql=PRODSQL, prod=PROD)
    async with esquema("data_gap", "derivados_vivo") as (con, dsn):
        await _sembrado(con)
        for d in ("estado", "checks"):
            (tmp_path / "harness" / d).mkdir()
        (tmp_path / "harness/checks/K104-tablas.tsv").write_text("".join(x for x in (CHECKS / "K104-tablas.tsv").read_text(encoding="utf-8").splitlines(True) if x.startswith("data_gap\t")) + "derivados_vivo\tts\tsin_poda\tx\n",
                     encoding="utf-8")
        assert corre(tmp_path, K104, dsn=dsn)[0] == 2                    # siembra
        await con.execute("ALTER TABLE data_gap RENAME TO data_gap_ida")
        rc, sale = corre(tmp_path, K104, dsn=dsn)
        assert rc == 1 and "TABLA QUE YA NO ESTA" in sale and "data_gap (1 dia(s) en la marca de agua)" in sale, sale


@pytest.mark.parametrize("quinta", ["sin nombre", "=true", "MAL=true", "a|b=true"])
async def test_k104_una_quinta_columna_que_no_se_entiende_se_dice_y_no_se_juzga(tmp_path, quinta):
    arnes(tmp_path, prodsql=PRODSQL, prod=PROD)
    async with esquema("data_gap", "derivados_vivo") as (con, dsn):
        await _sembrado(con)
        await con.execute("INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, funding_proximo)"
                          " SELECT g, g, 'binance_usdm', 'BTC', 1, 1, 1, 1, 0, g FROM generate_series(now()-interval '4 days', now(), interval '3 hours') g")
        await _censo(tmp_path, dsn)
        t = tmp_path / "harness/checks/K104-tablas.tsv"
        t.write_text(f"data_gap\tdetected_at\tsin_poda\tx\t{quinta}\nderivados_vivo\tts\tsin_poda\tx\n", encoding="utf-8")
        rc, sale = corre(tmp_path, K104, dsn=dsn)
    assert "data_gap(quinta columna ilegible)" in sale, sale


# ---- K70
SERIES = (("open_interest", "open_interest_5min", "binance"), ("oi_bybit", "open_interest_5min", "bybit"), ("funding_rate", "funding_rate", "binance"),
          ("predicted_funding_rate", "predicted_funding_rate", "binance"), ("long_short_ratio", "long_short_ratio", "binance"))
SIMBOLOS = ["BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"]


async def _hueco(con, feed: str, exch: str, simbolo: str, ini: datetime, fin: datetime) -> None:
    await con.execute(
        "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,expected_cadence,evidence_type,detection_reason,"
        "detection_source,status) VALUES ($1,'cadence',$2,'perpetual',$3,'5min',$4,$5,interval '5 min','missing_interval','prueba','prueba','unresolved')", feed, exch, simbolo, ini, fin)


async def _series(con, desde: datetime, huecos_sol: int = 0) -> None:
    for tabla, _, _ in SERIES:
        cols = await con.fetch("SELECT a.attname AS c, format_type(a.atttypid, a.atttypmod) AS t FROM pg_attribute a WHERE a.attrelid=$1::regclass "
                               "AND a.attnum > 0 AND a.attnotnull AND a.attgenerated='' AND a.attname NOT IN ('ts','symbol','interval')", tabla)
        extra = "".join(f", {c['c']}" for c in cols)
        vals = "".join(", '1'::" + c["t"] if "timestamp" not in c["t"] else ", g" for c in cols)
        await con.execute(f"INSERT INTO {tabla}(ts, symbol, interval{extra}) SELECT g, s, '5min'{vals} FROM generate_series($1::timestamptz, now(), "
                          "interval '5 min') g, unnest($2::text[]) s", desde, SIMBOLOS)


def _de(sale: str, que: str) -> int:
    return int(re.search(rf"(\d+) {que}", sale)[1])


@pytest.fixture
def _cinco(tmp_path):
    arnes(tmp_path, prodsql=PRODSQL)
    return ["ohlcv", "data_gap", *(t for t, _, _ in SERIES)]


async def test_k70_ausente_y_cubierto_salen_igual_que_bucket_a_bucket(tmp_path, _cinco):
    """Los bordes que un cambio de cuenta romperia: hueco que empieza y acaba fuera de los cinco minutos, dos que se pisan y uno de un segundo."""
    desde = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=4)
    m = lambda x: desde + timedelta(minutes=x)  # noqa: E731
    async with esquema(*_cinco) as (con, dsn):
        await _series(con, desde)
        # faltan 100..125 (seis buckets) y 500 en ETH
        await con.execute("DELETE FROM long_short_ratio WHERE symbol=$1 AND (ts BETWEEN $2 AND $3 OR ts=$4)", SIMBOLOS[1], m(100), m(125), m(500))
        for ini, fin in ((m(98), m(111)), (m(105), m(110)), (m(115), m(115) + timedelta(seconds=1)), (m(121), m(125))):
            await _hueco(con, "long_short_ratio", "binance", SIMBOLOS[1], ini, fin)
        await _hueco(con, "long_short_ratio", "binance", SIMBOLOS[0], m(500), m(505))       # el de otra moneda no tapa el de ETH
        await _hueco(con, "open_interest_5min", "bybit", SIMBOLOS[1], m(500), m(505))       # ni el de otra serie
        rc, sale = corre(tmp_path, K70, dsn=dsn)
        # tapados: 100, 105, 110 (98..111), 115 (un segundo). Mudos: 120 y 125 (121..125 no llega a ninguno) y 500
        assert rc == 1 and _de(sale, "buckets MUDOS") == 3 and _de(sale, "ausentes") == 7 and "long_short_ratio@binance=3" in sale, sale
        await _hueco(con, "long_short_ratio", "binance", SIMBOLOS[1], m(120), m(130))
        await _hueco(con, "long_short_ratio", "binance", SIMBOLOS[1], m(497), m(501))
        rc, sale = corre(tmp_path, K70, dsn=dsn)
    assert rc == 0 and _de(sale, "discontinuidades") == 7, sale


async def test_k70_cabe_en_su_consulta_con_los_huecos_de_hoy(tmp_path, _cinco):
    """Noventa dias y 7.000 huecos del ratio, los de produccion el 12-25: con un EXISTS por bucket no cabia en los 10 s."""
    desde = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=90)
    async with esquema(*_cinco) as (con, dsn):
        await _series(con, desde)
        await con.execute(
            "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,expected_cadence,evidence_type,detection_reason,"
            "detection_source,status) SELECT 'long_short_ratio','cadence','binance','perpetual',$1,'5min',g,g+interval '5 min',interval '5 min','missing_interval','prueba','prueba',"
            "'unresolved' FROM generate_series($2::timestamptz, $2::timestamptz + interval '20995 minutes' * 5, interval '15 min') g", SIMBOLOS[2], desde)
        n = await con.fetchval("SELECT count(*) FROM data_gap")
        assert n >= 6900, n
        t = datetime.now(UTC)
        rc, sale = corre(tmp_path, K70, dsn=dsn)
        tarda = (datetime.now(UTC) - t).total_seconds()
    assert rc == 0, sale
    assert tarda < 20, f"las cinco series tardan {tarda:.1f} s"


# ---- K80
def _k80(tmp_path, *, motivo: str | None, corte: str, rc_corte: int = 0, sin_dato=("4h",), servido: float = 200_000.0) -> tuple[int, str]:
    def fila(w: str) -> dict:
        if w in sin_dato:
            return {"window": w, "long_liq": None, "short_liq": None, "venues": [], "reason": motivo}
        return {"window": w, "long_liq": servido * 0.75, "short_liq": servido * 0.25, "venues": ["binance", "bybit"], "reason": None}

    sql = canal(tmp_path, "prodsql", [("count(DISTINCT exchange)", 0, "2|500000"), ("WITH fin AS", 0, "99.8|7.0|CUBRE|1000000|1002000"),
                ("SUM(notional_usd)", 0, "200000.00"), ("market_feed_health", rc_corte, corte)])
    arnes(tmp_path, prodsql=sql, api=canal(tmp_path, "api", [("liquidations", 0, json.dumps({"matrix": [fila(w) for w in ("30m", "1h", "4h")]}))]))
    return corre(tmp_path, K80)


CORTE = "sin dato: el canal de liquidaciones no se escucho durante hasta 1.5 min (binance y bybit)"
CALMA = liq_escucha.ventana("4h", {"long_liq": 0, "short_liq": 0, "events": 0}, [])["reason"]


@pytest.mark.parametrize(("motivo", "corte", "rc_corte", "rc_debido", "dice"), [
    (CORTE, "2", 0, 0, "6 ventanas comparables"),                       # la ruta lo dice y la base lo prueba
    (CORTE, "0", 0, 1, "4h de BTC sirve SIN DATO con 200000.00 USD"),   # lo dice y la base no lo prueba
    (None, "2", 0, 1, "4h de BTC sirve SIN DATO con 200000.00 USD"),    # hubo corte, y la pantalla no dice por que esta vacia
    (CALMA, "2", 0, 1, "4h de BTC sirve SIN DATO con 200000.00 USD"),   # hubo corte, y la pantalla dice otra cosa (CTR1-N17)
    (CORTE, "ERROR", 1, 2, "no contesto si el canal"),
    (CORTE, "", 0, 2, "no contesto si el canal")])
def test_k80_la_ventana_sin_dato_vale_si_la_base_prueba_el_corte(tmp_path, motivo, corte, rc_corte, rc_debido, dice):
    rc, sale = _k80(tmp_path, motivo=motivo, corte=corte, rc_corte=rc_corte)
    assert rc == rc_debido and dice in sale, (rc, sale)
    assert rc or "la ruta lo dice: 4h/BTC 4h/ETH 4h/SOL" in sale, sale


def test_k80_busca_las_palabras_con_que_la_ruta_lo_dice():
    lo_dice = liq_escucha.ventana("4h", {"long_liq": 0, "short_liq": 0, "events": 0}, [("bybit", HACE, HACE + timedelta(minutes=2), False)])["reason"]
    busca = re.search(r"'MOTIVO' if '([^']+)' in ", (CHECKS / K80).read_text(encoding="utf-8"))[1]
    assert busca in lo_dice and busca in CORTE and busca not in CALMA, (busca, lo_dice, CALMA)


def test_k80_si_todas_salen_sin_dato_no_hay_veredicto_y_lo_dice(tmp_path):
    rc, sale = _k80(tmp_path, motivo=CORTE, corte="1", sin_dato=("30m", "1h", "4h"))
    assert rc == 2 and "0 ventanas comparables" in sale and "4h/SOL" in sale, (rc, sale)


def test_k80_el_corte_de_una_no_perdona_a_las_otras(tmp_path):
    rc, sale = _k80(tmp_path, motivo=CORTE, corte="1", servido=100_000.0)
    assert rc == 1 and "falta 50.0 %" in sale and "SIN DATO" not in sale, (rc, sale)


@pytest.mark.parametrize(("sano_hace", "estado", "hueco", "prueba", "latido_hace"), [
    (5 * 3600, "ok", None, False, 0), (4 * 3600 + 60, "ok", None, True, 0), (3600, "ok", None, True, 0), (5 * 3600, "error", None, True, 0),
    (5 * 3600, "ok", (3 * 3600, 3 * 3600 - 100), True, 0), (5 * 3600, "ok", (5 * 3600, 4 * 3600 + 5), False, 0),
    (9 * 3600, "error", None, True, 4 * 3600 - 60), (9 * 3600, "error", (5 * 3600, 60), False, 4 * 3600 + 60)])  # bybit cayo dentro, o antes de que empezara
async def test_k80_la_consulta_del_corte_contra_la_base(sano_hace, estado, hueco, prueba, latido_hace):
    guion = (CHECKS / K80).read_text(encoding="utf-8")
    sql = re.search(r'n=\$\("\$B/bin/prodsql" "(.*?)" 2>/dev/null\) \|\| return 2', guion, re.S)[1].replace("$1", "SOLUSDT_PERP.A").replace("$2", "14400")
    async with esquema("market_feed_health", "data_gap") as (con, _):
        cols = {r["attname"] for r in await con.fetch("SELECT attname FROM pg_attribute WHERE attrelid='market_feed_health'::regclass AND attnum > 0")}
        assert {"feed", "exchange", "status", "healthy_since", "updated_at"} <= cols
        for e in ("binance", "bybit"):
            await con.execute("INSERT INTO market_feed_health(feed, exchange, status, healthy_since, updated_at) VALUES ('liquidations', $1, $2, "
                              "now() - $3 * interval '1 second', now() - $4 * interval '1 second')", e, estado, float(sano_hace), float(latido_hace if e == "bybit" else 0))
        if hueco:
            await con.execute(
                "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,"
                "detection_source,status) VALUES ('liquidations','event_stream','bybit','perpetual','SOLUSDT_PERP.A','event',"
                "now() - $1 * interval '1 second', now() - $2 * interval '1 second','source_failure','prueba','prueba','unresolved')",
                float(hueco[0]), float(hueco[1]))
        assert (int(await con.fetchval(sql)) > 0) is prueba


# ---- K31
def test_k31_sabe_que_la_matriz_de_cvd_llega_por_la_ia():
    p = subprocess.run([sys.executable, str(CHECKS / "K31-cubos.py"), "/api/cvd-matrix"], input='{"rutas_pedidas": [], "llegan_a_la_pantalla": []}',
                       capture_output=True, text=True, env={**os.environ, "REPO": str(ROOT)}, timeout=120)
    assert p.returncode == 0 and "DISENO: /api/cvd-matrix(IA)" in p.stdout, p.stdout + p.stderr


def test_ninguna_productora_se_llama_como_una_ruta():
    """K31-cubos.py quita del dominio los nombres de las rutas: una funcion de app/ que se llame igual que una se queda sin contar, y la ruta
    que la sirve sale como que no la consume nadie."""
    rutas, traidas = set(), {}
    for f in (ROOT / "app/api.py", *sorted((ROOT / "app/rutas").glob("*.py"))):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef) and any(
                    isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "get" for d in n.decorator_list):
                rutas.add(n.name)
            elif isinstance(n, ast.ImportFrom) and (n.module or "").startswith("app.") and not (n.module + ".").startswith("app.rutas."):
                traidas.update({a.asname or a.name: f"{f.name}: {n.module}.{a.name}" for a in n.names})
    assert len(rutas) > 90 and not (juntas := {k: v for k, v in traidas.items() if k in rutas}), juntas


# ---- K72
def test_los_controles_de_k72_siguen_sin_pintarse_y_se_siguen_sirviendo():
    """PAN-4 empezo a pintar el campo que hacia de «no se pinta» y K72 dejo de medir: ni un aviso hasta la noche."""
    guion = (CHECKS / "K72-campos.js").read_text(encoding="utf-8")
    controles = re.findall(r"^  \['([a-z_.]+)', [^\n]*'CONTROL\((\w+)\)", guion, re.M)
    assert {modo for _, modo in controles} == {"marca", "numero"}, controles
    pagina = "".join(f.read_text(encoding="utf-8") for f in (ROOT / "static/index.html", *(ROOT / "static/js").glob("*.js")))
    nombres, servidas = set(re.findall(r"\w+", pagina)), (ROOT / "tests/formas_rutas.json").read_text(encoding="utf-8")
    for camino, _ in controles:
        campo = camino.rsplit(".", 1)[-1]
        assert campo not in nombres, f"{camino}: static/ ya lo nombra; K72 necesita otro control"
        assert re.search(rf'[",]{campo}[",]', servidas), f"{camino}: ya no lo sirve ninguna ruta"


# ---- K123 (la pagina entera la mira K123-control en 143, con navegador)
def _k123():
    spec = importlib.util.spec_from_file_location("k123_espacio", CHECKS / "K123-espacio.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize(("hueco", "gestos"), [(-5.0, 0), (0.0, 0), (31.0, 3), (150.0, 8), (1e9, 12)])
async def test_k123_aleja_el_precio_de_las_dos_hasta_que_se_tocan(hueco, gestos):
    """Una pagina de mentira: cada Ctrl+rueda ensancha un 50 % el rango del marco que esta bajo el raton. `hueco` son los USD que las separan."""
    k, hechos = _k123(), []
    marcos = [{"lz": [x, 0], "ancho": 100, "escala": {"arriba": 0, "abajo": 50, "lo": lo, "hi": lo + 40.0}} for x, lo in ((0, 100.0 - 40.0), (500, 100.0 + hueco))]

    class Raton:
        async def rueda(self, x, y, cuanto, tecla):
            assert (y, tecla) == (25, "ctrl") and cuanto > 0
            i = int(x >= 500)
            e = marcos[i]["escala"]
            medio, ancho = (e["lo"] + e["hi"]) / 2, (e["hi"] - e["lo"]) * 1.5
            marcos[i]["escala"] = {**e, "lo": medio - ancho / 2, "hi": medio + ancho / 2}
            hechos.append(i)

    async def gesto(_que, _i, hace):
        await hace()
        return {"m": [dict(m) for m in marcos]}

    f = await k.junta_los_precios({"m": [dict(m) for m in marcos]}, gesto, Raton())
    lo, hi = k.lo_comun(f)
    assert hechos == ([0, 1] * 6)[:gestos] and (lo <= hi) == (hueco < 1e6), (hechos, lo, hi)


# ---- K80-control
@pytest.mark.parametrize("declarado", [True, False])
async def test_k80_control_no_culpa_al_criterio_de_un_apagon_declarado(tmp_path, declarado):
    """CTR1-N15: el control miraba todo lo retenido, que ya son semanas: un apagon viejo, o uno de ayer ya declarado, lo dejaba rojo para siempre.
    Un corte sin declarar sigue saliendo rojo."""
    async with esquema("liquidations", "liquidations_realtime", "data_gap") as (con, dsn):
        fin = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        t = [fin - timedelta(minutes=5 * i) for i in range(1, 12 * 24 * 10)]
        apagon = [(fin - timedelta(hours=30), fin - timedelta(hours=24)), (fin - timedelta(days=8), fin - timedelta(days=7))]
        usd = {x: 9_000_000.0 if x.hour % 6 == 5 and x.minute == 55 else 1_000.0 for x in t}  # una rafaga al borde de una hora: el caso P1
        S = "BTCUSDT_PERP.A"
        await con.executemany("INSERT INTO liquidations (ts, symbol, interval, long_liq, short_liq) VALUES ($1,$2,'5min',$3,0)", [(x, S, u) for x, u in usd.items()])
        await con.executemany("INSERT INTO liquidations_realtime (ts, symbol, exchange, side, price, qty, notional_usd, event_id) VALUES ($1,$2,'binance','long',1,1,$3,$4)",
                              [(x, S, u, x.isoformat()) for x, u in usd.items() if not any(a <= x < b for a, b in apagon)])
        if declarado:
            await _hueco(con, "liquidations", "binance", S, *apagon[0])
        h = arnes(tmp_path)
        p = subprocess.run(["bash", str(CHECKS / "K80-control.bash")], capture_output=True, text=True, timeout=120,
                           env={**os.environ, "K80_HARNESS": str(h), "BANCO_DSN": dsn})
    assert (p.returncode, "[FALLA] N4 " in p.stdout or "[FALLA] N4b" in p.stdout) == ((0, False) if declarado else (1, True)), p.stdout + p.stderr


# CTR1-N19 y N20: la ventana de 1 minuto acaba en las dos matrices en el ultimo tramo servido, y tambien tiene que ser la misma cifra
LECTURA = "2026-12-26T06:20:30+00:00"


def _sobre(uno: dict | None = None, cinco: dict | None = None, estado: dict | None = None, cvd_uno: float | None = 100.0) -> dict:
    """Un sobre con las ventanas de 1 y de 5 minutos: iguales en las dos matrices, salvo lo que se cambie."""
    def fila(w: str, hueco: float, mas: dict | None) -> dict:
        return {"window": w, "as_of": LECTURA, "spot_delta": 100.0, "fut_delta": -50.0, "spot_end_gap_seconds": hueco, "futures_end_gap_seconds": hueco,
                "spot_coverage_status": "complete", "futures_coverage_status": "complete", "spot_coverage_reason": None, "futures_coverage_reason": None,
                **(mas or {})}

    def ventana(segundos: int, spot: float | None) -> dict:
        return {"window_seconds": segundos, "spot": spot, "futures": -50.0, "spot_status": estado or {"reason": None}, "futures_status": {"reason": None}}

    return _con_estructura([fila("1m", 10.5, uno), fila("5m", 10.5, cinco)],
                           {"as_of": LECTURA, "windows": {"1m": ventana(60, cvd_uno), "5m": ventana(300, 100.0)}})


def _con_estructura(delta: list, cvd: dict) -> dict:
    return {"symbol": "BTCUSDT_PERP.A", "envelope_cut": {"snapshot": "repeatable_read"}, "delta_matrix": delta, "cvd_matrix": cvd,
            "structure_horizons": {"1h": {"structure": "bullish", "close": 1.0, "close_bar_start": None}},
            "structure_detail": {"horizons": {"1h": {"state": "bullish", "close": 1.0, "close_bar_start": None}}}}


def _k84(tmp_path, sobre: dict) -> tuple[int, str]:
    arnes(tmp_path, prodsql=PROD, api=canal(tmp_path, "api", [("ai/context", 0, json.dumps(sobre))]))
    return corre(tmp_path, K84, PY=sys.executable, K84_SIMBOLOS="BTCUSDT_PERP.A")


@pytest.mark.parametrize(("cambios", "rc_debido", "dice"), [
    ({}, 0, "4 parejas ventana-pata, 4 con cifra en LAS DOS"),
    ({"uno": {"spot_delta": 777.0}}, 1, "B · BTCUSDT_PERP.A 1m/1m(60s).spot"),
    ({"uno": {"fut_delta": 3.0}}, 1, "B · BTCUSDT_PERP.A 1m/1m(60s).futuros"),
    ({"uno": {"spot_delta": None, "spot_coverage_reason": "span_incomplete"}}, 1, "C · BTCUSDT_PERP.A 1m/1m(60s).spot"),
    ({"cvd_uno": None, "estado": {"reason": "stale"}}, 1, "C · BTCUSDT_PERP.A 1m/1m(60s).spot"),
    ({"cinco": {"spot_delta": 777.0}}, 1, "B · BTCUSDT_PERP.A 5m/5m(300s).spot"),
    ({"cinco": {"spot_delta": None, "spot_coverage_reason": "span_incomplete"}}, 1, "C · BTCUSDT_PERP.A 5m/5m(300s).spot"),
])
def test_k84_la_ventana_de_un_minuto_tambien_tiene_que_ser_la_misma(tmp_path, cambios, rc_debido, dice):
    rc, sale = _k84(tmp_path, _sobre(**cambios))
    assert rc == rc_debido and dice in sale, sale


@pytest.mark.parametrize("segundo", [1, 3.5])
async def test_k84_las_dos_matrices_de_verdad_salen_verdes_y_ve_volver_cab1_n8(tmp_path, segundo):
    """Con las funciones que arman el sobre: verde; y con la de CVD acabada otra vez en la lectura, rojo en la de 1 minuto y en ninguna mas."""
    from sla_base import CONTADO, CORTE, FUTUROS, MIN, SEG, S, cubo, mercado

    from app.scalp_logic import cvd_matrix
    from app.ventana_corta import matriz, matriz_cvd

    lectura = CORTE + timedelta(seconds=segundo)
    async with mercado() as c:
        for i in range(120):
            for pata, parte in ((FUTUROS, 1.0), (CONTADO, 0.1)):
                await cubo(c, CORTE - 10 * MIN + 5 * i * SEG, (1000.0 + i * i) * parte, 40.0, pata=pata)
        delta = await matriz(c, S, [("1m", 60), ("5m", 300)], lectura)
        buena, vieja = await matriz_cvd(c, S, lectura), await cvd_matrix(c, S, lectura)
    rc, sale = _k84(tmp_path, _con_estructura(delta, buena))
    assert rc == 0 and "4 con cifra en LAS DOS" in sale, sale
    (tmp_path / "otra").mkdir()
    rc, sale = _k84(tmp_path / "otra", _con_estructura(delta, vieja))
    assert rc == 1 and "1m/1m(60s).spot" in sale and "1m/1m(60s).futuros" in sale and "5m/5m" not in sale, sale
