# Comparación de recuperación sin sesgo hacia piedras (2026-12-04)
## Objetivo
Elegir recuperación por evidencia, no por fidelidad a la metáfora original. Comparar sin modelo generativo. No modificar motor, librarian, MCP ni bases reales. Hindsight documenta cuatro brazos (semántico, BM25, grafo, temporal), fusión RRF y cross-encoder: https://hindsight.ai/oss/developer/retrieval . Este ensayo es una adaptación parcial local, no una ejecución de Hindsight ni una comparación de productos. No implementa brazo temporal; el permiso histórico es común a todas las variantes y se simula con el mismo regex existente (no inferencia de temporalidad robusta).
## Método
tests/bench_retrieval_ablation.py y tests/retrieval_ablation_corpus.py. Cuatro corpus separados: 50+29+31+33=143 recuerdos sintéticos; 34+18+26+24=102 preguntas (87 con respuesta y 15 sin ella). Último corpus congelado antes de inferencia. Los anteriores fueron usados en investigación previa; nuevo corpus comparte patrones generales, no prueba externa independiente. EmbeddingGemma-2:270m, hs-rerank-1 ONNX CPU existente. Misma elegibilidad, 3 resultados máximos y pool de hasta 12. Se usa _rank real de mem_engine sobre una tabla temporal plana con energías/enlaces de los corpus; se conserva estado externamente y se excluye papelera sin permiso histórico. No es el flujo original completo query() (no reactivaciones, no lecturas en cascada, no continuidad/episodios reales). Los embeddings de primera pregunta de llamada única y múltiple coinciden dentro de tolerancia. Los vínculos son curados, no se evaluó su extracción. BM25 real SQLite FTS5, RRF k=60, dos saltos de activación como brazo separado. Reranker ordena pool de máximo 12, sin resolver vigencia o suficiencia. No se calibran abstenciones; top-k no es una respuesta confirmada. Tiempos de embedding y ranking por consulta sumados, en pequeña colección, no benchmarks de servidor/escala; para one_stone se incluye pequeño costo compartido de calcular ondas múltiples, no ejecución separada completa. BM25 no requiere embeddings. Se comprueban referencias esperadas, no respuestas generadas.
## Resultados totales
| Método | Top1/87 | Hit3/87 | Completo3/87 | Completo pool/87 | Prohibido top1 | Prohibido top3 | Mediana ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Coseno |84|86|82|87|1|11|30.42|
| Coseno centrado |85|86|82|86|1|11|30.42|
| BM25 |75|83|73|83|3|10|0.11|
| Semántico+BM25 |78|86|79|87|3|12|30.52|
| Híbrido+grafo |47|67|63|87|4|12|30.55|
| Una piedra + rank original |79|87|83|84|4|11|32.22|
| Varias piedras + rank original |79|86|83|86|3|11|81.74|
| Semántico+rerank |83|86|82|87|2|12|105.36|
| Híbrido+rerank |83|86|82|87|2|12|103.07|
| Grafo+rerank |83|86|82|87|2|12|101.33|
| Ondas+rerank |83|86|82|86|2|12|124.21|
Todos devuelven candidatos en 15/15 consultas sin respuesta, por diseño sin umbral. No confundir recuperar con responder. "Prohibido" significa distractor incompatible etiquetado en las preguntas, no violación de seguridad real. Mediana embedding único 30.16 ms y múltiple 80.22 ms; media 4.58 piedras. Tiempo total banco 44.66 s. Varias piedras vs una: ganan cobertura en q15 y n08 (cadenas de asociaciones), pierden en n02 (formatos) y n04 (producción vs pruebas); igual cobertura global. En corpus nuevo 20 con respuesta: coseno y centrado top1 20/20; una/múltiples piedras 18/20; semántico+reranker 19/20. Completo3 19/20 para esos cinco; coseno pool 20/20, multi 19/20. Fallo de coseno w09: eslabón de cadena en posición 10, no pérdida de candidato. No concluye que grafos o Hindsight no sirvan: esta fusión y grafos curados no mejoran top3 y conviene usar vínculos como expansión separada.
## Decisión propuesta
Basar siguiente prototipo de solo lectura en una consulta semántica (coseno simple como referencia, centrado variante), conservar pool amplio y permitir BM25 como evidencia literal/recuperación complementaria sin imponerse por fusión sobre respuesta principal. Expandir asociaciones si hacen falta; evaluar cuándo reranking compensa; desacoplar recuperación del modelo generativo. Mantener piedras como estrategia experimental opcional, no requisito ni predeterminada del nuevo prototipo, sin borrarlas del motor original. La comparación no prueba aún escala real, abstención, calidad final ni independencia de embeddings. Validar nuevo prototipo en corpus externo o menos templado, a mayor escala, con estado temporal y referencias originales. La suficiencia es problema separado, no solucionado por eliminar piedras.
## Reproducción
py -3.14 -u tests/bench_retrieval_ablation.py retrieval-ablation-NUEVO.json
Reporte original retrieval-ablation-20261204.json. Repos originales StoneWave y StoneAgent limpios antes y después; sin commits, instalaciones ni cambios de producción.
