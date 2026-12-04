# R006 — Control temporal de atención
2026-12-04, investigación aislada. 41 mensajes nuevos sintéticos en seis sesiones, cuatro identidades descubiertas en corpus R005 revisado. Candidatos describen textos originales del corpus, no etiquetas esperadas. Comparación con R004 (umbrales .725/.02; sesgo .06). Las consultas ahora usan prefijo de consulta en vez de documento; umbral de baselines no recalibrado, de modo que no demuestra superioridad sobre una búsqueda semántica optimizada.
bench_attention.py: D1 /v1/systemone, 41 decisiones, 0 errores, mediana 132.06 ms. Nemotron/Gemma rechazaron endpoint (41 fallos cada uno); NO contar esos fallos como precisión de modelo. bench_attention_generators.py usa /api/generate, schema enum, temperatura 0, ctx4096, predict40. Cada modelo recibe identidad previa que él mismo eligió y hasta 3 mensajes previos, no foco oracle. 41 decisiones cada uno, 0 errores.
| Método | Nombrado 9 | Continúa 17 | Cambio implícito 6 | Fuera 4 | Ambiguo 3 | Desconocido 2 | Total 41 | Activaciones equivocadas |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Aislado |9|0|0|4|3|2|18|0|
| Arrastre |9|11|0|0|1|2|23|18|
| Sesgo |9|7|0|4|2|2|24|5|
| D1 |9|12|1|4|2|1|29|8|
| Nemotron |9|14|6|4|3|1|37|3|
| Gemma |9|15|4|4|3|1|36|3|
Medianas decisiones Nemotron 259.10 ms, Gemma 413.40 ms (no incluye embeddings/contexto del agente ni carga integral; ejecución generadores 59.39s). attention-20261204.json, attention-generators-20261204.json. Nemotron falla "Que muestre primero la ruta" (sin foco), "El modelo local funciona bien" (Opalo sin contexto), "Y cambia el color de la terminal" (Opalo en lugar de Arce), "Prueba de nuevo" (Junco en lugar de Arce). Gemma comete tres activaciones equivocadas y dos cambios implícitos pendientes. No se han evaluado candidatos en gran escala, alias, múltiples focos simultáneos (caso ambiguo se abstiene), contexto largo, nombres desconocidos, robustez en conversaciones reales.
## Decisión
Vale la pena probar un controlador de foco basado en modelo intercambiable, opcional y temporal, no gestor de memorias. No adoptar Nemotron como requisito. D1 rápido pero peor para cambios implícitos en esta muestra. Buscar selección dinámica de candidatos y calibrar baselines antes de decidir. No convertir foco inferido en pertenencia permanente, no reforzar energía de modo irreversible ni restringir recuperación global. Sin escrituras de memoria ni cambios en SW/SA.
