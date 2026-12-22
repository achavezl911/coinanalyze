"""L52-R · tools/archivo/restaura.sh no deja una sesion atras: muera quien muera (el guion, su zcat, el terminal) o se pare la
entrada, el psql de la carga se va de la base en menos de 5 s y no se confirma nada. Con L52R_RONDAS=20, veinte vueltas."""

from __future__ import annotations

import asyncio
import fcntl
import os
import pty
import signal
import termios
import time
from pathlib import Path

import asyncpg
import pytest

from tests.restaura_banco import HORA, MANIFIESTO, MES, abre, fila_man, fila_oi, hasta

pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL")
TOPE = 5.0
RONDAS = range(int(os.getenv("L52R_RONDAS", "1")))
FILAS = [fila_oi(n, HORA) for n in range(2000)]
TEXTO = "".join(f + "\n" for f in FILAS)
SITIOS = {"primera": 10, "mitad": len(TEXTO) // 2, "ultima": len(TEXTO) - 3}


@pytest.fixture
async def banco(tmp_path):
    b, cierra = await abre(tmp_path, ("oi_bybit", MANIFIESTO))
    try:
        yield b
    finally:
        await cierra()


def _grupo(pgid: int) -> list[int]:
    """Los procesos vivos (ni zombis) de ese grupo."""
    out = []
    for d in Path("/proc").iterdir():
        if d.name.isdigit():
            try:
                estado, _, grupo = (d / "stat").read_text().rpartition(")")[2].split()[:3]
            except OSError:
                continue
            if int(grupo) == pgid and estado != "Z":
                out.append(int(d.name))
    return out


async def _sesiones(b) -> int:
    return await b.conn.fetchval("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                 "AND application_name = 'psql'")


async def _se_va(b, p, desde: float, tope: float = TOPE) -> float:
    """Los segundos que tardo en irse la sesion; y del grupo tampoco queda ningun proceso."""
    while await _sesiones(b):
        assert time.monotonic() - desde < tope, f"la sesion sigue en la base tras {tope} s"
        await asyncio.sleep(0.05)
    tardo = time.monotonic() - desde
    await hasta(lambda: _grupo(p.pid) == [], 5)
    return tardo


def _hijo(p, texto: str) -> int:
    return next(n for n in _grupo(p.pid) if texto in Path(f"/proc/{n}/cmdline").read_bytes().decode().replace("\0", " "))


# ---- cada muerte, en cada sitio, con la entrada parada y corriendo ----
@pytest.mark.parametrize("ronda", RONDAS)
@pytest.mark.parametrize("donde", SITIOS)
@pytest.mark.parametrize("corre", [False, True], ids=["entrada-parada", "entrada-corriendo"])
@pytest.mark.parametrize("quien", ["TERM", "KILL", "HUP", "zcat"])
async def test_muera_quien_muera_la_sesion_se_va(banco, quien, corre, donde, ronda):
    antes = await banco.huella()
    corte = SITIOS[donde] - (20_000 if corre and donde == "ultima" else 0)  # corriendo: las ultimas filas estan llegando
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS), bytes_=corte, goteo=corre)
    t0 = time.monotonic()
    if quien == "zcat":
        os.kill(int((banco.barrera / "llego").read_text()), signal.SIGKILL)
    else:
        os.kill(p.pid, getattr(signal, "SIG" + quien))  # solo el guion: ni su psql ni su zcat
    await _se_va(banco, p, t0)
    assert p.wait(5) != 0 and (banco.barrera / "out").read_text() == ""
    assert await banco.huella() == antes


@pytest.mark.parametrize("mes", [False, True])
async def test_muerto_el_guion_con_todo_entregado_y_la_base_trabajando(banco, mes):
    """El COMMIT ya esta en la tuberia de psql y la base espera un candado: no llega a ejecutarse, y la espera se corta."""
    tabla = MANIFIESTO if mes else "oi_bybit"
    f = banco.fichero(tabla, MES if mes else HORA, [fila_man(n, MES) for n in range(1, 9)] if mes else FILAS[:9])
    antes = await _con_freno(banco, tabla)
    p = await banco.lanza(f, mes=mes)
    await _frenado(banco, p)
    t0 = time.monotonic()
    os.kill(p.pid, signal.SIGKILL)
    await _se_va(banco, p, t0)  # sin soltar el candado
    await banco.conn.execute("SELECT pg_advisory_unlock(5202)")
    assert await banco.huella() == antes


async def _con_freno(banco, tabla: str) -> dict:
    await banco.conn.execute(f"""
        CREATE FUNCTION {banco.esquema}.espera() RETURNS trigger LANGUAGE plpgsql AS
          'BEGIN PERFORM pg_advisory_xact_lock(5202); RETURN NULL; END';
        CREATE TRIGGER espera AFTER INSERT ON {banco.esquema}.{tabla} FOR EACH STATEMENT EXECUTE FUNCTION {banco.esquema}.espera();
        SELECT pg_advisory_lock(5202)""")
    return await banco.huella()


async def _frenado(banco, p) -> None:
    while not await banco.conn.fetchval("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND objid = 5202 AND NOT granted"
                                          " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"):
        assert p.poll() is None, (banco.barrera / "err").read_text()
        await asyncio.sleep(0.02)


async def test_muerto_quien_vigila_no_se_confirma_y_no_asegura_lo_que_no_sabe(banco):
    antes = await _con_freno(banco, "oi_bybit")
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS[:9]))
    await _frenado(banco, p)
    t0 = time.monotonic()
    os.kill(_hijo(p, "python3 -I -c"), signal.SIGKILL)
    await _se_va(banco, p, t0)
    await banco.conn.execute("SELECT pg_advisory_unlock(5202)")
    rc, out, err = await banco.acaba(p)
    assert (rc, out) == (1, "") and "comprobar en ella si entro" in err, err
    assert await banco.huella() == antes


async def test_muerta_solo_la_sustitucion_que_espera_la_carga(banco):
    """El guion sigue vivo y diria «no se confirmo nada»: la carga no puede seguir por su cuenta y confirmar."""
    antes = await banco.huella()
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS), bytes_=SITIOS["mitad"])
    vigia = _hijo(p, "python3 -I -c")
    padre = int(Path(f"/proc/{vigia}/stat").read_text().rpartition(")")[2].split()[1])
    assert padre != p.pid
    t0 = time.monotonic()
    os.kill(padre, signal.SIGKILL)
    await _se_va(banco, p, t0)
    rc, out, _ = await banco.acaba(p)
    assert (rc, out) == (1, "") and await banco.huella() == antes


async def test_cerrado_el_terminal_la_sesion_se_va(banco):
    antes = await banco.huella()
    maestro, esclavo = pty.openpty()
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS), bytes_=SITIOS["mitad"],
                          antes=lambda: fcntl.ioctl(esclavo, termios.TIOCSCTTY, 0), pass_fds=(esclavo,))
    os.close(esclavo)
    t0 = time.monotonic()
    os.close(maestro)
    await _se_va(banco, p, t0)
    assert p.wait(5) != 0 and await banco.huella() == antes


async def test_con_nohup_cerrar_el_terminal_no_corta(banco):
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS), bytes_=SITIOS["mitad"],
                          antes=lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN))
    os.killpg(p.pid, signal.SIGHUP)
    await asyncio.sleep(1)
    banco.sigue()
    rc, out, err = await banco.acaba(p)
    assert rc == 0 and "2000 filas, 2000 nuevas" in out, err


# ---- la entrada parada sin que muera nadie ----
@pytest.mark.parametrize("donde", SITIOS)
async def test_parada_mas_de_su_limite_corta_y_lo_dice(banco, donde):
    antes = await banco.huella()
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS), bytes_=SITIOS[donde], ENTRADA_PARADA_MAX_S="2")
    t0 = time.monotonic()
    os.kill(int((banco.barrera / "llego").read_text()), signal.SIGSTOP)  # parado de verdad, no solo esperando
    tardo = await _se_va(banco, p, t0, 2 + TOPE)
    rc, out, err = await banco.acaba(p)
    assert tardo > 0.5 and (rc, out) == (1, ""), tardo
    assert "la entrada lleva mas de 2 s parada" in err and "no se confirmo nada" in err, err
    assert await banco.huella() == antes


async def test_parada_menos_de_su_limite_no_corta_ni_suma_las_pausas(banco):
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS), bytes_=SITIOS["mitad"], ENTRADA_PARADA_MAX_S="6")
    zcat = int((banco.barrera / "llego").read_text())
    await asyncio.sleep(3)
    os.kill(zcat, signal.SIGSTOP)
    await asyncio.sleep(1)
    os.kill(zcat, signal.SIGCONT)
    banco.sigue()
    rc, out, err = await banco.acaba(p)
    assert rc == 0 and "2000 filas, 2000 nuevas" in out, err


async def test_lo_que_tarda_la_base_no_es_entrada_parada(banco):
    """Otro tiene la tabla cerrada mas tiempo que el limite, con la carga llena de datos: espera, y entra entera."""
    otra = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    try:
        await otra.execute(f"BEGIN; LOCK TABLE {banco.esquema}.oi_bybit IN ACCESS EXCLUSIVE MODE")
        f = banco.fichero("oi_bybit", HORA, [fila_oi(n, HORA) for n in range(8000)])
        p = await banco.lanza(f, ENTRADA_PARADA_MAX_S="1")
        await asyncio.sleep(4)
        assert p.poll() is None, (banco.barrera / "err").read_text()
        await otra.execute("COMMIT")
        rc, out, err = await banco.acaba(p)
    finally:
        await otra.close()
    assert rc == 0 and "8000 filas, 8000 nuevas" in out, err


async def test_suspendida_con_ctrl_z_tambien_tiene_limite(banco):
    antes = await banco.huella()
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS), bytes_=SITIOS["mitad"], ENTRADA_PARADA_MAX_S="4",
                          start_new_session=False, process_group=0)  # en la sesion de quien la lanza: como desde un terminal
    t0 = time.monotonic()
    os.killpg(p.pid, signal.SIGTSTP)
    while await _sesiones(banco):
        assert time.monotonic() - t0 < 4 + TOPE, "suspendida, la sesion sigue en la base"
        await asyncio.sleep(0.05)
    os.killpg(p.pid, signal.SIGCONT)
    rc, out, err = await banco.acaba(p)
    assert (rc, out) == (1, "") and "no se confirmo nada" in err, err
    assert await banco.huella() == antes


@pytest.mark.parametrize("valor", ["0", "-1", "x", "1.5", "0120"])
async def test_un_limite_que_no_son_segundos_no_empieza(banco, valor):
    banco.env["ENTRADA_PARADA_MAX_S"] = valor
    r = banco.corre(banco.fichero("oi_bybit", HORA, FILAS[:3]))
    assert r.returncode == 2 and "ENTRADA_PARADA_MAX_S" in r.stderr and await banco.cuantas("oi_bybit") == 0


async def test_una_carga_buena_no_deja_ningun_proceso(banco):
    p = await banco.lanza(banco.fichero("oi_bybit", HORA, FILAS))
    rc, out, err = await banco.acaba(p)
    assert rc == 0 and err == "" and out == ("restaurada oi_bybit 2026-10-05T07:00:00Z v1: 2000 filas, 2000 nuevas "
                                             "(el tramo de 1 hour tenia 0 en la base y ahora 2000)\n")
    assert _grupo(p.pid) == [] and await _sesiones(banco) == 0
