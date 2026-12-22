# Preregistro B · Estacionalidad (T54)

Escrito antes de calcular ningun resultado. Reglas comunes en A-eventos.md. Todo lo de aqui es, como mucho, DESCRIPTOR. La direccion del precio por
hora o dia de la semana NO se repite: ya medida, 0 de 279 pasan (investigacion/2026-12/NEGATIVOS.md, Mercados / T32).

## Variables, por hora UTC y activo (Binance perpetuo)
V = ln(volumen en USD de la hora / media horaria de los 30 dias anteriores). S = ln(volatilidad de la hora / media de los 30 dias anteriores),
volatilidad = raiz de la suma de cuadrados de rendimientos de 1 min. F = flujo neto agresor / volumen de la hora. O = cambio % del OI en contratos en la
hora. Una hora con menos del 95 % de minutos no cuenta.

## B1 · ¿El perfil del ano anterior sirve para el siguiente? (familia Holm B1, 3 activos x 4 variables x 2 perfiles = 24)
Perfil horario (24 horas UTC) y semanal (7 dias). Principal: ganancia = error cuadratico de una constante (la media del ano anterior) menos el
del perfil del ano anterior, dividido por el primero, evaluada en el ano siguiente (R2 fuera de muestra). Ajuste: perfiles 2020..2022 evaluados en 2021..2023.
Seleccion: perfil de 2023 evaluado en 2024-01..2025-06. Hipotesis: > 0. Refuta: IC que incluye 0 o signo cambiado.

## B2 · ¿Que reloj manda, UTC o Nueva York? (familia Holm B2, 3 activos x 2 variables V y S = 6)
Solo de lunes a viernes, 12:00-22:00 UTC. Error del perfil por hora de Nueva York menos error del perfil por hora UTC, los dos hechos con el ano
anterior. Negativo = manda Nueva York.

## Descriptivo
Tabla hora x variable y dia x variable con IC, por ano; sesiones con los cortes que ya usa /api/orderflow/sesiones (dia, Asia 00-08, Europa 07-16, EE. UU.
13:30-20:00 UTC) y con el corte de Nueva York (09:30-16:00); por tercil de volatilidad (calma, medio, movido); correlacion de rangos entre anos; error
tipico de usar la cifra de un ano en otro. Lo que en F u O no se distinga de 0 se dice que no se distingue de 0.
