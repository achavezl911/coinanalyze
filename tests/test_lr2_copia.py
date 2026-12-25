"""LR2 · la reposicion guarda lo que va a borrar y --deshace lo devuelve. Contra Postgres de verdad, y las muertes, con otro
proceso que se mata con SIGKILL.

Antes, la herramienta borraba celdas y pisaba coberturas sin guardar nada: una corrida mala no tenia vuelta atras."""
from __future__ import annotations

import asyncio
import errno
import gzip
import json
import os
import random
import subprocess
import sys
from collections import namedtuple
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

import asyncpg
import l53r_vivo
import pytest
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    DIA,
    DIAS,
    MIN,
    Ficheros,
    M,
    R,
    V,
    bd,
    bueno,
    cubre,
    de_una,
    dsn,
    entero,
    fila,
    foto,
    hueco,
    limpia,
    ms,
    oye,
    parada,
    repuestos,
    tres_dias,
    un_dia,
)

FIN = M + 5 * MIN                                   # lo que pide `parada`: cuatro minutos de hueco y uno parcial
SITIO = namedtuple("SITIO", "total used free")
SIN_ESCRITO = "(to_jsonb(x) - 'escrito')::text"


async def todo(bd) -> dict[str, list]:  # noqa: F811
    """Las cuatro tablas, con TODAS sus columnas y relojes, y la cinta. No las marcas de hora, que no vuelven: la suma se
    rehace. Ni el `escrito` de la cobertura, que tras deshacer es la hora de deshacer (OPE1-N8, tests/test_ope1_archivo.py)."""
    q = {t: f"SELECT {SIN_ESCRITO if t == 'orderflow_cobertura' else 'x::text'} FROM {t} x ORDER BY 1" for t in ("orderflow_celda", "orderflow_grande", "orderflow_cobertura",
                                                             "orderflow_cinta", "data_gap")}
    return {t: [f[0] for f in await bd.fetch(x)] for t, x in q.items()}


@pytest.fixture
async def base(bd):  # noqa: F811
    await bd.execute("CREATE TABLE IF NOT EXISTS orderflow_cinta_resto PARTITION OF orderflow_cinta DEFAULT")
    await bd.execute("TRUNCATE orderflow_cinta")
    yield bd


async def corre(bd, red, venue, desde, hasta, copias, *, n=1):  # noqa: F811
    lineas: list[str] = []
    inf = await R.repone(bd, red, [venue], desde, hasta, contraste_n=n, escribe=True, ahora=hasta + timedelta(days=2),
                         log=lineas.append, copias=copias)
    return inf, "\n".join(lineas)


async def deshace(bd, ruta, escribe=True):  # noqa: F811
    lineas: list[str] = []
    n, _ = await R.deshace(bd, ruta, escribe=escribe, log=lineas.append)
    return n, "\n".join(lineas)


def copias(carpeta: Path) -> list[Path]:
    return sorted(carpeta.glob("*.jsonl.gz"))


async def planta(bd):  # noqa: F811
    """`parada`, con una celda vieja en un minuto del hueco, su cinta y las marcas de la hora."""
    red = await parada(bd)
    await oye(bd, V, M + 2 * MIN, [("suya", ms(M + 2 * MIN, 900), 100000, 1, True)], segundos=41)
    await bd.execute("UPDATE orderflow_cobertura SET tardias = 2, fuera = 3, reconexiones = 1 WHERE ts = $1", M + 2 * MIN)
    await bd.execute("INSERT INTO orderflow_cinta VALUES ($1,$2,'BTC',100000,1,100000,true,'suya')", M + 2 * MIN, V)
    await bd.execute("INSERT INTO orderflow_hora_hecha(ts,venue,symbol) VALUES ($1,$2,'BTC'), ($1,'okx_spot','BTC'),"
                     " ($3,$2,'BTC')", M, V, M - timedelta(hours=1))
    await bd.execute("INSERT INTO orderflow_minuto_hecha(ts,symbol,filas) VALUES ($1,'BTC',1), ($2,'BTC',1)", M, M - timedelta(hours=1))
    return red


async def marca(bd) -> None:  # noqa: F811
    await bd.execute("INSERT INTO orderflow_hora_hecha(ts,venue,symbol) VALUES ($1,$2,'BTC')", M, V)
    await bd.execute("INSERT INTO orderflow_minuto_hecha(ts,symbol,filas) VALUES ($1,'BTC',1)", M)


async def marcas(bd) -> list:  # noqa: F811
    return [tuple(f) for f in await bd.fetch("SELECT ts, venue FROM orderflow_hora_hecha UNION ALL"
                                             " SELECT ts, 'minuto' FROM orderflow_minuto_hecha ORDER BY 1, 2")]


# --------------------------------------------------------------------------------------------- ida y vuelta
async def test_4_deshacer_deja_todo_como_estaba(base, tmp_path):
    red = await planta(base)
    antes = await todo(base)
    inf, log = await corre(base, red, V, M, FIN, tmp_path)
    puesto = await todo(base)
    assert len(inf["minutos"]) == 5 and R.codigo(inf) == 0 and puesto != antes
    assert puesto["orderflow_cinta"] == antes["orderflow_cinta"]                # la herramienta no toca la cinta
    (c,) = copias(tmp_path)
    assert c.name in log and sorted(x.name for x in tmp_path.iterdir()) == sorted(
        [c.name, c.name + ".sha256", c.name.replace(".jsonl.gz", ".escrito")])
    assert subprocess.run(["sha256sum", "-c", "--status", c.name + ".sha256"], cwd=tmp_path).returncode == 0
    n, log = await deshace(base, c, escribe=False)                              # sin --escribe solo lo dice
    assert n == 5 and "5 minutos por deshacer; sin --escribe no se toca nada" in log and await todo(base) == puesto
    await marca(base)
    n, log = await deshace(base, c)
    assert n == 5 and "5 minutos deshechos, 2 huecos abiertos otra vez" in log
    assert await todo(base) == antes
    # la suma de esa hora se rehace; las demas marcas se quedan
    assert await marcas(base) == [(M - timedelta(hours=1), V), (M - timedelta(hours=1), "minuto"), (M, "okx_spot")]
    n, log = await deshace(base, c)                                             # y otra vez no hace nada
    assert n == 0 and "5 ya estaban como en la copia" in log and await todo(base) == antes
    inf, _ = await corre(base, red, V, M, FIN, tmp_path)                        # se puede reponer otra vez, con otra copia
    assert len(inf["minutos"]) == 5 and len(copias(tmp_path)) == 2
    await deshace(base, copias(tmp_path)[1])
    assert await todo(base) == antes


async def test_4_con_copia_se_escribe_lo_mismo_que_sin_ella(base, tmp_path):
    """Diferencial: la base tras la corrida, con y sin la carpeta de copias."""
    una_sola = await de_una(base)
    await corre(base, await parada(base), V, M, FIN, tmp_path)
    assert await foto(base) == una_sola


async def test_4_treinta_dias_al_azar(base, tmp_path):
    azar = random.Random(4)
    for vuelta in range(30):
        await limpia(base)
        await entero(base, V, M - MIN)
        ops = [(str(i), ms(M, azar.randrange(12 * 60_000)), D(azar.randrange(9_999_000, 10_000_500)).scaleb(-2),
                D(azar.randrange(1, 2_000_000)).scaleb(-5) * azar.choice((1, 1, 100)), azar.random() < .5)
               for i in range(azar.randrange(80))]
        ops.sort(key=lambda x: x[1])
        a = b = 0
        while b < 12:
            a, b = b, b + azar.randrange(1, 5)
            suyas = [o for o in ops if ms(M, a * 60_000) <= o[1] < ms(M, min(b, 12) * 60_000)]
            if azar.random() < .7:
                await hueco(base, V, M + a * MIN, M + min(b, 12) * MIN, tipo=azar.choice(("disconnect", "collector_outage")))
            for m in range(a, min(b, 12)):
                if azar.random() < .7:                                          # lo que se oyo: una parte de lo que hubo
                    await oye(base, V, M + m * MIN, [(f"fichero:2026-10-10:{o[0]}", *o[1:]) for o in suyas if o[1] // 60_000
                              == ms(M) // 60_000 + m and azar.random() < .5], segundos=azar.randrange(60))
        antes = await todo(base)
        red = un_dia(V, *(fila(V, i, t, p, q, c) for i, t, p, q, c in ops))
        carpeta = tmp_path / str(vuelta)
        carpeta.mkdir()
        inf, _ = await corre(base, red, V, M, M + 12 * MIN, carpeta)
        if not inf["elegidos"]:
            continue
        assert R.codigo(inf) == 0, vuelta
        (c,) = copias(carpeta)
        n, _ = await deshace(base, c)
        assert n == len(inf["minutos"]) and await todo(base) == antes, vuelta


async def test_4_un_fichero_por_dia_y_cada_uno_se_deshace_solo(base, tmp_path):
    """Cuatro huecos en tres dias, dos a caballo: el dia que se deshace vuelve, los otros se quedan, en cualquier orden."""
    await tres_dias(base, V)
    antes = await todo(base)
    red = Ficheros({x.date().isoformat(): bueno(V, x) for x in DIAS})
    for i, orden in enumerate(((0, 1, 2), (2, 1, 0), (1, 0, 2))):
        carpeta = tmp_path / str(i)
        carpeta.mkdir()
        inf, _ = await corre(base, red, V, DIAS[1], DIAS[3] + timedelta(days=1), carpeta)
        assert len(inf["minutos"]) == 8
        cs = copias(carpeta)
        assert [c.name[-19:-9] for c in cs] == [d.date().isoformat() for d in DIAS[1:]]
        for j, k in enumerate(orden):
            await deshace(base, cs[k])
            quedan = {DIAS[1 + x].date() for x in orden[j + 1:]}
            cubiertos = {t.date() for t in await repuestos(base)}
            assert cubiertos == quedan
            for f in await base.fetch("SELECT start_ts, end_ts, status, recovery_metadata FROM data_gap"):
                suyos = [m.date() in quedan for m in R.minutos_de(f)]
                assert f["status"] == ("recovered" if all(suyos) else "unrecoverable")
                assert (json.loads(f["recovery_metadata"]).get("repone") or {}).get("repuestos", 0) == sum(suyos)
        ahora = await todo(base)
        assert {t: ahora[t] for t in ahora if t != "data_gap"} == {t: antes[t] for t in antes if t != "data_gap"}
        assert [json.loads(x) for x in await base.fetchval(
            "SELECT array_agg(recovery_metadata::text) FROM data_gap")] == [{}] * 4
        if orden == (2, 1, 0):                      # del reves de como se hizo, hasta los intentos y sus horas
            assert ahora == antes


# -------------------------------------------------------------------------------------------------- las muertes
@pytest.mark.parametrize(("punto", "n"), [("sin huella", 0), *((p, n) for p in ("copia", "borrado", "apuntado", "a medias")
                                                              for n in (0, 2, 4)),
                                         ("sin cierre", 5), ("cierre a medias", 5), ("cerrada", 5)])
async def test_4_muerta_a_medias_no_se_pierde_nada(base, dsn, tmp_path, punto, n):  # noqa: F811
    """SIGKILL entre la copia y el borrado, entre el borrado y las celdas nuevas, con el minuto apuntado sin confirmar, y al
    cerrar .escrito. Sin la linea de cierre, --deshace lo dice y sale con su codigo."""
    red = await planta(base)
    antes = await todo(base)
    p = await asyncio.create_subprocess_exec(
        sys.executable, str(Path(__file__).with_name("lr2_muere.py")), dsn, str(tmp_path), punto, str(n),
        stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    _, err = await p.communicate(json.dumps(red.dias).encode())
    assert p.returncode == -9, err.decode()
    for _ in range(100):                                                       # la base ve el corte y deshace lo suyo
        if not await base.fetchval("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid <> pg_backend_pid()"
                                   " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"):
            break
        await asyncio.sleep(.05)
    hechos = await base.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE ts >= $1 AND segundos = 60", M)
    assert hechos == n                                                         # los confirmados, enteros; el suyo, no
    if n == 0:
        assert await todo(base) == antes
    (c,) = copias(tmp_path)
    if punto == "sin huella":
        with pytest.raises(R.NoDeshace, match="no llego a terminarse"):
            await deshace(base, c)
        assert await todo(base) == antes
    else:
        lineas: list[str] = []
        assert await R.deshace(base, c, escribe=True, log=lineas.append) == (n, 0 if punto == "cerrada" else 3)
        assert await todo(base) == antes
        enteras = n + (punto in ("apuntado", "cerrada"))
        assert [x.endswith(f"no tiene la linea de cierre y vale hasta la linea {enteras}") for x in lineas] == (
            [False] if punto == "cerrada" else [False, True])
    await corre(base, red, V, M, FIN, tmp_path)                                # y otra corrida la completa
    assert await base.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE ts >= $1 AND segundos = 60", M) == 5
    await deshace(base, copias(tmp_path)[1])
    assert await todo(base) == antes


@pytest.mark.parametrize("sentencia", range(12))
async def test_4_deshacer_se_cae_a_medias_y_no_deja_nada_a_medias(base, tmp_path, sentencia):
    red = await planta(base)
    antes = await todo(base)
    await corre(base, red, V, M, FIN, tmp_path)
    puesto, (c,) = await todo(base), copias(tmp_path)

    class Cae:
        n = 0

        def __getattr__(self, nombre):
            return getattr(base, nombre)

        async def execute(self, sql, *a):
            self.n += 1
            if self.n > sentencia:
                raise ConnectionError("caida")
            return await base.execute(sql, *a)

    try:
        await deshace(Cae(), c)
    except ConnectionError:
        assert await todo(base) == puesto
        await deshace(base, c)
    else:
        assert sentencia > 8                                                   # ya no le quedan sentencias: acabo
    assert await todo(base) == antes


# ---------------------------------------------------------------------------------------------- la copia que no vale
def _corta(c: Path, quita: int) -> None:
    c.write_bytes(c.read_bytes()[:-quita])


ESTROPEOS = {
    "le falta un byte": lambda c: _corta(c, 1),
    "le falta la mitad": lambda c: _corta(c, len(c.read_bytes()) // 2),
    "vacia": lambda c: c.write_bytes(b""),
    "un byte cambiado": lambda c: c.write_bytes(bytes(x ^ (i == 99) for i, x in enumerate(c.read_bytes()))),
    "la de otro": lambda c: c.write_bytes(gzip.compress(b'{"que": "copia", "v": 1}\n')),
    "sin su .sha256": lambda c: R._sha256(c).unlink(),
    "con el .sha256 vacio": lambda c: R._sha256(c).write_text(""),
    "sin su .escrito": lambda c: R._escrito(c).unlink(),
    "una linea de .escrito que no se entiende": lambda c: R._escrito(c).write_text("{\n" + R._escrito(c).read_text()),
    "un .escrito sin su primera linea": lambda c: R._escrito(c).write_text(R._escrito(c).read_text().split("\n", 1)[1]),
    "un .escrito de otro dia": lambda c: R._escrito(c).write_text(R._escrito(c).read_text().replace("2026-10-10", "2026-10-11")),
    "no esta": lambda c: c.unlink(),
}


@pytest.mark.parametrize("como", ESTROPEOS)
@pytest.mark.parametrize("escribe", [False, True])
async def test_4_una_copia_que_no_vale_no_deshace_nada(base, tmp_path, como, escribe):
    await corre(base, await planta(base), V, M, FIN, tmp_path)
    puesto, (c,) = await todo(base), copias(tmp_path)
    ESTROPEOS[como](c)
    with pytest.raises(R.NoDeshace):
        await deshace(base, c, escribe)
    assert await todo(base) == puesto


# ---------------------------------------------------------------------------------------- dos veces el mismo dia
@pytest.mark.parametrize("orden", [(0, 1), (1, 0)], ids=["la primera antes", "la segunda antes"])
async def test_4_dos_corridas_del_mismo_dia(base, tmp_path, orden):
    """Cada copia deshace lo suyo. La fila del hueco cuenta lo que queda repuesto, lo hiciera quien lo hiciera."""
    red = await planta(base)
    antes = await todo(base)
    corte = M + 2 * MIN
    await corre(base, red, V, M, corte, tmp_path)
    inf, _ = await corre(base, red, V, M, FIN, tmp_path)
    assert [m["ts"] for m in inf["minutos"]] == [(corte + i * MIN).isoformat() for i in range(3)]
    inf, _ = await corre(base, red, V, M, FIN, tmp_path)                       # la tercera no tiene nada que hacer
    cs = copias(tmp_path)
    assert inf["elegidos"] == {} and len(cs) == 2                              # ni copia
    assert (await deshace(base, cs[orden[0]]))[0] == (2, 3)[orden[0]]
    # HUE-1: antes, la fila entera abierta con «repuestos: 2»; ahora, abierta en los dos que faltan y cerrada en los otros dos
    fs = await base.fetch("SELECT status, start_ts, end_ts FROM data_gap WHERE detection_source <> $1 AND end_ts - start_ts >= '1 min' ORDER BY 2",
                          R.FUENTE)
    estados = ("unrecoverable", "recovered") if orden[0] == 0 else ("recovered", "unrecoverable")
    assert [tuple(f) for f in fs] == [(estados[0], M, corte), (estados[1], corte, M + 4 * MIN)]
    assert (await deshace(base, cs[orden[1]]))[0] == (2, 3)[orden[1]]
    ahora = await todo(base)
    assert {t: x for t, x in ahora.items() if t != "data_gap"} == {t: x for t, x in antes.items() if t != "data_gap"}
    assert {tuple(x) for x in await base.fetch("SELECT status, recovery_metadata::text, recovered_by FROM data_gap")} == {
        ("unrecoverable", "{}", None)}
    if orden == (1, 0):
        assert ahora == antes


@pytest.mark.parametrize("orden", [(0, 1), (1, 0)], ids=["la primera antes", "la segunda antes"])
async def test_4_la_fila_propia_de_un_minuto_suelto_es_de_quien_la_dejo(base, tmp_path, orden):
    """Tres minutos sueltos, sin fila de data_gap: una corrida repone el de en medio y deja la suya; la siguiente, los otros
    dos. La copia de la segunda la ve de paso: deshacer una no se lleva la fila de la otra, ni la echa de menos."""
    await entero(base, V, M - MIN)
    for i in range(3):
        await cubre(base, V, M + i * MIN, 30)
    antes = await todo(base)
    red = un_dia(V, *(fila(V, i, ms(M + i * MIN, 7), 100000 + i, 1) for i in range(3)))
    await corre(base, red, V, M + MIN, M + 2 * MIN, tmp_path)
    await corre(base, red, V, M, M + 3 * MIN, tmp_path)
    assert await base.fetchval("SELECT count(*) FROM data_gap") == 3
    cs = copias(tmp_path)
    await deshace(base, cs[orden[0]])
    assert await base.fetchval("SELECT array_agg(start_ts ORDER BY start_ts) FROM data_gap") == (
        [M, M + 2 * MIN] if orden[0] == 0 else [M + MIN])
    await deshace(base, cs[orden[1]])
    assert await todo(base) == antes


async def test_4_el_motivo_de_un_fichero_que_no_valia_vuelve_con_la_copia(base, tmp_path):
    """Una corrida dejo el rechazo del dia; la siguiente lo repone y el motivo se va; al deshacerla, vuelve."""
    red = await planta(base)
    dia = DIA.date().isoformat()
    otro = Ficheros({dia: []})
    await corre(base, otro, V, M, FIN, tmp_path)                                # ni contraste: el fichero no vale
    antes = await todo(base)
    assert sum('rechazos' in x for x in antes["data_gap"]) == 2 and copias(tmp_path) == []
    await corre(base, red, V, M, FIN, tmp_path)
    assert not any('rechazos' in x for x in (await todo(base))["data_gap"])
    await deshace(base, copias(tmp_path)[0])
    ahora = await base.fetch("SELECT recovery_metadata->'repone' AS k, status FROM data_gap ORDER BY id")
    assert await todo(base) == antes, [tuple(x) for x in ahora]


# ----------------------------------------------------------------------------------- el vivo escribe ese mismo dia
async def test_4_el_vivo_escribe_otro_minuto_del_dia(base, tmp_path):
    """Lo que el servicio escribio despues, en otro minuto, se queda; lo demas vuelve."""
    await entero(base, V, M - MIN)
    await hueco(base, V, M, M + 4 * MIN)
    red = un_dia(V, *(fila(V, i, ms(M + i * MIN, 7), 100000 + i, 1) for i in range(4)))
    antes = await foto(base)
    await corre(base, red, V, M, M + 4 * MIN, tmp_path)
    await l53r_vivo.cierra(base, int((M + 4 * MIN).timestamp()))               # el minuto siguiente, sin oir
    await deshace(base, copias(tmp_path)[0])
    ahora = await foto(base)
    assert ahora["celdas"] == antes["celdas"] and len(ahora["cobertura"]) == len(antes["cobertura"]) + 27
    suyos = [h[:3] for h in await base.fetch("SELECT start_ts, end_ts, status FROM data_gap WHERE exchange = $1 AND symbol = 'BTC'"
                                             " ORDER BY 1", V)]
    assert suyos == [(M, M + 4 * MIN, "unrecoverable"), (M + 4 * MIN, M + 5 * MIN, "unrecoverable")]


async def test_4_el_vivo_alargo_el_hueco_entre_la_corrida_y_deshacer(base, tmp_path):
    """La fila sigue abierta tras la corrida (le falta un minuto) y el vivo la alarga: deshacer no la encoge."""
    await entero(base, V, M - MIN)
    await hueco(base, V, M, M + 4 * MIN)
    red = un_dia(V, *(fila(V, i, ms(M + i * MIN, 7), 100000 + i, 1) for i in range(5)))
    await corre(base, red, V, M, M + 3 * MIN, tmp_path)
    await l53r_vivo.cierra(base, int((M + 4 * MIN).timestamp()))
    await deshace(base, copias(tmp_path)[0])
    f = await base.fetchrow("SELECT * FROM data_gap WHERE exchange = $1 AND symbol = 'BTC'", V)
    assert (f["start_ts"], f["end_ts"], f["status"], f["recovery_metadata"]) == (M, M + 5 * MIN, "unrecoverable", "{}")


@pytest.mark.parametrize("que", ["una celda mas", "una celda menos", "un satoshi", "los segundos", "las operaciones"])
@pytest.mark.parametrize("escribe", [False, True])
async def test_4_el_vivo_reescribe_uno_de_los_repuestos(base, tmp_path, que, escribe):
    """Un solo minuto que ya no es el que la corrida escribio: no se deshace ninguno, y se dice cual."""
    await corre(base, await planta(base), V, M, FIN, tmp_path)
    m = M + 3 * MIN
    await base.execute({
        "una celda mas": f"INSERT INTO orderflow_celda VALUES ('{m}','{V}','BTC',99999,1,0,99999,0,1,0)",
        "una celda menos": f"DELETE FROM orderflow_celda WHERE ts = '{m}' AND nivel = 100000",
        "un satoshi": f"UPDATE orderflow_celda SET compra_base = compra_base + 0.00000001 WHERE ts = '{m}' AND nivel = 100000",
        "los segundos": f"UPDATE orderflow_cobertura SET segundos = 59 WHERE ts = '{m}'",
        "las operaciones": f"UPDATE orderflow_cobertura SET operaciones = operaciones + 1 WHERE ts = '{m}'"}[que])
    puesto = await todo(base)
    with pytest.raises(R.NoDeshace, match=r"1 minutos ya no son los que esta corrida escribio \(BTC 09:03\); no se deshace ninguno"):
        await deshace(base, copias(tmp_path)[0], escribe)
    assert await todo(base) == puesto


async def test_4_una_operacion_tardia_no_impide_deshacer(base, tmp_path):
    """El contador `fuera` del vivo no es de la corrida: ni estorba ni se pierde."""
    await corre(base, await planta(base), V, M, FIN, tmp_path)
    await base.execute("UPDATE orderflow_cobertura SET fuera = fuera + 1 WHERE ts = $1", M + 2 * MIN)
    await deshace(base, copias(tmp_path)[0])
    assert tuple(await base.fetchrow("SELECT segundos, operaciones, tardias, fuera, reconexiones FROM orderflow_cobertura"
                                     " WHERE ts = $1", M + 2 * MIN)) == (41, 1, 2, 4, 1)


async def test_4_deshacer_espera_al_cerrojo_del_vivo(base, dsn, tmp_path):  # noqa: F811
    """Con el vivo reescribiendo un minuto sin confirmar, deshacer espera y juzga lo confirmado."""
    await corre(base, await planta(base), V, M, FIN, tmp_path)
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        tx = otra.transaction()
        await tx.start()
        await otra.execute(R.OF.HORA_CERROJO)
        await otra.execute("UPDATE orderflow_celda SET compras = compras + 1 WHERE ts = $1", M)
        t = asyncio.create_task(deshace(base, copias(tmp_path)[0]))
        await asyncio.sleep(.3)
        assert not t.done()
        await tx.commit()
        with pytest.raises(R.NoDeshace, match="BTC 09:00"):
            await t
    finally:
        await otra.close()


# ------------------------------------------------------------------------------- entre la copia y el borrado, el vivo
@pytest.mark.parametrize("que", ["celda", "hueco"])
async def test_4_lo_que_cambio_despues_de_la_copia_no_se_borra(base, monkeypatch, tmp_path, que):
    """Un minuto que ya no esta como en la copia, o que cubre un hueco que la copia no tiene, espera; los demas se hacen."""
    red = await planta(base)
    copia = R._copia

    async def y_el_vivo_escribe(*args):
        r = await copia(*args)
        if que == "celda":
            await base.execute("UPDATE orderflow_celda SET compra_base = 0.5 WHERE ts = $1", M + 2 * MIN)
        else:
            await hueco(base, V, M + 2 * MIN, M + 3 * MIN, tipo="collector_outage")
        return r

    monkeypatch.setattr(R, "_copia", y_el_vivo_escribe)
    inf, log = await corre(base, red, V, M, FIN, tmp_path)
    assert R.codigo(inf) == 2 and R.resumen(inf) == "minutos hechos 4, pendientes 1, fallidos 0"
    assert "ha cambiado despues de la copia" in log
    assert await base.fetchval("SELECT segundos FROM orderflow_cobertura WHERE ts = $1", M + 2 * MIN) == 41
    monkeypatch.undo()
    inf, _ = await corre(base, red, V, M, FIN, tmp_path)
    assert R.resumen(inf) == "minutos hechos 1, pendientes 0, fallidos 0"


# --------------------------------------------------------------------------------------------------- sin sitio
@pytest.mark.parametrize("como", ["no existe", "no es una carpeta", "sin permiso", "disco lleno"])
async def test_4_sin_sitio_para_la_copia_no_empieza(base, monkeypatch, tmp_path, como):
    """Ni borra ni llega a pedir un fichero a la fuente."""
    red = await planta(base)
    antes, carpeta = await todo(base), tmp_path / "copias"
    if como == "no es una carpeta":
        carpeta.write_text("")
    elif como != "no existe":
        carpeta.mkdir()
    if como == "sin permiso":
        carpeta.chmod(0o500)
    if como == "disco lleno":
        monkeypatch.setattr(R.shutil, "disk_usage", lambda p: SITIO(0, 0, R.RESERVA - 1))
    with pytest.raises(R.SinCopia):
        await corre(base, red, V, M, FIN, carpeta)
    assert await todo(base) == antes and red.pedidos == [] and copias(carpeta) == []


@pytest.mark.parametrize("falta", [0, 1])
async def test_4_el_borde_del_sitio_libre(base, monkeypatch, tmp_path, falta):
    """La copia cabe si tras ella quedan RESERVA bytes; con uno menos no se empieza y no queda ni un fichero."""
    red = await planta(base)
    antes = await todo(base)
    otra = tmp_path / "medida"
    otra.mkdir()
    claves = [M + i * MIN for i in range(5)]
    c = await R._copia_dia(base, otra / f"repone-x-{V}-2026-10-10.jsonl.gz", V, DIA.date(), {"BTC": claves})
    n = c.ruta.stat().st_size
    carpeta = tmp_path / "copias"
    carpeta.mkdir()
    monkeypatch.setattr(R.shutil, "disk_usage", lambda p: SITIO(0, 0, R.RESERVA + n - falta))
    if falta:
        with pytest.raises(R.SinCopia, match="no se toca nada de ese venue"):
            await corre(base, red, V, M, FIN, carpeta)
        assert await todo(base) == antes and list(carpeta.iterdir()) == []
    else:
        inf, _ = await corre(base, red, V, M, FIN, carpeta)
        assert len(inf["minutos"]) == 5 and copias(carpeta)[0].stat().st_size == n


async def test_4_si_el_segundo_dia_no_cabe_tampoco_se_toca_el_primero(base, monkeypatch, tmp_path):
    await tres_dias(base, V)
    antes = await todo(base)
    a_disco = R._a_disco

    def lleno(ruta, datos):
        if DIAS[2].date().isoformat() in ruta.name and ruta.name.endswith(".sha256"):
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        a_disco(ruta, datos)

    monkeypatch.setattr(R, "_a_disco", lleno)
    red = Ficheros({x.date().isoformat(): bueno(V, x) for x in DIAS})
    with pytest.raises(R.SinCopia, match=DIAS[2].date().isoformat()):
        await corre(base, red, V, DIAS[1], DIAS[3] + timedelta(days=1), tmp_path)
    assert await todo(base) == antes and list(tmp_path.iterdir()) == []


async def test_4_un_contraste_que_no_cuadra_no_deja_copias(base, tmp_path):
    red = await planta(base)
    await base.execute("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',1,1,0,1,0,1,0)", M - MIN, V)
    inf, _ = await corre(base, red, V, M, FIN, tmp_path)
    assert R.codigo(inf) == 1 and list(tmp_path.iterdir()) == []


# ------------------------------------------------------------------------------------------------- el mandato
def _mandato(dsn: str, carpeta: Path, *args: str) -> subprocess.CompletedProcess:  # noqa: F811
    return subprocess.run([sys.executable, str(Path(R.__file__)), "--dsn", dsn, *args], capture_output=True, text=True,
                          env={**os.environ, "STATE_DIRECTORY": str(carpeta)})


async def test_4_el_mandato_deshace_con_su_codigo(base, dsn, tmp_path):  # noqa: F811
    red = await planta(base)
    antes = await todo(base)
    await corre(base, red, V, M, FIN, tmp_path)
    puesto, (c,) = await todo(base), copias(tmp_path)
    p = await asyncio.to_thread(_mandato, dsn, tmp_path, "--deshace", str(c))
    assert p.returncode == 0 and "por deshacer; sin --escribe no se toca nada" in p.stdout, p.stderr
    assert await todo(base) == puesto
    p = await asyncio.to_thread(_mandato, dsn, tmp_path, "--deshace", str(c), "--escribe")
    assert p.returncode == 0 and "5 minutos deshechos" in p.stdout, p.stderr
    assert await todo(base) == antes
    _corta(c, 1)
    p = await asyncio.to_thread(_mandato, dsn, tmp_path, "--deshace", str(c), "--escribe")
    assert p.returncode == 1 and p.stdout.startswith("NO se deshace: la copia") and p.stderr == ""


def test_4_el_mandato_sin_sitio_dice_que_no_escribe(dsn, tmp_path):  # noqa: F811
    p = _mandato(dsn, tmp_path / "no existe", "--desde", M.isoformat(), "--hasta", FIN.isoformat(), "--venue", V, "--escribe")
    assert p.returncode == 1 and p.stdout.startswith("NO se escribe: no hay donde guardar la copia"), p.stderr


@pytest.mark.parametrize("args", [[], ["--desde", "2026-10-10"], ["--deshace", "x", "--desde", "2026-10-10"],
                                  ["--deshace", "x", "--venue", V], ["--deshace"]])
def test_4_argumentos_que_no_valen(tmp_path, args):
    p = _mandato("postgresql:///no", tmp_path, *args)
    assert p.returncode == 2 and "error:" in p.stderr
