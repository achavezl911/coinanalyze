"""LR2-R, N1 · --deshace no se fia de .escrito: cada linea lleva su numero y encadena con la anterior y con su copia.

Antes, 145 de 1.731 cambios de un caracter en .escrito se aceptaban con salida 0 y dejaban en la base una grande cuyo id ya no
casaba, y uno cortado en un salto de linea deshacia solo una parte, tambien con 0."""
from __future__ import annotations

import asyncio
import shutil
from datetime import timedelta

import pytest
from test_lr2_copia import FIN, _mandato, base, copias, corre, planta, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone_pg import MIN, M, R, V, bd, dsn  # noqa: F401 -- bd y dsn son fixtures

GRANDES = "SELECT count(*) FROM orderflow_grande WHERE id LIKE 'fichero:%'"


async def deshace(bd, ruta, escribe=True):  # noqa: F811
    lineas: list[str] = []
    n, rc = await R.deshace(bd, ruta, escribe=escribe, log=lineas.append)
    return n, rc, "\n".join(lineas)


async def repuesta(bd, carpeta):  # noqa: F811
    """(la copia de una corrida de cinco minutos que acabo bien, como estaba la base, como la dejo la corrida)."""
    red = await planta(bd)
    antes = await todo(bd)
    await corre(bd, red, V, M, FIN, carpeta)
    return copias(carpeta)[0], antes, await todo(bd)


def _suma(c) -> str:
    return R._sha256(c).read_text().split()[0]


# ------------------------------------------------------------------------------------------------- un caracter
async def test_n1_ningun_cambio_de_un_caracter_pasa(base, tmp_path):  # noqa: F811
    """Cambiado, quitado o anadido, en CADA posicion: o no se deshace nada, o lo leido es lo que la corrida apunto."""
    c, _, puesto = await repuesta(base, tmp_path)
    f, suma = R._escrito(c), _suma(c)
    bueno = f.read_bytes()
    escritos, enteras, cerrado = R._lee_escrito(c, suma)
    assert len(escritos) == 5 and (enteras, cerrado) == (6, True) and sum(len(x["grandes"]) for x in escritos.values()) == 4
    pasan = []
    for i in range(len(bueno) + 1):
        for como, malo in (("cambiado", bueno[:i] + bytes((bueno[i] ^ 1,)) + bueno[i + 1:] if i < len(bueno) else bueno),
                           ("salto", bueno[:i] + b"\n" + bueno[i + 1:]), ("quitado", bueno[:i] + bueno[i + 1:]),
                           ("anadido", bueno[:i] + b"0" + bueno[i:])):
            if malo == bueno:
                continue
            f.write_bytes(malo)
            try:
                r = R._lee_escrito(c, suma)
            except R.NoDeshace as e:
                assert "la linea " in str(e)
            else:
                pasan.append((i - len(bueno), como))
                assert r == (escritos, 6, True), (i, como)
    assert pasan == [(-1, "quitado")]                       # sin el ultimo salto, la de cierre sigue entera
    # y por el mandato entero, uno en cada linea: ni un cambio en la base
    ini = 0
    for n, linea in enumerate(bueno.splitlines(keepends=True), 1):
        f.write_bytes(bueno[:ini + 9] + bytes((bueno[ini + 9] ^ 1,)) + bueno[ini + 10:])
        for escribe in (False, True):
            with pytest.raises(R.NoDeshace, match=f"la linea {n} de .*no encadena"):
                await deshace(base, c, escribe)
        ini += len(linea)
    assert await todo(base) == puesto


async def test_n1_el_mandato_con_un_caracter_del_id_de_una_grande_cambiado(base, dsn, tmp_path):  # noqa: F811
    """La sonda de la auditoria: antes, «5 minutos deshechos», salida 0 y la grande se quedaba."""
    c, _, puesto = await repuesta(base, tmp_path)
    f = R._escrito(c)
    x = f.read_text()
    i = x.index("fichero:") + len("fichero:2026-10-10:")
    f.write_text(x[:i] + "9" + x[i + 1:])
    p = await asyncio.to_thread(_mandato, dsn, tmp_path, "--deshace", str(c), "--escribe")
    assert p.returncode == 1 and p.stdout.startswith("NO se deshace: la linea 1 de "), p.stderr
    assert await todo(base) == puesto


@pytest.mark.parametrize("como", ["repetida", "dos cambiadas de sitio", "falta una de en medio", "falta la primera",
                                  "una detras del cierre", "media detras del cierre", "la de otra copia"])
async def test_n1_las_lineas_en_su_sitio(base, tmp_path, como):  # noqa: F811
    c, _, puesto = await repuesta(base, tmp_path)
    f = R._escrito(c)
    x = f.read_text().splitlines(keepends=True)
    linea = {"repetida": 3, "dos cambiadas de sitio": 2, "falta una de en medio": 3, "falta la primera": 1,
             "una detras del cierre": 7, "media detras del cierre": 7, "la de otra copia": 1}[como]
    cierre = R.json.dumps({"n": 1, "cierre": True})
    f.write_text("".join({
        "repetida": x[:2] + x[1:], "dos cambiadas de sitio": [x[0], x[2], x[1], *x[3:]], "falta una de en medio": x[:2] + x[3:],
        "falta la primera": x[1:], "una detras del cierre": [*x, x[-1]], "media detras del cierre": [*x, x[0][:20]],
        "la de otra copia": [f"{cierre} {R._eslabon(R.hashlib.sha256(b'otra').hexdigest(), cierre.encode())}\n"]}[como]))
    with pytest.raises(R.NoDeshace, match=f"la linea {linea} de "):
        await deshace(base, c)
    assert await todo(base) == puesto


async def test_n1_despues_del_cierre_no_vale_ni_una_linea_que_encadena(base, tmp_path):  # noqa: F811
    c, _, puesto = await repuesta(base, tmp_path)
    f = R._escrito(c)
    n1, *_, ultima = f.read_text().splitlines()
    cuerpo = n1.rpartition(" ")[0].replace('"n": 1', '"n": 7')
    f.write_text(f"{f.read_text()}{cuerpo} {R._eslabon(ultima.rpartition(' ')[2], cuerpo.encode())}\n")
    with pytest.raises(R.NoDeshace, match="la linea 7 de "):
        await deshace(base, c)
    assert await todo(base) == puesto


# ------------------------------------------------------------------------------------- cortado: hasta donde esta entero
@pytest.mark.parametrize("cola", ["", "media linea", "sin su salto"])
@pytest.mark.parametrize("quedan", range(6))
async def test_n1_cortado_deshace_hasta_donde_llega_y_lo_dice(base, tmp_path, quedan, cola):  # noqa: F811
    """Las `quedan` primeras lineas. Lo que falta por volver se cuenta, y la salida es 1; con las cinco, 3: esta todo, pero la
    corrida no lo cerro."""
    c, antes, puesto = await repuesta(base, tmp_path)
    f = R._escrito(c)
    x = f.read_text().splitlines(keepends=True)
    sobra = {"": "", "media linea": x[quedan][:-9], "sin su salto": x[quedan][:-1]}[cola]
    f.write_text("".join(x[:quedan]) + sobra)
    n = quedan + (cola == "sin su salto")                   # la linea esta entera aunque le falte el salto
    if n == 6:
        assert (await deshace(base, c))[:2] == (5, 0) and await todo(base) == antes
        return
    rc = 3 if n == 5 else 1
    for escribe in (False, True):
        assert (hecho := await deshace(base, c, escribe))[:2] == (n, rc)
        assert f"la corrida se corto: {f.name} no tiene la linea de cierre y vale hasta la linea {n}" in hecho[2]
        assert (f"otros {5 - n} minutos de la copia han cambiado y esta corrida no los tiene apuntados; no se tocan"
                in hecho[2]) == (n < 5)
        assert escribe or await todo(base) == puesto
    ahora = await todo(base)
    assert (ahora == antes) == (n == 5)
    assert await base.fetchval("SELECT count(*) FROM orderflow_cobertura WHERE ts >= $1 AND segundos = 60", M) == 5 - n
    f.write_text("".join(x))                                # con el entero vuelve lo que faltaba
    assert (await deshace(base, c))[:2] == (5 - n, 0) and await todo(base) == antes


async def test_n1_una_corrida_que_para_con_un_error_no_cierra(base, tmp_path, monkeypatch):  # noqa: F811
    """Al tercer minuto falla la base: .escrito se queda sin cierre."""
    red = await planta(base)
    antes = await todo(base)
    escribe, n = R._escribe_minuto, 0

    async def falla(*args):
        nonlocal n
        n += 1
        if n == 3:
            raise ConnectionError("caida")
        return await escribe(*args)

    monkeypatch.setattr(R, "_escribe_minuto", falla)
    with pytest.raises(ConnectionError):
        await corre(base, red, V, M, FIN, tmp_path)
    assert (await deshace(base, copias(tmp_path)[0]))[:2] == (2, 3) and await todo(base) == antes


async def test_n1_un_disco_lleno_al_apuntar_para_ese_minuto(base, tmp_path, monkeypatch):  # noqa: F811
    """Media linea y ENOSPC: el minuto no se confirma, la corrida para, y lo apuntado antes se deshace."""
    red = await planta(base)
    antes = await todo(base)
    apunta, n = R.Copia.apunta, 0

    def lleno(self, *args):
        nonlocal n
        n += 1
        apunta(self, *args)
        if n == 4:
            R.os.truncate(R._escrito(self.ruta), R._escrito(self.ruta).stat().st_size - 30)
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(R.Copia, "apunta", lleno)
    with pytest.raises(OSError, match="No space"):
        await corre(base, red, V, M, FIN, tmp_path)
    assert (await deshace(base, copias(tmp_path)[0]))[:2] == (3, 3) and await todo(base) == antes


async def test_n1_quedar_minutos_pendientes_tambien_cierra(base, tmp_path):  # noqa: F811
    """La corrida acaba bien aunque un minuto quede pendiente: `cierre` dice que .escrito esta entero, no que se hizo todo."""
    red = await planta(base)
    dia = M.date().isoformat()
    red.dias[dia] = red.dias[dia][:-3]                      # el fichero acaba en el cuarto minuto: ese y el quinto esperan
    inf, _ = await corre(base, red, V, M, FIN, tmp_path)
    assert R.codigo(inf) == 2 and 0 < len(inf["minutos"]) < 5
    assert (await deshace(base, copias(tmp_path)[0]))[:2] == (len(inf["minutos"]), 0)


# ----------------------------------------------------------------------------------------- las grandes que faltan
@pytest.mark.parametrize("escribe", [False, True])
@pytest.mark.parametrize("quita", [0, 1, 4])
async def test_n1_si_faltan_grandes_vuelve_todo_atras(base, tmp_path, escribe, quita):  # noqa: F811
    c, antes, _ = await repuesta(base, tmp_path)
    assert await base.fetchval(GRANDES) == 4
    await base.execute("DELETE FROM orderflow_grande WHERE id IN (SELECT id FROM orderflow_grande WHERE id LIKE 'fichero:%'"
                       " ORDER BY id LIMIT $1)", quita)
    puesto = await todo(base)
    if quita:
        with pytest.raises(R.NoDeshace, match=f"en la base hay {4 - quita} de las 4 grandes que esta corrida apunto; no se"):
            await deshace(base, c, escribe)
        assert await todo(base) == puesto
    else:
        assert (await deshace(base, c, escribe))[:2] == (5, 0) and await todo(base) == (antes if escribe else puesto)


async def test_n1_una_grande_de_mas_no_es_de_la_corrida(base, tmp_path):  # noqa: F811
    """El vivo guardo otra en uno de esos minutos: no esta apuntada, no se cuenta y no se quita."""
    c, antes, _ = await repuesta(base, tmp_path)
    await base.execute("INSERT INTO orderflow_grande VALUES ($1,$2,'BTC',100000,10,1000000,true,'tardia',1000000)", M, V)
    assert (await deshace(base, c))[:2] == (5, 0)
    ahora = await todo(base)
    assert len(ahora["orderflow_grande"]) == len(antes["orderflow_grande"]) + 1
    assert set(antes["orderflow_grande"]) <= set(ahora["orderflow_grande"])


# ----------------------------------------------------------------------------------------- lo que no es suyo, y la salida
@pytest.mark.parametrize("otros", [0, 1])
async def test_n1_un_minuto_que_no_escribio_esta_corrida(base, dsn, tmp_path, monkeypatch, otros):  # noqa: F811
    """La copia tiene cinco minutos y esta corrida escribio cuatro. Si el quinto lo hizo otra: los suyos vuelven, el otro no se
    toca y la salida es 1. Si sigue como en la copia: 0."""
    red = await planta(base)
    escribe = R._escribe_minuto

    async def menos_uno(db, venue, activo, m, *args):
        return (None, "se queda") if m == M + MIN else await escribe(db, venue, activo, m, *args)

    monkeypatch.setattr(R, "_escribe_minuto", menos_uno)
    await corre(base, red, V, M, FIN, tmp_path)
    monkeypatch.undo()
    (c,) = copias(tmp_path)
    if otros:
        carpeta = tmp_path / "otra"
        carpeta.mkdir()
        inf, _ = await corre(base, red, V, M, FIN, carpeta)
        assert len(inf["minutos"]) == 1
    for args in ([], ["--escribe"]):
        p = await asyncio.to_thread(_mandato, dsn, tmp_path, "--deshace", str(c), *args)
        assert p.returncode == otros and "4 minutos" in p.stdout, p.stderr
        assert ("otros 1 minutos de la copia han cambiado" in p.stdout) == bool(otros)
    quedan = await base.fetch("SELECT ts FROM orderflow_cobertura WHERE ts >= $1 AND segundos = 60", M)
    assert [f["ts"] for f in quedan] == [M + MIN] * otros


async def test_n1_el_mandato_sin_cierre_sale_con_3(base, dsn, tmp_path):  # noqa: F811
    c, antes, puesto = await repuesta(base, tmp_path)
    f = R._escrito(c)
    f.write_text("".join(f.read_text().splitlines(keepends=True)[:-1]))
    p = await asyncio.to_thread(_mandato, dsn, tmp_path, "--deshace", str(c))
    assert p.returncode == R.SIN_CIERRE == 3 and "la corrida se corto" in p.stdout and await todo(base) == puesto, p.stderr
    p = await asyncio.to_thread(_mandato, dsn, tmp_path, "--deshace", str(c), "--escribe")
    assert p.returncode == 3 and "5 minutos deshechos" in p.stdout and await todo(base) == antes, p.stderr


async def test_n1_dos_corridas_de_las_mismas_horas_cada_una_con_su_cadena(base, tmp_path):  # noqa: F811
    """Repuesto, deshecho y repuesto otra vez: el .escrito de una no vale con la copia de la otra."""
    red = await planta(base)
    antes = await todo(base)
    for _ in range(2):
        await corre(base, red, V, M, FIN, tmp_path)
        assert (await deshace(base, copias(tmp_path)[-1]))[:2] == (5, 0) and await todo(base) == antes
    await base.execute("UPDATE orderflow_cobertura SET fuera = fuera + 1 WHERE ts = $1", M + 2 * MIN)   # que difieran
    await corre(base, red, V, M, FIN, tmp_path)
    puesto, (una, _, tres) = await todo(base), copias(tmp_path)
    guardado = R._escrito(tres).read_bytes()
    shutil.copy(R._escrito(una), R._escrito(tres))
    with pytest.raises(R.NoDeshace, match="la linea 1 de "):
        await deshace(base, tres)
    assert await todo(base) == puesto
    R._escrito(tres).write_bytes(guardado)
    assert (await deshace(base, tres))[:2] == (5, 0)


async def test_n1_cada_dia_cierra_el_suyo(base, tmp_path):  # noqa: F811
    from test_orderflow_repone_pg import DIAS, Ficheros, bueno, tres_dias

    await tres_dias(base, V)
    red = Ficheros({x.date().isoformat(): bueno(V, x) for x in DIAS})
    await corre(base, red, V, DIAS[1], DIAS[3] + timedelta(days=1), tmp_path)
    cs = copias(tmp_path)
    assert len(cs) == 3 and all(R._lee_escrito(c, _suma(c))[2] for c in cs)


# ------------------------------------------------------------------------------------------------ la marca de deshecha
@pytest.mark.parametrize("lleno", [False, True])
async def test_4_deshacer_deja_su_marca_para_la_lista(base, tmp_path, monkeypatch, lleno):  # noqa: F811
    """`.deshecho` se escribe despues de confirmar, con los minutos que no volvieron. Sin sitio para el, lo deshecho queda
    deshecho y se dice. Ni un ensayo ni un intento que se para lo dejan."""
    c, antes, _ = await repuesta(base, tmp_path)
    marca, f = R._deshecho(c), R._escrito(c)
    entero = f.read_text()
    await deshace(base, c, escribe=False)
    f.write_text("x" + entero)
    with pytest.raises(R.NoDeshace):
        await deshace(base, c)
    assert not marca.exists()
    f.write_text("".join(entero.splitlines(keepends=True)[:3]))
    assert (await deshace(base, c))[:2] == (3, 1) and marca.read_text() == "2\n"
    f.write_text(entero)
    if lleno:
        def no_cabe(ruta, datos):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(R, "_a_disco", no_cabe)
    n, rc, log = await deshace(base, c)
    assert (n, rc) == (2, 0) and await todo(base) == antes
    assert marca.read_text() == ("2\n" if lleno else "0\n") and ("no se pudo apuntar en" in log) == lleno
