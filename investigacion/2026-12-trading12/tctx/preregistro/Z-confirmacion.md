# Protocolo Z · Confirmacion con datos futuros (cerrado el 2026-12-22, antes de que exista el primero)

Muestra limpia: desde 2026-12-23T00:00Z. Nada de lo medido aqui la ha visto. Lo que se confirma esta en CONGELADO.tsv (31 celdas): lo que paso
ajuste y seleccion y ademas mantuvo el signo en el tramo ya usado; de lo externo (T34b), las tres celdas del mismo dia que pasaron.
Lo que salio RUIDO no se vuelve a mirar: buscar otro umbral con datos nuevos seria empezar otra vez.

## Que se mide
La misma cuenta, con el mismo codigo (scripts/confirma.py llama a las funciones del estudio, no a una copia): eventos A1, C1, C4a a C4c, T56-Q1, Q4 y Q5, y B1
con el perfil del ano natural anterior. Prueba de que es la misma: `confirma.py --ensayo` da las 31 cifras ya publicadas del tramo usado.

## Cuando se lee
Una sola vez por celda, en la fecha escrita en CONGELADO.tsv, con datos hasta ESA fecha aunque la lectura se haga despues. La fecha es el primer 1 de enero
o 1 de julio con 12 meses de datos, 12 eventos (los de eventos) y 80 % de potencia para un efecto del 70 % del menor de los medidos en ajuste,
seleccion y tramo usado. Antes de la fecha el programa solo dice que no toca; no calcula ni ensena nada. Si falta mas del 5 % de las velas, no se lee.
Hay celdas con fecha en 2030 o despues (correlacion de 30 dias contra historia, dolar, OI por hora): se dice asi en vez de leerlas sin potencia.

## Regla
- CONFIRMA: mismo signo que lo congelado y p bilateral (bloques de mes; de 20 dias de mercado en C4; 10.000 replicas, semilla 32052) por el numero de
  celdas del grupo (Bonferroni: no depende de en que fecha cae cada una) < 0,05.
- NO CONFIRMA: todo lo demas. La celda baja a RUIDO y se retira de donde se este ensenando.
- SIN DATO: no hay para calcular. No es ni una cosa ni la otra.
CONFIRMA deja la celda en DESCRIPTOR sin asterisco. No la sube a CANDIDATA: ninguna de las 31 dice hacia donde va el precio.

## Que hace falta para poder leer
Velas de 1 min, metricas de OI y financiacion publicas al dia; captura propia de spot por minuto; external_macro_observation exportada; calendario del ano nuevo
en resultados/eventos.tsv (hoy llega a 2027-12). Con TCTX_DIAS (dias desde 2020-01-01) y TCTX_DATOS (carpeta nueva) se corre base.py y despues confirma.py.
