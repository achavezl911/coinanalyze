"""T51, decisiones 4 y 6 · el cierre de cada vida (resultado, excursion, motivo, minutos que faltan) contra 40 vidas con el
resultado hecho a mano, y el escritor, que ni para un aviso ni deja una cifra en un registro. TODO ES INVENTADO."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from t51_apoyo import (  # noqa: F401
    MIN,
    SEG,
    SIM,
    Bot,
    T,
    c,
    cerrada,
    cierre_de,
    ctx,
    ident,
    lectura,
    ms,
    planta_las_40,
    velas_1m,
    velas_5m,
)
from test_bot_r3 import ENTORNO, _mundo, _pos

from app.bot import servicio as sv
from app.registro import cierre, escritor

BTC = SIM["BTCUSDT"]
REPO = Path(__file__).resolve().parents[1]


async def _dia(c, precio: float = 50000.0) -> None:  # noqa: F811
    await velas_1m(c, BTC, datetime(2026, 12, 15, tzinfo=UTC), 2 * 1440, precio)
    await velas_5m(c, BTC, T + 4 * 60 * MIN)


async def _apunta(bot, t: datetime) -> None:
    assert await bot.registro.pasa(t.timestamp()) == []


async def test_las_40_a_mano(c):  # noqa: F811
    vidas, bot, t = await planta_las_40(c), Bot(c), datetime(2026, 12, 17, tzinfo=UTC)
    for _ in range(9):  # 5 contextos por pasada; los cierres, en la siguiente
        await _apunta(bot, t)
    for v in vidas:
        f = await cierre_de(c, v["id"])
        assert f["motivo"] == v["motivo"], v["n"]
        assert f["duracion_min"] == pytest.approx(int(v["dura_s"]) / 60, abs=1e-4), v["n"]
        assert f["detalle"]["minutos_enteros"] == int(v["minutos_enteros"]) and f["minutos_sin_dato"] == int(v["faltan"]), v["n"]
        for k, tol in (("neto_pb", 1e-3), ("r", 2e-4), ("mae_sigmas", 1e-5), ("mfe_sigmas", 1e-5)):
            assert f[k] == (pytest.approx(float(v[k]), abs=tol) if v[k] else None), (v["n"], k)
    assert await c.fetchval("SELECT count(*) FROM operacion_cierre") == 40
    antes = await c.fetch("SELECT * FROM operacion_cierre ORDER BY 1")
    await c.execute("SET LOCAL statement_timeout = 0; UPDATE ohlcv SET high = high * 2")
    await _apunta(bot, t + MIN)  # otra pasada, con las velas ya cambiadas: ni una fila mas ni una distinta
    assert await c.fetch("SELECT * FROM operacion_cierre ORDER BY 1") == antes


async def _vida(c, ordenes, pnl, *, fin, i=None, nota=None, primera=None, t=T, precio=None, tipo="Trade"):  # noqa: F811
    i = i or ident(t)
    await cerrada(c, i, ordenes, pnl, primera=primera or lectura(t), nota=nota, tipo=tipo)
    bot = Bot(c)
    await _apunta(bot, fin + 2 * timedelta(days=1))
    await _apunta(bot, fin + 2 * timedelta(days=1))
    return await cierre_de(c, i)


async def test_cierre_en_dos_partes(c):  # noqa: F811
    await _dia(c)
    a, b = T + 20 * MIN, T + 50 * MIN
    f = await _vida(c, [("p1", 0.004, 50000, 51000, 3.5, a), ("p2", 0.006, 50000, 52000, 11.3, b)], 14.8, fin=b)
    # nominal 500 -> 296 pb; lo que se perdia en el stop: 0,01 x 1000 + 0,055 % de 500 y de 490 = 10,5445
    assert (f["neto_pb"], f["r"], f["cerrada"], f["duracion_min"], f["motivo"]) == (296.0, 1.4036, b, 50.0, "objetivo")
    assert (f["detalle"]["parciales"], f["detalle"]["ampliada"], f["detalle"]["nominal_usd"]) == (1, False, 500.0)


async def test_posicion_ampliada(c):  # noqa: F811
    """Entro con 0,01 a 50000 y acabo con 0,03 a 50500 de media: el importe va contra lo que se movio, R contra el plan."""
    await _dia(c)
    await c.execute("UPDATE ohlcv SET high = 50800, low = 49900 WHERE symbol = $1 AND interval = '1min' AND ts = $2", BTC, T.replace(minute=50, second=0))
    fin = T + 60 * MIN
    f = await _vida(c, [("a1", 0.03, 50500, 49900, -20.0, fin)], -20.0, fin=fin)
    assert f["neto_pb"] == pytest.approx(-20 / 1515 * 1e4, abs=1e-3) and f["r"] == -1.8967
    assert f["detalle"]["ampliada"] is True and f["detalle"]["entrada_media"] == 50500
    assert f["mae_sigmas"] == pytest.approx(600 / 50500 * 100 / 2, abs=1e-5) and f["mfe_sigmas"] == pytest.approx(300 / 50500 * 100 / 2, abs=1e-5)


async def test_posicion_dada_la_vuelta(c):  # noqa: F811
    """El largo se cierra y el corto abre en el mismo instante: dos vidas, cada una con su tramo y su signo."""
    await _dia(c)
    giro, fin = T + 30 * MIN, T + 60 * MIN  # 11:07:05 y 11:37:05
    for hora, alto in ((T.replace(hour=10, minute=50, second=0), 50500.0), (T.replace(hour=11, minute=20, second=0), 50250.0)):
        await c.execute("UPDATE ohlcv SET high = $3 WHERE symbol = $1 AND interval = '1min' AND ts = $2", BTC, hora, alto)
    largo, corto = ident(T), ident(giro, lado="Sell")
    a = await _vida(c, [("g1", 0.01, 50000, 50400, 3.4, giro)], 3.4, fin=giro, i=largo)
    b = await _vida(c, [("g2", 0.01, 50400, 50000, 3.4, fin)], 3.4, fin=fin, i=corto, t=giro,
                    primera=lectura(giro, lado=-1, entrada=50400.0, stop=51000.0, objetivo=None))
    assert (a["mfe_sigmas"], a["mae_sigmas"]) == (0.5, 0.0)  # +100 pb con sigma 2 %; el pico del corto no es suyo
    assert b["mae_sigmas"] == 0.0 and b["mfe_sigmas"] == pytest.approx(400 / 50400 * 100 / 2, abs=1e-5)
    assert a["detalle"]["minutos_enteros"] == b["detalle"]["minutos_enteros"] == 29 and a["cerrada"] == giro
    assert (await ctx(c, corto))["stop_sigmas"]["valor"] == pytest.approx(600 / 50400 * 100 / 2, abs=1e-3)


async def test_pasa_por_el_cambio_de_dia(c):  # noqa: F811
    """De las 23:50:05 a las 00:20:05: el tramo se mide seguido, y la hora en que se abrio es la del dia de antes."""
    abre = datetime(2026, 12, 15, 23, 50, 5, tzinfo=UTC)
    await velas_1m(c, BTC, abre.replace(hour=21, second=0), 400, 50000.0)
    await velas_5m(c, BTC, abre)
    await c.execute("UPDATE ohlcv SET low = 49500 WHERE symbol = $1 AND interval = '1min' AND ts = '2026-12-16T00:10Z'", BTC)
    fin = abre + 30 * MIN
    f = await _vida(c, [("d1", 0.01, 50000, 50000, -0.55, fin)], -0.55, fin=fin, t=abre)
    assert (f["neto_pb"], f["duracion_min"], f["mae_sigmas"], f["detalle"]["minutos_enteros"]) == (-11.0, 30.0, 0.5, 29)
    assert (f["detalle"]["control"]["hora"], f["detalle"]["control"]["n"]) == ("2026-12-15T23:00:00.000Z", 12)


async def test_dos_vidas_de_la_misma_moneda_en_un_minuto(c):  # noqa: F811
    """Abre y cierra en 20 s, y 15 s despues otra: cada una con lo suyo. En la primera no cabe un minuto entero: no hay MAE."""
    await _dia(c)
    t2 = T + 35 * SEG
    a = await _vida(c, [("m1", 0.01, 50000, 50100, 0.45, T + 20 * SEG)], 0.45, fin=T + 20 * SEG)
    b = await _vida(c, [("m2", 0.01, 50000, 49900, -1.55, t2 + 10 * MIN)], -1.55, fin=t2 + 10 * MIN, t=t2, i=ident(t2))
    assert (a["neto_pb"], a["mae_sigmas"], a["detalle"]["sin"]["mae"]) == (9.0, None, "no cabe ningún minuto entero entre abrir y cerrar")
    assert (b["neto_pb"], b["mae_sigmas"], b["detalle"]["minutos_enteros"]) == (-31.0, 0.0, 9)


async def test_el_control_son_las_12_marcas_de_su_hora(c):  # noqa: F811
    """El precio sube un 1 % a las 11:00. En 10 min lo cogen las marcas de 10:50 y 10:55: 2 de 12 -> 200/12 - 11 pb."""
    await _dia(c)
    await c.execute("UPDATE ohlcv SET open = 50500, high = 50500, close = 50500, low = 50500 WHERE symbol = $1 AND interval = '1min'"
                    " AND ts >= '2026-12-15T11:00Z'", BTC)
    fin = T + 10 * MIN
    f = await _vida(c, [("k1", 0.01, 50000, 50000, -0.55, fin)], -0.55, fin=fin)
    assert (f["detalle"]["control"]["n"], f["detalle"]["control"]["minutos"], f["detalle"]["control"]["neto_pb"]) == (12, 10, 5.6667)
    g = await _vida(c, [("k2", 0.01, 50000, 50000, -0.55, fin)], -0.55, fin=fin, i=ident(lado="Sell"), primera=lectura(lado=-1, stop=51000.0))
    assert g["detalle"]["control"]["neto_pb"] == -27.6667


async def test_espera_a_su_hora_y_a_las_velas(c):  # noqa: F811
    """Su ultima marca (10:55 + 10 min) entra con la vela de las 11:05: se escribe a las 11:07:30 y ni un segundo antes. Si
    faltan velas, 24 h justas por si se reponen; luego, «al menos» y cuantas faltan."""
    await _dia(c)
    fin, bot = T + 10 * MIN, Bot(c)
    await cerrada(c, ident(), [("e1", 0.01, 50000, 50000, -0.55, fin)], -0.55, primera=lectura())
    await cerrada(c, ident(lado="Sell"), [("e2", 0.01, 50000, 50000, -0.55, fin)], -0.55, primera=lectura(lado=-1))
    limite = T.replace(hour=11, minute=7, second=30)
    for t, hay in ((limite - 2 * SEG, 0), (limite - SEG, 0), (limite, 2)):
        await _apunta(bot, t)
        assert await c.fetchval("SELECT count(*) FROM operacion_cierre") == hay
    otra = ident(T + SEG)
    await cerrada(c, otra, [("e3", 0.01, 50000, 50000, -0.55, fin)], -0.55, primera=lectura())
    await c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts >= '2026-12-15T10:40Z' AND ts < '2026-12-15T10:43Z'")
    for t, hay in ((limite, 2), (limite + MIN, 2), (fin + timedelta(days=1) - SEG, 2), (fin + timedelta(days=1), 3)):
        await _apunta(bot, t)
        assert await c.fetchval("SELECT count(*) FROM operacion_cierre") == hay
    f = await cierre_de(c, otra)
    assert (f["minutos_sin_dato"], f["detalle"]["al_menos"], f["detalle"]["minutos_enteros"]) == (3, True, 9)


async def test_lo_que_no_se_sabe_se_dice(c):  # noqa: F811
    await _dia(c)
    fin = T + 10 * MIN
    f = await _vida(c, [("s1", 0.01, 50000, 50000, 1.0, fin)], None, fin=fin, nota="dos vidas y una sola fila")
    assert (f["neto_pb"], f["r"]) == (None, None) and "no permite separar" in f["detalle"]["sin"]["neto_pb"] and f["detalle"]["nota"]
    g = await _vida(c, [], 1.0, fin=fin, i=ident(lado="Sell"), primera=lectura(lado=-1))
    assert (g["cerrada"], g["neto_pb"], g["motivo"]) == (None, None, "sin_dato") and "closed-pnl" in g["detalle"]["sin"]["cierre"]
    h = await _vida(c, [("s2", 0.01, 50000, 49000, -10.5, fin)], -10.5, fin=fin, i=ident(T + SEG), t=T + SEG, primera=lectura(T + SEG, stop=None))
    assert (h["neto_pb"], h["r"], h["detalle"]["sin"]["r"]) == (-210.0, None, "sin stop puesto al abrir")
    liquida = await _vida(c, [("s3", 0.01, 50000, 49000, -10.5, fin)], -10.5, fin=fin, i=ident(T + 2 * SEG), t=T + 2 * SEG, tipo="BustTrade")
    assert liquida["motivo"] == "liquidacion"


def test_como_salio_en_el_borde():
    s = cierre.como_salio
    assert [s(1, ["Trade"], x, 49000.0, 52000.0) for x in (48000.0, 49049.0, 49049.01, 51947.99, 51948.0)] == ["stop", "stop", "otro", "otro", "objetivo"]
    assert [s(-1, ["Trade"], x, 51000.0, 48000.0) for x in (50949.0, 50948.99, 48048.01, 48048.0)] == ["stop", "otro", "otro", "objetivo"]
    assert s(1, ["Trade"], None, 1.0, 2.0) == "sin_dato" and s(1, ["Trade"], 50000.0, None, None) == "otro"


# --------------------------------------------------------------------- el escritor: ni estorba ni cuenta nada
def _cifras(vidas: list[dict]) -> set[str]:
    out = set()
    for v in vidas:
        for k in ("entrada", "stop", "objetivo", "alto", "bajo", "neto_pb"):
            out.add(v[k])
        out |= {x for s in v["salidas"].split(";") for x in s.split("@")}
    formas = {x for y in out if y for x in (y, y.rstrip("0").rstrip("."), str(float(y)))}
    return {x for x in formas if len(x.replace(".", "").replace("-", "")) >= 4 and not x.startswith("20")}


async def test_ni_un_precio_en_lo_que_se_dice_ni_en_los_registros(c, caplog, capfd, monkeypatch):  # noqa: F811
    """Con todo bien y con cada fallo provocado (la base rechaza la fila, la consulta rompe, el contrato no pasa): en lo que
    sale por el bot, el registro y la consola, 0 cifras de las vidas."""
    caplog.set_level(logging.DEBUG)
    vidas = await planta_las_40(c)
    t, bot = datetime(2026, 12, 17, tzinfo=UTC).timestamp(), sv.Bot(ENTORNO, c, None)
    monkeypatch.setattr(escritor.time, "time", lambda: t)
    de_verdad = cierre.como_salio
    monkeypatch.setattr(cierre, "como_salio", lambda *a: "49123.5 raro")  # la base: «Failing row contains (...)»
    await bot.registro.tic()
    await bot.registro.tic()
    assert "1 sin apuntar" not in str(bot.estado["errores"]) and "CheckViolationError" in str(bot.estado["errores"])
    monkeypatch.setattr(cierre, "como_salio", de_verdad)
    monkeypatch.setattr(escritor.contexto, "faltas", lambda d, a: [f"precio {d['precio']['valor']}"])
    await bot.registro.tic()
    monkeypatch.setattr(cierre, "recorrido", lambda *a: 1 / 0)
    t += 7200
    await bot.registro.tic()
    monkeypatch.undo()
    monkeypatch.setattr(escritor.time, "time", lambda: t + 90000)
    for _ in range(9):
        await bot.registro.tic()
    assert await c.fetchval("SELECT count(*) FROM operacion_cierre") == 40
    salida = capfd.readouterr()
    todo = "\n".join([caplog.text, salida.out, salida.err, str(bot.estado["errores"]), str(bot.partes if hasattr(bot, "partes") else "")])
    assert "sin apuntar" in caplog.text and "Failing row" not in todo
    cifras = _cifras(vidas)
    assert len(cifras) > 60
    assert [x for x in cifras if re.search(rf"(?<![\d.]){re.escape(x)}(?![\d.])", todo)] == []
    assert re.findall(r"(?:BTC|ETH|SOL)USDT", todo) == []


class _Vacia:
    """Una base que lo acepta todo y no tiene nada."""

    async def fetch(self, *a):
        return []

    async def fetchval(self, *a):
        return None

    execute = fetchrow = fetchval


class _Cuelga:
    """Una base que no contesta nunca."""

    def transaction(self):
        return self

    async def __aenter__(self):
        await asyncio.sleep(3600)

    async def __aexit__(self, *a):
        return False


async def test_si_el_registro_se_cuelga_o_falla_los_demas_bucles_siguen(monkeypatch, tmp_path):
    """En el Bot de verdad: el registro va en su bucle, con su tope. Colgado o roto, la lectura de ordenes y los avisos siguen."""
    vueltas = {"otros": 0, "registro": 0}

    async def cuenta_otro():
        vueltas["otros"] += 1

    monkeypatch.setattr(escritor, "TOPE_S", 0.05)
    bot = sv.Bot(ENTORNO | {"BOT_INFORMES": str(tmp_path)}, _Cuelga(), None)
    for n in ("tic_minuto", "tic_bybit", "tic_telegram", "tic_estructura", "tic_reintentos", "tic_liquidaciones", "tic_seguimiento"):
        monkeypatch.setattr(bot, n, cuenta_otro)
    de_verdad = asyncio.sleep

    async def cada(nombre, periodo, fn):  # el bucle del bot sin sus esperas
        for _ in range(4):
            await fn()
            vueltas["registro"] += nombre == "registro"
            await de_verdad(0)
        if nombre != "registro":
            assert vueltas["registro"] < 4  # nadie lo espero

    monkeypatch.setattr(bot, "cada", cada)

    async def nada(*a, **k):
        return None

    for n in ("carga", "manda", "evento", "salud"):
        monkeypatch.setattr(bot, n, nada)
    monkeypatch.setattr(bot, "texto_salud", lambda *a: "")
    await asyncio.wait_for(bot.corre(), 5)
    assert vueltas == {"otros": 28, "registro": 4}
    e = bot.estado["errores"][f"REGISTRO {escritor.OP}"]
    assert e["texto"] == "1 sin apuntar: TimeoutError" and e["resuelto"] is None


async def test_el_registro_roto_no_cambia_lo_que_lee_y_avisa_el_bot(monkeypatch, tmp_path):
    """La misma pasada de ordenes con el registro sano y con uno que rompe: mismas llamadas, mismos mensajes, misma pos."""
    async def una(roto: bool):
        cuenta: dict = {}
        monkeypatch.setattr(sv.time, "time", lambda: ms(T) / 1000)
        bot = sv.Bot(ENTORNO | {"BOT_INFORMES": str(tmp_path)}, _Vacia(), _mundo([[_pos(50000.0, ms(T) - 5000)]], [], cuenta))
        dicho = []

        async def manda(texto, *a, **k):
            dicho.append(texto)
            return True

        monkeypatch.setattr(bot, "manda", manda)
        if roto:
            async def rompe(t):
                raise ValueError("la fila decia 50000.0")

            monkeypatch.setattr(bot.registro, "pasa", rompe)
            await bot.registro.tic()
            assert bot.estado["errores"][f"REGISTRO {escritor.OP}"]["texto"] == "1 sin apuntar: ValueError"
        antes = {k: dict(v) for k, v in bot.pos.items()}
        await bot.tic_bybit()
        for x in list(getattr(bot, "tareas", [])):
            x.cancel()
        assert antes == {}
        return sorted(bot.pos), dicho, {k: v for k, v in cuenta.items() if k == "list"}

    assert await una(False) == await una(True)


def test_nadie_mas_toca_las_dos_tablas():
    """Ni la IA, ni el envoltorio que se le manda, ni el archivo que sale de la maquina, ni otra ruta las nombran."""
    suyos = {"app/registro/escritor.py", "app/registro/analitica.py", "app/registro/cierre.py", "app/registro/contexto.py",
             "app/rutas/registro.py", "app/registro/__init__.py"}
    nombran = {str(p.relative_to(REPO)) for d in ("app", "tools", "scripts") for p in (REPO / d).rglob("*")
               if p.is_file() and p.suffix in (".py", ".sh", ".sql", ".tsv", ".json", ".js")
               and re.search(r"operacion_(contexto|cierre)", p.read_text(encoding="utf-8", errors="ignore"))}
    assert nombran <= suyos, nombran - suyos


@pytest.mark.parametrize("sin_la_guarda", [False, True])
async def test_el_rol_de_lectura_no_ve_ni_una_columna(c, sin_la_guarda):  # noqa: F811
    """El bloque ROL LECTURA del esquema sobre un rol que ya existe en todo Postgres, dentro de la transaccion: corre tambien
    donde no se pueden crear roles. El 42501 de verdad, en tests/test_rol_lectura.py. Fallo plantado: sin sus dos lineas, se ven."""
    esquema = (REPO / "sql" / "schema.sql").read_text(encoding="utf-8")
    bloque = re.search(r"-- ROL LECTURA >>>\n.*?-- <<< ROL LECTURA", esquema, re.S)[0]
    if sin_la_guarda:
        bloque, n = re.subn(r',\n +"operacion_contexto": \[\],\n +"operacion_cierre": +\[\]', "", bloque)
        assert n == 1
    await c.execute("SET LOCAL coinalyze.rol_lectura = 'pg_monitor'")
    await c.execute(bloque)
    ve = {t: await c.fetchval("SELECT has_any_column_privilege('pg_monitor', $1::text, 'SELECT')", t)
          for t in ("operacion_contexto", "operacion_cierre", "bot_operacion", "ohlcv")}
    assert ve == {"operacion_contexto": sin_la_guarda, "operacion_cierre": sin_la_guarda, "bot_operacion": True, "ohlcv": True}
