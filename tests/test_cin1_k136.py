"""CIN-1, decision 6 · K136: cada minuto que dice 60 s contra el fichero publico de su dia. El guion entero, contra Postgres de verdad y con un
servidor local que publica los ficheros como los publican las bolsas."""
from __future__ import annotations

import base64
import gzip
import hashlib
import http.server
import importlib.util
import io
import os
import subprocess
import sys
import threading
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_lr2_copia import base  # noqa: F401 -- base es una fixture
from test_orderflow_repone_pg import CAB, bd, dsn  # noqa: F401 -- bd y dsn son fixtures

from app import orderflow as OF

RAIZ = Path(__file__).resolve().parents[1]
GUION = RAIZ / "harness/checks/K136-el-minuto-contra-su-fichero.sh"
MIN = timedelta(minutes=1)
SEIS = ["binance_spot", "binance_usdm", "bybit_spot", "bybit_linear", "okx_spot", "okx_swap"]
DIA = datetime(2026, 12, 4, tzinfo=UTC)
ACTIVO = "ETH"                                                              # el que toca el 2026-12-04
AHORA = DIA + timedelta(days=1, hours=9)


def carga():
    spec = importlib.util.spec_from_file_location("k136_fichero", RAIZ / "harness/checks/K136-fichero.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


K = carga()


def linea(v: str, i: int, t: datetime, px: str, q: str, compra: bool = True) -> str:
    ms, inst = int(t.timestamp() * 1000), OF.MERCADOS[v].instrumentos[ACTIVO]
    if v == "binance_spot":
        return f"{i},{px},{q},{i},{i},{ms}000,{not compra},True"
    if v == "binance_usdm":
        return f"{i},{px},{q},{i},{i},{ms},{str(not compra).lower()}"
    if v == "bybit_spot":
        return f"{i},{ms},{px},{q},{'buy' if compra else 'sell'},0"
    if v == "bybit_linear":
        return f"{ms // 1000}.{ms % 1000:04d},{inst},{'Buy' if compra else 'Sell'},{q},{px},ZeroPlusTick,{i},1,{q},1,0"
    if v == "okx_swap":
        q = str(K.Decimal(q) * 10)
    return f"{inst},{i},{'buy' if compra else 'sell'},{px},{q},{ms},0"


CABS = {**CAB, "binance_usdm": "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker",
        "okx_spot": "instrument_name,trade_id,side,price,size,created_time,source"}
CABS["okx_swap"] = CABS["okx_spot"]


def fichero(v: str, lineas: list[str]) -> bytes:
    texto = "\n".join([*([CABS[v]] if v in CABS else []), *lineas]) + "\n"
    if v.startswith("bybit"):
        return gzip.compress(texto.encode())
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("un.csv", texto)
    return b.getvalue()


@pytest.fixture
def bolsas():
    """El servidor. `ficheros`: {ruta: bytes}; `codigos`: {ruta: el HTTP que da en su lugar}; `sin_huella`: rutas con otra huella."""
    class S(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            s = self.server
            s.pedidos.append(self.path)
            ruta = self.path.removesuffix(".CHECKSUM")
            cuerpo, codigo = s.ficheros.get(ruta), s.codigos.get(ruta)
            if codigo or cuerpo is None:
                self.send_response(codigo or 404)
                self.end_headers()
                return
            md5 = base64.b64encode(hashlib.md5(cuerpo + b"x" * (ruta in s.sin_huella)).digest()).decode()
            if self.path.endswith(".CHECKSUM"):
                cuerpo = f"{hashlib.sha256(cuerpo + b'x' * (ruta in s.sin_huella)).hexdigest()}  un.zip\n".encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Content-MD5", md5)
            self.end_headers()
            self.wfile.write(cuerpo[:len(cuerpo) // 2] if ruta in s.cortados else cuerpo)

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), S)
    s.ficheros, s.codigos, s.sin_huella, s.cortados, s.pedidos = {}, {}, set(), set(), []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def ruta(v: str, dia=DIA, activo=ACTIVO) -> str:
    return "/" + K.url_de(v, activo, dia.date()).split("://", 1)[1]


# Las operaciones de cada minuto, en base: 3 en los dos lados. El swap de OKX cuenta contratos (de ETH, 0,1 por contrato).
MINUTOS = [DIA + timedelta(hours=h, minutes=m) for h, m in ((9, 0), (9, 1), (15, 59), (12, 30))]
QS = ("1.5", "0.25", "10")


async def oido(bd, v: str, t: datetime, base_="11.75", n=3, segundos=60, activo=ACTIVO) -> None:  # noqa: F811
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,$3,$4,$5,true)",
                     t, v, activo, segundos, n)
    if n:
        await bd.execute("INSERT INTO orderflow_minuto VALUES ($1,$2,$3,1,1,$4,0,$5,0,0,0,0,0,NULL)", t, v, activo, K.Decimal(base_), n)


async def bien(bd, s, venues=SEIS, dia=DIA) -> None:  # noqa: F811
    await bd.execute("INSERT INTO orderflow_minuto_hecha(ts, symbol, filas) SELECT h, $2, 1 FROM generate_series($1::timestamptz, $1 + interval"
                     " '47 hours', interval '1 hour') h ON CONFLICT DO NOTHING", dia - timedelta(days=1), ACTIVO)
    for v in venues:
        s.ficheros[ruta(v, dia)] = fichero(v, [linea(v, 3 * i + j, t + timedelta(seconds=20 * j), "139.55", q)
                                               for i, t in enumerate(sorted(MINUTOS)) for j, q in enumerate(QS)])
        for t in MINUTOS:
            await oido(bd, v, t)


def corre(dsn, s, **env):  # noqa: F811
    r = subprocess.run(["bash", str(GUION)], capture_output=True, text=True, timeout=120, env={
        **os.environ, "K136_SUJETO": "local", "K136_BASE": dsn, "K136_REPO": str(RAIZ), "K136_PY": sys.executable, "PGTZ": "UTC",
        "K136_FUENTES": f"http://127.0.0.1:{s.server_address[1]}", "K136_PAUSA_S": "0.001", "K136_AHORA": AHORA.isoformat(), **env})
    return r.returncode, r.stdout


@pytest.fixture
async def b(base):  # noqa: F811
    await base.execute("CREATE TABLE IF NOT EXISTS orderflow_minuto_resto PARTITION OF orderflow_minuto DEFAULT")
    await base.execute("TRUNCATE orderflow_minuto")
    yield base
    await base.execute("TRUNCATE orderflow_minuto")


async def test_todo_igual_es_verde_en_las_seis(b, dsn, bolsas):  # noqa: F811
    await bien(b, bolsas)
    rc, x = corre(dsn, bolsas)
    assert rc == 0, x
    assert x.count("4 minutos de 60 s, 0 cortos") == 6 and "K136 VERDE: 0 minutos dicen 60 s y son cortos; 6 bolsas juzgadas" in x
    assert len(bolsas.pedidos) == 8                                                       # seis ficheros y dos .CHECKSUM, uno detras de otro


async def test_el_minuto_del_4_de_diciembre_tal_como_estaba(b, dsn, bolsas):  # noqa: F811
    """2026-12-04T18:01Z, ETH en binance_usdm: 6.254,217 ETH y 2.558 operaciones guardadas; el fichero publico, 99.151,706 y 24.938."""
    v, t = "binance_usdm", DIA + timedelta(hours=18, minutes=1)
    await bien(b, bolsas)
    qs = ["3.975"] * 24937
    qs.append(str(K.Decimal("99151.706") - sum(map(K.Decimal, qs))))
    bolsas.ficheros[ruta(v)] = fichero(v, [linea(v, i, t + timedelta(milliseconds=2 * i), "139.55", q) for i, q in enumerate(qs)])
    await b.execute("DELETE FROM orderflow_cobertura WHERE venue = $1", v)
    await b.execute("DELETE FROM orderflow_minuto WHERE venue = $1", v)
    await oido(b, v, t, "6254.217", 2558)
    rc, x = corre(dsn, bolsas)
    assert rc == 1, x
    assert "ROJO  binance_usdm ETH 2026-12-04T18:01Z le falta el 93.69 % del volumen y 22380 de 24938 operaciones" in x
    assert x.count("ROJO  ") == 1 and "K136 ROJO: 1 minutos" in x and "5 bolsas" not in x
    await b.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE venue = $1", v)                     # ya lo dice: no es cosa suya
    await oido(b, v, t + MIN, "0", 0)
    rc, x = corre(dsn, bolsas)
    assert rc == 0, x


@pytest.mark.parametrize("v", SEIS)
@pytest.mark.parametrize("que", ["una operacion", "un 1e-8", "nada guardado"])
async def test_el_borde_de_lo_corto(b, dsn, bolsas, v, que):  # noqa: F811
    await bien(b, bolsas)
    guardado = {"una operacion": ("11.75", 2), "un 1e-8": ("11.74999999", 3), "nada guardado": (None, 0)}[que]
    if guardado[0] is None:
        await b.execute("DELETE FROM orderflow_minuto WHERE venue = $1 AND ts = $2", v, MINUTOS[1])
    else:
        await b.execute("UPDATE orderflow_minuto SET compra_base = $3::text::numeric, compras = $4 WHERE venue = $1 AND ts = $2", v, MINUTOS[1], *guardado)
    rc, x = corre(dsn, bolsas)
    solo_cuenta_en_okx = v.startswith("okx") and que == "una operacion"                                     # alli la cuenta es otra
    assert rc == (0 if solo_cuenta_en_okx else 1), x
    if rc:
        assert f"ROJO  {v} ETH 2026-12-04T09:01Z le falta el " in x and x.count("ROJO  ") == 1
    if que == "nada guardado":
        assert "100.00 %" in x


async def test_lo_que_esta_al_otro_lado_del_borde_no_se_perdio(b, dsn, bolsas):  # noqa: F811
    await bien(b, bolsas)
    await b.execute("UPDATE orderflow_minuto SET compra_base = 11.5 WHERE venue = 'okx_swap' AND ts = $1", MINUTOS[0])
    await b.execute("UPDATE orderflow_minuto SET compra_base = 12 WHERE venue = 'okx_swap' AND ts = $1", MINUTOS[1])
    rc, x = corre(dsn, bolsas)
    assert rc == 0, x
    await b.execute("UPDATE orderflow_minuto SET compra_base = 11.99 WHERE venue = 'okx_swap' AND ts = $1", MINUTOS[1])
    rc, x = corre(dsn, bolsas)
    assert rc == 1 and "okx_swap ETH 2026-12-04T09:00Z le falta el 2.13 %" in x, x


async def test_un_fichero_que_trae_menos_que_lo_guardado_no_juzga(b, dsn, bolsas):  # noqa: F811
    await bien(b, bolsas)
    v = "bybit_spot"
    bolsas.ficheros[ruta(v)] = fichero(v, [linea(v, j, MINUTOS[0] + timedelta(seconds=j), "139.55", q) for j, q in enumerate(QS)])
    rc, x = corre(dsn, bolsas)
    assert rc == 2 and "bybit_spot ETH 2026-12-04: 4 minutos de 60 s, 0 cortos; SIN JUZGAR 3 en los que" in x, x


async def test_el_dia_de_okx_va_de_16_a_16(b, dsn, bolsas):  # noqa: F811
    """Las 15:59Z del dia entran; las 16:00Z son del fichero de manana, y las 16:00Z de la vispera, del de hoy."""
    v = "okx_swap"
    await bien(b, bolsas, SEIS)
    for t in (DIA + timedelta(hours=16), DIA - timedelta(hours=8, minutes=1)):
        await oido(b, v, t, "0.001", 1)                                                     # cortos los dos, y ninguno de este fichero
    assert corre(dsn, bolsas)[0] == 0
    await oido(b, v, DIA - timedelta(hours=8), "5", 1)
    bolsas.ficheros[ruta(v)] = fichero(v, [linea(v, 1, DIA - timedelta(hours=8), "139", "7")] + [
        linea(v, 3 * i + j + 9, t + timedelta(seconds=j), "139.55", q) for i, t in enumerate(sorted(MINUTOS)) for j, q in enumerate(QS)])
    rc, x = corre(dsn, bolsas)
    assert rc == 1 and "okx_swap ETH 2026-12-03T16:00Z le falta el 28.57 % del volumen\n" in x, x


async def test_si_no_ha_salido_el_de_ayer_vale_el_de_anteayer_y_si_no_no_se_juzga(b, dsn, bolsas):  # noqa: F811
    await bien(b, bolsas)
    rc, x = corre(dsn, bolsas, K136_AHORA=(AHORA + timedelta(days=1)).isoformat())
    assert rc == 0 and x.count("ETH 2026-12-04") == 6, x
    del bolsas.ficheros[ruta("okx_spot")]
    rc, x = corre(dsn, bolsas)
    assert rc == 2 and "okx_spot: SIN JUZGAR, no ha salido el fichero de 2026-12-04 ni el de la vispera" in x and "5 bolsas juzgadas, 1 sin" in x


@pytest.mark.parametrize("codigo", [403, 418, 429])
async def test_al_primer_freno_no_se_pide_nada_mas(b, dsn, bolsas, codigo):  # noqa: F811
    await bien(b, bolsas)
    bolsas.codigos = {ruta(v): codigo for v in SEIS}
    rc, x = corre(dsn, bolsas)
    assert rc == 2 and len(bolsas.pedidos) == 1 and x.count(f"HTTP {codigo}") == 6 and "K136 NO MEDIDO" in x, x


@pytest.mark.parametrize("averia", ["otra huella", "cortado", "500", "no es un fichero", "otra cabecera", "se acaba el tiempo"])
async def test_un_fichero_que_no_vale_no_da_ni_rojo_ni_verde(b, dsn, bolsas, averia):  # noqa: F811
    await bien(b, bolsas)
    await b.execute("UPDATE orderflow_minuto SET compra_base = 1")                          # con el fichero bueno serian rojos todos
    env = {}
    for v in SEIS:
        if averia == "otra huella":
            bolsas.sin_huella.add(ruta(v))
        elif averia == "cortado":
            bolsas.cortados.add(ruta(v))
        elif averia == "500":
            bolsas.codigos[ruta(v)] = 500
        elif averia == "no es un fichero":
            bolsas.ficheros[ruta(v)] = b"<html>mantenimiento</html>" * 9
        elif averia == "otra cabecera":
            bolsas.ficheros[ruta(v)] = gzip.compress(b"a,b\n1,2\n") if v.startswith("bybit") else fichero(v, ["una,linea,rara"])
        else:
            env = {"K136_TOPE_S": "0.0000001"}
    rc, x = corre(dsn, bolsas, **env)
    if averia == "otra huella":                                                             # Bybit no publica huella: lo prueba su CRC
        assert rc == 1 and all("bybit" in y for y in x.splitlines() if y.startswith("ROJO")) and x.count("la huella no es la que publica") == 4, x
    else:
        assert rc == 2 and "ROJO" not in x and x.count("SIN JUZGAR") == 6 and "K136 NO MEDIDO" in x, x


async def test_una_hora_sin_sumar_no_se_juzga_y_sin_base_no_se_mide(b, dsn, bolsas):  # noqa: F811
    await bien(b, bolsas)
    await b.execute("DELETE FROM orderflow_minuto_hecha WHERE date_part('hour', ts AT TIME ZONE 'UTC') = 9")
    await b.execute("DELETE FROM orderflow_minuto WHERE ts < $1", MINUTOS[0] + timedelta(hours=1))
    rc, x = corre(dsn, bolsas)
    assert rc == 0 and x.count("2 minutos de 60 s, 0 cortos") == 6, x
    rc, x = corre("postgresql:///no_existe_cin1", bolsas)
    assert rc == 2 and x.count("la base no contesta") == 6, x


def test_en_tres_dias_los_tres_activos_y_un_ayudante_que_cae_no_es_rojo(tmp_path):
    assert {sorted(OF.ACTIVOS)[(DIA.date() + timedelta(days=i)).toordinal() % 3] for i in range(3)} == {"BTC", "ETH", "SOL"}
    r = subprocess.run(["bash", str(GUION)], capture_output=True, text=True, env={
        **os.environ, "K136_REPO": str(RAIZ), "K136_PY": "/bin/false", "K136_SUJETO": "local", "K136_BASE": "x"})
    assert r.returncode == 2 and r.stdout.startswith("NO MEDIDO: el ayudante")


@pytest.mark.skipif(not os.path.isdir("/home/impl/insumos/limpieza/vision-aggtrades"), reason="los ficheros publicos reales estan en el UCS")
def test_un_fichero_publico_de_verdad_da_el_minuto_de_la_lista():
    """SOLUSDT del 2026-12-04, tal como lo publica Binance: lo que COT-B leyo de el a las 18:01Z."""
    f = Path("/home/impl/insumos/limpieza/vision-aggtrades/SOLUSDT-aggTrades-2026-12-04.zip")
    with f.open("rb") as x:
        vol, n = K.suma_minutos("binance_usdm", "SOL", int(DIA.timestamp()), K._crudo(iter(lambda: x.read(K.TROZO), b""), True))
    assert (vol[18 * 60 + 1], n[18 * 60 + 1]) == (43333202000000, 2550)
