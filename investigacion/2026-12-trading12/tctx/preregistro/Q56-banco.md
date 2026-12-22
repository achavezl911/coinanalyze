# Preregistro Q56 · Preguntas del banco T56-Q1..Q5 (familia Holm propia, m = 5)

Reglas comunes en A-eventos.md. Un contraste principal por pregunta en ajuste; seleccion confirma el signo. sigma(w) = raiz de (w x varianza
media por minuto de las 24 h anteriores al aviso). beta = covarianza / varianza de rendimientos de 5 min de los 7 dias anteriores. Todo aviso
se fecha al cierre del minuto (o segundo) que lo completa. Separacion minima entre avisos de una familia: 60 min. Sesion por hora de Nueva
York: EE. UU. 09:30-16:00 de lunes a viernes; fin de semana = sabado y domingo UTC; Asia 00-08 UTC y Europa 08 UTC-09:30 NY de lunes a
viernes; el resto, noche.

## T56-Q1 · ¿ETH completa el movimiento de BTC?
Aviso: |r de 15 min de BTC| >= 3 sigma(15). Hueco g = beta x r_BTC - r_ETH en el sentido de BTC. g <= 0: «ya lo hizo». Si g > 0: exito si en los 60 min
siguientes un maximo o minimo de 1 min de ETH avanza g desde el precio del aviso. Principal: P(exito) menos P(exito) en instantes de control
(misma hora y dia de Nueva York, +-1..8 semanas, sin aviso de BTC en +-2 h, misma distancia g / sigma(60) de ETH). Segundo control, que
decide la lectura: el espejo, P(ETH recorre g EN CONTRA en los mismos 60 min). Si no gana al espejo, lo que hay es volatilidad, no «ETH completa».
Por sesion y fin de semana (descriptivo, con n). SOL como replica.

## T56-Q2 · cascada de largos en BTC y movimiento de ETH y SOL
Caida: r de 15 min de BTC <= -3 sigma(15). «Con cascada»: el OI de BTC en contratos cae en esos 15 min mas que el percentil 10 de los cambios de 15 min de
los 30 dias anteriores; «sin cascada»: el OI no cae (cambio >= 0). El OI se conoce 5 min tarde: el aviso es t + 5 min y ahi empieza la medida.
Emparejado uno a uno sin reemplazo por |r| / sigma (tolerancia 0,5) y tercil de volatilidad. Principal: ln del recorrido de ETH en los 60 min
siguientes (max - min, en sigma(60) de ETH) con cascada menos sin cascada. SOL replica. La caida de OI es un INDICIO: se coteja contra
liquidaciones publicas (dia 1 de cada mes) y agregadas (desde 2026-08-18): rango de Spearman y tasa de aciertos.

## T56-Q3 · BTC empieza a caer por futuros: ¿cuanto tiempo hay?
Segundos, en los 12 meses de C2. Aviso: r de 30 s del perpetuo de BTC <= -6 sigma(30 s) (sigma de la hora anterior) con flujo neto vendedor en el perpetuo y la prima
perpetuo - spot cayendo en esos 30 s («por futuros»). Separacion minima 15 min. Movimiento de ETH = de su precio 30 s antes del aviso a su minimo en los 15 min
siguientes al aviso. Tiempo = segundos desde el aviso hasta que ETH lleva la mitad (negativo: ya la llevaba). Lo que queda por salvar = rendimiento
de ETH desde el aviso + 5 s hasta + 15 min. Principal: media de lo que queda (con signo; < 0 = salir ahorra). Se publica con retrasos de 1, 5, 30 y 60 s y
contra el coste de la salida (5,5 pb + 0,5 + 0,25). Control: caidas iguales de BTC que NO van por futuros, e instantes al azar de la misma hora.

## T56-Q4 · correlacion con volumen fuerte
Ventanas de 60 min sin solape. Rafaga: volumen de BTC (perpetuo) >= percentil 90 de la misma hora UTC en los 30 dias anteriores. Correlacion BTC-ETH con 60
rendimientos de 1 min. La correlacion sube sola cuando la varianza sube: se corrige (i) emparejando cada rafaga con la ventana sin rafaga de
varianza realizada de BTC mas parecida dentro de +-30 dias y el mismo tercil (tolerancia 20 %); (ii) con la formula de sesgo por varianza condicionada. Principal: z de Fisher en
rafaga menos en pareja (i). Se publica tambien la diferencia sin corregir, para que se vea el sesgo. Por tercil.

## T56-Q5 · cuando BTC sube, ¿SOL sube porque la compran o porque se cierran cortos?
Horas UTC sin solape desde 2021-12 (OI de SOL en contratos de Binance). Subida conjunta: r de 60 min de BTC y de SOL >= 1 sigma(60) de cada uno. Cierre de cortos =
el OI de SOL cae en esa hora; compra nueva = sube. Principal: fraccion con OI cayendo en subidas conjuntas menos en subidas de SOL sin BTC (|r_BTC| < 0,5
sigma), emparejadas por r / sigma de SOL (tolerancia 0,25). Ademas: flujo neto spot y perpetuo de SOL en unas y otras.
