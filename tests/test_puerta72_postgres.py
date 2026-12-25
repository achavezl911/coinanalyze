"""Las consultas de puerta72 contra el esquema de verdad: dan las filas que suponen los dobles de tests/puerta72_banco.py,
su cuenta cuadra, no leen lo de fuera de la ventana y van por un indice de tiempo. Todo en una transaccion que se deshace."""

import dataclasses
import json
import os
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import asyncpg
import pytest
from test_lr2_copia import base as de_cinta  # noqa: F401 -- la base de la reposicion, con otro nombre: aqui `base` es la de la puerta
from test_lr2_copia import copias, corre, deshace, todo
from test_orderflow_repone_pg import M as T0
from test_orderflow_repone_pg import V, bd, dsn, entero, fila, ms, oye, un_dia  # noqa: F401 -- bd y dsn son fixtures

from app import derivados, orderflow
from app.datos import data_gap
from tests.puerta72_banco import NADA, TODAS, Banco, p72

B = datetime(2031, 3, 5, 16, tzinfo=UTC)
A = B - timedelta(hours=72)
MIN = timedelta(minutes=1)
b, a = int(B.timestamp()), int(A.timestamp())


S1 = timedelta(seconds=1)
VENCE = datetime(2031, 3, 4, 8, tzinfo=UTC)
SERIES = [(v, a, A - 40 * S1, B + MIN) for v, a in p72.PERPETUOS] + [
    ("binance_usdm", "BTCUSDT_310627", A - 29 * S1, B), ("bybit_inverse", "BTCUSDM31", A + 600 * MIN, B),  # el segundo nace dentro
    ("bybit_linear", "ETHUSDT-04MAR31", A - 29 * S1, VENCE - 29 * S1), ("bybit_linear", "SOLUSDT-28FEB31", A - 8 * 1440 * MIN, A - 5 * 1440 * MIN)]


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")  # noqa: F811
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tr = c.transaction()
    await tr.start()
    try:
        # las particiones de estos dias que trae el esquema: una ventana de ahora mismo chocaria con ellas (se deshace al acabar)
        for p in await c.fetch("SELECT inhrelid::regclass::text FROM pg_inherits WHERE inhparent IN ('orderflow_minuto'::regclass, "
                               "'derivados_vivo'::regclass)"):
            await c.execute(f"DROP TABLE {p[0]}")
        await c.execute(f"CREATE TABLE p72_minuto PARTITION OF orderflow_minuto FOR VALUES FROM ('{A - 2 * MIN}') TO ('{B + MIN}')")
        # tambien un minuto antes y uno despues de la ventana, incompletos: no tienen que salir
        for t in ("libro_cobertura", "orderflow_cobertura"):
            extra, valor = ("fotos", "240") if t == "libro_cobertura" else ("operaciones", "3")
            await c.execute(f"INSERT INTO {t}(ts, venue, symbol, segundos, {extra}) SELECT ts, v, s, "
                            f"CASE WHEN ts < $1 OR ts >= $2 THEN 7 ELSE 60 END, {valor} FROM generate_series($1::timestamptz - interval "
                            "'1 minute', $2::timestamptz, interval '1 minute') ts, unnest($3::text[]) v, unnest($4::text[]) s",
                            A, B, list(p72.VENUES), list(p72.ACTIVOS))
        await c.execute("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
                        "SELECT ts, s, '1min', 100, 100, 100, 100, 10, 5, 2, 1 FROM generate_series($1::timestamptz - interval '1 minute', "
                        "$2::timestamptz, interval '1 minute') ts, unnest($3::text[]) s", A, B, list(p72.VELA))
        await c.execute(f"CREATE TABLE p72_vivo PARTITION OF derivados_vivo FOR VALUES FROM ('{A - timedelta(days=9)}') TO ('{B + 9 * MIN}')")
        for venue, symbol, desde, hasta in SERIES:
            await c.execute("INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, funding_proximo) "
                            "SELECT t, t, $1, $2, 1, 1, 1, 1, CASE WHEN length($2) = 3 THEN 0 END, CASE WHEN length($2) = 3 THEN t END "
                            "FROM generate_series($3::timestamptz, $4, interval '1 minute') t", venue, symbol, desde, hasta)
        await c.execute("ANALYZE derivados_vivo")
        # data_gap llega mas atras que la ventana, como en 140: sin una fila anterior no se puede contestar
        await _hueco(c, "libro", "okx_spot", "BTC", A - 900 * MIN, A - 890 * MIN, "disconnect", "de antes")
        await c.execute("ANALYZE libro_cobertura; ANALYZE orderflow_cobertura; ANALYZE ohlcv")
        yield c
    finally:
        await tr.rollback()
        await c.close()


class Sin(p72.Canal):
    """Recoge las consultas y las contesta con lo que dio la base; el journal, sin nada pero que llega, y todo activo."""

    def __init__(self, textos=None):
        super().__init__()
        self.textos, self.consultas = textos, {}

    def _corre(self, que, mando):
        if len(mando) > 2:
            return "active\n" * len(p72.UNIDADES) if "is-active" in mando else "1000000000.5 systemd[1]: algo\n" if "-n" in mando else NADA
        self.consultas[que] = mando[1]
        if self.textos is None:
            raise p72.SinRespuesta("aun no")
        return self.textos[que]


def _corre(canal, tmp_path):
    return p72.puerta(b, canal, tmp_path, tmp_path / "no", tmp_path / "no.tsv")


def _consultas(tmp_path) -> dict[str, str]:
    canal = Sin()
    _corre(canal, tmp_path)
    return canal.consultas


async def _pregunta(c, tmp_path):
    """Lo que se mira aqui es lo que contestan, no lo que tardan: con la maquina cargada alguna pasaba de su limite y la prueba
    caia. Cada consulta tiene que traer el suyo, el de puerta72, y se le da diez veces mas; que el limite corta lo dice
    test_el_limite_de_cada_consulta_corta."""
    consultas, textos = _consultas(tmp_path), {}
    for que, q in consultas.items():
        limite, jit, pide = q.split("; ")
        assert (limite, jit) == (f"SET statement_timeout={p72.CONSULTA_MS}", "SET jit=off"), que
        await c.execute(f"SET LOCAL statement_timeout={10 * p72.CONSULTA_MS}")
        await c.execute(jit.replace("SET ", "SET LOCAL "))
        assert await c.fetchval("SHOW jit") == "off"
        textos[que] = "".join(f"{f[0]}\n" for f in await c.fetch(pide))
    return _corre(Sin(textos), tmp_path), textos, consultas


async def _hueco(c, feed, venue, activo, desde, hasta, prueba, motivo):
    await c.execute("INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, evidence_type, "
                    "detection_reason, detection_source, status, resolved_at) VALUES ($1, 'event_stream', $2, 'perp', $3, 'event', $4, $5, "
                    "$6, $7, 'p', 'unrecoverable', now())", feed, venue, activo, desde, hasta, prueba, motivo)


async def test_sano_y_con_huecos(base, tmp_path):
    p, textos, _ = await _pregunta(base, tmp_path)
    assert [c.veredicto for c in p.condiciones[:3]] == ["si"] * 3 and not any(p.medida.segundos.values()) and p.proveedor == 0
    filas = [json.loads(x) for x in textos["libro_cobertura"].splitlines()]
    fin = filas.pop()
    assert fin["fin"] == 54 and fin["desde"] <= a - 60 and set(fin) == {"fin", "desde"}
    banco = Banco(tmp_path)
    assert {k for f in filas for k in f} == set(banco._cobertura("libro")[0]) and len(filas) == 54
    assert {(f["t"], f["ant"], f["sig"], f["entero"], f["s"]) for f in filas} == {(a, None, a + 60, a, 60), (b - 60, b - 120, None, a, 60)}
    assert sum(p.medida.base.values()) == 60 * 9 * 3 * 4320 * 1000

    t = A + 600 * MIN
    # cuatro minutos seguidos: uno a medias, dos sin fila, uno entero sin libro
    await base.execute("UPDATE libro_cobertura SET segundos = 10 WHERE ts = $1 AND venue = 'okx_spot' AND symbol = 'BTC'", t)
    await base.execute("DELETE FROM libro_cobertura WHERE ts IN ($1, $2) AND venue = 'okx_spot' AND symbol = 'BTC'", t + MIN, t + 2 * MIN)
    await base.execute("UPDATE libro_cobertura SET segundos = 0 WHERE ts = $1 AND venue = 'okx_spot' AND symbol = 'BTC'", t + 3 * MIN)
    # el perpetuo de Binance: 56 s de 60 y un 40 % del volumen de su vela
    await base.execute("UPDATE orderflow_cobertura SET segundos = 56 WHERE ts = $1 AND venue = 'binance_usdm' AND symbol = 'ETH'", t)
    await base.execute("INSERT INTO orderflow_minuto VALUES ($1, 'binance_usdm', 'ETH', 300, 100, 3, 1, 1, 1, 0, 0, 0, 0, NULL)", t)
    await _hueco(base, "orderflow", "binance_usdm", "ETH", t, t + MIN, "disconnect", "orderflow: minuto con 56 s de 60 cubiertos ...")
    # una fila de cinta de tres minutos: su cuenta es la del primero, y la cola las 3 + 3 operaciones de los otros dos
    await _hueco(base, "orderflow", "bybit_spot", "SOL", t, t + 3 * MIN, "queue_full", "orderflow: 2 operaciones sin cinta o grande (x)")
    await _hueco(base, "libro", "okx_spot", "SOL", A - 5 * MIN, A, "disconnect", "acaba al empezar la ventana: no entra")
    p, textos, _ = await _pregunta(base, tmp_path)
    assert [(h.desde, h.s, h.series) for h in p72.huecos_largos(p.medida.nuestros, 60)] == [(int(t.timestamp()), 230, ("okx_spot BTC",))]
    assert p.condiciones[0].veredicto == "no" and p.medida.segundos[("orderflow", 0, "nuestro")] == 4
    assert p.medida.volumen[("orderflow", 0, "nuestro")] == 36_000  # 60 % de 60 s x 1000 USD, no 4 s
    huecos = [json.loads(x) for x in textos["data_gap"].splitlines()][:-1]
    assert sorted((h["prueba"], h["cola"]) for h in huecos) == [("disconnect", None), ("queue_full", 6)]


class _Pool:
    """Lo que app/derivados.py le pide al pool, con la conexion de la prueba."""

    def __init__(self, c):
        self.c = c

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.c

    async def __aexit__(self, *_):
        return False


def _derivados(textos) -> list[dict]:
    return [json.loads(x) for x in textos["derivados"].splitlines()][:-1]


async def test_lg2t_1_los_derivados_con_las_escrituras_de_verdad(base, tmp_path):
    """Sanos, con un contrato que nace y otro que vence dentro. Luego, un venue que no contesta, contado por el colector; un rato
    sin filas que nadie declaro; y una parada, declarada al arrancar."""
    p, textos, _ = await _pregunta(base, tmp_path)
    filas = _derivados(textos)
    assert p.condiciones[0].veredicto == "si" and p.derivados == {} and json.loads(textos["derivados"].splitlines()[-1])["desde"] == a - 40
    assert set(filas[0]) == set(Banco(tmp_path / "otro")._derivados()[0])
    assert {(f["symbol"], f["desde"], f["hasta"], f["n"]) for f in filas if f["venue"] != "binance_usdm" and len(f["symbol"]) > 3} == {
        ("BTCUSDM31", None, a + 36_000, 1), ("BTCUSDM31", b - 60, None, 1),
        ("ETHUSDT-04MAR31", a - 29, a + 31, 1), ("ETHUSDT-04MAR31", VENCE.timestamp() - 29, None, 1),
        ("SOLUSDT-28FEB31", (A - 5 * 1440 * MIN).timestamp(), None, 0)}

    async def quita(donde, *args):
        await base.execute(f"DELETE FROM derivados_vivo WHERE {donde}", *args)

    pool, t = _Pool(base), A + 900 * MIN + 20 * S1
    await quita("venue = 'bybit_linear' AND symbol = 'BTC' AND ts > $1 AND ts < $2", t, t + 5 * MIN)
    col = derivados.Colector(None, t.timestamp() - 100)
    serie = col.series[("bybit_linear", "BTC")]
    for s in col.series.values():
        s.muestra = derivados.Muestra(s.venue, s.symbol, int(t.timestamp() * 1000), t.timestamp() + 0.5, *[Decimal(1)] * 4, 1)
    for i in range(4):
        col._anota(serie, t.timestamp() + 5 * (i + 1), "ReadTimeout: ")
    col.corte(t.timestamp() + 20.6)
    col.huecos = {k: x for k, x in col.huecos.items() if k[:2] == ("bybit_linear", "BTC")}
    await derivados.escribe(pool, None, col)
    for i in range(4, 60):  # LG2-U: el hueco es del venue solo mientras se le siga preguntando
        col._anota(serie, t.timestamp() + 5 * (i + 1), "ReadTimeout: ")
    col._recibe(serie, dataclasses.replace(serie.muestra, recibido=t.timestamp() + 301))
    await derivados.escribe(pool, None, col)
    p, textos, _ = await _pregunta(base, tmp_path)
    assert p.condiciones[0].veredicto == "si"
    assert p.derivados == {"venue": [p72.Largo("derivados", int(t.timestamp()), 301, ("bybit_linear BTC",), "no contesta o contesta un error")]}

    await quita("length(symbol) = 3 AND ts > $1 AND ts < $2", t + 60 * MIN, t + 65 * MIN)
    p, _, _ = await _pregunta(base, tmp_path)
    assert (p.condiciones[0].veredicto, p.condiciones[0].cifra) == ("no", "300 s")
    assert p.derivados["nuestro"][0].por == "nadie escribió y ningún hueco lo dice" and len(p.derivados["nuestro"][0].series) == 6

    await quita("ts > $1", B - 30 * MIN)
    vivas = [s[:2] for s in SERIES[:7]]
    assert await derivados.declara_parada_anterior(pool, None, B.timestamp() - 60, vivas[:6]) == 6
    assert await derivados.declara_parada_anterior(pool, None, B.timestamp() - 60, vivas[6:], derivados.Trimestrales) == 1
    p, _, _ = await _pregunta(base, tmp_path)
    assert p.condiciones[0].cifra == "29 min" and "servicio parado o arrancando" in p.condiciones[0].peor

    await quita("symbol = 'SOL' AND venue = 'binance_usdm'")
    p, _, _ = await _pregunta(base, tmp_path)
    assert p.condiciones[0].peor == "derivados: nada en la ventana de binance_usdm SOL"
    await quita("true")
    p, _, _ = await _pregunta(base, tmp_path)
    assert (p.condiciones[0].veredicto, p.condiciones[0].peor) == ("no", "derivados: nada en la ventana, ninguna de sus 6 series")


async def test_los_completos_podados_no_faltan(base, tmp_path):
    """El DELETE de verdad de app/libro.py: borra los completos de mas de 3 dias, diez minutos dentro de la ventana."""
    await base.execute("DELETE FROM libro_cobertura WHERE segundos = 60 AND ts < $1", A + 10 * MIN)
    p, _, _ = await _pregunta(base, tmp_path)
    assert [c.veredicto for c in p.condiciones[:3]] == ["si"] * 3 and not any(p.medida.segundos.values())
    await base.execute("DELETE FROM libro_cobertura WHERE ts = $1", A + 60 * MIN)
    p, _, _ = await _pregunta(base, tmp_path)
    assert {k: x for k, x in p.medida.segundos.items() if x} == {("libro", 0, "nuestro"): 27 * 60}
    await base.execute("DELETE FROM data_gap WHERE start_ts < $1", A)
    p, _, _ = await _pregunta(base, tmp_path)
    assert [c.veredicto for c in p.condiciones[:3]] == [p72.NC] * 3


async def test_f1_lo_que_no_tiene_ni_una_fila_no_se_podo(base, tmp_path):
    """Un venue, el feed entero y una moneda sin cinta, con las consultas de verdad."""
    await base.execute("DELETE FROM libro_cobertura WHERE venue = 'okx_spot' AND ts >= $1", A)
    await base.execute("UPDATE orderflow_cobertura SET operaciones = 0 WHERE venue = 'deribit_perp' AND symbol = 'SOL'")
    p, textos, _ = await _pregunta(base, tmp_path)
    assert [c.veredicto for c in p.condiciones[:3]] == ["no"] * 3
    libro, cinta = "libro_cobertura: nada en la ventana de okx_spot", "operaciones: nada en la ventana de deribit_perp SOL"
    assert [c.peor for c in p.condiciones[:3]] == [libro, libro, f"{libro}; {cinta}"]
    ops = [json.loads(x) for x in textos["operaciones"].splitlines()][:-1]
    assert {(f["venue"], f["symbol"]) for f in ops if f["t"] is None} == set(TODAS) and len(ops) == 4320 + 27
    assert sum(f["n"] for f in ops if f["t"] is None) == sum(f["n"] for f in ops if f["t"]) == 26 * 3 * 4320
    await base.execute("DELETE FROM libro_cobertura")
    p, _, _ = await _pregunta(base, tmp_path)
    assert p.condiciones[0].veredicto == "no" and p.condiciones[0].datos["segundos"] == 72 * 3600


async def test_lo_repuesto_con_las_escrituras_de_verdad(base, tmp_path):
    """El hueco que declara app/orderflow.py y lo que le hace la reposicion: primero uno de sus minutos (la fila sigue abierta),
    luego los demas (se cierra), y un minuto suelto que nadie habia declarado."""
    t, venue = A + 600 * MIN, "okx_swap"
    async with base.transaction():
        await base.execute("UPDATE orderflow_cobertura SET segundos = 0 WHERE venue = $1 AND symbol = 'BTC' AND ts >= $2 AND ts < $3",
                           venue, t, t + 5 * MIN)
        for i in range(5):
            m = int((t + i * MIN).timestamp())
            await orderflow.declara_hueco(base, venue, "BTC", m, m + 60, "collector_outage", f"orderflow: minuto con {i} s de 60 cubiertos por x")
    antes, _, _ = await _pregunta(base, tmp_path)
    assert antes.condiciones[0].datos["segundos"] == 300 and antes.repuestos == 0 and antes.medida.volumen[("orderflow", 0, "nuestro")] == 300_000
    gid = await base.fetchval("SELECT id FROM data_gap WHERE exchange = $1 AND start_ts = $2", venue, t)

    async def repone(minutos, completo):
        for i in minutos:
            await orderflow.repone_minuto(base, "BTC", t + i * MIN, venue, {}, 3, [])
        await data_gap.repone(base, gid, json.dumps({"minutos": 5, "repuestos": len(minutos)}), completo, "scripts.orderflow_repone", "x")

    await repone([1], False)
    p, textos, _ = await _pregunta(base, tmp_path)
    assert [p.condiciones[0].datos["segundos"], p.repuestos, p.medida.volumen[("orderflow", 0, "nuestro")]] == [300, 1, 240_000]
    hueco = next(h for h in map(json.loads, textos["data_gap"].splitlines()) if h.get("venue") == venue)
    assert set(hueco) == set(_como_el_banco(tmp_path)) and hueco["repone"] is True and hueco["recuperado"] is False
    await repone([0, 2, 3, 4], True)
    await data_gap.repone_suelto(base, venue, "perp", "ETH", t, "orderflow: minuto parcial de okx_swap repuesto", "scripts.orderflow_repone",
                                 json.dumps({"minutos": 1, "repuestos": 1}))
    p, _, _ = await _pregunta(base, tmp_path)
    assert [p.condiciones[0].datos["segundos"], p.repuestos, p.medida.volumen[("orderflow", 0, "nuestro")]] == [300, 6, 0]
    assert [c.veredicto for c in p.condiciones[:3]] == ["no", "si", "si"]


async def _en_directo(c, minutos: int) -> tuple[dict[int, int], int]:
    """Lo que la puerta dice que falto EN DIRECTO en V BTC desde T0: los segundos de cada minuto, y el hueco mas largo."""
    ini, fin = int(T0.timestamp()), int((T0 + minutos * MIN).timestamp())

    async def lee(q):
        return [dict(f) for f in await c.fetch((q if isinstance(q, str) else q[0]).replace("$$", "'"))]
    huecos: dict = {}
    for f in await lee(p72.q_huecos(ini, fin)):
        huecos.setdefault((f["feed"], f["venue"], f["symbol"]), []).append(
            p72.Hueco(f["desde"], f["hasta"], f["prueba"], f["motivo"], f["recuperado"], f["repone"]))
    filas = [f for f in await lee(p72.q_cobertura("orderflow", ini, fin)) if (f["venue"], f["symbol"]) == (V, "BTC")]
    cortes = [x for x in p72.cortes_de("orderflow", filas, ini, fin, huecos, fin + 3600) if (x.venue, x.activo) == (V, "BTC")]
    cortes += p72.repuestos("orderflow", cortes, huecos, ini, fin)
    return {(x.t - ini) // 60: x.s for x in sorted(cortes)}, max(x.s for x in p72.huecos_largos([(x, "x") for x in cortes], 0))


@pytest.mark.parametrize(("minutos", "oidos", "corridas", "quedan"), [
    pytest.param(4, 50, [(0, 4)], [(0, 1)], id="el primero, 50 s, no se deja reponer: 190 s seguidos"),
    pytest.param(10, 43, [(0, 10)], [], id="entero: 557 s"),
    pytest.param(10, 43, [(i, i + 1) for i in range(1, 10, 2)], [(i, i + 1) for i in range(0, 10, 2)], id="salteado, abierto el primero"),
    pytest.param(10, 43, [(i, i + 1) for i in range(0, 10, 2)], [(i, i + 1) for i in range(1, 10, 2)], id="salteado, repuesto el primero"),
    pytest.param(10, 43, [(1, 10)], [(0, 1)], id="falta solo el primero"),
    pytest.param(10, 43, [(3, 6), (0, 3), (6, 10)], [], id="por trozos y en desorden hasta el final"),
])
async def test_hue1_lo_que_falto_en_directo_no_depende_de_como_se_repuso(de_cinta, tmp_path, minutos, oidos, corridas, quedan):  # noqa: F811
    """«minuto con N s de 60» habla del primer minuto de la fila ENTERA. Partida, cada trozo lleva el motivo y ninguno puede tomar esos
    segundos por suyos: la puerta decia menos de lo que falto, y un hueco de 190 s no pasaba de los 180. Con la herramienta de verdad."""
    red = un_dia(V, *(fila(V, i + 100, ms(T0 + i * MIN, 7), 100000, 12) for i in range(minutos + 1)))
    await entero(de_cinta, V, T0 - MIN)
    # con mas de lo que trae la fuente, la herramienta rechaza ese minuto; con nada, lo repone
    await oye(de_cinta, V, T0, [("solo-vivo", ms(T0, 5), 99000, 3, True)] if quedan == [(0, 1)] and minutos == 4 else [], segundos=oidos)
    await data_gap.declara_hueco(de_cinta, "orderflow", V, "spot", "BTC", "disconnect", T0, T0 + minutos * MIN,
                                 f"orderflow: minuto con {oidos} s de 60 cubiertos por la conexion de {V}", "orderflow_sin_cobertura")
    falto = {0: 60 - oidos, **dict.fromkeys(range(1, minutos), 60)}
    vivo = (falto, sum(falto.values()))
    assert await _en_directo(de_cinta, minutos) == vivo
    pasos = []
    for i, (x, y) in enumerate(corridas):
        pasos.append((tmp_path / str(i), await todo(de_cinta)))
        pasos[-1][0].mkdir()
        await corre(de_cinta, red, V, T0 + x * MIN, T0 + y * MIN, pasos[-1][0])
        assert await _en_directo(de_cinta, minutos) == vivo, (x, y)
    abiertas = await de_cinta.fetch("SELECT start_ts, end_ts FROM data_gap WHERE status = 'unrecoverable' ORDER BY 1")
    assert [((f[0] - T0) // MIN, (f[1] - T0) // MIN) for f in abiertas] == quedan
    for carpeta, estado in reversed(pasos):
        await deshace(de_cinta, copias(carpeta)[0])
        assert await todo(de_cinta) == estado and await _en_directo(de_cinta, minutos) == vivo


async def test_hue1_un_trozo_sin_su_fila_entera_cuenta_el_minuto_entero(de_cinta):  # noqa: F811
    """Si no se encuentra la fila que se partio, no se sabe de que minuto habla el motivo: se cuenta de mas, nunca de menos."""
    await data_gap.declara_hueco(de_cinta, "orderflow", V, "spot", "BTC", "disconnect", T0, T0 + 2 * MIN, "orderflow: minuto con 43 s de 60 x",
                                 "orderflow_sin_cobertura")
    await de_cinta.execute("UPDATE data_gap SET status = 'recovered', recovered_at = now(), recovery_metadata = '{\"partido\": {\"id\": 0}, \"repone\": {}}'")
    await de_cinta.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) SELECT $1::timestamptz + i * "
                        "interval '1 minute', $2, 'BTC', 60, 1, true FROM generate_series(0, 1) i", T0, V)
    assert await _en_directo(de_cinta, 2) == ({0: 60, 1: 60}, 120)


def _como_el_banco(tmp_path) -> dict:
    banco = Banco(tmp_path / "otro")
    banco.hueco("orderflow", "x", "BTC", 0, 60, "disconnect", "x")
    return banco.huecos[0]


async def test_la_noche_y_el_proveedor(base, tmp_path):
    await base.execute("INSERT INTO orderflow_tamano_hecha(dia, symbol, filas, perdida) SELECT d::date, s, CASE WHEN s = 'SOL' THEN NULL ELSE 5 END, "
                       "s = 'SOL' FROM generate_series(timestamptz '2031-03-01', '2031-03-04', '1 day') d, unnest($1::text[]) s", list(p72.ACTIVOS))
    await base.execute("INSERT INTO orderflow_minuto_hecha(ts, symbol, filas) SELECT h, s, 5 FROM generate_series($1::timestamptz, $2, "
                       "interval '1 hour') h, unnest($3::text[]) s", A, B - 2 * timedelta(hours=1), list(p72.ACTIVOS))
    await base.execute("INSERT INTO daily_session_agg(session_date, symbol, cvd_spot_usd, cvd_fut_usd) SELECT d::date, s, "
                       "CASE WHEN s LIKE 'BTC%' THEN NULL ELSE 1 END, 0 FROM generate_series(timestamptz '2031-03-02', '2031-03-05', '1 day') d, "
                       "unnest($1::text[]) s", list(p72.VELA))
    await base.execute("INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, expected_cadence, "
                       "evidence_type, detection_reason, detection_source) VALUES ('long_short_ratio', 'cadence', 'binance', 'perp', 'x', '5min', "
                       "$1, $2, interval '5 minutes', 'missing_interval', 'x', 'p')", A - 10 * MIN, A + 20 * MIN)
    p, _, _ = await _pregunta(base, tmp_path)
    c = p.condiciones[5]
    assert c.veredicto == "no" and p.proveedor == 4  # de los 30 min, los 20 de dentro
    faltan = c.datos["faltan"]
    assert len(faltan) == 5 and sum("perdido (tamaños)" in x for x in faltan) == 3 and sum("sin flujo medido" in x for x in faltan) == 2


async def test_un_tramo_de_liquidaciones_que_no_vino_se_cuenta_aparte(base):
    """ING-1: el hueco del historico de liquidaciones, que declara la ingesta, sale con los demas del proveedor."""
    await base.execute("INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, evidence_type, "
                       "detection_reason, detection_source) VALUES ('liquidations_history', 'event_stream', 'binance', 'perpetual', "
                       "'BTCUSDT_PERP.A', '5min', $1, $2, 'source_failure', 'x', 'ingest.liquidations_history')", A, A + 20 * MIN)
    filas = await base.fetch(p72.q_ajenos(int(A.timestamp()), int(B.timestamp())))
    assert [(f["feed"], f["n"], f["mayor"]) for f in filas if f["feed"].startswith("liq")] == [("liquidations_history", 1, 1200)]


async def test_el_limite_de_cada_consulta_corta(base, tmp_path, monkeypatch):
    """Las once, con el limite que ellas mismas ponen y cien veces mas lentas que el: ninguna llega a contestar."""
    monkeypatch.setattr(p72, "CONSULTA_MS", 100)
    consultas = _consultas(tmp_path)
    assert len(consultas) == 11
    await base.execute("SET LOCAL statement_timeout=0")
    for que, q in consultas.items():
        limite, _, consulta = q.split("; ")
        with pytest.raises(asyncpg.QueryCanceledError):
            async with base.transaction():
                await base.execute(limite)
                await base.fetch(f"SELECT pg_sleep(10)::text UNION ALL SELECT NULL FROM ({consulta}) x")
                pytest.fail(f"{que}: sin limite")


async def test_todas_van_por_un_indice_de_tiempo(base, tmp_path):
    _, _, consultas = await _pregunta(base, tmp_path)
    assert len(consultas) == 11
    # sin filas, el plan de data_gap dependia del tamano que le dejo a cada indice la prueba de antes; esto lo deshace la transaccion
    await base.execute("TRUNCATE data_gap")
    await base.execute("SET LOCAL enable_seqscan = off")
    for que, q in consultas.items():
        plan = "\n".join(f[0] for f in await base.fetch("EXPLAIN " + q.rsplit("; ", 1)[1]))
        assert "Seq Scan" not in plan, (que, plan)
        tope = {"data_gap": "end_ts", "data_gap_otros": "start_ts", "orderflow_tamano_hecha": "dia",
                "daily_session_agg": "session_date"}.get(que, "ts")
        assert re.search(rf"Index Cond: .*\b{tope}\b [<>]", plan), (que, plan)
    assert len(TODAS) == 27
