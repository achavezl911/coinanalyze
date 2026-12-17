# CONGELADO · validacion de T46 del 19-20 dic 2026

Congelado el 2026-12-17 (UTC) por la sesion de investigacion. El operador corre `evalua.sh` UNA vez el 20 dic, sin tocar nada.

## Que se congela
- **Codigo:** `evalua.sh`, `scripts/evalua.py`, `scripts/t46.py`, `scripts/lib_medidas.py`. Sus sha256 estan en `CONGELADO.sha256`
  y `evalua.sh` se niega a correr si no cuadran. El hash del commit que los contiene va en la nota de entrega y en
  `TRASPASO.md` del operador (un commit no puede contener su propio hash); `evalua.py` anota `git rev-parse HEAD` en el resultado.
- **Parametros:** `k_tp = 0,8566` y `k_sl = 0,4283` (el control del dueno, +1 % / -0,5 % a 4 h, expresado en sigmas de BTC: la
  mediana de la sigma de 4 h de BTC hasta 2025-06-30 es 116,74 pb); horizonte 4 h; evaluacion 2022-01-01..2026-12-15; tamano
  principal 1.000 USD; margen de no inferioridad 2 pb; 10.000 replicas, semilla 32052, bloques de mes natural.
- **Datos de diseno (ya usados, no son la muestra de validacion):** velas de 1 min y funding de BTC/ETH/SOL de Binance Vision
  (527 ficheros; huella sha256 de su manifiesto `b732663024bff7a86958684ec26b2a1ccb986b7e92a7186262c9b42ccc868f42`, lista en
  `replica-a-ciegas/ENTRADAS.tsv`); corte de produccion (`/datos/corte-produccion-20261215/MANIFIESTO.tsv`, con sus sha256).
- **Muestra de validacion (INTACTA):** velas de 1 min y funding de los perpetuos USDT de Binance BNB, XRP, DOGE, ADA, LINK y
  AVAX en `/datos/externo/muestra-intacta` (1.062 ficheros; manifiesto sellado por el operador en `hechos.tsv`,
  `OPERADOR.MUESTRA-INTACTA`, sha `ec356698`). Esta sesion NO la ha abierto ni listado: no tiene permiso de lectura (un `ls` con
  comodin sobre `/datos/externo/*` al explorar el arbol recibio «Permission denied» en ese directorio; no se vio nada).
  `evalua.py` calcula el sha256 de cada zip que lee y deja `manifiesto_entrada.tsv` para que el operador lo coteje con el suyo.

## La hipotesis principal (una) y su criterio
**H (la que propone el dueno): con entradas identicas y nominal fijo, las barreras ESCALADAS por la sigma de M1 reducen la
perdida media del peor 5 % de las operaciones frente a las barreras FIJAS, sin empeorar la esperanza neta.**

Es una prueba de **GENERALIZACION a otros activos** (seis monedas que nadie ha medido), **no una prueba sobre BTC**: en
BTC/ETH/SOL la respuesta ya esta medida (abajo).

Definiciones (identicas a `preregistro/W4-T46-colas-y-barreras.md`, que manda en caso de duda):
- Entradas: en cada ventana sin solape de 4 h (00, 04, ..., 20Z) un largo y un corto a la apertura del primer minuto.
- Sigma al entrar: HAR sobre ln RV diaria con correccion de Jensen, prevision del dia hecha con datos hasta el dia anterior,
  por la raiz de 4/24. ESCALADO: TP `k_tp*sigma`, SL `k_sl*sigma`. FIJO: TP `k_tp*m`, SL `k_sl*m`, con `m` = mediana de la
  sigma del activo en el ano natural anterior (porcentaje constante dentro del ano; coincide con el escalado en el dia mediano).
- Primer toque con velas de 1 min; las dos barreras en la misma vela = SL (se publica tambien la cota empate = TP); stop a su
  precio o a la apertura si la vela abre mas alla; sin toque, vencimiento al cierre de las 4 h.
- Neto = bruto - 11 pb de comision (solo comision) - diferencial (1 tick; 2 ticks a 1.000 USD: SUPUESTO) + funding real por lado.
  Operacion sin funding conocido: fuera de las cifras netas (no vale 0). Estres +2 pb y tamano de 200 USD: se informan.
- Por moneda `i`: `D_i = ln(ES5_escalado / ES5_fijo)` (ES5 = perdida media del peor 5 %, en pb) y `dE_i = E_neta(escalado) -
  E_neta(fijo)`.

**Como se agregan las 6 monedas:** `D` = media de los `D_i` y `dE` = media de los `dE_i` (cada moneda pesa lo mismo), con IC 95 %
por bootstrap pareado de meses comunes a todas las monedas y lados; y ademas el recuento de monedas con `D_i` en cada sentido.

| Resultado | Condicion |
|---|---|
| **CONFIRMA** | IC95(D) entero < 0 **y** al menos 5 de 6 monedas con `D_i < 0` **y** limite inferior de IC95(dE) > -2 pb |
| **REFUTA** | IC95(D) entero > 0 **y** al menos 5 de 6 monedas con `D_i > 0`; **o** limite superior de IC95(dE) < -2 pb |
| **INCONCLUSO** | cualquier otro caso (intervalos que no deciden, o menos de 5 monedas evaluables). Es una salida valida |

Secundarios congelados (se informan, NO deciden): S3 escalado + tamano inverso a sigma; S4 calibracion (diferencia de
frecuencia de stop entre terciles de sigma, fijo menos escalado); S5 cola en unidades de sigma; control literal +1 %/-0,5 %.

## Lo que ya dice el diseno (para leer el resultado del 20)
En BTC/ETH/SOL, H queda **REFUTADA** en ajuste+seleccion (`D = +0,25` [+0,17; +0,32], 3 de 3; `dE = -0,2 pb` [-0,7; +0,2]) y en
el sellado mirado una vez (`D = +0,27` [+0,15; +0,36], 3 de 3; `dE = -0,3 pb` [-0,8; +0,0]). El motivo es aritmetico: a
nominal fijo, el stop fijo hace perder lo mismo en toda operacion parada; el escalado pierde mas justo cuando sigma es alta.
Lo que el escalado SI hace: estabiliza la frecuencia de stop entre regimenes (S4 = +0,22 [+0,19; +0,24]) y la cola medida en
sigmas (S5). Por eso el resultado esperado el 20 es REFUTA; si saliera CONFIRMA o INCONCLUSO en monedas nuevas, eso SI seria
informacion nueva y habria que mirar por que (ticks grandes, huecos, funding).

Si el dueno prefiere gastar la muestra intacta en otra hipotesis principal (p. ej. S4, la calibracion, que es lo que T46
puede aportar a T30/T31), debe decirlo ANTES de correr `evalua.sh`: el guion calcula lo mismo, pero cual decide se fija aqui.

## Como se corre (el operador, el 20 dic, una vez)
```
bash investigacion/2026-12/evalua.sh /datos/externo/muestra-intacta
```
Sale el veredicto por pantalla y quedan `RESULTADO.md`, `resultado.json`, `manifiesto_entrada.tsv` y el detalle por operacion en
`$HOME/evalua-t46-salida` (o en el directorio que se pase como segundo argumento). Tarda ~2 min (55 s con tres monedas).
Si ya existe un `RESULTADO.md` en la salida, se niega: no se repite. Probado antes del 19 con los zip de BTC/ETH/SOL del mismo
formato (`/datos/externo/binance-vision`, tercer argumento `BTCUSDT,ETHUSDT,SOLUSDT`): corre a la primera, da REFUTA
(`D = +0,20` [+0,13; +0,27] en 2022-2026) y se niega a una segunda corrida y a un directorio sin permiso de lectura.

## Limites conocidos de la evaluacion
- Si el funding de la muestra no cubre diciembre de 2026 (en BTC/ETH/SOL los ficheros mensuales acaban en noviembre), las
  operaciones de diciembre salen de las cifras netas: se ve en «N efectivo / bruto».
- Una moneda necesita >= 180 dias con prevision en el ano anterior: las listadas a finales de 2020 (AVAX) solo son evaluables
  desde 2023. Con menos de 5 monedas evaluables el resultado es INCONCLUSO.
- Deslizamiento supuesto, no medido (no hay libro historico): afecta igual a los dos esquemas, no a su diferencia.
- La sigma diaria no lleva el perfil horario (la hora de inicio cambia la varianza de 4 h hasta ~2,5 veces): afecta a S4, no a H.
