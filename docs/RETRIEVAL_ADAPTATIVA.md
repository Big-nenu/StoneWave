# R005 — Selección semántica, reranker y llamada adaptativa (2026-12-04)
## Método
Misma recuperación amplia desde UnifiedMemory y episodios reales en bases temporales. Dos corpus anteriores (79 textos, 52 consultas) para calibración; nuevo corpus sintético independiente en adaptive_corpus.py (31 textos, 26 consultas; 22 con respuesta, 4 sin valor solicitado). Sin cambiar motor, DB de producción ni parámetros del selector. Umbrales exploratorios, no reglas específicas de proyecto. Etiquetas esperadas nunca entran en inferencia. Los métodos adaptativos son contrafactuales: reutilizan la respuesta observada del selector para las consultas que no pasan el filtro; latencias estimadas por suma de tiempos medidos. No son rutas integradas aún.
Se corrigió un error de bindings SQLite en el banco de pruebas antes de ejecutar la comparación. Semántica usa coseno crudo en candidatos de ondas/FTS/episodios, top3 más coincidencias literales y corte calibrado. Gate semántico: similitud >=0.84 y margen >=0.14, sin histórico; 6/52 casos de calibración correctos, 2/26 nuevos. Corte semántico 0.79.
## Reranker real
hindsight-ai/hs-rerank-1, revisión 6bc7caf42bfcd5873ed76309cd0785cb1f550f51. Licencia MIT; 114M parámetros y español, ONNX CPU. Fuente: https://huggingface.co/hindsight-ai/hs-rerank-1. Se descargaron únicamente 4 archivos del repositorio oficial (195 MB aproximadamente), comprobando tamaño y SHA256 LFS cuando disponible, en Research/stonewave/hs-rerank-1-onnx/<revision>. No se instalaron dependencias; onnxruntime y tokenizers existentes. CPUExecutionProvider, 4 hilos intra-op, truncación a 512 tokens, lotes por consulta. Prueba básica relevante vs irrelevante correcta. Los resultados son logits, no probabilidades calibradas. Mediana 70.21 ms de inferencia, carga inicial 1.50 s. Se ordenaron los mismos candidatos semánticos, no se añadieron fuentes. Corte -1.5343213081359863 y máximo 3 (más literales) elegidos en calibración. Gate híbrido sobre calibración: logit >=5, margen >=7.5, no histórico, literales compatibles; 9/52 casos correctos en calibración. En corpus nuevo salta Nemotron en 6/26 sin fallo observado de conjunto exacto.
## Resultados nuevo corpus
| Método | Hit/22 | Completo/22 | Exacto/22 | Abstención/4 | Prohibidos | Llamadas Nemotron | Mediana ms | Media ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Semántico |21|20|0|2|4|0|155.18|234.31|
| Nemotron siempre |22|22|22|1|0|38|511.55|980.56|
| Semántico + Nemotron selectivo |22|22|22|1|0|36|511.55|957.08|
| Cross-encoder solo |22|21|11|1|4|0|227.79|306.57|
| Cross-encoder + Nemotron selectivo |22|22|22|1|0|32|554.42|703.86|

Los 22 casos con respuesta pasan en Nemotron; en tres de cuatro sin valor solicitado devuelve recuerdos (preferencia de aprendizaje ante pregunta comida, RAM ante VRAM, certificado requerido ante pregunta por contraseña). El último puede ser evidencia negativa útil, pero no contiene la contraseña; la métrica estricta no evalúa una respuesta generada. El reranker solo no distingue bien vigencia/ámbitos, devuelve extras y pierde eslabón de asociación en z10. La reducción híbrida es 6 llamadas de 38 (15.8%), 6/26 consultas sin Nemotron; mediana empeora ~43 ms por añadir etapa a todos, media menor en este conjunto incluye carga/latencia variable de modelos. No afirmar mejora de latencia sostenida. 26 preguntas pequeñas y patrones similares a calibración, no prueba generalizable; las variantes se diseñaron con el corpus anterior, no se retocaron umbrales a partir de etiquetas nuevas. Fallos de suficiencia y vigencia aún pendientes.
## Reproducción
py -3.14 -u tests/bench_adaptive_recall.py adaptive-recall-NUEVO.json
py -3.14 -u tests/bench_cross_encoder.py cross-encoder-NUEVO.json (lee adaptive-recall-20261204.json congelado)
py -3.14 -u tests/bench_cross_hybrid.py cross-encoder-20261204.json cross-encoder-hybrid-NUEVO.json
Resultados originales adaptive-recall-20261204.json, cross-encoder-20261204.json y cross-encoder-hybrid-20261204.json.
## Decisión
No sustituir EmbeddingGemma, ni incorporar reranker o gate a recuperación normal todavía. El cross-encoder mejora el orden frente a coseno, es barato en CPU y permite probar selección adaptativa, pero no resuelve suficiencia semántica. El siguiente paso es evaluar evidencia directa, distinción de propiedad/ámbito y temporalidad sin reglas de pregunta concretas. Comparar selector/validador ligero y cobertura conjunta antes de ampliar dreaming. Mantener todos los resultados y código experimental en Unified/Research. Sin cambios al motor de producción ni commits.
