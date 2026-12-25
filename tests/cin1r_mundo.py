"""CIN1-R · lo que comparten sus pruebas: una hora oida, sumada por las sentencias del servicio y podada como la poda."""
from __future__ import annotations

import tempfile
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from bolsas_falsas import PRECIO, Una
from test_lr2_copia import SIN_ESCRITO
from test_orderflow_repone_pg import MIN, R, bd, dsn  # noqa: F401 -- fixtures

import orderflow_bordes as B  # isort: skip
from app import orderflow as OF

PASO = {"BTC": D(1), "ETH": D("0.1"), "SOL": D("0.01")}
TOTALES = ("orderflow_minuto", "orderflow_celda_hora", "orderflow_hora_hecha", "orderflow_minuto_hecha")
TODAS = (*TOTALES, "orderflow_celda", "orderflow_grande", "orderflow_cobertura", "data_gap", "orderflow_cinta")


@pytest.fixture
async def mundo(bd):  # noqa: F811
    await bd.execute("TRUNCATE orderflow_minuto, orderflow_celda_hora, orderflow_orden, orderflow_orden_hecha, orderflow_cinta, orderflow_paso")
    await bd.executemany("INSERT INTO orderflow_paso(symbol, paso) VALUES ($1, $2)", list(PASO.items()))
    yield bd


def op(activo: str, x: Una) -> OF.Op:
    return OF.Op(activo, x.ms, x.precio, x.base, x.precio * x.base, x.compra, f"vivo{x.ms}")


def reparte(total: D, n: int, ini: datetime, seg: float, px: D, paso: D, cada: float = 1.0) -> list[Una]:
    """`n` operaciones que suman `total` exacto, desde el segundo `seg`, de los dos lados y en varios niveles."""
    uno = D(1).scaleb(total.as_tuple().exponent)
    n = min(n, int(total / uno))
    if not n:
        return []
    pieza = (total / n // uno) * uno
    return [Una(ini + timedelta(seconds=seg + cada * i), px + i % 3 * paso, pieza if i < n - 1 else total - pieza * (n - 1), i % 2 == 0)
            for i in range(n)]


def entero(activo: str, t: datetime, n: int = 4) -> list[Una]:
    return reparte(D("0.0170") * (t.minute + 1), n, t, 3, PRECIO[activo], PASO[activo], 14.0)


async def guarda(bd, v: str, activo: str, t: datetime, ops: list[Una], segundos: int | None = 60) -> None:  # noqa: F811
    """Lo que el servicio habria guardado de ese minuto; `segundos` None: sin su fila de cobertura."""
    ini = int(t.timestamp())
    ((_, acc),) = R.por_minuto([op(activo, x) for x in ops], ini, ini + 60, PASO[activo], D(str(OF.carga_config()["grandes_usd"][activo])), v)
    if acc.celdas:
        await bd.execute(OF.REPONE_CELDAS_SQL, *map(list, zip(*[(t, v, activo, n, *c) for n, c in acc.celdas.items()], strict=True)))
    if acc.grandes:
        await bd.execute(OF.GRANDES_SQL, *map(list, zip(*acc.grandes, strict=True)))
    if segundos is not None:
        await bd.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) VALUES ($1, $2, $3, $4, $5, true)",
                         t, v, activo, segundos, acc.ops)


async def suma(bd, horas, activos=("BTC",)) -> None:  # noqa: F811
    """Las sentencias de suma_horas y suma_minutos, en su orden, para esas horas."""
    for h in sorted(horas):
        await OF._particion_hora(bd, None, h.date())
        await OF._particion_hora(bd, None, h.date(), "orderflow_minuto")
        for a in activos:
            await bd.execute("DELETE FROM orderflow_celda_hora WHERE symbol = $1 AND ts = $2", a, h)
            await bd.execute("DELETE FROM orderflow_minuto WHERE symbol = $1 AND ts >= $2 AND ts < $2 + interval '1 hour'", a, h)
            await bd.execute(OF.SUMA_HORA_SQL, a, h)
            await bd.execute(OF.MARCA_SQL, a, h, list(OF.VENUES_CELDA))
            n = int((await bd.execute(OF.SUMA_MINUTO_SQL, a, h)).split()[-1])
            await bd.execute(OF.MARCA_MINUTO_SQL, a, h, n)


async def poda(bd, corte: datetime) -> None:  # noqa: F811
    """La retencion a los 30 dias, con el corte en `corte`: las celdas y las filas de 60 s."""
    await bd.execute("DELETE FROM orderflow_celda WHERE ts < $1", corte)
    await bd.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1", corte)


async def foto(bd, tablas=TODAS) -> dict[str, list[str]]:  # noqa: F811
    """Las tablas enteras, con todas sus columnas menos el `escrito` de la cobertura, que deshacer pone a su hora (OPE1-N8)."""
    q = {t: SIN_ESCRITO if t == "orderflow_cobertura" else "x::text" for t in tablas}
    return {t: [f[0] for f in await bd.fetch(f"SELECT {q[t]} FROM {t} x ORDER BY 1")] for t in tablas}


async def totales(bd, con_grandes=True) -> dict[str, list[tuple]]:  # noqa: F811
    """Los dos totales de 400 dias, por su valor: 0.0170 es 0.017."""
    return {t: sorted(tuple(f)[:-1 if con_grandes else 9] if t == "orderflow_minuto" else tuple(f) for f in await bd.fetch(f"SELECT * FROM {t}"))
            for t in ("orderflow_minuto", "orderflow_celda_hora")}


async def baja(bd, red, lista, ahora, *, escribe=True, carpeta=None):  # noqa: F811
    lineas: list[str] = []
    with tempfile.TemporaryDirectory() as una:                    # sin copia no se escribe
        cuenta = await B.busca_lista(bd, red, lista, escribe=escribe, ahora=ahora, copias=carpeta or Path(una), log=lineas.append)
    return cuenta, "\n".join(lineas)


async def repon(bd, red, lista, ahora, *, n=2, escribe=True, carpeta=None):  # noqa: F811
    lineas: list[str] = []
    todos = [m for x in lista.values() for m in x]
    inf = await R.repone(bd, red, list(lista), min(todos), max(todos) + MIN, contraste_n=n, escribe=escribe, ahora=ahora, log=lineas.append,
                         copias=carpeta, lista=lista)
    return inf, "\n".join(lineas)


async def deshaz(bd, carpeta) -> None:  # noqa: F811
    for ruta in sorted(carpeta.glob("*.jsonl.gz"), reverse=True):
        await R.deshace(bd, ruta, escribe=True, log=lambda _: None)
