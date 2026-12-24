"""HUE-1, decision 1 (HAL1-N1): un hueco repuesto a medias queda en los minutos que faltan, y nada mas.

Postgres de verdad (la base de test_orderflow_repone_pg) y la fuente doblada de alli. Las cuentas se miran por el resultado: que
minutos dice abiertos data_gap, y que --deshace devuelve los mismos bytes, ids incluidos."""

from __future__ import annotations

import asyncio
import json
import random
from datetime import datetime, timedelta

import asyncpg
import pytest
from test_lr2_copia import FIN, base, copias, corre, deshace, todo  # noqa: F401
from test_orderflow_repone_pg import (  # noqa: F401
    MIN,
    M,
    R,
    V,
    bd,
    dsn,
    entero,
    fila,
    foto,
    hueco,
    limpia,
    ms,
    un_dia,
)

from app import orderflow_lectura as OL
from app.orderflow_cobertura import AJENOS

N = 10
FINAL = M + N * MIN


def red_de(minutos):
    """Un fichero del dia con una operacion en cada minuto de los dados y en el de antes, que es el contraste."""
    return un_dia(V, *(fila(V, i + 100, ms(m, 7), 100000, 12) for i, m in enumerate(minutos)))


async def cubre(c, minutos) -> None:
    """60 s en esos minutos, los cubriera quien fuera."""
    await c.executemany(
        "INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',60,2,true) "
        "ON CONFLICT (ts, venue, symbol) DO UPDATE SET segundos=60, operaciones=2, definitivo=true", [(m, V) for m in minutos])


async def filas(c) -> list:
    return await c.fetch("SELECT * FROM data_gap ORDER BY start_ts, end_ts, id")


def tramos(fs, estado: str) -> list[tuple[int, int]]:
    return [(round((f["start_ts"] - M) / MIN), round((f["end_ts"] - M) / MIN)) for f in fs if f["status"] == estado]


async def comprueba(c, originales: dict[int, tuple[datetime, datetime]]) -> None:
    """Lo que tiene que valer siempre: los minutos abiertos son los de las filas originales sin 60 s, y ninguno mas."""
    cubiertos = {f["ts"] for f in await c.fetch("SELECT ts FROM orderflow_cobertura WHERE venue=$1 AND segundos >= 60", V)}
    faltan = {m for a, b in originales.values() for m in R.minutos_de({"start_ts": a, "end_ts": b})} - cubiertos
    fs = [f for f in await filas(c) if f["detection_source"] != R.FUENTE]
    assert {m for f in fs if f["status"] == "unrecoverable" for m in R.minutos_de(f)} == faltan
    assert not {m for f in fs if f["status"] == "recovered" for m in R.minutos_de(f)} & faltan


@pytest.mark.parametrize(("vuelven", "abiertos", "repuestos"), [
    pytest.param(range(1, N), [(0, 1)], [(1, N)], id="todos menos el primero"),
    pytest.param(range(N - 1), [(N - 1, N)], [(0, N - 1)], id="todos menos el ultimo"),
    pytest.param([4, 5], [(0, 4), (6, N)], [(4, 6)], id="los de en medio"),
    pytest.param([0], [(1, N)], [(0, 1)], id="solo el primero"),
    pytest.param([0, 2, 4, 6, 8], [(1, 2), (3, 4), (5, 6), (7, 8), (9, N)], [(0, 1), (2, 3), (4, 5), (6, 7), (8, 9)], id="salteados"),
    pytest.param(range(N), [], [(0, N)], id="todos"),
    pytest.param([], [(0, N)], [], id="ninguno"),
])
async def test_queda_lo_que_falta(base, tmp_path, vuelven, abiertos, repuestos):  # noqa: F811
    """Lo que falta se queda como estaba; lo repuesto, `recovered` con su origen; y --deshace, los mismos bytes."""
    await entero(base, V, M - MIN)
    gid = await hueco(base, V, M, FINAL, tipo="collector_outage")
    await base.execute("UPDATE data_gap SET resolution_reason='decision OF-1', recovery_metadata=recovery_metadata||'{\"method\":\"m\"}'")
    antes, (f0,) = await todo(base), await filas(base)
    minutos = [M + i * MIN for i in vuelven]
    red = red_de([M + i * MIN for i in range(N)])
    elige = R.elige
    try:                                                     # la fuente solo llega a esos minutos
        R.elige = lambda *a: {k: x for k, ms_ in elige(*a).items() if (x := [m for m in ms_ if m in minutos])}
        await corre(base, red, V, M, FINAL, tmp_path)
    finally:
        R.elige = elige
    fs = await filas(base)
    assert (tramos(fs, "unrecoverable"), tramos(fs, "recovered")) == (abiertos, repuestos)
    identidad = ("feed", "feed_class", "exchange", "market", "symbol", "granularity", "evidence_type", "detection_reason", "detected_at", "resolved_at")
    for f in fs:
        assert [f[k] for k in identidad] == [f0[k] for k in identidad]
        meta = json.loads(f["recovery_metadata"])
        assert meta["method"] == "m"
        if f["status"] == "unrecoverable":
            assert (f["resolution_reason"], f["recovered_at"], f["recovered_by"], "repone" in meta) == ("decision OF-1", None, None, False)
            assert f["detection_source"] == "app.orderflow"
        else:
            n = round((f["end_ts"] - f["start_ts"]) / MIN)
            assert (f["recovered_by"], f["resolution_reason"]) == (R.FUENTE, R.RAZON) and f["recovered_at"] is not None
            assert meta["repone"] == {"fuente": R.DOC[V], "minutos": n, "repuestos": n, "operaciones": n,
                                      "ultimo": (f["end_ts"] - MIN).isoformat()}
    assert next(f for f in fs if f["status"] == ("unrecoverable" if abiertos else "recovered"))["id"] == gid
    for c in copias(tmp_path):
        await deshace(base, c)
    assert await todo(base) == antes


async def test_411_de_414_deja_uno_de_tres(base, tmp_path):  # noqa: F811
    """El de Coinbase: repuesto antes de este arreglo, entero y abierto. --parte en seco no toca nada; con --escribe lo parte y se deshace."""
    a, b = M, M + 414 * MIN
    gid = await hueco(base, V, a, b, {"minutos": 414, "repuestos": 411, "fuente": "la de antes"}, "collector_outage")
    entero_ = await hueco(base, V, b + 60 * MIN, b + 70 * MIN)                                      # sin nada repuesto: ni se mira
    await cubre(base, [a + i * MIN for i in range(414) if not 200 <= i < 203])
    antes, lineas = await todo(base), []
    esperada = {"filas": 1, "minutos": 414, "cubiertos": 411, "partidas": 0, "cerradas": 0}
    assert await R.parte(base, [V], escribe=False, log=lineas.append) == esperada
    assert await todo(base) == antes and f"el hueco {gid}" in lineas[0] and lineas[0].endswith("411 de sus 414 minutos con 60 s; se partiria")
    with pytest.raises(R.SinCopia):
        await R.parte(base, [V], escribe=True, log=lineas.append)
    assert await todo(base) == antes
    assert await R.parte(base, [V], escribe=True, copias=tmp_path, log=lineas.append) == {**esperada, "partidas": 1}
    fs = await filas(base)
    assert tramos(fs, "unrecoverable") == [(200, 203), (474, 484)] and tramos(fs, "recovered") == [(0, 200), (203, 414)]
    assert {f["id"] for f in fs if f["status"] == "unrecoverable"} == {gid, entero_}
    partido = await todo(base)
    assert (await R.parte(base, [V], escribe=True, copias=tmp_path, log=lineas.append))["filas"] == 0          # repetida: nada
    assert await todo(base) == partido
    (c,) = copias(tmp_path)
    assert await R.deshace(base, c, escribe=False, log=lineas.append) == (1, 0) and await todo(base) == partido
    assert await R.deshace(base, c, escribe=True, log=lineas.append) == (1, 0) and await todo(base) == antes


async def test_parte_no_se_deshace_si_un_minuto_cambio(base, tmp_path):  # noqa: F811
    await hueco(base, V, M, FINAL)
    await cubre(base, [M])
    await R.parte(base, [V], escribe=True, copias=tmp_path, log=lambda x: None)
    await cubre(base, [M + 5 * MIN])
    antes = await todo(base)
    with pytest.raises(R.NoDeshace, match="han cambiado desde que se partio"):
        await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda x: None)
    assert await todo(base) == antes


async def test_dos_detectores_con_filas_que_se_solapan(base, tmp_path):  # noqa: F811
    """Una parada, una desconexion que la cruza y otra desconexion que ya dice exactamente lo unico que va a faltar (la clave unica no deja
    dos iguales): cada minuto que falta esta abierto y los repuestos no; al llegar el que falta, todas cerradas."""
    ids = {await hueco(base, V, M, M + 6 * MIN, tipo="collector_outage"): (M, M + 6 * MIN),
           await hueco(base, V, M + 2 * MIN, FINAL): (M + 2 * MIN, FINAL),
           await hueco(base, V, M + 4 * MIN, M + 5 * MIN): (M + 4 * MIN, M + 5 * MIN)}
    antes = await todo(base)
    await cubre(base, [M + i * MIN for i in range(N) if i != 4])
    con_dato = await todo(base)
    assert (await R.parte(base, [V], escribe=True, copias=tmp_path, log=lambda x: None))["partidas"] == 2
    await comprueba(base, ids)
    assert tramos(await filas(base), "unrecoverable") == [(4, 5), (4, 5)]          # la parada y la desconexion que ya lo decia
    await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda x: None)
    assert await todo(base) == con_dato and con_dato["data_gap"] == antes["data_gap"]
    await R.parte(base, [V], escribe=True, copias=tmp_path, log=lambda x: None)
    await cubre(base, [M + 4 * MIN])
    await corre(base, red_de([]), V, M, FINAL, tmp_path)                           # nada que bajar: solo cierra (_cierra)
    fs = await filas(base)
    assert {f["status"] for f in fs} == {"recovered"} and {f["id"] for f in fs} == set(ids)
    assert {f["id"]: (f["start_ts"], f["end_ts"]) for f in fs} == ids and not [f for f in fs if "partido" in f["recovery_metadata"]]


async def test_por_trozos_acaba_igual_que_de_una(base, tmp_path):  # noqa: F811
    """Diferencial: en tres corridas por horas distintas o en una, lo mismo salvo cuantas veces se intento. Y cada una se deshace a su estado."""
    async def monta():
        await limpia(base)
        await entero(base, V, M - MIN)
        await hueco(base, V, M, FINAL)
        return red_de([M + i * MIN for i in range(N)])
    await corre(base, await monta(), V, M, FINAL, None)
    una = await foto(base)
    red, estados = await monta(), []
    for i, (a, b) in enumerate(((3, 6), (8, N), (0, N))):
        estados.append(await todo(base))
        (tmp_path / str(i)).mkdir()
        await corre(base, red, V, M + a * MIN, M + b * MIN, tmp_path / str(i))
    assert await foto(base) == una
    for i in (2, 1, 0):
        await deshace(base, copias(tmp_path / str(i))[0])
        assert await todo(base) == estados[i]


async def test_deshacer_en_desorden(base, tmp_path):  # noqa: F811
    """Se deshace la primera corrida con la segunda puesta: lo de la segunda sigue repuesto y lo demas abierto; despues, la segunda."""
    await entero(base, V, M - MIN)
    gid = await hueco(base, V, M, FINAL)
    antes, red = await todo(base), red_de([M + i * MIN for i in range(N)])
    for d, a, b in (("a", 1, 4), ("b", 6, 8)):
        (tmp_path / d).mkdir()
        await corre(base, red, V, M + a * MIN, M + b * MIN, tmp_path / d)
    await deshace(base, copias(tmp_path / "a")[0])
    fs = await filas(base)
    assert (tramos(fs, "unrecoverable"), tramos(fs, "recovered")) == ([(0, 6), (8, N)], [(6, 8)])
    await comprueba(base, {gid: (M, FINAL)})
    await deshace(base, copias(tmp_path / "b")[0])
    fs = await filas(base)
    assert tramos(fs, "unrecoverable") == [(0, N)] and len(fs) == 1 and fs[0]["id"] == gid
    assert "partido" not in fs[0]["recovery_metadata"] and (await todo(base))["orderflow_cobertura"] == antes["orderflow_cobertura"]


async def test_dos_a_la_vez(base, dsn, tmp_path):  # noqa: F811
    """Dos conexiones parten y reponen lo mismo a la vez: el resultado es el de una sola."""
    async def monta():
        await limpia(base)
        await entero(base, V, M - MIN)
        await hueco(base, V, M, FINAL)
        await hueco(base, V, M + 2 * MIN, M + 5 * MIN, tipo="collector_outage")
        return red_de([M + i * MIN for i in range(N)])

    def sin_ids(f: dict) -> list:
        return [(h[0], h[1], h[2], h[3], h[4], json.loads(h[6]).get("repone")) for h in f["huecos"]]
    await corre(base, await monta(), V, M, M + 7 * MIN, None)
    una = await foto(base)
    red, otra = await monta(), await asyncpg.connect(dsn)
    try:
        await asyncio.gather(corre(base, red, V, M, M + 7 * MIN, None), corre(otra, red, V, M, M + 7 * MIN, None),
                             R.parte(otra2 := await asyncpg.connect(dsn), [V], escribe=True, copias=tmp_path, log=lambda x: None))
    finally:
        await otra.close()
        await otra2.close()
    dos = await foto(base)
    assert sin_ids(dos) == sin_ids(una) and dos["cobertura"] == una["cobertura"] and dos["celdas"] == una["celdas"]
    assert tramos(await filas(base), "unrecoverable") == [(7, N)]


async def test_el_vivo_alarga_el_ultimo_trozo(base, tmp_path):  # noqa: F811
    """Partido el hueco, el servicio alarga la fila del ultimo tramo que falta; la corrida siguiente lo cuenta, y se deshace sin perderlo."""
    await entero(base, V, M - MIN)
    gid = await hueco(base, V, M, FINAL)
    red = red_de([M + i * MIN for i in range(N + 1)])
    await corre(base, red, V, M + 2 * MIN, M + 5 * MIN, tmp_path)
    await R.DG.declara_hueco(base, "orderflow", V, "spot", "BTC", "disconnect", FINAL, FINAL + MIN, "corte", "orderflow_sin_cobertura")
    assert tramos(await filas(base), "unrecoverable") == [(0, 2), (5, N + 1)]
    await deshace(base, copias(tmp_path)[0])
    fs = await filas(base)
    assert tramos(fs, "unrecoverable") == [(0, N + 1)] and len(fs) == 1 and fs[0]["id"] == gid


async def test_lo_repuesto_no_se_traga_un_hueco_nuevo(base):  # noqa: F811
    """El servicio declara despues, sobre los mismos minutos de un trozo repuesto, que perdio algo: la fila nueva entra y tapa."""
    await hueco(base, V, M, FINAL)
    await cubre(base, [M + i * MIN for i in range(3, 6)])
    await R.parte(base, [V], escribe=False, log=lambda x: None)
    async with base.transaction():
        (g,) = await R._filas(base, V, "BTC", M, FINAL)
        await R._anota(base, g, *await R._cuenta(base, g))
    await R.DG.declara_hueco(base, "orderflow", V, "spot", "BTC", "disconnect", M + 3 * MIN, M + 6 * MIN, "corte", "orderflow_sin_cobertura")
    minutos = {m for f in await filas(base) if f["status"] == "unrecoverable" for m in R.minutos_de(f)}
    assert minutos == {M + i * MIN for i in range(N)}


async def test_al_azar_siempre_dice_lo_que_falta(base, tmp_path):  # noqa: F811
    """Huecos que se solapan, corridas de tramos al azar y deshechas al azar (la ultima primero): en cada paso, los minutos abiertos son
    exactamente los que faltan, y deshacerlo todo devuelve los bytes."""
    azar = random.Random(41)
    for vuelta in range(6):
        await limpia(base)
        await entero(base, V, M - MIN)
        ids = {}
        for _ in range(azar.randrange(1, 5)):
            a = azar.randrange(N - 1)
            b = azar.randrange(a + 1, N + 1)
            try:
                x = M + a * MIN + timedelta(seconds=azar.choice((0, 0, 20)))
                ids[await hueco(base, V, x, M + b * MIN, tipo=azar.choice(("disconnect", "collector_outage")))] = (x, M + b * MIN)
            except asyncpg.UniqueViolationError:
                continue
        red, pila = red_de([M + i * MIN for i in range(N)]), []
        for i in range(5):
            if pila and azar.random() < .3:
                c, como = pila.pop()
                await deshace(base, c)
                assert await todo(base) == como
            else:
                a, d = azar.randrange(N), tmp_path / f"{vuelta}-{i}"
                d.mkdir()
                como = await todo(base)
                await corre(base, red, V, M + a * MIN, M + azar.randrange(a + 1, N + 1) * MIN, d)
                pila += [(c, como) for c in copias(d)]
            await comprueba(base, ids)
        while pila:
            c, como = pila.pop()
            await deshace(base, c)
            assert await todo(base) == como


async def test_lo_ajeno_de_cada_trozo_es_lo_de_sus_minutos(base):  # noqa: F811
    """HUE1-S. OKX trae otra cuenta (cuenta_ajena): partida, cada trozo lleva la de sus minutos y ninguna mas, y quien la lee
    (app/orderflow_cobertura.py) encuentra lo mismo que con la fila entera."""
    v, hay = "okx_spot", [0, 1, 2, 5, 6, 9]

    async def monta():
        await base.execute("TRUNCATE data_gap, orderflow_cobertura RESTART IDENTITY")
        await R.DG.declara_hueco(base, "orderflow", v, "spot", "BTC", "disconnect", M, FINAL, "orderflow: x", "orderflow_sin_cobertura")
        await base.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) SELECT $1::timestamptz + i * "
                           "interval '1 minute', $2, 'BTC', CASE WHEN i = ANY($3::int[]) THEN 60 ELSE 0 END, 100 + i, true "
                           "FROM generate_series(0, 9) i", M, v, hay)
        ajena = R._cuenta_ajena({M + i * MIN: ([20, 3, "150.5"] if i in (0, 5) else []) for i in hay})
        g = {**await base.fetchrow("SELECT id, exchange AS venue, symbol, start_ts, end_ts, status, evidence_type, resolution_reason FROM data_gap"),
             "trozos": [], "recovery_metadata": {"repone": {"cuenta_ajena": ajena, "ficheros": {"BTC-USDT-trades-2026-10-10.zip": "abc"}}}}
        return g, *await R._cuenta(base, g)

    async def lee():
        return [tuple(f) for f in await base.fetch(AJENOS.format(symbol="$1", desde="$2", hasta="$3"), "BTC", M, FINAL)]
    g, k, completo = await monta()
    await R.DG.repone(base, g["id"], json.dumps(k), completo, R.FUENTE, R.RAZON)
    entera = await lee()
    g, k, completo = await monta()
    await R._anota(base, g, k, completo)
    assert await lee() == entera and len(entera) == len(hay)
    for f in await filas(base):
        suyo = json.loads(f["recovery_metadata"]).get("repone")
        assert (suyo is None) == (f["status"] != "recovered")
        assert suyo is None or set(R._ajenos(suyo)) == set(R.minutos_de(f))


async def test_lo_que_bajo_bordes_no_se_deshace_con_la_fila_partida_despues(base):  # noqa: F811
    """HUE1-S. bordes-cinta alargo la fila y una reposicion posterior la partio: hay que deshacer antes esa, y no se toca nada."""
    await R.DG.declara_hueco(base, "orderflow", V, "spot", "BTC", "disconnect", M + 5 * MIN, FINAL, "orderflow: x", "orderflow_sin_cobertura")
    g = await base.fetchrow("SELECT id, row_to_json(g)::text AS f FROM data_gap g")
    copia = {g["id"]: json.loads(g["f"])}
    await R.DG.declara_hueco(base, "orderflow", V, "spot", "BTC", "disconnect", FINAL, FINAL + MIN, "orderflow: x", "orderflow_sin_cobertura")
    assert tramos(await filas(base), "unrecoverable") == [(5, N + 1)]
    await cubre(base, [M + 5 * MIN])
    async with base.transaction():
        (suya,) = await R._filas(base, V, "BTC", M, M + 20 * MIN)
        await R._anota(base, suya, *await R._cuenta(base, suya))
    antes = await todo(base)
    with pytest.raises(R.NoDeshace, match="hay que deshacer antes esa reposicion"):
        await R._devuelve_rebaja(base, V, [("BTC", FINAL)], copia)
    assert await todo(base) == antes


@pytest.mark.parametrize(("trozos", "cortada"), [(OL.TOPE_HUECOS, False), (OL.TOPE_HUECOS + 1, True)])
async def test_un_venue_con_muchos_trozos_no_esconde_el_hueco_de_otro(base, trozos, cortada):  # noqa: F811
    """HUE1-S. /api/orderflow/cobertura: el tope es de cada venue. Antes era uno para todos y, con 201 trozos de bybit_spot, el hueco de
    okx_spot no salia y nada lo decia."""
    await base.execute("INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,"
                       "detection_source,status,resolved_at,resolution_reason) SELECT 'orderflow','event_stream',v,'spot','BTC','event',"
                       "$1::timestamptz + i * interval '2 minutes', $1::timestamptz + i * interval '2 minutes' + interval '1 minute','disconnect',"
                       "'x','app.orderflow','unrecoverable',now(),'x' FROM (SELECT $2::text AS v, generate_series(0, $3::int - 1) AS i "
                       "UNION ALL SELECT 'okx_spot', 3) t", M, V, trozos)
    r = await OL.cobertura(base, symbol="BTC", desde=f"{M:%Y-%m-%dT%H:%MZ}", hasta=f"{M + 1000 * MIN:%Y-%m-%dT%H:%MZ}", venues=None)
    de = {x["venue"]: x for x in r["venues"]}
    assert [len(de[v]["huecos_declarados"]) for v in (V, "okx_spot")] == [OL.TOPE_HUECOS, 1]
    assert de[V]["huecos_declarados"][0]["desde"] == OL.iso(M) and de[V]["huecos_declarados"][-1]["desde"] == OL.iso(M + 2 * 199 * MIN)
    assert de[V].get("huecos_truncados") is (True if cortada else None)                  # sin cortar, las claves de siempre
    assert [x["venue"] for x in r["venues"] if "huecos_truncados" in x] == ([V] if cortada else []) and r["tope_huecos"] == OL.TOPE_HUECOS


def test_el_mandato(monkeypatch, capsys):
    for args in (["--parte", "--desde", "2026-12-01"], ["--parte", "--deshace", "x"]):
        monkeypatch.setattr("sys.argv", ["x", *args])
        with pytest.raises(SystemExit):
            R.main()
    assert FIN > M and "--parte solo admite" in capsys.readouterr().err
