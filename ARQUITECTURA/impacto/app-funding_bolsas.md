# Impacto · `app/funding_bolsas.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

24 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_dos`](#-dos) | 188 | 3 | **0** | 0 | **3** |
| [`_es`](#-es) | 184 | 3 | **0** | 0 | **3** |
| [`_hora`](#-hora) | 176 | 3 | **0** | 0 | **3** |
| [`_r`](#-r) | 180 | 3 | **0** | 0 | **3** |
| [`atrasado`](#atrasado) | 75 | 3 | **0** | 0 | **3** |
| [`corregidos`](#corregidos) | 256 | 3 | **0** | 0 | **3** |
| [`media_8h`](#media-8h) | 94 | 3 | **0** | 0 | **3** |
| [`tocaba`](#tocaba) | 69 | 3 | **0** | 0 | **3** |
| [`ventana`](#ventana) | 82 | 3 | **0** | 0 | **3** |
| [`_junta`](#-junta) | 194 | 2 | **0** | 0 | **2** |
| [`completa`](#completa) | 61 | 2 | **0** | 0 | **2** |
| [`pagos_por_bolsa`](#pagos-por-bolsa) | 249 | 2 | **0** | 0 | **2** |
| [`_cuenta`](#-cuenta) | 127 | 1 | **0** | 0 | **1** |
| [`_desvios`](#-desvios) | 452 | 1 | **0** | 0 | **1** |
| [`_historia`](#-historia) | 290 | 1 | **0** | 0 | **1** |
| [`_perpetuo`](#-perpetuo) | 464 | 1 | **0** | 0 | **1** |
| [`_previsto`](#-previsto) | 336 | 1 | **0** | 0 | **1** |
| [`base_trimestrales`](#base-trimestrales) | 486 | 1 | **0** | 0 | **1** |
| [`carry_bolsas`](#carry-bolsas) | 402 | 1 | **0** | 0 | **1** |
| [`funding_bolsas`](#funding-bolsas) | 355 | 1 | **0** | 0 | **1** |
| [`historia_por_bolsa`](#historia-por-bolsa) | 316 | 1 | **0** | 0 | **1** |
| [`percentil`](#percentil) | 99 | 1 | **0** | 0 | **1** |
| [`regla`](#regla) | 111 | 1 | **0** | 0 | **1** |
| [`vencimiento`](#vencimiento) | 155 | 1 | **0** | 0 | **1** |

## _dos

`app/funding_bolsas.py:188` · clave completa `app.funding_bolsas._dos`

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

## _es

`app/funding_bolsas.py:184` · clave completa `app.funding_bolsas._es`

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

## _hora

`app/funding_bolsas.py:176` · clave completa `app.funding_bolsas._hora`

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

<sub>k=0 es exacto. La cota k<=2 sube por 14 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _r

`app/funding_bolsas.py:180` · clave completa `app.funding_bolsas._r`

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

<sub>k=0 es exacto. La cota k<=2 sube por 9 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## atrasado

`app/funding_bolsas.py:75` · clave completa `app.funding_bolsas.atrasado`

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

## corregidos

`app/funding_bolsas.py:256` · clave completa `app.funding_bolsas.corregidos`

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

## media_8h

`app/funding_bolsas.py:94` · clave completa `app.funding_bolsas.media_8h`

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

`app/funding_bolsas.py:69` · clave completa `app.funding_bolsas.tocaba`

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

`app/funding_bolsas.py:82` · clave completa `app.funding_bolsas.ventana`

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

`app/funding_bolsas.py:194` · clave completa `app.funding_bolsas._junta`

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

## completa

`app/funding_bolsas.py:61` · clave completa `app.funding_bolsas.completa`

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

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## pagos_por_bolsa

`app/funding_bolsas.py:249` · clave completa `app.funding_bolsas.pagos_por_bolsa`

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

## _cuenta

`app/funding_bolsas.py:127` · clave completa `app.funding_bolsas._cuenta`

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

## _desvios

`app/funding_bolsas.py:452` · clave completa `app.funding_bolsas._desvios`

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

## _historia

`app/funding_bolsas.py:290` · clave completa `app.funding_bolsas._historia`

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

## _perpetuo

`app/funding_bolsas.py:464` · clave completa `app.funding_bolsas._perpetuo`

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

`app/funding_bolsas.py:336` · clave completa `app.funding_bolsas._previsto`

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

`app/funding_bolsas.py:486` · clave completa `app.funding_bolsas.base_trimestrales`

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

`app/funding_bolsas.py:402` · clave completa `app.funding_bolsas.carry_bolsas`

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

## funding_bolsas

`app/funding_bolsas.py:355` · clave completa `app.funding_bolsas.funding_bolsas`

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

## historia_por_bolsa

`app/funding_bolsas.py:316` · clave completa `app.funding_bolsas.historia_por_bolsa`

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

## percentil

`app/funding_bolsas.py:99` · clave completa `app.funding_bolsas.percentil`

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

`app/funding_bolsas.py:111` · clave completa `app.funding_bolsas.regla`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/carry/bolsas`](../rutas/api-carry-bolsas.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 5 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## vencimiento

`app/funding_bolsas.py:155` · clave completa `app.funding_bolsas.vencimiento`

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

