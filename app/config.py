from __future__ import annotations

import json
import math
import os
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from decimal import Decimal
from functools import lru_cache
from ipaddress import ip_network
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


@dataclass(frozen=True, slots=True)
class MarketSymbol:
    symbol: str
    base_asset: str
    futures_pair: str
    bybit_oi_symbol: str
    spot_pair: str
    spot_history_symbol: str
    whale_threshold_usd: float
    large_trade_threshold_usd: float


# Catálogo único por defecto. Los umbrales reproducen los valores actuales; no son una
# recalibración. MARKET_SYMBOL_CATALOG_FILE puede apuntar a un JSON versionado que extienda o
# reemplace estas filas sin contener credenciales.
DEFAULT_MARKET_CATALOG = (
    MarketSymbol(
        "BTCUSDT_PERP.A", "BTC", "BTCUSDT", "BTCUSDT.6", "BTCUSDT", "BTCUSD.A",
        5_000_000.0, 1_000_000.0,
    ),
    MarketSymbol(
        "ETHUSDT_PERP.A", "ETH", "ETHUSDT", "ETHUSDT.6", "ETHUSDT", "ETHUSD.A",
        1_000_000.0, 400_000.0,
    ),
    MarketSymbol(
        "SOLUSDT_PERP.A", "SOL", "SOLUSDT", "SOLUSDT.6", "SOLUSDT", "SOLUSD.A",
        200_000.0, 150_000.0,
    ),
)


def _rechaza_nombres_que_chocan(items: Iterable[MarketSymbol]) -> None:
    """Una peticion nombra la fila por el simbolo o por el activo, en mayusculas (SIMBOLO_POR_NOMBRE y ACTIVO_POR_NOMBRE,
    abajo): si dos filas distintas comparten uno de esos nombres, la ultima se quedaria con las peticiones de la otra."""
    duena: dict[str, MarketSymbol] = {}
    for item in items:
        for nombre in (item.symbol, item.base_asset):
            otra = duena.setdefault(str(nombre).upper(), item)
            if otra != item:
                raise ValueError(
                    f"catalogo de simbolos ambiguo: {otra.symbol} (activo {otra.base_asset}) y {item.symbol} "
                    f"(activo {item.base_asset}) responden los dos al nombre {str(nombre).upper()}"
                )


def load_market_catalog(path: str | os.PathLike[str] | None = None) -> tuple[MarketSymbol, ...]:
    catalog = {item.symbol: item for item in DEFAULT_MARKET_CATALOG}
    leidas: list[MarketSymbol] = []  # todas las filas del fichero, tambien la que otra con su mismo simbolo pisa
    if path:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != 1:
            raise ValueError("market symbol catalog must be an object with version=1")
        mode = payload.get("mode", "extend")
        if mode not in {"extend", "replace"}:
            raise ValueError("market symbol catalog mode must be extend or replace")
        rows = payload.get("symbols")
        if not isinstance(rows, list):
            raise ValueError("market symbol catalog symbols must be a list")
        if mode == "replace":
            catalog.clear()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("market symbol catalog rows must be objects")
            item = MarketSymbol(**row)
            catalog[item.symbol] = item
            leidas.append(item)

    items = tuple(catalog.values())
    if not items:
        raise ValueError("market symbol catalog cannot be empty")
    for item in items:
        values = asdict(item)
        if any(not isinstance(values[field], str) or not values[field].strip() for field in (
            "symbol", "base_asset", "futures_pair", "bybit_oi_symbol", "spot_pair",
            "spot_history_symbol",
        )):
            raise ValueError("market symbol identifiers cannot be empty")
        if (
            not math.isfinite(item.whale_threshold_usd)
            or not math.isfinite(item.large_trade_threshold_usd)
            or item.whale_threshold_usd <= 0
            or item.large_trade_threshold_usd <= 0
        ):
            raise ValueError("market symbol thresholds must be positive")
    _rechaza_nombres_que_chocan((*items, *leidas))  # cubre tambien el activo repetido
    for field in (
        "futures_pair",
        "bybit_oi_symbol",
        "spot_pair",
        "spot_history_symbol",
    ):
        values = [getattr(item, field) for item in items]
        if len(values) != len(set(values)):
            raise ValueError(f"market symbol catalog has duplicate {field}")
    return items


def resolve_project_root(
    module_file: str | os.PathLike[str] = __file__,
    deployment_root: str | os.PathLike[str] = "/opt/coinalyze",
) -> Path:
    source_root = Path(module_file).resolve().parents[1]
    return source_root if (source_root / "config").is_dir() else Path(deployment_root)


_PROJECT_ROOT = resolve_project_root()


def resolve_market_catalog_path(configured_path: str | None = None) -> str:
    configured = (configured_path or "").strip()
    if configured:
        path = Path(configured)
        return str(path if path.is_absolute() else _PROJECT_ROOT / path)
    versioned_path = _PROJECT_ROOT / "config" / "market_symbols.json"
    return str(versioned_path) if versioned_path.is_file() else ""


MARKET_SYMBOL_CATALOG_FILE = resolve_market_catalog_path(
    os.environ.get("MARKET_SYMBOL_CATALOG_FILE")
)
MARKET_SYMBOL_CATALOG = load_market_catalog(MARKET_SYMBOL_CATALOG_FILE or None)
SUPPORTED_SYMBOLS = tuple(item.symbol for item in MARKET_SYMBOL_CATALOG)
WS_SYMBOL_MAP = {item.symbol: item.base_asset for item in MARKET_SYMBOL_CATALOG}
# T19 · UN CONVENIO DE SIMBOLO: toda ruta acepta el simbolo canonico (BTCUSDT_PERP.A) y el activo (BTC), en mayusculas o
# minusculas, y los lleva a la misma fila del catalogo: al simbolo (app/rutas/comun.py validate_symbol) o, en las que
# leen por activo (orderflow, libro, derivados), al activo (activo_pedido). Lo que no esta pasa tal cual (en mayusculas)
# y cada ruta lo rechaza con su error de hoy. Se leen con .get(x, x): K20-rellena sabe seguirlo.
SIMBOLO_POR_NOMBRE: dict[str, str] = {}
ACTIVO_POR_NOMBRE: dict[str, str] = {}
for _item in MARKET_SYMBOL_CATALOG:
    for _nombre in (_item.symbol, _item.base_asset):
        SIMBOLO_POR_NOMBRE[_nombre.upper()] = _item.symbol
        ACTIVO_POR_NOMBRE[_nombre.upper()] = _item.base_asset
del _item, _nombre


def activo_pedido(nombre: str) -> str:
    pedido = nombre.upper()
    return ACTIVO_POR_NOMBRE.get(pedido, pedido)

BYBIT_SYMBOL_MAP = {item.symbol: item.bybit_oi_symbol for item in MARKET_SYMBOL_CATALOG}
SPOT_PAIR_MAP = {item.base_asset: item.spot_pair for item in MARKET_SYMBOL_CATALOG}
SPOT_HISTORY_MAP = {item.symbol: item.spot_history_symbol for item in MARKET_SYMBOL_CATALOG}
FUTURES_PAIR_MAP = {item.symbol: item.futures_pair for item in MARKET_SYMBOL_CATALOG}
PAIR_SYMBOL_MAP = {item.futures_pair: item.symbol for item in MARKET_SYMBOL_CATALOG}
WHALE_THRESHOLD_MAP = {
    item.base_asset: item.whale_threshold_usd for item in MARKET_SYMBOL_CATALOG
}
LARGE_TRADE_THRESHOLD_MAP = {
    item.symbol: item.large_trade_threshold_usd for item in MARKET_SYMBOL_CATALOG
}
# HORA_MARGEN de app/orderflow.py, en segundos: las horas de orderflow se suman y marcan cerradas hace al menos esto.
ORDERFLOW_HORA_MARGEN_S = 600
# Cubos de 5 s que necesita la ventana de 3 min del scalp (de 36) para medir movimiento y absorcion.
# Valor ELEGIDO: dos tercios de la ventana. En la muestra de 140 (12-14, 12 h de domingo) el minimo por
# ventana fue 34 en BTC/ETH y 22 en SOL, por debajo de 24 el 0,2 % de las de SOL (5 s sin operaciones).
# Constante y no variable de entorno: forma parte de la logica versionada de la senal.
SCALP_VENTANA_3M_CUBOS_MIN = 24

# L5b · la respuesta del proveedor, juzgada en UNA pasada, por serie y por activo. La fraccion decide corta= en el detalle
# (y, en ohlcv, tambien el estado de la ingesta sobre los ultimos 40 min); los ausentes, el estado de la ingesta.
# Fraccion minima (0-1) de cubos distintos que tienen que volver: el 12-18 volvieron de 1 a 18 de 288 durante 7 h con el latido en ok.
LATIDO_COBERTURA_MIN = 0.90
# Cubos de 5 min cerrados, los mas nuevos, ausentes a la vez (OI, financiacion y prevista): 3 = 15 min; con 1 o 2 aun no es un corte.
LATIDO_AUSENTES_DENSA = 3
# Lo mismo en long/short: 6 = 30 min, porque su fuente salta cubos a diario (BTC y ETH traen 276-286 de 288; SOL, 234-262).
LATIDO_AUSENTES_LONG_SHORT = 6
# Cubos de 5 min seguidos sin liquidaciones hasta el corte: 36 = 3 h; un cubo vacio es normal (se llena el 64 % en BTC y ETH, el 44 % en SOL).
LATIDO_VACIOS_LIQUIDACIONES = 36

# Frescura de las patas realtime. Vivian en app/scalp_logic.py (que las reexporta): K132 congela su tamano.
CLOCK_TOLERANCE_SECONDS = 0.5
"""Margen para desajustes menores de reloj entre el exchange y este host.

Medido: la edad de ambas patas ronda 5-9 s POSITIVOS, asi que un margen estrecho no
produce falsos positivos. No se acepta
como "muy fresco": una edad negativa nunca es una lectura valida.
"""

REALTIME_STALE_SECONDS = 30.0
"""Edad maxima de un evento realtime antes de considerarlo no utilizable.

Medido el 2026-08-06 sobre 2 h y los 6 feeds (fut/spot x BTC/ETH/SOL): el hueco entre
buckets de 5 s tiene p99 de 5-10 s y maximo 20 s, y la edad del ultimo evento ronda 8-9 s.
Nada en operacion normal pasa de 30 s, asi que cruzarlo es caida del collector, no calma.
"""


def realtime_leg_fresh(event_ms: float | None, now_ms: float | None) -> bool:
    """La puerta de edad de basis_quality aplicada a UNA pata; sin evento o sin reloj, no esta fresca."""
    if event_ms is None or now_ms is None:
        return False
    return -CLOCK_TOLERANCE_SECONDS <= (now_ms - event_ms) / 1000.0 <= REALTIME_STALE_SECONDS


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    API_KEY: str = ""
    COINALYZE_BASE_URL: str = "https://api.coinalyze.net/v1"
    INGEST_INTERVAL_SECONDS: int = Field(default=60, ge=60, le=60)
    COINALYZE_RATE_LIMIT_UNITS: int = Field(default=35, ge=1, le=40)
    EXTERNAL_MACRO_ENABLED: bool = True
    EXTERNAL_MACRO_REFRESH_SECONDS: int = Field(default=3600, ge=900, le=21600)
    # T34 · el calendario (macro_event) se guarda para estudios de evento (~2 anos); antes se borraba a los 30 dias.
    MACRO_EVENT_RETENTION_DAYS: int = Field(default=800, ge=30, le=3650)
    # T34 · el OI de opciones de Deribit por vencimiento y strike, una foto por hora (app/opciones_oi.py).
    OPCIONES_OI_ENABLED: bool = True
    OPCIONES_OI_RETENTION_DAYS: int = Field(default=400, ge=30, le=3650)
    # T41 PR-4 · el ratio de posiciones de las cuentas grandes de Binance, cada 15 min (app/ratio_posiciones.py).
    RATIO_POSICIONES_ENABLED: bool = True
    # Opcional: las series oficiales y el calendario funcionan sin credenciales.
    # CoinGlass solo añade la pata de flujos ETF cuando el operador configura su clave.
    COINGLASS_API_KEY: str = ""

    PG_HOST: str = "127.0.0.1"
    PG_PORT: int = Field(default=5432, ge=1, le=65535)
    PG_DB: str = "coinalyze"
    PG_USER: str = "coinalyze"
    PG_PASSWORD: str = ""
    PG_POOL_MIN: int = Field(default=1, ge=1, le=10)
    PG_POOL_MAX: int = Field(default=4, ge=1, le=30)
    PG_SSLMODE: str = "disable"

    COLLECTOR_SHARD_INDEX: int = Field(default=0, ge=0)
    COLLECTOR_SHARD_COUNT: int = Field(default=1, ge=1)

    API_HOST: str = "127.0.0.1"
    API_PORT: int = Field(default=8000, ge=1, le=65535)
    API_INTERNAL_TOKEN: str = ""
    API_INTERNAL_ALLOWED_CIDRS: Annotated[tuple[str, ...], NoDecode] = (
        "127.0.0.1/32",
        "::1/128",
        "10.10.100.0/28",
    )
    METRICS_ENABLED: bool = True
    LOG_LEVEL: str = "INFO"
    TRUSTED_HOSTS: Annotated[tuple[str, ...], NoDecode] = ("127.0.0.1", "localhost")

    SCALP_ENABLED: bool = True
    SCALP_FLUSH_SECONDS: int = Field(default=2, ge=1, le=10)
    SCALP_ORDERBOOK_FLUSH_SECONDS: int = Field(default=2, ge=1, le=10)
    SCALP_TRADE_RETENTION_HOURS: int = Field(default=6, ge=1, le=72)
    # futures_trades_agg alimenta el CVD diario de futuros restringido a Binance+Bybit.
    # La sesion NYSE dura 24h y el job diario corre cada hora, asi que hay que cubrirla
    # entera con holgura. Va separado de SCALP_TRADE_RETENTION_HOURS porque los buckets
    # de 1 min son ~300x mas baratos de retener que los de 5 s.
    SCALP_MINUTE_RETENTION_HOURS: int = Field(default=168, ge=26, le=168)
    SCALP_ORDERBOOK_RETENTION_HOURS: int = Field(default=6, ge=1, le=72)
    # liquidations_realtime con SU retencion (campana 150): ~360 kB por dia en 140 (particion p20261107), 30 dias
    # ~11 MB. Antes colgaba de SCALP_TRADE_RETENTION_HOURS (12 h en 140) y no habia ni un dia sobre el precio.
    # Fase 2 PR 1: 400 dias (~150 MB a ese ritmo). Con 30 cada dia se perdia uno, y el evento suelto no se puede pedir
    # despues a la fuente; el colector dice la efectiva al arrancar (liq_realtime_retention_days=N).
    LIQ_REALTIME_RETENTION_DAYS: int = Field(default=400, ge=1, le=730)
    SCALP_SIGNAL_INTERVAL_SECONDS: int = Field(default=10, ge=2, le=60)
    # DECIDE: 30 dias en la base (8.7 MB por dia en 140, campana 147); lo anterior vive en el archivo del nodo
    # (tools/archivo/archiva.sh). 720 es el tope de este Field.
    SCALP_SIGNAL_RETENTION_HOURS: int = Field(default=720, ge=1, le=720)
    SIGNAL_RETENTION_DAYS: int = Field(default=365, ge=180, le=3650)
    TRADESTORE_MAX_BUCKET_MINUTES: int = Field(default=20, ge=5, le=240)
    TRADESTORE_MAX_BUCKETS_PER_KEY: int = Field(default=30, ge=5, le=240)
    BINANCE_BOOK_MAX_EVENT_LAG_SECONDS: int = Field(default=10, ge=2, le=60)
    BINANCE_BOOK_STALE_SECONDS: int = Field(default=15, ge=3, le=120)
    # 3600 y no 300: depth10@100ms es un snapshot parcial -set_snapshot reemplaza el libro
    # entero en cada mensaje-, asi que no hay estado incremental que un reciclado por reloj
    # tenga que reparar, y el libro rancio ya lo cubren las dos variables de arriba, que
    # miran EVIDENCIA. El 300 heredado costaba 7577 handshakes en 30 dias contra una red
    # que desde el 2026-09-02 pierde el 35-50 % de ellos. Ver harness/checks/K85.
    # Y 82800 (23 h) y no 3600: cada corte deja corto un minuto, y con uno por hora ninguna hora de futuros estaba entera. Binance cierra
    # a las 24 h. Lo que el corte curaba de paso, un canal callado, lo mira corta_binance_mudo (app/scalp_collector.py).
    BINANCE_BOOK_FORCE_RECONNECT_SECONDS: int = Field(default=82_800, ge=60, le=86_400)

    HARD_DATA_RETENTION_DAYS: int = Field(default=14, ge=2, le=365)
    HTF_DATA_RETENTION_DAYS: int = Field(default=1500, ge=30, le=3650)
    SNAPSHOT_RETENTION_DAYS: int = Field(default=30, ge=2, le=730)
    REALTIME_RETENTION_HOURS: int = Field(default=2, ge=1, le=48)
    # OF-1 · app/orderflow.py. La cinta es la que manda en disco (cada operacion de nueve mercados).
    # La cobertura de los minutos completos se poda con las celdas; la de los incompletos no se poda.
    # F2 PR 6 (T7a): la cinta ya no se retiene por horas (ORDERFLOW_TAPE_RETENTION_HOURS se quito; si sigue en el
    # entorno se ignora y app/orderflow.py lo avisa al arrancar). Guarda hoy y ayer (UTC) enteros y tira anteayer
    # entera cuando el MANIFIESTO del archivo (tools/archivo/archiva.sh) lista sus 24 horas, o a las 72 h.
    ORDERFLOW_TAPE_MANIFEST_PATH: str = "/var/lib/coinalyze/archivo/MANIFIESTO.tsv"
    # F2 PR 6b: vencida (72 h) sin archivar, la hija solo se tira si el disco de la base tiene menos de estos GB libres.
    ORDERFLOW_CINTA_DISCO_MIN_GB: int = Field(default=20, ge=0, le=100000)
    ORDERFLOW_CINTA_DISCO_RUTA: str = "/var/lib/postgresql"
    ORDERFLOW_CELL_RETENTION_DAYS: int = Field(default=30, ge=1, le=365)
    # L3b · Un dia entra en el histograma de tamanos por el VOLUMEN que le falta, no por los segundos (juzga_dia de
    # app/orderflow.py). Los dos limites son partes de 1 del volumen estimado del dia y valen incluidos. En 65 dias de
    # los tres activos ninguno cae entre el 3,9 y el 5,7 % por tipo; con un dia asi en la semana el umbral se mueve como
    # mucho un 2,6 %, y con los siete, un 4,1 %. ORDERFLOW_DIA_COBERTURA_MIN (99 % de los segundos de cada venue) se
    # quito; si sigue en el entorno se ignora y app/orderflow.py lo avisa al arrancar.
    ORDERFLOW_DIA_FALTA_TIPO_MAX: Decimal = Field(default=Decimal("0.05"), gt=0, lt=1)
    # Por venue, el doble: el peor dia que pasa pierde ahi un 7,8 %. Sin este limite, un venue pequeno podria faltar
    # entero sin que lo notara su tipo.
    ORDERFLOW_DIA_FALTA_VENUE_MAX: Decimal = Field(default=Decimal("0.10"), gt=0, lt=1)
    # Parte de 1 de las 1.440 velas de 1 min del dia (las del perpetuo de Binance, que pesan cada minuto) que hacen falta
    # para juzgarlo; vale incluida: con 0,99, 1.426 velas. Un minuto sin vela pesa la media del dia: una hora sin escucha
    # y sin sus velas sale por un 4,17 % aunque moviera el 11,54 %, y dos horas flojas, por un 8,33 % en vez de un 2,22 %.
    # Con 0,95 podian faltar 72 velas sin esperar a nadie: la cuenta las ve como un 5,00 %, que pasa el limite de tipo, y
    # los 72 minutos seguidos mas movidos de un dia pesan hasta un 17,5 %. Las 14 que deja faltar 0,99 pesan como mucho un
    # 8,1 % (18 dias enteros de la muestra, los tres activos).
    # Un dia marcado no se vuelve a juzgar, asi que con menos velas se espera a las que faltan hasta las 21 h del final
    # del dia (o antes si acaba ORDERFLOW_DIA_ESPERA_H); desde ahi lo juzga con las que haya la primera de las tres vueltas
    # que aun tienen la cinta segura (21:11, 22:11 y 23:11), y el log dice cuantas. Hasta 14 velas que falten no hacen esperar a nadie.
    ORDERFLOW_DIA_VELAS_MIN: Decimal = Field(default=Decimal("0.99"), gt=0, le=1)
    # Horas desde el FINAL del dia UTC que se espera, como mucho, a sus 24 horas sumadas por minuto y a su primera vela;
    # despues se da por perdido y se dice que faltaba. LO QUE ACABA LA ESPERA DE VERDAD ES LA CINTA, no este numero: con el
    # archivo al dia _poda_cinta la tira en la vuelta de las 00:11 UTC, a las 24 h 11 min del final, y lo hace ANTES de
    # que esa vuelta mire el dia. La ultima ocasion es la de las 23:11, a las 23 h 11 min; lo que llegue despues no lo
    # salva. Las 48 solo mandan si el archivo va atrasado y la cinta sigue ahi. Mas de 72 no sirve: a esa edad la cinta ya
    # esta vencida.
    ORDERFLOW_DIA_ESPERA_H: int = Field(default=48, ge=1, le=72)
    # OF-1b · orderflow_celda_hora en 140 (12-13), 801 MB en 26 particiones, ~31 MB/dia y ~12,4 GB a 400 dias.
    ORDERFLOW_CELL_HOUR_RETENTION_DAYS: int = Field(default=400, ge=1, le=3650)
    ORDERFLOW_LARGE_RETENTION_DAYS: int = Field(default=365, ge=1, le=3650)
    # N1 · el flujo por minuto (orderflow_minuto) y su marca. ~38.880 filas al dia (1.440 x 9 x 3); ge=30: nunca
    # menos que las celdas de las que sale (P22: lo que no se suma antes de su poda no se recupera).
    ORDERFLOW_MINUTE_RETENTION_DAYS: int = Field(default=400, ge=30, le=3650)
    # T41 PR-1 · las ordenes grandes reconstruidas desde la cinta (orderflow_orden) y su marca. P1 del operador en 140
    # (12-11): ~3.800 ordenes/h los 3 activos, ~90 mil filas al dia (~23 MB a 250 B; ~9 GB a 400 d). ge=30, como N1.
    ORDERFLOW_ORDER_RETENTION_DAYS: int = Field(default=400, ge=30, le=3650)
    # La vuelta horaria de orderflow (poda()) empieza a la hora en punto + este margen, por el reloj de pared. Tiene que
    # pasar de HORA_MARGEN: la vuelta solo suma y marca las horas cerradas hace mas de HORA_MARGEN, y con un margen
    # menor (120 s, 12-14) la hora que cerro a HH:00 se marcaba en la vuelta siguiente, a los 62 min del cierre.
    ORDERFLOW_VUELTA_MARGEN_S: int = Field(default=ORDERFLOW_HORA_MARGEN_S + 60, le=3599)
    # OF-4a · app/libro.py. Las fotos del libro: 3 dias caben en 3 GiB aun con todas las fotos a banda llena (2.37 GiB;
    # con lo medido, 1.68). 4 serian 3.16 a banda llena (P2 de la campana 144). La cobertura de los minutos completos se
    # poda con ellas y la de los incompletos no se poda.
    LIBRO_RETENTION_DAYS: int = Field(default=3, ge=1, le=90)
    # T30a (fase 2, PR 9) · app/derivados.py: 90 dias en caliente (diseno fase 2, pieza 1); lo viejo, al archivo horario.
    DERIVADOS_RETENTION_DAYS: int = Field(default=90, ge=1, le=400)
    LIBRO_MINUTO_RETENTION_DAYS: int = Field(default=400, ge=1, le=3650)
    # L67 · lo que se anade y se quita del libro por minuto (libro_reposicion), 38.880 filas al dia: igual que libro_minuto.
    LIBRO_REPOSICION_RETENTION_DAYS: int = Field(default=400, ge=1, le=3650)
    DAILY_LOOKBACK_DAYS: int = Field(default=13, ge=2, le=60)
    DAILY_SESSION_RETENTION_DAYS: int = Field(
        default=0, ge=0, le=3650
    )  # 0 = conservar indefinidamente

    SYMBOLS: Annotated[tuple[str, ...], NoDecode] = SUPPORTED_SYMBOLS

    @field_validator("SYMBOLS", "TRUSTED_HOSTS", "API_INTERNAL_ALLOWED_CIDRS", mode="before")
    @classmethod
    def parse_csv_or_json(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("[") and text.endswith("]"):
                import json

                parsed = json.loads(text)
                if not isinstance(parsed, list):
                    raise ValueError("Expected JSON list")
                return tuple(str(item).strip() for item in parsed if str(item).strip())
            return tuple(item.strip() for item in text.split(",") if item.strip())
        return value

    @field_validator("SYMBOLS")
    @classmethod
    def validate_symbols(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        unknown = sorted(set(value) - set(SUPPORTED_SYMBOLS))
        if unknown:
            raise ValueError(f"Unsupported symbols: {', '.join(unknown)}")
        if not value:
            raise ValueError("At least one symbol is required")
        return value

    @field_validator("PG_SSLMODE")
    @classmethod
    def validate_pg_sslmode(cls, value: str) -> str:
        normalized = value.strip().lower()
        allowed = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}
        if normalized not in allowed:
            raise ValueError(f"PG_SSLMODE must be one of: {', '.join(sorted(allowed))}")
        return normalized

    @field_validator("API_INTERNAL_ALLOWED_CIDRS")
    @classmethod
    def validate_internal_cidrs(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("API_INTERNAL_ALLOWED_CIDRS must contain at least one CIDR")
        for cidr in value:
            ip_network(cidr, strict=False)
        return value

    @field_validator("ORDERFLOW_VUELTA_MARGEN_S")
    @classmethod
    def validate_vuelta_margen(cls, value: int) -> int:
        if value <= ORDERFLOW_HORA_MARGEN_S:
            raise ValueError(
                f"ORDERFLOW_VUELTA_MARGEN_S={value} must be > HORA_MARGEN ({ORDERFLOW_HORA_MARGEN_S} s): the hourly "
                "pass only sums and marks hours closed more than HORA_MARGEN ago, so the hour that just closed "
                "would be marked one pass later (~62 min after its close)"
            )
        return value

    @field_validator("PG_POOL_MAX")
    @classmethod
    def validate_pool(cls, value: int, info):
        pool_min = info.data.get("PG_POOL_MIN", 1)
        if value < pool_min:
            raise ValueError("PG_POOL_MAX must be >= PG_POOL_MIN")
        return value

    @model_validator(mode="after")
    def validate_shard(self) -> Settings:
        if self.COLLECTOR_SHARD_INDEX >= self.COLLECTOR_SHARD_COUNT:
            raise ValueError("COLLECTOR_SHARD_INDEX must be less than COLLECTOR_SHARD_COUNT")
        return self

    @property
    def pg_dsn(self) -> str:
        # Keep disable as the local-LXC default, but allow encrypted PostgreSQL traffic
        # when the DB is moved to another container/node.
        #
        # Un PG_HOST que empieza por "/" es un directorio de socket unix, no un host.
        # La forma user:pass@host:port NO SABE EXPRESARLO: el socket viaja en la query
        # y la contrasena sobra, porque pg_hba usa peer. Sin esta rama, apuntar la
        # configuracion a un socket acababa conectando por TCP a 127.0.0.1 con el
        # usuario equivocado. Es lo que impedia que el CI ejecutase los
        # tests/*_postgres.py sin inventarse una contrasena que no hace falta.
        if self.PG_HOST.startswith("/"):
            usuario = f"{self.PG_USER}@" if self.PG_USER else ""
            return (
                f"postgresql://{usuario}/{self.PG_DB}"
                f"?host={self.PG_HOST}&port={self.PG_PORT}"
            )
        return (
            f"postgresql://{self.PG_USER}:{self.PG_PASSWORD}@"
            f"{self.PG_HOST}:{self.PG_PORT}/{self.PG_DB}?sslmode={self.PG_SSLMODE}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
