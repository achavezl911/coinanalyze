# Preregistro T26 · basis y funding, SOLO DESCRIPCION

Escrito ANTES de medir. Hasta aqui solo se ha mirado el FORMATO de los ficheros (columnas, cobertura por mes,
tres lineas de cada csv) con `scripts/t26_explora.py`; ninguna cifra de basis ni de funding.
Alcance: descripcion del propio basis y del propio funding. No se mide si predicen la direccion ni la magnitud
del precio (R6; la consulta #39 ya hallo que la divergencia spot-futuros no anticipa la magnitud a 4 h: no se repite).
No se opera nada; R4 solo se usa para expresar el funding en pb, la unidad de la comision (11 pb ida y vuelta).

## Datos
- Precios: `/datos/derivados/v2/velas_1m`, bolsa=binance, mercado perpetuo y spot, BTC, ETH, SOL, 2020-01 (SOL 2020-09) a 2026-11-12. `cierre` = ultima operacion real del minuto (nulo si no hubo).
- Prima oficial: `binance-vision/premium/BTCUSDT-5m-*.zip` (cierre de la vela de 5 min del premiumIndex).
- Funding pagado: `binance-vision/funding/<SIMBOLO>USDT-fundingRate-*.zip`.
- Secundario (barato, sin pruebas): basis de BTC en bybit y okx con la misma definicion, 2023-01..2026-11.
- Tramos (P23) por fecha UTC: ajuste 2020-01..2023-12; seleccion 2024-01..2025-06; sellado 2025-07-01..2026-11-12 (fin de datos). El sellado se mira UNA vez para estas descripciones nuevas.

## Definiciones (fijas)
D1. **Basis de 1 min** b = cierre_perp / cierre_spot - 1, en pb, SOLO en minutos con operaciones en los dos mercados (los dos `cierre` no nulos). Nunca se arrastra un precio. Sin recorte ni winsorizado de atipicos.
D2. **Serie de 5 min**: el basis D1 del minuto cuyo `ts` tiene minuto mod 5 = 4 (el que cierra en la frontera de 5 min). Si ese minuto no es sincrono, la barra es AUSENTE (no se rellena).
D3. **Tabla por simbolo y ano** (basis de 1 min): N minutos sincronos, cobertura (N / minutos del ano con perp operado), media, desviacion, P1, P5, P50, P95, P99, fraccion de minutos con b > 0.
D4. **Contraste con la prima oficial (BTC)**: se empareja el cierre de la vela de prima con inicio T con la barra D2 del minuto T+4 min. Por ano y global: correlacion de Pearson en niveles, correlacion de las primeras diferencias (barras consecutivas), media de (basis - prima) en pb y desviacion de esa diferencia. Criterio de «vale»: correlacion en niveles >= 0,90 y |diferencia media| <= 2 pb en el global; si no, se dice que no vale y por que.
D5. **Funding por lado**: un LARGO paga la tasa (si es negativa, cobra); un CORTO cobra la misma cantidad. Sobre nominal constante, sin componer. Por simbolo y ano: numero de pagos, suma (% del nominal), media por pago (pb), fraccion de pagos con tasa > 0. SOL: se suma POR PAGO tal cual (cada pago se liquida sobre el nominal sea cual sea su periodo) y se informa ademas cuantos pagos hubo de 2, 4 y 8 h y la tasa media por hora.
D6. **Coste de funding de mantener H** (H = 4 h, 24 h, 3 d, 9 d): para cada hora en punto UTC t, suma de las tasas con pago en (t, t+H]; es lo que paga el largo (el corto, el opuesto). Una ventana sin pago vale 0 de verdad (no hubo cobro), no es dato ausente; una ventana que pisa un hueco de la serie de pagos (separacion > 1,5 x periodo declarado) se EXCLUYE. Por simbolo y tramo: N ventanas, media, P5, P50, P95 (pb) y fraccion de ventanas con |coste| > 11 pb.
D7. **Desvio**: d_k = b_k - m_k, con m_k = media de las 2.016 barras D2 anteriores (7 dias, k-2016..k-1, sin la barra k), exigiendo >= 1.008 validas; s_k = desviacion tipica de esa misma ventana; z_k = d_k / s_k.
D8. **AR(1) a 5 min**: phi = pendiente MCO (con constante) de d_k sobre d_{k-1}, pares de barras consecutivas ambas validas; el par pertenece al tramo del `ts` de la barra k. Semivida = 5 min x ln 0,5 / ln phi. IC 95 % por bootstrap de bloques de MES (el mes de la barra k), 10.000 replicas, semilla 32052 (numpy default_rng; se remuestrean meses con reemplazo y se recalcula phi con los momentos sumados). Variante declarada (ruido de ultima operacion): semivida implicita a 1 h = 60 min x ln 0,5 / ln rho_12, con rho_12 la pendiente MCO de d_k sobre d_{k-12}.
D9. **Episodios**: empieza en la primera barra con |z_k| > 2 sin episodio abierto; d0 = d_k y m0 = m_k. PRINCIPAL (media congelada): termina en la primera barra posterior valida u con |b_u - m0| <= |d0|/2. VARIANTE (media movil): termina cuando |d_u| <= |d0|/2. Duracion = tiempo entre las dos barras. No se solapan (el siguiente empieza despues de terminar el anterior). Las barras ausentes no cuentan como reversion. Si llega el fin de los datos, el episodio queda CENSURADO (se cuenta aparte y entra como «sin reversion» si ya llevaba mas del umbral). El tramo es el de la barra de inicio. **Semivida empirica** = mediana de la duracion (tambien P25, P75, P90) por simbolo y tramo.
D10. **Sin reversion**: episodios con duracion > 24 h y > 72 h: numero y fraccion por simbolo y tramo, meses con mas casos (agregado por mes) y duracion del mas largo. El detalle por episodio solo en la carpeta privada.

## Familia de pruebas «t26-estabilidad» (Holm al 5 %, 12 pruebas)
H0 de cada una: la cifra no cambia entre tramos consecutivos.
- E1..E6: phi (D8) de seleccion - ajuste y de sellado - seleccion, por simbolo (3 x 2).
- E7..E12: mediana de la duracion de episodio (D9 principal) de seleccion - ajuste y sellado - seleccion, por simbolo (3 x 2).
Estadistico: diferencia; IC 95 % y p bilateral por bootstrap de bloques de mes (10.000, semilla 32052; los tramos no comparten meses, asi que se remuestrean por separado y se restan replica a replica). «Estable» = no se rechaza H0 tras Holm; ademas se da el tamano de la diferencia, porque con tantos datos una diferencia pequena puede ser significativa.
No hay mas pruebas: D3-D6 y D10 son tablas descriptivas sin contraste. Total declarado: 12 pruebas + 2 variantes descriptivas (rho_12 y media movil) + 1 secundario (bolsas). Lo que se anada despues de ver datos se marca EXPLORATORIO.

## Limites conocidos de antemano
- El basis con ultimas operaciones lleva ruido de rebote entre compra y venta y asincronia dentro del minuto: sesga phi a la baja (semivida corta). Por eso la variante rho_12 y el contraste D4.
- D5/D6 ignoran que el pago real se calcula sobre el precio de marca del instante (nominal variable).
- No se usa el funding de bybit ni el previsto; no se ajusta OU con saltos ni regimenes.
