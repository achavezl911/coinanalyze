# Diseño: qué cambia en «quién empuja» después de repetirlo

Esta repetición **no pide ninguna ruta, tabla ni captura nueva**. Vale el diseño de `../tfluc/DISENO.md`, apartado 2 (ruta `GET /api/flujo/empuje`, tabla `empuje_hora`); aquí está solo lo que hay que cambiarle. Las líneas citadas son
de este árbol (base `ffa48067`). Nada va a producción hasta pasar la puerta de 72 horas.

## 1. Lo que enseñó la cinta

Faltaban operaciones de una bolsa y el minuto se daba por completo. Nadie lo vio porque la fila existía. En vivo puede pasar lo mismo:

- `orderflow_minuto_hecha` (`sql/schema.sql`, bloque N1) marca la hora por moneda, **no por mercado**. Si uno de los seis (Binance, Bybit y OKX, en futuros y en spot) no manda nada en un minuto, no hay fila suya y la marca de la hora no lo dice.
- `app/flujo_neto.py:19-31` suma lo que haya de cada mercado en las horas marcadas. En un reparto entre futuros y spot, que falte uno mueve el resultado hacia el otro lado.

**Regla para la ruta:** un minuto cuenta solo si los seis mercados tienen dato probado en ese minuto. «Sin fila» no se lee como «sin operaciones»: si `data_gap` (`sql/schema.sql`) tiene un hueco abierto ahí para ese mercado, el minuto es «sin dato».
Con menos de 54 de 60 minutos, la hora entera es «sin dato» (es la regla medida).

## 2. Contrato de la ruta: lo que cambia

| Campo | Antes | Ahora |
|---|---|---|
| `faltan` | lista de mercados | lista de `{mercado, minutos}`: cuál falta y cuántos minutos |
| `normal_futuros_pct` | un número fijo | sale de `empuje_hora`, con su `n` y sus fechas; vacío si hay menos de 30 días |
| `version` | `empuje-v1` | `empuje-v2`: misma cuenta, valores normales de la cinta reparada |

Lo normal en una hora con movimiento (parte de futuros; mitad de las horas por debajo y mitad por encima, y entre paréntesis de 10 a 90 de cada 100):

| Moneda | 2023 | 2024 a jun 2025 | Cuál enseñar |
|---|---|---|---|
| BTC | 68 (50-83), n 2.336 horas | 72 (55-86), n 6.595 | 2024 a jun 2025 |
| ETH | 78 (66-90), n 1.807 | 73 (57-88), n 6.702 | 2024 a jun 2025: 2023 se quedó con menos de la mitad de sus horas |
| SOL | 80 (66-93), n 4.323 | 73 (54-89), n 7.044 | 2024 a jun 2025 |

## 3. Textos, con su duda

| Estado | Texto |
|---|---|
| `futuros` | «En la última hora empujó sobre todo futuros: 88 %, spot 12 % (estimado). Lo normal en BTC es 72 % (de 55 a 86). Explica lo pasado, no lo que viene.» |
| `spot` | «En la última hora empujó sobre todo spot: 72 %, futuros 28 % (estimado). Pasa en menos de 1 de cada 100 horas. Explica lo pasado, no lo que viene.» |
| `no se distingue` | «No se distingue quién empuja: las dos cuentas no coinciden.» |
| `sin empuje` | «El precio casi no se movió en la última hora: no hay empuje que repartir.» |
| `sin dato` | «Falta dato: Bybit spot no mandó 14 de los 60 minutos. No se reparte.» |

- **No se escribe** «el largo se apoya en spot» salvo con el estado `spot`: en 2.755 subidas de 4 horas se sostuvo en 11.
- **No se enseña** el impacto por dólar de SOL: según se cuente o no una sola vela, un dólar de futuros mueve 24 veces lo que uno de spot, o 9.
- **ETH a 4 horas y a 1 día** se enseña con datos de 2024 en adelante, o no se enseña.
- Sin aviso al móvil y sin flecha de compra o venta.

## 4. Coste en vivo

El de la primera medición, porque la cuenta es la misma: 4 a 7 ms por moneda y lectura, con los impactos recalculados una vez por hora. Comprobar los minutos por mercado es una lectura más sobre las mismas filas: no se ha medido y su
tope está en el criterio del PR 1. `empuje_hora`: 72 filas al día.

## 5. Capturas

Ninguna nueva por esta tarea. Lo que se pierde cada día sigue siendo lo del libro (`../tfluc/DISENO.md`, apartado 1: capturas A y B, unos 21 y 4 MB al día) y no depende de esta repetición: conviene empezarlas ya.

## 6. Plan de PR

| PR | Tamaño | Qué | Hecho cuando (medible) |
|---|---|---|---|
| 1 | M | Ruta y tabla del plan anterior (su PR 4), con la regla del minuto por mercado y `faltan` con minutos | en 30 días, estado igual al de `../tfluc/scripts/empuje.py` en el 100 % de las horas; quitar 7 minutos de UN solo mercado da `sin dato` y lo nombra; quitar 6 no; p95 < 50 ms |
| 2 | S | Lo normal sale de `empuje_hora` y no de un número escrito en el código | una prueba cambia la tabla y cambia el texto; con menos de 30 días el campo sale vacío y el texto no lo nombra |
| 3 | S | Preparar la lectura del 2027-09-24: prueba de `tfluc` con 34 celdas, envoltorio con el hash nuevo, y decidir por escrito qué se hace con un mes de una sola vela y con el interés abierto de los minutos sin dato | las pruebas de `tfluc` en verde; el ensayo del envoltorio pasa con las 34; la regla está escrita ANTES de esa fecha |

El PR 3 es el único con fecha: si no se hace antes, un solo mes con huecos puede dejar vacía una celda y la lectura se gasta sin respuesta. Las pantallas van las últimas y solo leen la ruta.
