# Bibliotecario experimental — recuperación progresiva e índice global (2026-12-04)

Se mantiene la visión del autor: mesa, biblioteca, sótano, papelera y piedras de cantidad flexible. La mesa puede tener un catálogo de ubicaciones; las conversaciones originales son una fuente adicional. El índice contiene referencias y señales de búsqueda, no equivale a cargar todo el texto en el contexto. La papelera no es fuente de hechos vigentes. No se modifica SW original ni Continuity; este experimento es independiente.

## Reproducción
py -3.14 -u librarian.py librarian-NUEVO.json
EmbeddingGemma-2:270m y Nemotron-3.5-Bolt:E4B por Ollama local. Corpus previo: 50 textos, 34 preguntas. Corpus independiente sintético: 29 textos, 18 preguntas, relaciones manuales. 52 preguntas, 45 con evidencia y 7 sin respuesta. Misma matriz de vectores centrados y candidatos semánticos, textuales FTS5 y vecinos para las tres variantes. Los modelos ven textos e IDs, nunca etiquetas esperadas. Históricos solo candidatos cuando hay indicios de pasado; esta regla provisional no resuelve todos los casos semánticos. No se permite reactivar ni escribir recuerdos.

- Amplia: una evaluación con candidatos de todas las ubicaciones elegibles.
- Progresiva: biblioteca, sótano, conversaciones, papelera si procede; acumula candidatos y evalúa suficiencia en cada etapa.
- Índice: ordena ubicaciones por máxima similitud, coincidencias de identificadores y señales de intención. Puede comenzar en el sótano o conversaciones y combinar niveles próximos. Reevalúa si falta evidencia. El catálogo es una matriz temporal en RAM, no un índice persistente de SW.

## Resultado agregado (52 consultas)
| Métrica | Amplia | Progresiva | Índice |
|---|---:|---:|---:|
| Al menos una evidencia correcta (45) |44|45|44|
| Todas las evidencias esperadas (45) |40|41|40|
| Conjunto exacto (45) |39|40|40|
| Abstención correcta (7) |7|7|7|
| Llamadas a Nemotron |52|108|78|
| Ubicaciones consultadas para selección |166|108|85|
| Candidatos acumulados al finalizar |575|459|381|
| Candidatos enviados contando repeticiones |575|922|573|
| Mediana tiempo selección (s) |0.323|0.299|0.2405|
| Suma tiempo selección (s) |24.819|28.533|19.281|

Tiempo total ejecución 78.67 s. Sin errores de API ni selecciones prohibidas en controles etiquetados, ni seleccionados de papelera para preguntas sin indicios históricos. Índice vs progresiva: 30 llamadas menos (27.8%), 23 ubicaciones menos (21.3%). Frente a amplia: 49% menos ubicaciones y 33.7% menos candidatos finales, pero prácticamente los mismos candidatos enviados acumulados y más llamadas. Corpus independiente: amplia 14/15 hit, 12/15 completas; progresiva 15/15 y 13/15; índice 14/15 y 12/15. Los tres 3/3 abstenciones. No atribuir estas cifras a ahorro real de operaciones vectoriales: las tres variantes precalculan el mismo catálogo global.

## Fallos y conclusión
- n15: el índice dirige QZ-7849 a conversaciones en primer lugar, pero Nemotron rechaza la evidencia exacta; amplia también falla, progresiva acierta. Mejorar recuperación directa de identificadores y separar evidencia encontrada de suficiencia del modelo.
- n03 omite estado vigente aunque el plan no ejecutado sí aparece; n08 y q15 pierden parte de la cadena asociativa; q07 omite excepción Drive. No todos son respuestas incorrectas necesariamente, pero falta cobertura documental según criterio predefinido.
- Las búsquedas con indicios de pasado obligan a consultar papelera aunque un recuerdo archivado ya responda, inflando llamadas. Revisar intención histórica y política de vigencia sin perder el acceso a información antigua.
- El índice facilita routing, no demuestra superioridad en exactitud. Mantener como propuesta experimental, validar en corpus mayor y consultas adversariales, con medición de latencia desde embeddings y almacenamiento reales.
- Siguiente: catálogo persistente y coherente con cambios de ubicación, recuperación literal de URLs/IDs, evaluación de cobertura de varias evidencias; probar la combinación con el motor de ondas original sobre datos temporales antes de integración. No añadir un modelo extra para cada paso sin comparar coste y beneficio.

Archivos: librarian_corpus.py, librarian.py, librarian-20261204.json. Resultados reproducibles con modelos locales y salida nueva. Ningún modelo instalado ni modificación a repositorios de SW/SA, ni commits.
