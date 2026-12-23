# DISENO · qué cambia en lo ya diseñado después de repetir las cuentas

Ninguna clase cambió, así que los diseños de cada estudio siguen valiendo tal cual: `tbalc/DISENO.md` y `tbalc/BALLENA.md` (T48, T49, D1), `tdisc/DISENO.md` sección 4 (T52) y
`tctxc/DISENO.md` (T54, T56). Aquí solo va lo que la repetición enseñó: cómo se comporta cada pieza cuando a una bolsa le falta el dato. Las líneas citadas son de `origin/main` 19ca909a.

## 1 · Rutas y contratos que ganan un campo
| Pieza | Ya existe | Qué se añade | Por qué |
|---|---|---|---|
| Umbral de orden grande (D-1 de `BALLENA.md`) | `app/orderflow.py:1804` `recalcula_umbrales`; con menos de 7 días completos deja el anterior (`pocos_dias`) | en la respuesta: `dias_validos`, `bolsas_que_faltan`, `vigente_desde` y `motivo` | hoy un umbral viejo y uno recién calculado se ven igual |
| Día completo | `sql/schema.sql:3537` `orderflow_tamano_hecha`, una fila por moneda y día; `juzga_dia` (`app/orderflow.py:1603`) ya juzga cada bolsa por separado | en la clave, nada; en la respuesta, la bolsa que hizo perder el día | una bolsa callada 24 h ya hace que el día no cuente: a ninguna le puede faltar más del 10 % (la auditoría lo probó con las nueve, una a una). Lo que falta es decir cuál: hoy el motivo solo queda en el log |
| Aviso de ballena (T52) | `tdisc/DISENO.md` sección 4 | estado `calentando`, con la fecha en que vuelve | tras un hueco hacen falta 7 días para el corte y 15 más para la desviación: 22 en total, no 7 |
| Cambio de posiciones abiertas (T54, T56) | `tctxc/DISENO.md` 1.3, `cambio_oi_pct` con `motivo` | `conocido_ts` de la fila usada | la etiqueta de Binance se movió 5 minutos en julio de 2026: la hora buena es la del cierre de la fila |
| Suma de tres bolsas | ninguna ruta la sirve | si algún día se sirve: `bolsas` con las que entran; si falta una, `null` | en junio de 2023 la mitad de los minutos de spot de ETH se sumaban como completos sin dato de Bybit |

## 2 · Tablas
Ninguna nueva, y la clave de `orderflow_tamano_hecha` no cambia. El único cambio posible es una columna `bolsas_que_faltan text[]` que guarde lo que hoy solo queda en el log; es de D-1.

## 3 · Capturas
De esta repetición no sale ninguna captura nueva. Siguen pidiéndose las dos de `tbalc/DISENO.md` sección 4, y **la que debe empezar ya es CAP-1**, porque lo que no se guarda se pierde:
- CAP-1: monedas añadidas y retiradas del libro por minuto, bolsa y moneda, cerca del precio. 38.880 filas y de 6,0 a 7,3 MB al día con índice.
- CAP-2: qué bolsa calla, minuto a minuto. Peso despreciable. Es justo lo que habría evitado leer un hueco como un cero.

## 4 · Textos, con su palabra de duda
| Cuándo | Texto |
|---|---|
| Falta una bolsa en la suma | «Falta Bybit en este periodo. Lo que se ve puede ser menos de lo que hubo.» |
| Umbral que no se pudo renovar | «Tamaño de orden grande calculado hace N días: faltan datos para renovarlo.» |
| Aviso de ballena tras un hueco | «Sin dato de ballena en SOL hasta el 23 de julio, aproximadamente. No quiere decir que no haya.» |
| Mapa con minutos perdidos | «Sin dato entre las 14:00 y las 16:00. La zona rayada no es una zona fría.» |

## 5 · Coste de calcularlo en vivo
Nada de lo añadido recalcula: son campos que ya se conocen al escribir la fila. La cuenta del umbral diario y del aviso es la de los diseños de origen. En la réplica de `t52a` la lista de avisos sale de una lectura por moneda; su tiempo está en
`nuevas/nuevo/t52a/FRECUENCIA.tsv`, columna `segundos`, medido aquí con la máquina cargada, así que no sirve como promesa.

## 6 · Plan de PR
| PR | Talla | Qué | Hecho cuando |
|---|---|---|---|
| R2-1 | S | Un solo lector de `meses_sin_dato.tsv` para los estudios y sus `confirma.py` (sale de `scripts/rep2_meses.py`) | los `confirma.py` de TBAL, TDIS y TCTX lo llaman; una prueba con un mes inventado da «sin dato» y no 0 |
| R2-2 | S | Dentro de D-1: `dias_validos`, `bolsas_que_faltan`, `motivo` en la respuesta del umbral. El día ya se juzga por bolsa y eso no se toca | con una bolsa callada 24 h en una base de prueba, la respuesta la nombra (que el día no cuenta ya lo prueba `tests/test_orderflow_volumen.py`) |
| R2-3 | S | Dentro del PR del aviso de T52: estado `calentando` con fecha | con 30 días borrados en una base de prueba, no sale ningún aviso hasta el día 22 después del hueco, y el texto lleva la fecha |
| R2-4 | S | Dentro del PR de eventos: posiciones abiertas por la fila que cierra, con `conocido_ts` | cambiando la lectura siguiente por basura, la respuesta en T no se mueve |

Ninguno se adelanta a la puerta de 72 h. R2-1 no toca producción.

## 7 · Decisiones para el dueño
1. Decidido (operador, 2026-12-23): en la próxima corrida registrada D1 saca los meses 2021-12 a 2022-12 de futuros, en las tres bolsas y las tres monedas, porque Bybit no trae órdenes agrupadas del 2021-12-07 al 2022-12-20 y ese tramo suma solo dos bolsas. La auditoría lo midió aparte y no cambia ninguna clase; no se repite nada ahora ni cambia lo que se sirve hoy.
2. T39: repetirlo o no. Sus datos de 2020 a 2023 también se movieron; ninguna de sus cifras estaba cerca de la raya.
