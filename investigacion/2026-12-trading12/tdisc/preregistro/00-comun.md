# Preregistro comun de TDIS (T53, T57, T52, T51)

Escrito antes de calcular ningun desenlace. Lo que no este aqui ni en el documento de su tarea es EXPLORATORIO y no decide nada.

## Datos
- Precio, volumen y compra agresiva del perpetuo USDT de Binance (BTC, ETH, SOL): velas publicas de 1 min, 2020-01-01..2026-12-15.
- Contado: Binance, derivados v2, hasta 2026-11-12. OI en MONEDAS (Binance; BTC desde 2020-09, ETH y SOL desde 2021-12).
- Funding: Binance y Bybit, con la hora real de cada pago. OKX: no hay ni un pago en los datos (SIN DATO).
- Un hueco es NaN; nunca 0 ni el valor anterior. Una ventana con mas del 10 % (el flujo) o del 5 % (el precio) de minutos sin dato no cuenta.

## Tiempo (R1)
- Un aviso que se conoce al cierre del minuto i - 1 entra a la apertura del minuto i. Nada de lo que decide usa datos de i en adelante.
- `sigma_d`: prevision diaria de M1 (HAR en ln RV, reajuste mensual, 365 dias minimos) hecha con dias cerrados; vale desde las 00:00Z.
  A otro horizonte, por la raiz del tiempo. Sin sigma no hay medida: el ajuste empieza de hecho en 2021-02 (BTC, ETH) y 2021-10 (SOL).
- Tercil de volatilidad: la sigma de hoy contra los terciles de los 365 dias anteriores (180 minimos): tranquilo, medio, movido.
- Sesion: `finde` (sabado y domingo UTC), `eeuu` (09:30-16:00 de Nueva York, laborable), `madrugada` (06:00-12:00Z), `resto`.

## Muestras
ajuste hasta 2023-12-31; seleccion 2024-01-01..2025-06-30; `usado` 2025-07-01..2026-12-15: ya gastado por otros estudios, se mira UNA vez y
solo para lo congelado. Un caso cuyo horizonte cruza el final de su tramo no cuenta (purga).

## Costes
Neto = bruto - 11 pb de comision - 1 pb de diferencial - 0,5 pb de deslizamiento (200 USD) - funding pagado de verdad. Estres: 2 pb mas.
Objetivo y stop en el mismo minuto = stop; si el minuto abre mas alla del stop, sale a esa apertura.

## Contraste
- Remuestreo por bloques de mes natural comun a las tres monedas (trimestre cuando el horizonte es de 30 dias), 10.000 replicas,
  semilla 32052, IC percentil 95 %, p bilateral centrada con correccion de uno.
- Contra un control: diferencia de medias estrato a estrato, con el peso de los casos, casos y control remuestreados a la vez.
- Holm al 5 % por familia y por tramo. Cada tarea tiene dos familias: la principal y la del banco de preguntas (`-Q`).
- n efectivo: casos que no se pisan (el siguiente cuenta si entra despues de vencer el anterior), con las tres monedas juntas. Con menos
  de 30 el contraste no se hace: SIN CALIBRAR.
- Las tres monedas van juntas en el contraste que decide; el desglose por moneda, lado, sesion o ano es DESCRIPTIVO.

## Clases
- CANDIDATA: hipotesis de ventaja NETA, positiva, con Holm < 0,05 en ajuste Y en seleccion.
- DESCRIPTOR: Holm < 0,05 en los dos tramos con el mismo signo, sin ser una ventaja neta.
- SIN CALIBRAR: n efectivo < 30 en alguno de los dos tramos. RUIDO: lo demas; no se busca otro umbral. Nadie concede SENAL aqui.
- Si nada sale CANDIDATA no hay nada que congelar para operar; los DESCRIPTORES que el diseno use se miran una vez en `usado`.
