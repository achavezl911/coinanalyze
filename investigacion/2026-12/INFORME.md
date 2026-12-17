# INFORME · investigacion con datos crudos (sesion del 2026-12-17)

Auditoria independiente de lo que midio el asistente en #32-#34, medida de M1/M2/T46 con datos crudos y congelado de la
validacion del 19-20 dic. **Nada de lo medido va a produccion: es diseno.** Solo agregados; el detalle por evento es privado
(`HASHES.tsv`). Manda el brief del dueno; donde la orden y el brief no dicen lo mismo, se indica.

Convenciones: tramos de P23 (ajuste 2020-01..2023-12, seleccion 2024-01..2025-06, SELLADO 2025-07-01..2026-12-15). IC 95 % por
bootstrap pareado de bloques de mes, 10.000 replicas, semilla 32052. Holm al 5 % por familia preregistrada. «pb» = puntos
basicos. Los **11 pb son solo comision** (2 x 5,5 pb de tomador); no incluyen diferencial, deslizamiento ni funding, que se
suman aparte y una sola vez. `HIPOTESIS.tsv` declara el total: **3.237 filas** (todas las variantes, tambien las
descartadas y las exploratorias).

## 0. Decision por modulo

| Modulo | Decision | Cifra clave (N efectivo) | Contraste del principal |
|---|---|---|---|
| Replica W1 | #33, #34a, #34b y #34c **reproducen digito a digito**; #32 y #32-R1 solo **parcialmente** (el corte acaba 30 h antes); 3 cifras **no reproducibles** | 44 filas en `REPRODUCCION.tsv` | (es del principal) |
| M1 · sigma | **HAR sobre ln RV con correccion de Jensen**, `sigma^2 = exp(f + s2/2)`. Sin ella la varianza queda un 26-29 % corta | SELLADO, media RV/prevista: 1,289 / 1,261 / 1,263 sin corregir -> 0,996 / 1,012 / 1,038 (BTC/ETH/SOL; 533 dias) | COINCIDE (QLIKE y sesgo de BTC, exactos) |
| M2 · primer toque | La sigma de varios dias **no** es `sigma x raiz(h)`: prevision **directa al horizonte** con Jensen. El primer toque es una vara de medir, no una estrategia | SELLADO BTC, QLIKE 3 d: 0,2969 -> 0,2215; dif. -0,075 [-0,130; -0,029] (531 dias, 18 meses) | COINCIDE (C1, C2, C3 exactos) |
| T46 · barreras | A nominal fijo, escalar las barreras por sigma **NO reduce** la perdida media del peor 5 %: la **sube**. Si calibra la frecuencia de stop | Diseno: D = +0,25 [+0,17; +0,32], 3/3 activos (41.592 operaciones); SELLADO: +0,27 [+0,15; +0,36] (18.648) | (es del principal) |
| Mercados / T32 | RV equivalente entre bolsas; sin liderazgo aprovechable; **la hora importa en magnitud, no en direccion**; el regimen de volatilidad persiste | RV 12 UTC / 04 UTC = 2,68 [2,34; 3,16] (BTC, SELLADO); direccion: 0 de 279 pasan Holm | COINCIDE (corr. de liderazgo, N 787.661 frente a 787.662) |
| T26 · basis y funding | Solo descriptor de nivel y regimen: **no hay una semivida unica**; el funding es de segundo orden a 4 h y pesa como la comision a 3-9 d | BTC seleccion: 10 min (episodios), 26 min (AR(1)), 173 min (implicita a 1 h); phi 0,8764 (157.532 pares) | COINCIDE (funding 2024 y phi, exactos) |
| T41 · umbrales de ballena | **No cambiar la definicion:** sirve como descriptor el umbral relativo al volumen (el semanal del codigo); los fijos y el 1 % del delta, no. Pero el umbral semanal **no es «el mas estable»** (refutado por el P99,9 movil en el SELLADO) | % de volumen capturado entre anos: x8,3 con >= 1 M, x5,4 con >= 500 mil, x1,08 con el semanal (12 series, por grupo de 1 ms) | COINCIDE (588,33 por dia y 6,8065 %; grupos 1.870 por dia y 21,36 %) |

## 1. Replica de #32-#34 (W1)
Dos niveles, preregistrados (`preregistro/W1-reproduccion.md`): **A** = los guiones del asistente tal cual, cambiando solo la ruta
del dato; **B** = codigo propio. Detalle cifra a cifra en `REPRODUCCION.tsv`.
- **#33 (HAR) y #34a (GARCH/GJR):** nivel A exacto; nivel B (implementacion independiente) coincide al tercer decimal: BTC
  SELLADO, MAE de ln RV 0,531 (HAR) / 0,647 (ayer) / 0,612 (EWMA); HAR - ayer = -0,115 [-0,145; -0,081]. N = 2.541 dias
  (SOL 2.278); BTC y ETH sin un minuto ausente, SOL con dos huecos (7.200 min).
- **#34b (primer toque) y #34c (flujo):** nivel A exacto (p. ej. BTC SELLADO 9 d: n = 58, TP 22 % [12; 32]). Reproducir no es
  validar: ver M2 para lo que esas cifras miden de verdad.
- **#32 y #32-R1: replica PARCIAL.** El corte de produccion acaba el 2026-12-15 00:09Z y el asistente corrio el 12-16 ~06:04Z.
  Las cifras se mueven en el segundo decimal (neto a 1 h -13,5 / -11,8 / -12,0 pb frente a -13,4 / -11,6 / -12,4). En el
  subtramo «sellado» de #32-R1 (23 dias en vez de 24) **un solo dia cambia las cifras** (IC de H1 +0,006 frente a +0,013; H2
  -29,2 frente a -21,8 pb): esa muestra no sostiene ninguna conclusion.
- **Los «118 dias»:** en el corte hay 120 dias naturales tocados y **116 con flujo spot valido** (faltan 08-18 y 08-19 por
  calentamiento del z, el 2026-11-17 por flujo ausente y el 12-15 por el corte); 118 = 116 + 12-15 + 12-16. El z «de 30
  dias» son en realidad las ultimas 2.880 observaciones no ausentes.
- **Dos cortes:** produccion (hasta 12-15) y publico v2 (hasta 11-12) son el mismo dato en las fechas comunes (124.451 minutos;
  cierre identico en el 99,984 %, volumen 99,94 %); v2 frente a Binance Vision: 99,999 %. Las MEDIDAS de #32 no se repitieron
  sobre el corte publico solo (pendiente).

## 2. M1 · que sigma usar (`m1/RESULTADOS.md`)
- **Decision:** HAR sobre ln RV (ayer, media de 7 d, media de 30 d; expansivo, reentreno mensual) **mas correccion de Jensen**.
  QLIKE en seleccion, media de los tres activos: 0,2592 con Jensen; 0,2873 sin ella; HAR lineal 0,3340; EWMA de RV 0,3465;
  EWMA de ln 0,3840; «ayer» 0,3852.
- La cinta real no cambia ni el orden ni la sigma (<= 0,11 % de media); Bybit da lo mismo. El «HAR no gana a ayer» de #32 es
  una ventana atipica con entrenamiento corto: en 32 ventanas de ese largo la diferencia es -0,080 [-0,098; -0,061] y la de #32
  (+0,020) esta en el percentil 97.
- **Limites:** en SOL SELLADO la mejora de Jensen no pasa Holm; queda sesgo en 2023; con MAE sobre la varianza gana la version
  sin corregir (es la mediana: depende de la perdida; para barreras y tamano interesa la media). La cinta tiene dias enteros sin
  operaciones con `cobertura = 1` (26 BTC, 7 ETH, 7 SOL): hay que mirarlo en T42.
- **REFUTACION:** media(RV/prevista) fuera de [0,90; 1,10] con IC que excluya 1 en >= 2 activos sobre >= 12 meses posteriores
  al 2026-12-15, o que el HAR sin corregir le iguale en QLIKE.

## 3. M2 · primer toque y correccion de sigma (`m2/RESULTADOS.md`)
- **Que media #34b:** en el guion del asistente 8 h / 1 d / 3 d / 9 d son HORIZONTES de la barrera con la sigma de un dia
  estirada con raiz(h) y sin Jensen (`m2.py:3`, `m2.py:27`). En la aplicacion 1d/3d/9d son ventanas HISTORICAS de sesion
  (`app/scalp_logic.py:1220-1229`, `app/ai_context.py:1271`, `app/entradas/vista.py:65`): la misma etiqueta nombra dos cosas y
  el repo no tiene ninguna sigma a 3 d o 9 d.
- **La correccion (prioridad del dueno):** `sigma x raiz(h)` deja la varianza corta (BTC SELLADO, media RV/prevista: 1,41 a
  3 d y 1,59 a 9 d; calculo propio). Elegida solo con ajuste+seleccion: HAR **directo al horizonte** con Jensen. QLIKE medio de
  los tres activos en ajuste+seleccion: 3 d 0,395 -> 0,303; 9 d 0,458 -> 0,283. SELLADO (una vez), diferencia: BTC -0,075
  [-0,130; -0,029] a 3 d y -0,133 [-0,256; -0,027] a 9 d; ETH -0,069 y -0,128 (IC < 0); SOL mismo signo sin significacion.
  Holm: 4 de 6.
- **Calibracion por tercil de sigma** (P(tocar 1 sigma), tercil bajo - alto; deberia ser 0): el fallo de #34b se confirma con
  cortes del pasado (BTC ajuste+seleccion: +12 / +24 / +27 puntos a 1 / 3 / 9 d). **Ninguna sigma lo ELIMINA** con el criterio
  preregistrado (IC dentro de +-5). Un HAR directo sobre la excursion maxima lo REDUCE a 3 d (pareada +13,0 [+6,5; +18,9], Holm
  0,003) y queda INCONCLUSO a 1 d y 9 d. Corregir el nivel de varianza no basta: el tercil bajo sigue tocando mas.
- **Primer toque:** sin direccion (largo - corto: 0 rechazos de 24); P(TP) 1:1 = 30,4 % [29,1; 31,7] a 8 h (n = 4.839) frente al
  31,5 % del paseo aleatorio; ninguna de 96 celdas tiene el bruto por encima de 0 ni cubre 11 pb. Velas ambiguas: 1-3 en siete
  anos, resueltas con operaciones reales (efecto <= 0,02 puntos).
- **Hora de inicio:** a 8 h P(tocar) va del 37 % al 65 % segun la hora (BTC 12Z - 00Z = +24,5 [+20,4; +28,7]); a >= 1 d no cambia.
- **Limites:** a 9 d el SELLADO son 58 ventanas; no se aplicaron diferencial, deslizamiento ni funding (solo 11 pb y +2 pb de
  estres), y a 3-9 d el funding pesa como la comision (T26).
- **REFUTACION:** que en datos nuevos el QLIKE de la sigma directa no sea menor que el de `sigma x raiz(h)` a 3 d y 9 d (IC que
  incluya 0 en BTC y ETH); para la tasa base, que P(TP largo) - P(TP corto) excluya 0 con Holm en una muestra nueva.

## 4. T46 · colas y barreras (`preregistro/W4-T46-colas-y-barreras.md`, `w4/`)
Entradas mecanicas identicas (un largo y un corto por ventana de 4 h), barreras del control del dueno (+1 % / -0,5 %) expresadas
en sigmas: TP 0,8566 sigma, SL 0,4283 sigma (mediana de la sigma de 4 h de BTC = 116,74 pb), fijadas antes de validar.

| Prueba (familia T46, Holm sobre 6) | Diseno (ajuste+seleccion, n = 41.592) | SELLADO, una vez (n = 18.648) | Lectura |
|---|---|---|---|
| P · D = ln(ES5 escalado / fijo) | +0,248 [+0,168; +0,320]; BTC +0,16, ETH +0,21, SOL +0,39 | +0,271 [+0,154; +0,362]; +0,29 / +0,31 / +0,22 | **REFUTADA**: el escalado sube el ES5 ~28-31 % |
| P · dE = E neta escalado - fijo (pb) | -0,24 [-0,66; +0,18] | -0,34 [-0,79; +0,03] | no inferior (> -2 pb): sin diferencia |
| S3 · escalado + tamano inverso a sigma: D | +0,091 [+0,062; +0,117] | +0,127 [+0,100; +0,145] | el tamano devuelve casi toda la cola, no la baja del fijo |
| S3 · dE (pb) | -2,58 [-4,19; -1,09] | -2,73 [-4,05; -1,49] | y cuesta ~2,6 pb por operacion |
| S4 · calibracion del stop entre terciles | +0,223 [+0,190; +0,245] | +0,183 [+0,143; +0,198] | **se mantiene**: el escalado iguala la frecuencia de stop |
| S5 · cola en unidades de sigma | -0,488 [-0,548; -0,414] | -0,442 [-0,482; -0,395] | **se mantiene** |
| S1 · 24 h: D | +0,268 [+0,184; +0,342] (n = 6.932) | +0,298 [+0,171; +0,386] (n = 3.108) | igual que a 4 h |
| S2 · forma 2 sigma / 1 sigma: D | +0,118 [+0,062; +0,191] | +0,167 [+0,066; +0,274] | igual |

p de Holm 0,0012 en las seis. Todo con 1.000 USD; 200 USD y el estres de +2 pb estan en `w4/` y no cambian ningun signo.
- **Por que:** a nominal fijo, el stop fijo pierde lo mismo cada vez que salta; el escalado pierde mas justo cuando sigma es
  alta. Es aritmetica (desigualdad de Jensen), no un hallazgo de mercado: se predijo por escrito en el preregistro antes de medir.
- **Descriptivos (BTC, diseno, 4 h):** fijo TP 18,1 % / SL 46,0 % / vencimiento 35,9 %, ES5 82,9 pb; escalado 20,5 / 52,0 / 27,4,
  ES5 96,9; control literal +1 % / -0,5 %: 18,5 / 47,9 / 33,6, ES5 61,1 (su stop es siempre 50 pb). La esperanza neta de TODOS
  los esquemas esta entre -11,7 y -13,8 pb: sin senal se pierde el coste, con cualquier barrera.
- **Colas gordas:** la excursion adversa P95 / P99 en sigmas es 2,15 / 3,82 (BTC), 2,17 / 3,88 (ETH), 2,03 / 3,52 (SOL); una
  normal daria 1,96 / 2,58. Un stop «a 2,6 sigma» no es un stop al 1 %.
- **R5:** velas de 1 min con las dos barreras: 0,00-0,06 % de las operaciones; la cota empate = TP esta publicada y no cambia nada.
- **Limites:** entradas mecanicas (no las del dueno); deslizamiento supuesto (+1 tick a 1.000 USD), no medido; diciembre de 2026
  sin funding (fuera del neto: n efectivo 6.216 de 6.396 por activo en el SELLADO); sigma diaria sin perfil horario.
- **REFUTACION de lo que queda en pie:** S4 se refuta si en la muestra intacta su IC incluye 0 o es negativo; «el escalado no
  baja el ES5» se refuta si en la muestra intacta IC95(D) < 0 con >= 5 de 6 monedas (es el CONFIRMA de `CONGELADO.md`).

## 5. Puntos ciegos que no habia medido nadie
**Mercados / T32** (`mercados-t32/RESULTADOS.md`): la RV diaria es equivalente entre Binance, Bybit y OKX (correlacion de ln RV
>= 0,997; excepcion: perpetuo de Bybit en 2020-21, 5-10 % mas baja). Liderazgo: el maximo esta en el desfase 0 en todos los
pares; lo unico que se confirma en el SELLADO es perpetuo -> spot de Binance a 1 min, negativo y diminuto (BTC -0,017, SOL
-0,012), y Binance -> Bybit cambia de signo. Direccion por hora o dia de la semana: 0 de 279 pasan Holm. **Magnitud por hora:
si**: el factor horario baja el QLIKE de 4 h un 9,4 % / 9,3 % / 7,9 % en el SELLADO; fin de semana ~0,6-0,75x. El regimen de
volatilidad persiste (61-69 % frente a 33-37 %); el de tendencia no se confirma. No hecho: relojes con operaciones crudas y el
factor horario encima del HAR. REFUTACION: IC de la mejora de QLIKE a 4 h que incluya 0 en BTC en datos nuevos, o cociente
12 UTC / 04 UTC < 1,5.

**T26** (`t26/RESULTADOS.md`): tres medidas preregistradas de la semivida del desvio discrepan (10 / 26 / 173 min en BTC
seleccion): no se construye el OU. La phi de BTC baja en el SELLADO (0,631 frente a 0,876; Holm 0,0024). Funding de un largo a
4 h: media entre -0,10 y 0,85 pb, P95 <= 4,8 pb; a 9 d, 37,1 / 22,8 / 10,5 pb (ajuste / seleccion / SELLADO), por encima de 11
pb en el 42-80 % de las ventanas. Dos regimenes de basis: plano (2022, 2025, 2026: -4,3 a -4,7 pb, desviacion 1,0-1,9) y con
prima (2020-21, 2024: desviacion 5,3-8,6). El basis de ultimas operaciones vale para el nivel (correlacion 0,9165 con la prima
oficial, 712.124 pares) y no para cambios de 5 min (0,22). Depende de la bolsa (OKX: correlacion 0,558 con Binance). Casos sin
reversion: 0,00-0,23 % de los episodios; los mas largos, 37-41 dias, en 2024. REFUTACION: que la semivida AR(1) a 5 min y la
implicita a 1 h coincidan dentro de sus IC con precio de marca e indice; funding medio a 4 h > 2 pb o |funding| > 11 pb en mas
del 5 % de las ventanas.

**T41** (`t41/RESULTADOS.md`): 12 series (3 bolsas, perpetuo y spot), contando por grupo de 1 ms. **Fijos:** el volumen que captura >= 1 M USD
cambia 8,3x entre anos y los eventos por dia 79x (el semanal del codigo: 1,08x y 2,8x); >= 1 M deja el 11 % de los dias sin
eventos. **Semanal frente a P99,9 de los siete dias previos:** sin ganador en ajuste+seleccion; en el SELLADO el P99,9 es mas
estable en las dos medidas (Holm 0,002), asi que la regla preregistrada REFUTA «el semanal es el mas estable»; lo que el
semanal conserva es capturar siempre ~12 % del volumen. **El umbral semanal se mueve:** cambia el 38 % de las semanas (43 % en
el SELLADO), con saltos de hasta x2,8; en el perpetuo de BTC de Binance va de 131 mil a 2.966 mil USD. **1 % del delta
horario:** el 62 % de las horas queda bajo el suelo de 50 mil USD de la tabla de operaciones grandes (no medible como serie); su
signo es contemporaneo y mecanico (58,1 % [57,6; 58,4] del volumen va con el delta de su hora; 51,2 % con el de la anterior).
**Ejecucion frente a grupo de 1 ms** (>= 1 M): por grupo hay 10,9x [10,0; 11,8] mas eventos, y depende de la bolsa (Binance
perpetuo 3,0x, OKX 12,5x, Bybit 22,6x): los conteos por ejecucion no son comparables entre bolsas. Datos: Bybit sin grupos del
2021-12-07 al 2022-12-20 (377 de 379 dias); lado nulo en OKX en 2021-10 y, sin constar en ESQUEMA.md, el 2021-09-30 y en
2022-12. Limites: 3 bolsas; series no independientes; en ajuste+seleccion ninguna definicion cumple los tres criterios en las
12 series. Propuesta (inferencia, no medida): mostrar siempre el umbral vigente junto al dato y quitar el «1 % del delta» en
spot. REFUTACION de «relativo mejor que fijo»: que en un tramo nuevo un fijo tenga menor CV del % de volumen Y de eventos por
dia con Holm < 0,05 (en el SELLADO el de 500 mil ya lo logra en el %: aviso).

## 6. Que cambia (y que no) en T46, T30, T31 y en la validacion del 19-20
- **T46 cambia de promesa.** No se puede ofrecer «menos cola con barreras escaladas»: a nominal fijo es al reves. Lo que T46
  si entrega: (1) una frecuencia de stop estable entre regimenes (S4) y (2) una cola estable en unidades de sigma (S5). Si lo
  que se quiere es acotar la perdida en USD, la palanca es el TAMANO, y cuesta ~2,6 pb por operacion sin bajar del stop fijo.
- **T46 cambia de sigma.** (a) Jensen siempre (M1); (b) a varios dias, prevision directa al horizonte, nunca `sigma x raiz(h)`
  (M2); (c) a 4-8 h falta el perfil horario (12 UTC = 2,7 x 04 UTC): esta medido por separado, no encima del HAR (pendiente);
  (d) costes: a 4 h el funding es de segundo orden; a 3-9 d hay que sumar el funding real con su signo (T26).
- **T46 no cambia:** los multiplicadores (0,8566 / 0,4283) quedan fijados; el control +1 % / -0,5 % sigue como control.
- **T30 (distancia al stop en sigma):** la unidad tiene sentido (S5: la cola en sigmas es estable), con dos condiciones: la sigma
  corregida del horizonte de la posicion, y leerla con colas gordas (P99 de la excursion adversa ~3,8 sigma, no 2,6).
- **T31 (ficha sin veredicto):** puede marcar como **calibrado** el nivel de sigma a 1 d (SELLADO: RV/prevista 1,00-1,04) y la
  frecuencia de stop con barreras escaladas; como **sin calibrar** la probabilidad de toque por tercil a 3-9 d, cualquier P(TP)
  direccional (no la hay) y la semivida del basis; y como **dato faltante** el deslizamiento (no hay libro historico).
- **Validacion del 19-20:** queda congelada la hipotesis que propone el dueno (`CONGELADO.md`), tal como manda el brief, sobre
  las seis monedas intactas. **El resultado esperado es REFUTA** (ya lo es en BTC/ETH/SOL, diseno y sellado). Es una prueba de
  generalizacion. Recomendacion: correrla tal cual; un REFUTA limpio cierra la pregunta, y S4 se lee en el mismo `RESULTADO.md`.
  Si el dueno prefiere que decida S4, hay que decirlo ANTES del 20.
- **Donde la orden y el brief no coinciden:** el brief pide «reducir la perdida media del peor 5 % … sin empeorar la esperanza
  neta» como hipotesis principal; la evidencia de diseno dice que saldra refutada. Se sigue el brief y se avisa aqui.

## 7. Lo que se le fue al asistente (con evidencia)
1. **`exp()` de una prevision en logaritmos es la mediana, no la media:** su sigma queda ~12 % corta (varianza 26-29 %). Evidencia:
   SELLADO, media RV/prevista 1,289 / 1,261 / 1,263 (m1/; contrastado). Sus tasas de toque «frente al paseo aleatorio» parten de ahi.
2. **`sigma x raiz(h)` a 3 y 9 dias** deja la varianza un 40-60 % corta, y sus «3d/9d» no son los de la aplicacion (seccion 3).
3. **«El HAR no gana a ayer» (#32)** es una ventana de 118 dias en el percentil 97 de 32 ventanas, con entrenamiento corto.
4. **Ignoro la hora:** a 8 h la probabilidad de toque va del 37 % al 65 % segun la hora de inicio (M2; mercados).
5. **Cortes de tercil dentro de la propia muestra** en #34b; con cortes del pasado el fallo de calibracion persiste.
6. **Costes a varios dias sin funding:** a 9 d el funding de BTC son 10-37 pb, del orden de los 11 pb o mas (T26).
7. **Base descrita con 24 h** (-4,77 pb, desviacion 1,54): es solo el regimen plano; y la prima oficial SI existe (83 meses en
   `binance-vision/premium`) aunque el diseno decia que no se guardaba. Un AR(1) unico naceria mal especificado.
8. **Definiciones flojas:** el z «de 30 dias» son 2.880 observaciones no ausentes; «118 dias» son 116 con senal; «100 %» de
   cierres iguales es 99,981 %.
9. **Guiones no entregados:** el desglose de H3 por signo y la metrica del «volumen 99,3 %» (seccion 8).
10. **La propia hipotesis de T46:** con nominal fijo no puede cumplirse (seccion 4); nadie hizo la cuenta antes de proponerla.
11. **Calidad de la cinta:** dias enteros sin operaciones con `cobertura = 1` (m1/).

## 8. Lo que NO reproduce
- **#32-R1 H3**, desglose de la informacion mutua por signo frente a |retorno| (1,33 mbit, etc.): el `r1.py` entregado no lo calcula.
- **«El volumen coincide al 99,3 %»** (produccion frente a Binance Vision): metrica sin definir y guion no entregado; el cociente
  de volumen total da 99,99 % y los minutos con volumen identico el 86,35 %.
- **«100 % de cierres iguales»:** 99,981 %.
- **#32 y #32-R1 en conjunto:** replica PARCIAL (corte 30 h mas corto); ninguna diferencia cambia un signo, pero el subtramo
  «sellado» de #32-R1 no es estable a un dia.
De las 44 filas de `REPRODUCCION.tsv`: 22 reproducen exactas, 14 difieren solo por el dato (corte 30 h mas corto), 2 son
conciliaciones nuevas entre cortes, 2 son de definicion, 3 no reproducen (las de arriba) y 1 queda pendiente.

## 9. Contraste del principal (una cifra clave por modulo de subagente, codigo propio, sin leer sus salidas)
| Modulo | Cifra | Subagente | Principal | Guion |
|---|---|---|---|---|
| M1 | QLIKE seleccion BTC: HAR / Jensen / ayer / EWMA; sesgo SELLADO | 0,3022 / 0,2712 / 0,4307 / 0,4071; 1,289 -> 0,996 | igual | `scripts/contraste_m1.py` |
| M2 | C1, C2 (QLIKE 3 d SELLADO y diferencia con IC), C3 (toque 1 d) | 0,2969; 0,2215; -0,0754 [-0,1296; -0,0295]; 319/532, TP 147, SL 172 | igual | `scripts/contraste_m2.py` |
| Mercados/T32 | corr. de retornos de 1 min Binance(t) con Bybit(t-1, t, t+1), seleccion | N 787.662 | N 787.661: -0,02306 / 0,99521 / -0,02107 (coincide; 1 par de diferencia en N) | `scripts/contrastes.py mercados` |
| T26 | funding de un largo de BTC en 2024; phi de seleccion | 1.098 pagos, 11,9569 %; phi 0,876400, 157.532 pares | igual (tambien los cuatro momentos) | `scripts/contrastes.py t26`, `scripts/contraste_t26_phi.py` |
| T41 | Binance perpetuo BTC 2024, >= 1 M USD: por ejecucion y por grupo de 1 ms | 588,33 por dia, 6,8065 % del volumen; 1.870 por dia, 21,36 % | 215.328 (588,33 por dia), 6,807 %; 684.260 (1.869,6 por dia), 21,36 %: coincide | `scripts/contrastes.py t41`, `scripts/contraste_t41.py` |

## 10. Reglas: como se cumplieron y desviaciones que hay que saber
- **R1:** 18 registros en `PREREGISTROS.tsv`, todos con hora anterior a su primera corrida. M2 enmendo su preregistro UNA vez
  (20:32Z, antes de abrir el sellado; anadio una familia secundaria): constan los dos sha. Lo no preregistrado esta marcado
  EXPLORATORIO en `HIPOTESIS.tsv` y no decide nada (16 filas de M2, 6 de T41 y la prueba de `evalua.sh`).
- **R2:** el SELLADO se uso una vez por familia NUEVA (T46, M1, M2, mercados, T26, T41); las hipotesis de #33/#34 solo se
  REPLICARON ahi (no deciden). **La prueba de funcionamiento de `evalua.sh` con BTC/ETH/SOL (2022-2026) vuelve a pasar por el
  sellado:** es una prueba de que el guion corre; su cifra (D = +0,20) no decide nada.
- **R3-R5:** cumplidas como arriba; cada tabla lleva su N efectivo; un dato ausente nunca vale 0 (diciembre sin funding sale del neto).
- **R6:** no se midio nada excluido. La cifra de liquidaciones de cortos de #32 solo se replico (RP26).
- **Muestra intacta:** no se abrio ni se listo. Al explorar el arbol, un `ls` con comodin sobre `/datos/externo/*` alcanzo ese
  directorio y recibio «Permission denied»; no se vio ningun nombre ni contenido. No se repitio.
- **Subagentes:** 5 (M1, M2, mercados/T32, T26, T41), como mucho 3 a la vez. El de mercados corrio mas pruebas de las previstas
  (todas declaradas: 1.674 filas) y no pudo crear su carpeta de logs.
- **Conciliacion con Binance Vision:** empieza el 2026-08-27, no el 08-18 (RP43).
- **Lint:** `ruff.toml` local relaja el estilo para no reformatear codigo congelado por hash; `ruff check .` pasa en el arbol.

## GASTO
Unos 50 USD-eq de los 90 al cerrar este informe, segun el contador de la sesion (subagentes incluidos; cinco subagentes, como mucho tres a la vez). No se llego al 80 % (72 USD). La cifra exacta de cierre va en la nota de entrega.

## PENDIENTES
1. **Correr `evalua.sh` el 20 dic** (operador, una vez) y cotejar `manifiesto_entrada.tsv` con el manifiesto sellado.
2. **Replica a ciegas** por una sesion independiente (`replica-a-ciegas/` esta lista; no se ha ejecutado).
3. **Perfil horario encima del HAR** para la sigma de 4-8 h de T46 (medido por separado en mercados y M2; falta el modelo conjunto).
4. **#32 sobre el corte publico solo** (RP44) y la conciliacion con Binance Vision desde el 08-18.
5. **M2 con costes completos** (diferencial, deslizamiento por tamano y funding) a 3-9 d.
6. **Deslizamiento medido** (hace falta libro de ordenes historico: hoy es un supuesto).
7. De los modulos: relojes con operaciones crudas (mercados); funding de Bybit y previsto, prima de ETH/SOL (T26); dias sin
   operaciones con `cobertura = 1` en la cinta (T42). De T41: nivel «muy grande» (2 %), ventanas de 1 s y 10 s.
