"""L76B-N3: el minuto de una parada se mira en futures_trades_agg igual que en spot_trades_agg.

Los dos canales de K92 son dobles que contestan SEGUN lo que se les pide: el journal de una unidad solo sale si se pide esa
unidad, y las filas de una tabla solo si la consulta la nombra."""
from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from l76a_base import ayer, esquema, nombre  # noqa: F401 -- las fixtures

from app import scalp_collector, ws_collector

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "harness/checks"
K92B = CHECKS / "K92b-el-minuto-que-miente-en-futuros.sh"
PROD = """#!/bin/sh
case "$1" in *"-u $UNIDAD_DOBLE "*) cat "$DOBLES/journal" ;; esac
tope=$(printf '%s' "$1" | sed -n 's/.* -n \\([0-9]*\\) .*/\\1/p')
n=${LINEAS:-3270}; [ "$n" -gt "$tope" ] && n=$tope
echo "K92TOTAL $n"
"""
PRODSQL = """#!/bin/sh
case "$1" in *"LEFT JOIN $TABLA_DOBLE a "*) cat "$DOBLES/filas" ;; *) echo "ERROR: otra tabla" ;; esac
"""


def _corre(tmp: Path, check: Path, cov: int, ventanas: int = 8, unidad="coinalyze-scalp.service",
           tabla="futures_trades_agg", para="55.000000", otras=55, **env) -> tuple[int, str]:
    """`ventanas` paradas de hh:16:55 a hh:17:14, y el minuto 16 de la ultima con `cov` segundos (caben 55); `otras`, las demas."""
    journal, filas = [], []
    for h in range(ventanas):
        d = f"2026-12-20T{h:02d}"
        journal += [f"{d}:16:{para}+00:00 systemd[1]: Stopping {unidad}...", f"{d}:17:14.000000+00:00 systemd[1]: Started {unidad}."]
        filas += [f"{d}:15|0|6|60", f"{d}:16|5|6|{cov if h == ventanas - 1 else otras}", f"{d}:17|14|6|46"]
    return _lanza(tmp, check, journal, filas, unidad, tabla, **env)


def _lanza(tmp: Path, check: Path, journal: list[str], filas: list[str], unidad: str, tabla: str, prodsql: str = PRODSQL,
           **env) -> tuple[int, str]:
    for guion, texto in (("prod", PROD), ("prodsql", prodsql)):
        (tmp / guion).write_text(texto)
        (tmp / guion).chmod(0o755)
    (tmp / "journal").write_text("\n".join(journal) + "\n")
    (tmp / "filas").write_text("\n".join(filas) + "\n")
    limpio = {k: v for k, v in os.environ.items() if not k.startswith("K92")}
    r = subprocess.run(["bash", str(check)], capture_output=True, text=True, timeout=120, check=False, env={
        **limpio, "REPO": str(ROOT), "K92_PROD": str(tmp / "prod"), "K92_PRODSQL": str(tmp / "prodsql"),
        "DOBLES": str(tmp), "UNIDAD_DOBLE": unidad, "TABLA_DOBLE": tabla, **env})
    return r.returncode, r.stdout + r.stderr


@pytest.mark.parametrize(("cov", "rc_esperado"), [(55, 0), (56, 1), (60, 1)])
def test_el_minuto_de_la_parada_en_futuros(tmp_path, cov, rc_esperado):
    """El borde exacto: 5 s parado dejan 55; 56 ya es mentira."""
    rc, sale = _corre(tmp_path, K92B, cov)
    assert rc == rc_esperado, sale
    if rc:
        assert "1 minuto(s) de futures_trades_agg declaran MAS cobertura" in sale and f"07:16 caido=5s permite<=55 dice={cov}" in sale


@pytest.mark.parametrize(("para", "bien"), [("51.801379", 52), ("59.997463", 60), ("51.903747", 52), ("58.621133", 59)])
def test_las_cuatro_paradas_que_acusaba_sin_que_nadie_mintiera(tmp_path, para, bien):
    """Produccion, 2026-12-16 a 12-22: cuatro minutos bien escritos, y K92b los daba por mentira. Uno mas si lo es."""
    rc, sale = _corre(tmp_path, K92B, bien, para=para, otras=bien)
    assert "ROJO" not in sale and rc == (0 if bien < 60 else 2), sale  # en el 59,997 no hay nada que exhibir: no gana un verde
    if bien < 60:
        rc, sale = _corre(tmp_path, K92B, bien + 1, para=para, otras=bien)
        assert rc == 1 and f"permite<={bien} dice={bien + 1}" in sale and "ROJO (VIVO): 1 minuto(s)" in sale, sale


@pytest.mark.parametrize("colector", [scalp_collector, ws_collector], ids=lambda m: m.__name__)
@pytest.mark.parametrize("lado", ["para", "arranca"])
def test_lo_que_permite_es_la_cuenta_del_colector(tmp_path, colector, lado):
    """Lo que K92 permite sale de la cuenta del colector, en las dos puntas: nunca menos, que seria acusar a quien no miente, ni mas de un
    segundo de sobra. Sobra desde LR10-S, que cuenta por debajo; K92 redondea al mas cercano, como las filas de antes de su despliegue."""
    segundos = ["0.300000", "30.401000", "42.399000", "51.801379", "52.500000", "55.000000"]
    journal, filas, bien = [], [], {}
    for h, x in enumerate(segundos):
        d = f"2026-12-20T{h:02d}"
        ini, fin = (f"16:{x.zfill(9)}", "18:00.000000") if lado == "para" else ("16:00.000000", f"17:{x.zfill(9)}")
        journal += [f"{d}:{ini}+00:00 systemd[1]: Stopping coinalyze-scalp.service...",
                    f"{d}:{fin}+00:00 systemd[1]: Started coinalyze-scalp.service."]
        m = f"{d}:16" if lado == "para" else f"{d}:17"
        ts, t = (int(datetime.fromisoformat(f"{m}:00+00:00").timestamp()), float(x))
        bien[m] = (max(colector.segundos_cubiertos(ts, inicio=0.0, fin=ts + t + tarde) for tarde in (0.0, 0.05, 0.1))
                   if lado == "para" else colector.segundos_cubiertos(ts, inicio=ts + t))
        filas += [f"{d}:14|0|6|60", f"{m}|30|6|61"]
    rc, sale = _lanza(tmp_path, K92B, journal, filas, "coinalyze-scalp.service", "futures_trades_agg")
    permite = {m: int(n) for m, n in re.findall(r"(\S+) caido=30s permite<=(\d+) dice=61", sale)}
    assert rc == 1 and permite.keys() == bien.keys() and all(0 <= permite[m] - bien[m] <= 1 for m in bien), (sale, bien)


def test_sin_fraccion_en_la_marca_solo_se_acusa_lo_que_no_cabe_en_ese_segundo(tmp_path):
    assert _corre(tmp_path, K92B, 56, para="55")[0] == 0
    rc, sale = _corre(tmp_path, K92B, 57, para="55")
    assert rc == 1 and "permite<=56 dice=57" in sale, sale


def test_el_journal_se_pide_con_microsegundos():
    k92 = (CHECKS / "K92-el-minuto-que-miente.sh").read_text()
    assert k92.count("-o short-iso-precise ") == 1 and "-o short-iso " not in k92


async def test_con_la_consulta_de_verdad_contra_la_base(esquema, nombre, tmp_path):  # noqa: F811
    """Las paradas de produccion y la tabla de verdad: ninguna miente, y con un segundo de mas en una sola, esa."""
    _, c = esquema
    dia, journal = datetime.fromtimestamp(ayer(), scalp_collector.UTC), []
    casos = [(8, "51.903747", 52), (12, "58.621133", 59), (15, "59.997463", 60), (17, "51.801379", 52)]
    async def fila(m, cov):
        await c.execute("INSERT INTO futures_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,large_buy_usd,"
                        "large_sell_usd,trade_count,covered_seconds) VALUES ($1,'BTCUSDT_PERP.A','binance',1,'1min',1,1,0,0,5,$2)", m, cov)
    for h, para, cov in casos:
        m = dia + timedelta(hours=h, minutes=26)
        journal += [f"{m:%Y-%m-%dT%H:%M}:{para}+00:00 systemd[1]: Stopping coinalyze-scalp.service...",
                    f"{m + timedelta(minutes=1):%Y-%m-%dT%H:%M}:08.804230+00:00 systemd[1]: Started coinalyze-scalp.service."]
        for k, x in ((-1, 60), (0, cov), (1, 51), (2, 60)):
            await fila(m + timedelta(minutes=k), x)
    def corre():
        return _lanza(tmp_path, K92B, journal, [], "coinalyze-scalp.service", "futures_trades_agg",
                      PGOPTIONS=f"-c search_path={nombre},public -c timezone=UTC",
                      prodsql='#!/bin/sh\nexec psql -X -q -At -v ON_ERROR_STOP=1 -d "$TEST_DATABASE_URL" -c "$1"\n')
    rc, sale = corre()
    assert rc == 2 and "poblacion: 8 minuto(s) tocados por 4 ventana(s)" in sale and "solo hubo 3 ocasion(es)" in sale, sale
    assert "control: 8 de 8 minutos intactos declaran 60" in sale and "15:26(caido=1s cov=60)" in sale, sale
    await c.execute("UPDATE futures_trades_agg SET covered_seconds=53 WHERE ts=$1", dia + timedelta(hours=8, minutes=26))
    rc, sale = corre()
    assert rc == 1 and "ROJO (VIVO): 1 minuto(s)" in sale and "08:26 caido=9s permite<=52 dice=53" in sale, sale


def test_k92_sigue_mirando_el_contado(tmp_path):
    k92 = CHECKS / "K92-el-minuto-que-miente.sh"
    rc, sale = _corre(tmp_path, k92, 60, unidad="coinalyze-ws.service", tabla="spot_trades_agg", LINEAS="236")
    assert rc == 1 and "1 minuto(s) de spot_trades_agg" in sale, sale


def test_el_tope_del_journal_cabe_en_el_de_futuros_y_si_muerde_se_dice(tmp_path):
    rc, sale = _corre(tmp_path, K92B, 55)
    assert rc == 0 and "3270 lineas de journal con -n 20000" in sale, sale
    rc, sale = _corre(tmp_path, K92B, 55, LINEAS="30000")
    assert rc == 2 and "EL TOPE MORDIO" in sale, sale


def test_sin_paradas_del_colector_de_futuros_es_no_medido(tmp_path):
    rc, sale = _corre(tmp_path, K92B, 60, ventanas=1, UNIDAD_DOBLE="coinalyze-ws.service")
    assert rc == 2 and "ninguna ventana Stopping->Started de coinalyze-scalp.service" in sale, sale


def test_la_unidad_y_la_tabla_son_las_del_colector_y_el_arnes_lo_corre():
    unidad = (ROOT / "deploy/systemd/coinalyze-scalp.service").read_text()
    assert "app.scalp_collector" in unidad
    assert "INSERT INTO futures_trades_agg" in (ROOT / "app/scalp_collector.py").read_text()
    assert os.access(K92B, os.X_OK) and K92B.suffix == ".sh"  # bin/verify corre checks/*.sh
