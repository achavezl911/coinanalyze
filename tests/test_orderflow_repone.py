"""OF-1 REPONE: el hueco del order-flow se repone desde los historicos PUBLICOS de cada venue, con contraste previo.
Todo con dobles: una red que sirve filas con el formato documentado de cada fuente y una base que solo entiende las
sentencias del script (por identidad). Nunca sale a la red ni toca una base."""
from __future__ import annotations

import contextlib
import copy
import gzip
import hashlib
import io
import json
import sys
import zipfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import orderflow_repone as R  # noqa: E402

from app import orderflow as OF  # noqa: E402
from app.datos import data_gap as DG  # noqa: E402

TS = datetime(2026, 12, 4, 23, 10, tzinfo=UTC)   # primer minuto del hueco
AHORA = TS + timedelta(days=1)
PASOS = {"BTC": D(1), "ETH": D("0.1"), "SOL": D("0.01")}


def ms(t: datetime, s: float = 0) -> int:
    return int(t.timestamp() * 1000 + s * 1000)


# ------------------------------------------------------------------------------------------- la base doble
class Base:
    """Las tablas que toca el script, en memoria. Cada sentencia se reconoce por identidad."""

    def __init__(self):
        self.cob = {}       # (venue, activo, ts) -> [segundos, operaciones, definitivo]
        self.celdas = {}    # (venue, activo, ts) -> {nivel: [compra_base, venta_base, compra_usd, venta_usd, n, n]}
        self.grandes = {}   # (venue, activo, id) -> fila (PRIMARY KEY: ON CONFLICT DO NOTHING)
        self.hecha = set()  # (activo, hora, venue)
        self.gaps = []
        self.transacciones = 0

    def estado(self):
        return copy.deepcopy((self.cob, self.celdas, self.grandes, self.hecha, self.gaps))

    def transaction(self):
        base = self

        class _T:
            async def __aenter__(self):
                base.transacciones += 1

            async def __aexit__(self, *exc):
                return False
        return _T()

    async def fetch(self, sql, *a):
        if sql is R.PASOS_SQL:
            return [{"symbol": s, "paso": str(p)} for s, p in PASOS.items()]
        if sql is R.GAPS_SQL:
            venues, desde, hasta = a
            return [dict(g) for g in self.gaps if g["venue"] in venues and g["status"] == "unrecoverable"
                    and g["start_ts"] < hasta and g["end_ts"] > desde]
        if sql is R.GAPS_BLOQUEA_SQL:
            venue, activo, desde, hasta, tipos = a
            partidos = {g["recovery_metadata"]["partido"]["id"] for g in self.gaps if "partido" in g["recovery_metadata"]}   # HUE-1
            return sorted(({"resolution_reason": None, **g} for g in self.gaps if (g["venue"], g["symbol"]) == (venue, activo)
                           and (g["status"] == "unrecoverable" and g["start_ts"] < hasta and g["end_ts"] > desde
                                or g["recovery_metadata"].get("partido", {}).get("id") in partidos)
                           and g["evidence_type"] in tipos), key=lambda g: (g["evidence_type"], g["start_ts"]))
        if sql is R.GEMELAS_SQL:
            return []
        if sql is R.COB_SQL:
            venues, desde, hasta = a
            return [{"ts": k[2], "venue": k[0], "symbol": k[1], "segundos": v[0], "operaciones": v[1],
                     "definitivo": v[2]} for k, v in self.cob.items() if k[0] in venues and desde <= k[2] < hasta]
        if sql is R.PREVIOS_SQL:
            venue, activo, antes, n = a
            ts = sorted((k[2] for k, v in self.cob.items() if k[:2] == (venue, activo) and v[0] == 60 and v[2]
                         and antes - timedelta(hours=6) <= k[2] < antes), reverse=True)[:n]
            return [{"ts": t} for t in ts]
        if sql is R.CELDAS_LEE_SQL:
            activo, ts, venue = a
            return [{"nivel": n, "compra_base": c[0], "venta_base": c[1], "compra_usd": c[2], "venta_usd": c[3],
                     "compras": c[4], "ventas": c[5]} for n, c in self.celdas.get((venue, activo, ts), {}).items()]
        if sql is R.GUARDADO_SQL:                      # CIN1-R: las celdas, y que orderflow_minuto no tiene sumada esa hora
            sin = {"sumada": False, "antes": False, **{f"t{i}": None for i in range(6)}}
            return [{**f, **sin} for f in await self.fetch(R.CELDAS_LEE_SQL, *a)] or [{"nivel": None, **sin}]
        if sql is R.OP.HORA_PODADA_SQL:
            return [(False,)]
        if sql is R.GRANDES_LEE_SQL:
            venue, activo, ts = a
            return [{"ts": f[0], "precio": f[3], "base": f[4], "compra": f[6]} for k, f in self.grandes.items()
                    if k[:2] == (venue, activo) and ts <= f[0] < ts + timedelta(minutes=1)]
        if sql is R.ORDEN_HECHA_SQL:      # CIN-1: ninguna hora sumada, asi que no pone ordenes (test_cin1_ordenes.py, con Postgres)
            return []
        raise AssertionError(f"sentencia desconocida: {sql[:80]}")

    async def execute(self, sql, *a):
        if sql in (OF.HORA_CERROJO, OF.ORDEN_CERROJO):
            return
        if sql is OF.DESMARCA_SQL:
            for s, t, v in zip(*a, strict=True):
                self.hecha.discard((s, t.replace(minute=0, second=0), v))
            return
        if sql is R.OP.PODA_CELDA_CERROJO:             # CIN1-R
            return
        if sql is OF.REPONE_BORRA_SQL:
            activo, ts, venue = a
            self.celdas.pop((venue, activo, ts), None)
            return
        if sql is OF.REPONE_CELDAS_SQL:
            for ts, v, s, nivel, *c in zip(*a, strict=True):
                self.celdas.setdefault((v, s, ts), {})[nivel] = list(c)
            return
        if sql is OF.REPONE_COBERTURA_SQL:
            ts, v, s, n = a
            self.cob[(v, s, ts)] = [60, n, True]
            return
        if sql is OF.GRANDES_SQL:
            for fila in zip(*a, strict=True):
                self.grandes.setdefault((fila[1], fila[2], fila[7]), fila)
            return
        if sql is DG.GAP_REPUESTO_SQL:
            gid, meta, completo, quien, razon = a
            for g in self.gaps:
                if g["id"] == gid and g["status"] == "unrecoverable":
                    g["recovery_metadata"] = {**g["recovery_metadata"], "repone": json.loads(meta)}
                    if completo:
                        g.update(status="recovered", recovered_by=quien, resolution_reason=razon)
            return
        if sql in (DG.GAP_PARTIDO_SQL, DG.GAP_TROZO_SQL):                 # HUE-1: la fila que se parte y cada uno de sus trozos
            gid, a_, b_, meta, hecho, quien, razon, *_ = a
            g = next(g for g in self.gaps if g["id"] == gid)
            suya = {"start_ts": a_, "end_ts": b_, "status": "recovered" if hecho else "unrecoverable", "recovered_by": quien if hecho else None,
                    "resolution_reason": razon if hecho else None, "recovery_metadata": {**({} if sql is DG.GAP_PARTIDO_SQL else
                                                                                           {"partido": {"id": gid}}), **json.loads(meta)}}
            if sql is DG.GAP_PARTIDO_SQL:
                g.update(suya)
            else:
                self.gaps.append({**g, "id": 1000 + len(self.gaps), **suya})
            return
        if "DELETE FROM data_gap" in sql:
            self.gaps = [g for g in self.gaps if g["id"] not in a[1] or g["id"] == a[0]]
            return
        if "- 'partido' - 'repone'" in sql:
            next(g for g in self.gaps if g["id"] == a[0]).update(start_ts=a[1], end_ts=a[2], status="unrecoverable", recovery_metadata={})
            return
        if sql is DG.GAP_SUELTO_SQL:
            venue, mercado, activo, ts, motivo, quien, meta = a
            self.gaps.append({"id": 1000 + len(self.gaps), "venue": venue, "symbol": activo, "start_ts": ts,
                              "end_ts": ts + timedelta(minutes=1), "status": "recovered", "recovered_by": quien,
                              "recovery_metadata": {"repone": json.loads(meta)}})
            return
        raise AssertionError(f"sentencia desconocida: {sql[:80]}")


# ----------------------------------------------------------------------------------------- las redes dobles
CAB_OKX = "instrument_name,trade_id,side,price,size,created_time,source"


def csv_okx(filas: list[dict], dia: str, inst: str) -> str | None:
    """El fichero de un dia (de 16:00Z a 16:00Z): sus filas y, si no llegan a su primer o a su ultimo minuto, una alli; todas con su id
    seguido. None si ese dia no tiene ninguna."""
    ini = int(datetime.fromisoformat(dia).replace(tzinfo=UTC).timestamp() * 1000) - 8 * 3_600_000
    suyas = sorted((x for x in filas if x["instId"] == inst and ini <= int(x["ts"]) < ini + 86_400_000), key=lambda x: int(x["tradeId"]))
    if not suyas:
        return None
    i, j = int(suyas[0]["tradeId"]), int(suyas[-1]["tradeId"])
    if int(suyas[0]["ts"]) >= ini + 60_000:
        suyas.insert(0, _okx(i - 1, ini + 50, "99000", "1", "buy", inst))
    if int(suyas[-1]["ts"]) < ini + 86_340_000:
        suyas.append(_okx(j + 1, ini + 86_399_900, "99000", "1", "buy", inst))
    return "\n".join([CAB_OKX, *(f"{inst},{x['tradeId']},{x['side']},{x['px']},{x['sz']},{x['ts']},0" for x in suyas)]) + "\n"


def zip_okx(csv: str) -> bytes:
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("x.csv", csv)
    return f.getvalue()


class RedOkx:
    """static.okx.com, con el fichero de cada dia de sus filas (LR8-B-R: de OKX no se lee otra cosa); lo que falta es un 404. `md5`: lo que
    dice el servidor, si no es la verdad. `pagina`, para okx_encendido."""

    def __init__(self, filas, md5=None):
        self.filas, self.md5, self.pedidos = sorted(filas, key=lambda x: int(x["tradeId"])), md5, []

    def fichero(self, inst, dia):
        csv = csv_okx(self.filas, dia, inst)
        return csv and zip_okx(csv)

    def _de(self, url):
        inst, dia = url.rsplit("/", 1)[1].removesuffix(".zip").split("-trades-")
        assert url == R.URL_OKX_DIA.format(c=dia.replace("-", ""), i=inst, d=dia)
        self.pedidos.append(f"{inst}-trades-{dia}")
        return self.fichero(inst, dia)

    def baja_md5(self, url, sitio):
        if (datos := self._de(url)) is None:
            return None
        sitio.write(datos)
        suma = hashlib.md5(datos).hexdigest()
        return suma, suma if self.md5 is None else self.md5

    def primera(self, url):
        datos = self._de(url)
        return datos and zipfile.ZipFile(io.BytesIO(datos)).read("x.csv").decode().splitlines()[1]

    def json(self, url, params, pausa=0):
        raise AssertionError(f"a la API de OKX no se le pide nada: {url}")

    def pagina(self, ini, fin):
        return [x for x in self.filas if ini <= int(x["ts"]) < fin]


def fuente(venue):
    """El lector de un venue: el de FUENTES o, de OKX, el de su fichero diario."""
    return R.FUENTES.get(venue) or R.DiasOkx().ops


def _okx(tid, t, px, sz, side, inst="BTC-USDT-SWAP"):
    return {"instId": inst, "tradeId": str(tid), "px": px, "sz": sz, "side": side, "ts": str(t), "source": "0"}


def _entre_dos(x):
    """La fila, con la de antes del minuto y la de despues: sin ellas no se sabe si el fichero empieza y acaba donde su dia (LR8-B)."""
    return RedOkx([{**x, "tradeId": str(int(x["tradeId"]) + k), "ts": str(t)} for k, t in ((-1, M0 - 1), (1, M1))] + [x])


def _okx_vivo(fila):
    """El mensaje del canal trades de OKX v5 con la MISMA operacion."""
    return json.dumps({"arg": {"channel": "trades", "instId": fila["instId"]},
                       "data": [{**fila, "count": "1"}]})


# el minuto de contraste (TS-1): una compra de 2 contratos (0.02 BTC) a 80000.5; TS-2 sin operaciones
FILAS_OKX = [
    _okx(774, ms(TS, -200), "80000.5", "1", "buy"),      # antes de lo pedido: con ella se sabe que no falta el principio (LR8-B)
    _okx(775, ms(TS, -30), "80000.5", "2", "buy"),       # seguida de la 776: un salto de id es una operacion que falta (LR8-B)
    _okx(776, ms(TS, 5), "80010", "3", "sell"),
    _okx(777, ms(TS, 30), "80020.0", "1500", "buy"),     # 15 BTC: 1 200 300 USD, una grande
    _okx(778, ms(TS, 61), "80030", "1300", "sell"),      # 13 BTC: grande, YA escrita en vivo
    _okx(779, ms(TS, 90), "80031", "1", "sell"),
    _okx(780, ms(TS, 125), "80040", "7", "buy"),         # fuera del hueco: no entra
]


def _planta(base: Base, contraste_compra_base=D("0.02")):
    t1, t2 = TS - timedelta(minutes=1), TS - timedelta(minutes=2)
    base.cob[("okx_swap", "BTC", t2)] = [60, 0, True]
    base.cob[("okx_swap", "BTC", t1)] = [60, 1, True]
    base.celdas[("okx_swap", "BTC", t1)] = {D(80000): [contraste_compra_base, D(0), D("1600.01"), D(0), 1, 0]}
    # el hueco: TS sin fila de cobertura (solo en data_gap); TS+1 parcial (20 s), con lo poco que se oyo
    base.cob[("okx_swap", "BTC", TS + timedelta(minutes=1))] = [20, 1, True]
    base.celdas[("okx_swap", "BTC", TS + timedelta(minutes=1))] = {D(80030): [D(0), D(13), D(0), D(1040390), 0, 1]}
    vivo = OF.interpreta("okx_swap", _okx_vivo(FILAS_OKX[4]))[0]
    base.grandes[("okx_swap", "BTC", vivo.id)] = (
        datetime.fromtimestamp(vivo.ts_ms / 1000, UTC), "okx_swap", "BTC", vivo.precio, vivo.base, vivo.usd,
        vivo.compra, vivo.id, D(1000000))
    base.gaps.append({"id": 1, "venue": "okx_swap", "symbol": "BTC", "start_ts": TS,
                      "end_ts": TS + timedelta(minutes=2), "status": "unrecoverable", "recovery_metadata": {},
                      "evidence_type": "disconnect"})
    base.hecha |= {("BTC", TS.replace(minute=0), "okx_swap"), ("BTC", TS.replace(minute=0) - timedelta(hours=1),
                                                                     "okx_swap")}


@pytest.fixture
def okx_encendido(monkeypatch):
    """OKX se escribe con su marca y sin grandes (LR8-B, SIN_CUENTA; tests/test_lr8b_okx.py). Estas pruebas lo usan solo de vehiculo: lo que
    miran, la escritura, las grandes, las filas del hueco, vale igual para cualquier venue que pagine. Desde LR8-B-R el no pagina: el lector
    que lo hace es este."""
    def lee(red, venue, activo, ini, fin):
        for x in red.pagina(ini, fin):
            yield from R._vivo(venue, {"arg": {"channel": "trades", "instId": x["instId"]}, "data": [x]})
    monkeypatch.setattr(R, "SIN_CUENTA", {})
    monkeypatch.setitem(R.FUENTES, "okx_swap", lee)


async def _repone(base, red, escribe=True, n=2):
    lineas = []
    inf = await R.repone(base, red, ("okx_swap",), TS - timedelta(minutes=5), TS + timedelta(minutes=5),
                         contraste_n=n, escribe=escribe, ahora=AHORA, log=lineas.append)
    return inf, "\n".join(map(str, lineas))


# -------------------------------------------------------------------------------------------------- (a) (b) (e)
def test_a_un_minuto_solo_en_data_gap_se_elige():
    gaps = [{"id": 1, "venue": "okx_swap", "symbol": "BTC", "start_ts": TS, "end_ts": TS + timedelta(minutes=3)}]
    cob = {("okx_swap", "BTC", TS + timedelta(minutes=1)): (20, True),
           ("okx_swap", "BTC", TS + timedelta(minutes=2)): (60, True),      # ya entero: no
           ("bitget_usdt", "SOL", TS): (59, True),                          # parcial sin fila en data_gap: si
           ("bitget_usdt", "SOL", TS + timedelta(minutes=1)): (30, False)}  # aun abierto: no
    out = R.elige(gaps, cob, TS - timedelta(hours=1), TS + timedelta(hours=1), AHORA)
    assert out == {("okx_swap", "BTC"): [TS, TS + timedelta(minutes=1)], ("bitget_usdt", "SOL"): [TS]}
    # lo que aun no es definitivo (cerrado hace menos de REESCRIBE_S) no se toca
    assert R.elige(gaps, cob, TS, TS + timedelta(hours=1), TS + timedelta(seconds=90)) == {}


@pytest.mark.usefixtures("okx_encendido")
async def test_abe_repone_el_hueco_con_las_grandes_del_vivo_sin_duplicar_y_desmarca_la_hora():
    base = Base()
    _planta(base)
    red = RedOkx(FILAS_OKX)

    inf, log = await _repone(base, red, escribe=False)          # sin --escribe: contrasta y lista, no toca nada
    assert inf["contraste"]["okx_swap"]["cuadra"] is True
    antes = base.estado()
    inf, log = await _repone(base, red)
    assert [(m["ts"], m["operaciones"], m["escrito"]) for m in inf["minutos"]] == [
        (TS.isoformat(), 2, True), ((TS + timedelta(minutes=1)).isoformat(), 2, True)]
    assert base.transacciones == 2                                # una transaccion por minuto

    # (a) el minuto que solo estaba en data_gap, repuesto con su cobertura
    assert base.cob[("okx_swap", "BTC", TS)] == [60, 2, True]
    assert base.celdas[("okx_swap", "BTC", TS)] == {
        D(80010): [D(0), D("0.03"), D(0), D("2400.30"), 0, 1],
        D(80020): [D("15.00"), D(0), D("1200300.000"), D(0), 1, 0]}
    assert base.cob[("okx_swap", "BTC", TS + timedelta(minutes=1))] == [60, 2, True]

    # (b) las grandes con el id del servicio en vivo: la nueva entra, la que ya estaba no se duplica
    vivo = OF.interpreta("okx_swap", _okx_vivo(FILAS_OKX[3]))[0]
    assert sorted(k[2] for k in base.grandes) == ["777", "778"]
    g = base.grandes[("okx_swap", "BTC", vivo.id)]
    assert g == (datetime.fromtimestamp(vivo.ts_ms / 1000, UTC), "okx_swap", "BTC", vivo.precio, vivo.base,
                 vivo.usd, vivo.compra, vivo.id, D(1000000))

    # (e) la hora tocada pierde su marca; la otra no
    assert base.hecha == {("BTC", TS.replace(minute=0) - timedelta(hours=1), "okx_swap")}

    # data_gap: la fila del hueco, con TODOS sus minutos repuestos, pasa a recovered con la fuente y los conteos
    gap = base.gaps[0]
    assert (gap["status"], gap["recovered_by"]) == ("recovered", R.FUENTE)
    assert gap["recovery_metadata"]["repone"]["minutos"] == 2 and gap["recovery_metadata"]["repone"]["operaciones"] == 4
    assert "okx" in gap["recovery_metadata"]["repone"]["fuente"]
    assert base.estado() != antes

    # repetirla no duplica ni cambia nada
    despues = base.estado()
    inf, log = await _repone(base, red)
    assert inf["minutos"] == [] and base.estado() == despues


@pytest.mark.usefixtures("okx_encendido")
async def test_d_un_venue_cuyo_contraste_no_cuadra_no_se_escribe_y_se_dice():
    base = Base()
    _planta(base, contraste_compra_base=D("0.03"))
    antes = base.estado()
    inf, log = await _repone(base, RedOkx(FILAS_OKX))
    assert inf["contraste"]["okx_swap"]["cuadra"] is False
    assert inf["minutos"] == [] and base.estado() == antes
    assert "NO CUADRA" in log and "okx_swap" in log
    assert R.codigo(inf) == 1


async def test_d_sin_minutos_enteros_para_contrastar_no_se_escribe():
    base = Base()
    _planta(base)
    del base.cob[("okx_swap", "BTC", TS - timedelta(minutes=1))], base.cob[("okx_swap", "BTC", TS - timedelta(minutes=2))]
    antes = base.estado()
    inf, log = await _repone(base, RedOkx(FILAS_OKX))
    assert inf["contraste"]["okx_swap"]["cuadra"] is False and base.estado() == antes


# ---------------------------------------------------------------------------------- (c) una fila por fuente
def es_vela(url: str) -> bool:
    return any(url == u.format(p) for u in R.URL_VELA.values() for p in ("BTC-USD", "ETH-USD", "SOL-USD"))


def velas_de(url: str, params: dict, ops) -> object:
    """Lo que contesta la bolsa cuando se le piden las velas de 1 minuto. `ops`: [(ms, base)], todo lo que se opero de verdad. Coinbase no
    publica la de un minuto sin operaciones; las demas, si."""
    a, b = (int(params[k]) if k in params else None for k in ("startTime", "endTime")) if "startTime" in params else (
        (int(params["start"]), int(params["end"])) if "category" in params else
        (OF._ms_iso(params["start"]), OF._ms_iso(params["end"]) + 1))
    suma: dict[int, D] = {} if "granularity" in params and "productType" not in params else dict.fromkeys(
        range(-(-a // 60_000) * 60_000, b, 60_000), D(0))
    for t, base in ops:
        m = t // 60_000 * 60_000
        if a <= m < b:
            suma[m] = suma.get(m, D(0)) + D(str(base))
    if "productType" in params:
        return {"code": "00000", "data": [[str(m), "1", "1", "1", "1", str(v), "1"] for m, v in sorted(suma.items())]}
    if "category" in params:
        return {"retCode": 0, "result": {"list": [[str(m), "1", "1", "1", "1", str(v), "1"] for m, v in sorted(suma.items(), reverse=True)]}}
    if "granularity" in params:
        return [[m // 1000, 1, 1, 1, 1, v] for m, v in sorted(suma.items(), reverse=True)]
    return [[m, "1", "1", "1", "1", str(v), m + 59_999] for m, v in sorted(suma.items())]


def operado(venue: str, filas: list[dict]) -> list[tuple]:
    """(ms, base) de cada fila de una fuente que pagina."""
    if venue == "coinbase_spot":
        return [(OF._ms_iso(x["time"]), x["size"]) for x in filas]
    return [(int(x["ts"]), x["size"]) if venue == "bitget_usdt" else (x["T"], x["q"]) for x in filas]


class RedMuestra:
    """Sirve UNA respuesta por fuente con la semantica de paginacion documentada de cada una."""

    def __init__(self, venue, filas, ficheros=None):
        self.venue, self.filas, self.ficheros = venue, filas, ficheros or {}

    def lineas(self, url):
        if url not in self.ficheros:
            return None
        return iter(gzip.decompress(self.ficheros[url]).decode().splitlines(keepends=True))

    def json(self, url, params, pausa=0):
        f = self.filas
        if es_vela(url):
            return velas_de(url, params, operado(self.venue, f) if f else [
                (x[0], x[1]["v"]) for u, y in self.ficheros.items() for x in filas_de_bybit(self.venue, u, gzip.decompress(y).decode().split())])
        if self.venue in ("binance_spot", "binance_usdm"):
            sel = [x for x in f if ("fromId" in params and x["a"] >= params["fromId"]) or
                   ("startTime" in params and params["startTime"] <= x["T"] <= params["endTime"])]
            return R.lee_json(json.dumps(sel[:params["limit"]]))
        if self.venue == "coinbase_spot":
            sel = sorted((x for x in f if "after" not in params or x["trade_id"] < int(params["after"])),
                         key=lambda x: -x["trade_id"])
            return R.lee_json(json.dumps(sel[:int(params["limit"])]))
        if self.venue == "bitget_usdt":
            sel = sorted((x for x in f if int(params["startTime"]) <= int(x["ts"]) <= int(params["endTime"])
                          and ("idLessThan" not in params or int(x["tradeId"]) < int(params["idLessThan"]))),
                         key=lambda x: -int(x["tradeId"]))
            return R.lee_json(json.dumps({"code": "00000", "msg": "success", "data": sel[:int(params["limit"])]}))
        if self.venue == "deribit_perp":
            sel = [x for x in f if params["start_timestamp"] <= x["timestamp"] <= params["end_timestamp"]]
            # texto CRUDO: Deribit manda precio y cantidad como NUMERO; se leen con parse_float=Decimal
            texto = ('{"jsonrpc":"2.0","result":{"trades":[' + ",".join(x["_crudo"] for x in sel[:params["count"]])
                     + '],"has_more":' + ("true" if len(sel) > params["count"] else "false") + "}}")
            return R.lee_json(texto)
        raise AssertionError(self.venue)


def filas_de_bybit(venue: str, url: str, lineas: list[str]) -> list[tuple]:
    """(ms, operacion) de cada fila de un fichero de Bybit que se entienda."""
    inst, out = url.split("/")[-2], []
    for x in lineas[1:]:
        with contextlib.suppress(ValueError, IndexError):
            out.append(R._fila_bybit(venue, inst, "", lineas[0].strip().split(","), x))
    return out


def _gz(texto):
    return gzip.compress(texto.encode())


T_MUESTRA = datetime(2026, 12, 4, 21, 46, tzinfo=UTC)
M0, M1 = ms(T_MUESTRA), ms(T_MUESTRA, 60)


def _con_vecinas(crudo: str) -> list[dict]:
    """La fila de Deribit entre la de antes y la de despues, con sus trade_seq seguidos: sin ellas no se sabe si el minuto esta entero."""
    x = json.loads(crudo)
    fila = lambda n, t: {"timestamp": t, "_crudo": json.dumps({**x, "trade_seq": x["trade_seq"] + n, "timestamp": t, "trade_id": f"v{n}"})}  # noqa: E731
    return [fila(-1, M0 - 5000), {"timestamp": x["timestamp"], "_crudo": crudo}, fila(1, M1 + 5000)]


_DERIBIT_BTC = ('{"timestamp":TS_,"price":48046.5,"direction":"sell","index_price":48034.47,'
                '"instrument_name":"BTC-PERPETUAL","trade_seq":334697207,"amount":400.0,"mark_price":48041.0,'
                '"tick_direction":2,"trade_id":"482870710","contracts":40.0}').replace("TS_", str(M0 + 194))
_DERIBIT_SOL = ('{"timestamp":TS_,"price":60.913,"direction":"buy","instrument_name":"SOL_USDC-PERPETUAL",'
                '"trade_seq":1234,"amount":12.5,"trade_id":"SOL_USDC-998877","contracts":12.5}'
                ).replace("TS_", str(M0 + 300))

MUESTRAS = {
    # (venue, activo): (red, mensaje EN VIVO con la misma operacion)
    "bybit_linear": ("BTC", RedMuestra("bybit_linear", [], {
        "https://public.bybit.com/trading/BTCUSDT/BTCUSDT2026-12-04.csv.gz": _gz(
            "timestamp,symbol,side,size,price,tickDirection,trdMatchID,grossValue,homeNotional,foreignNotional,RPI\n"
            f"{(M0 + 25) / 1000:.3f},BTCUSDT,Buy,0.001,58901.40,ZeroPlusTick,67ff3715-689c-5270-b683-c79746336ed3,"
            "5.89014e+09,0.001,58.9014,0\n"
            # otra del minuto siguiente: un fichero que acabara en esta no daria su minuto por entero (LR2)
            f"{M1 / 1000:.3f},BTCUSDT,Buy,0.001,58901.40,ZeroPlusTick,siguiente,5.89014e+09,0.001,58.9014,0\n")}),
        {"topic": "publicTrade.BTCUSDT", "type": "snapshot", "ts": M0 + 30, "data": [
            {"T": M0 + 25, "s": "BTCUSDT", "S": "Buy", "v": "0.001", "p": "58901.40", "L": "ZeroPlusTick",
             "i": "67ff3715-689c-5270-b683-c79746336ed3", "BT": False, "RPI": False}]}),
    "okx_spot": ("SOL", _entre_dos(_okx(472179778, M0 + 940, "62", "2922.539478", "sell", inst="SOL-USDT")),
                 {"arg": {"channel": "trades", "instId": "SOL-USDT"}, "data": [
                     {"instId": "SOL-USDT", "tradeId": "472179778", "px": "62", "sz": "2922.539478",
                      "side": "sell", "ts": str(M0 + 940), "count": "1", "source": "0"}]}),
    "okx_swap": ("SOL", _entre_dos(_okx(1710509965, M0 + 469, "60.68", "4582.17", "buy", inst="SOL-USDT-SWAP")),
                 {"arg": {"channel": "trades", "instId": "SOL-USDT-SWAP"}, "data": [
                     {"instId": "SOL-USDT-SWAP", "tradeId": "1710509965", "px": "60.68", "sz": "4582.17",
                      "side": "buy", "ts": str(M0 + 469), "count": "1", "source": "0"}]}),
    "coinbase_spot": ("SOL", RedMuestra("coinbase_spot", [
        {"trade_id": 364611220, "side": "sell", "size": "1", "price": "60.90", "time": "2026-12-04T21:45:59.000Z"},
        {"trade_id": 364611221, "side": "buy", "size": "6267.2631899", "price": "60.91",
         "time": "2026-12-04T21:46:04.708Z"},
        {"trade_id": 364611222, "side": "sell", "size": "2", "price": "60.92", "time": "2026-12-04T21:47:00.001Z"}]),
        {"type": "match", "trade_id": 364611221, "maker_order_id": "ac928c66-ca53-498f-9c13-a110027a60e8",
         "taker_order_id": "132fb6ae-456b-4654-b4e0-d681ac05cea1", "side": "buy", "size": "6267.2631899",
         "price": "60.91", "product_id": "SOL-USD", "sequence": 50, "time": "2026-12-04T21:46:04.708000Z"}),
    "bitget_usdt": ("SOL", RedMuestra("bitget_usdt", [
        {"tradeId": "1512863723120500940", "price": "61.143", "size": "3742.6", "side": "Sell", "ts": str(M0 + 39917),
         "symbol": "SOLUSDT"}]),
        {"action": "update", "arg": {"instType": "USDT-FUTURES", "channel": "trade", "instId": "SOLUSDT"},
         "data": [{"ts": str(M0 + 39917), "price": "61.143", "size": "3742.6", "side": "sell",
                   "tradeId": "1512863723120500940"}], "ts": M0 + 39920}),
    "deribit_perp": ("BTC", RedMuestra("deribit_perp", _con_vecinas(_DERIBIT_BTC)),
                     '{"jsonrpc":"2.0","method":"subscription","params":{"channel":"trades.BTC-PERPETUAL.100ms",'
                     '"data":[' + _DERIBIT_BTC + "]}}"),
    "deribit_perp/SOL": ("SOL", RedMuestra("deribit_perp", _con_vecinas(_DERIBIT_SOL)),
                         '{"jsonrpc":"2.0","method":"subscription","params":{"channel":'
                         '"trades.SOL_USDC-PERPETUAL.100ms","data":[' + _DERIBIT_SOL + "]}}"),
    "binance_usdm": ("BTC", RedMuestra("binance_usdm", [
        {"a": 26128, "p": "80000", "q": "1", "f": 99, "l": 99, "T": M0 - 5, "m": True},          # sin sus vecinas no se da por entero
        {"a": 26129, "p": "80000.10", "q": "4.5", "f": 100, "l": 105, "T": M0 + 1500, "m": True},
        {"a": 26130, "p": "80000", "q": "1", "f": 106, "l": 106, "T": M1, "m": True}]),
        {"stream": "btcusdt@aggTrade", "data": {"e": "aggTrade", "E": M0 + 1502, "a": 26129, "s": "BTCUSDT",
                                                "p": "80000.10", "q": "4.5", "f": 100, "l": 105, "T": M0 + 1500,
                                                "m": True}}),
}


@pytest.mark.parametrize("clave", sorted(MUESTRAS))
def test_c_la_fila_historica_da_la_misma_op_que_el_mensaje_en_vivo(clave):
    venue = clave.split("/")[0]
    activo, red, vivo = MUESTRAS[clave]
    esperado = OF.interpreta(venue, vivo if isinstance(vivo, str) else json.dumps(vivo))
    assert len(esperado) == 1
    assert list(fuente(venue)(red, venue, activo, M0, M1)) == esperado


def test_c_bybit_spot_el_fichero_no_trae_el_id_del_vivo_y_lleva_uno_propio():
    """Medido (12-04, SOLUSDT): el fichero numera por dia (392929); el vivo dio 2210000001676276202. Lado, base,
    usd, precio y hora coinciden; el id no se puede derivar: va con prefijo propio y las grandes se cotejan por
    contenido con las que ya hubiera."""
    red = RedMuestra("bybit_spot", [], {"https://public.bybit.com/spot/SOLUSDT/SOLUSDT_2026-12-04.csv.gz": _gz(
        f"id,timestamp,price,volume,side,rpi\n392929,{M0 + 7974},60.98,2570.4195,sell,0\n392930,{M1},61,1,buy,0\n")})
    vivo = OF.interpreta("bybit_spot", json.dumps({"topic": "publicTrade.SOLUSDT", "data": [
        {"T": M0 + 7974, "s": "SOLUSDT", "S": "Sell", "v": "2570.4195", "p": "60.98", "L": "MinusTick",
         "i": "2210000001676276202", "BT": False}]}))[0]
    nota, op = R.FUENTES["bybit_spot"](red, "bybit_spot", "SOL", M0, M1)
    assert nota.por_vela and not nota.sin_probar            # la muestra empieza en la fila 392929: la prueba su vela (LR8-D)
    assert replace(op, id=vivo.id) == vivo and op.id == "fichero:2026-12-04:392929"


def test_c_bybit_un_dia_no_publicado_queda_pendiente():
    red = RedMuestra("bybit_linear", [], {})
    with pytest.raises(R.Pendiente, match="2026-12-04"):
        list(R.FUENTES["bybit_linear"](red, "bybit_linear", "BTC", M0, M1))


def test_c_okx_da_las_sueltas_y_su_volumen_es_el_del_mensaje_en_vivo():
    """El canal trades de OKX da UN mensaje por orden agresora y precio: la suma de sz y el tradeId de la ultima. El historico da una
    fila por contrapartida. Hasta LR8-B se juntaban las seguidas con mismo ts, lado y precio, que acertaba la cuenta solo a veces;
    ahora sale cada una y la cuenta va marcada como ajena. El volumen por precio y lado es el del vivo."""
    t = ms(TS, 5)
    filas = [_okx(899, ms(TS, -1), "1", "1", "buy"), _okx(905, ms(TS, 60), "1", "1", "buy"),
             _okx(900, t, "80000.1", "5000.4", "sell"), _okx(901, t, "80000.1", "0.02", "sell"),
             _okx(902, t, "80000.1", "0.03", "sell"), _okx(903, t, "79999.9", "2", "sell"),
             _okx(904, t, "79999.9", "1", "buy")]
    ops = list(fuente("okx_swap")(RedOkx(filas), "okx_swap", "BTC", ms(TS), ms(TS, 60)))
    vivos = [_okx(902, t, "80000.1", "5000.45", "sell"), filas[5], filas[6]]

    def por_precio(ops):
        out = {}
        for op in ops:
            k = op.precio, op.compra
            out[k] = [a + b for a, b in zip(out.get(k, (0, 0)), (op.base, op.usd), strict=True)]
        return out
    assert por_precio(ops) == por_precio(op for f in vivos for op in OF.interpreta("okx_swap", _okx_vivo(f)))
    assert [op.id for op in ops] == ["900", "901", "902", "903", "904"]


def test_d_okx_volumen_exacto_y_operaciones_no_no_cuadra_y_lo_dice():
    """Medido contra 140: el volumen de OKX cuadra nivel a nivel y el numero de operaciones no (el vivo agrega por
    orden agresora, que history-trades no trae). Eso NO cuadra, y el motivo lo nombra."""
    acc = R.Acum(celdas={D(80000): [D(1), D(2), D(80000), D(160000), 3, 4]})
    fila = {"nivel": "80000", "compra_base": D(1), "venta_base": D(2), "compra_usd": D(80000),
            "venta_usd": D(160000), "compras": 5, "ventas": 4}
    assert R._cuadra(acc, [fila]) == "volumen exacto en los 1 niveles, operaciones NO: vivo 9 fuente 7"
    assert R._cuadra(acc, [{**fila, "compras": 3}]) is None


@pytest.mark.usefixtures("okx_encendido")
async def test_e_un_minuto_en_dos_filas_del_hueco_cierra_las_dos():
    """Una desconexion dentro de la parada: dos filas de data_gap con el minuto TS. Repuesto el hueco, las DOS pasan a
    recovered; una fila no se cierra mientras le quede un minuto sin 60 s (la 3 sigue mas alla de la ventana)."""
    base = Base()
    _planta(base)
    base.gaps.append({"id": 2, "venue": "okx_swap", "symbol": "BTC", "start_ts": TS + timedelta(seconds=20),
                      "end_ts": TS + timedelta(seconds=50), "status": "unrecoverable", "recovery_metadata": {},
                      "evidence_type": "disconnect"})
    base.gaps.append({"id": 3, "venue": "okx_swap", "symbol": "BTC", "start_ts": TS + timedelta(minutes=1),
                      "end_ts": TS + timedelta(minutes=9), "status": "unrecoverable", "recovery_metadata": {},
                      "evidence_type": "disconnect"})
    # la 3 llega al final de la ventana: sin una operacion de despues no se sabe si falta el final (LR8-B)
    await _repone(base, RedOkx([*FILAS_OKX, _okx(781, ms(TS, 310), "80040", "7", "buy")]))
    # HUE-1: la 3 ya no se queda entera con 4 de sus 8 minutos: se queda en los 4 que faltan, y los otros van en su trozo repuesto
    assert {g["id"]: g["status"] for g in base.gaps if g["id"] < 1000} == {1: "recovered", 2: "recovered", 3: "unrecoverable"}
    assert [g["recovery_metadata"]["repone"]["repuestos"] for g in base.gaps if g["status"] == "recovered"] == [2, 1, 4]
    assert [(g["start_ts"], g["end_ts"]) for g in base.gaps if g["id"] == 3] == [(TS + timedelta(minutes=5), TS + timedelta(minutes=9))]


@pytest.mark.usefixtures("okx_encendido")
async def test_d_un_minuto_parcial_con_mas_en_vivo_que_en_la_fuente_no_se_escribe():
    """Lo oido en vivo de un minuto parcial es un suelo: si la fuente trae menos (aqui, el vivo oyo DOS ventas a 80030
    y la fuente una), ese minuto no se escribe, la corrida lo dice y sale con 1; el resto del hueco si."""
    base = Base()
    _planta(base)
    t = TS + timedelta(minutes=1)
    base.celdas[("okx_swap", "BTC", t)] = {D(80030): [D(0), D(26), D(0), D(2080780), 0, 2]}
    base.cob[("okx_swap", "BTC", t)] = [20, 2, True]
    inf, log = await _repone(base, RedOkx(FILAS_OKX))
    assert [m["ts"] for m in inf["minutos"]] == [TS.isoformat()]
    assert "MENOS" in log and R.codigo(inf) == 1
    assert base.cob[("okx_swap", "BTC", t)] == [20, 2, True]
    assert base.gaps[0]["status"] == "unrecoverable"
