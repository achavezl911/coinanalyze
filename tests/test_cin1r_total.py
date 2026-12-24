"""CIN1-R, decisiones 1 a 4 · los bordes del minuto juzgado por su total, de su reposicion, del testigo de una lista y de fills-history."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal as D

import asyncpg
import pytest
from bolsas_falsas import Una, sirve
from cin1r_mundo import (  # noqa: F401 -- fixtures
    B,
    baja,
    bd,
    deshaz,
    dsn,
    entero,
    foto,
    guarda,
    mundo,
    poda,
    repon,
    suma,
    totales,
)
from test_orderflow import _Pool
from test_orderflow_repone_pg import MIN, M, R, hueco

from app import orderflow as OF
from app import orderflow_poda as OP

V = "bybit_spot"
AHORA = M + timedelta(days=40)
HORA = [M + i * MIN for i in range(60)]
TODO = M + 60 * MIN
C = M + 40 * MIN                                              # el corto de casi todas


@pytest.fixture
def bolsas(monkeypatch):
    with sirve(monkeypatch) as b:
        yield b


async def escena(bd, bolsas, oidas, *, v=V, hasta=TODO, sumada=True, sin_fila=()) -> None:  # noqa: F811
    """La hora M en la bolsa y lo que se oyo de ella (`oidas`: {minuto: sus operaciones}; los demas, enteros), sumada y podada hasta `hasta`."""
    bolsas.pon(v, "BTC", [x for t in HORA for x in entero("BTC", t)])
    for t in HORA:
        await guarda(bd, v, "BTC", t, oidas.get(t, entero("BTC", t)), None if t in sin_fila else 60)
    if sumada:
        await suma(bd, [M])
    await poda(bd, hasta)


async def como_entera(bd, v=V) -> dict:  # noqa: F811
    """Los totales de esa hora si se hubiera oido entera."""
    tablas = "orderflow_celda, orderflow_cobertura, orderflow_minuto, orderflow_celda_hora, orderflow_hora_hecha, orderflow_minuto_hecha"
    await bd.execute(f"TRUNCATE {tablas}")
    for t in HORA:
        await guarda(bd, v, "BTC", t, entero("BTC", t))
    await suma(bd, [M])
    out = await totales(bd)
    await bd.execute(f"TRUNCATE {tablas}")
    return out


async def segundos(bd) -> dict:  # noqa: F811
    return {f["ts"]: f["segundos"] for f in await bd.fetch("SELECT ts, segundos FROM orderflow_cobertura WHERE segundos < 60")}


def otra(ops: list[Una], i: int, mas: str) -> list[Una]:
    """Las mismas, con `mas` base en la i."""
    return [Una(x.ts, x.precio, x.base + D(mas), x.compra) if j == i else x for j, x in enumerate(ops)]


# ------------------------------------------------------------------------------------------------------- decision 1
@pytest.mark.parametrize("modo", ["lista", "todo"])
async def test_un_minuto_entero_sin_celdas_no_se_toca(mundo, bolsas, tmp_path, modo):  # noqa: F811
    await escena(mundo, bolsas, {})
    antes = await foto(mundo)
    if modo == "lista":
        cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=tmp_path)
    else:
        lineas: list[str] = []
        cuenta = await B.busca_todo(mundo, R.Red(1), [V], M, TODO, escribe=True, ahora=AHORA, copias=tmp_path, log=lineas.append)
        texto = "\n".join(lineas)
    assert (cuenta["cortos"], cuenta["bajados"], cuenta["fallidos"]) == (0, 0, 0) and await foto(mundo) == antes, texto
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("lado", "mas", "que"), [(1, "0.0001", "mas"), (0, "0.0001", "mas"), (1, "-0.0001", "corto"), (1, "0", "igual")])
async def test_mas_en_un_solo_lado_no_se_toca_y_se_lista_con_las_dos_cifras(mundo, bolsas, tmp_path, lado, mas, que):  # noqa: F811
    """Le falta la ultima operacion, que es una venta, salvo en `igual`; y a una compra o a una venta suya se le suma una unidad."""
    ops = entero("BTC", C) if que in ("igual", "corto") else entero("BTC", C)[:3 if lado == 0 else 4]
    await escena(mundo, bolsas, {C: otra(ops, lado, mas)})
    antes = await foto(mundo)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=tmp_path)
    if que == "corto":
        assert cuenta["bajados"] == 1 and "juzgado por su total" in texto, texto
        assert await segundos(mundo) == {C: 0}                   # ninguna operacion suelta suma lo que falta: no se sabe hasta cuando se oyo
        return
    assert cuenta["bajados"] == 0 and await foto(mundo) == antes, texto
    assert ("lo guardado es mas que la fuente en algun lado: compra " in texto) == (que == "mas"), texto
    if que == "mas":
        assert "por su total: ya no tiene celdas" in texto and cuenta["fallidos"] == 1, texto


@pytest.mark.parametrize(("mas", "que"), [("0.00000001", "igual"), ("0.00000002", "distinto"), ("-0.00000001", "igual"), ("-0.00000002", "corto")])
async def test_el_redondeo_de_okx_en_su_borde(mas, que):
    from app.orderflow import Op
    ops = [Op("BTC", int(C.timestamp() * 1000) + i, D(100000), D("0.5"), D(50000), i == 0, str(i)) for i in range(2)]
    ((_, acc),) = R.por_minuto(ops, int(C.timestamp()), int(C.timestamp()) + 60, D(1), D(10**12), "okx_spot")
    total = [D("0.5") + D(mas), D("0.5"), D(50000), D(50000), 7, 1]                                  # la cuenta de OKX no se compara
    assert B.juzga_total(acc, R.Guardado([], total), C, "okx_spot").que == que
    assert B.juzga_total(acc, R.Guardado([], [*total[:4], 1, 1]), C, V).que == ("corto" if mas < "0" else "distinto")      # en los demas, exacto


async def test_perdido_entero_sin_fila_y_uno_sin_operaciones(mundo, bolsas, tmp_path):  # noqa: F811
    vacio = M + 41 * MIN
    await escena(mundo, bolsas, {C: [], vacio: []}, sin_fila=[C, vacio])
    bolsas.ops[V, "BTC"] = [x for x in bolsas.ops[V, "BTC"] if not vacio <= x.ts < vacio + MIN]
    bolsas.hechos.clear()
    antes = await foto(mundo)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C, vacio]}, AHORA, carpeta=tmp_path)
    assert cuenta["bajados"] == 1 and await segundos(mundo) == {C: 0}, texto          # el vacio no lo opero nadie: no es un hueco
    motivo = await mundo.fetchval("SELECT x::text FROM data_gap x")
    assert "juzgado por su total" in motivo, motivo
    await deshaz(mundo, tmp_path)
    assert await foto(mundo) == antes


async def test_de_una_hora_sin_sumar_no_se_sabe_el_total(mundo, bolsas, tmp_path):  # noqa: F811
    await escena(mundo, bolsas, {C: entero("BTC", C)[:2]}, sumada=False)
    await mundo.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1, $2, 'BTC', 60, 2, true)", C, V)
    antes = await foto(mundo)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=tmp_path)
    assert cuenta["bajados"] == 0 and await foto(mundo) == antes, texto


# ------------------------------------------------------------------------------------------------------- la poda en medio
async def test_la_poda_entre_leer_las_celdas_y_escribir(mundo, bolsas, tmp_path, monkeypatch):  # noqa: F811
    """Juzgado por sus celdas; se podan antes de escribir: no se baja con ese juicio. La corrida siguiente lo juzga por su total."""
    await escena(mundo, bolsas, {C: entero("BTC", C)[:2]}, hasta=M)
    de_siempre = B._baja

    async def tarde(db, *a, **k):
        await poda(mundo, TODO)
        return await de_siempre(db, *a, **k)

    monkeypatch.setattr(B, "_baja", tarde)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=tmp_path)
    assert cuenta["bajados"] == 0 and not await segundos(mundo) and not await mundo.fetchval("SELECT count(*) FROM data_gap"), texto
    monkeypatch.setattr(B, "_baja", de_siempre)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=tmp_path)
    assert cuenta["bajados"] == 1 and "juzgado por su total" in texto and await segundos(mundo) == {C: 31}, texto


async def test_una_poda_a_medias_se_juzga_por_el_total_y_no_por_las_celdas_que_quedan(mundo, bolsas):  # noqa: F811
    """Le quedan la mitad de las celdas: por ellas pareceria corto; su total dice que esta entero."""
    await escena(mundo, bolsas, {}, hasta=M)
    await mundo.execute("DELETE FROM orderflow_celda WHERE ts = $1 AND nivel = 100000", C)
    antes = await foto(mundo)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA)
    assert (cuenta["cortos"], cuenta["bajados"]) == (0, 0) and await foto(mundo) == antes, texto


async def test_la_poda_espera_a_la_reposicion(mundo, bolsas, dsn, tmp_path, monkeypatch):  # noqa: F811
    await escena(mundo, bolsas, {C: entero("BTC", C)[:2]})
    await baja(mundo, R.Red(1), {V: [C]}, AHORA)
    vigia, visto, de_siempre = await asyncpg.connect(dsn), [], OF.repone_podado

    async def mira(conn, *a):
        visto.append(await vigia.fetchval(OP.PODA_CELDA_CERROJO.replace("pg_advisory_xact_lock", "pg_try_advisory_xact_lock")))
        return await de_siempre(conn, *a)

    monkeypatch.setattr(OF, "repone_podado", mira)
    try:
        inf, texto = await repon(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=tmp_path)
        assert len(inf["minutos"]) == 1 and visto == [False], texto
        assert await vigia.fetchval(OP.PODA_CELDA_CERROJO.replace("pg_advisory_xact_lock", "pg_try_advisory_xact_lock")) is True
    finally:
        await vigia.close()


# ------------------------------------------------------------------------------------------------------- decision 2
async def test_una_lista_con_minutos_con_celdas_y_sin_ellas_de_la_misma_hora(mundo, bolsas, tmp_path):  # noqa: F811
    entera = await como_entera(mundo)
    sin, con = M + 20 * MIN, M + 50 * MIN
    await escena(mundo, bolsas, {t: entero("BTC", t)[:2] for t in (sin, con)}, hasta=M + 30 * MIN)
    antes, celdas = await foto(mundo), await mundo.fetchval("SELECT count(*) FROM orderflow_celda")
    una, dos = tmp_path / "a", tmp_path / "b"
    una.mkdir()
    dos.mkdir()
    cuenta, texto = await baja(mundo, R.Red(1), {V: [sin, con]}, AHORA, carpeta=una)
    assert cuenta["bajados"] == 2 and texto.count("juzgado por su total") == 1 and await segundos(mundo) == {sin: 31, con: 31}, texto
    bajado = await foto(mundo)
    inf, texto = await repon(mundo, R.Red(1), {V: [sin, con]}, AHORA, carpeta=dos)
    assert len(inf["minutos"]) == 2 and await totales(mundo) == entera, texto
    assert await mundo.fetchval("SELECT count(*) FROM orderflow_celda WHERE ts = $1", sin) == 0
    assert await mundo.fetchval("SELECT count(*) FROM orderflow_celda") > celdas            # el que aun las tenia las tiene enteras
    # La suma del servicio, en su vuelta siguiente, no rehace nada: ni con esas celdas ni con las de una hora posterior.
    await guarda(mundo, V, "BTC", TODO, entero("BTC", TODO))
    pool = _Pool(mundo)
    await OF.suma_horas(pool, None, 50, ahora=M + timedelta(hours=1, minutes=30))
    await OF.suma_minutos(pool, None, 50, ahora=M + timedelta(hours=1, minutes=30))
    assert await totales(mundo) == entera
    await mundo.execute("DELETE FROM orderflow_celda WHERE ts = $1", TODO)
    await mundo.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", TODO)
    await mundo.execute("DELETE FROM orderflow_minuto_hecha WHERE ts <> $1 OR symbol <> 'BTC'", M)            # las horas de antes, que esa vuelta marca vacias
    repuesto = await foto(mundo)
    inf, texto = await repon(mundo, R.Red(1), {V: [sin, con]}, AHORA)                          # repetida: nada que hacer
    assert not inf["minutos"] and await foto(mundo) == repuesto, texto
    await deshaz(mundo, dos)
    assert await foto(mundo) == bajado
    await deshaz(mundo, una)
    assert await foto(mundo) == antes


async def test_dos_corridas_en_la_misma_hora_se_deshacen_en_orden_y_sin_la_fila_ya_podada(mundo, bolsas, tmp_path):  # noqa: F811
    a, b = M + 20 * MIN, M + 50 * MIN
    await escena(mundo, bolsas, {t: entero("BTC", t)[:2] for t in (a, b)})
    await baja(mundo, R.Red(1), {V: [a, b]}, AHORA)
    fotos = [await foto(mundo)]
    for t in (a, b):
        (tmp_path / f"{t:%M}").mkdir()
        inf, texto = await repon(mundo, R.Red(1), {V: [t]}, AHORA, carpeta=tmp_path / f"{t:%M}")
        assert len(inf["minutos"]) == 1, texto
        fotos.append(await foto(mundo))
    with pytest.raises(R.NoDeshace):
        await deshaz(mundo, tmp_path / "20")
    assert await foto(mundo) == fotos[2]
    await poda(mundo, TODO)                                      # la vuelta de retencion se lleva las dos filas de 60 s
    await deshaz(mundo, tmp_path / "50")
    await deshaz(mundo, tmp_path / "20")
    assert await foto(mundo) == fotos[0]


@pytest.mark.parametrize("sale", [True, False])
async def test_lo_que_falta_no_va_seguido(mundo, bolsas, tmp_path, sale):  # noqa: F811
    """Faltan la segunda y la cuarta: 0 s. Que celdas habia sale de su hora si los otros 59 son los de la fuente; si no, no se repone."""
    entera = await como_entera(mundo)
    oidas = {C: entero("BTC", C)[::2]}
    if not sale:
        oidas[M + 5 * MIN] = entero("BTC", M + 5 * MIN)[1:]
    await escena(mundo, bolsas, oidas)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [C]}, AHORA)
    assert cuenta["bajados"] == 1 and await segundos(mundo) == {C: 0} and "no es un trozo seguido" in texto, texto
    antes = await foto(mundo)
    inf, texto = await repon(mundo, R.Red(1), {V: [C]}, AHORA, carpeta=tmp_path)
    assert len(inf["minutos"]) == sale, texto
    assert (await totales(mundo) == entera) if sale else (await foto(mundo) == antes)


@pytest.mark.parametrize("que", ["uno difiere", "faltan vecinos"])
async def test_el_contraste_por_el_total_pide_lo_mismo_que_el_de_celdas(mundo, bolsas, que):  # noqa: F811
    await escena(mundo, bolsas, {C: entero("BTC", C)[:2]})
    await baja(mundo, R.Red(1), {V: [C]}, AHORA)
    if que == "uno difiere":
        await mundo.execute("UPDATE orderflow_minuto SET venta_base = venta_base - 0.0001 WHERE ts = $1", C - 2 * MIN)
    else:
        await mundo.execute("DELETE FROM orderflow_minuto WHERE ts < $1", C - 2 * MIN)
    antes = await foto(mundo)
    inf, texto = await repon(mundo, R.Red(1), {V: [C]}, AHORA, n=3)
    assert not inf["minutos"] and await foto(mundo) == antes, texto
    assert ("por su total, ya sin celdas" in texto) if que == "uno difiere" else ("solo 2 de 3 minutos enteros" in texto), texto


async def test_todo_baja_y_repone_un_corto_sin_celdas(mundo, bolsas, tmp_path):  # noqa: F811
    entera = await como_entera(mundo)
    await escena(mundo, bolsas, {C: entero("BTC", C)[:2]}, sin_fila=[C])
    lineas: list[str] = []
    cuenta = await B.busca_todo(mundo, R.Red(1), [V], M, TODO, escribe=True, ahora=AHORA, copias=tmp_path, log=lineas.append)
    assert (cuenta["cortos"], cuenta["bajados"]) == (1, 1) and await segundos(mundo) == {C: 31}, lineas
    inf, texto = await repon(mundo, R.Red(1), {V: [C]}, AHORA)
    assert len(inf["minutos"]) == 1 and await totales(mundo) == entera, texto


@pytest.mark.parametrize("podada", [True, False])
async def test_las_grandes_que_faltan_en_una_hora_podada_no_se_escriben(mundo, bolsas, tmp_path, podada):  # noqa: F811
    """Ponerlas pide volver a sumar la hora. En una que aun tiene todas sus celdas, como siempre."""
    ops = [*entero("BTC", C), Una(C + timedelta(seconds=55), D(100000), D(15), True)]
    await escena(mundo, bolsas, {C: ops}, hasta=M + 30 * MIN if podada else M)
    bolsas.pon(V, "BTC", ops[-1:])
    await mundo.execute("DELETE FROM orderflow_grande")
    antes, lineas = await foto(mundo), []
    await R.repone_grandes(mundo, R.Red(1), [V], C, C + MIN, escribe=True, ahora=AHORA, copias=tmp_path, log=lineas.append)
    assert await mundo.fetchval("SELECT count(*) FROM orderflow_grande") == (0 if podada else 1), lineas
    assert not podada or await foto(mundo) == antes, lineas


# ------------------------------------------------------------------------------------------------------- decision 3
@pytest.mark.parametrize(("antes", "despues", "sale"), [(30, None, 30), (31, None, None), (None, 24, 24), (12, 12, -12), (14, 13, 13), (4, 2, -4)])
async def test_el_testigo_de_una_lista_a_treinta_minutos(mundo, bolsas, tmp_path, antes, despues, sale):  # noqa: F811
    """Cortos todos menos el de `antes` y el de `despues`. A igual distancia, el de antes; en la cadena de siempre (4) no se busca mas."""
    c = M + 35 * MIN
    enteros = {c - (antes or 99) * MIN, c + (despues or 99) * MIN}
    await escena(mundo, bolsas, {t: entero("BTC", t)[:2] for t in HORA if t not in enteros})
    sin_tocar = await foto(mundo)
    cuenta, texto = await baja(mundo, R.Red(1), {V: [c]}, AHORA, carpeta=tmp_path)
    if sale is None:
        assert cuenta["bajados"] == 0 and await foto(mundo) == sin_tocar and "ningun minuto entero de su fichero a 30 minutos o menos" in texto, texto
        return
    cual = c + sale * MIN if abs(sale) == sale and sale != antes else c - abs(sale) * MIN
    assert cuenta["bajados"] == 1 and await segundos(mundo) == {c: 31}, texto
    assert f"Testigo: {cual:%H:%MZ}, a {abs(sale)} minutos" in texto, texto


async def test_sin_lista_el_testigo_es_el_de_siempre(mundo, bolsas):  # noqa: F811
    """Un corte declarado, y el entero mas cercano a 6 minutos: sin lista no se escribe."""
    await escena(mundo, bolsas, {t: entero("BTC", t)[:2] for t in HORA if M + 34 * MIN < t < C + MIN}, hasta=M)
    await mundo.execute("UPDATE orderflow_cobertura SET segundos = 31 WHERE ts = $1", C)
    await hueco(mundo, V, C, C + MIN)
    antes, lineas = await foto(mundo), []
    await B.busca(mundo, R.Red(1), [V], M, TODO, escribe=True, ahora=AHORA, log=lineas.append)
    assert await foto(mundo) == antes and "Testigo:" not in "\n".join(lineas), lineas


# ------------------------------------------------------------------------------------------------------- decision 4
@pytest.mark.parametrize("que", ["da", "nada", "lista vacia", "pagina corta"])
@pytest.mark.parametrize("podado", [True, False])
async def test_bitget_por_lo_que_fills_history_sirve_todavia(mundo, bolsas, tmp_path, que, podado):  # noqa: F811
    v = "bitget_usdt"
    await escena(mundo, bolsas, {C: entero("BTC", C)[:2]}, v=v, hasta=TODO if podado else M)
    if que == "nada":
        bolsas.mudas.add("fills")
    elif que != "da":
        velas = bolsas._velas(v, "BTC", int(M.timestamp()) * 1000, int(TODO.timestamp()) * 1000)          # la vela dice lo operado
        bolsas._velas = lambda _v, _a, a, b: [x for x in velas if a <= int(x[0]) < b]
        bolsas.ops[v, "BTC"] = [x for x in bolsas.ops[v, "BTC"] if x.ts < M] if que == "lista vacia" else (
            [x for x in bolsas.ops[v, "BTC"] if x.ts != entero("BTC", C)[1].ts])
    antes = await foto(mundo)
    cuenta, texto = await baja(mundo, R.Red(1), {v: [C]}, AHORA, carpeta=tmp_path)
    if que == "da":
        assert cuenta["bajados"] == 1 and await segundos(mundo) == {C: 31}, texto
        return
    assert cuenta["bajados"] == 0 and await foto(mundo) == antes, texto
    assert ("ya no da ninguna operacion de ese minuto; no se juzga ni se toca" in texto) == (que != "pagina corta"), texto
    assert "sin probar que la fuente lo de entero" in texto, texto
    assert all("/market/" in x for x in bolsas.pedidos)
