# R004 — Formación de temas y foco de atención
Fecha: 2026-12-04. Investigación aislada, sin cambios a StoneWave-unified, StoneWave, StoneAgent ni datos personales. Sin instalar dependencias. Usa NumPy y EmbeddingGemma-2:270m local mediante capa Embedder existente. Corpus sintéticos; etiquetas de evaluación no entran al algoritmo de descubrimiento, salvo uso de etiquetas para generar consultas enmascaradas en calibración.
## Hipótesis
Mesa de temas, no solo recuerdos; separar identidad persistente del tema, ramas tecnológicas compartidas, foco inmediato y energía de largo plazo. Un árbol puede salir de la mesa y reactivarse sin borrar datos. No se exige conservar esta arquitectura si pruebas no la justifican.
## Experimento 1: agrupamiento plano
corpus.py y bench_topics.py. 48 calibración, 60 test (seis temas), 8 proyecto nuevo, 6 cruces, 6 ambiguos. Semántica coseno, entidades candidatas por tokens capitalizados recurrentes (no lista de nombres), híbrido. Agrupamiento average-linkage sin número objetivo. Umbrales elegidos solo en calibración; test y nuevo proyecto se evalúan después. Nuevo proyecto se añade uno a uno sin conocer textos futuros. Matriz de similitud se recalcula con textos visibles; no es índice incremental eficiente.
| Método | Umbral | F1 cal | F1 test | Grupos test | Nuevo grupo puro | Cruces 2/2 | Ambiguos activados |
|---|---:|---:|---:|---:|---:|---:|---:|
| Semántico | .75 | .879 | .778 |12|8/8|5/6|2/6|
| Entidades | .175 | .955 | .820 |12|8/8|6/6|0/6|
| Híbrido (25% semántica) | .325 | .955 | .820 |12|8/8|6/6|0/6|
F1 por pares, no porcentaje de recuerdos correctos. Los tres métodos fragmentan los seis temas esperados y mezclan algunos recuerdos de tecnologías comunes. Resultados topic-discovery-20261204.json, 128 embeddings ~4844 ms. Cruces se puntúan por etiqueta mayoritaria del grupo únicamente para evaluación, no prueban relaciones causales.
## Experimento 2: identidades separadas de atributos compartidos
bench_anchors.py. Propuesta: descubrir candidatos a identidad por cobertura de nombres capitalizados recurrentes, escoger anclas que cubren al menos tres textos nuevos y 60% de sus apariciones; tecnologías compartidas suelen quedar fuera por baja cobertura residual. Asociación explícita puede incluir varios temas sin fusionarlos. Registros sin ancla: coseno medio con ejemplos anclados y margen sobre segundo candidato. Permitir abstención. Umbral .725 y margen .02 seleccionados en calibración con 48 textos enmascarados + 6 desconocidos, leave-one-out respecto a original; 5 correctos y 0 falsos, baja cobertura. Mapeo de grupos a etiquetas mayoritarias únicamente evaluación.
| Muestra | Anclas | Correctos | Mal asignados | Pendientes | Sin nombre correctos | Cruces | Ambiguos activados |
|---|---:|---:|---:|---:|---:|---:|---:|
| Desarrollo (reusa TEST) |6|58/60|0/60|2/60|4/6|6/6|1/6|
| Nueva (48 textos, nombres y tecnologías distintos) |6|39/48|0/48|9/48|3/12|3/3|1/6|
F1 de agrupamiento .966 y .787 respectivamente, contando pendientes como singletons; seis anclas no equivale a asignar todos los recuerdos. Error ambiguo: "Quiero cambiar SQLite por otra cosa." -> Quilla cuando no había contexto suficiente; en desarrollo "Lo probamos el fin de semana." -> Vela. Descubrimiento de Niebla por lotes tras 3 menciones (mínimo diseñado, no propiedad aprendida), 8/8 anclados al final. Sin estabilidad de IDs, detección de alias, nombres de varias palabras, minúsculas sistemáticas, homónimos, temas sin nombre, etiquetas jerárquicas ni datos reales. El algoritmo heurístico de mayúsculas es una hipótesis de investigación, no una regla semántica de producción. Corpus nombrado favorece anclas. No hay evidencia de que sea universal. topic-anchors-20261204.json.
## Experimento 3: foco de atención
bench_focus.py. 42 mensajes nuevos sintéticos, 8 sesiones, prototipos del corpus nuevo del experimento 2. Comparación aislada vs arrastre del último foco vs sesgo fijo .06 a foco anterior; umbral/margen de experimento 2 sin recalibrar. No se escribe ninguna pertenencia permanente.
| Tipo | Aislado | Arrastre | Sesgo |
|---|---:|---:|---:|
| Tema nombrado |12/12|12/12|12/12|
| Continúa sin nombrarlo |2/18|18/18|18/18|
| Cambia sin nombrarlo |2/6|0/6|0/6|
| Desconocido desde sesión vacía |6/6|6/6|6/6|
| Activaciones equivocadas totales |0|6|2|
| Casos conocidos pendientes |20|0|4|
topic-focus-20261204.json. El contexto ayuda mucho a continuidad pero dificulta cambios implícitos, incluso el sesgo moderado. No equiparar foco momentáneo con clasificación persistente. No se valida texto ambiguo después de una sesión activa sin intención definida, ni varios focos simultáneos, ni ventanas de contexto largas.
## Decisión provisional / siguiente investigación
No adoptar aún los árboles como arquitectura definitiva ni reemplazar mesa actual. Vale investigar un mapa de temas con nodos de identidad independientes de ramas conceptuales, y pertenencias múltiples sin copiar recuerdos. R005: descubrimiento de ramas bajo un tema, distinguiendo relaciones compartidas (Python/SQLite/MCP) de identidad; comparar agrupamiento semántico local al tema, representación de conceptos y enlaces de grafo. Probar además temas sin nombres explícitos, alias y actualizaciones de grupo; reservar un corpus nuevo no usado para decisiones. Para R006, comparar control de atención con evidencia de cambio de tema, candidatos competitivos, contexto de varios turnos, abstención y consulta de recuperación global de respaldo. No reforzar energía automáticamente por candidatos o clasificación incierta.
## Reproducción
Desde esta carpeta: py -3.14 -u bench_topics.py NUEVO_ARCHIVO.json; bench_anchors.py y bench_focus.py análogamente. Scripts requieren salida inexistente. No hay trabajos pendientes. Repositorios originales git status --short --branch limpios. No se ejecutó regresión del motor porque no se modificó.
