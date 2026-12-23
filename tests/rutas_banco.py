"""EL BANCO DE LAS PRUEBAS RUTA A RUTA (L69): la app entera, por HTTP, sobre una base con dato y sobre una vacia.

Cada tests/test_ruta_a_ruta_<grupo>.py declara los CASOS de un fichero de rutas (una entrada por ruta) y hereda de aqui
las cuatro pruebas de cada una (`pruebas(CASOS)`):
  con_dato     200, y las claves y los tipos de tests/formas_rutas.json; y no es lo mismo que contesta la base vacia;
  base_vacia   nunca un 5xx; las claves, los tipos y CADA CIFRA de tests/formas_rutas.json (una cifra nueva sin una sola
               fila es configuracion, cuenta de filas o inventada: hay que mirarla); y ningun juicio (neutral, long,
               normal...) que no este en `sin_medir`, con su causa. `sin_medir` es lo que hoy esta mal: SOLO ENCOGE;
  invalido     el parametro malo da su 4xx y ninguna fila;
  corte        si acepta hasta/as_of, tiene su peticion en tests/test_corte_unico.py, que prueba el corte.

Se sirve como en tools/compara_rutas.py: otro proceso, con el reloj de la app y el de la base plantados en el ultimo
miercoles a las 15:07:33Z (las sesiones y las fechas de la maquina -current_date- quedan siempre a menos de ocho dias).
La base con dato es la de tests/corte_unico_siembra.py, mas lo de tools/dato_sintetico.py, mas lo de aqui abajo. Todas
las peticiones de una base se hacen UNA vez por corrida: el primer proceso de xdist las hace y los demas leen el fichero.

    python tests/rutas_banco.py --escribe     # rehace formas_rutas.json con cuatro miercoles; TODO cambio se mira
"""

from __future__ import annotations

import asyncio
import fcntl
import json
import os
import re
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "tools"), str(RAIZ)]
import asyncpg  # noqa: E402
import compara_rutas as cr  # noqa: E402
from conftest import _borra, _con_base, _copia  # noqa: E402
from corte_unico_siembra import ACTIVO, siembra  # noqa: E402

FORMAS = RAIZ / "tests" / "formas_rutas.json"
A = "/" + "api" + "/"  # partido: un camino entero escrito en tests/ contaria como consumidor de la ruta en ARQUITECTURA/
# hojas que hablan de la respuesta y no del mercado: el grupo de un marco («long» = largo plazo) y los valores posibles
# de un campo en el glosario de app/field_disambiguation.py
ROTULOS = (".group", ".values[]")
JUICIO = re.compile(r"(neutral|neutro|neutra|mixto|mixta|mixed|long|short|alcista|bajista|lateral|normal|ninguna)", re.I)


@dataclass(frozen=True)
class Caso:
    """Lo que se pide a una ruta. En `q`, «T» es la ultima hora cerrada del reloj y «T-2h», dos horas antes."""

    q: dict[str, Any] = field(default_factory=dict)
    malo: dict[str, Any] | None = None  # el parametro invalido; None solo si la ruta no tiene parametros
    estado_malo: int = 422
    estado_vacia: int = 200
    no_lee_dato: str = ""  # por que contesta lo mismo con la base vacia
    sin_medir: dict[str, str] = field(default_factory=dict)  # campo mal servido con la base vacia -> por que; solo encoge


def camino(ruta: str) -> str:
    return ruta if ruta.startswith("/") else A + ruta


def url(ruta: str, q: dict[str, Any], reloj: datetime) -> str:
    hora = reloj.replace(minute=0, second=0, microsecond=0)

    def valor(v: Any) -> Any:
        m = re.fullmatch(r"T(?:-(\d+)h)?", v) if isinstance(v, str) else None
        return cr._iso(hora - timedelta(hours=int(m[1] or 0))) if m else v

    return camino(ruta) + ("?" + cr.urllib.parse.urlencode({k: valor(v) for k, v in q.items()}) if q else "")


# ------------------------------------------------------------------------------------------------------ las formas
OTRO = "(o)"  # en la forma de un objeto: lo que el campo es las veces que no es ese objeto


def _une(a: Any, b: Any) -> Any:
    """La union de dos formas de la misma hoja o del mismo objeto. «?» marca la clave que no sale siempre."""
    if a == b:
        return a
    if isinstance(a, dict) and isinstance(b, dict):
        fuera = {}
        for k in [*a, *(k for k in b if k not in a)]:
            corta = k.rstrip("?")
            va, vb = a.get(corta, a.get(corta + "?")), b.get(corta, b.get(corta + "?"))
            fija = corta in a and corta in b
            fuera[corta if fija else corta + "?"] = vb if va is None else va if vb is None else _une(va, vb)
        return fuera
    if isinstance(a, dict) or isinstance(b, dict):  # objeto unas veces y null (o lista vacia) otras
        objeto, hoja = (a, b) if isinstance(a, dict) else (b, a)
        tipos = {*_tipo(hoja).split("|"), *(x for x in objeto.get(OTRO, "").split("|") if x)}
        return {**objeto, OTRO: "|".join(sorted(tipos))}
    return "|".join(sorted({_tipo(x) for v in (a, b) for x in (v.split("|") if isinstance(v, str) else [v])}))


def _tipo(v: Any) -> str:
    """El tipo de una hoja de la forma, que en la base vacia puede ser la cifra misma."""
    return v if isinstance(v, str) else "num"


def forma(v: Any, cifras: bool = False) -> Any:
    """La forma de un cuerpo: sus claves y el tipo de cada hoja; con `cifras`, cada cifra tal cual. Las filas de una lista
    se unen en una; una clave que es una fecha, un numero o un instante se escribe «*»."""
    if isinstance(v, dict):
        fuera: dict[str, Any] = {}
        for k, x in v.items():
            clave = "*" if re.fullmatch(r"[-\d.:TZ+ ]+", k) else k
            f = forma(x, cifras)
            fuera[clave] = _une(fuera[clave], f) if clave in fuera else f
        return fuera or "{}"
    if isinstance(v, list):
        if not v:
            return "[]"
        filas = forma(v[0], cifras)
        for x in v[1:]:
            filas = _une(filas, forma(x, cifras))
        return {"[]": filas}
    if v is None or isinstance(v, bool):
        return "null" if v is None else "bool"
    if isinstance(v, (int, float)):
        return v if cifras else "num"
    return "texto"


def _suelta(v: Any) -> Any:
    """Las formas del fichero, con las claves hermanas de igual forma («5m,1h») otra vez una a una."""
    if not isinstance(v, dict):
        return v
    return {k: _suelta(x) for claves, x in v.items() for k in claves.split(",")}


def _junta(v: Any) -> Any:
    if not isinstance(v, dict):
        return v
    grupos: list[tuple[list[str], Any]] = []
    for k, x in sorted((k, _junta(x)) for k, x in v.items()):
        igual = next((g for g in grupos if g[1] == x and type(g[1]) is type(x)), None)
        if igual:
            igual[0].append(k)
        else:
            grupos.append(([k], x))
    return {",".join(ks): x for ks, x in grupos}


def difiere(espera: Any, hay: Any, donde: str = "") -> list[str]:
    """Lo que `hay` tiene que la forma escrita no admite, y lo que le falta."""
    if isinstance(espera, dict) and isinstance(hay, dict):
        firmes = {k.rstrip("?"): (k, x) for k, x in espera.items() if k != OTRO}
        otros = set(hay.get(OTRO, "").split("|")) - set(espera.get(OTRO, "").split("|")) - {""}
        dice = [f"{donde}: a veces es {sorted(otros)}"] if otros else []
        for k, (con, _) in firmes.items():
            if k not in hay and not con.endswith("?"):
                dice.append(f"{donde}.{k}: {'no sale siempre' if k + '?' in hay else 'falta'}")
        for k, x in hay.items():
            corta = k.rstrip("?")
            if k != OTRO and corta not in firmes:
                dice.append(f"{donde}.{corta}: clave nueva ({json.dumps(x, ensure_ascii=False)[:80]})")
            elif k != OTRO:
                dice += difiere(firmes[corta][1], x, f"{donde}.{corta}".lstrip("."))
        return dice
    if isinstance(espera, dict) and OTRO in espera:
        espera = espera[OTRO]
    if isinstance(espera, dict) or isinstance(hay, dict):
        era, es = ("un objeto" if isinstance(x, dict) else x for x in (espera, hay))
        return [f"{donde}: era {era}, es {es}"]
    if isinstance(espera, str) and set(_tipo(hay).split("|")) <= set(espera.split("|")):
        return []
    return [] if espera == hay and type(espera) is type(hay) else [f"{donde}: era {espera}, es {hay}"]


def juicios(v: Any, donde: str = "") -> dict[str, str]:
    """campo -> el juicio que dice (un texto que es solo «neutral», «long», «normal»...)."""
    if isinstance(v, dict):
        return {k: x for c, y in v.items() for k, x in juicios(y, f"{donde}.{c}".lstrip(".")).items()}
    if isinstance(v, list):
        return {k: x for y in v for k, x in juicios(y, donde + "[]").items()}
    return {donde: v} if isinstance(v, str) and JUICIO.fullmatch(v) and not donde.endswith(ROTULOS) else {}


def valores(v: Any, donde: str) -> list[Any]:
    """Los valores de un campo escrito como en `sin_medir`: «*» es cualquier clave y «[]», cada fila."""
    trozo, _, resto = donde.partition(".")
    if not donde:
        return [v]
    if trozo.endswith("[]"):
        base = trozo.removesuffix("[]")
        filas = (v or {}).get(base) if base else v
        return [y for x in filas or [] for y in valores(x, resto)]
    if not isinstance(v, dict):
        return []
    return [y for k in (v if trozo == "*" else [trozo]) if k in v for y in valores(v[k], resto)]


# ------------------------------------------------------------------------------------------------------- la siembra
def reloj_de(hoy: datetime) -> datetime:
    """El miercoles 15:07:33Z mas reciente que ya ha pasado."""
    dia = hoy - timedelta(days=(hoy.weekday() - 2) % 7)
    t = dia.replace(hour=15, minute=7, second=33, microsecond=0)
    return t if t <= hoy else t - timedelta(days=7)


async def _lo_que_falta(c: asyncpg.Connection, t: datetime) -> None:
    """Las tablas de dato que ni el corte unico ni el comparador plantan. NADA REAL."""
    from app.config import WS_SYMBOL_MAP

    columnas = ["price", "oi", "oi_chg_24h_pct", "oi_vol_24h_ratio", "vol_24h", "delta_3min", "cvd_session", "cvd_nyse_session", "cvd_spot_24h", "cvd_spot_session", "oi_bybit", "liq_ratio_24h", "cvd_diff_24h", "cvd_diff_ses", "fr_avg", "pfr_avg", "long_liq_24h", "short_liq_24h", "whale_intensity", "regime_score", "price_dir_1h", "btr_15m", "btr_1h", "btr_24h", "pfr_fr_div", "spot_vol_24h", "cvd_spot_imbalance_24h", "cvd_fut_imbalance_24h", "regime_logic_version"]
    cifras = [100_000.0, 1e9, 1.5, 0.2, 5e9, 1e5, 2e6, 1e6, 3e6, 1e6, 5e8, 2.0, 1e6, 5e5, 0.01, 0.012, 3e6, 1.5e6, 0.3, 40.0,
              1, 0.5, 0.52, 0.51, 0.002, 1e9, 0.1, 0.05, 3]
    marcas = ", ".join(f"${i + 3}" for i in range(len(columnas)))
    await c.executemany(
        f"INSERT INTO metrics_snapshot (ts, symbol, whale_label, regime_label, price_cutoff_at, metrics_cutoff_at,"
        f" {', '.join(columnas)}) VALUES ($1, $2, 'sintetico', 'sintetico', $1, $1, {marcas})",
        [(t - timedelta(minutes=5 * k, seconds=13), s, *cifras) for s in sorted(WS_SYMBOL_MAP) for k in range(3)])
    # el flujo por minuto de las ultimas 30 h, de las celdas ya sembradas, con sus horas marcadas
    await c.execute("""INSERT INTO orderflow_minuto SELECT ts, venue, symbol, sum(compra_usd), sum(venta_usd), sum(compra_base),
        sum(venta_base), sum(compras), sum(ventas), 1000, 500, 1, 1, 1000 FROM orderflow_celda
        WHERE ts >= $1::timestamptz - interval '30 hours' GROUP BY 1, 2, 3""", t)
    await c.execute("""INSERT INTO orderflow_minuto_hecha (ts, symbol, filas) SELECT date_bin('1 hour', ts, '2000-01-01 00:00Z'),
        symbol, count(*) FROM orderflow_minuto GROUP BY 1, 2""")
    for k in range(1, 8):
        dia = t.date() - timedelta(days=k)
        await c.executemany("INSERT INTO orderflow_tamano (dia, venue, symbol, compra, escalon, n, usd) VALUES ($1,$2,$3,$4,$5,3,$6)",
                            [(dia, v, ACTIVO, b, e, float(round(3 * 2 ** (e / 2)))) for v in ("binance_usdm", "binance_spot")
                             for b in (True, False) for e in (30, 36, 42)])
        await c.execute("INSERT INTO orderflow_tamano_hecha (dia, symbol, filas) VALUES ($1, $2, 12)", dia, ACTIVO)
    # T52-A: dos cambios que se contradicen, uno sin lado, uno retirado por un dato corregido, un corte de captura y lo que no se pudo mirar
    m = t.replace(second=0)
    await c.executemany("""INSERT INTO cambio (conocido_en, escrito_en, symbol, clase, de, a, lado, fuente, n, caso, version)
        VALUES ($1::timestamptz, $1::timestamptz + interval '40 seconds', $2, $3, $4, $5, $6, 'sintetico', 12, $7::text::jsonb, $8)""", [
        (m - timedelta(minutes=k), next(s for s, a in WS_SYMBOL_MAP.items() if a == ACTIVO), clase, de, a, lado,
         json.dumps({**caso, "motivo": "a_su_hora" if v == 1 else "reparada", "logica": "cambios-v2"}), v)
        for k, clase, de, a, lado, v, caso in (
            (52, "pasivo_1h", "nada", "acumulacion", 1, 1, {"parte_agresiva": 0.31, "precio_pct": 0.1, "spot": 1.2, "n": 12}),
            (27, "divergencia_1h", "nada", "bajista", -1, 1, {"n": 60}),
            (17, "salto_oi", "normal", "sube", 0, 1, {"z": 4.2, "cambio_pct": 1.4, "n": 8640}),
            (12, "funding_signo", "negativo", "positivo", 0, 1, {"tasa_8h_pct": 0.01, "cada_h": 8, "n": 1}),  # el cuarto de la hora: a `mas`
            (92, "rango", "fuera", "en rango", 0, 1, {"desde": 99_000.0, "hasta": 101_000.0, "n": 288}),
            (92, "rango", "fuera", "fuera", 0, 2, {"anula": 1}),
            (72, "hueco", "con datos", "sin datos de 2 de 9", 0, 1, {"inicio": (m - timedelta(minutes=77)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                                 "bolsas": ["binance_spot", "deribit_perp"], "n": 5}))])
    sin = [{"clase": "tendencia_1h", "desde": int(m.timestamp()) - 18000, "hasta": None, "motivo": "no ha llegado la última lectura de su fuente"},
           {"clase": "ballena", "desde": int(m.timestamp()) - 18000, "hasta": int(m.timestamp()) - 7200, "motivo": "hay un hueco en los datos que usa"}]
    await c.execute("INSERT INTO cambio_estado (symbol, mirado_en, sin_mirar) VALUES ($1, $2, $3::text::jsonb) ON CONFLICT (symbol)"
                    " DO UPDATE SET mirado_en = excluded.mirado_en, sin_mirar = excluded.sin_mirar",
                    next(s for s, a in WS_SYMBOL_MAP.items() if a == ACTIVO), t - timedelta(seconds=20), json.dumps(sin))


async def _prepara(origen: str, nombre: str, reloj: datetime, con_dato: bool) -> str:
    await _copia(origen, cr.urllib.parse.urlsplit(origen).path.lstrip("/"), nombre)
    dsn = _con_base(origen, nombre)
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    try:
        await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 3, 2)", reloj)
        if con_dato:
            await siembra(c, reloj, False)
            await _lo_que_falta(c, reloj)
    finally:
        await c.close()
    await cr._reloj_base(dsn, reloj.isoformat())
    return dsn


def sirve(origen: str, reloj: datetime, con_dato: bool, urls: list[str]) -> dict[str, Any]:
    nombre = f"ruta_a_ruta_{uuid.uuid4().hex[:10]}"
    try:
        dsn = asyncio.run(_prepara(origen, nombre, reloj, con_dato))
        if con_dato:
            cr.sintetico(dsn, reloj.isoformat(), set())
        with ThreadPoolExecutor(2) as hilos:  # dos procesos, mitad y mitad
            mitades = hilos.map(lambda us: cr.corre(RAIZ, dsn, reloj.isoformat(), us), (urls[::2], urls[1::2]))
            return {u: r for mitad in mitades for u, r in mitad.items()}
    finally:
        asyncio.run(_borra(origen, nombre))


# ------------------------------------------------------------------------------------------------------ las pruebas
def casos() -> dict[str, Caso]:
    """Todos los CASOS, de los ficheros de prueba (cada ruta, en el suyo)."""
    import importlib

    todos: dict[str, Caso] = {}
    for f in sorted(Path(__file__).parent.glob("test_ruta_a_ruta_*.py")):
        suyos = importlib.import_module(f.stem).CASOS
        assert not set(suyos) & set(todos), f"{f.name} repite {set(suyos) & set(todos)}"
        todos |= suyos
    return todos


def _peticiones(con_dato: bool, reloj: datetime) -> list[str]:
    """Las buenas; en la base vacia, tambien las invalidas (un parametro malo no llega a leer dato)."""
    cs = casos()
    buenas = [url(r, c.q, reloj) for r, c in cs.items()]
    return buenas if con_dato else buenas + [url(r, {**c.q, **c.malo}, reloj) for r, c in cs.items() if c.malo]


@pytest.fixture(scope="session")
def respuestas(tmp_path_factory):
    """respuestas(con_dato) -> (reloj, {url: respuesta}); cada base se sirve una sola vez para todos los procesos."""
    origen = os.environ.get("TEST_DATABASE_URL")
    if not origen:
        pytest.skip("TEST_DATABASE_URL is not configured")
    comun = tmp_path_factory.getbasetemp()
    comun = comun.parent if os.environ.get("PYTEST_XDIST_WORKER") else comun
    memoria: dict[bool, tuple[datetime, dict[str, Any]]] = {}

    def da(con_dato: bool) -> tuple[datetime, dict[str, Any]]:
        if con_dato not in memoria:
            fichero = comun / f"ruta_a_ruta_{'dato' if con_dato else 'vacia'}.json"
            with open(fichero.with_suffix(".candado"), "w") as candado:
                fcntl.flock(candado, fcntl.LOCK_EX)
                if not fichero.exists():
                    reloj = reloj_de(datetime.now(UTC))
                    try:
                        r = sirve(origen, reloj, con_dato, _peticiones(con_dato, reloj))
                    except Exception as e:  # los demas procesos no lo repiten: caen con lo mismo
                        r = {"fallo": f"{type(e).__name__}: {e}"}
                    fichero.write_text(json.dumps([reloj.isoformat(), r]), encoding="utf-8")
            reloj, r = json.loads(fichero.read_text(encoding="utf-8"))
            memoria[con_dato] = datetime.fromisoformat(reloj), r
        assert "fallo" not in memoria[con_dato][1], memoria[con_dato][1]["fallo"]
        return memoria[con_dato]

    return da


def _sin_reloj(cuerpo: Any) -> Any:
    return json.loads(re.sub(r'"\d{4}-\d\d-\d\dT[\d:.+Z]+"', '"T"', json.dumps(cuerpo)))


def juzga_con_dato(ruta: str, caso: Caso, dato: dict[str, Any], vacia: dict[str, Any], escrita: Any) -> list[str]:
    if dato["estado"] != 200:
        return [f"da {dato['estado']}: {str(dato['cuerpo'])[:200]}"]
    igual = _sin_reloj(dato["cuerpo"]) == _sin_reloj(vacia["cuerpo"])
    dice = [] if igual == bool(caso.no_lee_dato) else [
        "con dato contesta lo mismo que sin el: la siembra no le llega" if igual else "ya lee dato: quita no_lee_dato"]
    return dice + difiere(_suelta(escrita), forma(dato["cuerpo"]))


def juzga_vacia(ruta: str, caso: Caso, vacia: dict[str, Any], escrita: Any) -> list[str]:
    if vacia["estado"] != caso.estado_vacia:
        return [f"sin una fila da {vacia['estado']}: {str(vacia['cuerpo'])[:200]}"]
    cuerpo = vacia["cuerpo"]
    eco = {str(v).lower() for v in caso.q.values()}
    tapa = {k for k in juicios(cuerpo) for c in caso.sin_medir if re.fullmatch(re.escape(c).replace(r"\*", r"[^.]+"), k)}
    dice = [f"{k}: dice «{x}» sin una fila medida" for k, x in juicios(cuerpo).items() if k not in tapa and x.lower() not in eco]
    dice += [f"sin_medir[{c}]: ya no sale; quitalo" for c in caso.sin_medir
             if not any(isinstance(x, (int, float)) or juicios(x) for x in valores(cuerpo, c))]
    return dice + difiere(_suelta(escrita), forma(cuerpo, cifras=True))


def juzga_invalido(caso: Caso, r: dict[str, Any]) -> list[str]:
    cuerpo = r["cuerpo"]
    dice = [] if r["estado"] == caso.estado_malo else [f"{caso.malo} da {r['estado']}, no {caso.estado_malo}"]
    explica = isinstance(cuerpo, dict) and bool(cuerpo.get("detail") or cuerpo.get("error"))
    return dice + ([] if explica and set(cuerpo) <= {"detail", "error", "faltan"} else [f"no dice que falla: {str(cuerpo)[:120]}"])


def pruebas(suyos: dict[str, Caso]) -> tuple[Any, Any, Any, Any]:
    """Las cuatro pruebas de cada ruta de `suyos`; el fichero que las pide las cuelga de sus nombres."""
    escritas = json.loads(FORMAS.read_text(encoding="utf-8")) if FORMAS.exists() else {}
    todas = pytest.mark.parametrize("ruta", list(suyos))

    @todas
    def test_con_dato(ruta, respuestas):
        (reloj, dato), (_, vacia) = respuestas(True), respuestas(False)
        u = url(ruta, suyos[ruta].q, reloj)
        dice = juzga_con_dato(ruta, suyos[ruta], dato[u], vacia[u], escritas[ruta]["con_dato"])
        assert not dice, "\n".join([u, *dice[:40]])

    @todas
    def test_base_vacia(ruta, respuestas):
        reloj, vacia = respuestas(False)
        u = url(ruta, suyos[ruta].q, reloj)
        dice = juzga_vacia(ruta, suyos[ruta], vacia[u], escritas[ruta]["vacia"])
        assert not dice, "\n".join([u, *dice[:40]])

    con_malo = [r for r, c in suyos.items() if c.malo]

    @pytest.mark.parametrize("ruta", con_malo)
    def test_invalido(ruta, respuestas):
        reloj, vacia = respuestas(False)
        u = url(ruta, {**suyos[ruta].q, **suyos[ruta].malo}, reloj)
        dice = juzga_invalido(suyos[ruta], vacia[u])
        assert not dice, "\n".join([u, *dice])

    def test_corte():
        from test_corte_unico import PETICIONES, rutas_con_corte

        import app.api as api

        con_corte = {r for r in rutas_con_corte(api.app) if r in suyos}
        assert con_corte <= set(PETICIONES), f"sin prueba de corte: {sorted(con_corte - set(PETICIONES))}"

    return test_con_dato, test_base_vacia, test_invalido if con_malo else None, test_corte


def _texto(v: Any, sangria: str = "") -> str:
    """JSON con una linea por objeto que quepa en 120 columnas: el diff ensena el campo que cambia."""
    plano = json.dumps(v, ensure_ascii=False)
    if not isinstance(v, dict) or (len(sangria) + len(plano) <= 118 and sangria):
        return plano
    dentro = sangria + " "
    return "{\n" + ",\n".join(f"{dentro}{json.dumps(k, ensure_ascii=False)}: {_texto(x, dentro)}" for k, x in v.items()) + f"\n{sangria}}}"


def escribe(relojes: list[datetime]) -> None:
    origen, cs = os.environ["TEST_DATABASE_URL"], casos()
    with ThreadPoolExecutor(4) as hilos:
        pide = {(t, d): hilos.submit(sirve, origen, t, d, _peticiones(d, t)) for t in relojes for d in (True, False)}
        r = {k: f.result() for k, f in pide.items()}
    fuera: dict[str, Any] = {}
    for ruta, caso in sorted(cs.items()):
        fuera[ruta] = {}
        for d, nombre in ((True, "con_dato"), (False, "vacia")):
            unidas = None
            for t in relojes:
                x = forma(r[t, d][url(ruta, caso.q, t)]["cuerpo"], cifras=not d)
                unidas = x if unidas is None else _une(unidas, x)
            fuera[ruta][nombre] = _junta(unidas)
    FORMAS.write_text(_texto(fuera) + "\n", encoding="utf-8")


if __name__ == "__main__" and sys.argv[1:] == ["--escribe"]:
    import rutas_banco  # el modulo de verdad: el Caso de los ficheros de prueba es el suyo, no el de __main__

    rutas_banco.escribe([rutas_banco.reloj_de(datetime.now(UTC) - timedelta(days=d)) for d in (0, 7, 14, 21)])
