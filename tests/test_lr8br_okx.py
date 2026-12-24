"""LR8-B-R · OKX se repone de sus ficheros diarios tal como los publica: tamanos con exponente y con ruido, sin API, por la misma puerta
que las demas bolsas; y orderflow_bordes compara sus minutos por volumen. Contra Postgres de verdad.

Las filas con exponente y con ruido de aqui son de los ficheros reales de BTC-USDT, ETH-USDT y SOL-USDT del 2026-12-05."""
from __future__ import annotations

import contextlib
import io
import json
import zipfile
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from test_lr2_copia import base  # noqa: F401 -- base es una fixture
from test_lr8b_okx import (
    FALTAN,
    INST,
    OKX,
    SIGUE,
    TODOS,
    celdas,
    corre,
    corte,
    dia_de,
    oido,
    red_de,
    sueltas,
    un_csv,
    un_zip,
)
from test_orderflow_repone_pg import MIN, M, R, bd, dsn, hueco, ms  # noqa: F401 -- bd y dsn son fixtures


# ---------------------------------------------------------------------------------------------------- 1. los tamanos
@pytest.mark.parametrize(("texto", "vale"), [
    ("1e-05", "0.00001"), ("0.012069999999999999", "0.01207"), ("2.1e-07", "0.00000021"), ("1.5E+2", "150"), ("0.5", "0.5"), ("7", "7"),
    ("0.00000001", "0.00000001"), ("1e-08", "0.00000001"),
    ("0.010000000001", "0.01"), ("0.009999999999", "0.01"),                                     # a 1e-12 justos: ruido
    ("0.0100000000011", None), ("0.0099999999989", None), ("0.010000004", None), ("4e-09", None), ("9e-13", None),
    ("0", None), ("0.0", None), ("0e-05", None), ("-1", None), ("-1e-05", None), ("", None), ("1e", None), ("1e-", None), ("0.", None),
    (".5", None), ("nan", None), ("inf", None), ("1e25", None), ("1e-400", None), ("1,5", None), ("٣", None), (" 1", None)])
def test_1_el_tamano_de_una_fila(texto, vale):
    if vale is None:
        with pytest.raises(ValueError, match="tamano"):
            R._tamano_okx(texto)
    else:
        assert R._tamano_okx(texto) == D(vale)


def _csv_con(k: int, tamano: str, px: str | None = None) -> zipfile.ZipFile:
    """El fichero de un dia de okx_spot, con ese tamano (y ese precio) en su fila `k`."""
    cab, *f = un_csv(sueltas("okx_spot", TODOS), dia_de(M), INST["okx_spot"]).splitlines()
    c = f[k - 1].split(",")
    c[4], c[3] = tamano, c[3] if px is None else px
    return zipfile.ZipFile(io.BytesIO(un_zip("\n".join([cab, *f[:k - 1], ",".join(c), *f[k:]]) + "\n")))


@pytest.mark.parametrize(("tamano", "px"), [("0", None), ("-0.5", None), ("", None), ("1e-", None), ("0.0100000000011", None),
                                            ("1", "0"), ("1", "1e5"), ("1", "")])
def test_1_una_fila_rara_rechaza_el_fichero_y_dice_cual(tamano, px):
    with pytest.raises(ValueError, match=r"no se entiende .*, fila 9$"):
        R._valida_okx(_csv_con(9, tamano, px), INST["okx_spot"], date.fromisoformat(dia_de(M)))


def _como_okx(sz: str, i: int) -> str:
    """El mismo tamano como lo escribiria OKX: en exponente, o con el ruido de un flotante."""
    return f"{D(sz):.6e}" if i % 2 else f"{D(sz) - D('1e-13') * (i % 5)}"


@pytest.mark.parametrize("venue", OKX)
async def test_1_con_exponente_y_con_ruido_las_celdas_son_las_mismas(base, tmp_path, venue):  # noqa: F811
    await corte(base, venue)
    vivo, filas = await celdas(base, venue, TODOS[0]), sueltas(venue, TODOS)
    for i, x in enumerate(filas):
        x["sz"] = _como_okx(x["sz"], i)
    inf, _ = await corre(base, red_de(venue, filas), venue, tmp_path)
    assert inf["cuenta"]["hechos"] == 4 and R.codigo(inf) == 0
    assert [await celdas(base, venue, t) for t in FALTAN] == [vivo] * 4


# ------------------------------------------------------------------------------------------------ 2. el ritmo
def test_2_de_una_peticion_a_okx_a_la_siguiente_pasan_dos_segundos(monkeypatch):
    """La direccion con que se sale es la de la captura en vivo. Las dos clases de peticion, y la que no encuentra nada tambien cuenta."""
    reloj, pedidas, inst = [100.0], [], INST["okx_spot"]
    monkeypatch.setattr(R.time, "monotonic", lambda: reloj[0])
    monkeypatch.setattr(R.time, "sleep", lambda s: reloj.__setitem__(0, reloj[0] + s))

    class Red:
        def baja_md5(self, url, sitio):
            pedidas.append(reloj[0])

        def primera(self, url):
            pedidas.append(reloj[0])

    with contextlib.closing(R.DiasOkx(M + timedelta(days=3))) as dias:
        for _ in range(2):
            with pytest.raises(R.Pendiente, match="sin publicar"):
                dias._baja(Red(), "BTC", inst, M.date())
            assert dias._primera(Red(), inst, M.date()) is None
    assert pedidas == [100.0 + 2 * i for i in range(4)]


# ------------------------------------------------------------------------------------------------ 4. la misma puerta que las demas
def quita(red, clave, *cuales) -> None:
    """Fuera del fichero esas filas: las que cumplen (hora en ms, trade_id)."""
    cab, *f = zipfile.ZipFile(io.BytesIO(red.dias[clave])).read("x.csv").decode().splitlines()
    red.dias[clave] = un_zip("\n".join([cab, *(x for x in f if not any(c(int(x.split(",")[5]), int(x.split(",")[1])) for c in cuales))]) + "\n")


SALTOS = {                                                        # que ejecuciones faltan -> que minutos del hueco no se escriben
    "una de en medio": (lambda t, i: t == ms(FALTAN[1], 1000), [1]),
    "la ultima de un minuto": (lambda t, i: t == ms(FALTAN[1], 2000), [1, 2]),
    "la primera de un minuto": (lambda t, i: t == ms(FALTAN[2]), [1, 2]),
    "un minuto entero": (lambda t, i: ms(FALTAN[1]) <= t < ms(FALTAN[2]), [0, 1, 2]),
    "una del que sigue al hueco": (lambda t, i: t == ms(SIGUE, 1000), [3]),
    "una de uno del contraste": (lambda t, i: t == ms(TODOS[1], 1000), []),
    "una de lejos": (lambda t, i: t == ms(TODOS[0] - 120 * MIN), [])}


@pytest.mark.parametrize("escribe", [True, False])
@pytest.mark.parametrize("como", SALTOS)
async def test_4_un_salto_cuesta_sus_minutos_y_no_el_dia(base, tmp_path, como, escribe):  # noqa: F811
    v, (falta, cuales) = "okx_swap", SALTOS[como]
    await corte(base, v)
    vivo = await celdas(base, v, TODOS[0])
    red = red_de(v, sueltas(v, TODOS))
    quita(red, (INST[v], dia_de(M)), falta)
    inf, log = await corre(base, red, v, tmp_path, escribe=escribe)
    bien = [t for i, t in enumerate(FALTAN) if i not in cuales]
    assert inf["cuenta"]["hechos" if escribe else "por_escribir"] == len(bien) and inf["cuenta"]["pendientes"] == len(cuales)
    assert R.codigo(inf) == (2 if cuales else 0) and "tras la operacion" in log, log
    if escribe:
        assert [x["ts"] for x in inf["minutos"]] == [t.isoformat() for t in bien]
        assert [await celdas(base, v, t) for t in bien] == [vivo] * len(bien)
        # HUE-1: abiertos, solo los minutos que no se escribieron; antes, el hueco entero
        fs = await base.fetch("SELECT status, start_ts, end_ts FROM data_gap")
        assert {t for f in fs if f["status"] == "unrecoverable" for t in R.minutos_de(f)} == {FALTAN[i] for i in cuales}


@pytest.mark.parametrize("como", ["principio", "principio con el de la vispera corto", "principio sin el de la vispera", "final",
                                  "final con el siguiente empezado tarde", "final sin el siguiente"])
async def test_4_en_el_borde_del_dia_el_numero_sigue_al_del_fichero_de_al_lado(base, tmp_path, monkeypatch, como):  # noqa: F811
    """El primer minuto de un dia de OKX (16:00Z) y el ultimo: una operacion de menos en el de al lado, y ese minuto espera."""
    monkeypatch.setattr(R, "PAUSA_OKX_S", 0)
    v, h = "okx_spot", M.replace(hour=16)
    m = h if como.startswith("principio") else h - MIN
    previos, antes, luego = [m - i * MIN for i in range(6, 1, -1)], (INST[v], dia_de(h - MIN)), (INST[v], dia_de(h))
    for t in [*previos, m - MIN, m + MIN]:
        await oido(base, v, t)
    await hueco(base, v, m, m + MIN)
    red = red_de(v, sueltas(v, [h + i * MIN for i in range(-7, 4)]))
    if "corto" in como:
        quita(red, antes, lambda t, i: t == ms(h - MIN, 2000))
    elif "tarde" in como:
        quita(red, luego, lambda t, i: t == ms(h))
    elif "sin el" in como:
        del red.dias[antes if como.startswith("principio") else luego]
    inf, log = await corre(base, red, v, tmp_path, desde=h - timedelta(hours=1), hasta=h + timedelta(hours=1))
    assert (inf["cuenta"]["hechos"], R.codigo(inf)) == ((1, 0) if como in ("principio", "final") else (0, 2)), log
    if "sin el" in como and como.startswith("final"):
        assert "no se pudo leer" in log


# ------------------------------------------------------------------------------------------------ 6. una marca por minuto
async def test_6_un_minuto_con_dos_marcas_se_resta_una_vez(base):  # noqa: F811
    """Dos huecos que se pisan, cada uno con su marca. Vale la que dice que se oyo menos, y el minuto sale una vez."""

    from app import orderflow as OF
    from app import orderflow_lectura as OL
    for a, b, seg, ops in ((M, M + 2 * MIN, 30, 5), (M + MIN, M + 3 * MIN, 12, 2)):
        ya = await base.fetchval("SELECT coalesce(max(id), 0) FROM data_gap")
        await hueco(base, "okx_swap", a, b)
        marca = json.dumps({"repone": {"cuenta_ajena": [[a.isoformat(), b.isoformat(), seg, ops, "7"]]}})
        await base.execute("UPDATE data_gap SET recovery_metadata = $2::jsonb WHERE id > $1", ya, marca)
    espera = [(M, 30, 5), (M + MIN, 12, 2), (M + 2 * MIN, 12, 2)]
    a, b = M - MIN, M + 9 * MIN
    todas = await base.fetch(OF.AJENOS.format(symbol="$1", desde="$2", hasta="$3"), "BTC", a, b)
    assert sorted((f["ts"], f["segundos"], f["operaciones"]) for f in todas) == espera
    for venues, sale in ((["okx_swap"], espera), (["okx_spot"], [])):
        suyas = await base.fetch(OL.AJENOS_SQL, "BTC", venues, a, b)
        assert sorted((f["ts"], f["segundos"], f["operaciones"]) for f in suyas) == sale
