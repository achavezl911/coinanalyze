# Diseño: qué hace falta para que la lectura de 2027-09-24 y la de 2028-12-24 se puedan hacer

El envoltorio está hecho (`scripts/`). Lo que sigue es lo que hay que tener listo antes. Nada de esto va a producción ni al bot hasta que pase la compuerta de datos de 72 h.

## 1. Lo que tiene que empezar ya

| Qué | Por qué no puede esperar | Tamaño |
|---|---|---|
| **La lista de huecos, mes a mes**, desde el 2026-11-22 (31 días de mirada atrás) | saber si un día trae operaciones repetidas pide los números de operación, y la cinta cruda no se guarda para siempre | menos de 10 KB al mes |
| **La cinta derivada después del 2026-11-12** (seis mercados, tres monedas) con la misma versión de `investigacion/historia` | hoy acaba ahí: sin ella no hay ni cobertura ni los 7 y 30 días de antes del primer día futuro | ~2 MB por día las velas de 1 min |
| **Los segundos de BTC de 2027-03 y 2027-06** (Binance futuros y contado) | son 2 de las 32 celdas; no los hace `base.py` sino la rejilla del estudio de contexto; sin ellos `confirma.py` solo se cae a la mitad, con tablas ya escritas y sin sello | ~130 MB en total |
| **La profundidad pública de BTC**, un fichero por día | si un día no se baja, ese día no tiene libro | ~0,5 MB por día |

## 2. La lista de huecos (contrato)

`huecos/<lectura>.tsv`, columnas `clase tipo moneda mercado desde hasta fuente`, UTC, `desde` dentro y `hasta` fuera.
- `revisado`: ese tipo se ha mirado entero en ese tramo, con `*` en moneda y mercado. Sin una fila por cada tipo (`cinta`, `precio`, `oi`, `libro`) que cubra de 2026-11-22 al final, no se lee.
- `hueco`: `cinta` (seis mercados), `precio` (`bin_perp`, `bin_spot`), `oi` (`bin_perp`), `libro` (`bin_perp`). Un día de Binance al que le FALTAN operaciones lleva dos filas, cinta y precio (de ahí se leen los precios); uno con operaciones repetidas, o de otra bolsa, solo cinta.
- `fuente`: la prueba (razón entre cinta y velas, números repetidos, minutos a cero, fichero que falta). Quien la escribe no ha visto ninguna cifra del tramo futuro.
- Las dos listas están ya con su cabecera y ninguna fila: `mira` funciona y `lee` se niega.

La puede escribir el contraste mensual que ya se diseñó con la reparación de la cinta (`investigacion/historia`, ramas de reparación): es quien ve los números de operación. Aquí no se repite.

## 3. Un congelado nuevo

`estudio/tfluc.json` es del estudio, no del envoltorio: huellas de 16 ficheros, 36 celdas con su fecha y su mínimo, ventana, cobertura y meses de segundos. Si al reparar la cinta se vuelve a congelar alguna celda:
1. el estudio cambia `CONGELADO.tsv` (y lo que toque) y lo anota con su `registra.py`, como hasta ahora;
2. corre `tconf/scripts/estudio.py sella`: cambia ese fichero y ninguno más;
3. se guarda en git. Hasta entonces el envoltorio no arranca.
Solo hay que escribir código si entra una **familia** que no existe hoy: `cuentas.py` se niega a contar lo que no conoce.

## 4. Datos que se podrían enseñar (sin pantalla)

`GET /api/estudios/lecturas` → `{lectura, desde, hasta, estado: "sin leer"|"abierta"|"hecha", dias_quitados: [{dia, serie, motivo}], celdas: [{id, n, n_ef, minimo, llega, desde_cuando}], motivos_para_no_leer: []}`. Es lo que ya
deja `mira` en `MIRADA.tsv` y `DIAS.tsv`: un fichero de unos 10 KB que se lee, sin tabla nueva ni cálculo en vivo. Nunca lleva un efecto, un signo ni una probabilidad mientras el estado no sea «hecha».

Aviso si una celda se queda corta: «Al ritmo de hoy, **quizá** no haya casos bastantes para comprobar la parte de {celda} en septiembre de 2027: van {n} de {minimo}. No dice nada de si se cumple o no.»

## 5. Coste

`mira`: un minuto con la base hecha (la de 2028, unos diez con la máquina ocupada); hacer la base, entre 5 y 30 según la carga. `lee`: 3 minutos para 2027 sin huecos y 5 con ellos (mide dos veces). Memoria, menos de 5 GB; disco, 1,7 GB para 2027 y 2 GB para 2028.

## 6. Plan

| PR | Tamaño | Qué | Hecho cuando |
|---|---|---|---|
| 1 | S | esta rama en `main` | las pruebas rápidas pasan en la máquina que leerá, y `mira 2027-09-24` arranca |
| 2 | M | la cinta derivada desde el 2026-11-13, con el contraste mensual que escribe la lista | `mira` dice «revisado hasta» el último mes cerrado en los cuatro tipos, el día 5 de cada mes |
| 3 | S | los segundos de 2027-03 y 2027-06 | `mira` cuenta 61 días en C18 y C19 antes del 2027-07-15 |
| 4 | S | `mira` una vez al mes, guardado | hay una mirada por mes y ninguna celda baja de su mínimo sin que se sepa ese mes |
| 5 | S | la ruta de la sección 4 | responde con el fichero de `mira` y una prueba busca en ella las cifras de una lectura inventada y no encuentra ninguna |

Reutiliza `tfluc/scripts/confirma.py:47` (`veredicto`), `:58` (`cobertura`), `:75` (`corre`) y `:30` (`puede`), y las piezas que definen un caso en `empuje.py`, `f.py`, `gq.py` y `r.py`.
