# Preregistro A · Eventos (T54)

Escrito antes de calcular ningun resultado. Lo que no este aqui es EXPLORATORIO y no decide.

## Comun a todo el trabajo
- Rejilla de 1 minuto de Binance perpetuo (velas publicas), BTC, ETH y SOL. Un minuto sin operaciones no tiene precio (ausente, no 0).
- Muestras: ajuste 2020-01..2023-12, seleccion 2024-01..2025-06, tramo ya usado 2025-07..2026-12-15 (una sola lectura, solo
  de lo que pase ajuste y seleccion). Purga de 1 dia a cada lado del cambio de tramo.
- Remuestreo por bloques de mes natural (mas largos que cualquier horizonte), 10.000 replicas, semilla 32052, IC 95 % percentil, p
  bilateral centrada. n efectivo = min(n, varianza / error estandar del remuestreo al cuadrado). Holm al 5 % por familia, solo
  con celdas de n >= 30 en ajuste.
- Clase: DESCRIPTOR = pasa Holm en ajuste y repite signo en seleccion con IC que excluye 0. Si la seleccion tiene n < 30 se marca
  DESCRIPTOR* (seleccion sin calibrar: basta el signo, y se dice). n < 30 en ajuste = SIN CALIBRAR. Lo demas = RUIDO. CANDIDATA =
  ventaja neta (12,5 pb: 11 de comision, 1 de diferencial y 0,5 de deslizamiento, mas el funding cobrado o pagado en el camino)
  que pasa Holm en ajuste y en seleccion con el mismo signo.

## Eventos
CPI, NFP y PPI (08:30 de Nueva York), JOLTS (10:00), decision de la Fed (14:00; sin reuniones no programadas, canceladas ni votos por
escrito), vencimiento mensual y trimestral de opciones (ultimo viernes, 08:00 UTC; el trimestral en marzo, junio, septiembre y
diciembre, contado aparte). No estan en el calendario y contaminan el control: peticiones de paro (cada jueves), PCE, PIB, ventas
minoristas, actas y discursos de la Fed, vencimientos diarios y semanales. Eso ENCOGE el efecto medido, no lo infla.

## Control
Mismo dia de la semana y misma hora de Nueva York (UTC para los vencimientos), 1 a 8 semanas antes y despues (hasta 16 fechas), sin
ningun evento de la tabla dentro de la ventana medida. Un evento cuenta en una ventana solo si ningun OTRO evento de la tabla cae en ella.
Hacen falta 4 controles validos. Las ventanas [0, 60 min) de las 08:30 acaban justo antes de abrir la bolsa de EE. UU. (09:30); las mas
largas la contienen, igual que su control.

## A0 · Comprobacion del calendario (no es hipotesis)
Para CPI, NFP, PPI, JOLTS y Fed: volumen en USD de los minutos 0-4 partido por el volumen medio de los minutos -30..-6 (BTC). «Parece mal» =
esa razon queda por debajo de la mediana de sus controles Y la volatilidad de los minutos 0-4 tambien. Se informa cuantas, cuales, y
cuantas saldrian por azar si la fecha fuera cualquiera (la misma cuenta aplicada a las fechas de control, dejando una fuera).

## A1 · Volatilidad despues (familia Holm A1)
D = ln RV(evento) - media de ln RV(control), RV = raiz de la suma de cuadrados de rendimientos de 1 min. Ventanas [0,15), [0,60),
[0,240) y [0,1440) min. 7 tipos x 3 activos x 4 ventanas = 84 celdas; entran en Holm las de n >= 30 en ajuste. Hipotesis: D > 0.
Refuta: IC que incluye 0 o cambio de signo en seleccion.

## A2 · Volatilidad antes (familia Holm A2)
Lo mismo con [-1440,0), [-240,0), [-60,0) y [-15,0). Hipotesis: D < 0 (calma antes del dato). 84 celdas.

## A3 · Direccion despues (familia Holm A3, unica que puede dar CANDIDATA)
Aviso en t + 15 min, con el minuto 15 ya cerrado: signo del movimiento [0,15). Se entra al cierre conocido en t + 15 en el sentido del
movimiento y se sale en t + 60 min, t + 4 h o t + 24 h. Tipos CPI, NFP, Fed y vencimiento mensual x 3 activos x 3 salidas = 36. Contraste
bilateral del bruto; si el signo del ajuste es negativo, el lado que se juzga es el contrario. CANDIDATA exige neto > 0 con IC que
excluye 0 en ajuste y seleccion y Holm en ajuste. Control: la misma regla en las fechas de control.

## Descriptivo (sin contraste)
Movimiento absoluto |r| mediano, medio y percentil 90 a 15 min, 60 min, 4 h y 24 h, en evento y en control; cuanto dura la volatilidad de mas
por tramos (0-5, 5-15, 15-30, 30-60, 60-120, 120-240, 240-480, 480-1440 min); fraccion de subidas.

## Avisos y hora a la que existen
El calendario se conoce dias antes: el aviso «quedan N min» y la referencia historica (mediana de los eventos ANTERIORES del mismo tipo)
existen en t - N. La lectura de la reaccion existe en t + 15 min (cierre del minuto 15). Prueba de corte en tests/.
