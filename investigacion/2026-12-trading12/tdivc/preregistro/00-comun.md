# Preregistro comun de T47 (vale para todas las familias)

Escrito antes de calcular ningun desenlace. Lo que no este aqui ni en el documento de su familia es EXPLORATORIO.

## Datos
- Precio, volumen y compra agresiva del perpetuo USDT de Binance: velas publicas de 1 min, 2020-01-01..2026-12-15.
- CVD de contado: Binance spot (derivados v2, hasta 2026-11-12). Las tres bolsas juntas, solo como replica EXPLORATORIA.
- OI en MONEDAS (nunca en USD): Binance (BTC desde 2020-09, ETH y SOL desde 2021-12), cada 5 min. Bybit, replica exploratoria.
- Marcos: 3m, 9m, 15m, 1h, 4h, 8h, 1d, 3d, 9d, construidos desde 1 min. Ancla: 2020-01-01T00:00Z (hasta 1d coincide con las 00:00Z).
- Vela con menos del 90 % de sus minutos: sin dato. Un hueco no se rellena; una pareja de pivotes no lo cruza.

## Tiempo (R1)
- Pivote = fractal de 3 velas a cada lado, sobre el maximo o el minimo. Existe al CIERRE de la tercera vela siguiente.
- El aviso nace a ese cierre y la entrada es a la apertura del minuto siguiente. Horizonte: 10 velas del propio marco.
- sigma: prevision diaria de M1 (HAR en ln RV, reajuste mensual, 365 dias minimos), hecha con dias cerrados, por
  raiz(horizonte / 1 dia). Sin sigma no hay medida: ajuste empieza de hecho en 2021-02 (BTC, ETH) y 2021-10 (SOL).

## Desenlaces (siempre desde el lado del aviso)
- `r`: retorno al vencer, en sigmas. `rec`: el mayor recorrido hacia cualquier lado, en sigmas (magnitud).
- Barreras 1:1 y 2:1 (objetivo a 1 o 2 sigmas, stop a 1 sigma), con velas de 1 min; las dos en el mismo minuto = stop.
- Neto = bruto - 11 pb de comision - 1 pb de diferencial - 0,5 pb de deslizamiento (200 USD) - funding pagado. Estres: 2 pb mas.

## Muestras
ajuste hasta 2023-12-31; seleccion 2024-01-01..2025-06-30; `usado` 2025-07-01..2026-12-15 (ya gastado por otros estudios: se mira
UNA vez y solo para lo que se congele). Un aviso cuyo horizonte cruza el final de su tramo no cuenta (purga).

## Controles
- A (tasa base): la media de entrar a ese mismo lado en TODAS las velas del marco de la misma moneda, trimestre, hora UTC y
  clase de dia (laborable o fin de semana). En 3d y 9d, del mismo ano.
- B (el control de cada familia): lo dice su documento. En las divergencias, las parejas de pivotes con el MISMO patron de precio
  cuyo indicador SI confirma, de la misma moneda, lado y quintil de distancia entre extremos en sigmas.

## Contraste
- Remuestreo por bloques: mes natural comun a las tres monedas (trimestre en 3d, ano en 9d), 10.000 replicas, semilla 32052, IC
  percentil 95 %, p bilateral centrada con correccion de uno.
- En cada celda (familia, variante, marco) dos hipotesis: DIR (`r`) y MAG (`rec`). Tres monedas y dos lados juntos.
- p de la hipotesis = la MAYOR de las de A y B, y las dos mejoras tienen que tener el mismo signo (si no, p = 1).
- Holm al 5 % dentro de la familia y de cada tramo, sobre las celdas con n efectivo >= 30 en los dos tramos.
- n efectivo: avisos que no se pisan (el siguiente cuenta si entra despues de vencer el anterior), con las tres monedas juntas.

## Clases
- SIN CALIBRAR: n efectivo < 30 en ajuste o en seleccion.
- CANDIDATA: DIR supera Holm en los dos tramos con mejora positiva Y el neto medio de 1:1 o de 2:1 (la misma) es > 0 con
  todo su IC 95 % por encima de 0 en los dos tramos.
- DESCRIPTOR: DIR o MAG supera Holm en los dos tramos con el mismo signo, sin cumplir lo anterior.
- RUIDO: lo demas. No se busca otro umbral.
- Nadie concede SENAL aqui.

## Se informa siempre
Avisos por semana y moneda; n y n efectivo; mejora sobre A y sobre B con su IC; P(objetivo antes que stop) y neto a 1:1 y 2:1.
El desglose por moneda, por lado y por ano es DESCRIPTIVO.
