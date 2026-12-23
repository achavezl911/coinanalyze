"""Las cinco preguntas propias salen de un sorteo hecho ANTES de medir: numeros de pregunta (B01-B16) y de angulo (A01-A12) del banco comun.

Mismo procedimiento que el banco (sorteo.py de los insumos), con la semilla de este encargo. Aqui solo van los numeros: el texto del banco no es publico.
"""
import random

r = random.Random(32052)
for i, (b, a) in enumerate(zip(r.sample(range(16), 5), r.sample(range(12), 5), strict=True), 8):
    print(f"T59-Q{i}: B{b + 1:02d} x A{a + 1:02d}")
