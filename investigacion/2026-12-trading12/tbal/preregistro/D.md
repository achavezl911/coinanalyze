# Plan D · una sola definicion de «ballena» (se registra antes de calcular nada)

Parte de T41 (no se repite): unidad = orden M (mismo venue, activo, lado agresor y milisegundo); ley = el 10 % superior del
volumen en los 7 dias anteriores; un umbral por activo y por tipo de mercado. La unidad y el 10 % NO se vuelven a elegir aqui.

## D1 · que regla de calculo del umbral U cumple mejor su promesa (captar el 10 % del volumen)
- Dato: v2/histograma, tipo grupo_1ms, las tres bolsas publicas sumadas; grupos BTC/ETH/SOL x perpetuo/spot. Bybit perpetuo entre
  2021-12-07 y 2022-12-20 no tiene grupos de 1 ms: esas horas de esa bolsa no entran (no son cero).
- Dia valido: las 24 h con al menos una bolsa con grupos. Se juzga el tramo 02:00-24:00Z de cada dia: un umbral calculado con dias
  cerrados se publica a las 01:15Z como tarde y no se usa antes.
- Variable: L = |ln(cuota / 0,10)|, cuota = USD de ordenes M >= U / USD de todas las ordenes M del dia en ese tramo. Dentro de un cubo
  del histograma (12 % de ancho) el USD se reparte por igual en ln(usd).
- Reglas:
  V0 fijo de hoy (config/orderflow.json: 1 M / 400 mil / 150 mil, igual en spot).
  V1 produccion: cada lunes, 7 dias completos previos, escalera de medio log2, el escalon mas alto cuya cola llega al 10 %.
  V2 como V1 pero recalculado cada dia.
  V3 cada dia, 7 dias previos, sin escalera (corte interpolado exacto en el 10 %).
  V4 cada dia, 28 dias previos, sin escalera.
  V5 = V3 x (sigma prevista del dia / media de las sigmas previstas de los 7 dias previos)^b, con b estimado por minimos cuadrados de
     ln(U exacto del dia / V3) SOLO en ajuste, uno por tipo. Sigma = M1 (HAR), o EWMA 0,9 antes de sus 365 dias.
- Contrastes (familia D1, Holm al 5 %, 10 por tramo): V0-V1, V2-V1, V3-V1, V4-V1, V5-V3, en perpetuo y en spot, los tres activos juntos,
  pareados por dia. Remuestreo de bloques de 30 dias, 10.000 replicas, semilla 32052. Tramos: ajuste 2020-01..2023-12, seleccion
  2024-01..2025-06. El tramo usado se mira una vez, solo para la regla adoptada.
- Criterio: se adopta la regla MAS SIMPLE (orden V1, V2, V3, V4, V5) que mejore a V1 (V5: a V3) con el mismo signo y Holm < 0,05 en ajuste Y en
  seleccion, y al menos 0,02 en L en ambos. Si ninguna lo cumple en perpetuo y en spot, queda V1. Una sola regla para los dos tipos.
- Regimen: cuota y ordenes por hora por tercil de sigma prevista (cortes con los 365 dias previos). Descriptivo. Si la cuota se sale de
  8-12 % en algun tercil con la regla adoptada, se dice.

## D2 · el tamano de la ballena PASIVA (absorcion), con la misma ley
- Ventana: 5 minutos cerrados. D = compra - venta agresoras en USD, sumadas las bolsas publicas del tipo con cobertura en los 5 minutos.
  r = ln(cierre / cierre de la ventana anterior) de Binance en ese mercado. Compra pasiva: D < 0 y r >= 0 (vendieron a mercado y el precio no
  cedio). Venta pasiva: D > 0 y r <= 0. Zona = [minimo, maximo] de la ventana. Se conoce al cierre de la ventana.
- Q(activo, tipo, dia) = el tamano a partir del cual las ventanas absorbidas suman el 10 % superior de lo absorbido en los 7 dias previos
  (misma cadencia que la regla adoptada en D1). Punto = ventana absorbida con |D| >= Q. No se prueba otro porcentaje.
- Se informa (descriptivo, no decide): Q en USD y en veces U, ancho de la zona en USD y pb, puntos por dia, por ano y por tercil; y cuantas
  ventanas de BTC absorben al menos 1 M USD en 100 USD o menos (el ejemplo del dueno), para decir si eso es raro o corriente.
