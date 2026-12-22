# E · T50: quién empuja el precio, futuros o contado (contemporáneo: explica, no predice)

`r` = cambio del logaritmo del precio, media del perpetuo y del contado de Binance (así ningún mercado juega en casa). `F` = compra menos venta agresora en USD de los
tres perpetuos (Binance, Bybit, OKX); `S` = lo mismo de los tres contados. Vela válida: 95 % de sus minutos con los seis mercados. Desde 2023-01-01.
Dentro de cada mes se tipifican r, F y S (media 0, desviación 1).

**Método A (varianza explicada).** Parte de futuros = `[R²(F) + R²(F,S) − R²(S)] / 2 / R²(F,S)` (reparto de Shapley: media de entrar primero y de entrar segundo).
**Método B (empuje).** Con `λF, λS` de la regresión conjunta de `r` sobre F y S en velas de 5 min de los 7 días ANTERIORES, el empuje de cada mercado en la
ventana es `λ·ΣF` y `λ·ΣS`; parte de futuros = `λF·ΣF / (λF·ΣF + λS·ΣS)`. Puede salir negativa o mayor de 100: ese mercado empujó en contra.
Control de los dos: flujo BARAJADO entre mercados por bloques (en cada bloque se intercambian F y S tipificados con probabilidad 1/2); si la etiqueta da igual, la parte
es 50 %.

**Familia E1 (18).** Tres monedas x seis marcos (1m, 5m, 15m, 1h, 4h, 1d): parte de futuros (A) menos 50 puntos, distinta de 0. IC remuestreando semanas; se publica el
percentil 95 de |parte − 50| con el flujo barajado por semanas (200 veces). Sensibilidad (no decide): `r` solo del perpetuo y solo del contado.
**Familia E2 (3), BTC en segundos, Binance futuros contra contado.** Meses fijos 2023-03 y 2023-09 (ajuste), 2024-03, 2024-09 y 2025-03 (selección). Modelo de corrección
del error por día, 30 retardos de 1 s: (a) cuota de descubrimiento por componentes `α_S/(α_S − α_F)` menos 50; (b) punto medio de las cotas de la cuota de información
menos 50; (c) corr(flujo de futuros en t, flujo de contado en t+1..t+5 s) menos la inversa. Bloque = día. El último precio se arrastra 60 s como mucho.
**Familia E3 (18).** Diferencia de la parte de futuros (A), en 5m y 1h por moneda: tercil movido menos calma (sigma M1 contra sus 365 días anteriores), finde menos
eeuu, y vela grande (|r| > 2 sigmas de M1) menos el resto. Semanas.
**Familia E4 (3).** Impacto por MUSD en 5m, regresión conjunta: ln(λS/λF) distinto de 0, por moneda. Semanas.
**Familia E5 (3), el indicador en vivo.** Cada hora en punto, ventana de los 60 minutos cerrados. Estados, por orden: `sin dato` (menos de 54 minutos con los seis);
`sin empuje` (|R| < 0,5 sigmas de 60 min); `no se explica` (R² conjunto de la ventana < 0,149, F al 1 %); `no se distingue` (A y B a más de 20 puntos, o en lados
distintos del 50, o el empuje total de B va contra R; B puede salirse de 0..100 solo dentro de esos 20 puntos, y X se recorta a 0..100); y si no, X = media de A y B: `futuros` si X >= 60, `spot` si X <= 40, `los dos` en medio. Hipótesis: con el flujo barajado por
bloques de 5 min la fracción de ventanas en que se nombra un líder (`futuros` o `spot`) es menor que con el real; diferencia por moneda. Se publica también: reparto de
estados, acuerdo del líder entre minutos pares e impares, y cuánto dura un líder.
**E6, cobertura (descriptivo, una muestra).** Captura propia 2026-11-09..12-21 con nueve mercados: volumen de cada uno, y la parte de futuros con seis y con nueve. Si
falta un contado grande la conclusión se limita a lo que hay.

## Banco T50 (familia propia de 6)
- **Q1.** Ventanas de 4 h (00, 04, ...Z) que suben >= 1 sigma: parte de contado (A, velas de 5m) contra el percentil 95 de la misma ventana con los mercados barajados en
  los ocho bloques de 30 min (los 256 intercambios). Caso = supera el percentil. Placebo = lo mismo tomando como real un intercambio al azar. Hipótesis: fracción real
  menos placebo. **Umbral que tumba la frase «el largo se apoya en contado»:** que la parte de contado de la ventana no pase ese percentil; en general, que la fracción
  real no supere al placebo en 5 puntos.
- **Q2.** Empujón = 5 min (rejilla) con compra neta F + S >= 3 desviaciones de los 7 días anteriores y ningún otro en los 30 min previos. Pareja = primero y segundo de la
  misma sesión continua, tamaños con razón <= 1,5. Impacto = cambio del precio desde el inicio hasta 5 min después del final, entre los MUSD. d = impacto del
  segundo menos el del primero, en % del impacto medio de la moneda en el tramo.
- **Q3.** Hora que sube >= 1 sigma de 1 h; OI de Binance en contratos (foto) baja o sube. P(OI baja) en domingo menos en `eeuu`, restando esa misma diferencia en las horas
  con |r| < 1 sigma. Desde que hay OI (2020-09).
- **Q4.** Largos cada 4 h, barreras 1:1 a sigma de 1 día, 24 h. Líder = último líder nombrado por el indicador (E5). Si al entrar era `spot` y pasa a `futuros`: salir a la
  apertura siguiente contra seguir. Control: la misma cuenta saliendo a la misma edad sin cambio (moneda x trimestre x edad). Cortos: descriptivo.
- **Q5.** Cada día a las 00:00Z, ratio de cuentas largas/cortas de Binance por encima del percentil 90 de sus 365 días anteriores (mínimo 90): corto a 1 d y a 3 d, sin
  barreras, neto. Dos hipótesis (1 d y 3 d): neto del caso menos el de los demás días (moneda x trimestre). A 1-4 h: #34c, se cita.
