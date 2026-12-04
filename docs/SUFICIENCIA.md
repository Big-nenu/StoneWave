# Evaluación de suficiencia — 2026-12-04
## Método
30 casos sintéticos nuevos, candidatos congelados (sin búsqueda vectorial): 17 completos, 9 desconocidos y 4 parciales. Se evalúa estado + cobertura de referencias necesarias. No se evalúa exactitud de una respuesta generada. Los casos negativos de sí/no se distinguen de preguntas por valores no registrados. Un valor no decidido puede ser contexto útil, no el valor solicitado. Las etiquetas esperadas nunca entran en el prompt.
Se comparó selector actual y auditor detallado con respuesta, faltantes, referencias y estado (Nemotron, LFM3 y Gemma4). Después se probó formato compacto ids + status en los mismos 30 casos; es exploración posterior, requiere un nuevo conjunto independiente para confirmar. No se cambió producción ni el selector normal.
## Resultados
| Variante | Estado correcto /30 | Estado y cobertura /30 | Estado y refs exactas /30 | Desconocido /9 | Parcial /4 | Falsa suficiencia /13 | Errores de formato | Mediana ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Nemotron actual |20|19|18|4|0|9|0|236.5|
| Nemotron auditor detallado |16|15|15|7|3|0|7|468.7|
| LFM3 1.7B auditor detallado |7|7|6|0|0|4|19|508.7|
| Gemma4 E4B auditor detallado |7|7|7|0|3|0|14|775.6|
| Gemma4 compacto |18|16|15|0|4|0|2|267.2|
| Nemotron compacto |22|21|20|5|3|2|0|215.5|

Cero falsas suficiencias no equivale a buen rendimiento cuando se rechazan muchas respuestas válidas o hay respuestas inconsistentes. El formato detallado no compensa la pérdida de cobertura. Nemotron compacto mejora 2 casos en estado/cobertura y reduce falsas suficiencias de 9 a 2; no demuestra resolución total. Aún confunde propiedades, interpreta datos relacionados como parciales y omite evidencia. Ejemplos s26: pregunta versión de biblioteca, devuelve versión del proyecto; s30: URL y versión del manual, confunde versión de aplicación. s27: negativa sobre decisión Linux se clasifica parcial. Latencias son de evaluación local, no tiempos de recuperación completa; carga de modelos variable. No afirmar generalización ni mejora sostenida con muestra pequeña.

## Archivos y reproducción
- tests/sufficiency_corpus.py
- py -3.14 -u tests/bench_sufficiency.py sufficiency-NUEVO.json
- py -3.14 -u tests/bench_sufficiency_compact.py sufficiency-compact-NUEVO.json
- Resultados: sufficiency-20261204.json y sufficiency-compact-20261204.json.
## Decisión
Conservar Nemotron actual como referencia. Formato compacto de tres estados es candidato experimental, no desplegado. No agregar segundo modelo permanentemente: primero validar en corpus independiente y en recuperación de extremo a extremo; conservar evidencia parcial y explicitar incertidumbre, sin inventar valores. Separar el estado de respuesta del éxito de encontrar un recuerdo. Investigar clasificación entrenada específicamente solo si estos resultados lo justifican. Mantener dreaming en espera.
