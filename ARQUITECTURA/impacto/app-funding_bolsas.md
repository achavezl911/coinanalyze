# Impacto · `app/funding_bolsas.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

20 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_es`](#-es) | 167 | 3 | **0** | 0 | **3** |
| [`_hora`](#-hora) | 159 | 3 | **0** | 0 | **3** |
| [`_r`](#-r) | 163 | 3 | **0** | 0 | **3** |
| [`atrasado`](#atrasado) | 70 | 3 | **0** | 0 | **3** |
| [`completa`](#completa) | 56 | 3 | **0** | 0 | **3** |
| [`media_8h`](#media-8h) | 89 | 3 | **0** | 0 | **3** |
| [`pagos_por_bolsa`](#pagos-por-bolsa) | 213 | 3 | **0** | 0 | **3** |
| [`tocaba`](#tocaba) | 64 | 3 | **0** | 0 | **3** |
| [`ventana`](#ventana) | 77 | 3 | **0** | 0 | **3** |
| [`_junta`](#-junta) | 171 | 2 | **0** | 0 | **2** |
| [`_desvios`](#-desvios) | 329 | 1 | **0** | 0 | **1** |
| [`_perpetuo`](#-perpetuo) | 341 | 1 | **0** | 0 | **1** |
| [`_previsto`](#-previsto) | 220 | 1 | **0** | 0 | **1** |
| [`base_trimestrales`](#base-trimestrales) | 363 | 1 | **0** | 0 | **1** |
| [`carry_bolsas`](#carry-bolsas) | 282 | 1 | **0** | 0 | **1** |
| [`casos_de_la_regla`](#casos-de-la-regla) | 111 | 1 | **0** | 0 | **1** |
| [`funding_bolsas`](#funding-bolsas) | 239 | 1 | **0** | 0 | **1** |
| [`percentil`](#percentil) | 94 | 1 | **0** | 0 | **1** |
| [`regla`](#regla) | 106 | 1 | **0** | 0 | **1** |
| [`vencimiento`](#vencimiento) | 138 | 1 | **0** | 0 | **1** |

## _es

`app/funding_bolsas.py:167` · clave completa `app.funding_bolsas._es`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 6 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _hora

`app/funding_bolsas.py:159` · clave completa `app.funding_bolsas._hora`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 11 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _r

`app/funding_bolsas.py:163` · clave completa `app.funding_bolsas._r`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 8 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## atrasado

`app/funding_bolsas.py:70` · clave completa `app.funding_bolsas.atrasado`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 5 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## completa

`app/funding_bolsas.py:56` · clave completa `app.funding_bolsas.completa`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## media_8h

`app/funding_bolsas.py:89` · clave completa `app.funding_bolsas.media_8h`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 6 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## pagos_por_bolsa

`app/funding_bolsas.py:213` · clave completa `app.funding_bolsas.pagos_por_bolsa`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 6 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## tocaba

`app/funding_bolsas.py:64` · clave completa `app.funding_bolsas.tocaba`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## ventana

`app/funding_bolsas.py:77` · clave completa `app.funding_bolsas.ventana`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 6 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _junta

`app/funding_bolsas.py:171` · clave completa `app.funding_bolsas._junta`

**Radio exacto: 2 rutas** de 108 · **cota superior: 2** (igual al exacto)

### Por llamada — 2 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)
- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _desvios

`app/funding_bolsas.py:329` · clave completa `app.funding_bolsas._desvios`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _perpetuo

`app/funding_bolsas.py:341` · clave completa `app.funding_bolsas._perpetuo`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _previsto

`app/funding_bolsas.py:220` · clave completa `app.funding_bolsas._previsto`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## base_trimestrales

`app/funding_bolsas.py:363` · clave completa `app.funding_bolsas.base_trimestrales`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## carry_bolsas

`app/funding_bolsas.py:282` · clave completa `app.funding_bolsas.carry_bolsas`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## casos_de_la_regla

`app/funding_bolsas.py:111` · clave completa `app.funding_bolsas.casos_de_la_regla`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## funding_bolsas

`app/funding_bolsas.py:239` · clave completa `app.funding_bolsas.funding_bolsas`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## percentil

`app/funding_bolsas.py:94` · clave completa `app.funding_bolsas.percentil`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/funding/bolsas`](../rutas/api-funding-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## regla

`app/funding_bolsas.py:106` · clave completa `app.funding_bolsas.regla`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## vencimiento

`app/funding_bolsas.py:138` · clave completa `app.funding_bolsas.vencimiento`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/base/trimestrales`](../rutas/api-base-trimestrales.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

