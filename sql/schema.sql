BEGIN;

-- V-03 (ESQUEMA R1): el desplegador re-aplica este fichero entero con los servicios VIVOS. ALTER TABLE,
-- CREATE INDEX IF NOT EXISTS, CREATE/DROP TRIGGER y COMMENT piden su bloqueo ANTES de mirar si hay algo
-- que cambiar, y dentro de un bloque BEGIN..COMMIT lo retienen hasta el final: el despliegue de 98dca1d
-- murio por un deadlock entre DROP TRIGGER sobre liquidations_realtime y la retencion. esquema_ddl()
-- ejecuta la orden SOLO si el catalogo no la tiene ya igual; mirar el catalogo no bloquea la tabla.
-- ADD CONSTRAINT y CREATE TRIGGER son «reemplazar» (lo que antes era DROP IF EXISTS + ADD/CREATE): se
-- comparan con la definicion canonica que sale de crearlos sobre una tabla temporal con las mismas
-- columnas, que no toca la real. El resultado sobre una base nueva o vieja es el de antes. Lo que no
-- reconoce lo rechaza, para que nadie crea que una orden se salta cuando no. superada_por: la restriccion
-- de la misma tabla que sucede a esta en una cadena (pr23 -> pr24 -> pr25); si ya esta, el paso intermedio
-- ya se recorrio y re-anadirlo para quitarlo despues tomaria AccessExclusive y re-validaria la tabla.
CREATE OR REPLACE FUNCTION esquema_ddl(orden text, superada_por text DEFAULT NULL)
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    o text := btrim(regexp_replace(orden, '\s+', ' ', 'g'), ' ;');
    m text[];
    rel regclass;
    actual text;
    nueva text;
    columnas text;
BEGIN
    IF superada_por IS NOT NULL AND EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = superada_por AND conrelid = to_regclass(coalesce(
            (regexp_match(o, '^ALTER TABLE (\w+) '))[1], (regexp_match(o, '^COMMENT ON CONSTRAINT \w+ ON (\w+) '))[1])))
    THEN
        RETURN;
    END IF;
    IF o ~ '^CREATE (UNIQUE )?INDEX IF NOT EXISTS ' THEN
        -- En el esquema de la TABLA, como IF NOT EXISTS: las pruebas aplican este fichero con
        -- search_path = <esquema propio>, public, y to_regclass(indice) encontraria el de public.
        m := regexp_match(o, '^CREATE (?:UNIQUE )?INDEX IF NOT EXISTS (\w+) ON (?:ONLY )?(\w+)');
        IF EXISTS (SELECT 1 FROM pg_class i JOIN pg_class t ON t.relnamespace = i.relnamespace
                   WHERE t.oid = to_regclass(m[2]) AND i.relname = m[1]) THEN RETURN; END IF;
    ELSIF o ~ '^COMMENT ON (COLUMN|CONSTRAINT) ' THEN
        m := regexp_match(o, '^COMMENT ON (?:COLUMN (\w+)\.(\w+)|CONSTRAINT (\w+) ON (\w+)) IS ');
        EXECUTE 'SELECT ' || rtrim(substring(orden FROM '\sIS\s(.*)$'), E' \t\n;') INTO nueva;
        IF m[1] IS NOT NULL THEN
            SELECT col_description(a.attrelid, a.attnum) INTO actual FROM pg_attribute a
            WHERE a.attrelid = to_regclass(m[1]) AND a.attname = m[2] AND NOT a.attisdropped;
        ELSE
            SELECT obj_description(c.oid, 'pg_constraint') INTO actual FROM pg_constraint c
            WHERE c.conrelid = to_regclass(m[4]) AND c.conname = m[3];
        END IF;
        IF actual IS NOT DISTINCT FROM nueva THEN RETURN; END IF;
    ELSIF o ~ '^ALTER TABLE \w+ ADD COLUMN IF NOT EXISTS \w+ ' THEN
        m := regexp_match(o, '^ALTER TABLE (\w+) ADD COLUMN IF NOT EXISTS (\w+) ');
        IF EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass(m[1]) AND attname = m[2]
                   AND attnum > 0 AND NOT attisdropped) THEN RETURN; END IF;
    ELSIF o ~ '^ALTER TABLE \w+ ALTER COLUMN \w+ DROP (NOT NULL|DEFAULT)$' THEN
        m := regexp_match(o, '^ALTER TABLE (\w+) ALTER COLUMN (\w+) DROP (NOT NULL|DEFAULT)$');
        IF EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass(m[1]) AND attname = m[2]
                   AND NOT attisdropped
                   AND NOT CASE m[3] WHEN 'NOT NULL' THEN attnotnull ELSE atthasdef END) THEN RETURN; END IF;
    ELSIF o ~ '^ALTER TABLE \w+ DROP CONSTRAINT IF EXISTS \w+$' THEN
        m := regexp_match(o, '^ALTER TABLE (\w+) DROP CONSTRAINT IF EXISTS (\w+)$');
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = to_regclass(m[1]) AND conname = m[2]) THEN
            RETURN;
        END IF;
    ELSIF o ~ '^(ALTER TABLE \w+ ADD CONSTRAINT|CREATE (OR REPLACE )?TRIGGER) \w+ ' THEN
        IF o ~ '^ALTER' THEN
            m := regexp_match(o, '^ALTER TABLE (\w+) ADD CONSTRAINT (\w+) ');
            rel := to_regclass(m[1]);
            SELECT pg_get_constraintdef(oid) INTO actual FROM pg_constraint
            WHERE conrelid = rel AND conname = m[2];
        ELSE
            m := regexp_match(o, '^CREATE (?:OR REPLACE )?TRIGGER (\w+) ');
            m := array[(regexp_match(o, ' ON (\w+) '))[1], m[1]];
            rel := to_regclass(m[1]);
            SELECT regexp_replace(pg_get_triggerdef(oid), ' ON \S+ ', ' ON _ ') INTO actual FROM pg_trigger
            WHERE tgrelid = rel AND tgname = m[2] AND NOT tgisinternal;
        END IF;
        IF actual IS NOT NULL THEN
            SELECT string_agg(format('%I %s', attname, format_type(atttypid, atttypmod)), ', ' ORDER BY attnum)
            INTO columnas FROM pg_attribute WHERE attrelid = rel AND attnum > 0 AND NOT attisdropped;
            EXECUTE format('CREATE TEMP TABLE esquema_muestra (%s)', columnas);
            IF o ~ '^ALTER' THEN
                EXECUTE regexp_replace(orden, '^\s*ALTER TABLE \w+', 'ALTER TABLE pg_temp.esquema_muestra');
                SELECT pg_get_constraintdef(oid) INTO nueva FROM pg_constraint
                WHERE conrelid = 'pg_temp.esquema_muestra'::regclass AND conname = m[2];
            ELSE
                EXECUTE regexp_replace(orden, '\sON\s+' || m[1] || '\M', ' ON pg_temp.esquema_muestra');
                SELECT regexp_replace(pg_get_triggerdef(oid), ' ON \S+ ', ' ON _ ') INTO nueva FROM pg_trigger
                WHERE tgrelid = 'pg_temp.esquema_muestra'::regclass AND tgname = m[2];
            END IF;
            DROP TABLE pg_temp.esquema_muestra;
            IF nueva = actual THEN RETURN; END IF;
            IF o ~ '^ALTER' THEN
                EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', m[1], m[2]);
            ELSE
                EXECUTE format('DROP TRIGGER %I ON %I', m[2], m[1]);
            END IF;
        END IF;
    ELSE
        RAISE EXCEPTION 'esquema_ddl: orden no reconocida: %', left(o, 120);
    END IF;
    RAISE NOTICE 'esquema_ddl: aplica %', left(o, 160);
    EXECUTE orden;
END
$$;

CREATE OR REPLACE FUNCTION finite_float8(value double precision)
RETURNS boolean
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
AS $$
    SELECT value NOT IN ('NaN'::double precision, 'Infinity'::double precision, '-Infinity'::double precision)
$$;

CREATE TABLE IF NOT EXISTS market_assets (
    base_asset text PRIMARY KEY CHECK (length(base_asset) BETWEEN 1 AND 20),
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO market_assets(base_asset) VALUES ('BTC'),('ETH'),('SOL')
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS symbols (
    symbol text PRIMARY KEY,
    base_asset text NOT NULL REFERENCES market_assets(base_asset),
    quote_asset text NOT NULL DEFAULT 'USDT' CHECK (quote_asset = 'USDT'),
    is_perpetual boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

SELECT esquema_ddl($ddl$ALTER TABLE symbols DROP CONSTRAINT IF EXISTS symbols_base_asset_check$ddl$);
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'symbols_base_asset_fkey'
    ) THEN
        ALTER TABLE symbols ADD CONSTRAINT symbols_base_asset_fkey
            FOREIGN KEY (base_asset) REFERENCES market_assets(base_asset);
    END IF;
END $$;

INSERT INTO symbols(symbol, base_asset) VALUES
    ('BTCUSDT_PERP.A','BTC'),
    ('ETHUSDT_PERP.A','ETH'),
    ('SOLUSDT_PERP.A','SOL')
ON CONFLICT DO NOTHING;

-- v1.4.8: spot de Coinalyze del MISMO venue que el perp (.A = Binance). Solo existe como
-- destino de la FK de ohlcv; nada consulta esta tabla y `validate_symbol` sigue filtrando
-- contra SUPPORTED_SYMBOLS, asi que estas filas no aparecen en el selector del dashboard.
INSERT INTO symbols(symbol, base_asset, is_perpetual) VALUES
    ('BTCUSD.A','BTC',false),
    ('ETHUSD.A','ETH',false),
    ('SOLUSD.A','SOL',false)
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS ohlcv (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    interval text NOT NULL CHECK (interval IN ('1min','5min','4hour','daily')),
    open double precision NOT NULL CHECK (finite_float8(open) AND open > 0),
    high double precision NOT NULL CHECK (finite_float8(high) AND high > 0),
    low double precision NOT NULL CHECK (finite_float8(low) AND low > 0),
    close double precision NOT NULL CHECK (finite_float8(close) AND close > 0),
    volume double precision NOT NULL CHECK (finite_float8(volume) AND volume >= 0),
    buy_volume double precision NOT NULL CHECK (finite_float8(buy_volume) AND buy_volume >= 0 AND buy_volume <= volume),
    sell_volume double precision GENERATED ALWAYS AS (volume - buy_volume) STORED,
    delta double precision GENERATED ALWAYS AS ((2 * buy_volume) - volume) STORED,
    tx bigint NOT NULL CHECK (tx >= 0),
    btx bigint NOT NULL CHECK (btx >= 0 AND btx <= tx),
    PRIMARY KEY (symbol, interval, ts),
    CHECK (high >= GREATEST(open, close, low)),
    CHECK (low <= LEAST(open, close, high))
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS ohlcv_ts_idx ON ohlcv(ts DESC)$ddl$);

-- Instalaciones anteriores solo aceptaban 1min/5min. El OHLCV diario permite conservar
-- dos años de memoria estructural con ~2,200 filas en vez de cientos de miles de velas 5m.
-- '4hour' se añadió en v1.3.9: Coinalyze sirve ese intervalo hasta ~300 días (medido: completo
-- a 300d, vacío a 365d), mientras que 5min solo llega a ~8-9 días. Los pivotes 4h de
-- price_barriers pedían 720 barras (120 días) y se estaban calculando sobre 48.
SELECT esquema_ddl($ddl$ALTER TABLE ohlcv ADD CONSTRAINT ohlcv_interval_check
    CHECK (interval IN ('1min','5min','4hour','daily'))$ddl$);

CREATE TABLE IF NOT EXISTS open_interest (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    interval text NOT NULL CHECK (interval = '5min'),
    oi_open double precision NOT NULL CHECK (finite_float8(oi_open) AND oi_open >= 0),
    oi_high double precision NOT NULL CHECK (finite_float8(oi_high) AND oi_high >= 0),
    oi_low double precision NOT NULL CHECK (finite_float8(oi_low) AND oi_low >= 0),
    oi_close double precision NOT NULL CHECK (finite_float8(oi_close) AND oi_close >= 0),
    PRIMARY KEY (symbol, interval, ts),
    CHECK (oi_high >= GREATEST(oi_open, oi_close, oi_low)),
    CHECK (oi_low <= LEAST(oi_open, oi_close, oi_high))
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS open_interest_ts_idx ON open_interest(ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS oi_bybit (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    interval text NOT NULL CHECK (interval = '5min'),
    oi_open double precision NOT NULL CHECK (finite_float8(oi_open) AND oi_open >= 0),
    oi_high double precision NOT NULL CHECK (finite_float8(oi_high) AND oi_high >= 0),
    oi_low double precision NOT NULL CHECK (finite_float8(oi_low) AND oi_low >= 0),
    oi_close double precision NOT NULL CHECK (finite_float8(oi_close) AND oi_close >= 0),
    PRIMARY KEY (symbol, interval, ts),
    CHECK (oi_high >= GREATEST(oi_open, oi_close, oi_low)),
    CHECK (oi_low <= LEAST(oi_open, oi_close, oi_high))
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS oi_bybit_ts_idx ON oi_bybit(ts DESC)$ddl$);

-- OI DIARIO · LA MEMORIA LARGA DEL INTERES ABIERTO.
--
-- apply_retention borra open_interest y oi_bybit con un DELETE liso por antiguedad
-- (daily_agg.py) y HARD_DATA_RETENTION_DAYS vale 90 en produccion. La recoleccion de OI
-- arranco el 2026-07-23, asi que el primer dia se pierde el 2026-10-21 y a partir de ahi
-- la serie empieza un dia mas tarde cada dia. Ninguna consulta daria error: el hueco
-- aparece por el extremo VIEJO, que es el que nadie mira.
--
-- ohlcv resuelve lo mismo EXIMIENDO interval='daily' de su DELETE. Aqui no se puede: las
-- dos tablas de OI llevan CHECK (interval = '5min'), y relajar ese CHECK es DROP+ADD, o sea
-- un cambio NO aditivo del esquema. Una tabla nueva es puramente aditiva Y da una garantia
-- mas fuerte: no esta exenta por una lista de intervalos que alguien puede olvidar
-- actualizar, sino PORQUE NINGUN DELETE LA NOMBRA. La exencion es estructural, no una regla.
--
-- samples/expected_samples no son adorno: un resumen sobre un dia a medias es
-- indistinguible de uno completo si no dice cuanto midio, que es el defecto de K60 aplicado
-- a la memoria larga. samples > 0 impide escribir la fila de un dia sin ninguna muestra.
CREATE TABLE IF NOT EXISTS open_interest_daily (
    day date NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    source text NOT NULL CHECK (source IN ('coinalyze','bybit')),
    oi_open double precision NOT NULL CHECK (finite_float8(oi_open) AND oi_open >= 0),
    oi_high double precision NOT NULL CHECK (finite_float8(oi_high) AND oi_high >= 0),
    oi_low double precision NOT NULL CHECK (finite_float8(oi_low) AND oi_low >= 0),
    oi_close double precision NOT NULL CHECK (finite_float8(oi_close) AND oi_close >= 0),
    samples integer NOT NULL CHECK (samples > 0),
    expected_samples integer NOT NULL CHECK (expected_samples > 0),
    built_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, source, day),
    CHECK (samples <= expected_samples),
    CHECK (oi_high >= GREATEST(oi_open, oi_close, oi_low)),
    CHECK (oi_low <= LEAST(oi_open, oi_close, oi_high))
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS open_interest_daily_day_idx ON open_interest_daily(day DESC)$ddl$);

CREATE TABLE IF NOT EXISTS funding_rate (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    interval text NOT NULL CHECK (interval = '5min'),
    fr_open double precision NOT NULL CHECK (finite_float8(fr_open)),
    fr_high double precision NOT NULL CHECK (finite_float8(fr_high)),
    fr_low double precision NOT NULL CHECK (finite_float8(fr_low)),
    fr_close double precision NOT NULL CHECK (finite_float8(fr_close)),
    PRIMARY KEY (symbol, interval, ts),
    CHECK (fr_high >= GREATEST(fr_open, fr_close, fr_low)),
    CHECK (fr_low <= LEAST(fr_open, fr_close, fr_high))
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS funding_rate_ts_idx ON funding_rate(ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS predicted_funding_rate (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    interval text NOT NULL CHECK (interval = '5min'),
    pfr_open double precision NOT NULL CHECK (finite_float8(pfr_open)),
    pfr_high double precision NOT NULL CHECK (finite_float8(pfr_high)),
    pfr_low double precision NOT NULL CHECK (finite_float8(pfr_low)),
    pfr_close double precision NOT NULL CHECK (finite_float8(pfr_close)),
    PRIMARY KEY (symbol, interval, ts),
    CHECK (pfr_high >= GREATEST(pfr_open, pfr_close, pfr_low)),
    CHECK (pfr_low <= LEAST(pfr_open, pfr_close, pfr_high))
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS predicted_funding_rate_ts_idx ON predicted_funding_rate(ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS liquidations (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    interval text NOT NULL CHECK (interval = '5min'),
    long_liq double precision NOT NULL CHECK (finite_float8(long_liq) AND long_liq >= 0),
    short_liq double precision NOT NULL CHECK (finite_float8(short_liq) AND short_liq >= 0),
    PRIMARY KEY (symbol, interval, ts)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS liquidations_ts_idx ON liquidations(ts DESC)$ddl$);

-- v1.4.9 (P2): posicionamiento. `/long-short-ratio-history` responde a 5min y no se estaba
-- ingiriendo; es informacion que NO se deduce de OI, funding ni CVD (esos dicen cuanto y a
-- que precio, no como esta repartida la multitud). l+s = 100 y r = l/s.
CREATE TABLE IF NOT EXISTS long_short_ratio (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    interval text NOT NULL CHECK (interval = '5min'),
    long_pct double precision NOT NULL CHECK (finite_float8(long_pct) AND long_pct BETWEEN 0 AND 100),
    short_pct double precision NOT NULL CHECK (finite_float8(short_pct) AND short_pct BETWEEN 0 AND 100),
    ratio double precision NOT NULL CHECK (finite_float8(ratio) AND ratio >= 0),
    PRIMARY KEY (symbol, interval, ts)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS long_short_ratio_ts_idx ON long_short_ratio(symbol, ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS spot_trades_agg (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES market_assets(base_asset),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit','combined')),
    interval text NOT NULL CHECK (interval = '1min'),
    buy_vol_usd double precision NOT NULL CHECK (finite_float8(buy_vol_usd) AND buy_vol_usd >= 0),
    sell_vol_usd double precision NOT NULL CHECK (finite_float8(sell_vol_usd) AND sell_vol_usd >= 0),
    inst_buy_usd double precision NOT NULL CHECK (finite_float8(inst_buy_usd) AND inst_buy_usd >= 0),
    inst_sell_usd double precision NOT NULL CHECK (finite_float8(inst_sell_usd) AND inst_sell_usd >= 0),
    mid_buy_usd double precision NOT NULL CHECK (finite_float8(mid_buy_usd) AND mid_buy_usd >= 0),
    mid_sell_usd double precision NOT NULL CHECK (finite_float8(mid_sell_usd) AND mid_sell_usd >= 0),
    retail_buy_usd double precision NOT NULL CHECK (finite_float8(retail_buy_usd) AND retail_buy_usd >= 0),
    retail_sell_usd double precision NOT NULL CHECK (finite_float8(retail_sell_usd) AND retail_sell_usd >= 0),
    trade_count integer NOT NULL CHECK (trade_count >= 0),
    PRIMARY KEY (symbol, exchange, interval, ts),
    CHECK (inst_buy_usd + mid_buy_usd + retail_buy_usd <= buy_vol_usd + 0.01),
    CHECK (inst_sell_usd + mid_sell_usd + retail_sell_usd <= sell_vol_usd + 0.01)
);
SELECT esquema_ddl($ddl$ALTER TABLE spot_trades_agg DROP CONSTRAINT IF EXISTS spot_trades_agg_symbol_check$ddl$);
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'spot_trades_agg_symbol_fkey'
    ) THEN
        ALTER TABLE spot_trades_agg ADD CONSTRAINT spot_trades_agg_symbol_fkey
            FOREIGN KEY (symbol) REFERENCES market_assets(base_asset);
    END IF;
END $$;
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS spot_trades_agg_ts_idx ON spot_trades_agg(ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS spot_trades_realtime (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES market_assets(base_asset),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit','combined')),
    buy_vol_usd double precision NOT NULL CHECK (finite_float8(buy_vol_usd) AND buy_vol_usd >= 0),
    sell_vol_usd double precision NOT NULL CHECK (finite_float8(sell_vol_usd) AND sell_vol_usd >= 0),
    inst_buy_usd double precision NOT NULL CHECK (finite_float8(inst_buy_usd) AND inst_buy_usd >= 0),
    inst_sell_usd double precision NOT NULL CHECK (finite_float8(inst_sell_usd) AND inst_sell_usd >= 0),
    trade_count integer NOT NULL CHECK (trade_count >= 0),
    last_px double precision NOT NULL CHECK (finite_float8(last_px) AND last_px > 0),
    last_event_ms bigint NOT NULL DEFAULT 0 CHECK (last_event_ms >= 0),
    PRIMARY KEY (symbol, exchange, ts)
) PARTITION BY RANGE (ts);
SELECT esquema_ddl($ddl$ALTER TABLE spot_trades_realtime DROP CONSTRAINT IF EXISTS spot_trades_realtime_symbol_check$ddl$);
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'spot_trades_realtime_symbol_fkey'
    ) THEN
        ALTER TABLE spot_trades_realtime ADD CONSTRAINT spot_trades_realtime_symbol_fkey
            FOREIGN KEY (symbol) REFERENCES market_assets(base_asset);
    END IF;
END $$;
SELECT esquema_ddl($ddl$ALTER TABLE spot_trades_realtime ADD COLUMN IF NOT EXISTS last_event_ms bigint NOT NULL DEFAULT 0 CHECK (last_event_ms >= 0)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS spot_trades_realtime_ts_idx ON spot_trades_realtime(ts DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS spot_trades_realtime_symbol_exchange_ts_idx ON spot_trades_realtime(symbol, exchange, ts DESC)$ddl$);


CREATE TABLE IF NOT EXISTS futures_trades_realtime (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit','combined')),
    buy_vol_usd double precision NOT NULL CHECK (finite_float8(buy_vol_usd) AND buy_vol_usd >= 0),
    sell_vol_usd double precision NOT NULL CHECK (finite_float8(sell_vol_usd) AND sell_vol_usd >= 0),
    large_buy_usd double precision NOT NULL CHECK (finite_float8(large_buy_usd) AND large_buy_usd >= 0),
    large_sell_usd double precision NOT NULL CHECK (finite_float8(large_sell_usd) AND large_sell_usd >= 0),
    trade_count integer NOT NULL CHECK (trade_count >= 0),
    last_px double precision NOT NULL CHECK (finite_float8(last_px) AND last_px > 0),
    last_event_ms bigint NOT NULL DEFAULT 0 CHECK (last_event_ms >= 0),
    PRIMARY KEY (symbol, exchange, ts)
) PARTITION BY RANGE (ts);
SELECT esquema_ddl($ddl$ALTER TABLE futures_trades_realtime ADD COLUMN IF NOT EXISTS last_event_ms bigint NOT NULL DEFAULT 0 CHECK (last_event_ms >= 0)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS futures_trades_realtime_ts_idx ON futures_trades_realtime(ts DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS futures_trades_realtime_symbol_exchange_ts_idx ON futures_trades_realtime(symbol, exchange, ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS futures_trades_agg (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit','combined')),
    interval text NOT NULL CHECK (interval = '1min'),
    buy_vol_usd double precision NOT NULL CHECK (finite_float8(buy_vol_usd) AND buy_vol_usd >= 0),
    sell_vol_usd double precision NOT NULL CHECK (finite_float8(sell_vol_usd) AND sell_vol_usd >= 0),
    large_buy_usd double precision NOT NULL CHECK (finite_float8(large_buy_usd) AND large_buy_usd >= 0),
    large_sell_usd double precision NOT NULL CHECK (finite_float8(large_sell_usd) AND large_sell_usd >= 0),
    trade_count integer NOT NULL CHECK (trade_count >= 0),
    PRIMARY KEY (symbol, exchange, interval, ts)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS futures_trades_agg_ts_idx ON futures_trades_agg(ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS orderbook_snapshot (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit','combined')),
    bid_px double precision CHECK (bid_px IS NULL OR (finite_float8(bid_px) AND bid_px > 0)),
    ask_px double precision CHECK (ask_px IS NULL OR (finite_float8(ask_px) AND ask_px > 0)),
    mid_px double precision CHECK (mid_px IS NULL OR (finite_float8(mid_px) AND mid_px > 0)),
    spread_bps double precision CHECK (spread_bps IS NULL OR finite_float8(spread_bps)),
    bid_notional_l1 double precision NOT NULL DEFAULT 0 CHECK (finite_float8(bid_notional_l1) AND bid_notional_l1 >= 0),
    ask_notional_l1 double precision NOT NULL DEFAULT 0 CHECK (finite_float8(ask_notional_l1) AND ask_notional_l1 >= 0),
    bid_notional_l5 double precision NOT NULL DEFAULT 0 CHECK (finite_float8(bid_notional_l5) AND bid_notional_l5 >= 0),
    ask_notional_l5 double precision NOT NULL DEFAULT 0 CHECK (finite_float8(ask_notional_l5) AND ask_notional_l5 >= 0),
    bid_notional_l10 double precision NOT NULL DEFAULT 0 CHECK (finite_float8(bid_notional_l10) AND bid_notional_l10 >= 0),
    ask_notional_l10 double precision NOT NULL DEFAULT 0 CHECK (finite_float8(ask_notional_l10) AND ask_notional_l10 >= 0),
    imbalance_l1 double precision CHECK (imbalance_l1 IS NULL OR (finite_float8(imbalance_l1) AND imbalance_l1 BETWEEN 0 AND 1)),
    imbalance_l5 double precision CHECK (imbalance_l5 IS NULL OR (finite_float8(imbalance_l5) AND imbalance_l5 BETWEEN 0 AND 1)),
    imbalance_l10 double precision CHECK (imbalance_l10 IS NULL OR (finite_float8(imbalance_l10) AND imbalance_l10 BETWEEN 0 AND 1)),
    wall_up_pct double precision CHECK (wall_up_pct IS NULL OR finite_float8(wall_up_pct)),
    wall_down_pct double precision CHECK (wall_down_pct IS NULL OR finite_float8(wall_down_pct)),
    PRIMARY KEY (symbol, exchange, ts)
) PARTITION BY RANGE (ts);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderbook_snapshot_ts_idx ON orderbook_snapshot(ts DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderbook_snapshot_symbol_exchange_ts_idx ON orderbook_snapshot(symbol, exchange, ts DESC)$ddl$);

-- New rows must not persist crossed best bid/ask. Existing rows from older
-- versions are intentionally not validated during upgrade.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'orderbook_snapshot_non_crossed_check'
    ) THEN
        ALTER TABLE orderbook_snapshot
            ADD CONSTRAINT orderbook_snapshot_non_crossed_check
            CHECK (bid_px IS NULL OR ask_px IS NULL OR ask_px >= bid_px) NOT VALID;
    END IF;
END $$;

-- v1.4.8: escalera completa del libro, SOLO estado actual (una fila por symbol+exchange,
-- sobrescrita en cada flush). Bybit entrega 50 niveles (`orderbook.50`) que hasta ahora se
-- truncaban a 10 al persistir, asi que no habia forma de estimar el coste de ejecutar un
-- tamanio concreto. Se guarda la escalera cruda y no un slippage precalculado para que el
-- tamanio sea un parametro de consulta. Sin 'combined': una orden se ejecuta en UN venue.
CREATE TABLE IF NOT EXISTS orderbook_depth (
    symbol text NOT NULL REFERENCES symbols(symbol),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit')),
    ts timestamptz NOT NULL,
    bids jsonb NOT NULL,
    asks jsonb NOT NULL,
    levels integer NOT NULL CHECK (levels >= 0),
    PRIMARY KEY (symbol, exchange)
);

CREATE TABLE IF NOT EXISTS liquidations_realtime (
    ts timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit')),
    side text NOT NULL CHECK (side IN ('long','short')),
    notional_usd double precision NOT NULL CHECK (finite_float8(notional_usd) AND notional_usd >= 0),
    price double precision NOT NULL CHECK (finite_float8(price) AND price > 0),
    qty double precision NOT NULL CHECK (finite_float8(qty) AND qty >= 0),
    event_id text NOT NULL,
    avg_price double precision CHECK (avg_price IS NULL OR (finite_float8(avg_price) AND avg_price > 0)),
    -- PostgreSQL requires every partitioned unique key to include ts. Cross-partition
    -- event identity remains unique through liquidations_realtime_event_unique_trigger.
    PRIMARY KEY (exchange, event_id, ts)
) PARTITION BY RANGE (ts);
-- avg_price (2026-11-08, campana 150 r1): DONDE SE EJECUTO la orden forzada, la `ap` (precio medio ejecutado) del
-- forceOrder de binance. `price` sigue siendo la `p` de la orden (limite de binance, quiebra de bybit: ~0.4 % mas alla
-- del mercado) y notional_usd = price * qty: la historia no cambia de significado. Bybit (allLiquidation) no da
-- precio de ejecucion: NULL. Aditiva y AL FINAL: en una base viva la anade el ALTER (las particiones la heredan).
SELECT esquema_ddl($ddl$ALTER TABLE liquidations_realtime ADD COLUMN IF NOT EXISTS avg_price double precision
    CHECK (avg_price IS NULL OR (finite_float8(avg_price) AND avg_price > 0))$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS liquidations_realtime_symbol_ts_idx ON liquidations_realtime(symbol, ts DESC)$ddl$);

CREATE OR REPLACE FUNCTION enforce_liquidation_event_unique()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    -- Serialize equal source identities before searching all daily partitions. Returning
    -- NULL preserves the collector's historical duplicate-is-a-no-op behavior.
    PERFORM pg_advisory_xact_lock(
        hashtextextended('liquidation-event:' || NEW.exchange || ':' || NEW.event_id, 0)
    );
    IF EXISTS (
        SELECT 1
        FROM liquidations_realtime
        WHERE exchange = NEW.exchange AND event_id = NEW.event_id
    ) THEN
        RETURN NULL;
    END IF;
    RETURN NEW;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER liquidations_realtime_event_unique_trigger
BEFORE INSERT ON liquidations_realtime
FOR EACH ROW EXECUTE FUNCTION enforce_liquidation_event_unique()$ddl$);

CREATE TABLE IF NOT EXISTS scalp_signal_snapshot (
    ts timestamptz NOT NULL DEFAULT now(),
    symbol text NOT NULL REFERENCES symbols(symbol),
    long_score double precision NOT NULL CHECK (finite_float8(long_score) AND long_score BETWEEN 0 AND 100),
    short_score double precision NOT NULL CHECK (finite_float8(short_score) AND short_score BETWEEN 0 AND 100),
    state text NOT NULL CHECK (length(state) BETWEEN 1 AND 80),
    confidence text NOT NULL CHECK (confidence IN ('baja','media','alta')),
    reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
    fut_delta_1m double precision CHECK (fut_delta_1m IS NULL OR finite_float8(fut_delta_1m)),
    fut_delta_3m double precision CHECK (fut_delta_3m IS NULL OR finite_float8(fut_delta_3m)),
    spot_delta_3m double precision CHECK (spot_delta_3m IS NULL OR finite_float8(spot_delta_3m)),
    diff_3m double precision CHECK (diff_3m IS NULL OR finite_float8(diff_3m)),
    spot_fut_divergence_norm double precision CHECK (spot_fut_divergence_norm IS NULL OR (finite_float8(spot_fut_divergence_norm) AND spot_fut_divergence_norm BETWEEN -1 AND 1)),
    book_status text CHECK (book_status IS NULL OR book_status IN ('ok','stale','missing')),
    book_lag_seconds double precision CHECK (book_lag_seconds IS NULL OR (finite_float8(book_lag_seconds) AND book_lag_seconds >= 0)),
    basis_bps double precision CHECK (basis_bps IS NULL OR finite_float8(basis_bps)),
    absorption text CHECK (absorption IS NULL OR length(absorption) BETWEEN 1 AND 80),
    PRIMARY KEY (symbol, ts)
) PARTITION BY RANGE (ts);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS fut_delta_1m double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS fut_delta_3m double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS spot_delta_3m double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS diff_3m double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS spot_fut_divergence_norm double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS book_status text$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS book_lag_seconds double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS basis_bps double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE scalp_signal_snapshot ADD COLUMN IF NOT EXISTS absorption text$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS scalp_signal_snapshot_latest_idx ON scalp_signal_snapshot(symbol, ts DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS scalp_signal_snapshot_state_idx ON scalp_signal_snapshot(symbol, state, ts DESC)$ddl$);

-- PR4_SIGNAL_OBSERVATION_LEDGER_BEGIN
-- Investigación forward-only: congela lo que el sistema sabía EN VIVO. Nunca se
-- reconstruye después con datos recuperados o lógica nueva.
CREATE TABLE IF NOT EXISTS signal_observation (
    observation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    observed_at timestamptz NOT NULL,
    observed_minute timestamptz NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    signal_family text NOT NULL CHECK (signal_family = 'scalp'),
    is_periodic boolean NOT NULL,
    is_transition boolean NOT NULL,
    logic_version text NOT NULL CHECK (length(logic_version) BETWEEN 1 AND 80),
    evidence_version smallint NOT NULL CHECK (evidence_version >= 1),
    sampling_version smallint NOT NULL CHECK (sampling_version >= 1),
    decision_status text NOT NULL
        CHECK (decision_status IN ('evaluable','not_evaluable')),
    direction text NOT NULL
        CHECK (direction IN ('long','short','neutral','unavailable')),
    actionable boolean NOT NULL,
    state text NOT NULL CHECK (length(state) BETWEEN 1 AND 80),
    confidence text NOT NULL CHECK (confidence IN ('baja','media','alta')),
    reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
    reference_price double precision
        CHECK (reference_price IS NULL OR
               (finite_float8(reference_price) AND reference_price > 0)),
    reference_price_source text
        CHECK (reference_price_source IS NULL OR
               length(reference_price_source) BETWEEN 1 AND 80),
    reference_price_at timestamptz,
    long_score double precision NOT NULL
        CHECK (finite_float8(long_score) AND long_score BETWEEN 0 AND 100),
    short_score double precision NOT NULL
        CHECK (finite_float8(short_score) AND short_score BETWEEN 0 AND 100),
    evidence_coverage_pct double precision NOT NULL
        CHECK (finite_float8(evidence_coverage_pct) AND
               evidence_coverage_pct BETWEEN 0 AND 100),
    metrics_snapshot_ts timestamptz,
    regime_score double precision
        CHECK (regime_score IS NULL OR
               (finite_float8(regime_score) AND regime_score BETWEEN -100 AND 100)),
    regime_label text
        CHECK (regime_label IS NULL OR length(regime_label) BETWEEN 1 AND 100),
    regime_logic_version smallint
        CONSTRAINT signal_observation_regime_logic_version_check
        CHECK (regime_logic_version IS NULL OR regime_logic_version >= 1),
    price_cutoff_at timestamptz,
    metrics_cutoff_at timestamptz,
    collector_generation bigint
        CHECK (collector_generation IS NULL OR collector_generation > 0),
    collector_shard_index integer NOT NULL CHECK (collector_shard_index >= 0),
    collector_shard_count integer NOT NULL CHECK (collector_shard_count > 0),
    decision_fingerprint text NOT NULL CHECK (length(decision_fingerprint) = 64),
    evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (is_periodic OR is_transition),
    CHECK (collector_shard_index < collector_shard_count),
    CHECK (
        (decision_status='not_evaluable' AND
         direction='unavailable' AND NOT actionable)
        OR
        (
            decision_status='evaluable'
            AND (
                (direction IN ('long','short') AND actionable)
                OR (direction='neutral' AND NOT actionable)
            )
        )
    ),
    CONSTRAINT signal_observation_pr23_regime_provenance_check CHECK (
        evidence_version NOT IN (3,4)
        OR regime_logic_version IS NOT DISTINCT FROM 2
        OR (
            regime_logic_version IS NULL
            AND regime_score IS NULL
            AND regime_label IS NULL
            AND metrics_snapshot_ts IS NULL
            AND price_cutoff_at IS NULL
            AND metrics_cutoff_at IS NULL
        )
    )
);
SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
    ADD COLUMN IF NOT EXISTS regime_logic_version smallint$ddl$);
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid='signal_observation'::regclass
      AND conname='signal_observation_regime_logic_version_check'
  ) THEN
    ALTER TABLE signal_observation
      ADD CONSTRAINT signal_observation_regime_logic_version_check
      CHECK (regime_logic_version IS NULL OR regime_logic_version >= 1);
  END IF;
  PERFORM esquema_ddl('ALTER TABLE signal_observation DROP CONSTRAINT IF EXISTS signal_observation_pr22_regime_provenance_check');
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid='signal_observation'::regclass
      AND conname IN ('signal_observation_pr23_regime_provenance_check', 'signal_observation_pr25_regime_provenance_check')  -- V-03: o su sucesor, que ya la quito
  ) THEN
    ALTER TABLE signal_observation
      ADD CONSTRAINT signal_observation_pr23_regime_provenance_check
      CHECK (
        evidence_version NOT IN (3,4)
        OR regime_logic_version IS NOT DISTINCT FROM 2
        OR (
          regime_logic_version IS NULL
          AND regime_score IS NULL
          AND regime_label IS NULL
          AND metrics_snapshot_ts IS NULL
          AND price_cutoff_at IS NULL
          AND metrics_cutoff_at IS NULL
        )
      );
  END IF;
END $$;
SELECT esquema_ddl($ddl$CREATE UNIQUE INDEX IF NOT EXISTS signal_observation_periodic_slot_uidx
    ON signal_observation(symbol, signal_family, observed_minute)
    WHERE is_periodic$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_observation_symbol_ts_idx
    ON signal_observation(symbol, observed_at DESC)$ddl$);
-- PR 28: indice signal_observation_state_ts_idx, 0 usos medidos el 2026-12-14. En 140 lo quita el dueno.
-- PR 28: indice signal_observation_actionable_idx, 1 uso medido el 2026-12-14 (el de la sonda K58); sin el, la consulta va por signal_observation_ts_brin_idx. En 140 lo quita el dueno.
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_observation_ts_brin_idx
    ON signal_observation USING brin(observed_at)$ddl$);

-- T11b >>>
-- El parametro personalizado por si solo se puede escribir desde cualquier
-- sesion. Exigir ademas la llamada en la pila y rechazar escrituras tardias.
CREATE OR REPLACE FUNCTION signal_borrado_autorizado(escrita timestamptz)
RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE
    contexto text;
BEGIN
    GET DIAGNOSTICS contexto = PG_CONTEXT;
    -- Freno contra el error, no frontera: un DO deliberado con esta firma en su texto y la marca a mano pasa,
    -- y el dueno de las tablas puede desactivar los disparadores.
    RETURN escrita < nullif(current_setting('app.signal_archivado_hasta', true), '')::timestamptz
        AND strpos(contexto, ' signal_retencion(timestamp with time zone,integer) ') > 0;
END
$$;

-- Un mes UTC acreditado por el llamador por transaccion.

CREATE OR REPLACE FUNCTION signal_retencion(corte timestamptz, lote int)
RETURNS int LANGUAGE plpgsql STRICT
SET timezone = 'UTC'
AS $$
DECLARE
    mes timestamptz := nullif(current_setting('app.signal_mes_archivado', true), '')::date;
    hasta timestamptz;
    ids bigint[];
    restantes int := lote;
    filas int;
    tabla text;
    filtro text;
    -- El minimo de SIGNAL_RETENTION_DAYS (app/config.py); una prueba asevera que coinciden.
    minimo_dias CONSTANT int := 180;
BEGIN
    IF lote NOT BETWEEN 1 AND 10000 THEN
        RAISE EXCEPTION 'lote fuera de 1..10000';
    END IF;
    IF corte > now() - make_interval(days => minimo_dias) THEN
        RAISE EXCEPTION 'corte % posterior a now() - % dias: las senales se conservan % dias como minimo',
            corte, minimo_dias, minimo_dias;
    END IF;
    IF mes IS NULL OR mes <> date_trunc('month', mes) OR mes >= corte THEN
        RETURN 0;
    END IF;
    hasta := least(corte, mes + interval '1 month');
    SET LOCAL app.signal_retencion = 'on';

    DELETE FROM signal_walk_forward_manifest WHERE manifest_id IN (
        SELECT manifest_id FROM signal_walk_forward_manifest
        WHERE created_at >= mes AND created_at < hasta LIMIT restantes
    );
    GET DIAGNOSTICS filas = ROW_COUNT;
    restantes := restantes - filas;
    -- Todas las hijas pertenecen al mes de la observacion, igual que en archiva.sh.
    ids := ARRAY(SELECT observation_id FROM signal_observation
                 WHERE observed_at >= mes AND observed_at < hasta LIMIT restantes);
    IF cardinality(ids) > 0 THEN
        FOREACH tabla IN ARRAY ARRAY[
            'signal_outcome_final_visibility', 'signal_outcome',
            'signal_research_bundle_visibility', 'signal_execution_snapshot',
            'signal_replay_frame', 'signal_observation'
        ] LOOP
            filtro := CASE WHEN tabla = 'signal_outcome_final_visibility'
                THEN 'outcome_id IN (SELECT outcome_id FROM signal_outcome WHERE observation_id = ANY($1))'
                ELSE 'observation_id = ANY($1)' END;
            EXECUTE format('DELETE FROM %I WHERE ctid IN
                (SELECT ctid FROM %I WHERE %s LIMIT $2)', tabla, tabla, filtro)
                USING ids, restantes;
            GET DIAGNOSTICS filas = ROW_COUNT;
            restantes := restantes - filas;
            EXIT WHEN restantes = 0;
        END LOOP;
    END IF;
    SET LOCAL app.signal_retencion = 'off';
    RETURN lote - restantes;
END
$$;
-- <<< T11b

CREATE OR REPLACE FUNCTION reject_signal_observation_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
-- T11b guarda >>>
    IF TG_OP = 'DELETE' AND current_setting('app.signal_retencion', true) = 'on' THEN
        IF signal_borrado_autorizado(OLD.created_at) THEN
            RETURN OLD;
        END IF;
    END IF;
-- <<< T11b guarda
    RAISE EXCEPTION 'signal_observation is append-only; % is not allowed', TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;
SELECT esquema_ddl($ddl$CREATE TRIGGER signal_observation_no_update_delete
BEFORE UPDATE OR DELETE ON signal_observation
FOR EACH ROW EXECUTE FUNCTION reject_signal_observation_mutation()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER signal_observation_no_truncate
BEFORE TRUNCATE ON signal_observation
FOR EACH STATEMENT EXECUTE FUNCTION reject_signal_observation_mutation()$ddl$);
-- PR4_SIGNAL_OBSERVATION_LEDGER_END

-- PR5_SIGNAL_OUTCOMES_BEGIN
-- Derived forward outcomes. Each path starts at the first full 1-minute candle
-- strictly after observed_at, so MFE/MAE never use pre-signal price action.
CREATE TABLE IF NOT EXISTS signal_outcome (
    outcome_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    observation_id bigint NOT NULL
        REFERENCES signal_observation(observation_id) ON DELETE RESTRICT,
    horizon_minutes integer NOT NULL
        CHECK (horizon_minutes IN (1,3,5,15,30,60,120,240)),
    window_start timestamptz NOT NULL,
    window_end timestamptz NOT NULL,
    due_at timestamptz NOT NULL,
    next_attempt_at timestamptz NOT NULL,
    path_start_delay_seconds double precision NOT NULL
        CHECK (finite_float8(path_start_delay_seconds)
               AND path_start_delay_seconds >= 0
               AND path_start_delay_seconds <= 60),
    bars_expected integer NOT NULL CHECK (bars_expected = horizon_minutes),
    bars_found integer NOT NULL DEFAULT 0
        CHECK (bars_found >= 0 AND bars_found <= bars_expected),
    outcome_version smallint NOT NULL DEFAULT 1 CHECK (outcome_version >= 1),
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','evaluated','not_evaluable')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    last_attempt_at timestamptz,
    finalized_at timestamptz,
    final_reason text CHECK (
        final_reason IS NULL OR length(final_reason) BETWEEN 1 AND 120
    ),
    entry_reference_price double precision CHECK (
        entry_reference_price IS NULL
        OR (finite_float8(entry_reference_price) AND entry_reference_price > 0)
    ),
    end_price double precision CHECK (
        end_price IS NULL OR (finite_float8(end_price) AND end_price > 0)
    ),
    max_high double precision CHECK (
        max_high IS NULL OR (finite_float8(max_high) AND max_high > 0)
    ),
    min_low double precision CHECK (
        min_low IS NULL OR (finite_float8(min_low) AND min_low > 0)
    ),
    market_return_pct double precision CHECK (
        market_return_pct IS NULL OR finite_float8(market_return_pct)
    ),
    up_excursion_pct double precision CHECK (
        up_excursion_pct IS NULL OR finite_float8(up_excursion_pct)
    ),
    down_excursion_pct double precision CHECK (
        down_excursion_pct IS NULL OR finite_float8(down_excursion_pct)
    ),
    directional_return_pct double precision CHECK (
        directional_return_pct IS NULL OR finite_float8(directional_return_pct)
    ),
    mfe_pct double precision CHECK (
        mfe_pct IS NULL OR (finite_float8(mfe_pct) AND mfe_pct >= 0)
    ),
    mae_pct double precision CHECK (
        mae_pct IS NULL OR (finite_float8(mae_pct) AND mae_pct >= 0)
    ),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(observation_id,horizon_minutes),
    CHECK (window_start < window_end),
    CHECK (window_end = window_start + make_interval(mins => horizon_minutes)),
    CHECK (due_at > window_end),
    CHECK (
        (status='pending'
         AND finalized_at IS NULL
         AND final_reason IS NULL
         AND entry_reference_price IS NULL
         AND end_price IS NULL
         AND max_high IS NULL
         AND min_low IS NULL
         AND market_return_pct IS NULL
         AND up_excursion_pct IS NULL
         AND down_excursion_pct IS NULL
         AND directional_return_pct IS NULL
         AND mfe_pct IS NULL
         AND mae_pct IS NULL)
        OR
        (status='evaluated'
         AND finalized_at IS NOT NULL
         AND final_reason IS NULL
         AND bars_found = bars_expected
         AND entry_reference_price IS NOT NULL
         AND end_price IS NOT NULL
         AND max_high IS NOT NULL
         AND min_low IS NOT NULL
         AND market_return_pct IS NOT NULL
         AND up_excursion_pct IS NOT NULL
         AND down_excursion_pct IS NOT NULL)
        OR
        (status='not_evaluable'
         AND finalized_at IS NOT NULL
         AND final_reason IS NOT NULL
         AND entry_reference_price IS NULL
         AND end_price IS NULL
         AND max_high IS NULL
         AND min_low IS NULL
         AND market_return_pct IS NULL
         AND up_excursion_pct IS NULL
         AND down_excursion_pct IS NULL
         AND directional_return_pct IS NULL
         AND mfe_pct IS NULL
         AND mae_pct IS NULL)
    )
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_outcome_due_idx
    ON signal_outcome(next_attempt_at,due_at,outcome_id)
    WHERE status='pending'$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_outcome_observation_idx
    ON signal_outcome(observation_id,horizon_minutes)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_outcome_status_finalized_idx
    ON signal_outcome(status,finalized_at DESC)$ddl$);
-- PR 28: indice signal_outcome_horizon_status_idx, 0 usos medidos el 2026-12-14. En 140 lo quita el dueno.

CREATE OR REPLACE FUNCTION guard_signal_outcome_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
-- T11b guarda >>>
    IF TG_OP = 'DELETE' AND current_setting('app.signal_retencion', true) = 'on' THEN
        IF signal_borrado_autorizado(greatest(OLD.created_at, OLD.last_attempt_at, OLD.finalized_at)) THEN
            RETURN OLD;
        END IF;
    END IF;
-- <<< T11b guarda
    IF TG_OP IN ('DELETE','TRUNCATE') THEN
        RAISE EXCEPTION 'signal_outcome is durable; % is not allowed', TG_OP
            USING ERRCODE = '55000';
    END IF;

    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'final signal_outcome rows are immutable'
            USING ERRCODE = '55000';
    END IF;

    IF NEW.observation_id IS DISTINCT FROM OLD.observation_id
       OR NEW.horizon_minutes IS DISTINCT FROM OLD.horizon_minutes
       OR NEW.window_start IS DISTINCT FROM OLD.window_start
       OR NEW.window_end IS DISTINCT FROM OLD.window_end
       OR NEW.due_at IS DISTINCT FROM OLD.due_at
       OR NEW.path_start_delay_seconds IS DISTINCT FROM OLD.path_start_delay_seconds
       OR NEW.bars_expected IS DISTINCT FROM OLD.bars_expected
       OR NEW.outcome_version IS DISTINCT FROM OLD.outcome_version
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'signal_outcome scheduling identity is immutable'
            USING ERRCODE = '55000';
    END IF;

    RETURN NEW;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_outcome_guard_update_delete
BEFORE UPDATE OR DELETE ON signal_outcome
FOR EACH ROW EXECUTE FUNCTION guard_signal_outcome_mutation()$ddl$);

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_outcome_no_truncate
BEFORE TRUNCATE ON signal_outcome
FOR EACH STATEMENT EXECUTE FUNCTION guard_signal_outcome_mutation()$ddl$);

-- L56-R: la siembra corre UNA vez, con la tabla vacia (una base recien restaurada con observaciones y sin resultados), y
-- con la version VIGENTE (OUTCOME_VERSION de app/signal_outcomes.py; una prueba asevera que coinciden). Despues cada
-- observacion trae los suyos en su misma transaccion (app/signal_ledger.py). No es un barrido: un hueco posterior NO se
-- tapa aqui. Si dos sesiones siembran a la vez queda un solo juego, por el ON CONFLICT DO NOTHING.
INSERT INTO signal_outcome(
  observation_id,horizon_minutes,window_start,window_end,due_at,next_attempt_at,
  path_start_delay_seconds,bars_expected,outcome_version
)
SELECT
  obs.observation_id,
  horizon.minutes,
  date_trunc('minute',obs.observed_at) + interval '1 minute',
  date_trunc('minute',obs.observed_at) + interval '1 minute'
      + make_interval(mins => horizon.minutes),
  date_trunc('minute',obs.observed_at) + interval '43 minutes'
      + make_interval(mins => horizon.minutes),
  date_trunc('minute',obs.observed_at) + interval '43 minutes'
      + make_interval(mins => horizon.minutes),
  EXTRACT(EPOCH FROM (
      date_trunc('minute',obs.observed_at) + interval '1 minute' - obs.observed_at
  )),
  horizon.minutes,
  2
FROM signal_observation AS obs
CROSS JOIN (VALUES (1),(3),(5),(15),(30),(60),(120),(240))
    AS horizon(minutes)
WHERE (obs.is_periodic OR (obs.is_transition AND obs.actionable))
  AND NOT EXISTS (SELECT 1 FROM signal_outcome)
ON CONFLICT(observation_id,horizon_minutes) DO NOTHING;
-- PR5_SIGNAL_OUTCOMES_END

-- PR6_SIGNAL_REPLAY_BEGIN
-- Decision-time inputs for deterministic signal replay. This is deliberately
-- forward-only: historical context is never reconstructed after the fact from
-- corrected/recovered market data or current-state health tables.
CREATE TABLE IF NOT EXISTS signal_replay_frame (
    frame_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    observation_id bigint NOT NULL UNIQUE
        REFERENCES signal_observation(observation_id) ON DELETE RESTRICT,
    context_version smallint NOT NULL CHECK (context_version >= 1),
    context_as_of timestamptz NOT NULL,
    context_hash text NOT NULL
        CHECK (context_hash ~ '^[0-9a-f]{64}$'),
    context jsonb NOT NULL CHECK (jsonb_typeof(context) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_replay_frame_asof_idx
    ON signal_replay_frame(context_as_of DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_replay_frame_asof_brin_idx
    ON signal_replay_frame USING brin(context_as_of)$ddl$);

CREATE OR REPLACE FUNCTION reject_signal_replay_frame_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
-- T11b guarda >>>
    IF TG_OP = 'DELETE' AND current_setting('app.signal_retencion', true) = 'on' THEN
        IF signal_borrado_autorizado(OLD.created_at) THEN
            RETURN OLD;
        END IF;
    END IF;
-- <<< T11b guarda
    RAISE EXCEPTION 'signal_replay_frame is append-only; % is not allowed', TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_replay_frame_no_update_delete
BEFORE UPDATE OR DELETE ON signal_replay_frame
FOR EACH ROW EXECUTE FUNCTION reject_signal_replay_frame_mutation()$ddl$);

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_replay_frame_no_truncate
BEFORE TRUNCATE ON signal_replay_frame
FOR EACH STATEMENT EXECUTE FUNCTION reject_signal_replay_frame_mutation()$ddl$);

-- No INSERT ... SELECT backfill belongs here. A replay frame is truthful only
-- when the exact live scalp_context was captured at decision time.
-- PR6_SIGNAL_REPLAY_END

-- PR10_SIGNAL_EXECUTION_BEGIN
CREATE TABLE IF NOT EXISTS signal_execution_snapshot (
    execution_snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    observation_id bigint NOT NULL
        REFERENCES signal_observation(observation_id) ON DELETE RESTRICT,
    snapshot_version smallint NOT NULL CHECK (snapshot_version >= 1),
    exchange text NOT NULL CHECK (exchange IN ('binance','bybit')),
    captured_at timestamptz NOT NULL,
    book_ts timestamptz,
    book_age_seconds double precision CHECK (
        book_age_seconds IS NULL OR finite_float8(book_age_seconds)
    ),
    status text NOT NULL
        CHECK (status IN ('valid','stale','unavailable','error')),
    reason text CHECK (
        reason IS NULL OR length(reason) BETWEEN 1 AND 120
    ),
    levels_reported integer NOT NULL DEFAULT 0 CHECK (levels_reported >= 0),
    bid_levels_valid integer NOT NULL DEFAULT 0 CHECK (bid_levels_valid >= 0),
    ask_levels_valid integer NOT NULL DEFAULT 0 CHECK (ask_levels_valid >= 0),
    best_bid_px double precision CHECK (
        best_bid_px IS NULL OR (finite_float8(best_bid_px) AND best_bid_px > 0)
    ),
    best_ask_px double precision CHECK (
        best_ask_px IS NULL OR (finite_float8(best_ask_px) AND best_ask_px > 0)
    ),
    mid_px double precision CHECK (
        mid_px IS NULL OR (finite_float8(mid_px) AND mid_px > 0)
    ),
    spread_bps double precision CHECK (
        spread_bps IS NULL OR (finite_float8(spread_bps) AND spread_bps >= 0)
    ),
    bid_depth_usd double precision CHECK (
        bid_depth_usd IS NULL OR
        (finite_float8(bid_depth_usd) AND bid_depth_usd >= 0)
    ),
    ask_depth_usd double precision CHECK (
        ask_depth_usd IS NULL OR
        (finite_float8(ask_depth_usd) AND ask_depth_usd >= 0)
    ),
    source_book_hash text CHECK (
        source_book_hash IS NULL OR source_book_hash ~ '^[0-9a-f]{64}$'
    ),
    cost_curve jsonb NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(cost_curve) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(observation_id,exchange),
    CHECK (
        status <> 'valid'
        OR (
            book_ts IS NOT NULL
            AND source_book_hash IS NOT NULL
            AND best_bid_px IS NOT NULL
            AND best_ask_px IS NOT NULL
            AND mid_px IS NOT NULL
            AND spread_bps IS NOT NULL
            AND best_ask_px >= best_bid_px
            AND cost_curve <> '{}'::jsonb
        )
    ),
    CHECK (
        status = 'valid' OR cost_curve = '{}'::jsonb
    )
);

SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_execution_snapshot_observation_idx
    ON signal_execution_snapshot(observation_id,exchange)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_execution_snapshot_book_ts_idx
    ON signal_execution_snapshot(book_ts DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_execution_snapshot_book_ts_brin_idx
    ON signal_execution_snapshot USING brin(book_ts)$ddl$);

CREATE OR REPLACE FUNCTION reject_signal_execution_snapshot_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
-- T11b guarda >>>
    IF TG_OP = 'DELETE' AND current_setting('app.signal_retencion', true) = 'on' THEN
        IF signal_borrado_autorizado(OLD.created_at) THEN
            RETURN OLD;
        END IF;
    END IF;
-- <<< T11b guarda
    RAISE EXCEPTION 'signal_execution_snapshot is append-only; % is not allowed', TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_execution_snapshot_no_update_delete
BEFORE UPDATE OR DELETE ON signal_execution_snapshot
FOR EACH ROW EXECUTE FUNCTION reject_signal_execution_snapshot_mutation()$ddl$);

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_execution_snapshot_no_truncate
BEFORE TRUNCATE ON signal_execution_snapshot
FOR EACH STATEMENT EXECUTE FUNCTION reject_signal_execution_snapshot_mutation()$ddl$);

-- No historical backfill: orderbook_depth is overwritten current state.
-- PR10_SIGNAL_EXECUTION_END

-- PR11_SIGNAL_WALK_FORWARD_BEGIN
-- Walk-forward / out-of-sample evaluation engine. This table records only
-- the prospective, immutable research manifest that freezes a walk-forward
-- program before its first OOS cutoff. Deploying this schema block must
-- never itself create a manifest row and must never backfill one.
CREATE TABLE IF NOT EXISTS signal_walk_forward_manifest (
    manifest_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manifest_version smallint NOT NULL CHECK (manifest_version >= 1),
    manifest_name text NOT NULL UNIQUE
        CHECK (manifest_name ~ '^[a-z][a-z0-9_-]{0,63}$'),
    created_at timestamptz NOT NULL,
    cutoff_at timestamptz NOT NULL,
    warmup_days integer NOT NULL CHECK (warmup_days >= 1),
    test_days integer NOT NULL CHECK (test_days >= 1),
    fold_count integer NOT NULL CHECK (fold_count >= 1),
    min_group_n integer NOT NULL CHECK (min_group_n >= 1),
    selection_policy text NOT NULL
        CHECK (selection_policy = 'fixed_kernel_no_selection_v1'),
    manifest_hash text NOT NULL UNIQUE
        CHECK (manifest_hash ~ '^[0-9a-f]{64}$'),
    spec jsonb NOT NULL CHECK (jsonb_typeof(spec) = 'object'),
    CHECK (created_at < cutoff_at)
);

SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_walk_forward_manifest_cutoff_idx
    ON signal_walk_forward_manifest(cutoff_at)$ddl$);

CREATE OR REPLACE FUNCTION reject_signal_walk_forward_manifest_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
-- T11b guarda >>>
    IF TG_OP = 'DELETE' AND current_setting('app.signal_retencion', true) = 'on' THEN
        IF signal_borrado_autorizado(OLD.created_at) THEN
            RETURN OLD;
        END IF;
    END IF;
-- <<< T11b guarda
    RAISE EXCEPTION 'signal_walk_forward_manifest is append-only; % is not allowed', TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_walk_forward_manifest_no_update_delete
BEFORE UPDATE OR DELETE ON signal_walk_forward_manifest
FOR EACH ROW EXECUTE FUNCTION reject_signal_walk_forward_manifest_mutation()$ddl$);

SELECT esquema_ddl($ddl$CREATE TRIGGER signal_walk_forward_manifest_no_truncate
BEFORE TRUNCATE ON signal_walk_forward_manifest
FOR EACH STATEMENT EXECUTE FUNCTION reject_signal_walk_forward_manifest_mutation()$ddl$);

-- No INSERT ... SELECT here: freezing a manifest is an explicit application
-- action (scripts/freeze_walk_forward_manifest.py), never a schema-deploy
-- side effect, and there is no backfill of a retroactive cutoff.
-- PR11_SIGNAL_WALK_FORWARD_END

CREATE TABLE IF NOT EXISTS metrics_snapshot (
    ts timestamptz NOT NULL DEFAULT now(),
    symbol text NOT NULL REFERENCES symbols(symbol),
    price double precision CHECK (price IS NULL OR (finite_float8(price) AND price > 0)),
    oi double precision CHECK (oi IS NULL OR (finite_float8(oi) AND oi >= 0)),
    oi_chg_24h_pct double precision CHECK (oi_chg_24h_pct IS NULL OR finite_float8(oi_chg_24h_pct)),
    oi_vol_24h_ratio double precision CHECK (oi_vol_24h_ratio IS NULL OR (finite_float8(oi_vol_24h_ratio) AND oi_vol_24h_ratio >= 0)),
    vol_24h double precision CHECK (vol_24h IS NULL OR (finite_float8(vol_24h) AND vol_24h >= 0)),
    spot_vol_24h double precision
        CONSTRAINT metrics_snapshot_spot_vol_24h_check
        CHECK (spot_vol_24h IS NULL OR (finite_float8(spot_vol_24h) AND spot_vol_24h >= 0)),
    delta_3min double precision CHECK (delta_3min IS NULL OR finite_float8(delta_3min)),
    cvd_session double precision CHECK (cvd_session IS NULL OR finite_float8(cvd_session)),
    cvd_nyse_session double precision CHECK (cvd_nyse_session IS NULL OR finite_float8(cvd_nyse_session)),
    cvd_spot_24h double precision CHECK (cvd_spot_24h IS NULL OR finite_float8(cvd_spot_24h)),
    cvd_spot_session double precision CHECK (cvd_spot_session IS NULL OR finite_float8(cvd_spot_session)),
    cvd_spot_imbalance_24h double precision
        CONSTRAINT metrics_snapshot_cvd_spot_imbalance_24h_check
        CHECK (cvd_spot_imbalance_24h IS NULL OR (finite_float8(cvd_spot_imbalance_24h) AND cvd_spot_imbalance_24h BETWEEN -1 AND 1)),
    cvd_fut_imbalance_24h double precision
        CONSTRAINT metrics_snapshot_cvd_fut_imbalance_24h_check
        CHECK (cvd_fut_imbalance_24h IS NULL OR (finite_float8(cvd_fut_imbalance_24h) AND cvd_fut_imbalance_24h BETWEEN -1 AND 1)),
    oi_bybit double precision CHECK (oi_bybit IS NULL OR (finite_float8(oi_bybit) AND oi_bybit >= 0)),
    liq_ratio_24h double precision CHECK (liq_ratio_24h IS NULL OR (finite_float8(liq_ratio_24h) AND liq_ratio_24h >= 0)),
    cvd_diff_24h double precision CHECK (cvd_diff_24h IS NULL OR finite_float8(cvd_diff_24h)),
    cvd_diff_ses double precision CHECK (cvd_diff_ses IS NULL OR finite_float8(cvd_diff_ses)),
    fr_avg double precision CHECK (fr_avg IS NULL OR finite_float8(fr_avg)),
    pfr_avg double precision CHECK (pfr_avg IS NULL OR finite_float8(pfr_avg)),
    long_liq_24h double precision CHECK (long_liq_24h IS NULL OR (finite_float8(long_liq_24h) AND long_liq_24h >= 0)),
    short_liq_24h double precision CHECK (short_liq_24h IS NULL OR (finite_float8(short_liq_24h) AND short_liq_24h >= 0)),
    whale_intensity double precision NOT NULL CHECK (finite_float8(whale_intensity) AND whale_intensity BETWEEN -1 AND 1),
    whale_label text NOT NULL CHECK (length(whale_label) BETWEEN 1 AND 80),
    regime_score double precision NOT NULL CHECK (finite_float8(regime_score) AND regime_score BETWEEN -100 AND 100),
    regime_label text NOT NULL CHECK (length(regime_label) BETWEEN 1 AND 100),
    regime_logic_version smallint
        CONSTRAINT metrics_snapshot_regime_logic_version_check
        CHECK (regime_logic_version IS NULL OR regime_logic_version >= 1),
    price_dir_1h smallint NOT NULL CHECK (price_dir_1h IN (-1,0,1)),
    btr_15m double precision CHECK (btr_15m IS NULL OR (finite_float8(btr_15m) AND btr_15m BETWEEN 0 AND 1)),
    btr_1h double precision CHECK (btr_1h IS NULL OR (finite_float8(btr_1h) AND btr_1h BETWEEN 0 AND 1)),
    btr_24h double precision CHECK (btr_24h IS NULL OR (finite_float8(btr_24h) AND btr_24h BETWEEN 0 AND 1)),
    pfr_fr_div double precision CHECK (pfr_fr_div IS NULL OR finite_float8(pfr_fr_div)),
    price_cutoff_at timestamptz,
    metrics_cutoff_at timestamptz,
    PRIMARY KEY (symbol, ts)
);
-- v1.5.0: ausencia != cero. whale_intensity y regime_score se escribian como 0.0 cuando la
-- fuente faltaba, asi que el historico contiene "flujo institucional neutro" y "regimen
-- lateral" que en realidad eran ausencia de dato. A partir de aqui se guarda NULL.
-- Las etiquetas siguen siendo NOT NULL porque siempre hay texto ("Sin datos").
-- Las filas antiguas NO se reescriben: no hay forma de distinguir retroactivamente un cero
-- medido de un cero fabricado.
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ALTER COLUMN whale_intensity DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ALTER COLUMN regime_score DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ADD COLUMN IF NOT EXISTS price_cutoff_at timestamptz$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ADD COLUMN IF NOT EXISTS metrics_cutoff_at timestamptz$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ADD COLUMN IF NOT EXISTS spot_vol_24h double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ADD COLUMN IF NOT EXISTS cvd_spot_imbalance_24h double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ADD COLUMN IF NOT EXISTS cvd_fut_imbalance_24h double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ADD COLUMN IF NOT EXISTS regime_logic_version smallint$ddl$);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='metrics_snapshot'::regclass
                 AND conname='metrics_snapshot_spot_vol_24h_check') THEN
    ALTER TABLE metrics_snapshot ADD CONSTRAINT metrics_snapshot_spot_vol_24h_check
      CHECK (spot_vol_24h IS NULL OR (finite_float8(spot_vol_24h) AND spot_vol_24h >= 0));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='metrics_snapshot'::regclass
                 AND conname='metrics_snapshot_cvd_spot_imbalance_24h_check') THEN
    ALTER TABLE metrics_snapshot ADD CONSTRAINT metrics_snapshot_cvd_spot_imbalance_24h_check
      CHECK (cvd_spot_imbalance_24h IS NULL OR (finite_float8(cvd_spot_imbalance_24h) AND cvd_spot_imbalance_24h BETWEEN -1 AND 1));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='metrics_snapshot'::regclass
                 AND conname='metrics_snapshot_cvd_fut_imbalance_24h_check') THEN
    ALTER TABLE metrics_snapshot ADD CONSTRAINT metrics_snapshot_cvd_fut_imbalance_24h_check
      CHECK (cvd_fut_imbalance_24h IS NULL OR (finite_float8(cvd_fut_imbalance_24h) AND cvd_fut_imbalance_24h BETWEEN -1 AND 1));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='metrics_snapshot'::regclass
                 AND conname='metrics_snapshot_regime_logic_version_check') THEN
    ALTER TABLE metrics_snapshot ADD CONSTRAINT metrics_snapshot_regime_logic_version_check
      CHECK (regime_logic_version IS NULL OR regime_logic_version >= 1);
  END IF;
END $$;

SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS metrics_snapshot_latest_idx ON metrics_snapshot(symbol, ts DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS metrics_snapshot_ts_idx ON metrics_snapshot(ts DESC)$ddl$);

CREATE TABLE IF NOT EXISTS daily_session_agg (
    session_date date NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    cvd_spot_usd double precision NOT NULL CHECK (finite_float8(cvd_spot_usd)),
    cvd_fut_usd double precision NOT NULL CHECK (finite_float8(cvd_fut_usd)),
    cvd_diff_usd double precision GENERATED ALWAYS AS (cvd_spot_usd - cvd_fut_usd) STORED,
    inst_delta_usd double precision NOT NULL CHECK (finite_float8(inst_delta_usd)),
    price_open double precision NOT NULL CHECK (finite_float8(price_open) AND price_open > 0),
    price_close double precision NOT NULL CHECK (finite_float8(price_close) AND price_close > 0),
    price_chg_pct double precision GENERATED ALWAYS AS ((price_close - price_open) / price_open * 100) STORED,
    oi_open double precision CHECK (oi_open IS NULL OR (finite_float8(oi_open) AND oi_open >= 0)),
    oi_close double precision CHECK (oi_close IS NULL OR (finite_float8(oi_close) AND oi_close >= 0)),
    oi_chg_usd double precision GENERATED ALWAYS AS (oi_close - oi_open) STORED,
    fr_avg double precision CHECK (fr_avg IS NULL OR finite_float8(fr_avg)),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, session_date)
);

-- v1.3.3: cvd_fut_usd sale de ohlcv = perp de BINANCE (el sufijo .A de Coinalyze es
-- Binance, no un agregado multi-venue), mientras cvd_spot_usd tiene Binance+Bybit spot.
-- El perp mueve ~10x el spot, asi que el "diferencial" acaba siendo el CVD de futuros con
-- el signo invertido. cvd_fut_2v_usd mide la pata de futuros en Binance+Bybit para alinear
-- venues; no corrige la asimetria de escala. Solo se puebla hacia adelante: depende de
-- futures_trades_agg, que se retiene horas, no meses.
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS cvd_fut_2v_usd double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS cvd_fut_2v_minutes integer$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS cvd_diff_2v_usd double precision
    GENERATED ALWAYS AS (cvd_spot_usd - cvd_fut_2v_usd) STORED$ddl$);
-- Rollup ampliado: lo granular muere a los 14 dias, esto construye historia hacia adelante.
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS volume_usd double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS price_high double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS price_low double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS long_liq_usd double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS short_liq_usd double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS oi_high double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS oi_low double precision$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS tx_count bigint$ddl$);

-- El sistema calculaba swing_score, regime y setups al vuelo y los tiraba: no habia forma
-- de preguntar despues "?acerto?". Una fila por sesion y simbolo, retenida como el resto
-- de daily_session_agg, hace evaluable el modelo a partir de hoy.
CREATE TABLE IF NOT EXISTS daily_verdict (
    session_date date NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    swing_bias text CHECK (swing_bias IS NULL OR swing_bias IN ('LONG','SHORT','NEUTRAL')),
    swing_score double precision CHECK (swing_score IS NULL OR finite_float8(swing_score)),
    swing_conviction text CHECK (swing_conviction IS NULL OR swing_conviction IN ('baja','media','alta')),
    long_share_pct double precision CHECK (long_share_pct IS NULL OR (finite_float8(long_share_pct) AND long_share_pct BETWEEN 0 AND 100)),
    swing_components jsonb,
    regime_score double precision CHECK (regime_score IS NULL OR (finite_float8(regime_score) AND regime_score BETWEEN -100 AND 100)),
    regime_label text CHECK (regime_label IS NULL OR length(regime_label) BETWEEN 1 AND 100),
    setup_id text CHECK (setup_id IS NULL OR length(setup_id) BETWEEN 1 AND 8),
    setup_name text CHECK (setup_name IS NULL OR length(setup_name) BETWEEN 1 AND 80),
    setup_state text CHECK (setup_state IS NULL OR setup_state IN ('activo','vigilancia','inactivo')),
    setup_confidence integer CHECK (setup_confidence IS NULL OR setup_confidence BETWEEN 0 AND 100),
    daily_streak integer,
    price_close double precision CHECK (price_close IS NULL OR (finite_float8(price_close) AND price_close > 0)),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, session_date)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS daily_verdict_date_idx ON daily_verdict(session_date DESC)$ddl$);

-- PR21_DAILY_VERDICT_SNAPSHOT_BEGIN
-- Durable point-in-time evidence starts prospectively with PR21. daily_verdict remains
-- the mutable latest operational projection; this table keeps only the first emission
-- actually observed for each session and must never be backfilled from that projection.
CREATE TABLE IF NOT EXISTS daily_verdict_snapshot (
    snapshot_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_date date NOT NULL,
    symbol text NOT NULL REFERENCES symbols(symbol),
    snapshot_version smallint NOT NULL CHECK (snapshot_version >= 1),
    logic_version text NOT NULL CHECK (length(logic_version) BETWEEN 1 AND 80),
    observed_at timestamptz NOT NULL,
    session_end_at timestamptz NOT NULL,
    metrics_snapshot_ts timestamptz,
    regime_logic_version smallint
        CONSTRAINT daily_verdict_snapshot_regime_logic_version_check
        CHECK (regime_logic_version IS NULL OR regime_logic_version >= 1),
    session_coverage_version smallint CHECK (
        session_coverage_version IS NULL OR session_coverage_version >= 1
    ),
    swing_bias text CHECK (
        swing_bias IS NULL OR swing_bias IN ('LONG','SHORT','NEUTRAL')
    ),
    swing_score double precision CHECK (
        swing_score IS NULL OR finite_float8(swing_score)
    ),
    swing_conviction text CHECK (
        swing_conviction IS NULL OR swing_conviction IN ('baja','media','alta')
    ),
    long_share_pct double precision CHECK (
        long_share_pct IS NULL
        OR (finite_float8(long_share_pct) AND long_share_pct BETWEEN 0 AND 100)
    ),
    swing_components jsonb CHECK (
        swing_components IS NULL OR jsonb_typeof(swing_components) = 'array'
    ),
    regime_score double precision CHECK (
        regime_score IS NULL
        OR (finite_float8(regime_score) AND regime_score BETWEEN -100 AND 100)
    ),
    regime_label text CHECK (
        regime_label IS NULL OR length(regime_label) BETWEEN 1 AND 100
    ),
    setup_id text CHECK (setup_id IS NULL OR length(setup_id) BETWEEN 1 AND 8),
    setup_name text CHECK (setup_name IS NULL OR length(setup_name) BETWEEN 1 AND 80),
    setup_state text CHECK (
        setup_state IS NULL OR setup_state IN ('activo','vigilancia','inactivo')
    ),
    setup_confidence integer CHECK (
        setup_confidence IS NULL OR setup_confidence BETWEEN 0 AND 100
    ),
    daily_streak integer,
    session_price_close double precision CHECK (
        session_price_close IS NULL
        OR (finite_float8(session_price_close) AND session_price_close > 0)
    ),
    reference_price double precision CHECK (
        reference_price IS NULL
        OR (finite_float8(reference_price) AND reference_price > 0)
    ),
    reference_price_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(symbol, session_date),
    CHECK (observed_at >= session_end_at),
    CHECK ((reference_price IS NULL) = (reference_price_at IS NULL)),
    CHECK (reference_price_at IS NULL OR reference_price_at <= observed_at),
    CONSTRAINT daily_verdict_snapshot_pr23_regime_provenance_check CHECK (
        logic_version NOT IN ('daily-verdict-v2','daily-verdict-v3')
        OR regime_logic_version IS NOT DISTINCT FROM 2
        OR (
            regime_logic_version IS NULL
            AND regime_score IS NULL
            AND regime_label IS NULL
            AND metrics_snapshot_ts IS NULL
        )
    )
);
SELECT esquema_ddl($ddl$ALTER TABLE daily_verdict_snapshot
    ADD COLUMN IF NOT EXISTS regime_logic_version smallint$ddl$);
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid='daily_verdict_snapshot'::regclass
      AND conname='daily_verdict_snapshot_regime_logic_version_check'
  ) THEN
    ALTER TABLE daily_verdict_snapshot
      ADD CONSTRAINT daily_verdict_snapshot_regime_logic_version_check
      CHECK (regime_logic_version IS NULL OR regime_logic_version >= 1);
  END IF;
  PERFORM esquema_ddl('ALTER TABLE daily_verdict_snapshot DROP CONSTRAINT IF EXISTS daily_verdict_snapshot_pr22_regime_provenance_check');
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid='daily_verdict_snapshot'::regclass
      AND conname IN ('daily_verdict_snapshot_pr23_regime_provenance_check', 'daily_verdict_snapshot_pr24_regime_provenance_check')  -- V-03: o su sucesor, que ya la quito
  ) THEN
    ALTER TABLE daily_verdict_snapshot
      ADD CONSTRAINT daily_verdict_snapshot_pr23_regime_provenance_check
      CHECK (
        logic_version NOT IN ('daily-verdict-v2','daily-verdict-v3')
        OR regime_logic_version IS NOT DISTINCT FROM 2
        OR (
          regime_logic_version IS NULL
          AND regime_score IS NULL
          AND regime_label IS NULL
          AND metrics_snapshot_ts IS NULL
        )
      );
  END IF;
END $$;
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS daily_verdict_snapshot_date_idx
    ON daily_verdict_snapshot(session_date DESC)$ddl$);

CREATE OR REPLACE FUNCTION reject_daily_verdict_snapshot_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'daily_verdict_snapshot is append-only; % is not allowed', TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER daily_verdict_snapshot_no_update_delete
BEFORE UPDATE OR DELETE ON daily_verdict_snapshot
FOR EACH ROW EXECUTE FUNCTION reject_daily_verdict_snapshot_mutation()$ddl$);

SELECT esquema_ddl($ddl$CREATE TRIGGER daily_verdict_snapshot_no_truncate
BEFORE TRUNCATE ON daily_verdict_snapshot
FOR EACH STATEMENT EXECUTE FUNCTION reject_daily_verdict_snapshot_mutation()$ddl$);
-- PR21_DAILY_VERDICT_SNAPSHOT_END

-- Contexto externo diario: 800 dias cubren dos años completos con margen para fines de
-- semana. Son pocas filas y evitan confundir los percentiles internos con datos macro.
CREATE TABLE IF NOT EXISTS external_macro_observation (
    series text NOT NULL CHECK (length(series) BETWEEN 1 AND 80),
    observed_on date NOT NULL,
    value double precision NOT NULL CHECK (finite_float8(value)),
    source text NOT NULL CHECK (length(source) BETWEEN 1 AND 100),
    fetched_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (series, observed_on)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS external_macro_observation_latest_idx
    ON external_macro_observation(series, observed_on DESC)$ddl$);

CREATE TABLE IF NOT EXISTS macro_event (
    event_key text NOT NULL CHECK (length(event_key) BETWEEN 1 AND 100),
    event_at timestamptz NOT NULL,
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
    importance smallint NOT NULL CHECK (importance BETWEEN 1 AND 3),
    source text NOT NULL CHECK (length(source) BETWEEN 1 AND 100),
    fetched_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (event_key, event_at)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS macro_event_upcoming_idx ON macro_event(event_at)$ddl$);

-- v1.4.9 (P2): distribucion medida de cada metrica por simbolo y ventana, para que los
-- umbrales salgan de los datos y no de una constante inventada.
--
-- Motivo concreto: ABSORPTION_MIN_RATIO=0.10 se aplicaba igual a 1m y a 4h. Medido sobre
-- 20 021 velas de 1 min, |delta|/volumen tiene p50 = 0.34 en 1 m y 0.045 en 4 h, asi que ese
-- 0.10 dejaba pasar el 78 % de las ventanas de 3 m y rechazaba el 87 % de las de 4 h. El ratio
-- decae al alargar la ventana (cancelacion), asi que el umbral TIENE que depender de ella.
--
-- Son ~30 filas (3 simbolos x 10 ventanas) y las refresca el job diario.
CREATE TABLE IF NOT EXISTS metric_baseline (
    symbol text NOT NULL REFERENCES symbols(symbol),
    metric text NOT NULL CHECK (length(metric) BETWEEN 1 AND 40),
    window_label text NOT NULL CHECK (length(window_label) BETWEEN 1 AND 10),
    window_seconds integer NOT NULL CHECK (window_seconds > 0),
    source_interval text NOT NULL CHECK (source_interval IN ('1min','5min','4hour','daily')),
    sample_count integer NOT NULL CHECK (sample_count >= 0),
    p50 double precision NOT NULL CHECK (finite_float8(p50)),
    p75 double precision NOT NULL CHECK (finite_float8(p75)),
    p90 double precision NOT NULL CHECK (finite_float8(p90)),
    p95 double precision NOT NULL CHECK (finite_float8(p95)),
    -- MAD, no desviacion tipica: la distribucion tiene cola y la media no la representa.
    mad double precision NOT NULL CHECK (finite_float8(mad) AND mad >= 0),
    sample_start timestamptz,
    sample_end timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, metric, window_label)
);

CREATE TABLE IF NOT EXISTS pipeline_heartbeat (
    service text PRIMARY KEY CHECK (length(service) BETWEEN 1 AND 100),
    updated_at timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('ok','degraded','error')),
    detail text CHECK (detail IS NULL OR length(detail) <= 500)
);
-- T14A >>>
SELECT esquema_ddl($ddl$
ALTER TABLE pipeline_heartbeat ADD COLUMN IF NOT EXISTS release text
    CHECK (release IS NULL OR length(release) BETWEEN 1 AND 64)$ddl$);
-- <<< T14A

CREATE TABLE IF NOT EXISTS service_ownership (
    service text NOT NULL CHECK (length(service) BETWEEN 1 AND 100),
    shard_index integer NOT NULL CHECK (shard_index >= 0),
    shard_count integer NOT NULL CHECK (shard_count > 0 AND shard_index < shard_count),
    generation bigint NOT NULL CHECK (generation > 0),
    acquired_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (service, shard_index, shard_count)
);

-- Upgrade existing v1.0/v1.1.0 installations where the CHECK constraint
-- did not include the scalp collector. CREATE TABLE IF NOT EXISTS does not
-- update constraints on an existing table, so this is intentionally explicit.
SELECT esquema_ddl($ddl$ALTER TABLE pipeline_heartbeat
    ADD CONSTRAINT pipeline_heartbeat_service_check
    CHECK (length(service) BETWEEN 1 AND 100)$ddl$);

CREATE TABLE IF NOT EXISTS external_api_rate_event (
    provider text NOT NULL,
    ts timestamptz NOT NULL DEFAULT now(),
    units integer NOT NULL CHECK (units > 0)
);

SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS external_api_rate_event_provider_ts_idx
    ON external_api_rate_event(provider, ts)$ddl$);

CREATE TABLE IF NOT EXISTS market_feed_health (
    feed text NOT NULL,
    exchange text NOT NULL,
    status text NOT NULL CHECK (status IN ('ok','degraded','error')),
    healthy_since timestamptz,
    last_loss_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now(),
    detail text CHECK (detail IS NULL OR length(detail) <= 500),
    PRIMARY KEY (feed, exchange)
);

SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS market_feed_health_updated_idx
    ON market_feed_health(feed, updated_at DESC)$ddl$);

CREATE TABLE IF NOT EXISTS market_feed_health_shard (
    feed text NOT NULL,
    exchange text NOT NULL,
    shard_index integer NOT NULL CHECK (shard_index >= 0),
    shard_count integer NOT NULL CHECK (shard_count > 0 AND shard_index < shard_count),
    status text NOT NULL CHECK (status IN ('ok','degraded','error')),
    healthy_since timestamptz,
    last_loss_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now(),
    detail text CHECK (detail IS NULL OR length(detail) <= 500),
    PRIMARY KEY (feed, exchange, shard_index, shard_count)
);

SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS market_feed_health_shard_updated_idx
    ON market_feed_health_shard(feed, exchange, shard_count, updated_at DESC)$ddl$);

-- PR19: provenance for materialized two-venue rows.
-- NULL = legacy/unverified. Old rows are not rewritten.
-- K52 · cuantos segundos del minuto estuvo el colector ESCUCHANDO. 60 es completo,
-- NULL es legado -filas escritas antes de que esto existiera-. El minuto que contiene
-- un arranque se escribe corto: medido el 2026-08-26 sobre 23 arranques, mediana 0.221
-- del trade_count de sus vecinos, con la linea base del mismo dia en 0.923. Sin esta
-- columna esa fila es INDISTINGUIBLE de una completa y nadie aguas abajo puede saberlo.
SELECT esquema_ddl($ddl$ALTER TABLE spot_trades_agg ADD COLUMN IF NOT EXISTS covered_seconds smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE futures_trades_agg ADD COLUMN IF NOT EXISTS covered_seconds smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE spot_trades_agg ADD COLUMN IF NOT EXISTS venue_count smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE spot_trades_realtime ADD COLUMN IF NOT EXISTS venue_count smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE futures_trades_agg ADD COLUMN IF NOT EXISTS venue_count smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE futures_trades_realtime ADD COLUMN IF NOT EXISTS venue_count smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE orderbook_snapshot ADD COLUMN IF NOT EXISTS venue_count smallint$ddl$);
-- L31 >>>
-- Z2-08 · el libro combinado tiene DOS horas: cuando se conocio el conjunto (ts, con la que se corta) y la de su fuente
-- mas lenta (esta, con la que se mide la edad). Sin DEFAULT: solo catalogo, ninguna fila se reescribe.
SELECT esquema_ddl($ddl$ALTER TABLE orderbook_snapshot ADD COLUMN IF NOT EXISTS oldest_source_ts timestamptz$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN orderbook_snapshot.oldest_source_ts IS
    'Solo en combined: el ts de su fuente mas lenta; ts es el reloj del escritor al hacer la fila. La edad es '
    'COALESCE(oldest_source_ts, ts). NULL=fila por venue, o combined de antes de L31, cuyo ts YA es el de esa fuente.'$ddl$);
-- <<< L31

DO $$
DECLARE
    table_name text;
    constraint_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'spot_trades_agg','spot_trades_realtime','futures_trades_agg',
        'futures_trades_realtime','orderbook_snapshot'
    ] LOOP
        constraint_name := table_name || '_venue_count_provenance_check';
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conrelid=to_regclass(format('%I.%I', current_schema(), table_name))
              AND conname=constraint_name
        ) THEN
            EXECUTE format(
                'ALTER TABLE %I ADD CONSTRAINT %I CHECK ('
                'venue_count IS NULL OR '
                '(exchange = ''combined'' AND venue_count = 2) OR '
                '(exchange IN (''binance'',''bybit'') AND venue_count = 1)'
                ')',
                table_name, constraint_name
            );
        END IF;
    END LOOP;
END
$$;

SELECT esquema_ddl($ddl$COMMENT ON COLUMN spot_trades_agg.covered_seconds IS
    'K52: segundos del minuto con el colector escuchando. 60=completo; <60=el minuto '
    'contiene un arranque y la fila va CORTA; NULL=legado, escrita antes de la marca.'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN futures_trades_agg.covered_seconds IS
    'K52: segundos del minuto con el colector escuchando. 60=completo; <60=el minuto '
    'contiene un arranque y la fila va CORTA; NULL=legado, escrita antes de la marca.'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN spot_trades_agg.venue_count IS
    'NULL=legacy/unverified; 1=explicit venue; 2=verified Binance+Bybit combined'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN spot_trades_realtime.venue_count IS
    'NULL=legacy/unverified; 1=explicit venue; 2=verified Binance+Bybit combined'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN futures_trades_agg.venue_count IS
    'NULL=legacy/unverified; 1=explicit venue; 2=verified Binance+Bybit combined'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN futures_trades_realtime.venue_count IS
    'NULL=legacy/unverified; 1=explicit venue; 2=verified Binance+Bybit combined'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN orderbook_snapshot.venue_count IS
    'NULL=legacy/unverified; 1=explicit venue; 2=verified Binance+Bybit combined'$ddl$);

-- Explicit continuity failures. Intervals are half-open [start_ts,end_ts): a gap ending
-- exactly when a metric window starts does not overlap it, while one starting exactly at
-- the window start does. Event streams may only use positive loss evidence; silence is
-- deliberately absent from the allowed evidence values.
CREATE TABLE IF NOT EXISTS data_gap (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    feed text NOT NULL CHECK (length(feed) BETWEEN 1 AND 80),
    feed_class text NOT NULL CHECK (feed_class IN ('cadence','event_stream')),
    exchange text NOT NULL CHECK (length(exchange) BETWEEN 1 AND 40),
    market text NOT NULL CHECK (length(market) BETWEEN 1 AND 40),
    symbol text NOT NULL CHECK (length(symbol) BETWEEN 1 AND 80),
    granularity text NOT NULL CHECK (length(granularity) BETWEEN 1 AND 40),
    start_ts timestamptz NOT NULL,
    end_ts timestamptz NOT NULL,
    expected_cadence interval,
    evidence_type text NOT NULL CHECK (
        evidence_type IN (
            'missing_interval', 'queue_full', 'disconnect',
            'sequence_discontinuity', 'collector_outage', 'source_failure'
        )
    ),
    detection_reason text NOT NULL CHECK (length(detection_reason) BETWEEN 1 AND 500),
    detection_source text NOT NULL CHECK (length(detection_source) BETWEEN 1 AND 120),
    status text NOT NULL DEFAULT 'unresolved'
        CHECK (status IN ('unresolved','recovered','unrecoverable')),
    detected_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    recovered_at timestamptz,
    recovered_by text,
    recovery_attempts integer NOT NULL DEFAULT 0 CHECK (recovery_attempts >= 0),
    last_recovery_attempt_at timestamptz,
    resolution_reason text,
    recovery_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    CHECK (start_ts < end_ts),
    CHECK (
        (feed_class = 'cadence' AND expected_cadence > interval '0 seconds'
         AND evidence_type = 'missing_interval')
        OR
        (feed_class = 'event_stream' AND expected_cadence IS NULL
         AND evidence_type <> 'missing_interval')
    ),
    CHECK (
        (status = 'unresolved' AND resolved_at IS NULL AND recovered_at IS NULL)
        OR
        (status = 'recovered' AND resolved_at IS NOT NULL AND recovered_at IS NOT NULL)
        OR
        (status = 'unrecoverable' AND resolved_at IS NOT NULL AND recovered_at IS NULL)
    ),
    UNIQUE (
        feed, exchange, market, symbol, granularity,
        start_ts, end_ts, evidence_type, detection_source
    )
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS data_gap_overlap_idx
    ON data_gap(feed, exchange, market, symbol, start_ts, end_ts)
    WHERE status IN ('unresolved','unrecoverable')$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS data_gap_status_detected_idx
    ON data_gap(status, detected_at DESC)$ddl$);

-- Daily UTC partitions balance the realtime retention horizons with a small, predictable
-- object count. Startup calls this function; the advisory transaction lock makes concurrent
-- service starts idempotent.
CREATE OR REPLACE FUNCTION ensure_temporal_partitions(
    reference_ts timestamptz DEFAULT now(),
    days_before integer DEFAULT 1,
    days_after integer DEFAULT 2
)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    managed_table text;
    partition_day date;
    child_name text;
    schema_name text := current_schema();
    parent_oid regclass;
    child_oid regclass;
    created_count integer := 0;
BEGIN
    IF days_before < 0 OR days_after < 0 THEN
        RAISE EXCEPTION 'partition lookaround must be non-negative';
    END IF;
    PERFORM pg_advisory_xact_lock(
        hashtextextended(schema_name || ':ensure_temporal_partitions', 0)
    );

    FOREACH managed_table IN ARRAY ARRAY[
        'futures_trades_realtime',
        'spot_trades_realtime',
        'orderbook_snapshot',
        'liquidations_realtime',
        'scalp_signal_snapshot',
        'orderflow_celda',
        'orderflow_celda_hora',
        'orderflow_minuto',
        'opciones_oi',
        'orderflow_orden',
        'orderflow_cinta',
        'derivados_vivo',
        'libro_foto',
        'libro_minuto',
        'libro_reposicion',
        'libro_honda'
    ] LOOP
        parent_oid := to_regclass(format('%I.%I', schema_name, managed_table));
        IF parent_oid IS NULL OR NOT EXISTS (
            SELECT 1 FROM pg_class WHERE oid = parent_oid AND relkind = 'p'
        ) THEN
            CONTINUE;
        END IF;

        FOR partition_day IN
            SELECT (reference_ts AT TIME ZONE 'UTC')::date + day_offset
            FROM generate_series(-days_before, days_after) AS day_offset
        LOOP
            child_name := managed_table || '_p' || to_char(partition_day, 'YYYYMMDD');
            child_oid := to_regclass(format('%I.%I', schema_name, child_name));
            IF child_oid IS NULL THEN
                EXECUTE format(
                    'CREATE TABLE %I.%I PARTITION OF %I.%I '
                    'FOR VALUES FROM (%L) TO (%L)',
                    schema_name,
                    child_name,
                    schema_name,
                    managed_table,
                    partition_day::timestamp AT TIME ZONE 'UTC',
                    (partition_day + 1)::timestamp AT TIME ZONE 'UTC'
                );
                created_count := created_count + 1;
                child_oid := to_regclass(format('%I.%I', schema_name, child_name));
            END IF;
            IF NOT EXISTS (
                SELECT 1
                FROM pg_inherits
                WHERE inhparent = parent_oid AND inhrelid = child_oid
            ) THEN
                RAISE EXCEPTION '% exists but is not a partition of %', child_name, managed_table;
            END IF;
        END LOOP;
    END LOOP;
    RETURN created_count;
END
$$;

CREATE OR REPLACE FUNCTION drop_expired_temporal_partitions(
    parent_name text,
    cutoff timestamptz
)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    allowed constant text[] := ARRAY[
        'futures_trades_realtime',
        'spot_trades_realtime',
        'orderbook_snapshot',
        'liquidations_realtime',
        'scalp_signal_snapshot',
        'orderflow_celda',
        'orderflow_celda_hora',
        'orderflow_minuto',
        'opciones_oi',
        'orderflow_orden',
        'orderflow_cinta',
        'derivados_vivo',
        'libro_foto',
        'libro_minuto',
        'libro_reposicion',
        'libro_honda'
    ];
    schema_name text := current_schema();
    parent_oid regclass;
    child record;
    partition_day date;
    dropped_count integer := 0;
BEGIN
    IF NOT parent_name = ANY(allowed) THEN
        RAISE EXCEPTION 'table is not managed by temporal partitioning: %', parent_name;
    END IF;
    parent_oid := to_regclass(format('%I.%I', schema_name, parent_name));
    IF parent_oid IS NULL OR NOT EXISTS (
        SELECT 1 FROM pg_class WHERE oid = parent_oid AND relkind = 'p'
    ) THEN
        RAISE EXCEPTION '% is not a partitioned table', parent_name;
    END IF;
    PERFORM pg_advisory_xact_lock(
        hashtextextended(schema_name || ':retention:' || parent_name, 0)
    );

    FOR child IN
        SELECT c.relname
        FROM pg_inherits i
        JOIN pg_class c ON c.oid = i.inhrelid
        WHERE i.inhparent = parent_oid
          AND c.relname ~ ('^' || parent_name || '_p[0-9]{8}$')
        ORDER BY c.relname
    LOOP
        partition_day := to_date(right(child.relname, 8), 'YYYYMMDD');
        IF (partition_day + 1)::timestamp AT TIME ZONE 'UTC' <= cutoff THEN
            EXECUTE format('DROP TABLE %I.%I', schema_name, child.relname);
            dropped_count := dropped_count + 1;
        END IF;
    END LOOP;
    RETURN dropped_count;
END
$$;

CREATE OR REPLACE FUNCTION apply_temporal_retention(
    parent_name text,
    retention_hours integer
)
RETURNS bigint
LANGUAGE plpgsql
AS $$
DECLARE
    cutoff timestamptz;
    deleted_count bigint;
BEGIN
    IF retention_hours <= 0 THEN
        RAISE EXCEPTION 'retention_hours must be positive';
    END IF;
    cutoff := statement_timestamp() - make_interval(hours => retention_hours);
    PERFORM ensure_temporal_partitions();
    PERFORM drop_expired_temporal_partitions(parent_name, cutoff);
    EXECUTE format('DELETE FROM %I.%I WHERE ts < $1', current_schema(), parent_name)
        USING cutoff;
    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RETURN deleted_count;
END
$$;

SELECT ensure_temporal_partitions();

COMMIT;

-- L51 cadencia >>>
-- Z2-23 · un hueco de cadencia (missing_interval) exige su cadencia, y positiva. El CHECK de clase de data_gap da
-- NULL si la cadencia falta, y un CHECK que da NULL deja pasar la fila. Este no puede dar NULL. Se suma al viejo.
-- Dos transacciones, para que el AccessExclusive del ADD no dure lo que dura leer la tabla: el ADD va NOT VALID (no
-- lee filas) y VALIDATE lee con ShareUpdateExclusive (se sigue leyendo y escribiendo). Con filas viejas que no
-- cumplen no falla: las cuenta, avisa y la deja NOT VALID; el siguiente despliegue lo intenta de nuevo. Una fila
-- vieja mala no admite ningun UPDATE hasta corregirla. No va por esquema_ddl(): compararia «NOT VALID» con la ya
-- validada, y la quitaria y pondria en cada despliegue. Validada, solo se mira el catalogo.
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'data_gap'::regclass
                   AND conname = 'data_gap_cadencia_positiva_check') THEN
        ALTER TABLE data_gap ADD CONSTRAINT data_gap_cadencia_positiva_check CHECK (
            feed_class <> 'cadence' OR evidence_type <> 'missing_interval'
            OR (expected_cadence IS NOT NULL AND expected_cadence > interval '0 seconds')
        ) NOT VALID;
    END IF;
END
$$;
COMMIT;
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
DECLARE
    malas bigint;
    primeras bigint[];
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'data_gap'::regclass
               AND conname = 'data_gap_cadencia_positiva_check' AND convalidated) THEN
        RETURN;
    END IF;
    SELECT count(*), (array_agg(id ORDER BY id))[1:10] INTO malas, primeras FROM data_gap
    WHERE feed_class = 'cadence' AND evidence_type = 'missing_interval'
      AND (expected_cadence IS NULL OR expected_cadence <= interval '0 seconds');
    IF malas > 0 THEN
        RAISE WARNING 'L51: % huecos de cadencia sin cadencia positiva en data_gap (primeros id: %); '
            'data_gap_cadencia_positiva_check queda NOT VALID', malas, primeras;
        RETURN;
    END IF;
    ALTER TABLE data_gap VALIDATE CONSTRAINT data_gap_cadencia_positiva_check;
END
$$;
COMMIT;
-- <<< L51 cadencia

-- L26V componentes >>>
-- daily_verdict guarda swing_components sin la regla que si tiene daily_verdict_snapshot: una lista, o NULL. Entra
-- NOT VALID y se valida si las filas guardadas la cumplen; si no, las cuenta, avisa y la deja NOT VALID sin fallar.
-- No va por esquema_ddl() por lo mismo que la de arriba. Validada, solo se mira el catalogo.
BEGIN;
SET LOCAL lock_timeout = '10s';
DO $$
DECLARE
    malas bigint;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'daily_verdict'::regclass
               AND conname = 'daily_verdict_swing_components_lista_check' AND convalidated) THEN
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'daily_verdict'::regclass
                   AND conname = 'daily_verdict_swing_components_lista_check') THEN
        ALTER TABLE daily_verdict ADD CONSTRAINT daily_verdict_swing_components_lista_check CHECK (
            swing_components IS NULL OR jsonb_typeof(swing_components) = 'array'
        ) NOT VALID;
    END IF;
    SELECT count(*) INTO malas FROM daily_verdict WHERE jsonb_typeof(swing_components) <> 'array';
    IF malas > 0 THEN
        RAISE WARNING 'L26V: % filas de daily_verdict con swing_components que no es una lista; '
            'daily_verdict_swing_components_lista_check queda NOT VALID', malas;
        RETURN;
    END IF;
    ALTER TABLE daily_verdict VALIDATE CONSTRAINT daily_verdict_swing_components_lista_check;
END
$$;
COMMIT;
-- <<< L26V componentes

-- L56-E guarda >>>
-- LA VUELTA ATRAS. El codigo anterior a la version 2 del resultado termina TODA fila pendiente desde reference_price,
-- sin mirar su version, y una fila terminada ya no se corrige. Aqui una fila de la version 2 solo se termina con SU
-- regla: evaluada, desde el punto medio de su libro valido de Binance; sin ese libro, no evaluable y con el motivo del
-- libro. Lo que no la cumple no se guarda: sigue pendiente, vuelve a la cola 15 min despues (MISSING_DATA_RETRY) y la
-- pasada sigue con las demas; una excepcion pararia tambien las de la version 1. `attempts` cuenta los rechazos;
-- last_attempt_at NO se mueve, porque la retencion lo lee. Los BEFORE corren por orden de nombre: primero
-- signal_outcome_guard_update_delete (final o identidad tocada: excepcion) y despues este.
-- Transaccion propia: el candado del CREATE TRIGGER dura lo que el CREATE, no lo que el bloque grande.
BEGIN;
SET LOCAL lock_timeout = '10s';
CREATE OR REPLACE FUNCTION signal_outcome_regla_de_su_version()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    medio double precision := (
        SELECT libro.mid_px FROM signal_execution_snapshot AS libro
        WHERE libro.observation_id = NEW.observation_id AND libro.exchange = 'binance' AND libro.status = 'valid');
BEGIN
    IF (NEW.status = 'evaluated' AND NEW.entry_reference_price IS DISTINCT FROM medio)
       OR (NEW.status = 'not_evaluable' AND NOT starts_with(NEW.final_reason, 'own_market_book')
           AND (medio IS NULL OR NEW.final_reason = 'missing_reference_price')) THEN
        NEW := OLD;
        NEW.attempts := OLD.attempts + 1;
        NEW.next_attempt_at := clock_timestamp() + interval '15 minutes';
    END IF;
    RETURN NEW;
END
$$;
SELECT esquema_ddl($ddl$CREATE TRIGGER signal_outcome_regla_de_su_version
BEFORE UPDATE ON signal_outcome
FOR EACH ROW WHEN (NEW.outcome_version = 2 AND NEW.status <> 'pending')
EXECUTE FUNCTION signal_outcome_regla_de_su_version()$ddl$);
COMMIT;
-- <<< L56-E guarda

-- psql deployment entry point: CREATE TABLE IF NOT EXISTS cannot convert legacy
-- ordinary tables. This include executes the verified transactional conversion.
-- Inlined from sql/migrations/20260809_temporal_partitioning.sql.
-- schema.sql must be self-contained: the production deploy wrapper
-- (deploy-coinalyze, outside the repo) copies ONLY this file to a scratch
-- path before running psql -f on it, so a relative \ir include silently
-- fails to find sql/migrations/ there (psql exits 0 on a missing \ir
-- target, which would make the deploy wrapper report success while the
-- actual partition migration never ran). The migration below is
-- idempotent (verified: safe to run on every deploy).
BEGIN;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL lock_timeout = '10s';

CREATE TABLE IF NOT EXISTS schema_migration (
    name text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Online safety is deliberate: all five sources are locked before the first copy, every
-- replacement is verified, and only then are names swapped in this same transaction.
DO $$
DECLARE
    schema_name text := current_schema();
    managed constant text[] := ARRAY[
        'futures_trades_realtime',
        'spot_trades_realtime',
        'orderbook_snapshot',
        'liquidations_realtime',
        'scalp_signal_snapshot'
    ];
    source_name text;
    replacement_name text;
    partition_day date;
    first_day date;
    last_day date;
    source_count bigint;
    replacement_count bigint;
    source_min timestamptz;
    replacement_min timestamptz;
    source_max timestamptz;
    replacement_max timestamptz;
    mismatch_count integer;
    partitioned_count integer;
    ordinary_count integer;
    bridge_recorded boolean;
    liquidation_arbiter_ready boolean;
BEGIN
    SELECT count(*) FILTER (WHERE c.relkind = 'p'),
           count(*) FILTER (WHERE c.relkind = 'r')
    INTO partitioned_count, ordinary_count
    FROM unnest(managed) AS names(name)
    LEFT JOIN pg_class c
      ON c.oid = to_regclass(format('%I.%I', schema_name, names.name));

    IF partitioned_count = cardinality(managed) THEN
        RETURN;
    END IF;
    IF ordinary_count <> cardinality(managed) OR partitioned_count <> 0 THEN
        RAISE EXCEPTION
            'temporal partition migration requires all five logical parents to be ordinary tables';
    END IF;

    SELECT EXISTS (
        SELECT 1 FROM schema_migration
        WHERE name = '20260809_partition_compatibility_bridge'
    ) INTO bridge_recorded;
    IF NOT bridge_recorded THEN
        RAISE EXCEPTION
            'temporal partition migration requires the partition compatibility bridge release';
    END IF;

    SELECT EXISTS (
        SELECT 1
        FROM pg_index AS index_definition
        WHERE index_definition.indrelid =
              to_regclass(format('%I.liquidations_realtime', schema_name))
          AND index_definition.indisunique
          AND index_definition.indisvalid
          AND index_definition.indpred IS NULL
          AND index_definition.indexprs IS NULL
          AND (
              SELECT array_agg(attribute.attname::text ORDER BY key_column.ordinality)
              FROM unnest(index_definition.indkey)
                WITH ORDINALITY AS key_column(attnum, ordinality)
              JOIN pg_attribute AS attribute
                ON attribute.attrelid = index_definition.indrelid
               AND attribute.attnum = key_column.attnum
          ) = ARRAY['exchange', 'event_id', 'ts']::text[]
    ) INTO liquidation_arbiter_ready;
    IF NOT liquidation_arbiter_ready THEN
        RAISE EXCEPTION
            'temporal partition migration requires the bridge liquidation conflict arbiter';
    END IF;
    FOREACH source_name IN ARRAY managed LOOP
        IF to_regclass(format('%I.%I', schema_name, source_name || '_unpartitioned_backup'))
            IS NOT NULL
        THEN
            RAISE EXCEPTION 'backup relation already exists for %', source_name;
        END IF;
        IF to_regclass(format('%I.%I', schema_name, source_name || '__partitioned'))
            IS NOT NULL
        THEN
            RAISE EXCEPTION 'replacement relation already exists for %', source_name;
        END IF;
    END LOOP;

    EXECUTE format(
        'LOCK TABLE %I.futures_trades_realtime, %I.spot_trades_realtime, '
        '%I.orderbook_snapshot, %I.liquidations_realtime, '
        '%I.scalp_signal_snapshot IN ACCESS EXCLUSIVE MODE',
        schema_name, schema_name, schema_name, schema_name, schema_name
    );

    EXECUTE format(
        'CREATE TABLE %I.futures_trades_realtime__partitioned '
        '(LIKE %I.futures_trades_realtime INCLUDING DEFAULTS INCLUDING CONSTRAINTS '
        'INCLUDING GENERATED INCLUDING IDENTITY INCLUDING STORAGE INCLUDING COMPRESSION '
        'INCLUDING COMMENTS) PARTITION BY RANGE (ts)', schema_name, schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.futures_trades_realtime__partitioned '
        'ADD CONSTRAINT futures_trades_realtime__partitioned_pkey '
        'PRIMARY KEY (symbol, exchange, ts)', schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.futures_trades_realtime__partitioned '
        'ADD CONSTRAINT futures_trades_realtime__partitioned_symbol_fkey '
        'FOREIGN KEY (symbol) REFERENCES %I.symbols(symbol)', schema_name, schema_name
    );
    EXECUTE format(
        'CREATE INDEX futures_trades_realtime__partitioned_ts_idx '
        'ON %I.futures_trades_realtime__partitioned(ts DESC)', schema_name
    );
    EXECUTE format(
        'CREATE INDEX futures_trades_realtime__partitioned_symbol_exchange_ts_idx '
        'ON %I.futures_trades_realtime__partitioned(symbol, exchange, ts DESC)', schema_name
    );

    EXECUTE format(
        'CREATE TABLE %I.spot_trades_realtime__partitioned '
        '(LIKE %I.spot_trades_realtime INCLUDING DEFAULTS INCLUDING CONSTRAINTS '
        'INCLUDING GENERATED INCLUDING IDENTITY INCLUDING STORAGE INCLUDING COMPRESSION '
        'INCLUDING COMMENTS) PARTITION BY RANGE (ts)', schema_name, schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.spot_trades_realtime__partitioned '
        'ADD CONSTRAINT spot_trades_realtime__partitioned_pkey '
        'PRIMARY KEY (symbol, exchange, ts)', schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.spot_trades_realtime__partitioned '
        'ADD CONSTRAINT spot_trades_realtime__partitioned_symbol_fkey '
        'FOREIGN KEY (symbol) REFERENCES %I.market_assets(base_asset)', schema_name, schema_name
    );
    EXECUTE format(
        'CREATE INDEX spot_trades_realtime__partitioned_ts_idx '
        'ON %I.spot_trades_realtime__partitioned(ts DESC)', schema_name
    );
    EXECUTE format(
        'CREATE INDEX spot_trades_realtime__partitioned_symbol_exchange_ts_idx '
        'ON %I.spot_trades_realtime__partitioned(symbol, exchange, ts DESC)', schema_name
    );

    EXECUTE format(
        'CREATE TABLE %I.orderbook_snapshot__partitioned '
        '(LIKE %I.orderbook_snapshot INCLUDING DEFAULTS INCLUDING CONSTRAINTS '
        'INCLUDING GENERATED INCLUDING IDENTITY INCLUDING STORAGE INCLUDING COMPRESSION '
        'INCLUDING COMMENTS) PARTITION BY RANGE (ts)', schema_name, schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.orderbook_snapshot__partitioned '
        'DROP CONSTRAINT IF EXISTS orderbook_snapshot_non_crossed_check', schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.orderbook_snapshot__partitioned '
        'ADD CONSTRAINT orderbook_snapshot__partitioned_pkey '
        'PRIMARY KEY (symbol, exchange, ts)', schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.orderbook_snapshot__partitioned '
        'ADD CONSTRAINT orderbook_snapshot__partitioned_symbol_fkey '
        'FOREIGN KEY (symbol) REFERENCES %I.symbols(symbol)', schema_name, schema_name
    );
    EXECUTE format(
        'CREATE INDEX orderbook_snapshot__partitioned_ts_idx '
        'ON %I.orderbook_snapshot__partitioned(ts DESC)', schema_name
    );
    EXECUTE format(
        'CREATE INDEX orderbook_snapshot__partitioned_symbol_exchange_ts_idx '
        'ON %I.orderbook_snapshot__partitioned(symbol, exchange, ts DESC)', schema_name
    );

    EXECUTE format(
        'CREATE TABLE %I.liquidations_realtime__partitioned '
        '(LIKE %I.liquidations_realtime INCLUDING DEFAULTS INCLUDING CONSTRAINTS '
        'INCLUDING GENERATED INCLUDING IDENTITY INCLUDING STORAGE INCLUDING COMPRESSION '
        'INCLUDING COMMENTS) PARTITION BY RANGE (ts)', schema_name, schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.liquidations_realtime__partitioned '
        'ADD CONSTRAINT liquidations_realtime__partitioned_pkey '
        'PRIMARY KEY (exchange, event_id, ts)', schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.liquidations_realtime__partitioned '
        'ADD CONSTRAINT liquidations_realtime__partitioned_symbol_fkey '
        'FOREIGN KEY (symbol) REFERENCES %I.symbols(symbol)', schema_name, schema_name
    );
    EXECUTE format(
        'CREATE INDEX liquidations_realtime__partitioned_symbol_ts_idx '
        'ON %I.liquidations_realtime__partitioned(symbol, ts DESC)', schema_name
    );

    EXECUTE format(
        'CREATE TABLE %I.scalp_signal_snapshot__partitioned '
        '(LIKE %I.scalp_signal_snapshot INCLUDING DEFAULTS INCLUDING CONSTRAINTS '
        'INCLUDING GENERATED INCLUDING IDENTITY INCLUDING STORAGE INCLUDING COMPRESSION '
        'INCLUDING COMMENTS) PARTITION BY RANGE (ts)', schema_name, schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.scalp_signal_snapshot__partitioned '
        'ADD CONSTRAINT scalp_signal_snapshot__partitioned_pkey '
        'PRIMARY KEY (symbol, ts)', schema_name
    );
    EXECUTE format(
        'ALTER TABLE %I.scalp_signal_snapshot__partitioned '
        'ADD CONSTRAINT scalp_signal_snapshot__partitioned_symbol_fkey '
        'FOREIGN KEY (symbol) REFERENCES %I.symbols(symbol)', schema_name, schema_name
    );
    EXECUTE format(
        'CREATE INDEX scalp_signal_snapshot__partitioned_latest_idx '
        'ON %I.scalp_signal_snapshot__partitioned(symbol, ts DESC)', schema_name
    );
    EXECUTE format(
        'CREATE INDEX scalp_signal_snapshot__partitioned_state_idx '
        'ON %I.scalp_signal_snapshot__partitioned(symbol, state, ts DESC)', schema_name
    );

    -- Every source receives daily partitions spanning all existing rows plus two future UTC
    -- days. Child names already use the final logical-parent prefix, so lifecycle functions
    -- do not depend on migration-only names after the swap.
    FOREACH source_name IN ARRAY managed LOOP
        replacement_name := source_name || '__partitioned';
        EXECUTE format(
            'SELECT COALESCE(min(ts)::date, (now() AT TIME ZONE ''UTC'')::date - 1), '
            'GREATEST(COALESCE(max(ts)::date, (now() AT TIME ZONE ''UTC'')::date), '
            '(now() AT TIME ZONE ''UTC'')::date + 2) FROM %I.%I',
            schema_name, source_name
        ) INTO first_day, last_day;
        FOR partition_day IN
            SELECT day_value::date
            FROM generate_series(
                first_day::timestamp,
                last_day::timestamp,
                interval '1 day'
            ) AS day_value
        LOOP
            EXECUTE format(
                'CREATE TABLE %I.%I PARTITION OF %I.%I '
                'FOR VALUES FROM (%L) TO (%L)',
                schema_name,
                source_name || '_p' || to_char(partition_day, 'YYYYMMDD'),
                schema_name,
                replacement_name,
                partition_day::timestamp AT TIME ZONE 'UTC',
                (partition_day + 1)::timestamp AT TIME ZONE 'UTC'
            );
        END LOOP;
        EXECUTE format('INSERT INTO %I.%I SELECT * FROM %I.%I',
                       schema_name, replacement_name, schema_name, source_name);
    END LOOP;

    EXECUTE format(
        'ALTER TABLE %I.orderbook_snapshot__partitioned '
        'ADD CONSTRAINT orderbook_snapshot_non_crossed_check '
        'CHECK (bid_px IS NULL OR ask_px IS NULL OR ask_px >= bid_px) NOT VALID', schema_name
    );

    -- Verify rows, timestamp extent, column definitions, checks/FKs, primary-key partition
    -- compatibility, and expected index cardinality before any logical name can change.
    FOREACH source_name IN ARRAY managed LOOP
        replacement_name := source_name || '__partitioned';
        EXECUTE format('SELECT count(*), min(ts), max(ts) FROM %I.%I',
                       schema_name, source_name)
            INTO source_count, source_min, source_max;
        EXECUTE format('SELECT count(*), min(ts), max(ts) FROM %I.%I',
                       schema_name, replacement_name)
            INTO replacement_count, replacement_min, replacement_max;
        IF (source_count, source_min, source_max) IS DISTINCT FROM
           (replacement_count, replacement_min, replacement_max)
        THEN
            RAISE EXCEPTION 'COUNT/MIN/MAX verification failed for %', source_name;
        END IF;

        SELECT count(*) INTO mismatch_count
        FROM (
            SELECT a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
                   a.attidentity, a.attgenerated, pg_get_expr(d.adbin, d.adrelid) AS default_expr
            FROM pg_attribute a
            LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
            WHERE a.attrelid = to_regclass(format('%I.%I', schema_name, source_name))
              AND a.attnum > 0 AND NOT a.attisdropped
            EXCEPT
            SELECT a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
                   a.attidentity, a.attgenerated, pg_get_expr(d.adbin, d.adrelid) AS default_expr
            FROM pg_attribute a
            LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
            WHERE a.attrelid = to_regclass(format('%I.%I', schema_name, replacement_name))
              AND a.attnum > 0 AND NOT a.attisdropped
        ) differences;
        IF mismatch_count <> 0 THEN
            RAISE EXCEPTION 'column verification failed for %', source_name;
        END IF;

        SELECT count(*) INTO mismatch_count
        FROM (
            SELECT contype, pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = to_regclass(format('%I.%I', schema_name, source_name))
              AND contype IN ('c', 'f')
            EXCEPT
            SELECT contype, pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = to_regclass(format('%I.%I', schema_name, replacement_name))
              AND contype IN ('c', 'f')
        ) differences;
        IF mismatch_count <> 0 THEN
            RAISE EXCEPTION 'constraint verification failed for %', source_name;
        END IF;

        SELECT count(*) INTO mismatch_count
        FROM pg_constraint c
        WHERE c.conrelid = to_regclass(format('%I.%I', schema_name, replacement_name))
          AND c.contype = 'p'
          AND NOT EXISTS (
              SELECT 1
              FROM unnest(c.conkey) AS key(attnum)
              JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = key.attnum
              WHERE a.attname = 'ts'
          );
        IF mismatch_count <> 0 OR NOT EXISTS (
            SELECT 1 FROM pg_constraint c
            WHERE c.conrelid = to_regclass(format('%I.%I', schema_name, replacement_name))
              AND c.contype = 'p'
        ) THEN
            RAISE EXCEPTION 'partition-compatible primary key verification failed for %', source_name;
        END IF;

        IF (SELECT count(*) FROM pg_index AS replacement_index
            WHERE replacement_index.indrelid =
                  to_regclass(format('%I.%I', schema_name, replacement_name))
              AND NOT replacement_index.indisprimary)
           <
           (SELECT count(*) FROM pg_index AS source_index
            JOIN pg_class AS source_index_relation
              ON source_index_relation.oid = source_index.indexrelid
            WHERE source_index.indrelid =
                  to_regclass(format('%I.%I', schema_name, source_name))
              AND NOT source_index.indisprimary
              AND NOT (
                  source_name = 'liquidations_realtime'
                  AND source_index_relation.relname =
                      'liquidations_realtime_exchange_event_ts_uidx'
              ))
        THEN
            RAISE EXCEPTION 'index verification failed for %', source_name;
        END IF;
    END LOOP;

    FOREACH source_name IN ARRAY managed LOOP
        replacement_name := source_name || '__partitioned';
        EXECUTE format('ALTER TABLE %I.%I RENAME TO %I',
                       schema_name, source_name, source_name || '_unpartitioned_backup');
        EXECUTE format('ALTER TABLE %I.%I RENAME TO %I',
                       schema_name, replacement_name, source_name);
    END LOOP;
END
$$;

-- The old liquidation key could be global without ts. The partitioned primary key must
-- include ts, so this trigger preserves the stronger cross-partition (exchange,event_id)
-- identity under a transaction advisory lock.
CREATE OR REPLACE FUNCTION enforce_liquidation_event_unique()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(
        hashtextextended('liquidation-event:' || NEW.exchange || ':' || NEW.event_id, 0)
    );
    IF EXISTS (
        SELECT 1 FROM liquidations_realtime
        WHERE exchange = NEW.exchange AND event_id = NEW.event_id
    ) THEN
        RETURN NULL;
    END IF;
    RETURN NEW;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER liquidations_realtime_event_unique_trigger
BEFORE INSERT ON liquidations_realtime
FOR EACH ROW EXECUTE FUNCTION enforce_liquidation_event_unique()$ddl$);

CREATE OR REPLACE FUNCTION ensure_temporal_partitions(
    reference_ts timestamptz DEFAULT now(),
    days_before integer DEFAULT 1,
    days_after integer DEFAULT 2
)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    managed_table text;
    partition_day date;
    child_name text;
    schema_name text := current_schema();
    parent_oid regclass;
    child_oid regclass;
    created_count integer := 0;
BEGIN
    IF days_before < 0 OR days_after < 0 THEN
        RAISE EXCEPTION 'partition lookaround must be non-negative';
    END IF;
    PERFORM pg_advisory_xact_lock(
        hashtextextended(schema_name || ':ensure_temporal_partitions', 0)
    );
    FOREACH managed_table IN ARRAY ARRAY[
        'futures_trades_realtime', 'spot_trades_realtime', 'orderbook_snapshot',
        'liquidations_realtime', 'scalp_signal_snapshot'
    ] LOOP
        parent_oid := to_regclass(format('%I.%I', schema_name, managed_table));
        IF parent_oid IS NULL OR NOT EXISTS (
            SELECT 1 FROM pg_class WHERE oid = parent_oid AND relkind = 'p'
        ) THEN
            CONTINUE;
        END IF;
        FOR partition_day IN
            SELECT (reference_ts AT TIME ZONE 'UTC')::date + day_offset
            FROM generate_series(-days_before, days_after) AS day_offset
        LOOP
            child_name := managed_table || '_p' || to_char(partition_day, 'YYYYMMDD');
            child_oid := to_regclass(format('%I.%I', schema_name, child_name));
            IF child_oid IS NULL THEN
                EXECUTE format(
                    'CREATE TABLE %I.%I PARTITION OF %I.%I FOR VALUES FROM (%L) TO (%L)',
                    schema_name, child_name, schema_name, managed_table,
                    partition_day::timestamp AT TIME ZONE 'UTC',
                    (partition_day + 1)::timestamp AT TIME ZONE 'UTC'
                );
                created_count := created_count + 1;
                child_oid := to_regclass(format('%I.%I', schema_name, child_name));
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_inherits
                WHERE inhparent = parent_oid AND inhrelid = child_oid
            ) THEN
                RAISE EXCEPTION '% exists but is not a partition of %', child_name, managed_table;
            END IF;
        END LOOP;
    END LOOP;
    RETURN created_count;
END
$$;

CREATE OR REPLACE FUNCTION drop_expired_temporal_partitions(
    parent_name text,
    cutoff timestamptz
)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    allowed constant text[] := ARRAY[
        'futures_trades_realtime', 'spot_trades_realtime', 'orderbook_snapshot',
        'liquidations_realtime', 'scalp_signal_snapshot'
    ];
    schema_name text := current_schema();
    parent_oid regclass;
    child record;
    partition_day date;
    dropped_count integer := 0;
BEGIN
    IF NOT parent_name = ANY(allowed) THEN
        RAISE EXCEPTION 'table is not managed by temporal partitioning: %', parent_name;
    END IF;
    parent_oid := to_regclass(format('%I.%I', schema_name, parent_name));
    IF parent_oid IS NULL OR NOT EXISTS (
        SELECT 1 FROM pg_class WHERE oid = parent_oid AND relkind = 'p'
    ) THEN
        RAISE EXCEPTION '% is not a partitioned table', parent_name;
    END IF;
    PERFORM pg_advisory_xact_lock(
        hashtextextended(schema_name || ':retention:' || parent_name, 0)
    );
    FOR child IN
        SELECT c.relname
        FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
        WHERE i.inhparent = parent_oid
          AND c.relname ~ ('^' || parent_name || '_p[0-9]{8}$')
        ORDER BY c.relname
    LOOP
        partition_day := to_date(right(child.relname, 8), 'YYYYMMDD');
        IF (partition_day + 1)::timestamp AT TIME ZONE 'UTC' <= cutoff THEN
            EXECUTE format('DROP TABLE %I.%I', schema_name, child.relname);
            dropped_count := dropped_count + 1;
        END IF;
    END LOOP;
    RETURN dropped_count;
END
$$;

CREATE OR REPLACE FUNCTION apply_temporal_retention(
    parent_name text,
    retention_hours integer
)
RETURNS bigint
LANGUAGE plpgsql
AS $$
DECLARE
    cutoff timestamptz;
    deleted_count bigint;
BEGIN
    IF retention_hours <= 0 THEN
        RAISE EXCEPTION 'retention_hours must be positive';
    END IF;
    cutoff := statement_timestamp() - make_interval(hours => retention_hours);
    PERFORM ensure_temporal_partitions();
    PERFORM drop_expired_temporal_partitions(parent_name, cutoff);
    EXECUTE format('DELETE FROM %I.%I WHERE ts < $1', current_schema(), parent_name)
        USING cutoff;
    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RETURN deleted_count;
END
$$;

SELECT ensure_temporal_partitions();

INSERT INTO schema_migration(name)
VALUES ('20260809_temporal_partitioning')
ON CONFLICT (name) DO NOTHING;
COMMIT;

BEGIN;
-- PR20_F3_F4_F7_BEGIN
-- F4: NULL means price direction was not measurable. Zero is reserved for a real
-- measured lateral move inside +/-20 bps.
SELECT esquema_ddl($ddl$ALTER TABLE metrics_snapshot ALTER COLUMN price_dir_1h DROP NOT NULL$ddl$);
-- F3: partial daily sessions must preserve absence. Existing rows are legacy/unverified
-- until prospectively recalculated by the v1 coverage contract.
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ALTER COLUMN cvd_spot_usd DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ALTER COLUMN cvd_fut_usd DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ALTER COLUMN inst_delta_usd DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ALTER COLUMN price_open DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ALTER COLUMN price_close DROP NOT NULL$ddl$);

SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS session_coverage_version smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS session_expected_minutes integer$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS futures_ohlcv_minutes integer$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS spot_2v_minutes integer$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS session_expected_5m_samples integer$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS oi_5m_samples integer$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS funding_5m_samples integer$ddl$);

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid='daily_session_agg'::regclass
      AND conname='daily_session_agg_pr20_coverage_check'
  ) THEN
    ALTER TABLE daily_session_agg ADD CONSTRAINT daily_session_agg_pr20_coverage_check CHECK (
      session_coverage_version IS NULL OR (
        session_coverage_version = 1
        AND session_expected_minutes IS NOT NULL AND session_expected_minutes > 0
        AND futures_ohlcv_minutes IS NOT NULL
          AND futures_ohlcv_minutes BETWEEN 0 AND session_expected_minutes
        AND spot_2v_minutes IS NOT NULL
          AND spot_2v_minutes BETWEEN 0 AND session_expected_minutes
        AND cvd_fut_2v_minutes IS NOT NULL
          AND cvd_fut_2v_minutes BETWEEN 0 AND session_expected_minutes
        AND session_expected_5m_samples IS NOT NULL AND session_expected_5m_samples > 0
        AND session_expected_5m_samples * 5 = session_expected_minutes
        AND oi_5m_samples IS NOT NULL
          AND oi_5m_samples BETWEEN 0 AND session_expected_5m_samples
        AND funding_5m_samples IS NOT NULL
          AND funding_5m_samples BETWEEN 0 AND session_expected_5m_samples
      )
    );
  END IF;
END $$;

SELECT esquema_ddl($ddl$COMMENT ON COLUMN daily_session_agg.session_coverage_version IS
  'NULL=legacy/unverified; 1=PR20 DST-aware metric-specific coverage'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN daily_session_agg.session_expected_minutes IS
  'Expected 1-minute samples from exact NYSE session_bounds; naturally 1380/1440/1500 across DST'$ddl$);
-- PR20_F3_F4_F7_END
COMMIT;
-- PR24: prospective daily projection provenance and immutable verdict outcomes.
-- No historical rows are rewritten or backfilled.
BEGIN;

SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ADD COLUMN IF NOT EXISTS updated_at timestamptz$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ALTER COLUMN updated_at DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg ALTER COLUMN updated_at DROP DEFAULT$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN daily_session_agg.updated_at IS
  'Prospective refresh time for the mutable daily projection; NULL on untouched legacy rows.'$ddl$);

SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg
  ADD COLUMN IF NOT EXISTS liquidation_coverage_version smallint$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg
  ADD COLUMN IF NOT EXISTS liquidation_observed_at timestamptz$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg
  ADD COLUMN IF NOT EXISTS liquidation_source_start_at timestamptz$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg
  ADD COLUMN IF NOT EXISTS liquidation_source_cutoff_at timestamptz$ddl$);

SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg
  ADD CONSTRAINT daily_session_agg_pr20_coverage_check CHECK (
    session_coverage_version IS NULL OR (
      session_coverage_version IN (1,2)
      AND session_expected_minutes IS NOT NULL AND session_expected_minutes > 0
      AND futures_ohlcv_minutes IS NOT NULL
        AND futures_ohlcv_minutes BETWEEN 0 AND session_expected_minutes
      AND spot_2v_minutes IS NOT NULL
        AND spot_2v_minutes BETWEEN 0 AND session_expected_minutes
      AND cvd_fut_2v_minutes IS NOT NULL
        AND cvd_fut_2v_minutes BETWEEN 0 AND session_expected_minutes
      AND session_expected_5m_samples IS NOT NULL AND session_expected_5m_samples > 0
      AND session_expected_5m_samples * 5 = session_expected_minutes
      AND oi_5m_samples IS NOT NULL
        AND oi_5m_samples BETWEEN 0 AND session_expected_5m_samples
      AND funding_5m_samples IS NOT NULL
        AND funding_5m_samples BETWEEN 0 AND session_expected_5m_samples
    )
  ) NOT VALID$ddl$);

SELECT esquema_ddl($ddl$ALTER TABLE daily_session_agg
  ADD CONSTRAINT daily_session_agg_pr24_liquidation_coverage_check CHECK (
    session_coverage_version IS DISTINCT FROM 2 OR (
      (
        long_liq_usd IS NULL
        AND short_liq_usd IS NULL
        AND liquidation_coverage_version IS NULL
        AND liquidation_observed_at IS NULL
        AND liquidation_source_start_at IS NULL
        AND liquidation_source_cutoff_at IS NULL
      ) OR (
        long_liq_usd IS NOT NULL AND finite_float8(long_liq_usd) AND long_liq_usd >= 0
        AND short_liq_usd IS NOT NULL AND finite_float8(short_liq_usd) AND short_liq_usd >= 0
        AND liquidation_coverage_version IS NOT NULL AND liquidation_coverage_version IN (1,2)
        AND liquidation_observed_at IS NOT NULL
        AND liquidation_source_start_at IS NOT NULL
        AND liquidation_source_cutoff_at IS NOT NULL
        AND liquidation_source_start_at < liquidation_source_cutoff_at
        AND liquidation_source_cutoff_at <= liquidation_observed_at
      )
    )
  ) NOT VALID$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON COLUMN daily_session_agg.liquidation_coverage_version IS
  'NULL=unmeasured; 1=the published liquidation-history observation proves the whole session; 2=rebuilt later from our own 5 minute series (reparacion_diaria), not certified.'$ddl$);

CREATE TABLE IF NOT EXISTS daily_verdict_outcome (
    outcome_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id bigint NOT NULL REFERENCES daily_verdict_snapshot(snapshot_id),
    outcome_version smallint NOT NULL CHECK (outcome_version = 1),
    horizon_sessions smallint NOT NULL CHECK (horizon_sessions IN (7,14)),
    target_session_date date NOT NULL,
    target_price_close double precision NOT NULL CHECK (
      finite_float8(target_price_close) AND target_price_close > 0
    ),
    target_session_coverage_version smallint NOT NULL CHECK (
      target_session_coverage_version = 2
    ),
    source_projection_updated_at timestamptz NOT NULL,
    return_pct double precision NOT NULL CHECK (finite_float8(return_pct)),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(snapshot_id,outcome_version,horizon_sessions),
    CHECK (source_projection_updated_at <= recorded_at)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS daily_verdict_outcome_target_date_idx
  ON daily_verdict_outcome(target_session_date DESC)$ddl$);

CREATE OR REPLACE FUNCTION reject_daily_verdict_outcome_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'daily_verdict_outcome is append-only; % is not allowed', TG_OP
      USING ERRCODE = '55000';
    RETURN NULL;
END
$$;
SELECT esquema_ddl($ddl$CREATE TRIGGER daily_verdict_outcome_no_update_delete
BEFORE UPDATE OR DELETE ON daily_verdict_outcome
FOR EACH ROW EXECUTE FUNCTION reject_daily_verdict_outcome_mutation()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER daily_verdict_outcome_no_truncate
BEFORE TRUNCATE ON daily_verdict_outcome
FOR EACH STATEMENT EXECUTE FUNCTION reject_daily_verdict_outcome_mutation()$ddl$);

SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  DROP CONSTRAINT IF EXISTS signal_observation_pr23_regime_provenance_check$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  ADD CONSTRAINT signal_observation_pr24_regime_provenance_check CHECK (
    evidence_version NOT IN (3,4,5)
    OR regime_logic_version IS NOT DISTINCT FROM 2
    OR (
      regime_logic_version IS NULL AND regime_score IS NULL AND regime_label IS NULL
      AND metrics_snapshot_ts IS NULL AND price_cutoff_at IS NULL
      AND metrics_cutoff_at IS NULL
    )
  )$ddl$, 'signal_observation_pr25_regime_provenance_check');
SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  ADD CONSTRAINT signal_observation_pr24_reference_time_check CHECK (
    evidence_version <> 5 OR (
      (
        reference_price IS NULL AND reference_price_source IS NULL
        AND reference_price_at IS NULL
      ) OR (
        reference_price IS NOT NULL AND reference_price_source IS NOT NULL
        AND reference_price_at IS NOT NULL AND reference_price_at <= observed_at
      )
    )
  )$ddl$, 'signal_observation_pr25_reference_time_check');

SELECT esquema_ddl($ddl$ALTER TABLE daily_verdict_snapshot
  DROP CONSTRAINT IF EXISTS daily_verdict_snapshot_pr23_regime_provenance_check$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE daily_verdict_snapshot
  ADD CONSTRAINT daily_verdict_snapshot_pr24_regime_provenance_check CHECK (
    logic_version NOT IN ('daily-verdict-v2','daily-verdict-v3','daily-verdict-v4','daily-verdict-v5')
    OR regime_logic_version IS NOT DISTINCT FROM 2
    -- K64: daily-verdict-v4 admite ADEMAS el regimen 3. El brazo del 2 queda INTACTO y
    -- no es simetrico con signal_observation a proposito: alli la evidencia 7 es nueva y
    -- no tiene legado, aqui v4 ya tiene 45 filas escritas con regimen 2 y reinterpretarlas
    -- no se pide ni se hace. La etiqueta v4 abarcara las dos reglas, y eso NO es el fallo
    -- de K62 porque el discriminador sigue estando en la fila: regime_logic_version dice
    -- cual de las dos la produjo. Lo que K62 castiga es una etiqueta que abarca dos reglas
    -- SIN nada que las separe.
    -- L26-V: daily-verdict-v5 entra en la lista Y en la pareja. Con la lista sola, v5 con regimen 3 -el que se
    -- escribe hoy- se rechaza y el ciclo diario se para.
    OR (
      logic_version IN ('daily-verdict-v4','daily-verdict-v5') AND regime_logic_version IS NOT DISTINCT FROM 3
    )
    OR (
      regime_logic_version IS NULL AND regime_score IS NULL AND regime_label IS NULL
      AND metrics_snapshot_ts IS NULL
    )
  )$ddl$);

SELECT esquema_ddl($ddl$COMMENT ON CONSTRAINT signal_observation_pr24_regime_provenance_check
  ON signal_observation IS
  'Signal evidence v3/v4/v5 requires regime logic v2 or a completely NULL regime block'$ddl$, 'signal_observation_pr25_regime_provenance_check');
SELECT esquema_ddl($ddl$COMMENT ON CONSTRAINT signal_observation_pr24_reference_time_check
  ON signal_observation IS
  'Signal evidence v5 reference prices require an exact source timestamp no later than observed_at'$ddl$, 'signal_observation_pr25_reference_time_check');
SELECT esquema_ddl($ddl$COMMENT ON CONSTRAINT daily_verdict_snapshot_pr24_regime_provenance_check
  ON daily_verdict_snapshot IS
  'Daily verdict v2/v3 requires regime logic v2, v4/v5 requires v2 or v3, or a completely NULL regime block'$ddl$);

COMMIT;

-- PR25: append-only research knowledge-time visibility certification.
-- No historical rows are rewritten or backfilled. No v1-v5 certification.
BEGIN;

-- PR25_SIGNAL_RESEARCH_BUNDLE_VISIBILITY_BEGIN
-- Proves a v6 signal_observation research bundle (observation + replay frame
-- + every scheduled outcome horizon + both execution venues) was already
-- committed and externally visible no later than verified_visible_at. The
-- certificate itself may commit after verified_visible_at: that timestamp
-- attests only to the SOURCE STATE the certifying transaction already
-- successfully read, never to this row's own commit time.
CREATE TABLE IF NOT EXISTS signal_research_bundle_visibility (
    bundle_visibility_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    observation_id bigint NOT NULL
        REFERENCES signal_observation(observation_id) ON DELETE RESTRICT,
    visibility_version smallint NOT NULL CHECK (visibility_version >= 1),
    evidence_version smallint NOT NULL CHECK (evidence_version >= 1),
    context_version smallint NOT NULL CHECK (context_version >= 1),
    outcome_version smallint NOT NULL CHECK (outcome_version >= 1),
    execution_snapshot_version smallint NOT NULL
        CHECK (execution_snapshot_version >= 1),
    verified_visible_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(observation_id,visibility_version),
    CONSTRAINT signal_research_bundle_visibility_pr25_frozen_tuple_check CHECK (
        -- K75 · PUERTA CONCEDIDA 2026-08-31. Se ANADE el brazo de la v2 y el de la v1
        -- queda INTACTO: reinterpretar los 70422 certificados ya escritos no se pide y
        -- no se hace. NO es una relajacion, es lo contrario -- medido: con la forma
        -- anterior "visibility_version <> 1 OR ...", una fila v2 hacia TRUE el primer
        -- disyuntivo y el CHECK pasaba TRIVIALMENTE, asi que la v2 nacia SIN GUARDIA.
        -- L56-R: la v3 es la misma evidencia 7 con el resultado de la version 2; la v2 sigue siendo la del 1.
        visibility_version NOT IN (1, 2, 3)
        OR (
            visibility_version = 1
            AND evidence_version = 6
            AND context_version = 1
            AND outcome_version = 1
            AND execution_snapshot_version = 1
        )
        OR (
            visibility_version = 2
            AND evidence_version = 7
            AND context_version = 1
            AND outcome_version = 1
            AND execution_snapshot_version = 1
        )
        OR (
            visibility_version = 3
            AND evidence_version = 7
            AND context_version = 1
            AND outcome_version = 2
            AND execution_snapshot_version = 1
        )
    )
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_research_bundle_visibility_observation_idx
    ON signal_research_bundle_visibility(observation_id)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_research_bundle_visibility_verified_idx
    ON signal_research_bundle_visibility(verified_visible_at)$ddl$);

CREATE OR REPLACE FUNCTION reject_signal_research_bundle_visibility_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
-- T11b guarda >>>
    IF TG_OP = 'DELETE' AND current_setting('app.signal_retencion', true) = 'on' THEN
        IF signal_borrado_autorizado(OLD.created_at) THEN
            RETURN OLD;
        END IF;
    END IF;
-- <<< T11b guarda
    RAISE EXCEPTION
      'signal_research_bundle_visibility is append-only; % is not allowed', TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;
SELECT esquema_ddl($ddl$CREATE TRIGGER signal_research_bundle_visibility_no_update_delete
BEFORE UPDATE OR DELETE ON signal_research_bundle_visibility
FOR EACH ROW EXECUTE FUNCTION reject_signal_research_bundle_visibility_mutation()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER signal_research_bundle_visibility_no_truncate
BEFORE TRUNCATE ON signal_research_bundle_visibility
FOR EACH STATEMENT EXECUTE FUNCTION reject_signal_research_bundle_visibility_mutation()$ddl$);

-- No INSERT ... SELECT backfill here: a certificate is only ever produced by
-- app/signal_visibility.py reading already-committed source state.
-- PR25_SIGNAL_RESEARCH_BUNDLE_VISIBILITY_END

-- PR25_SIGNAL_OUTCOME_FINAL_VISIBILITY_BEGIN
-- Proves a signal_outcome final state (evaluated/not_evaluable) was already
-- committed and externally visible no later than verified_visible_at. Only
-- outcomes owned by an evidence_version=6 observation may be certified.
CREATE TABLE IF NOT EXISTS signal_outcome_final_visibility (
    final_visibility_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    outcome_id bigint NOT NULL
        REFERENCES signal_outcome(outcome_id) ON DELETE RESTRICT,
    visibility_version smallint NOT NULL CHECK (visibility_version >= 1),
    outcome_version smallint NOT NULL CHECK (outcome_version >= 1),
    source_status text NOT NULL
        CHECK (source_status IN ('evaluated','not_evaluable')),
    source_finalized_at timestamptz NOT NULL,
    verified_visible_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(outcome_id,visibility_version),
    CHECK (source_finalized_at <= verified_visible_at),
    CONSTRAINT signal_outcome_final_visibility_pr25_frozen_tuple_check CHECK (
        -- K75 · PUERTA CONCEDIDA 2026-08-31. Mismo caso y misma cura que el de bundles:
        -- el brazo de la v1 queda intacto y el de la v2 se anade para que la version
        -- nueva NAZCA CON GUARDIA en vez de pasar por el hueco del "<> 1".
        visibility_version NOT IN (1, 2, 3)
        OR (visibility_version = 1 AND outcome_version = 1)
        OR (visibility_version = 2 AND outcome_version = 1)
        OR (visibility_version = 3 AND outcome_version = 2)
    )
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_outcome_final_visibility_outcome_idx
    ON signal_outcome_final_visibility(outcome_id)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_outcome_final_visibility_verified_idx
    ON signal_outcome_final_visibility(verified_visible_at)$ddl$);
-- COLA R1 (P26): la busqueda de candidatos del certificador recorria TODO el heap de
-- signal_outcome por la pk para filtrar status (sin candidatos no para nunca) y caia por
-- statement_timeout. Con este indice el anti-join contra los certificados es solo-indice.
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS signal_outcome_final_certify_idx
    ON signal_outcome(outcome_id) INCLUDE (observation_id,outcome_version)
    WHERE status IN ('evaluated','not_evaluable')$ddl$);

CREATE OR REPLACE FUNCTION reject_signal_outcome_final_visibility_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
-- T11b guarda >>>
    IF TG_OP = 'DELETE' AND current_setting('app.signal_retencion', true) = 'on' THEN
        IF signal_borrado_autorizado(OLD.created_at) THEN
            RETURN OLD;
        END IF;
    END IF;
-- <<< T11b guarda
    RAISE EXCEPTION
      'signal_outcome_final_visibility is append-only; % is not allowed', TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;
SELECT esquema_ddl($ddl$CREATE TRIGGER signal_outcome_final_visibility_no_update_delete
BEFORE UPDATE OR DELETE ON signal_outcome_final_visibility
FOR EACH ROW EXECUTE FUNCTION reject_signal_outcome_final_visibility_mutation()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER signal_outcome_final_visibility_no_truncate
BEFORE TRUNCATE ON signal_outcome_final_visibility
FOR EACH STATEMENT EXECUTE FUNCTION reject_signal_outcome_final_visibility_mutation()$ddl$);

-- No INSERT ... SELECT backfill here either.
-- PR25_SIGNAL_OUTCOME_FINAL_VISIBILITY_END

-- Prospective evidence v6 inherits the PR23/PR24 regime-provenance and
-- PR24 reference-time contracts unchanged; only the evidence_version sets
-- widen to admit 6. No existing row (evidence 1-5) is reinterpreted.
SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  DROP CONSTRAINT IF EXISTS signal_observation_pr23_regime_provenance_check$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  DROP CONSTRAINT IF EXISTS signal_observation_pr24_regime_provenance_check$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  ADD CONSTRAINT signal_observation_pr25_regime_provenance_check CHECK (
    -- K64 · PUERTA CONCEDIDA 2026-08-30. Se ANADE el 7 a la lista y se le exige el
    -- regimen 3. NO es una relajacion: medido contra el espejo, hoy la evidencia 7 pasa
    -- este CHECK TRIVIALMENTE porque 7 no esta en la lista, asi que la pareja incoherente
    -- (7,2) entra sin que nada la pare. Esto lo ENDURECE. El brazo del 2 queda intacto:
    -- reinterpretar las 129252 filas de evidencia 6 ya publicadas no se pide y no se hace.
    evidence_version NOT IN (3,4,5,6,7)
    OR (evidence_version <= 6 AND regime_logic_version IS NOT DISTINCT FROM 2)
    OR (evidence_version  = 7 AND regime_logic_version IS NOT DISTINCT FROM 3)
    OR (
      regime_logic_version IS NULL AND regime_score IS NULL AND regime_label IS NULL
      AND metrics_snapshot_ts IS NULL AND price_cutoff_at IS NULL
      AND metrics_cutoff_at IS NULL
    )
  )$ddl$);

SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  DROP CONSTRAINT IF EXISTS signal_observation_pr24_reference_time_check$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE signal_observation
  ADD CONSTRAINT signal_observation_pr25_reference_time_check CHECK (
    -- K64 · PUERTA CONCEDIDA 2026-08-30. El 7 entra en la lista porque si no, este
    -- contrato no se RELAJA: CADUCA. Con evidencia 7 fuera de la lista, el CHECK pasa
    -- trivialmente para el 100 % de lo que se escriba a partir de ahora, y la coherencia
    -- del precio de referencia -- los tres campos juntos o los tres nulos, y la marca no
    -- posterior a la observacion -- dejaria de vigilarse en la CAPA DE ESCRITURA.
    -- K21, K22 y K24 la replican, y K24 incluso mejor que este CHECK -- re-deriva los
    -- tres campos desde el contexto congelado --, pero K24 mira 170 filas de UN simbolo
    -- en 5 h sobre 153544, o sea el 0.11 %. La constraint guarda el 100 % en la
    -- escritura. No son la misma capa y no se sustituyen.
    evidence_version NOT IN (5,6,7) OR (
      (
        reference_price IS NULL AND reference_price_source IS NULL
        AND reference_price_at IS NULL
      ) OR (
        reference_price IS NOT NULL AND reference_price_source IS NOT NULL
        AND reference_price_at IS NOT NULL AND reference_price_at <= observed_at
      )
    )
  )$ddl$);

-- K75 · PUERTA CONCEDIDA 2026-08-31 · los dos frozen_tuple, RECONCILIADOS.
-- Las definiciones de arriba viven dentro de CREATE TABLE IF NOT EXISTS, o sea que en una
-- base que YA tiene las tablas no se aplican solas. Sin este bloque, CI -base nueva-
-- tendria el brazo de la v2 y produccion NO, que es la peor de las divergencias posibles:
-- la prueba pasaria justo donde el guardia no existe.
SELECT esquema_ddl($ddl$ALTER TABLE signal_research_bundle_visibility
  ADD CONSTRAINT signal_research_bundle_visibility_pr25_frozen_tuple_check CHECK (
    visibility_version NOT IN (1, 2, 3)
    OR (
      visibility_version = 1
      AND evidence_version = 6
      AND context_version = 1
      AND outcome_version = 1
      AND execution_snapshot_version = 1
    )
    OR (
      visibility_version = 2
      AND evidence_version = 7
      AND context_version = 1
      AND outcome_version = 1
      AND execution_snapshot_version = 1
    )
    OR (
      visibility_version = 3
      AND evidence_version = 7
      AND context_version = 1
      AND outcome_version = 2
      AND execution_snapshot_version = 1
    )
  )$ddl$);

SELECT esquema_ddl($ddl$ALTER TABLE signal_outcome_final_visibility
  ADD CONSTRAINT signal_outcome_final_visibility_pr25_frozen_tuple_check CHECK (
    visibility_version NOT IN (1, 2, 3)
    OR (visibility_version = 1 AND outcome_version = 1)
    OR (visibility_version = 2 AND outcome_version = 1)
    OR (visibility_version = 3 AND outcome_version = 2)
  )$ddl$);

SELECT esquema_ddl($ddl$COMMENT ON CONSTRAINT signal_research_bundle_visibility_pr25_frozen_tuple_check
  ON signal_research_bundle_visibility IS
  'Visibility v1 freezes evidence 6 + context/outcome/snapshot 1; v2 freezes evidence 7 with the same other three; v3 freezes evidence 7 with outcome 2. Any other visibility_version is unconstrained here BY DESIGN and must declare its own arm before being written'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON CONSTRAINT signal_outcome_final_visibility_pr25_frozen_tuple_check
  ON signal_outcome_final_visibility IS
  'Visibility v1 and v2 both certify only outcome_version 1; v3 certifies only outcome_version 2; a new visibility_version must declare its own arm before being written'$ddl$);

SELECT esquema_ddl($ddl$COMMENT ON CONSTRAINT signal_observation_pr25_regime_provenance_check
  ON signal_observation IS
  'Signal evidence v3/v4/v5/v6 requires regime logic v2 or a completely NULL regime block'$ddl$);
SELECT esquema_ddl($ddl$COMMENT ON CONSTRAINT signal_observation_pr25_reference_time_check
  ON signal_observation IS
  'Signal evidence v5/v6 reference prices require an exact source timestamp no later than observed_at'$ddl$);

COMMIT;

-- =========================================================================================
-- CAMPANA 135 · LAS ENTRADAS (E1) · EL REGISTRO DE HIPOTESIS DE ENTRADA. Bloque ADITIVO:
-- solo CREATE TABLE/INDEX IF NOT EXISTS, CREATE OR REPLACE FUNCTION y DROP TRIGGER IF EXISTS
-- + CREATE TRIGGER sobre tablas NUEVAS. No toca ninguna tabla existente (Puerta 1).
--
-- entrada_reglamento  la huella de cada (etiqueta, bloque) del reglamento (config/entradas/
--                     reglamento.json) y del codigo que decide, registrada ANTES de emitir nada.
--                     UNIQUE(etiqueta, bloque): una etiqueta no abarca dos reglas (K62).
-- entrada_registro    cada cambio de estado de cada plan de entrada (VIGILANDO, DISPARADO,
--                     SOMBRA, CERRADO_SIN_DISPARO) con su foto. registered_at y retraso_s los
--                     pone la BASE al insertar; un DISPARADO por encima de su tope, o un segundo
--                     episodio vivo en la misma clave, los rechaza la base y no el cliente.
-- entrada_latido      cada pasada del generador con su estado y su fallo: lo que falta se sirve.
--
-- Las tres son append-only: UPDATE, DELETE y TRUNCATE los rechaza un disparador (ERRCODE
-- 55000, el patron de signal_walk_forward_manifest). NINGUNA poda de retencion las toca: no
-- estan en apply_retention (app/daily_agg.py), ni en cleanup_expired_rows
-- (app/scalp_collector.py), ni en la lista de apply_temporal_retention. Sus nombres no llevan
-- digitos (K01a los extrae con [a-z_]+). foto y contenido son json, no jsonb: guardan el texto
-- canonico EXACTO, asi que sha256(foto::text) = huella_foto se puede recomprobar siempre.
-- =========================================================================================
BEGIN;

CREATE TABLE IF NOT EXISTS entrada_reglamento (
    reglamento_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    etiqueta text NOT NULL CHECK (etiqueta ~ '^[A-Za-z0-9._-]{1,64}$'),
    bloque text NOT NULL CHECK (bloque ~ '^[A-Za-z0-9_]{1,40}$'),
    huella text NOT NULL CHECK (huella ~ '^[0-9a-f]{64}$'),
    contenido json NOT NULL CHECK (json_typeof(contenido) = 'object'),
    registered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (etiqueta, bloque)
);

CREATE TABLE IF NOT EXISTS entrada_registro (
    registro_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    registered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    version text NOT NULL CHECK (version ~ '^[A-Za-z0-9._-]{1,64}$'),
    familia text NOT NULL CHECK (length(familia) BETWEEN 1 AND 20),
    perfil text NOT NULL CHECK (length(perfil) BETWEEN 1 AND 20),
    lado text NOT NULL CHECK (lado IN ('largo', 'corto')),
    symbol text NOT NULL REFERENCES symbols(symbol),
    clave text NOT NULL CHECK (length(clave) BETWEEN 1 AND 200),
    episodio text NOT NULL CHECK (episodio ~ '^[0-9a-f]{64}$'),
    estado text NOT NULL CHECK (estado IN ('VIGILANDO', 'DISPARADO', 'SOMBRA', 'CERRADO_SIN_DISPARO')),
    motivo text,
    vela_cierre timestamptz NOT NULL,
    inicio_episodio timestamptz NOT NULL,
    caduca_en timestamptz,
    tope_retraso_s numeric NOT NULL CHECK (tope_retraso_s > 0),
    retraso_s numeric NOT NULL DEFAULT 0,
    huella_familia text NOT NULL CHECK (huella_familia ~ '^[0-9a-f]{64}$'),
    huella_comun text NOT NULL CHECK (huella_comun ~ '^[0-9a-f]{64}$'),
    huella_calendario text NOT NULL CHECK (huella_calendario ~ '^[0-9a-f]{64}$'),
    huella_calendario_datos text CHECK (huella_calendario_datos ~ '^[0-9a-f]{64}$'),
    huella_lectura text NOT NULL CHECK (huella_lectura ~ '^[0-9a-f]{64}$'),
    huella_papel text NOT NULL CHECK (huella_papel ~ '^[0-9a-f]{64}$'),
    codigo_version text NOT NULL CHECK (codigo_version ~ '^[A-Za-z0-9._-]{1,64}$'),
    huella_codigo text NOT NULL CHECK (huella_codigo ~ '^[0-9a-f]{64}$'),
    huella_foto text NOT NULL CHECK (huella_foto ~ '^[0-9a-f]{64}$'),
    foto json NOT NULL CHECK (json_typeof(foto) = 'object'),
    CHECK (vela_cierre >= inicio_episodio),
    CHECK (estado <> 'DISPARADO' OR caduca_en IS NOT NULL)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS entrada_registro_grupo_idx
    ON entrada_registro (symbol, perfil, version, vela_cierre)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS entrada_registro_clave_idx
    ON entrada_registro (version, symbol, familia, perfil, lado, clave, vela_cierre)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS entrada_registro_registered_idx
    ON entrada_registro (registered_at)$ddl$);

CREATE TABLE IF NOT EXISTS entrada_latido (
    latido_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    registered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    vela_cierre timestamptz,
    estado text NOT NULL CHECK (length(estado) BETWEEN 1 AND 40),
    duracion_s numeric,
    codigo_version text NOT NULL,
    detalle json NOT NULL CHECK (json_typeof(detalle) = 'object'),
    error text
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS entrada_latido_registered_idx ON entrada_latido (registered_at)$ddl$);

CREATE OR REPLACE FUNCTION entrada_pone_registered_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.registered_at := clock_timestamp();
    RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION entrada_registro_al_insertar()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    previo record;
BEGIN
    -- El reloj de la BASE, no el del cliente: lo que el cliente mande en registered_at se pisa.
    NEW.registered_at := clock_timestamp();
    -- L51 cierre >>>
    -- Z2-22: ningun estado se registra antes de que cierre su vela; el instante igual vale. Se compara SIN
    -- redondear: retraso_s va a milisegundos y un adelanto de 0,4 ms se guardaria como 0. No es EN001: el
    -- cliente lo convertiria en una SOMBRA «tardio», y un adelanto no es un retraso.
    IF NEW.vela_cierre > NEW.registered_at THEN
        RAISE EXCEPTION 'entrada_registro: % antes del cierre de su vela: cierra %, registrado %',
            NEW.estado, NEW.vela_cierre, NEW.registered_at
            USING ERRCODE = '23514';
    END IF;
    -- <<< L51 cierre
    NEW.retraso_s := round(extract(epoch FROM (NEW.registered_at - NEW.vela_cierre))::numeric, 3);
    PERFORM pg_advisory_xact_lock(hashtext(
        'entrada_registro|' || NEW.version || '|' || NEW.symbol || '|' || NEW.familia || '|'
        || NEW.perfil || '|' || NEW.lado || '|' || NEW.clave));
    IF NEW.estado = 'DISPARADO' AND NEW.retraso_s > NEW.tope_retraso_s THEN
        RAISE EXCEPTION 'entrada_registro: DISPARADO tardio: % s desde el cierre de su vela, tope % s',
            NEW.retraso_s, NEW.tope_retraso_s
            USING ERRCODE = 'EN001';
    END IF;
    IF NEW.estado IN ('VIGILANDO', 'DISPARADO') THEN
        SELECT registro_id, estado, caduca_en INTO previo
          FROM entrada_registro
         WHERE version = NEW.version AND symbol = NEW.symbol AND familia = NEW.familia
           AND perfil = NEW.perfil AND lado = NEW.lado AND clave = NEW.clave
           AND episodio <> NEW.episodio
         ORDER BY vela_cierre DESC, registro_id DESC
         LIMIT 1;
        IF FOUND AND (previo.estado = 'VIGILANDO'
                      OR (previo.estado = 'DISPARADO' AND previo.caduca_en > NEW.vela_cierre)) THEN
            RAISE EXCEPTION 'entrada_registro: ya hay un episodio vivo en esta clave (registro %, %)',
                previo.registro_id, previo.estado
                USING ERRCODE = 'EN002';
        END IF;
    END IF;
    RETURN NEW;
END
$$;

CREATE OR REPLACE FUNCTION rechaza_mutacion_entradas()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; % is not allowed', TG_TABLE_NAME, TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_reglamento_al_insertar
BEFORE INSERT ON entrada_reglamento
FOR EACH ROW EXECUTE FUNCTION entrada_pone_registered_at()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_reglamento_no_update_delete
BEFORE UPDATE OR DELETE ON entrada_reglamento
FOR EACH ROW EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_reglamento_no_truncate
BEFORE TRUNCATE ON entrada_reglamento
FOR EACH STATEMENT EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);

SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_registro_al_insertar
BEFORE INSERT ON entrada_registro
FOR EACH ROW EXECUTE FUNCTION entrada_registro_al_insertar()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_registro_no_update_delete
BEFORE UPDATE OR DELETE ON entrada_registro
FOR EACH ROW EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_registro_no_truncate
BEFORE TRUNCATE ON entrada_registro
FOR EACH STATEMENT EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);

SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_latido_al_insertar
BEFORE INSERT ON entrada_latido
FOR EACH ROW EXECUTE FUNCTION entrada_pone_registered_at()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_latido_no_update_delete
BEFORE UPDATE OR DELETE ON entrada_latido
FOR EACH ROW EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_latido_no_truncate
BEFORE TRUNCATE ON entrada_latido
FOR EACH STATEMENT EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);

COMMIT;

-- =========================================================================================
-- CAMPANA 139 · EL RESOLUTOR (E3) · EL RESULTADO DE CADA PLAN DEL REGISTRO. Bloque ADITIVO:
-- una tabla NUEVA, su indice, una funcion NUEVA y los disparadores de la tabla nueva (con la
-- funcion rechaza_mutacion_entradas() de la campana 135, que no se toca). Nada que exista se
-- altera ni se borra (Puerta 1).
--
-- entrada_resultado  el resultado FINAL de cada DISPARADO, y el HIPOTETICO de las SOMBRAS que
--                    la hipotesis de v2 empareja (barrido emparejado), tal como los dio
--                    app/entradas/resolutor.py: con su version, la huella de sus convenciones y
--                    las convenciones enteras. Se lee y se audita cuando las velas de 1 min que lo
--                    decidieron ya se han podado. UNIQUE(registro_id, resolutor): una version da
--                    UN resultado por plan; cambiar una convencion es una version nueva, nunca
--                    reescribir uno ya dado. Una fila cuyo asentado_en es posterior a su insercion
--                    la rechaza la BASE (EN003): ninguna fila final antes del asentamiento. Y una que
--                    no es de un plan del registro, o que llama hipotetico a un DISPARADO o real a
--                    una SOMBRA, tambien (EN004).
--
-- SIN CLAVE AJENA a entrada_registro, a proposito: una FK hacia ella cambia como falla un TRUNCATE de
-- la tabla del registro (0A000 «referenced in a foreign key» antes que el 55000 de su disparador), y
-- eso es tocar una garantia de una tabla que ya existe. Lo que la FK diria lo comprueba el disparador
-- de insercion de la tabla nueva.
--
-- Solo-anadir como las del registro: UPDATE, DELETE y TRUNCATE los rechaza un disparador. Ninguna
-- poda la toca (no esta en apply_retention, cleanup_expired_rows ni apply_temporal_retention) y su
-- nombre no lleva digitos (K01a). resultado y convenciones son json, no jsonb: guardan el texto
-- canonico EXACTO, asi que sha256(resultado::text) = huella_resultado y
-- sha256(convenciones::text) = huella_convenciones se pueden recomprobar siempre.
-- =========================================================================================
BEGIN;

CREATE TABLE IF NOT EXISTS entrada_resultado (
    resultado_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    registro_id bigint NOT NULL,
    resolutor text NOT NULL CHECK (resolutor ~ '^[A-Za-z0-9._-]{1,64}$'),
    huella_convenciones text NOT NULL CHECK (huella_convenciones ~ '^[0-9a-f]{64}$'),
    hipotetico boolean NOT NULL,
    salida text NOT NULL CHECK (salida IN ('objetivo', 'stop', 'stop_y_objetivo_misma_vela', 'invalidado',
                                           'caducado', 'sin_entrada', 'no_evaluable', 'limite_no_llenada')),
    instante timestamptz,
    asentado_en timestamptz NOT NULL,
    registered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    huella_resultado text NOT NULL CHECK (huella_resultado ~ '^[0-9a-f]{64}$'),
    resultado json NOT NULL CHECK (json_typeof(resultado) = 'object'),
    convenciones json NOT NULL CHECK (json_typeof(convenciones) = 'object'),
    UNIQUE (registro_id, resolutor)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS entrada_resultado_registered_idx ON entrada_resultado (registered_at)$ddl$);

CREATE OR REPLACE FUNCTION entrada_resultado_al_insertar()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    estado_plan text;
BEGIN
    -- El reloj de la BASE: lo que el cliente mande en registered_at se pisa.
    NEW.registered_at := clock_timestamp();
    SELECT estado INTO estado_plan FROM entrada_registro WHERE registro_id = NEW.registro_id;
    IF estado_plan IS NULL OR estado_plan NOT IN ('DISPARADO', 'SOMBRA')
       OR NEW.hipotetico <> (estado_plan = 'SOMBRA') THEN
        RAISE EXCEPTION 'entrada_resultado: el registro % (%) no admite un resultado % ',
            NEW.registro_id, coalesce(estado_plan, 'no existe'),
            CASE WHEN NEW.hipotetico THEN 'hipotetico' ELSE 'real' END
            USING ERRCODE = 'EN004';
    END IF;
    IF NEW.asentado_en > NEW.registered_at THEN
        RAISE EXCEPTION 'entrada_resultado: el resultado del registro % no esta asentado hasta %',
            NEW.registro_id, NEW.asentado_en
            USING ERRCODE = 'EN003';
    END IF;
    RETURN NEW;
END
$$;

SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_resultado_al_insertar
BEFORE INSERT ON entrada_resultado
FOR EACH ROW EXECUTE FUNCTION entrada_resultado_al_insertar()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_resultado_no_update_delete
BEFORE UPDATE OR DELETE ON entrada_resultado
FOR EACH ROW EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);
SELECT esquema_ddl($ddl$CREATE TRIGGER entrada_resultado_no_truncate
BEFORE TRUNCATE ON entrada_resultado
FOR EACH STATEMENT EXECUTE FUNCTION rechaza_mutacion_entradas()$ddl$);

COMMIT;


-- =========================================================================================
-- CAMPANA 140 · OF-1 · EL DATO DEL ORDER-FLOW. Bloque ADITIVO (IF NOT EXISTS) para app/orderflow.py.
-- Ningun nombre lleva digitos (K01a).
--   orderflow_paso       el paso de precio base por activo, SERVIDO (/api/orderflow/referencia).
--   orderflow_celda      por minuto (hora de la OPERACION), venue, activo y nivel: volumen del agresor
--                        comprador y vendedor en base y en USD, y conteos. nivel = floor(precio/paso)*paso,
--                        el borde INFERIOR del nivel, calculado en Decimal. Retencion 30 dias.
--   orderflow_cinta      cada operacion. Retencion 48 h. Sin unicidad A PROPOSITO: el colector deduplica por
--                        id dentro de los minutos abiertos, y un indice unico sobre ~10 millones de filas al
--                        dia costaria mas disco que la propia tabla.
--   orderflow_grande     las operaciones de al menos el umbral de config/orderflow.json. Retencion 365 dias.
--   orderflow_cobertura  por minuto, venue y activo: segundos que la conexion ESTUVO entregando (60 = el
--                        minuto entero), operaciones, tardias, fuera de plazo, reconexiones. Los minutos
--                        incompletos no se podan: son la prueba que K04 re-deriva de sus huecos.
-- RETENCION: celda y cinta entran en el mecanismo de particiones diarias que ya existe
-- (ensure_temporal_partitions / apply_temporal_retention); grande y cobertura son planas y las poda el
-- propio servicio con DELETE cada hora. NO estan en apply_retention ni en cleanup_expired_rows.
-- LA UNICA PIEZA QUE NO ES UN CREATE IF NOT EXISTS: ensure_temporal_partitions y
-- drop_expired_temporal_partitions se redefinen AQUI, al final, con las cinco tablas de siempre MAS estas dos
-- (identicas a su primera copia, que tambien las lista). Hace falta porque la migracion incrustada las vuelve
-- a definir con cinco y, sin esto, celda y cinta no tendrian particion manana ni retencion. Para las cinco
-- de siempre el cuerpo es el mismo byte a byte.
-- =========================================================================================
BEGIN;

CREATE TABLE IF NOT EXISTS orderflow_paso (
    symbol text PRIMARY KEY CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    paso numeric NOT NULL CHECK (paso > 0)
);
INSERT INTO orderflow_paso(symbol, paso) VALUES ('BTC', 1), ('ETH', 0.1), ('SOL', 0.01)
ON CONFLICT (symbol) DO NOTHING;

CREATE TABLE IF NOT EXISTS orderflow_celda (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    nivel numeric NOT NULL CHECK (nivel >= 0),
    compra_base numeric NOT NULL CHECK (compra_base >= 0),
    venta_base numeric NOT NULL CHECK (venta_base >= 0),
    compra_usd numeric NOT NULL CHECK (compra_usd >= 0),
    venta_usd numeric NOT NULL CHECK (venta_usd >= 0),
    compras integer NOT NULL CHECK (compras >= 0),
    ventas integer NOT NULL CHECK (ventas >= 0),
    CHECK (compras + ventas > 0),
    PRIMARY KEY (symbol, ts, venue, nivel)
) PARTITION BY RANGE (ts);

CREATE TABLE IF NOT EXISTS orderflow_cinta (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    precio numeric NOT NULL CHECK (precio > 0),
    base numeric NOT NULL CHECK (base > 0),
    usd numeric NOT NULL CHECK (usd > 0),
    compra boolean NOT NULL,
    id text NOT NULL
) PARTITION BY RANGE (ts);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_cinta_symbol_ts_idx ON orderflow_cinta (symbol, ts DESC)$ddl$);
-- IND R2 (V-06): la impresion de cada liquidacion sin ap (SUELTAS_SQL de app/orderflow_lectura.py) se busca en el
-- venue y el lado de la orden forzada a <= 1 s. Por (symbol, ts) el sondeo leia TODAS las impresiones del activo en
-- esos 2 s (los 9 venues, ~92 % descartadas por el filtro). Parcial: solo los dos venues que se sondean; la consulta
-- repite la misma lista literal para que el planificador pueda usarlo. Aditivo; ya creado, re-aplicar no lo toca.
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_cinta_liq_lado_ts_idx ON orderflow_cinta (symbol, venue, compra, ts)
    WHERE venue IN ('binance_usdm', 'bybit_linear')$ddl$);

CREATE TABLE IF NOT EXISTS orderflow_grande (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    precio numeric NOT NULL CHECK (precio > 0),
    base numeric NOT NULL CHECK (base > 0),
    usd numeric NOT NULL CHECK (usd > 0),
    compra boolean NOT NULL,
    id text NOT NULL,
    umbral_usd numeric NOT NULL CHECK (umbral_usd > 0),
    CHECK (usd >= umbral_usd),
    PRIMARY KEY (venue, symbol, id)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_grande_symbol_ts_idx ON orderflow_grande (symbol, ts DESC)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_grande_ts_idx ON orderflow_grande (ts)$ddl$);

CREATE TABLE IF NOT EXISTS orderflow_cobertura (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    segundos smallint NOT NULL CHECK (segundos BETWEEN 0 AND 60),
    operaciones integer NOT NULL CHECK (operaciones >= 0),
    tardias integer NOT NULL DEFAULT 0 CHECK (tardias >= 0),
    fuera integer NOT NULL DEFAULT 0 CHECK (fuera >= 0),
    reconexiones smallint NOT NULL DEFAULT 0 CHECK (reconexiones >= 0),
    definitivo boolean NOT NULL DEFAULT false,
    escrito timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, ts, venue)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_cobertura_ts_idx ON orderflow_cobertura (ts)$ddl$);

-- OF-1b (campana 149) · las celdas SUMADAS POR HORA, para que el footprint de 1h, 4h y 1d no sume minutos en cada
-- carga. ts = inicio de la hora UTC; el nivel es el MISMO que el guardado en orderflow_celda (no se reagrega). La
-- escribe app/orderflow.py (suma_horas) y vale SOLO para las horas con fila en orderflow_hora_hecha: la marca va en
-- la misma transaccion que la suma y la borra quien reescribe un minuto de esa hora. Sin marca, se lee de minutos.
CREATE TABLE IF NOT EXISTS orderflow_celda_hora (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '1 hour', ts, timestamptz '2000-01-01 00:00:00+00')),
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    nivel numeric NOT NULL CHECK (nivel >= 0),
    compra_base numeric NOT NULL CHECK (compra_base >= 0),
    venta_base numeric NOT NULL CHECK (venta_base >= 0),
    compra_usd numeric NOT NULL CHECK (compra_usd >= 0),
    venta_usd numeric NOT NULL CHECK (venta_usd >= 0),
    compras bigint NOT NULL CHECK (compras >= 0),
    ventas bigint NOT NULL CHECK (ventas >= 0),
    CHECK (compras + ventas > 0),
    PRIMARY KEY (symbol, ts, venue, nivel)
) PARTITION BY RANGE (ts);

CREATE TABLE IF NOT EXISTS orderflow_hora_hecha (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '1 hour', ts, timestamptz '2000-01-01 00:00:00+00')),
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    hecha timestamptz NOT NULL DEFAULT now(),
    -- min y max del nivel de esa hora y venue (NULL si no tuvo celdas): el paso auto de 1h/4h/1d sale de aqui
    lo numeric,
    hi numeric,
    CHECK ((lo IS NULL) = (hi IS NULL) AND lo <= hi),
    PRIMARY KEY (symbol, ts, venue)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_hora_hecha_ts_idx ON orderflow_hora_hecha (ts)$ddl$);

-- N1 >>>
-- N1 (fase 2) · el flujo POR MINUTO con historia larga: orderflow_celda sumada en los niveles por (minuto, venue,
-- activo) y las grandes de ese minuto por lado. orderflow_celda vive 30 d; esta, ORDERFLOW_MINUTE_RETENTION_DAYS (400).
-- La escribe app/orderflow.py (suma_minutos) por (activo, hora) y vale para las horas con fila en
-- orderflow_minuto_hecha: la marca va en la misma transaccion y la borra quien reescribe un minuto de esa hora
-- (DESMARCA_SQL). umbral_grande_usd es el de las grandes de ese minuto (max si hubiera dos); NULL si no hubo.
CREATE TABLE IF NOT EXISTS orderflow_minuto (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '1 minute', ts, timestamptz '2000-01-01 00:00:00+00')),
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    compra_usd numeric NOT NULL CHECK (compra_usd >= 0),
    venta_usd numeric NOT NULL CHECK (venta_usd >= 0),
    compra_base numeric NOT NULL CHECK (compra_base >= 0),
    venta_base numeric NOT NULL CHECK (venta_base >= 0),
    compras bigint NOT NULL CHECK (compras >= 0),
    ventas bigint NOT NULL CHECK (ventas >= 0),
    compra_grande_usd numeric NOT NULL CHECK (compra_grande_usd >= 0),
    venta_grande_usd numeric NOT NULL CHECK (venta_grande_usd >= 0),
    compras_grandes integer NOT NULL CHECK (compras_grandes >= 0),
    ventas_grandes integer NOT NULL CHECK (ventas_grandes >= 0),
    umbral_grande_usd numeric CHECK (umbral_grande_usd > 0),
    CHECK ((umbral_grande_usd IS NULL) = (compras_grandes + ventas_grandes = 0)),
    PRIMARY KEY (symbol, ts, venue)
) PARTITION BY RANGE (ts);

CREATE TABLE IF NOT EXISTS orderflow_minuto_hecha (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '1 hour', ts, timestamptz '2000-01-01 00:00:00+00')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    hecha timestamptz NOT NULL DEFAULT now(),
    filas integer NOT NULL CHECK (filas >= 0),
    PRIMARY KEY (symbol, ts)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_minuto_hecha_ts_idx ON orderflow_minuto_hecha (ts)$ddl$);
-- <<< N1

-- T34 >>>
-- T34 (fase 2) · el OI de las opciones de Deribit por vencimiento y strike, una foto por hora (app/opciones_oi.py).
-- Es el unico dato externo que no se recupera despues (P22). ts es la foto (la hora y su minuto de foto); solo filas
-- con open_interest > 0. oi_base va en monedas del subyacente (la fuente ya lo da asi, tambien en las lineales);
-- oi_usd = oi_base x subyacente; marca_usd = la marca de la fuente pasada a USD (x subyacente en las inversas).
-- Retencion OPCIONES_OI_RETENTION_DAYS (400).
CREATE TABLE IF NOT EXISTS opciones_oi (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '1 minute', ts, timestamptz '2000-01-01 00:00:00+00')),
    venue text NOT NULL CHECK (venue IN ('deribit')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    liquidacion text NOT NULL CHECK (liquidacion IN ('inversa', 'usdc')),
    instrumento text NOT NULL CHECK (length(instrumento) BETWEEN 1 AND 64),
    vencimiento timestamptz NOT NULL
        CHECK (vencimiento = date_bin(interval '1 day', vencimiento, timestamptz '2000-01-01 08:00:00+00')),
    strike numeric NOT NULL CHECK (strike > 0),
    tipo text NOT NULL CHECK (tipo IN ('C', 'P')),
    oi_base double precision NOT NULL CHECK (oi_base > 0),
    oi_usd double precision NOT NULL CHECK (oi_usd >= 0),
    marca_usd double precision NOT NULL CHECK (marca_usd >= 0),
    iv_marca double precision,
    subyacente double precision NOT NULL CHECK (subyacente > 0),
    volumen_usd double precision CHECK (volumen_usd >= 0),
    PRIMARY KEY (symbol, ts, instrumento)
) PARTITION BY RANGE (ts);

-- Una fila por foto intentada: la hora perdida se ve aqui (estado distinto de 'ok', o ninguna fila) y no en
-- pipeline_heartbeat, que /api/healthz vigila entero. detalle: los grupos que fallaron.
CREATE TABLE IF NOT EXISTS opciones_oi_foto (
    ts timestamptz PRIMARY KEY CHECK (ts = date_bin(interval '1 minute', ts, timestamptz '2000-01-01 00:00:00+00')),
    estado text NOT NULL CHECK (estado IN ('ok', 'parcial', 'error')),
    filas integer NOT NULL CHECK (filas >= 0),
    saltadas integer NOT NULL CHECK (saltadas >= 0),
    segundos double precision NOT NULL CHECK (segundos >= 0),
    detalle text NOT NULL DEFAULT '' CHECK (length(detalle) <= 500),
    hecha timestamptz NOT NULL DEFAULT now()
);
-- <<< T34

-- T41 >>>
-- T41 PR-1 · las ORDENES grandes reconstruidas desde la cinta. orderflow_cinta vive 48 h y orderflow_grande solo guarda la
-- ejecucion SUELTA por encima de su umbral: una orden que el exchange parte en trozos no quedaba en ningun sitio. Una fila
-- es la suma de las ejecuciones de un venue, activo y lado en el MISMO milisegundo (la definicion «orden grande» que el
-- dueno aprobo el 2026-12-11) cuando esa suma llega al suelo de su activo y tipo (suelo_usd, app/orderflow.py
-- SUELOS_ORDEN). La escribe app/orderflow.py (suma_ordenes) por (activo, hora) y vale para las horas con fila en
-- orderflow_orden_hecha: DELETE + INSERT ... SELECT y la marca en una transaccion. perdida = la hora caduco en la cinta
-- sin sumarse (se dice en el log una vez, orderflow_orden_perdida); filas es NULL entonces.
CREATE TABLE IF NOT EXISTS orderflow_orden (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '1 millisecond', ts, timestamptz '2000-01-01 00:00:00+00')),
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    compra boolean NOT NULL,
    tipo text NOT NULL CHECK (tipo IN ('perp', 'spot')),
    usd numeric NOT NULL CHECK (usd > 0),
    base numeric NOT NULL CHECK (base > 0),
    trozos integer NOT NULL CHECK (trozos >= 1),
    precio_medio numeric NOT NULL CHECK (precio_medio > 0),
    ts_ultimo timestamptz NOT NULL CHECK (ts_ultimo >= ts AND ts_ultimo < ts + interval '1 millisecond'),
    suelo_usd numeric NOT NULL CHECK (suelo_usd > 0 AND usd >= suelo_usd),
    PRIMARY KEY (symbol, ts, venue, compra)
) PARTITION BY RANGE (ts);

CREATE TABLE IF NOT EXISTS orderflow_orden_hecha (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '1 hour', ts, timestamptz '2000-01-01 00:00:00+00')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    hecha timestamptz NOT NULL DEFAULT now(),
    filas integer CHECK (filas >= 0),
    perdida boolean NOT NULL DEFAULT false,
    CHECK (perdida = (filas IS NULL)),
    PRIMARY KEY (symbol, ts)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS orderflow_orden_hecha_ts_idx ON orderflow_orden_hecha (ts)$ddl$);
-- <<< T41

-- T41PR4 >>>
-- T41 PR-4 · el ratio de POSICIONES de las cuentas grandes de Binance USDT-M (topLongShortPositionRatio, period=5m;
-- app/ratio_posiciones.py). La fuente solo conserva 30 dias (P22). ts = el timestamp de la fuente, en frontera de 5 min
-- (UTC); symbol como en long_short_ratio; pct_largo/pct_corto en 0-100 (la fuente da fracciones); ratio tal cual lo da
-- la fuente. ~864 filas por dia: sin particiones y sin poda.
CREATE TABLE IF NOT EXISTS ratio_posiciones_grandes (
    ts timestamptz NOT NULL CHECK (ts = date_bin(interval '5 minutes', ts, timestamptz '2000-01-01 00:00:00+00')),
    symbol text NOT NULL REFERENCES symbols(symbol),
    venue text NOT NULL CHECK (venue IN ('binance_usdm')),
    pct_largo double precision NOT NULL CHECK (finite_float8(pct_largo) AND pct_largo BETWEEN 0 AND 100),
    pct_corto double precision NOT NULL CHECK (finite_float8(pct_corto) AND pct_corto BETWEEN 0 AND 100),
    ratio double precision NOT NULL CHECK (finite_float8(ratio) AND ratio >= 0),
    recibido timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, venue, ts)
);
-- <<< T41PR4

-- T41PR2 >>>
-- T41 PR-2 · el histograma DIARIO de tamanos de orden y el umbral semanal de «orden grande» con su vigencia. La cinta
-- vive 48 h (P22): lo que no se resume antes se pierde. Una orden M es la de PR-1 (venue, activo, lado y milisegundo)
-- SIN suelo; su escalon k es el medio log2 en el que cae: 2^(k/2) <= usd < 2^((k+1)/2). Lo escribe app/orderflow.py
-- (suma_tamanos) por (activo, dia UTC CERRADO): DELETE + INSERT del dia y su marca en una transaccion. perdida = el
-- dia no cuenta: le falta mas volumen del que admiten ORDERFLOW_DIA_FALTA_TIPO_MAX y _VENUE_MAX, o al acabar su espera no
-- tenia cinta, sus 24 horas sumadas o velas (el motivo, en el log: orderflow_tamano_perdido); filas es NULL entonces.
CREATE TABLE IF NOT EXISTS orderflow_tamano (
    dia date NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    compra boolean NOT NULL,
    escalon integer NOT NULL,
    n bigint NOT NULL CHECK (n >= 1),
    usd numeric NOT NULL CHECK (usd > 0),
    PRIMARY KEY (symbol, dia, venue, compra, escalon)
);

CREATE TABLE IF NOT EXISTS orderflow_tamano_hecha (
    dia date NOT NULL,
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    hecha timestamptz NOT NULL DEFAULT now(),
    filas integer CHECK (filas >= 0),
    perdida boolean NOT NULL DEFAULT false,
    CHECK (perdida = (filas IS NULL)),
    PRIMARY KEY (symbol, dia)
);

-- U(activo, tipo, nivel): el borde del escalon mas ALTO tal que las ordenes M de ese escalon y los de encima suman el
-- 10 % ('grande') o el 2 % ('muy_grande') del volumen del grupo en los 7 dias completos de la semana anterior. Lo
-- recalcula app/orderflow.py (recalcula_umbrales) cada lunes 00:00Z; solo se escribe si cambia de escalon: se cierra
-- el vigente (hasta = ese lunes) y se abre el nuevo. hasta NULL = vigente, uno solo por (symbol, tipo, nivel).
-- usd = 2^(escalon/2) redondeado al dolar. 'arranque' = la tabla A3 de Fable T41 (6 h de 140: SIN CALIBRAR).
CREATE TABLE IF NOT EXISTS orderflow_umbral (
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    tipo text NOT NULL CHECK (tipo IN ('perp', 'spot')),
    nivel text NOT NULL CHECK (nivel IN ('grande', 'muy_grande')),
    usd numeric NOT NULL CHECK (usd > 0),
    escalon integer NOT NULL CHECK (usd = round(power(2::float8, escalon / 2.0))::numeric),
    desde timestamptz NOT NULL,
    hasta timestamptz CHECK (hasta > desde),
    origen text NOT NULL CHECK (origen IN ('arranque', 'semanal')),
    dias integer NOT NULL CHECK (dias >= 0),
    calibrada boolean NOT NULL,
    CHECK (calibrada = (dias >= 7)),
    creada timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, tipo, nivel, desde)
);
SELECT esquema_ddl($ddl$CREATE UNIQUE INDEX IF NOT EXISTS orderflow_umbral_vigente_uq ON orderflow_umbral (symbol, tipo, nivel)
    WHERE hasta IS NULL$ddl$);
INSERT INTO orderflow_umbral (symbol, tipo, nivel, usd, escalon, desde, origen, dias, calibrada)
SELECT a.symbol, a.tipo, a.nivel, round(power(2::float8, a.escalon / 2.0))::numeric, a.escalon,
       timestamptz '2026-12-11 00:00:00+00', 'arranque', 0, false
  FROM (VALUES ('BTC', 'perp', 'grande', 41), ('ETH', 'perp', 'grande', 38), ('SOL', 'perp', 'grande', 37),
               ('BTC', 'spot', 'grande', 34), ('ETH', 'spot', 'grande', 33), ('SOL', 'spot', 'grande', 31),
               ('BTC', 'perp', 'muy_grande', 46), ('ETH', 'perp', 'muy_grande', 42), ('SOL', 'perp', 'muy_grande', 40),
               ('BTC', 'spot', 'muy_grande', 39), ('ETH', 'spot', 'muy_grande', 38), ('SOL', 'spot', 'muy_grande', 35))
       AS a(symbol, tipo, nivel, escalon)
 WHERE NOT EXISTS (SELECT 1 FROM orderflow_umbral u
                    WHERE u.symbol = a.symbol AND u.tipo = a.tipo AND u.nivel = a.nivel AND u.origen = 'arranque');

-- El umbral vigente en un instante (PR-3): la fila cuya vigencia [desde, hasta) contiene ts; ninguna antes del arranque.
-- L75 (Z2-10): y que ya se conocia en ts. El semanal rige desde el lunes 00:00Z pero se calcula minutos despues (`creada`):
-- hasta entonces sigue el anterior, y lo que se dijo el lunes a las 00:02 se reconstruye igual despues. El de arranque es
-- una constante del esquema: vale desde su `desde`, sea cual sea el dia en que se creo la fila.
CREATE OR REPLACE FUNCTION umbral_vigente(p_symbol text, p_tipo text, p_nivel text, p_ts timestamptz DEFAULT now())
RETURNS SETOF orderflow_umbral
LANGUAGE sql STABLE AS $$
    SELECT * FROM orderflow_umbral u
     WHERE symbol = p_symbol AND tipo = p_tipo AND nivel = p_nivel AND desde <= p_ts
       AND (origen = 'arranque' OR creada <= p_ts)
       AND (hasta IS NULL OR p_ts < hasta OR NOT EXISTS (
            SELECT 1 FROM orderflow_umbral s
             WHERE s.symbol = p_symbol AND s.tipo = p_tipo AND s.nivel = p_nivel AND s.desde = u.hasta
               AND (s.origen = 'arranque' OR s.creada <= p_ts)))
$$;
-- <<< T41PR2

-- T30A >>>
-- T30A (fase 2, PR 9) · los derivados EN VIVO (app/derivados.py): OI, marca, indice, funding previsto y hora del proximo
-- funding de Binance USD-M y Bybit lineal, BTC/ETH/SOL. Una fila por serie como mucho cada 5 s, SOLO con una muestra
-- nueva de la fuente y algun valor distinto del de la fila anterior: un valor que no cambio no se escribe. ts es el reloj
-- del exchange (Binance: la hora mas reciente del OI y de la marca; Bybit: la de la respuesta, no da otra); recibido, el
-- del colector. oi_base en monedas del activo; oi_usd = oi_base x marca. Lo que no se leyo va a data_gap (feed
-- 'derivados') y no se rellena. Retencion DERIVADOS_RETENTION_DAYS (90).
-- L68 · tambien los futuros trimestrales (el contrato vigente y el siguiente), una fila por contrato y minuto como mucho,
-- con el simbolo del venue (BTCUSDT_260327): nunca BTC, ETH ni SOL, que son los perpetuos. Un trimestral no tiene funding:
-- sus dos columnas van a NULL (no a 0), y en un perpetuo siguen siendo obligatorias (derivados_vivo_funding_check).
CREATE TABLE IF NOT EXISTS derivados_vivo (
    ts timestamptz NOT NULL,
    recibido timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_usdm', 'bybit_linear', 'bybit_inverse')),
    symbol text NOT NULL CHECK (symbol ~ '^(BTC|ETH|SOL)([A-Z0-9_-]{1,36})?$'),
    oi_base numeric NOT NULL CHECK (oi_base >= 0),
    oi_usd numeric NOT NULL CHECK (oi_usd >= 0),
    marca numeric NOT NULL CHECK (marca > 0),
    indice numeric NOT NULL CHECK (indice > 0),
    funding_previsto numeric,
    funding_proximo timestamptz,
    CONSTRAINT derivados_vivo_funding_check
        CHECK ((symbol IN ('BTC', 'ETH', 'SOL')) = (funding_previsto IS NOT NULL)
           AND (symbol IN ('BTC', 'ETH', 'SOL')) = (funding_proximo IS NOT NULL)),
    PRIMARY KEY (symbol, ts, venue)
) PARTITION BY RANGE (ts);
-- La base que ya tenia la tabla sin los trimestrales. El CHECK del funding entra ANTES de quitar los NOT NULL.
SELECT esquema_ddl($ddl$ALTER TABLE derivados_vivo ADD CONSTRAINT derivados_vivo_funding_check
    CHECK ((symbol IN ('BTC', 'ETH', 'SOL')) = (funding_previsto IS NOT NULL)
       AND (symbol IN ('BTC', 'ETH', 'SOL')) = (funding_proximo IS NOT NULL))$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE derivados_vivo ALTER COLUMN funding_previsto DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE derivados_vivo ALTER COLUMN funding_proximo DROP NOT NULL$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE derivados_vivo ADD CONSTRAINT derivados_vivo_venue_check
    CHECK (venue IN ('binance_usdm', 'bybit_linear', 'bybit_inverse'))$ddl$);
SELECT esquema_ddl($ddl$ALTER TABLE derivados_vivo ADD CONSTRAINT derivados_vivo_symbol_check
    CHECK (symbol ~ '^(BTC|ETH|SOL)([A-Z0-9_-]{1,36})?$')$ddl$);
-- <<< T30A

CREATE OR REPLACE FUNCTION ensure_temporal_partitions(
    reference_ts timestamptz DEFAULT now(),
    days_before integer DEFAULT 1,
    days_after integer DEFAULT 2
)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    managed_table text;
    partition_day date;
    child_name text;
    schema_name text := current_schema();
    parent_oid regclass;
    child_oid regclass;
    created_count integer := 0;
BEGIN
    IF days_before < 0 OR days_after < 0 THEN
        RAISE EXCEPTION 'partition lookaround must be non-negative';
    END IF;
    PERFORM pg_advisory_xact_lock(
        hashtextextended(schema_name || ':ensure_temporal_partitions', 0)
    );

    FOREACH managed_table IN ARRAY ARRAY[
        'futures_trades_realtime',
        'spot_trades_realtime',
        'orderbook_snapshot',
        'liquidations_realtime',
        'scalp_signal_snapshot',
        'orderflow_celda',
        'orderflow_celda_hora',
        'orderflow_minuto',
        'opciones_oi',
        'orderflow_orden',
        'orderflow_cinta',
        'derivados_vivo',
        'libro_foto',
        'libro_minuto',
        'libro_reposicion',
        'libro_honda'
    ] LOOP
        parent_oid := to_regclass(format('%I.%I', schema_name, managed_table));
        IF parent_oid IS NULL OR NOT EXISTS (
            SELECT 1 FROM pg_class WHERE oid = parent_oid AND relkind = 'p'
        ) THEN
            CONTINUE;
        END IF;

        FOR partition_day IN
            SELECT (reference_ts AT TIME ZONE 'UTC')::date + day_offset
            FROM generate_series(-days_before, days_after) AS day_offset
        LOOP
            child_name := managed_table || '_p' || to_char(partition_day, 'YYYYMMDD');
            child_oid := to_regclass(format('%I.%I', schema_name, child_name));
            IF child_oid IS NULL THEN
                EXECUTE format(
                    'CREATE TABLE %I.%I PARTITION OF %I.%I '
                    'FOR VALUES FROM (%L) TO (%L)',
                    schema_name,
                    child_name,
                    schema_name,
                    managed_table,
                    partition_day::timestamp AT TIME ZONE 'UTC',
                    (partition_day + 1)::timestamp AT TIME ZONE 'UTC'
                );
                created_count := created_count + 1;
                child_oid := to_regclass(format('%I.%I', schema_name, child_name));
            END IF;
            IF NOT EXISTS (
                SELECT 1
                FROM pg_inherits
                WHERE inhparent = parent_oid AND inhrelid = child_oid
            ) THEN
                RAISE EXCEPTION '% exists but is not a partition of %', child_name, managed_table;
            END IF;
        END LOOP;
    END LOOP;
    RETURN created_count;
END
$$;

CREATE OR REPLACE FUNCTION drop_expired_temporal_partitions(
    parent_name text,
    cutoff timestamptz
)
RETURNS integer
LANGUAGE plpgsql
AS $$
DECLARE
    allowed constant text[] := ARRAY[
        'futures_trades_realtime',
        'spot_trades_realtime',
        'orderbook_snapshot',
        'liquidations_realtime',
        'scalp_signal_snapshot',
        'orderflow_celda',
        'orderflow_celda_hora',
        'orderflow_minuto',
        'opciones_oi',
        'orderflow_orden',
        'orderflow_cinta',
        'derivados_vivo',
        'libro_foto',
        'libro_minuto',
        'libro_reposicion',
        'libro_honda'
    ];
    schema_name text := current_schema();
    parent_oid regclass;
    child record;
    partition_day date;
    dropped_count integer := 0;
BEGIN
    IF NOT parent_name = ANY(allowed) THEN
        RAISE EXCEPTION 'table is not managed by temporal partitioning: %', parent_name;
    END IF;
    parent_oid := to_regclass(format('%I.%I', schema_name, parent_name));
    IF parent_oid IS NULL OR NOT EXISTS (
        SELECT 1 FROM pg_class WHERE oid = parent_oid AND relkind = 'p'
    ) THEN
        RAISE EXCEPTION '% is not a partitioned table', parent_name;
    END IF;
    PERFORM pg_advisory_xact_lock(
        hashtextextended(schema_name || ':retention:' || parent_name, 0)
    );

    FOR child IN
        SELECT c.relname
        FROM pg_inherits i
        JOIN pg_class c ON c.oid = i.inhrelid
        WHERE i.inhparent = parent_oid
          AND c.relname ~ ('^' || parent_name || '_p[0-9]{8}$')
        ORDER BY c.relname
    LOOP
        partition_day := to_date(right(child.relname, 8), 'YYYYMMDD');
        IF (partition_day + 1)::timestamp AT TIME ZONE 'UTC' <= cutoff THEN
            EXECUTE format('DROP TABLE %I.%I', schema_name, child.relname);
            dropped_count := dropped_count + 1;
        END IF;
    END LOOP;
    RETURN dropped_count;
END
$$;

SELECT ensure_temporal_partitions();

COMMIT;


-- =========================================================================================
-- CAMPANA 144 · OF-4a · EL DATO DEL LIBRO. Bloque ADITIVO (IF NOT EXISTS) para app/libro.py. Ningun nombre lleva
-- digitos (K01a).
--   libro_foto       cada FOTO_S segundos (rejilla UTC), por venue y activo con libro VALIDO: la mejor compra y la mejor
--                    venta EXACTAS, la hora del venue del ultimo cambio aplicado (ts_libro), el paso de agregacion y
--                    las cantidades en unidades del activo por nivel: compras[i] es el nivel compra_nivel - i * paso y
--                    ventas[i] el nivel venta_nivel + i * paso (nivel = floor(precio / paso) * paso, el borde INFERIOR,
--                    como OF-1), hasta la banda o hasta el alcance (alcance_compra / alcance_venta: hasta donde el libro
--                    se conoce de verdad; un nivel que el alcance corta no se guarda). Retencion LIBRO_RETENTION_DAYS.
--   libro_cobertura  por minuto, venue y activo: segundos con libro valido (60 = el minuto entero), fotos, saltos de
--                    numeracion, resincronizaciones y reconexiones. Un minuto completo tiene 60 / FOTO_S fotos. Los
--                    minutos incompletos se declaran en data_gap (feed 'libro') y no se podan: son la prueba que K04
--                    re-deriva de sus huecos.
-- RETENCION: libro_foto entra en el mecanismo de particiones diarias que ya existe: su nombre se ANADE a las listas de
-- las dos copias vivas de ensure_temporal_partitions y drop_expired_temporal_partitions (la primera y la de OF-1, que
-- siguen identicas entre si), y el servicio llama a apply_temporal_retention cada hora. libro_cobertura es plana y la
-- poda el propio servicio con DELETE de los minutos completos.
-- =========================================================================================
BEGIN;

CREATE TABLE IF NOT EXISTS libro_foto (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    ts_libro timestamptz NOT NULL,
    compra numeric NOT NULL CHECK (compra > 0),
    venta numeric NOT NULL CHECK (venta > 0),
    paso numeric NOT NULL CHECK (paso > 0),
    compra_nivel numeric NOT NULL CHECK (compra_nivel >= 0),
    compras numeric[] NOT NULL CHECK (cardinality(compras) >= 1 AND 0 <= ALL (compras)),
    venta_nivel numeric NOT NULL CHECK (venta_nivel >= 0),
    ventas numeric[] NOT NULL CHECK (cardinality(ventas) >= 1 AND 0 <= ALL (ventas)),
    alcance_compra numeric NOT NULL CHECK (alcance_compra > 0),
    alcance_venta numeric NOT NULL CHECK (alcance_venta > 0),
    CHECK (compra < venta),
    PRIMARY KEY (symbol, ts, venue)
) PARTITION BY RANGE (ts);

-- T35 >>>
-- N3 · La ultima foto del minuto cerrado, con sus dos tiempos originales y su minuto UTC.
CREATE TABLE IF NOT EXISTS libro_minuto (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    ts_libro timestamptz NOT NULL,
    compra numeric NOT NULL CHECK (compra > 0),
    venta numeric NOT NULL CHECK (venta > 0),
    paso numeric NOT NULL CHECK (paso > 0),
    compra_nivel numeric NOT NULL CHECK (compra_nivel >= 0),
    compras numeric[] NOT NULL CHECK (cardinality(compras) >= 1 AND 0 <= ALL (compras)),
    venta_nivel numeric NOT NULL CHECK (venta_nivel >= 0),
    ventas numeric[] NOT NULL CHECK (cardinality(ventas) >= 1 AND 0 <= ALL (ventas)),
    alcance_compra numeric NOT NULL CHECK (alcance_compra > 0),
    alcance_venta numeric NOT NULL CHECK (alcance_venta > 0),
    CHECK (compra < venta),
    minuto timestamptz NOT NULL CHECK (minuto = date_trunc('minute', ts, 'UTC')),
    PRIMARY KEY (minuto, venue, symbol)
) PARTITION BY RANGE (minuto);
-- <<< T35

-- L67 >>>
-- Lo que se anade y lo que se quita del libro a menos de 10 pb del precio, por minuto, venue y activo, en unidades del
-- activo (app/libro.py lo cuenta con cada cambio que aplica; app/libro_reposicion.py lo escribe). `ts` es el minuto, por la
-- hora de RECEPCION, como en libro_cobertura.
--   La banda de cada mensaje: con m = (mejor compra + mejor venta) / 2 ANTES del mensaje, la compra en los precios
--   >= m * 0.999 y la venta en los <= m * 1.001.
--   inicio, fin        la profundidad de la banda al empezar y al acabar el minuto (o su parte con libro valido)
--   anadido, retirado  lo que crecieron y lo que menguaron los niveles de la banda; retirado = ejecutado + cancelado
--   entra, sale        lo que entro o salio de la banda SIN un cambio del mercado: el precio la movio, la ventana de los N
--                      niveles del venue corrio, o el libro se perdio o se releyo entero (en neto). No es reposicion.
--   cambios            niveles de la banda que cambiaron de cantidad
--   En toda fila, exacto: fin - inicio = anadido - retirado + entra - sale.
--   segundos           con el libro seguido cambio a cambio: 60 = el minuto entero. Una relectura del libro lo deja en 59
--                      como mucho aunque libro_cobertura diga 60.
--   banda_entera       false: en algun momento el libro no llego a los 10 pb; la profundidad es hasta donde llego.
-- AL LEERLA:
--   No filtrar por segundos = 60: en binance_usdm los minutos con mas movimiento suelen quedar en 59 sin que falte nada (7 de
--   11 en BTC), y son justo los que interesan. Para «entero», segundos >= 59.
--   No sumar ni comparar cantidades entre venues: el mismo libro da mas o menos anadido segun cada cuanto avise el canal
--   (Bybit: 64.385 BTC a 20 ms, 31.203 a 100 ms, 23.051 a 200 ms, que es el guardado). Cada venue, contra si mismo.
--   En okx_swap BTC banda_entera es siempre false (400 niveles no llegan a 10 pb): exigirla lo deja sin datos.
-- SIN FILA: el minuto no tuvo un segundo de libro valido (esta en libro_cobertura y en data_gap) o la cuenta fallo (sin fila
-- aqui y segundos > 0 en libro_cobertura). Nunca es un cero. Retencion LIBRO_REPOSICION_RETENTION_DAYS.
CREATE TABLE IF NOT EXISTS libro_reposicion (
    ts timestamptz NOT NULL CHECK (ts = date_trunc('minute', ts, 'UTC')),
    compra_cambios integer NOT NULL CHECK (compra_cambios >= 0),
    venta_cambios integer NOT NULL CHECK (venta_cambios >= 0),
    segundos smallint NOT NULL CHECK (segundos BETWEEN 1 AND 60),
    banda_entera boolean NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    compra_inicio numeric NOT NULL CHECK (compra_inicio >= 0),
    compra_fin numeric NOT NULL CHECK (compra_fin >= 0),
    compra_anadido numeric NOT NULL CHECK (compra_anadido >= 0),
    compra_retirado numeric NOT NULL CHECK (compra_retirado >= 0),
    compra_entra numeric NOT NULL CHECK (compra_entra >= 0),
    compra_sale numeric NOT NULL CHECK (compra_sale >= 0),
    venta_inicio numeric NOT NULL CHECK (venta_inicio >= 0),
    venta_fin numeric NOT NULL CHECK (venta_fin >= 0),
    venta_anadido numeric NOT NULL CHECK (venta_anadido >= 0),
    venta_retirado numeric NOT NULL CHECK (venta_retirado >= 0),
    venta_entra numeric NOT NULL CHECK (venta_entra >= 0),
    venta_sale numeric NOT NULL CHECK (venta_sale >= 0),
    CHECK (compra_fin - compra_inicio = compra_anadido - compra_retirado + compra_entra - compra_sale),
    CHECK (venta_fin - venta_inicio = venta_anadido - venta_retirado + venta_entra - venta_sale),
    PRIMARY KEY (ts, venue, symbol) WITH (fillfactor = 100)  -- solo se anade por el final: hojas llenas
) PARTITION BY RANGE (ts);
-- <<< L67

CREATE TABLE IF NOT EXISTS libro_cobertura (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_spot', 'binance_usdm', 'bybit_spot', 'bybit_linear',
                                         'okx_spot', 'okx_swap', 'coinbase_spot', 'bitget_usdt', 'deribit_perp')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    segundos smallint NOT NULL CHECK (segundos BETWEEN 0 AND 60),
    fotos smallint NOT NULL CHECK (fotos >= 0),
    saltos smallint NOT NULL DEFAULT 0 CHECK (saltos >= 0),
    resincronizaciones smallint NOT NULL DEFAULT 0 CHECK (resincronizaciones >= 0),
    reconexiones smallint NOT NULL DEFAULT 0 CHECK (reconexiones >= 0),
    escrito timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, ts, venue)
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS libro_cobertura_ts_idx ON libro_cobertura (ts)$ddl$);

SELECT ensure_temporal_partitions();

COMMIT;

-- =========================================================================================
-- CAMPANA 151 · LIBRO PROFUNDO, RONDA A (app/libro_honda.py). Bloque ADITIVO: una tabla NUEVA, libro_foto no se toca.
--   libro_honda  cada HONDA_S segundos por (venue, activo) que entra: una foto REST honda (okx books-full, bitget
--                merge-depth) AL PASO de libro_foto, por lado DESDE el borde del alcance vivo HACIA FUERA, hasta +-2 %
--                del precio o el alcance de la foto, lo que llegue antes. Nunca un nivel a medio conocer: un cubo
--                agrupado que no parte el paso deja ese lado sin niveles (NULL). vivo_* es el alcance vivo del instante
--                (lo que manda dentro), precio el medio del libro vivo, alcance_* lo que cubre la foto REST.
-- RETENCION: la de libro_foto, por el mismo mecanismo (su nombre en las dos copias vivas de las funciones de particion).
-- =========================================================================================
BEGIN;

CREATE TABLE IF NOT EXISTS libro_honda (
    ts timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('okx_swap', 'okx_spot', 'bitget_usdt')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    ts_libro timestamptz NOT NULL,
    fuente text NOT NULL,
    paso numeric NOT NULL CHECK (paso > 0),
    cubo numeric NOT NULL CHECK (cubo > 0),
    precio numeric NOT NULL CHECK (precio > 0),
    vivo_compra numeric NOT NULL CHECK (vivo_compra > 0),
    vivo_venta numeric NOT NULL CHECK (vivo_venta > 0),
    compra_nivel numeric CHECK (compra_nivel >= 0),
    compras numeric[] CHECK (cardinality(compras) >= 1 AND 0 <= ALL (compras)),
    venta_nivel numeric CHECK (venta_nivel >= 0),
    ventas numeric[] CHECK (cardinality(ventas) >= 1 AND 0 <= ALL (ventas)),
    alcance_compra numeric CHECK (alcance_compra > 0),
    alcance_venta numeric CHECK (alcance_venta > 0),
    bytes_red integer NOT NULL CHECK (bytes_red >= 0),
    CHECK ((compra_nivel IS NULL) = (compras IS NULL) AND (venta_nivel IS NULL) = (ventas IS NULL)),
    PRIMARY KEY (symbol, ts, venue)
) PARTITION BY RANGE (ts);

SELECT ensure_temporal_partitions();

COMMIT;


-- =========================================================================================
-- CAMPANA BOT-2 · EL BOT DE TELEGRAM (y su remate 1, «el bot vigilado»). Bloque ADITIVO (IF NOT EXISTS / OR REPLACE)
-- para app/bot: tablas NUEVAS, ninguna existente se toca. Ningun nombre lleva digitos (K01a).
--   bot_evento      SOLO ANADIR. Cada alerta: 'rafaga' (al detectarla) y 'clase' (1-3 min despues) del centinela, una
--                   por activo y minuto (indice unico parcial: un reinicio no duplica), con las VELAS que vio en detalle;
--                   'stop', 'liquidacion' y 'sin_stop' de una posicion abierta; 'bybit' cuando cambia el estado de la
--                   clave; 'arranque' en cada arranque (K117 cuenta las alertas desde el dia del primero); 'parte' (el
--                   diario, con su texto), 'informe' (el semanal enviado), 'validacion' (la liquidacion de la formula
--                   contra la de Bybit en una posicion real) y 'vigia' (cada aviso del interruptor). enviada = llego a
--                   Telegram.
--   bot_evaluacion  SOLO ANADIR. 'veredicto' de una posicion (A FAVOR / EN CONTRA / NO EVALUABLE, el de Opus o el de
--                   DECIDE, y el de DECIDE al lado) ANTES de su resultado, con sus entradas; 'cierre' con su pnl y si acerto.
--   bot_llamada     SOLO ANADIR. Cada llamada a Anthropic: ruta (motivo), esfuerzo, tokens, coste y el tope vigente
--                   (estimado = cayo sin usage y se apunta el peor caso); detalle: lo que se le mando, lo que contesto,
--                   la cache y la latencia. El gasto del dia es su suma desde las 00:00Z.
--   bot_operacion   SOLO ANADIR. Las operaciones CERRADAS de Bybit (closed-pnl, clave de solo lectura), una por orden.
--   bot_estado      una fila por clave: 'bot' (su latido y el estado que publica) y 'vigia' (el del interruptor).
-- Permisos: el bot y el interruptor entran como rol "coinalyze-ai" (peer por el socket); los GRANT los da el operador.
-- =========================================================================================
BEGIN;

CREATE OR REPLACE FUNCTION bot_rechaza_mutacion()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION '% es solo anadir; % no se permite', TG_TABLE_NAME, TG_OP
        USING ERRCODE = '55000';
    RETURN NULL;
END
$$;

CREATE TABLE IF NOT EXISTS bot_evento (
    ts timestamptz NOT NULL DEFAULT now(),
    tipo text NOT NULL CHECK (tipo IN ('rafaga', 'clase', 'stop', 'liquidacion', 'sin_stop', 'bybit', 'arranque',
                                       'parte', 'informe', 'validacion', 'vigia', 'estructura')),
    symbol text,
    minuto timestamptz,
    lado smallint CHECK (lado IN (-1, 1)),
    clase text CHECK (clase IN ('CASCADA', 'BARRIDO', 'SIN CLASE')),
    enviada boolean NOT NULL,
    detalle jsonb NOT NULL DEFAULT '{}'
);
SELECT esquema_ddl($ddl$CREATE UNIQUE INDEX IF NOT EXISTS bot_evento_unico ON bot_evento (tipo, symbol, minuto) WHERE tipo IN ('rafaga', 'clase')$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS bot_evento_minuto_idx ON bot_evento (minuto)$ddl$);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS bot_evento_tipo_ts_idx ON bot_evento (tipo, ts)$ddl$);
-- ESTRUCTURA R2 >>>
-- 'estructura' (los avisos del bridge en el bot, ESTRUCTURA R1) en una base existente: el CHECK de tipo de otro
-- nombre que no la admite se quita, y bot_evento_tipo_check se sustituye solo si su definicion no es ya esta
-- (esquema_ddl compara con pg_get_constraintdef; al dia, no bloquea). El ADD revalida la tabla con AccessExclusive:
-- bot_evento es pequena (683 filas en 140 el 2026-11-26) y el envoltorio del despliegue para los servicios antes.
DO $$
DECLARE
    c record;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'bot_evento'::regclass AND contype = 'c' AND conname <> 'bot_evento_tipo_check'
               AND conname ~ '^\w+$' AND pg_get_constraintdef(oid) ~ '\mtipo\M'
               AND pg_get_constraintdef(oid) !~ '''estructura''' LOOP
        PERFORM esquema_ddl(format('ALTER TABLE bot_evento DROP CONSTRAINT IF EXISTS %s', c.conname));
    END LOOP;
END $$;
SELECT esquema_ddl($ddl$ALTER TABLE bot_evento ADD CONSTRAINT bot_evento_tipo_check CHECK (tipo IN ('rafaga', 'clase',
    'stop', 'liquidacion', 'sin_stop', 'bybit', 'arranque', 'parte', 'informe', 'validacion', 'vigia', 'estructura'))$ddl$);
-- <<< ESTRUCTURA R2

CREATE TABLE IF NOT EXISTS bot_evaluacion (
    id uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    ts timestamptz NOT NULL DEFAULT now(),
    tipo text NOT NULL CHECK (tipo IN ('veredicto', 'cierre')),
    posicion text NOT NULL,
    veredicto text NOT NULL CHECK (veredicto IN ('A FAVOR', 'EN CONTRA', 'NO EVALUABLE')),
    veredicto_decide text CHECK (veredicto_decide IN ('A FAVOR', 'EN CONTRA', 'NO EVALUABLE')),
    pnl_usd double precision CHECK (pnl_usd IS NULL OR finite_float8(pnl_usd)),
    acierto boolean,
    detalle jsonb NOT NULL DEFAULT '{}'
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS bot_evaluacion_posicion_idx ON bot_evaluacion (posicion)$ddl$);

CREATE TABLE IF NOT EXISTS bot_llamada (
    id uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    ts timestamptz NOT NULL DEFAULT now(),
    motivo text NOT NULL CHECK (motivo IN ('evalua', 'pregunta', 'escala')),
    modelo text NOT NULL,
    effort text NOT NULL,
    tokens_entrada integer NOT NULL CHECK (tokens_entrada >= 0),
    tokens_salida integer NOT NULL CHECK (tokens_salida >= 0),
    coste_usd double precision NOT NULL CHECK (finite_float8(coste_usd) AND coste_usd >= 0),
    tope_usd double precision NOT NULL CHECK (finite_float8(tope_usd) AND tope_usd > 0),
    estimado boolean NOT NULL DEFAULT false,
    detalle jsonb NOT NULL DEFAULT '{}'
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS bot_llamada_ts_idx ON bot_llamada (ts)$ddl$);

CREATE TABLE IF NOT EXISTS bot_operacion (
    orden text PRIMARY KEY,
    ts timestamptz NOT NULL DEFAULT now(),
    symbol text NOT NULL,
    lado smallint CHECK (lado IN (-1, 1)),
    cantidad double precision CHECK (cantidad IS NULL OR finite_float8(cantidad)),
    entrada double precision CHECK (entrada IS NULL OR finite_float8(entrada)),
    salida double precision CHECK (salida IS NULL OR finite_float8(salida)),
    pnl_usd double precision CHECK (pnl_usd IS NULL OR finite_float8(pnl_usd)),
    apalancamiento double precision CHECK (apalancamiento IS NULL OR finite_float8(apalancamiento)),
    abierta timestamptz,
    cerrada timestamptz,
    detalle jsonb NOT NULL DEFAULT '{}'
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS bot_operacion_cerrada_idx ON bot_operacion (cerrada)$ddl$);

CREATE TABLE IF NOT EXISTS bot_estado (
    clave text PRIMARY KEY CHECK (clave IN ('bot', 'vigia')),
    ts timestamptz NOT NULL,
    estado jsonb NOT NULL
);

SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_evento_solo_anadir BEFORE UPDATE OR DELETE ON bot_evento
    FOR EACH ROW EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_evento_sin_truncate BEFORE TRUNCATE ON bot_evento
    FOR EACH STATEMENT EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_evaluacion_solo_anadir BEFORE UPDATE OR DELETE ON bot_evaluacion
    FOR EACH ROW EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_evaluacion_sin_truncate BEFORE TRUNCATE ON bot_evaluacion
    FOR EACH STATEMENT EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_llamada_solo_anadir BEFORE UPDATE OR DELETE ON bot_llamada
    FOR EACH ROW EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_llamada_sin_truncate BEFORE TRUNCATE ON bot_llamada
    FOR EACH STATEMENT EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_operacion_solo_anadir BEFORE UPDATE OR DELETE ON bot_operacion
    FOR EACH ROW EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_operacion_sin_truncate BEFORE TRUNCATE ON bot_operacion
    FOR EACH STATEMENT EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);

COMMIT;

-- =========================================================================================
-- CAMPANA BOT-2 · REMATE 7 · LA LECTURA CRUDA. Bloque ADITIVO (IF NOT EXISTS / OR REPLACE): una tabla NUEVA.
--   bot_crudo  SOLO ANADIR, y la poda de lo de mas de 90 dias (la hace el bot cada hora): cada lectura de position/list
--              QUE CAMBIA (side, size, avgPrice, stopLoss, updatedTime y la hora local) y cada fila de closed-pnl con sus dos
--              horas (createdTime, updatedTime) y su fillCount, tal cual las da Bybit: con ellas se miden con Bybit de verdad
--              los supuestos S1-S4 de app/bot/vidas.py. Nada de la cuenta mas alla de eso.
-- Permisos: el bot entra como "coinalyze-ai"; los GRANT (INSERT, SELECT, DELETE) los da el operador.
-- =========================================================================================
BEGIN;

CREATE OR REPLACE FUNCTION bot_crudo_solo_poda()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' AND OLD.ts < now() - interval '90 days' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'bot_crudo es solo anadir (y poda de lo de mas de 90 dias); % no se permite', TG_OP
        USING ERRCODE = '55000';
END
$$;

CREATE TABLE IF NOT EXISTS bot_crudo (
    ts timestamptz NOT NULL DEFAULT now(),
    tipo text NOT NULL CHECK (tipo IN ('posicion', 'fila')),
    symbol text,
    detalle jsonb NOT NULL DEFAULT '{}'
);
SELECT esquema_ddl($ddl$CREATE INDEX IF NOT EXISTS bot_crudo_ts_idx ON bot_crudo (ts)$ddl$);

SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_crudo_solo_anadir BEFORE UPDATE OR DELETE ON bot_crudo
    FOR EACH ROW EXECUTE FUNCTION bot_crudo_solo_poda()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_crudo_sin_truncate BEFORE TRUNCATE ON bot_crudo
    FOR EACH STATEMENT EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);

COMMIT;


-- =========================================================================================
-- CAMPANA BOT-5 · LA CANDIDATA EN SOMBRA (app/bot/sombra.py). Bloque ADITIVO (IF NOT EXISTS / OR REPLACE): dos tablas
-- NUEVAS, ninguna existente se toca. Ningun nombre lleva digitos (K01a).
--   bot_sombra_candidata  una fila por candidata congelada (sha256 del fichero + indice en el): su definicion, desde
--                         cuando se cuenta y el cursor `hasta` (el ultimo minuto de decision ya mirado). Solo avanza.
--   bot_sombra            una fila por DISPARO tomado (sin solape): abierta -> tocada -> exito | fracaso | sin_dato.
--                         Un estado final no cambia ni se borra; la clave (candidata, indice, minuto) hace que un
--                         reinicio no duplique. No es una orden ni una entrada: es la cuenta de una hipotesis.
-- Permisos: el bot entra como "coinalyze-ai"; los GRANT (SELECT en orderflow_cinta; SELECT, INSERT, UPDATE en las
-- dos bot_sombra*) los da este bloque al final, si el rol existe.
-- =========================================================================================
BEGIN;

CREATE TABLE IF NOT EXISTS bot_sombra_candidata (
    candidata text NOT NULL,
    indice integer NOT NULL,
    definicion jsonb NOT NULL,
    desde timestamptz NOT NULL,
    hasta timestamptz NOT NULL,
    ts timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (candidata, indice)
);

CREATE TABLE IF NOT EXISTS bot_sombra (
    candidata text NOT NULL,
    indice integer NOT NULL,
    minuto timestamptz NOT NULL,
    simbolo text NOT NULL,
    lado text NOT NULL,
    valor double precision NOT NULL,
    umbral double precision NOT NULL,
    entrada double precision,
    estado text NOT NULL CHECK (estado IN ('abierta', 'tocada', 'exito', 'fracaso', 'sin_dato')),
    exito smallint,
    neto double precision,
    salida timestamptz,
    motivo text,
    ts_alta timestamptz NOT NULL DEFAULT now(),
    ts_cambio timestamptz,
    PRIMARY KEY (candidata, indice, minuto),
    FOREIGN KEY (candidata, indice) REFERENCES bot_sombra_candidata (candidata, indice)
);

CREATE OR REPLACE FUNCTION bot_sombra_solo_resuelve()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.estado IN ('abierta', 'tocada')
       AND (NEW.candidata, NEW.indice, NEW.minuto, NEW.valor, NEW.umbral) IS NOT DISTINCT FROM
           (OLD.candidata, OLD.indice, OLD.minuto, OLD.valor, OLD.umbral)
       AND NEW.entrada IS NOT DISTINCT FROM OLD.entrada THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'bot_sombra: una fila solo se resuelve (abierta/tocada -> final); % no se permite', TG_OP
        USING ERRCODE = '55000';
END
$$;

CREATE OR REPLACE FUNCTION bot_sombra_cursor_avanza()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.hasta >= OLD.hasta
       AND (NEW.candidata, NEW.indice, NEW.definicion, NEW.desde) IS NOT DISTINCT FROM
           (OLD.candidata, OLD.indice, OLD.definicion, OLD.desde) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'bot_sombra_candidata: solo avanza su cursor; % no se permite', TG_OP
        USING ERRCODE = '55000';
END
$$;

SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_sombra_solo_resuelve BEFORE UPDATE OR DELETE ON bot_sombra
    FOR EACH ROW EXECUTE FUNCTION bot_sombra_solo_resuelve()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_sombra_sin_truncate BEFORE TRUNCATE ON bot_sombra
    FOR EACH STATEMENT EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_sombra_candidata_avanza BEFORE UPDATE OR DELETE ON bot_sombra_candidata
    FOR EACH ROW EXECUTE FUNCTION bot_sombra_cursor_avanza()$ddl$);
SELECT esquema_ddl($ddl$CREATE OR REPLACE TRIGGER bot_sombra_candidata_sin_truncate BEFORE TRUNCATE ON bot_sombra_candidata
    FOR EACH STATEMENT EXECUTE FUNCTION bot_rechaza_mutacion()$ddl$);

-- Los permisos del bot los da el despliegue (lo aplica `coinalyze`, dueno de las tres): el operador ya no entra al
-- nodo. SOLO si existe el rol: sin el (la CI, una base nueva) no hace nada. Ni DELETE, ni otras tablas, ni el rol.
-- Leer por el padre particionado no pide permiso en las particiones. K119 lo comprueba en 140.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'coinalyze-ai') THEN
        GRANT SELECT ON orderflow_cinta TO "coinalyze-ai";
        GRANT SELECT, INSERT, UPDATE ON bot_sombra, bot_sombra_candidata TO "coinalyze-ai";
        -- VIG-1: lo que leen el vigia y /estado para decir que una fuente informativa calla (app/bot/informativas.py).
        -- Sin esto no avisan de ninguna: las cuatro son de solo lectura para el bot, y K119 no las mira.
        GRANT SELECT ON pipeline_heartbeat, orderflow_cobertura, libro_cobertura, derivados_vivo TO "coinalyze-ai";
    END IF;
END
$$;

COMMIT;


-- =========================================================================================
-- CINTA R1 (V-02) · la poda del borde por tramos. Bloque ADITIVO: una funcion nueva; apply_temporal_retention queda
-- como estaba, pero la aplicacion ya no la llama. app/partitioning.py tira primero las particiones enteras caducadas
-- (drop_expired_temporal_partitions, en su transaccion) y recorta despues la del borde con esta funcion, un tramo de
-- bloques de heap por transaccion. La sentencia unica era la causa: el DELETE del borde de orderflow_cinta agotaba el
-- tiempo y su ROLLBACK deshacia tambien el DROP (140, 11-22/11-23: ni una particion tirada en 48 h).
-- =========================================================================================
BEGIN;

CREATE OR REPLACE FUNCTION podar_temporal_tramo(
    parent_name text,
    hija text,
    cutoff timestamptz,
    desde bigint,
    bloques integer
)
RETURNS bigint
LANGUAGE plpgsql
AS $$
DECLARE
    schema_name text := current_schema();
    borradas bigint;
BEGIN
    -- El portero de la lista es el de drop_expired_temporal_partitions: rechaza la madre que no gestiona y con
    -- -infinity no tira nada. Toma ademas el mismo cerrojo de retencion de la madre hasta el final del tramo.
    PERFORM drop_expired_temporal_partitions(parent_name, '-infinity');
    IF desde < 0 OR bloques <= 0 THEN
        RAISE EXCEPTION 'tramo invalido: desde %, bloques %', desde, bloques;
    END IF;
    IF hija !~ ('^' || parent_name || '_p[0-9]{8}$') OR NOT EXISTS (
        SELECT 1 FROM pg_inherits
         WHERE inhrelid = to_regclass(format('%I.%I', schema_name, hija))
           AND inhparent = to_regclass(format('%I.%I', schema_name, parent_name))
    ) THEN
        RAISE EXCEPTION '% is not a daily partition of %', hija, parent_name;
    END IF;
    EXECUTE format('DELETE FROM %I.%I WHERE ctid >= $1 AND ctid < $2 AND ts < $3', schema_name, hija)
        USING format('(%s,0)', desde)::tid, format('(%s,0)', desde + bloques)::tid, cutoff;
    GET DIAGNOSTICS borradas = ROW_COUNT;
    RETURN borradas;
END
$$;

-- T20 >>>
-- T20 · uso de las rutas MARCADAS (app/rutas_marcadas.py): llamadas por (ruta, dia UTC, clase de cliente), volcado
-- desde la memoria de cada proceso de la API como mucho una vez por minuto con un UPSERT que SUMA. Sin IP, sin
-- cabeceras, sin nada del cliente salvo su clase. Como mucho 8 rutas x 3 clases = 24 filas por dia: sin particiones
-- y sin poda, como ratio_posiciones_grandes (T41 PR-4).
CREATE TABLE IF NOT EXISTS rutas_marcadas_uso (
    ruta text NOT NULL,
    dia date NOT NULL,
    clase text NOT NULL CHECK (clase IN ('sonda', 'navegador', 'otro')),
    llamadas bigint NOT NULL CHECK (llamadas >= 1),
    primera_ts timestamptz NOT NULL,
    ultima_ts timestamptz NOT NULL CHECK (ultima_ts >= primera_ts),
    PRIMARY KEY (ruta, dia, clase)
);
-- <<< T20

-- T56B >>>
-- T56-B · la correlacion de cada dia UTC entre los perpetuos de BTC, ETH y SOL: de los retornos de 5 min que tienen las dos
-- (n, de 288), con la pendiente de b contra a (beta). corr y beta NULL: una de las dos no se movio. Sale entera de ohlcv y se
-- puede rehacer; esta porque sacar 365 dias de las velas en cada peticion cuesta 0,7 s. La escribe app/correlacion_pasada.py
-- (coinalyze-daily): los dias cerrados que faltan o estan cortos; solo crece n. 3 filas por dia, retencion de 400 dias
-- (RETENCION_DIAS de app/datos/correlacion_dia.py).
CREATE TABLE IF NOT EXISTS correlacion_dia (
    dia date NOT NULL,
    a text NOT NULL,
    b text NOT NULL,
    corr double precision CHECK (corr BETWEEN -1 AND 1),
    beta double precision CHECK (finite_float8(beta)),
    n smallint NOT NULL CHECK (n BETWEEN 1 AND 288),
    escrita_en timestamptz NOT NULL,
    PRIMARY KEY (dia, a, b),
    CONSTRAINT correlacion_dia_par_check CHECK ((a, b) IN (('BTC', 'ETH'), ('BTC', 'SOL'), ('ETH', 'SOL'))),
    CONSTRAINT correlacion_dia_cerrado_check CHECK (escrita_en >= (dia + 1)::timestamp AT TIME ZONE 'UTC')
);
-- <<< T56B

-- LREP >>>
-- LREP (L1-M1, L1-M2, L74) · cada cifra de los resumenes diarios que se cambio A MANO con tools/archivo/repara_diario.py:
-- el valor que habia, el que se puso y de donde salio, escritos en la MISMA transaccion que el cambio y antes que el.
-- Es la copia con la que se deshace un lote y la marca de origen: una cifra con linea aqui y deshecha_en NULL es
-- RECONSTRUIDA (mientras siga valiendo valor_nuevo); sin linea, medida por el job diario. Los valores van en texto
-- porque las columnas son de tipos distintos; el de un double es el mas corto que vuelve al mismo bit. Unas 2000
-- filas en total: sin particiones y sin poda.
CREATE TABLE IF NOT EXISTS reparacion_diaria (
    lote bigint NOT NULL CHECK (lote > 0),
    tabla text NOT NULL CHECK (tabla IN ('daily_session_agg','open_interest_daily','open_interest','oi_bybit')),
    clave text NOT NULL,
    columna text NOT NULL,
    valor_viejo text,
    valor_nuevo text NOT NULL,
    fuente text NOT NULL CHECK (fuente <> ''),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    escrita_en timestamptz NOT NULL DEFAULT now(),
    deshecha_en timestamptz CHECK (deshecha_en >= escrita_en),
    PRIMARY KEY (lote, tabla, clave, columna)
);
-- L63-OI: tambien las barras de 5 min que repone tools/archivo/repone_oi.py. Ahi la clave es symbol/bucket en UTC y
-- valor_viejo es NULL (la fila no existia); fuente dice «aproximado» en apertura, maximo y minimo. La tabla nacio con dos
-- nombres en su CHECK: se cambia por el de arriba, que admite todo lo que admitia.
SELECT esquema_ddl($ddl$ALTER TABLE reparacion_diaria ADD CONSTRAINT reparacion_diaria_tabla_check
    CHECK (tabla IN ('daily_session_agg','open_interest_daily','open_interest','oi_bybit'))$ddl$);
-- <<< LREP

COMMIT;


-- ROL LECTURA >>>
-- =========================================================================================
-- F1 X2 · EL ROL DE LECTURA DEL ARNES (coinalyze_ro). Bloque ADITIVO e idempotente; va el ULTIMO del fichero para ver
-- todas las tablas. La frontera es el privilegio, no `default_transaction_read_only` (un SET la quita): el rol lee y
-- nada mas. Lo crea el dueno en 140 (deploy/140/roles.sql); SOLO si existe, como la guarda de "coinalyze-ai" de
-- arriba: en la CI y en una base nueva no hace nada.
--   · SELECT tabla a tabla (padres, hojas, vistas) del esquema MENOS la lista privada: los checks leen hojas
--     directamente (K01b), no basta el padre. Solo donde falta: aplicarlo otra vez no toca el catalogo.
--   · La LISTA PRIVADA vive aqui y solo aqui (P5): de esas tablas el rol lee las columnas que cita algun check
--     (K117-bot.py:147,209,217-218,261) mas la de tiempo. `count(*)` funciona; `detalle`, `pnl_usd`, precios y
--     cantidades no. Cambiar la lista = cambiar este jsonb; la columna que sale se revoca en el siguiente despliegue.
--   · ALTER DEFAULT PRIVILEGES: las particiones que la aplicacion crea en marcha (las crea el mismo rol que aplica
--     este fichero, PG_USER de deploy-coinalyze) nacen legibles.
-- `coinalyze.rol_lectura` solo lo cambian las pruebas (tests/test_rol_lectura.py), para no pisar un rol de todo el
-- cluster; el despliegue no lo pone.
-- =========================================================================================
DO $$
DECLARE
    rol text := coalesce(nullif(current_setting('coinalyze.rol_lectura', true), ''), 'coinalyze_ro');
    esquema text := current_schema();
    privada jsonb := '{
        "bot_evento":     ["ts", "tipo", "symbol", "minuto", "lado", "clase"],
        "bot_llamada":    ["ts", "coste_usd", "tope_usd"],
        "bot_operacion":  ["ts"],
        "bot_evaluacion": ["ts"],
        "bot_crudo":      ["ts"]
    }';
    t record;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = rol) THEN
        RETURN;
    END IF;
    IF NOT has_schema_privilege(rol, esquema, 'USAGE') THEN
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', esquema, rol);
    END IF;
    FOR t IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = esquema AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND NOT privada ? c.relname
               AND NOT has_table_privilege(rol, c.oid, 'SELECT') LOOP
        EXECUTE format('GRANT SELECT ON %I.%I TO %I', esquema, t.relname, rol);
    END LOOP;
    -- Privada: si lo legible no es EXACTAMENTE la lista, REVOKE (se lleva tambien las columnas) y GRANT de la lista.
    FOR t IN SELECT c.oid, c.relname, ARRAY(SELECT jsonb_array_elements_text(privada -> c.relname)) AS lista
             FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = esquema AND privada ? c.relname LOOP
        IF has_table_privilege(rol, t.oid, 'SELECT') OR EXISTS (
               SELECT 1 FROM pg_attribute a WHERE a.attrelid = t.oid AND a.attnum > 0 AND NOT a.attisdropped
                  AND has_column_privilege(rol, t.oid, a.attnum, 'SELECT') <> (a.attname = ANY (t.lista))) THEN
            EXECUTE format('REVOKE SELECT ON %I.%I FROM %I', esquema, t.relname, rol);
            EXECUTE format('GRANT SELECT (%s) ON %I.%I TO %I',
                           (SELECT string_agg(quote_ident(x), ', ') FROM unnest(t.lista) x), esquema, t.relname, rol);
        END IF;
    END LOOP;
    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT SELECT ON TABLES TO %I', esquema, rol);
END
$$;
-- <<< ROL LECTURA
