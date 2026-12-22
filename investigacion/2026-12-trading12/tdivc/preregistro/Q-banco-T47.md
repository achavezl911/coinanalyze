# Banco de preguntas T47-Q1 a Q5 (familia de Holm propia: 5 hipotesis, una por pregunta)

Divergencia de referencia, fijada antes de medir: **F2 `perp` regular en velas de 1h** (la que lee el flujo). Las demas familias, descriptivas.
Sesiones (el dueno vive en la hora de Ciudad de Mexico, UTC-6): `madrugada` = 06:00-12:00Z de lunes a viernes; `finde` = sabado y domingo UTC;
`eeuu` = 09:30-16:00 de Nueva York de lunes a viernes; `resto` = lo demas.

- **Q1.** Fraccion de divergencias de BTC con la misma divergencia y el mismo lado en ETH o en SOL a +-1 vela. Control: las parejas de pivotes de BTC con el
  mismo patron de precio que NO divergen. Hipotesis: la diferencia de fracciones. Segunda lectura (descriptiva): `r` de BTC medido desde el cierre de la vela
  siguiente (cuando ya se sabe si va acompanada), acompanada contra sola.
- **Q2.** Neto (1:1, pb) de `solo_perp` en 1h menos el neto del control A. Se publican tambien `solo_spot` y `ambas`, y el neto a secas con su IC.
- **Q3.** Liquidaciones de largos en las 4 h siguientes al aviso (15m, para tener casos), en pb del volumen del perpetuo de Binance del mismo rato, MENOS la media de
  esa cifra en todas las velas de 15m de la misma moneda y sesion. Hipotesis: `madrugada` + `finde` menos `eeuu`. Captura propia 2026-11-09..12-15 sin sus huecos
  (Binance + Bybit); bloques de dia. Aparte, los dias 1 de mes publicos. Una ventana con hueco de captura no cuenta (nunca 0).
- **Q4.** Largos mecanicos abiertos cada 4 h (00, 04, ...Z) en las tres monedas, barreras 1:1 a sigma de 1 dia, 24 h de plazo. Si sale la divergencia bajista
  con el largo abierto: cerrar a la apertura del minuto siguiente contra seguir. d = neto(cerrar) - neto(seguir). Control: la misma d cerrando a la MISMA edad
  (en horas) en todos los largos vivos a esa edad sin aviso, misma moneda, trimestre y edad. Hipotesis: d(aviso) - d(control). Secundaria: 2:1.
- **Q5.** Subida = retorno de 4 h >= 1 sigma de 4 h, mirada cada hora, sin otra subida de la misma moneda en las 24 h previas. OI en contratos en esas 4 h: baja
  (cierre de cortos) o sube (posiciones nuevas). Tiempo hasta perder la mitad de la subida, censurado a 72 h. Hipotesis: diferencia de la media de
  ese tiempo topada a 72 h (OI baja menos OI sube), por estratos moneda x tercil del tamano de la subida en sigmas (cortes de ajuste). Se publican las medianas y
  la parte censurada.

Criterio: Holm al 5 % entre las cinco en cada tramo (Q3, una sola muestra). Clases del documento comun.
