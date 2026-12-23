"""VIG-1-R (decisiones 1 y 2): el aviso de la fuente que calla, con el rol que el bot tiene DE VERDAD. Un Postgres desechable
(tests/cluster_propio.py) con el rol "coinalyze-ai", el esquema aplicado por su dueno y la pasada entera del vigia conectada como
ese rol, con cada una de las 16 combinaciones de los cuatro permisos."""

from __future__ import annotations

import asyncio
import itertools
import json
import pathlib
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
import pytest
from cluster_propio import cluster  # noqa: F401 - la fixture

from app.bot import informativas as inf
from app.bot import servicio as sv
from app.bot import vigia

ESQUEMA = (pathlib.Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
ROL = "coinalyze-ai"
LATIDO = "pipeline_heartbeat"
DE = {"orderflow": "orderflow_cobertura", "libro": "libro_cobertura", "derivados": "derivados_vivo", "derivados:trimestrales": "derivados_vivo"}
TABLAS = (LATIDO, "orderflow_cobertura", "libro_cobertura", "derivados_vivo")
COMBINACIONES = [c for n in range(5) for c in itertools.combinations(TABLAS, n)]


@pytest.fixture(scope="module")
def bases(cluster):  # noqa: F811
    """La base con el esquema puesto por su dueno (no superusuario) con el rol del bot ya creado, como el despliegue."""
    async def crea() -> None:
        adm = await asyncpg.connect(cluster.dsn())
        try:
            await adm.execute(f'CREATE ROLE "{ROL}" LOGIN; CREATE ROLE dueno NOLOGIN')
            await adm.execute("CREATE DATABASE vigilada OWNER dueno TEMPLATE template0")
        finally:
            await adm.close()
        c = await asyncpg.connect(cluster.dsn("vigilada"))
        try:
            await c.execute("SET ROLE dueno")
            await c.execute(ESQUEMA)
            await c.execute("RESET ROLE")
            # lo que el operador ya dio a mano en 140 (sql/schema.sql: «los GRANT los da el operador»)
            await c.execute(f'GRANT SELECT, INSERT, UPDATE ON bot_estado TO "{ROL}"; GRANT SELECT, INSERT ON bot_evento TO "{ROL}";'
                            f' GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO "{ROL}"')
        finally:
            await c.close()

    asyncio.run(crea())
    return cluster.dsn("vigilada"), cluster.dsn("vigilada", ROL)


@pytest.fixture
async def adm(bases):
    c = await asyncpg.connect(bases[0])
    try:
        yield c
    finally:
        await c.close()


async def test_el_esquema_da_las_cuatro_y_solo_de_lectura(adm):
    tiene = {(t, p): await adm.fetchval("SELECT has_table_privilege($1, $2, $3)", ROL, t, p)
             for t in TABLAS for p in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")}
    assert tiene == {(t, p): p == "SELECT" for t, p in tiene}


async def _permisos(adm, dadas) -> None:
    await adm.execute(f'REVOKE ALL ON {", ".join(TABLAS)} FROM "{ROL}"')
    if dadas:
        await adm.execute(f'GRANT SELECT ON {", ".join(dadas)} TO "{ROL}"')


async def _planta(adm, ahora: datetime) -> None:
    """Dos bolsas. El libro entero, muerto hace 45 min; los derivados (los dos), hace 75; la cinta, bien. Los latidos paran con ellos."""
    base = ahora.replace(second=0, microsecond=0)
    await adm.execute(f"DELETE FROM bot_estado; TRUNCATE {', '.join(TABLAS)}")
    for tabla, cuenta, muerta in (("orderflow_cobertura", "operaciones", 0), ("libro_cobertura", "fotos", 45)):
        await adm.execute(f"INSERT INTO {tabla} (ts, venue, symbol, segundos, {cuenta}) SELECT t, v, s, 60, 9"
                          " FROM generate_series($1::timestamptz - interval '3 hours', $1::timestamptz - interval '2 minutes', '1 minute') t,"
                          " unnest(ARRAY['binance_usdm', 'bybit_linear']) v, unnest(ARRAY['BTC', 'ETH']) s WHERE t < $2",
                          base, base - timedelta(minutes=muerta))
    await adm.execute("INSERT INTO derivados_vivo (ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, funding_proximo)"
                      " SELECT t, t, v, s, 1, 1, 1, 1, CASE WHEN length(s) = 3 THEN 0 END, CASE WHEN length(s) = 3 THEN t END"
                      " FROM generate_series($1::timestamptz - interval '3 hours', $1::timestamptz - interval '75 minutes', '1 minute') t,"
                      " (VALUES ('binance_usdm', 'BTC'), ('bybit_linear', 'BTC'), ('binance_usdm', 'BTCUSDT_991225')) x (v, s)", base)
    await adm.executemany("INSERT INTO pipeline_heartbeat (service, updated_at, status) VALUES ($1, $2, 'ok')", [
        ("orderflow", ahora), ("libro", ahora - timedelta(minutes=45)), ("derivados", ahora - timedelta(minutes=75)),
        ("derivados:trimestrales", ahora - timedelta(minutes=75))])


async def _pasada(dsn: str, carpeta: pathlib.Path, t: datetime) -> tuple[dict, list[str]]:
    enviados: list[str] = []

    def responde(r):
        enviados.append(json.loads(r.content)["text"])
        return httpx.Response(200, json={"ok": True})

    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(carpeta)}
    async with httpx.AsyncClient(transport=httpx.MockTransport(responde)) as http:
        p = await vigia.pasada(e, http, {"ActiveState": "active"}, lambda: asyncpg.connect(dsn), carpeta / "estado.json", t,
                               disco_libre=10**12, fuentes=True)
    return p, [x for x in enviados if "FUENTES" in x]


def _texto(mal: dict) -> str:
    s = {"bybit": {"activo": False, "error": "x"}, "validacion": None, "fuentes": {"libro": 5.0, "orderflow": 3.0}, "datos": "sin dato",
         "alertas_24h": {}, "errores": {}, "arranque": "2026-12-22T00:00:00Z", "latido": "2026-12-22T00:00:00Z", "gasto_hoy": 0.0,
         "gasto_ayer": 0.0, "tope": 3.0, "ultima_alerta": "ninguna", "telegram": "x", "informe": "x", "fuentes_mal": mal}
    b = sv.Bot.__new__(sv.Bot)
    b.esfuerzo, b.cargado = "x", True
    b.texto_estructura = b.texto_seguimiento = lambda: ""
    return b.texto_salud(s, "ESTADO")


@pytest.mark.parametrize("dadas", COMBINACIONES, ids=lambda c: "+".join(t.split("_")[0] for t in c) or "ninguna")
async def test_las_16_combinaciones(bases, adm, tmp_path, monkeypatch, capsys, dadas):
    """Cada fuente muerta se dice si se puede leer su tabla O su latido; la que ninguna de las dos, en /estado; nada tumba nada."""
    monkeypatch.setattr(vigia, "_systemctl_show", lambda *_a: None)
    monkeypatch.setattr(vigia, "DESPLIEGUE", tmp_path / "no")
    ahora = (await adm.fetchval("SELECT now()")).astimezone(UTC).replace(hour=12, minute=0, second=30, microsecond=0)
    await _planta(adm, ahora)
    await _permisos(adm, dadas)
    se_ve = {s: LATIDO in dadas or t in dadas for s, t in DE.items()}

    p, avisos = await _pasada(bases[1], tmp_path, ahora)
    toca = {s for s in ("libro", "derivados", "derivados:trimestrales") if se_ve[s]}
    assert len(avisos) == bool(toca), avisos
    lineas = [x for a in avisos for x in a.splitlines() if x.startswith("- ")]
    nombres = " ".join(x[2:].partition(": sin lectura")[0].replace(",", "") for x in lineas).split()
    dichas = {x for x in nombres if x in DE}
    assert dichas == toca, (dadas, lineas)
    assert ("libro binance_usdm, libro bybit_linear" in " ".join(lineas)) is ("libro_cobertura" in dadas)  # por bolsas, si hay filas
    # ni se repite ni molesta a los demas avisos, y el diario dice que tabla falta
    p2, otra = await _pasada(bases[1], tmp_path, ahora + timedelta(minutes=5))
    assert otra == [] and p2["problemas"].keys() == p["problemas"].keys() and "base" not in p["problemas"]
    sin = {k for k in p["sin_juzgar"] if k.startswith("fuentes:")}
    assert sin == {f"fuentes:{s}" for s, t in DE.items() if t not in dadas} | ({"fuentes:latidos"} if LATIDO not in dadas else set())
    assert capsys.readouterr().out.count("InsufficientPrivilegeError") == 2 * len(sin)

    # /estado y el parte, con el mismo rol
    monkeypatch.setattr(inf, "datetime", type("Reloj", (datetime,), {"now": classmethod(lambda _c, _tz=None: ahora)}))
    c = await asyncpg.connect(bases[1])
    try:
        mal = await inf.para_estado(c, set())
        falla = await inf.para_estado(c, {"libro", "derivados:funding", "vigia"})
    finally:
        await c.close()
    ciegas = [s for s in DE if not se_ve[s]]
    linea = f"no puedo vigilar {'las fuentes' if len(ciegas) == 4 else ', '.join(ciegas)}: falta permiso"
    texto = _texto(mal).splitlines()
    assert texto.count(linea) == bool(ciegas) and sum("no puedo vigilar" in x for x in texto) == bool(ciegas), texto
    assert {s for s in mal if s != inf.PERMISO} == toca  # la cinta, sana, no sale
    assert "vigia" not in falla and ("derivados:funding" in falla) is (LATIDO not in dadas)
    assert "no pude leer" in falla["libro"] if not se_ve["libro"] else "sin lectura buena desde las" in falla["libro"]


async def test_ninguna_dice_la_frase_exacta(bases, adm):
    await _permisos(adm, ())
    c = await asyncpg.connect(bases[1])
    try:
        mal = await inf.para_estado(c, set())
    finally:
        await c.close()
    assert mal == {inf.PERMISO: "no puedo vigilar las fuentes: falta permiso"}


async def test_llega_el_permiso_en_mitad_de_la_caida(bases, adm, tmp_path, monkeypatch):
    """De ninguna a las cuatro, con el libro muerto: la pasada siguiente lo dice, y al volver, lo que duro."""
    monkeypatch.setattr(vigia, "_systemctl_show", lambda *_a: None)
    monkeypatch.setattr(vigia, "DESPLIEGUE", tmp_path / "no")
    ahora = (await adm.fetchval("SELECT now()")).astimezone(UTC).replace(hour=12, minute=0, second=30, microsecond=0)
    await _planta(adm, ahora)
    await _permisos(adm, ())
    assert (await _pasada(bases[1], tmp_path, ahora - timedelta(minutes=1)))[1] == []
    await _permisos(adm, TABLAS)
    _, avisos = await _pasada(bases[1], tmp_path, ahora)
    assert len(avisos) == 1 and "libro binance_usdm, libro bybit_linear: sin lectura buena desde las 05:15 (CDMX), hace 45 min" in avisos[0]
    base = ahora.replace(second=0)
    await adm.execute("INSERT INTO libro_cobertura (ts, venue, symbol, segundos, fotos) SELECT $1, v, s, 60, 9"
                      " FROM unnest(ARRAY['binance_usdm', 'bybit_linear']) v, unnest(ARRAY['BTC', 'ETH']) s", base + timedelta(minutes=5))
    _, avisos = await _pasada(bases[1], tmp_path, ahora + timedelta(minutes=8))
    assert len(avisos) == 1 and "de vuelta" in avisos[0] and "50 min sin lectura buena, de las 05:15 (CDMX) a las 06:05 (CDMX)" in avisos[0]
