# ARQUITECTURA de investigacion/2026-12

Investigacion de diseno: nada de aqui lo importa `app/` ni corre en produccion. Solo agregados; el detalle por evento y los
datos estan en `/datos/investigacion/fable-1216/` (privado; inventario con sha256 en `HASHES.tsv`).

## Flujo
```
/datos/externo/binance-vision (zip 1 min, funding) ─┐
/datos/corte-produccion-20261215 (csv.gz)           ├─> scripts/construye_comun.py ─> comun/k1m_<SYM>.npz, har_<SYM>.tsv (privado)
/datos/derivados/v2 (Parquet de T42)                ┘         │
        │                                                     ├─> W1  scripts/w1_*.py|sh ─────────> REPRODUCCION.tsv
        │                                                     ├─> W4  scripts/t46.py + w4_t46.py ─> w4/t46_*.tsv ─> HIPOTESIS.tsv (familia T46)
        │                                                     ├─> W6  scripts/evalua.py + evalua.sh (congelados) ─> veredicto del 20 dic
        └─> modulos de subagente (m1, m2, mercados-t32, t26, t41): preregistro -> scripts -> tablas -> RESULTADOS.md + HIPOTESIS.tsv
                                                              └─> scripts/contraste*.py (el principal recalcula una cifra clave de cada uno)
scripts/ensambla.py ─> HIPOTESIS.tsv, PREREGISTROS.tsv, preregistro/<modulo>.md, HASHES.tsv
```

## Piezas
| Ruta | Que es | Quien |
|---|---|---|
| `INFORME.md`, `NEGATIVOS.md`, `TRASPASO.md` | decision por modulo, lo que no salio, como seguir | principal |
| `REPRODUCCION.tsv` | cada cifra de #32, #32-R1, #33, #34a/b/c: original, replica, diferencia, causa | principal |
| `HIPOTESIS.tsv` | TODAS las hipotesis y variantes (tambien descartadas y exploratorias), con p bruta y de Holm | ensamblado |
| `PREREGISTROS.tsv`, `preregistro/` | sha256 y hora UTC de cada preregistro, anteriores a la primera corrida | todos |
| `CONGELADO.md`, `CONGELADO.sha256`, `evalua.sh` | hipotesis, criterio y guion unico de la validacion del 20 dic | principal |
| `replica-a-ciegas/` | protocolo, definiciones, entradas con hash y plantilla SIN resultados | principal |
| `scripts/lib_medidas.py` | funciones comunes: lectura de zip, RV, HAR expansivo, primer toque, ES, bootstrap por bloques, Holm | principal (CONGELADO) |
| `scripts/t46.py`, `scripts/evalua.py` | simulacion de barreras y evaluacion congelada | principal (CONGELADOS) |
| `scripts/w1_*`, `scripts/w4_t46.py`, `scripts/contraste*.py`, `scripts/ensambla.py`, `scripts/extrae_sql.py` | replica, diseno de T46, contrastes y ensamblado | principal |
| `sql/` | consultas DuckDB extraidas literalmente de los guiones | principal |
| `pruebas/test_medidas.py` | pytest: primer toque con empate, sigma al entrar sin mirar adelante, bootstrap con semilla, etc. | principal |
| `w4/` | tablas agregadas de T46 (diseno y sellado) | principal |
| `m1/`, `m2/`, `mercados-t32/`, `t26/`, `t41/` | un modulo por subagente: preregistro, guiones, tablas, RESULTADOS.md, HIPOTESIS.tsv, COMANDOS.sh | subagentes |
| `COMANDOS.sh`, `entorno.txt`, `HASHES.tsv` | lo corrido en orden, `pip freeze`, sha256 de cada fichero privado | principal |
| `ruff.toml` | lint local: solo errores reales (el codigo congelado no se reformatea) | principal |

## Dependencias y limites
- Python del entorno `/opt/investigacion/venv` (`entorno.txt`): numpy y DuckDB 2.0; `evalua.py`, `t46.py` y `lib_medidas.py` solo
  necesitan numpy. Los modulos usan ademas pandas/pyarrow donde lo declaran.
- Nada lee `/datos/derivados/v1` (codigo viejo). `/datos/historia` (cinta cruda) solo lo abrio M2 para los minutos ambiguos.
- `pyproject.toml` limita pytest a `tests/`: `pruebas/` no entra en la CI del repo; se corre a mano (`COMANDOS.sh`, paso 4).
- Cada modulo de subagente reimplementa lo que necesita; lo comun (`comun/har_<SYM>.tsv`, `k1m_<SYM>.npz`) lo genera el principal.
  Los contrastes del principal no leen salidas de los modulos: parten del dato y de la definicion escrita.
- Puntos ciegos: no hay libro de ordenes historico (deslizamiento = supuesto); el funding mensual de Binance Vision acaba en
  2026-11; el corte publico v2 acaba el 2026-11-12; la cinta tiene dias enteros sin operaciones con `cobertura = 1` (ver m1/).
