# Derivados de la historia publica (T42) · esquema y unidades

Salida: `/datos/derivados/v2/<tabla>/bolsa=<binance|bybit|okx>/mercado=<perpetuo|spot>/simbolo=<BTC|ETH|SOL>/mes=AAAA-MM/datos.parquet`
(leer con `read_parquet('.../*/*/*/*/*.parquet', hive_partitioning = 1)`). Todo instante es UTC. «USD» es USDT
(los seis mercados cotizan contra USDT). Codigo: `investigacion/historia/` (fuentes, verificar, derivar, informe, corre.sh).

## Reglas comunes

- `ts` = inicio del intervalo; `conocido_ts` = `ts` + duracion. Todo valor de la fila se conocia ya en `conocido_ts`.
- `cobertura` (1 min: 0/1; 1 h: fraccion de minutos): 1 si el minuto cae en la ventana de un fichero que paso la
  verificacion (tamano y sha256, `_control/verificacion.tsv`) **y ese fichero lo trae** (ver «Defectos de la fuente»).
  Con 0 TODO lo de operaciones es nulo (hueco); `grandes` no trae nada de ese minuto, ni `histograma` de esa hora.
- Que un dia es bueno lo dice `_control/dias_no_validos.tsv` (contraste.py, contra las velas de la bolsa), no `cobertura`.
- **`histograma` y `grandes` no dicen por si solas lo que les falta** (no tienen `cobertura`). Quien las lea:
  1. quita los meses de `_control/meses_sin_dato.tsv` (serie, mes, horas completas y horas). Ahi no hay ni una fila, y eso es
     «sin dato», no «cero operaciones»: el mes tenia menos del 90 % de sus horas completas y lo que quedaba eran sus minutos
     tranquilos, una muestra sesgada (media de 54 mil USD por minuto frente a 91 mil del mes entero en Bybit spot ETH 2023-06).
     Un percentil de 7 dias que toque uno de esos meses no se calcula. En codigo: `derivar.meses_sin_dato(<cinta>)`;
  2. en los demas meses, cuenta las horas que hay de verdad: las de `velas_1h` con `cobertura` = 1. Las otras faltan en
     `histograma`, y `grandes` no trae nada de los minutos con `cobertura` 0.
- Cero no es hueco: minuto cubierto sin operaciones = volumenes 0 y `n_operaciones` 0; precios nulos (no hubo precio).
  Nada se rellena con cero ni con el valor anterior.
- En 1 h las cifras de operaciones solo salen si los 60 minutos estan cubiertos (`cobertura` = 1); si no, nulas.
  compra/venta de 1 h: nulas si algun minuto de la hora tiene lado nulo (volumen y n si salen).
- Ausente es NULL en todas las tablas, nunca NaN.
- La serie empieza en el minuto de su primera operacion; antes no hay filas (hasta 2026-12 empezaba en la ventana de
  su primer fichero: SOL de Binance salia cubierto a 0 dias antes de cotizar). Corte publico: 2026-11-13 00:00Z (excluido).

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

## precio_vela (aparte: no es cinta)

`precio_vela/datos.parquet`, un solo fichero: `bolsa`, `mercado`, `simbolo`, `ts`, `apertura`, `maximo`, `minimo`, `cierre`
y `fuente`. Es el precio que publica la vela de 1 min de la bolsa para los minutos con `cobertura` 0 de Binance y Bybit, para
que un estudio de toques no pierda la ventana entera. No se mezcla con la cinta: esos minutos siguen sin precio ni volumen
en `velas_1m`, y aqui no hay volumen porque no lo hay bueno. `fuente` acaba en `_sin_operaciones` si la vela dice que no hubo
volumen: su precio es el ultimo anterior, repetido. Un minuto que la bolsa no publica no tiene fila; cuantos son, por serie y
mes, en `_control/precio_vela.tsv`. Los de OKX no estan.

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

## Defectos de la fuente y que se hace con cada uno

Un fichero con su sha256 correcto puede venir mal. Se arregla al derivar (fuentes.py, derivar.py), nunca sobre el Parquet:

| causa | como se sabe | que se hace |
|---|---|---|
| ids repetidos (Binance 2022-09-11..13; spot BTC 2026-02-11; OKX sueltos) | el id ya se leyo en ese fichero | cuenta la primera aparicion. «Id que baja» no es repetido: SOL 2023-11 y 2023-12 traen dos tramos intercalados |
| el mensual de Binance no trae un dia, o solo un trozo (corta en 20.000.000 de filas) | salto en los ids | el dia sale como `hueco_con_vela` y falla hasta que manda el fichero diario (`--complemento`); lo que tampoco trae ese se queda sin dato |
| faltan operaciones y no las trae nadie | salto en los ids (Binance y OKX los dan seguidos), o la vela tiene volumen y la cinta ni una operacion | minutos de dentro: `cobertura` 0. Los del borde valen si a su vela no le falta mas del 0,5 % |
| faltan operaciones sueltas (Bybit perpetuo 2021-10..12, Bybit spot 2023-02..10) | el dia sigue corto frente a la vela de 1 min o a la de 1 h (tiene que pasar las dos) | `cobertura` 0 en los minutos que no casan con su vela de 1 min |
| unidad del tamano de OKX (2022-07-22 viene en moneda base) | mediana horaria de vela / tamano, fichero a fichero | el factor que se prueba; si no casa ninguno, el fichero no entra |
| tamanos x100 (SOL de Binance, 2025-07-16) | mismas operaciones que la vela y 100 veces el volumen | se divide el tramo de ids (`TAMANOS_CON_FACTOR`); si la vela no lo confirma, `cobertura` 0 |
| OI <= 0 | es imposible | nulo. En Bybit, tambien las lecturas de los 30 min siguientes que se separan mas de un 10 % del ultimo OI valido |
| OI de Binance que oscila entre dos niveles (ETH 2026-10-15; BTC 2021-05-22) | rupturas (lectura <= 0, o salto de mas de un 10 % entre lecturas buenas) a 60 min o menos una de otra, con un salto y ademas un cero o un salto de vuelta | nulo todo el episodio, de la primera ruptura a la ultima; la lectura en la que cae el ultimo salto se queda. Un salto en un solo sentido es del mercado y se queda |

`_hecho/*.json` dice que se hizo en cada mes: `duplicados`, `repetidos_dia`, `unidad`, `saltos_de_id`, `minutos_sin_dato`,
`oi_no_positivo`, `oi_parcial`.

La vela tambien falla (minutos a 0 con operaciones seguidas en la cinta): esos dias salen en `dias_no_validos.tsv` con
`culpable` = `vela` y no se tocan. En OKX, cuya vela no dice cuantas operaciones hay, solo si el exceso no pasa del 1 %. A la
vela de 1 min del perpetuo de Bybit le falta entre un 0,5 y un 1,7 % en 82 dias de 2021-02 a 2021-04 (BTC y ETH), y la de 1 h
casa: ahi la mala es la de 1 min. `dias_por_minuto.tsv` = dias de OKX y Bybit que piden la vela de 1 min (`velas.py --minutos`). `sin_comparar`: la bolsa no publica vela de ese dia (Bybit ETH antes de 2021-03-10
y SOL antes de 2021-10-15).
