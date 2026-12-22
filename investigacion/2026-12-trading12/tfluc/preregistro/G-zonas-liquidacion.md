# G · T58: zonas de liquidación estimadas

**Lo que se encontró al auditar, antes de medir.** Ninguna de las dos rutas estima nada hacia adelante: las dos cuentan liquidaciones YA EJECUTADAS por precio.
No hay apalancamiento supuesto, ni OI, ni funding. `app/scalp_logic.py:3783-3893` (`liquidation_map`: 180 min, cubos de 10 pb, los 12 mayores; su propia nota
dice «histórico, no proyección») y `app/rutas/scalp.py:386-456` (60 min, cubos de 10 pb, los 50 mayores). Se miden tal cual, y aparte UNA regla de estimación
escrita aquí de antemano, porque la propuesta del dueño (zonas a partir del OI) no existe en el código. No se retoca ninguna.

**Reglas**
- **GA** = `/api/liquidation-map`: en `T`, precio = último cierre de 1 min; cubo = precio x 10 pb; suma de USD liquidados en `[T−180 min, T)` por `round(p/cubo)`; los 12
  mayores. **GB** = `/api/scalp/liquidation-levels` con sus valores por omisión (60 min, 10 pb, 50).
- **GC** (estimación nueva, un solo juego de supuestos): cada 5 min en que el OI de Binance en contratos SUBE, el aumento se da por abierto al precio medio de esos 5
  min, un largo y un corto por contrato; apalancamientos 10, 25, 50 y 100 a partes iguales; margen de mantenimiento 0,5 %. Largo liquidado en `p·(1 − 1/L + 0,005)`,
  corto en `p·(1 + 1/L − 0,005)`. Si el OI BAJA, todo lo vivo se reduce en la misma proporción; lo que el precio ya tocó se borra; lo de más de 7 días caduca. Zona = la
  franja de 0,3 % con más contratos entre el 0,5 % y el 5 % de distancia: una arriba (cortos) y una abajo (largos). El funding NO reparte nada: cada contrato tiene un
  largo y un corto; dice quién paga, no cuántos hay. Un hueco del OI de más de 60 min vacía el mapa.

**Qué es acertar.** En las `H` = 4 h siguientes a `T` (24 h, secundaria), de todos los USD liquidados de verdad (Binance + Bybit), la parte cuyo precio cae DENTRO de las
zonas. Zonas cuyo centro está a menos de 10 pb del precio: fuera (se dice cuántas).
**Controles.** (1) *espejo*: las mismas zonas, misma anchura y distancia, al otro lado del precio. (2) *trasplante*: 20 juegos de zonas de otros `T'` al azar de la misma
moneda y tramo (a más de 24 h; primero los de igual número de zonas y luego los de volatilidad de 24 h más parecida: 20 al azar entre los 60 más próximos), con su
distancia en sigmas de las 24 h previas, puestos sobre el precio de `T`. Los dos se miden sobre el MISMO futuro que la zona real. Para dar por bueno un acierto tiene
que ganar a los DOS. Huecos de la captura propia: los tres dichos por el operador y todo rato de más de 60 min sin una sola liquidación en las tres monedas; el `T` cuya
ventana (pasado o futuro) toca un hueco no cuenta.
**Muestras.** `T` cada hora en punto. Día 1 de cada mes, dato público: ajuste 2020-2023, selección 2024-01..2025-06, `usado` después (T con 3 h de pasado y H de futuro
dentro del día). Captura propia 2026-11-09..12-21 sin sus huecos: `usado`. Bloque = día. El dato público de Binance da como mucho una orden por segundo: se
cuentan de menos y se dice.

**Familia G1 (6 por muestra).** GA, GB y GC contra cada control a 4 h: diferencia media de la parte acertada, en puntos, las tres monedas juntas.
**Potencia.** Con cada resultado se publica la diferencia mínima que se habría visto con 80 % de probabilidad (2,8 x error típico por bloques).
**Secundario (no decide).** Lo mismo a 24 h en la captura propia; de las zonas TOCADAS por el precio, cuántas tienen liquidaciones reales y cuántos USD, frente a las
trasplantadas también tocadas; efecto por moneda.

## Banco T58 (familia propia de 6; zonas GC salvo que se diga)
`T` cada 4 h desde 2020-10. Placebo = zona trasplantada de otro `T'` del mismo trimestre y moneda (misma distancia en sigmas de 24 h, misma anchura), sobre el mismo `T`,
a más de 0,3 % de la zona real; 5 por caso.
- **Q1.** Largo con objetivo en el borde cercano de la zona de cortos de arriba (y corto con la de largos de abajo), stop a la misma distancia, 24 h. d = neto con objetivo
  en la zona menos neto con objetivo en el placebo. Se publica también P(objetivo antes que stop).
- **Q2.** Exploratoria (sin contraste): zonas tocadas en la captura propia con y sin liquidaciones reales dentro en los 30 min de alrededor: OI, edad de la zona,
  apalancamiento que la forma, tamaño.
- **Q3.** Primer toque de la zona en 24 h: |cambio del precio| en los 60 min siguientes, en sigmas de M1 de 60 min, menos el del primer toque del placebo (moneda x
  trimestre).
- **Q4.** Zona tocada; el precio se aleja >= 0,5 sigmas de 24 h. P(vuelve a tocarla en las 24 h desde que se alejó) menos la misma cuenta en el placebo. Descriptivo:
  USD liquidados de verdad en el segundo barrido entre los del primero (captura propia).
- **Q5.** La medida de G1 para GC contra el trasplante a 4 h, una hipótesis por moneda (BTC, ETH, SOL), en la captura propia y en los días 1.
