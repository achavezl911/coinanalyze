# M1 · volatilidad diaria · RESULTADOS (2026-12-17)

Preregistro: `preregistro.md` (sha256 29f83878…, 2026-12-17T20:18:32Z, antes de la primera medida; `PREREGISTROS.tsv`).
Todas las pruebas: `HIPOTESIS.tsv` (60 confirmatorias en 5 familias de Holm, 60 filas descriptivas, 8 variantes descartadas sin medir).
Tablas completas por activo, ano y tramo: `tablas.md`. Codigo: `scripts/`; orden: `COMANDOS.sh`. Nada es de produccion: es diseno.

Notacion: f = prevision de la VARIANZA diaria. QLIKE = RV/f − ln(RV/f) − 1. EAvar = |RV − f| (×1e-4). sesgo = media(RV/f).
BV = velas de Binance Vision (las de #33). Bootstrap pareado por meses, 10.000 replicas, semilla 32052.

## DECISION
**Para la sigma de M2/T46: HAR sobre ln RV (1/7/30 d) CON correccion de Jensen, f = exp(HAR + s2/2)** (`HARlnJ`),
sigma diaria = raiz de f. No usar exp(HAR) a secas (lo del asistente): es una mediana y deja la varianza un 20-29 % corta.
- Regla preregistrada (F2, seleccion, media de los 3 activos): QLIKE HARlnJ **0,2592** < HARln 0,2873 < HARlin 0,3340 <
  EWMArv 0,3465 < EWMAln 0,3840 < ayer 0,3852. HARlnJ gana a HARln, HARlin y EWMArv en los 3 activos (9/9, Holm < 0,01).
  Sesgo en seleccion: HARlnJ 0,985 / 1,045 / 0,985 (BTC/ETH/SOL); HARln 1,271 / 1,299 / 1,197.
- F1 (misma hipotesis de #33 en escala de varianza; decide ajuste+seleccion): HARln gana a ayer y a EWMAln en QLIKE en
  seleccion en los 3 activos (6/6 Holm) con el mismo signo en ajuste; 21 de 24 pasan. No pasan: ETH QLIKE vs ayer en
  ajuste (−0,072 [−0,145,+0,007]) y SOL EAvar vs EWMAln en ajuste y seleccion. El sellado (ya mirado, descriptivo) va en el mismo sentido.
- F3 (NUEVA, sellado usado una vez): exp(HAR ln) infrapredice la media en los 3 activos (sesgo 1,289 / 1,261 / 1,263,
  Holm 0,002); Jensen lo lleva a 0,996 / 1,012 / 1,038. «Acerca el sesgo a 1» pasa en BTC y ETH y no en SOL
  (+0,224 [−0,048,+0,279]); QLIKE mejora en BTC y ETH (−0,035, −0,029) y no en SOL (−0,028 [−0,083,+0,005]).
  Criterio preregistrado (>= 2 de 3): **se cumple**. Sesgo que queda en HARlnJ en sellado: < 0,05 en los tres.
- F4: la cinta real NO cambia ni el orden ni la sigma en el sellado; basta BV (detalle abajo).

### Tabla por tramo (BV; N = dias con prevision)
| activo | tramo | N | QLIKE HARln | HARlnJ | HARlin | ayer | EWMAln | EWMArv | sesgo HARln | sesgo HARlnJ | EAvar HARln | EAvar HARlnJ | EAvar ayer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BTC | ajuste | 1066 | 0,4606 | 0,3987 | 0,4221 | 0,5763 | 0,5976 | 0,4635 | 1,420 | 1,134 | 6,79 | 7,74 | 8,69 |
| BTC | seleccion | 547 | 0,3022 | 0,2712 | 0,3375 | 0,4307 | 0,4071 | 0,3586 | 1,271 | 0,985 | 3,96 | 4,42 | 5,10 |
| BTC | SELLADO | 533 | 0,3203 | 0,2851 | 0,3833 | 0,4654 | 0,4542 | 0,3865 | 1,289 | 0,996 | 3,00 | 3,32 | 3,40 |
| ETH | ajuste | 1066 | 0,4506 | 0,3974 | 0,5081 | 0,5229 | 0,5881 | 0,4861 | 1,401 | 1,154 | 11,98 | 13,34 | 16,26 |
| ETH | seleccion | 547 | 0,3097 | 0,2734 | 0,3616 | 0,4008 | 0,4074 | 0,3640 | 1,299 | 1,045 | 6,76 | 7,57 | 8,94 |
| ETH | SELLADO | 533 | 0,2841 | 0,2551 | 0,3426 | 0,4144 | 0,3748 | 0,3152 | 1,261 | 1,012 | 5,06 | 5,50 | 5,89 |
| SOL | ajuste | 803 | 0,3121 | 0,2902 | 0,3839 | 0,3769 | 0,6532 | 0,4919 | 1,226 | 1,028 | 23,94 | 26,19 | 27,87 |
| SOL | seleccion | 547 | 0,2499 | 0,2330 | 0,3028 | 0,3242 | 0,3374 | 0,3169 | 1,197 | 0,985 | 13,15 | 14,91 | 16,61 |
| SOL | SELLADO | 533 | 0,3348 | 0,3065 | 0,4298 | 0,4186 | 0,4736 | 0,4283 | 1,263 | 1,038 | 8,26 | 9,15 | 10,79 |

Por ano (2021..2026, los 6 modelos, S/S y MAE ln): `tablas.md`, T1. Resumen: HARlnJ tiene el menor QLIKE de las 6 en 15 de
18 activo-anos; las 3 excepciones caen en el ajuste: BTC 2021 (HARlin 0,289 vs 0,309), BTC 2023 (HARlin 0,590 vs 0,604)
y SOL 2021 (78 dias; HARln 0,199 vs 0,205). Desde 2024 gana siempre. 2025 mezcla seleccion y sellado; 2026 es sellado (ya mirado).

## Cinta real frente a velas de 5 min (F4; `tablas.md` T3)
- **Hecho:** en los dias en que ambas existen, RV5 de la cinta (ultimo precio operado, hueco estricto) y RV5 de BV son
  practicamente la misma cifra: media de ln(cinta/BV) −0,00013 en los tres; mediana de |.| = 0; dias con |.| > 1 %:
  12 de 2.482 (BTC), 6 de 2.501 (ETH), 7 de 2.238 (SOL); maximo 0,19 (BTC, 2021). H4a: solo ETH rechaza H0 tras Holm,
  y por −0,012 %: sin importancia practica.
- **Hecho (los huecos reales):** `cobertura` vale 1 en todos los minutos, pero la cinta de Binance tiene dias ENTEROS sin
  ninguna operacion: 26 dias de BTC (18 en 2020, 8 en 2022), 7 de ETH y 7 de SOL (2022). BV si tiene velas esos dias.
  Con hueco estricto esos dias se pierden; con arrastre saldrian con RV = 0 (se excluyeron: un ausente no vale 0).
  Minutos sueltos sin operaciones: 0,04-0,3 por dia (1,8 en SOL 2020); en los pocos dias con alguno la RV de cinta sale 0,5-2,6 % menor.
- **Hecho (orden):** con TODA la cadena rehecha con la cinta, el orden de las 6 variantes por QLIKE es identico al de BV
  en seleccion y en sellado en los tres activos (T3). H4b 6/6 pasa: HARlnJ sigue ganando a ayer y a EWMAln en sellado
  (BTC −0,183 [−0,246,−0,127] vs ayer; con BV en los mismos 500 dias la cifra es igual al tercer decimal).
- **Hecho (sigma):** ln(sigma cinta/sigma BV) en sellado: media +0,11 % (BTC), +0,006 % (ETH), +0,008 % (SOL); p5-p95
  dentro de ±0,25 %; maximo 0,7 %. BTC y ETH «rechazan H0» pero muy por debajo del umbral practico preregistrado (2 %):
  **no cambia la sigma**. Fuera del sellado, junto a los dias perdidos de 2020/2022, la sigma de las dos cadenas llega
  a diferir un 30-41 % un dia suelto: el riesgo de la cinta son sus dias vacios, no los minutos sin operaciones.
- **RV de 1 min:** es un 4,6-7,1 % mayor que la de 5 min (ruido de microestructura; T3, ultima columna). Usarla como
  regresor del HAR no mejora el QLIKE sobre RV5 (H4d 0/3: BTC +0,002, ETH −0,002, SOL −0,004, IC con 0).
- **Otra bolsa (descriptivo, T4):** con la cadena entera sobre Bybit perpetuo el resultado es el mismo (sellado, QLIKE
  HARlnJ/ayer/EWMAln: BTC 0,276/0,458/0,425; ETH 0,250/0,407/0,364; SOL 0,266/0,369/0,410); correlacion de ln RV con
  Binance 0,9996-0,9999; la RV de Bybit sale 0,4-1,7 % mayor. M1 no depende de la bolsa entre estas dos. OKX no se midio.

## HAR de #32 (50 dias) frente a M1 (F5; `tablas.md` T5; BTC, 32 ventanas de 50 dias fuera, 2021-02-01..2025-06-19)
d = MAE ln(HAR) − MAE ln(ayer); negativo = gana HAR.
| celda | d medio [IC95] | DE entre ventanas | % ventanas con d > 0 | percentil del +0,020 de #32 |
|---|---|---|---|---|
| entrenamiento 38-87 d, RV15 (protocolo #32) | −0,080 [−0,098,−0,061] | 0,055 | 9 | 97 |
| expansivo >= 365 d, RV15 | −0,116 [−0,134,−0,099] | 0,051 | 3 | 100 |
| entrenamiento 38-87 d, RV5 | −0,062 [−0,078,−0,046] | 0,047 | 12 | 97 |
| expansivo >= 365 d, RV5 | −0,101 [−0,116,−0,086] | 0,043 | 0 | 100 |
- **Hecho:** el entrenamiento corto cuesta +0,036 [+0,026,+0,047] de MAE ln (H5a pasa): la muestra importa. La RV de 15 min
  NO explica el resultado de #32: con RV15 el HAR gana MAS a «ayer», no menos (H5b −0,018 [−0,026,−0,011], signo contrario).
  Aun con 38-87 dias de entrenamiento el HAR gana de media (H5c −0,080) y solo en 3 de 32 ventanas pierde.
- **Hecho:** emulado el periodo de #32 con BV (RV15, ultimos 50 dias hasta 2026-12-15): HAR corto 0,803, ayer 0,765
  (d = +0,038; #32 publico 0,786 / 0,766, d = +0,020). El HAR largo en esos MISMOS 50 dias: 0,699 (d = −0,066).
- **Lectura (la regla preregistrada no da una etiqueta limpia: pasan H5a y H5b):** el «no gana» de #32 no contradice a M1.
  Es sobre todo el periodo/azar de una ventana de 50 dias (su +0,020 cae en el percentil 97 de lo que da ese mismo
  protocolo en 2021-2025) agravado por el entrenamiento corto (en ese periodo el corto pierde 0,104 frente al largo,
  tres veces el coste tipico de 0,036). Inferencia, no prueba: una sola ventana no permite separar ambas causas.

## Lo que se le fue al asistente (con evidencia)
1. **Escala:** midio MAE de ln RV y de ahi saco exp(prevision) como sigma². Esa prevision es mediana: sesgo
   media(RV/f) = 1,20-1,42 en todos los tramos y activos (tabla). La sigma de #34b nace un ~9-12 % corta respecto a la raiz de la
   varianza media (1 − 1/raiz de 1,20-1,29) antes de estirarla con raiz del horizonte.
2. **La metrica cambia el ganador entre variantes:** en EAvar gana HARln SIN corregir (p. ej. BTC seleccion 3,96 vs 4,42
   de HARlnJ) porque el error absoluto premia la mediana; en QLIKE gana HARlnJ. Para una sigma que alimenta barreras
   importa la media: QLIKE es la metrica que decide. (Comparacion EAvar HARln vs HARlnJ: descriptiva, no probada.)
3. **La EWMA de ln RV (lambda 0,9) es un control debil en escala de varianza:** sesgo 1,32-1,65; la EWMA de RV 0,94 es
   mejor control (QLIKE menor en las 9 celdas activo×tramo) y casi insesgada en seleccion (1,03 / 1,07 / 1,01), aunque
   tambien pierde con HARlnJ.
4. **«Las velas de BV no tienen nuestros huecos»** era cierto y no se cuantifico: la cinta tiene 26/7/7 dias enteros
   vacios (2020, 2022); fuera de eso la RV es la misma. Su punto ciego declarado (no usar la cinta) no cambia nada en el sellado.
5. **#32:** atribuyo el «no gana» solo al tamano de muestra («con 50 dias no se distinguia»). Con su mismo protocolo el
   HAR gana en 29 de 32 ventanas; su ventana fue atipica.

## Lo que NO funciono
- HAR lineal en RV (Corsi): peor que HARlnJ en QLIKE en todo (seleccion +0,066 / +0,088 / +0,070) y sobrepredice (sesgo 0,64-0,74).
- RV de 1 min como regresor: no aporta (H4d 0/3).
- Jensen en SOL en sellado: sesgo 1,038 pero ni (b) ni (c) pasan Holm (IC anchos: 18 bloques, dias extremos).
- Jensen no arregla el sesgo en regimen de calma con picos: 2023, media(RV/f) de HARlnJ = 1,30 (BTC) y 1,31 (ETH)
  aunque suma(RV)/suma(f) = 0,99 y 0,96; en ajuste completo 1,13 / 1,15. La media de cocientes la mueven pocos dias.

## LIMITES
- Horizonte de 1 dia solamente; la sigma de varios dias (suma de varianzas previstas) es de M2. La raiz de una varianza
  insesgada no es una sigma insesgada (otra vez Jensen): M2 debe trabajar en varianza y sacar la raiz al final.
- s2 es la varianza residual del entrenamiento expansivo (constante dentro del mes); la correccion supone residuos
  lognormales homocedasticos. No se probo una correccion por regimen ni un factor multiplicativo calibrado.
- Bloques de mes: 48 / 18 / 18 bloques (ajuste / seleccion / sellado); QLIKE y media(RV/f) tienen colas pesadas.
- R4 (costes) no aplica: M1 no opera. No hay PnL en este modulo.
- F5 usa ventanas con entrenamientos solapados (los 50 dias evaluados no se solapan); el periodo de #32 se emula con BV
  y 118 dias terminados el 2026-12-15, no con su base de datos (0,803/0,765 frente a 0,786/0,766 publicados).
- Desviaciones del preregistro: (1) el remuestreo se hizo con sumas por bloque (mismo esquema que `bootstrap_bloques`,
  mas rapido; no es el mismo flujo de aleatorios); (2) en la cinta B los dias con RV = 0 se trataron como ausentes
  (no previsto); (3) `02_mide.py` se corrio dos veces, identicas y deterministas, la segunda solo para guardar el log;
  (4) la regla de lectura de F5 no preveia que pasaran H5a y H5b a la vez: se informa tal cual.
- OKX, spot y `/datos/historia` no se usaron.

## REFUTACION
- «HAR sirve para la sigma» quedaria refutado si F1 en QLIKE dejara de pasar en seleccion en >= 2 activos: no ocurre (6/6).
- «HARlnJ es insesgado» se refuta en datos nuevos si media(RV/f) sale fuera de [0,90, 1,10] con IC que excluye 1 en
  >= 2 activos sobre >= 12 meses posteriores al 2026-12-15, o si HARln a secas le iguala en QLIKE.
- «Basta BV» se refuta si en un periodo nuevo |media ln(sigma cinta/sigma BV)| > 2 %.

## CIFRAS CLAVE PARA CONTRASTE
1. **QLIKE medio, SELECCION (2024-01-01..2025-06-30, N = 547), BTC, RV5 de `comun/har_BTCUSDT.tsv` (columna `rv`):**
   QLIKE = media de RV/f − ln(RV/f) − 1. HAR-ln sin corregir, f = exp(`f_har`): **0,3022**. HAR-ln con Jensen,
   f = exp(`f_har` + `s2_resid`/2): **0,2712**. Ayer, f = exp(`f_ayer`): **0,4307**. EWMA-ln 0,9, f = exp(`f_ewma`): **0,4071**.
2. **Sesgo = media de RV/f, SELLADO (2025-07-01..2026-12-15, N = 533), BTC, mismos datos:** exp(`f_har`): **1,289**
   [1,163, 1,452]; exp(`f_har` + `s2_resid`/2): **0,996** [0,898, 1,121] (IC por meses, semilla 32052).
3. **Emulacion de #32, BTC, BV:** RV15 = suma de r² de cierres de 15 min consecutivos por dia UTC; L = ln RV15; HAR
   (constante, L[i−1], media de L[i−7..i−1], media de L[i−30..i−1]) por MCO; para cada bloque k = 0..31 de 50 dias que
   empieza en 2021-02-01 + 50k, prevision del dia i con las filas desde (inicio del bloque − 38) hasta i−1 (reentreno
   diario). d = media|L − HAR| − media|L − L[i−1]| sobre los 1.600 dias (2021-02-01..2025-06-19): **−0,0801**
   (MAE 0,6045 vs 0,6846). Mismo protocolo en los ultimos 50 dias hasta 2026-12-15: HAR **0,8032**, ayer **0,7653**.
