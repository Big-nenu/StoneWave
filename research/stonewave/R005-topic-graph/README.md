# R005 — Identidades, ramas y conexiones compartidas
2026-12-04. Experimentos aislados, sin cambios al motor. EmbeddingGemma-2:270m real; NumPy, sin dependencias nuevas. Datos sintéticos.
## Primera prueba
corpus.py, bench_graph.py, topic-graph-20261204.json. 18 textos de calibración, 48 de prueba (4 raíces, 12 ramas esperadas), 34 preguntas (24 de una fuente, 6 de dos, 4 sin respuesta). Falla importante: descubridor de R004 ignoraba tokens capitalizados que solamente aparecen al inicio de frase. En este corpus los nombres de los proyectos están al inicio, por lo que se detectaron SQLite/MCP en vez de proyectos. F1 de ramas .053, inválido como arquitectura. Se conserva resultado.
## Corrección diagnóstica
bench_graph_revised.py, topic-graph-revised-20261204.json. Se incluyen tokens capitalizados al inicio de frase. Mismo corpus (no validación independiente). Descubre cuatro raíces correctas, 12 recuerdos cada una. Umbrales calibrados en 18 textos separados, sin número de ramas esperado.
- Agrupamiento dentro de cada identidad con texto completo: 24 ramas, F1 por pares .431.
- Enmascarar nombre del proyecto antes de agrupar: 14 ramas, F1 .554, 12 esperadas. Mezcla permisos, recuperación e integración en Arce, por ejemplo. No suficiente para taxonomía obligatoria.
- Enlaces compartidos detectados por palabras capitalizadas: SQLite (tres raíces), MCP (dos raíces). No implica causalidad ni equivalencia de datos.
| Método | Completo top3 (24 simples) | Completo top3 (6 cruces) | Top1 simples |
|---|---:|---:|---:|
| Global coseno |21|6|17|
| Filtro por identidad nombrada |21|6|17|
| Filtro por mejor rama |22|5|20|
| Grafo suave (bonos .05 identidad/.025 rama) |22|6|19|
Los cuatro métodos devuelven candidatos para preguntas desconocidas; esto mide recuperación, no suficiencia/respuestas. Los bonos son experimentales y no confianza. Grafo suave no excluye resultados globales. Latencia registrada de ranking sobre vectores precalculados, no extremo a extremo. Consulta enmascarada usa vector adicional para ramas; coste no aislado en ranking.
## Corpus nuevo: enlaces directos
bench_direct_links.py, direct-links-20261204.json. 30 recuerdos, tres proyectos, 16 preguntas (9 de una fuente, 5 de dos, 2 desconocidas). Descubre tres raíces. Enlaces directos de concepto a referencias canónicas sin ramas intermedias, mismo presupuesto top3. Reutiliza umbral .725 y bonos fijos, pero rama se puntúa usando consulta completa (sin segundo embedding).
Global 13/14 completos, identidad suave 13/14, ramas suaves 14/14, enlaces directos 13/14. Beneficio pequeño en muestra pequeña. Enlaces hallados: Gemma, JSON, MCP, Python, SQLite y falso concepto "Para" por mayúscula inicial. La corrección de raíz introduce ruido de términos comunes; no adoptar vocabulario por capitalización como mecanismo definitivo. Sin pruebas de alias, nombres sin mayúsculas, entidades sin nombre, estabilidad de identidad ni escala.
## Decisión
No imponer árbol jerárquico; usar como hipótesis de organización/expansión suave, mantener búsqueda global disponible. Investigar extracción de conceptos y agrupación múltiple por evidencia. El prototipo no reemplaza mesa ni recuperación de SW. Siguiente R006 atención independiente de clasificación persistente.
