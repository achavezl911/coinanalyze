# Derivados de la historia publica (T42) · esquema y unidades

Salida: `/datos/derivados/v2/<tabla>/bolsa=<binance|bybit|okx>/mercado=<perpetuo|spot>/simbolo=<BTC|ETH|SOL>/mes=AAAA-MM/datos.parquet`
(leer con `read_parquet('.../*/*/*/*/*.parquet', hive_partitioning = 1)`). Todo instante es UTC. «USD» es USDT
(los seis mercados cotizan contra USDT). Codigo: `investigacion/historia/` (fuentes, verificar, derivar, informe, corre.sh).

## Reglas comunes

- `ts` = inicio del intervalo; `conocido_ts` = `ts` + duracion. Todo valor de la fila se conocia ya en `conocido_ts`.
- `cobertura` (1 min: 0/1; 1 h: fraccion de minutos): 1 si el minuto cae en la ventana de un fichero que paso la
  verificacion (tamano y sha256, `_control/verificacion.tsv`). Con 0 TODO lo de operaciones es nulo (hueco).
- Cero no es hueco: minuto cubierto sin operaciones = volumenes 0 y `n_operaciones` 0; precios nulos (no hubo precio).
  Nada se rellena con cero ni con el valor anterior.
- En 1 h las cifras de operaciones solo salen si los 60 minutos estan cubiertos (`cobertura` = 1); si no, nulas.
  compra/venta de 1 h: nulas si algun minuto de la hora tiene lado nulo (volumen y n si salen).
- Ausente es NULL en todas las tablas, nunca NaN.
- La serie empieza en la ventana de su primer fichero; antes no hay filas. Corte publico: 2026-11-13 00:00Z (excluido).

## velas_1m y velas_1h

| columna | unidad |
|---|---|
| apertura, maximo, minimo, cierre | USDT por unidad base; primera/ultima operacion en orden de tiempo (empates: orden del fichero) |
| volumen_base, compra_base, venta_base | moneda base (BTC, ETH, SOL). compra/venta = lado AGRESOR |
| volumen_usd, compra_usd, venta_usd | USDT = suma de precio x tamano base de cada operacion |
| n_operaciones | filas de la fuente (Binance: aggTrades; Bybit y OKX: ejecuciones) |
| n_partes | Binance: operaciones dentro de los aggTrades (last_trade_id - first_trade_id + 1); resto = n_operaciones |
| oi_base, oi_usd, oi_ts | OI en base y USD (Binance metrics `sum_open_interest[_value]`; Bybit `openInterest`, sin USD). `oi_ts` = marca de la fuente, tomada como inicio del cubo de 5 min: va en la fila del minuto en que cierra (oi_ts + 5 min = conocido_ts). Solo perpetuos de Binance (2020-09..) y Bybit (2020-07..); nulo donde no hay dato |
| funding_tasa, funding_ts | tasa por periodo de pago (fraccion, no %); `funding_ts` = instante del pago; va en la fila del minuto que cierra en el pago o despues |
| liq_largos_usd, liq_cortos_usd, n_liq, cobertura_liq | liquidaciones publicas SOLO del dia 1 de cada mes (Binance y Bybit perpetuo). Orden forzada de venta = largo liquidado. Fuera de esos dias: nulo y cobertura_liq 0 |

Lado agresor: Binance `is_buyer_maker = true` es VENTA agresiva; Bybit `side` Buy/Sell y OKX `side` buy/sell son el lado
del tomador. Nulo si la fuente no lo dice (ver OKX abajo).

## grandes (C4) e histograma

- `grandes`: `tipo` = `ejecucion` (una fila de la fuente; en Binance un aggTrade, que ya junta las partes de una orden
  agresora al mismo precio) o `grupo_1ms` (todas las filas del mismo lado y el mismo milisegundo), con valor >= 50.000 USDT.
  `ts_ms` (ms UTC), `lado` (compra/venta agresora; NULO en las ejecuciones sin lado, p. ej. OKX swap 2021-10),
  `base`, `usd`, `partes` (operaciones sumadas, como n_partes). Los grupos de 1 ms son solo de lado conocido: las
  ejecuciones de lado nulo no forman grupo ni entran en el histograma.
- `histograma`: por hora (`ts`), `tipo`, `lado` y `cubo` = floor(20 x log10(usd)): `n` y `usd`, con bordes `usd_desde`,
  `usd_hasta` (~12 % de ancho). Para un percentil de 7 dias: sumar `n` por cubo en las 168 horas y acumular.
- Bybit perpetuo 2021-12-07..2022-12-20 tiene el tiempo en SEGUNDOS ENTEROS: sin grupos de 1 ms (solo ejecuciones).

## Fuentes, unidades y cambios de formato (primer fichero afectado)

| serie | fichero | tiempo | tamano | cambios |
|---|---|---|---|---|
| Binance perpetuo | aggTrades mensual (diario 2026-11-01..12), ventana = mes/dia UTC | ms | base | cabecera presente en unos meses y no en otros (primera con cabecera: BTCUSDT-aggTrades-2020-03.zip); se detecta por fichero. Booleanos `true/false` |
| Binance spot | igual, 8 columnas (+ is_best_match) | ms; **us desde \*-aggTrades-2025-01.zip** (las tres) | base | booleanos `True/False`; sin cabecera |
| Bybit perpetuo | csv.gz diario, ventana dia UTC | s con 4 decimales; **s enteros** de \*2021-12-07 a \*2022-12-20 (BTC, ETH, SOL) | `size` = `homeNotional` base | 2020-21 en orden DESCENDENTE; columna RPI desde \*2025-04-03 |
| Bybit spot | csv.gz diario | ms | base (`volume`) | `id` reinicia cada dia; columna rpi desde \*_2025-03-13 |
| OKX perpetuo (swap) | zip diario, **ventana 16:00Z del dia anterior a 16:00Z** (UTC+8) | ms | **CONTRATOS**: x 0,01 BTC, 0,1 ETH, 1 SOL (`/api/v5/public/instruments`, leido 2026-10-17, app/orderflow.py:420; confirmado: volumen base publico = produccion, ratio 1,000000 el 11-10..11-12) | **2021-10-01..10-31: cada operacion dos veces (BUY y SELL, mismo id): lado nulo, se cuenta una vez**; side en MAYUSCULAS hasta 2022-07-25 y en tramos de 2022-09/12; columna source desde \*2025-11-01 |
| OKX spot | igual | ms | base | side en mayusculas por tramos como el swap; source desde \*2025-11-01 |

Unidad de tiempo: se decide valor a valor por magnitud (< 1e11 s, < 1e14 ms, si no us). Las operaciones fuera de la
ventana de su fichero no se cuentan (`fuera_de_ventana` en `_hecho/*.json`), para no duplicar las de un fichero vecino.
