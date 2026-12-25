"""CTL1 · un check que no pudo medir no dice verde. Los cabos sueltos de la revision OJO-2 -vistos leyendo, sin probar- con su doble, y
los bordes de los hallazgos cuyas pruebas estan en tests/test_ojo2_0N.py. Cada caso falla en el arbol de antes salvo los «control»."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from datetime import datetime, timedelta

import pytest
import test_hal1_k92b as k92b
import test_k134_ausentes as k134
import test_l76b_k07 as k07
import test_l76b_k119 as k119m
from banco_checks import CHECKS, ROOT, SQL_DE_VERDAD, arnes, corre, ejecutable, esquema
from test_l76b_k119 import k119  # noqa: F401

COINS = ("BTC", "ETH", "SOL")


def canal(tmp, nombre, *reglas) -> str:
    """Un canal que contesta por el texto de lo pedido: (patron, rc, texto); manda la primera regla."""
    casos = "".join(f"  *{chr(39)}{p}{chr(39)}*) {'cat' if not rc else 'cat >&2'} <<'FIN_X'\n{t}\nFIN_X\n    exit {rc} ;;\n" for p, rc, t in reglas)
    return f'#!/bin/bash\ncase "$*" in\n{casos}  *) echo "sin regla: $*" >&2; exit 97 ;;\nesac\n'


# ---- K07 · 1.200 pruebas cuando hay miles
@pytest.fixture
def clon(tmp_path):
    """Un clon con 1.500 funciones de prueba escritas en su commit."""
    r = tmp_path / "clon"
    (r / "tests").mkdir(parents=True)
    for sub in (".github/workflows", "harness/checks"):
        (r / sub).mkdir(parents=True)
    (r / ".github/workflows/ci.yml").write_bytes((ROOT / ".github/workflows/ci.yml").read_bytes())
    for f in ("harness/checks/K07-saltadas.py", *(str(x.relative_to(ROOT)) for x in (ROOT / "tests").glob("saltadas*"))):
        (r / f).write_bytes((ROOT / f).read_bytes())
    (r / "tests/test_a.py").write_text("".join(f"def test_{i}(): pass\n" for i in range(1000)) + "class T:\n"
                                       + "".join(f"    async def test_m{i}(self): pass\n" for i in range(500)) + "def ayuda(): pass\n")
    g = ["git", "-C", str(r), "-c", "user.name=x", "-c", "user.email=x@x"]
    for o in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
        subprocess.run([*g, *o], check=True, capture_output=True)
    return r, subprocess.run([*g, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize(("pasan", "rc_debido"), [(1497, 0), (1496, 1), (1200, 1)])  # con los 3 saltos: 1500 justos, y uno menos
def test_k07_no_basta_el_suelo_fijo_si_el_commit_tiene_mas_pruebas_escritas(tmp_path, clon, pasan, rc_debido):
    repo, sha = clon
    arnes(tmp_path)
    ejecutable(tmp_path / "bin/gh", k07.GH)
    rc, sale = corre(tmp_path, k07.K07, repo=repo, PATH=f"{tmp_path / 'bin'}:{os.environ['PATH']}",
                     **{**k07.BUENO, "F_ULTIMO": f"555 {sha}", "F_SHA": sha, "F_LOG_PR": k07._log(pasan)})
    assert rc == rc_debido and ("su commit tiene 1500 funciones de prueba escritas" in sale) == bool(rc_debido), sale


# ---- K71 · el inventario que no contesta se leia como «0 con huecos»
def test_k71_sin_el_inventario_no_hay_veredicto(tmp_path):
    def pasa(inventario):
        arnes(tmp_path, prodsql=canal(tmp_path, "prodsql", ("count(*) FROM data_gap", 0, "17"), inventario, ("oi_bybit", 0, "55.1")))
        return corre(tmp_path, "K71-la-sonda-juzga-a-quien-dice.sh")
    rc, sale = pasa(("SELECT feed", 0, ""))
    assert rc == 0, sale  # control: contesto que no hay ninguno
    rc, sale = pasa(("SELECT feed", 1, "ERROR: canceling statement"))
    assert rc == 2 and "que feeds tienen huecos" in sale, sale


# ---- K76 · un brazo sin medir se comia el rojo de otro
def test_k76_lo_que_se_midio_mal_manda_sobre_lo_que_no_se_midio():
    """La cola del veredicto, tal cual esta en el check: con un ROJO y un NOMED, con solo NOMED, y con solo ROJO."""
    texto = (CHECKS / "K76-la-ventana-que-pides.sh").read_text(encoding="utf-8")
    cola = texto[texto.index("# --- veredicto ---"):]
    for fallos, rc_debido, dice in (
            (["a brazo A: NOMED x", "b brazo B: rotula mal"], 1, "ROJO: 1 desajustes de ventana en 140 · ts::date usa la TZ de sesion, no UTC · y 1 sin medir"),
            (["a brazo A: NOMED x", "brazo C: NOMED y"], 2, "NO MEDIDO: 2 incidencias en 140, todas por canal"),
            (["b brazo B: rotula mal"], 1, "ROJO: 1 desajustes de ventana en 140 · ts::date usa la TZ de sesion, no UTC\n"), ([], 0, "VERDE")):
        guion = f"set -uo pipefail\nDONDE=140; SIMBOLOS='a b'; notas=()\nfallos=({' '.join(map(repr, fallos))})\n{cola}"
        r = subprocess.run(["bash", "-c", guion], capture_output=True, text=True)
        assert r.returncode == rc_debido and dice in r.stdout, (fallos, r.returncode, r.stdout, r.stderr)


# ---- K92 · una caida no escribe Stopping
def _caida(h: int, unidad="coinalyze-scalp.service") -> list[str]:
    d = f"2026-12-20T{h:02d}"
    return [f"{d}:16:55.000000+00:00 systemd[1]: {unidad}: Main process exited, code=killed, status=9/KILL",
            f"{d}:16:55.000001+00:00 systemd[1]: {unidad}: Failed with result 'signal'.",
            f"{d}:17:14.000000+00:00 systemd[1]: Started {unidad}."]


@pytest.mark.parametrize(("cov", "rc_debido"), [(55, 0), (60, 1)])
def test_k92_las_caidas_tambien_son_paradas(tmp_path, cov, rc_debido):
    journal, filas = [], []
    for h in range(8):
        d = f"2026-12-20T{h:02d}"
        journal += _caida(h)
        filas += [f"{d}:15|0|6|60", f"{d}:16|5|6|{cov if h == 7 else 55}", f"{d}:17|14|6|46"]
    rc, sale = k92b._lanza(tmp_path, k92b.K92B, journal, filas, "coinalyze-scalp.service", "futures_trades_agg")
    assert rc == rc_debido and "8 ventana(s)" in sale, sale


def test_k92_el_proceso_que_sale_despues_del_stopping_no_abre_otra_parada(tmp_path):
    d = "2026-12-20T00"
    u = "coinalyze-scalp.service"
    journal = [f"{d}:16:50.000000+00:00 systemd[1]: Stopping {u}...", _caida(0)[0], f"{d}:17:14.000000+00:00 systemd[1]: Started {u}."]
    filas = [f"{d}:15|0|6|60", f"{d}:16|10|6|55", f"{d}:17|14|6|46"]
    rc, sale = k92b._lanza(tmp_path, k92b.K92B, journal, filas, u, "futures_trades_agg")
    assert rc == 1 and "1 ventana(s)" in sale and "permite<=50 dice=55" in sale, sale


# ---- K105 · la consulta de las velas que falla se leia como «0 comparadas, 0 difieren»
def test_k105_las_velas_sin_contestar_no_son_cero_comparadas(tmp_path):
    guion = (CHECKS / "K105-el-registro-antes-del-resultado.sh").read_text(encoding="utf-8")
    assert guion.count('"comparadas": null') == 1 and '"comparadas": 0' not in guion
    from test_ctl1_canales import maquina
    with maquina(tmp_path) as m:
        _, sale, llamadas = m.corre("K105-el-registro-antes-del-resultado.sh")
        n = next(i for i, x in enumerate(llamadas, 1) if "'comparadas'" in x)
        assert "comparadas con las asentadas: 0, difieren: 0" in sale, sale[-600:]
        _, sale, _ = m.corre("K105-el-registro-antes-del-resultado.sh", n, "error")
        assert "comparadas con las asentadas: SIN MEDIR" in sale, sale[-600:]


# ---- K119 · la candidata viva cuyo cursor se paro con la cinta todavia a mano
@pytest.mark.parametrize(("retraso_s", "parada"), [(3600, False), (3601, True), (30 * 3600, True)])
async def test_k119_activa_y_parada_dentro_de_la_cinta(k119, monkeypatch, retraso_s, parada):  # noqa: F811
    cinta = k119m.CINTA
    cursor = cinta + timedelta(minutes=1)
    c = k119.sb.carga()[0]
    c.retirada = None
    monkeypatch.setattr(k119.sb, "carga", lambda: [c])
    monkeypatch.setattr(k119, "recalcula", lambda *a: [])
    async with esquema(*k119m.TABLAS) as (con, dsn):
        await k119m._planta(con, c, [], cursor, cinta)
        await con.execute("INSERT INTO orderflow_cinta VALUES ($1, 'binance_usdm', $2, 100, 1, 100, true, 'z')", cursor + timedelta(seconds=retraso_s), c.simbolo)
        monkeypatch.setenv("BANCO_DSN", dsn)
        await asyncio.to_thread(k119.produccion)
    assert bool(k119.condenas) is parada and not k119.faltas, (k119.condenas, k119.faltas)
    if parada:
        assert "candidata ACTIVA y parada: su cursor quedo en 12-21 00:01Z" in k119.condenas[0]


# ---- K125 · el fichero es el del release y systemd corre con el de antes
@pytest.mark.parametrize(("recarga", "rc_debido"), [("no", 0), ("yes", 1)])
def test_k125_una_unidad_sin_daemon_reload_es_deriva(tmp_path, recarga, rc_debido):
    manifiesto = [x.split() for x in (ROOT / "deploy/140/unidades.txt").read_text().splitlines() if x.startswith("deploy/")]
    sha = "\n".join(f"{'a' * 64}  /etc/systemd/system/{d}\n{'a' * 64}  /opt/coinalyze/current/{o}" for o, d in manifiesto)
    unidades = sorted({d.split(".d/")[0] for _, d in manifiesto})
    show = "\n\n".join(f"Restart=on-failure\nId={u}\nDropInPaths=\nNeedDaemonReload={recarga if u == 'coinalyze-api.service' else 'no'}" for u in unidades)
    arnes(tmp_path, prod=canal(tmp_path, "prod", ("readlink -f", 0, "INICIO\n/opt/coinalyze/releases/x\n" + "\n".join("  ".join(m) for m in manifiesto) + "\nFIN"),
                               ("sha256sum", 0, f"INICIO\n{sha}\nSHOW\n{show}\n\nFIN")))
    rc, sale = corre(tmp_path, "K125-las-unidades-que-derivan.sh")
    assert rc == rc_debido and ("coinalyze-api.service: systemd corre con la unidad de antes" in sale) == bool(rc_debido), sale


# ---- K37 · la moneda callada mas de 30 dias salia de la lista
async def test_k37_la_moneda_callada_mas_de_treinta_dias_sigue_contando(tmp_path):
    tablas = ("long_short_ratio", "funding_rate", "open_interest", "oi_bybit", "predicted_funding_rate", "ohlcv", "spot_trades_agg", "futures_trades_agg", "liquidations")
    async with esquema(*tablas) as (con, dsn):
        for moneda in COINS:
            await con.execute("INSERT INTO funding_rate(ts,symbol,interval,fr_open,fr_high,fr_low,fr_close) SELECT t,$1,'5min',.01,.01,.01,.01 FROM "
                              "generate_series(date_trunc('day', now()) - interval '40 days', now(), interval '5 min') t", f"{moneda}USDT_PERP.A")
        arnes(tmp_path)
        _, sale = await asyncio.to_thread(corre, tmp_path, "K37-tasa-de-perdida.sh", dsn=dsn)
        assert "monedas sin NI UNA fila" not in sale, sale[:600]
        await con.execute("DELETE FROM funding_rate WHERE symbol LIKE 'SOL%' AND ts > now() - interval '31 days'")
        rc, sale = await asyncio.to_thread(corre, tmp_path, "K37-tasa-de-perdida.sh", dsn=dsn)
    assert rc == 1 and "monedas sin NI UNA fila en 30 dias en un feed que trae a las otras: funding_rate/SOLUSDT_PERP.A" in sale, sale[:600]


# ---- F7, F9, F10 · los bordes de K81, K80 y K98
def _k80(tmp_path, servido, real="200000.00", rc_real=0, cortada=False):
    sql = canal(tmp_path, "prodsql", ("count(DISTINCT exchange)", 0, "2|500000"), ("WITH fin AS", 0, "99.8|7.0|CUBRE|1000000|1002000"),
                ("SUM(notional_usd)", rc_real, real))
    m = json.dumps({"matrix": [{"window": w, "long_liq": servido * 0.75, "short_liq": servido * 0.25, "venues": ["binance", "bybit"]} for w in ("30m", "1h", "4h")]})
    arnes(tmp_path, prodsql=sql, api=canal(tmp_path, "api", ("liquidations", 0, m[:len(m) // 2] if cortada else m)))
    return corre(tmp_path, "K80-la-matriz-cambia-de-universo.sh")


@pytest.mark.parametrize(("servido", "rc_debido"), [(210_000, 0), (210_200, 1), (190_000, 0), (189_800, 1)])
def test_k80_el_borde_del_cinco_en_los_dos_sentidos(tmp_path, servido, rc_debido):
    rc, sale = _k80(tmp_path, servido)
    assert rc == rc_debido and (not rc or f"{'sobra' if servido > 200_000 else 'falta'} 5.1 %" in sale), sale


def test_k80_sin_la_suma_de_140_o_con_la_respuesta_cortada_no_hay_veredicto(tmp_path):
    rc, sale = _k80(tmp_path, 200_000, real="ERROR: canceling", rc_real=1)
    assert rc == 2 and "140 no contesto cuanto se liquido" in sale, sale
    rc, sale = _k80(tmp_path, 200_000, cortada=True)
    assert rc == 2 and "no se deja leer como JSON" in sale, sale


G = 1 << 30


@pytest.mark.parametrize(("libres", "suelo", "rc_debido", "dice"), [
    (G, 5 * G, 1, "143 / tiene"), (G - 1, "", 1, "por debajo del minimo de"), (60 * G, 5 * G, 0, "")])
def test_k98_el_minimo_manda_aunque_falte_el_suelo_de_143(tmp_path, libres, suelo, rc_debido, dice):
    rc, sale = _k98(tmp_path, libres, suelo)
    assert rc == rc_debido and dice in sale, (rc, sale)


@pytest.mark.parametrize("libres", [G, 60 * G])
def test_k98_sin_el_suelo_de_143_no_hay_veredicto(tmp_path, monkeypatch, libres):
    monkeypatch.setenv("ESPEJO_DB", "ctl1_no_existe")  # si no, donde hay espejo se mediria, y la prueba no miraria nada
    rc, sale = _k98(tmp_path, libres, "")
    assert rc == 2 and "NO se pudo medir el suelo de 143" in sale, (rc, sale)


def _k98(tmp_path, libres, suelo):
    arnes(tmp_path, prod=canal(tmp_path, "prod", ("predeploy-", 0, str(G // 2))))
    return corre(tmp_path, "K98-el-disco-que-nadie-mira.sh", K98_DF_143=f"{100 * G} {100 * G - libres} {libres} 40% /dev/x", K98_SUELO_143=str(suelo),
                 K98_DF_140=f"{100 * G} {40 * G} {60 * G} 40% /dev/y")


# ---- F12 · K134: las formas nuevas y las que no son
@pytest.mark.parametrize("fuente", [
    "y = 0 if x is None else x", "y = x if x is not None else 0", "y = float(x) if x is not None else 0.0", "y = x if x else 0", "y = 0 if not x else x",
    "y = Decimal(str(x)) if x else Decimal(0)", "y = 0 if x is None or z is None else x - z", "y = x - z if x is not None and z is not None else 0",
    "y = 0.0 if x == None else x", "if x is None:\n    x = 0", "def f(x):\n    if x is None:\n        return 0\n    return x"])
def test_k134_el_cero_en_la_rama_de_lo_que_falta(fuente):
    assert len(k134._py(fuente)) == 1, k134._py(fuente)


@pytest.mark.parametrize("fuente", [
    "y = a / b if b else 0", "y = 0 if a > 1 else a", "y = None if x is None else x", "y = 0 if x is not None else 1", "y = x if x is None else 0",
    "y = 1 if x is None else 0", "if x is None:\n    x = 1", "if x is not None:\n    x = 0", "y = 0 if a else b"])
def test_k134_los_ceros_que_no_vienen_de_una_ausencia(fuente):
    assert k134._py(fuente) == []


@pytest.mark.parametrize(("sql", "cuantos"), [
    ("SELECT CASE WHEN x IS NULL THEN 0 ELSE x END", 1), ("SELECT CASE WHEN x IS NOT NULL THEN x ELSE 0 END", 1),
    ("SELECT CASE WHEN a > 1 THEN 1 WHEN x IS NULL THEN 0.0 ELSE 2 END", 1), ("SELECT CASE WHEN x IS NULL THEN NULL ELSE 0 END", 0),
    ("SELECT CASE WHEN a > 1 THEN 1 ELSE 0 END", 0), ("SELECT CASE WHEN x IS NULL THEN 1 ELSE x END", 0),
    ("SELECT CASE WHEN a THEN (CASE WHEN x IS NULL THEN 0 ELSE x END) ELSE 1 END", 1), ("SELECT CASE WHEN x IS NULL THEN 0", 0)])
def test_k134_el_case_que_da_cero_a_lo_que_es_null(sql, cuantos):
    assert len(k134.K["halla_sql"](sql)) == cuantos, k134.K["halla_sql"](sql)


def test_banco_el_canal_de_mentira_contesta_por_lo_que_se_pide(tmp_path):
    assert SQL_DE_VERDAD and datetime
    c = ejecutable(tmp_path / "c", canal(tmp_path, "c", ("uno", 0, "1"), ("dos", 3, "mal")))
    r = [subprocess.run([str(c), x], capture_output=True, text=True) for x in ("uno", "dos", "tres")]
    assert [(x.returncode, x.stdout) for x in r] == [(0, "1\n"), (3, ""), (97, "")]


def test_k104_las_retenciones_sin_leer_no_son_las_de_config(tmp_path):
    """Un 140 que no contesta por su entorno no es uno sin ninguna puesta: con los valores de config.py se juzgaban otros dias."""
    h = arnes(tmp_path, prod=canal(tmp_path, "prod", ("coinalyze.env", 7, "")), prodsql=canal(tmp_path, "prodsql", ("relispartition", 0, "T|futures_trades_agg")))
    (h / "checks").mkdir(exist_ok=True)
    (h / "checks/K104-tablas.tsv").write_text((CHECKS / "K104-tablas.tsv").read_text(encoding="utf-8"), encoding="utf-8")
    rc, sale = corre(tmp_path, "K104-el-dia-cerrado-que-encoge.sh")
    assert rc == 2 and "no contesto por las retenciones de su entorno (rc=7)" in sale, (rc, sale)
