"""CAB-2 (N6, CIN1-N5) · coin-op hueco-libro: el rato en que un libro se guardo como bueno estando parado, con Postgres de verdad y K04 entero."""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from repara_diario_siembra import esquema
from test_cab2_certifica import k04  # noqa: F401

from app import libro
from app.datos import data_gap
from scripts import libro_parado as P

MIN, SEG = timedelta(minutes=1), timedelta(seconds=1)
V = "coinbase_spot"


def dia() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)


async def fotos(c, activo: str, desde: datetime, minutos: int, parado: datetime | None = None, *, tabla_foto: bool = True, segundos: int = 60) -> None:
    """Una foto cada 5 s con su libro 0,2 s detras; con `parado`, todas llevan esa ts_libro."""
    await c.execute("CREATE TABLE IF NOT EXISTS libro_foto_todo PARTITION OF libro_foto DEFAULT")
    await c.execute("CREATE TABLE IF NOT EXISTS libro_minuto_todo PARTITION OF libro_minuto DEFAULT")
    for m in range(minutos):
        t = desde + m * MIN
        for s in range(0, 60, 5):
            ts = t + s * SEG
            f = (ts, V, activo, parado if parado and ts > parado else ts - timedelta(milliseconds=200), 10, 11, 1, 10, [1], 11, [1], 9, 12)
            if tabla_foto:
                await c.execute(libro.FOTO_SQL, *f)
            if s == 55:
                await c.execute("INSERT INTO libro_minuto VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::numeric[],$10,$11::numeric[],$12,$13,$14)", *f, t)
        if segundos:
            await c.execute("INSERT INTO libro_cobertura(ts,venue,symbol,segundos,fotos,escrito) VALUES ($1,$2,$3,$4,12,$1)", t, V, activo, segundos)


async def todo(c) -> dict[str, list[str]]:
    return {t: [r[0] for r in await c.fetch(f"SELECT row_to_json(x)::text FROM {t} x ORDER BY 1")]
            for t in ("data_gap", "libro_cobertura", "libro_foto", "libro_minuto")}


def sin_hora(t: dict[str, list[str]]) -> dict[str, list[str]]:
    """Deshacer deja su hora en `escrito` (CRUZ1-N1); lo demas, byte a byte."""
    return {k: [re.sub(r'"escrito":"[^"]*"', "", f) for f in v] for k, v in t.items()}


async def corre(c, tmp_path, a, b, escribe=False, activo="BTC") -> tuple[int, str]:
    dicho: list[str] = []
    n = await P.declara(c, V, activo, a, b, escribe=escribe, copias=tmp_path, log=dicho.append)
    return n, "\n".join(dicho)


async def segundos(c) -> list[int]:
    return [r[0] for r in await c.fetch("SELECT segundos FROM libro_cobertura WHERE symbol='BTC' ORDER BY ts")]


async def test_el_tramo_parado_se_declara_con_su_prueba_y_vuelve(tmp_path, k04):  # noqa: F811
    """Como el 2026-12-15: parado a las 00:05:52,3, y vuelve en el minuto 12; el otro libro del venue, al dia."""
    d = dia()
    async with esquema() as c:
        await c.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
        ult = d + 5 * MIN + timedelta(seconds=52, milliseconds=300)
        await fotos(c, "BTC", d, 5)
        await fotos(c, "BTC", d + 5 * MIN, 7, ult)
        await fotos(c, "BTC", d + 12 * MIN, 3)
        await fotos(c, "ETH", d, 15)
        antes = await todo(c)
        n, dicho = await corre(c, tmp_path, d, d + timedelta(hours=1))
        assert n == 1 and "ensayo" in dicho and "'ETH': '0.2'" in dicho and await todo(c) == antes and not list(tmp_path.glob("hueco*"))
        n, dicho = await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True)
        f, = await c.fetch("SELECT * FROM data_gap")
        assert (f["start_ts"], f["end_ts"], f["evidence_type"], f["status"]) == (d + 6 * MIN, d + 12 * MIN, "source_failure", "unrecoverable")
        p = json.loads(f["recovery_metadata"])
        assert p["method"] == "libro_sin_cobertura" and p["prueba"]["ts_libro"] == P._z(ult) and p["prueba"]["parado_s"] == 362.7, p
        assert await segundos(c) == [60] * 6 + [2] + [0] * 5 + [60] * 3
        assert {k: v for k, v in (await todo(c)).items() if "foto" in k or "minuto" in k} == {k: v for k, v in antes.items() if "foto" in k or "minuto" in k}
        rc, mira = k04(await c.fetchval("SELECT current_schema()"))
        assert rc == 0, mira
        hecho = await todo(c)
        n, dicho = await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True)
        assert n == 0 and "ya lo esta" in dicho and await todo(c) == hecho and len(list(tmp_path.glob("hueco*.json.gz"))) == 1
        copia, = tmp_path.glob("hueco*.json.gz")
        assert await P.deshace(c, copia, escribe=False) == 7 and await todo(c) == hecho
        assert await P.deshace(c, copia, escribe=True) == 7 and sin_hora(await todo(c)) == sin_hora(antes)
        assert await P.deshace(c, copia, escribe=True) == 0


@pytest.mark.parametrize(("parado_s", "huecos"), [(75, 0), (76, 1)])
async def test_el_borde_es_el_del_vivo(tmp_path, parado_s, huecos):
    d = dia()
    async with esquema() as c:
        await fotos(c, "BTC", d, 2, d + 115 * SEG - parado_s * SEG)
        assert (await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True))[0] == huecos


async def test_con_las_fotos_y_la_cobertura_ya_podadas_basta_libro_minuto(tmp_path):
    """El caso de 140: libro_foto y los minutos de 60 duran tres dias. El hueco se abre y no se inventa ninguna fila de cobertura."""
    d = dia()
    async with esquema() as c:
        await fotos(c, "BTC", d, 6, d + 40 * SEG, tabla_foto=False, segundos=0)
        assert (await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True))[0] == 1
        assert await c.fetchrow("SELECT start_ts, end_ts FROM data_gap") == (d, d + 6 * MIN)
        assert not await c.fetchval("SELECT count(*) FROM libro_cobertura")


async def test_lo_ya_declarado_no_se_repite_y_lo_que_ya_baja_no_sube(tmp_path):
    d = dia()
    async with esquema() as c:
        await fotos(c, "BTC", d, 6, d + 40 * SEG)
        await c.execute("UPDATE libro_cobertura SET segundos = 0 WHERE ts = $1", d)
        await data_gap.declara_hueco(c, "libro", V, "spot", "BTC", "disconnect", d + 2 * MIN, d + 4 * MIN, "otro")
        assert (await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True))[0] == 2
        assert [tuple(r) for r in await c.fetch("SELECT start_ts, end_ts, detection_source FROM data_gap ORDER BY start_ts")] == [
            (d, d + 2 * MIN, P.FUENTE), (d + 2 * MIN, d + 4 * MIN, "app.libro"), (d + 4 * MIN, d + 6 * MIN, P.FUENTE)]
        assert await segundos(c) == [0] * 6


async def test_un_tramo_que_se_sale_de_lo_pedido_se_dice_y_no_se_escribe(tmp_path):
    d = dia() + timedelta(hours=2)
    async with esquema() as c:
        await fotos(c, "BTC", d - 5 * MIN, 10, d - 4 * MIN)
        antes = await todo(c)
        n, dicho = await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True)
        assert n == 0 and "se sale del tramo pedido" in dicho and await todo(c) == antes


async def test_cortado_antes_de_confirmar_y_repetido(tmp_path, monkeypatch):
    d = dia()
    async with esquema() as c:
        await fotos(c, "BTC", d, 6, d + 40 * SEG)
        antes, guarda = await todo(c), P.S._guarda

        def corta(*a) -> None:
            guarda(*a)
            raise RuntimeError("corte")
        monkeypatch.setattr(P.S, "_guarda", corta)
        with pytest.raises(RuntimeError):
            await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True)
        assert await todo(c) == antes
        copia, = tmp_path.glob("hueco*.json.gz")
        assert await P.deshace(c, copia, escribe=True) == 0 and sin_hora(await todo(c)) == sin_hora(antes)
        monkeypatch.setattr(P.S, "_guarda", guarda)
        assert (await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True))[0] == 1
        await c.execute("UPDATE libro_cobertura SET segundos = 5 WHERE ts = $1", d + 3 * MIN)
        with pytest.raises(P.R.NoDeshace):
            await P.deshace(c, max(tmp_path.glob("hueco*.json.gz")), escribe=True)


async def test_un_libro_quieto_pero_vivo_no_se_declara(tmp_path):
    d = dia()
    async with esquema() as c:
        await fotos(c, "BTC", d, 5)
        assert await corre(c, tmp_path, d, d + timedelta(hours=1), escribe=True) == (0, f"{V} BTC huecos=0 segundos_bajados=0")


async def test_dos_ratos_parados_que_comparten_minuto_tambien_se_deshacen(tmp_path):
    """AUD-CAB2: parado, un cambio suelto en el minuto 7 y parado otra vez. Ese minuto baja dos veces, y la copia lo guarda una: como estaba."""
    d = dia()
    async with esquema() as c:
        await c.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
        await fotos(c, "BTC", d, 16)
        uno, dos = d + 4 * MIN + 3 * SEG, d + 7 * MIN + 12 * SEG
        for tabla in ("libro_foto", "libro_minuto"):
            for a, b in ((uno, dos), (dos, d + 11 * MIN)):
                await c.execute(f"UPDATE {tabla} SET ts_libro = $1 WHERE ts > $1 AND ts <= $2", a, b)
        antes = await todo(c)
        assert (await corre(c, tmp_path, d, d + 60 * MIN, escribe=True))[0] == 2
        s, hecho = await segundos(c), await todo(c)
        assert s[:4] == s[12:] == [60] * 4 and max(s[4:12]) < 60
        assert (await corre(c, tmp_path, d, d + 60 * MIN, escribe=True))[0] == 0 and await todo(c) == hecho
        copia, = tmp_path.glob("hueco-libro-*.json.gz")
        assert await P.deshace(c, copia, escribe=True) == 2 + 8 and sin_hora(await todo(c)) == sin_hora(antes)
