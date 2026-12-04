# Índice incremental experimental — 2026-12-04
## Implementación
incremental_fact_index.py: modo opcional UnifiedMemory(...,incremental_index=True) y MCP --incremental-index. No cambia el modo predeterminado. Instala una tabla sw_index_changes_v1 y nueve triggers SQL (INSERT/UPDATE/DELETE en facts, archived_facts y trash) únicamente en la base experimental explícitamente indicada. Los cambios quedan registrados en la misma transacción, incluso escrituras desde otras conexiones. Journal guarda secuencia, ubicación e ID, no texto ni vectores; retiene hasta 10000 eventos. No elimina las tablas originales ni migra recuerdos. La consulta no modifica la memoria.
Cada snapshot conserva los vectores normalizados y FTS5 en RAM. Al cambiar SQLite, lee los IDs afectados, consulta solo las filas vigentes elegibles, actualiza FTS/literales y vuelve a ensamblar la matriz utilizando los vectores anteriores sin volver a decodificar/normalizar los demás. El ensamblado sigue copiando la matriz completa (O(N)), no es un ANN ni una actualización O(1). Los snapshots se mantienen separados por namespace/historial (LRU 2). Los resultados previos conservan su mapeo. Si hay más de 1000 referencias cambiadas, journal incompleto o sin cambios verificables, se reconstruye el snapshot. Si se detectan triggers modificados/faltantes se rechaza la consulta en vez de usar datos obsoletos. Se comprueba data_version antes y después del scoring. No existe transacción global entre hechos, enlaces y episodios; no garantiza coherencia frente a manipulación deliberada del journal o sustitución de archivo en caliente. Reiniciar tras restaurar backup. Los triggers persisten en la base experimental aunque luego se use el modo de caché normal. Falta estudiar overhead de escrituras y mantenimiento/desinstalación antes de adoptar como modo predeterminado.
## Pruebas
8/8 nuevas en test_incremental_fact_index.py: inserción, corrección, olvido, archivo e historial, commit/rollback externo, movimiento de namespace e INSERT OR REPLACE, recuperación ante huecos del journal, rechazo de triggers eliminados, reapertura, reparación de vector inválido. Comparación con reconstrucción completa, incluyendo referencias, contenido y metadatos. Persisten ResourceWarning SQLite de motor anterior.
## Benchmark real
tests/bench_incremental_index.py, incremental-index-20261204.json. EmbeddingGemma-2:270m, 5000 filas iniciales sintéticas, 35 textos únicos (32 distractores repetidos), un mensaje original indexado. Cada operación de escritura seguida de consulta incremental y consulta forzando reconstrucción. Se comparan referencias, contenido y metadatos sin exigir igualdad bit a bit del coseno. 6/6 paridad; PRAGMA integrity_check=ok. No se evalúa respuesta final ni suficiencia.
| Operación | Filas canónicas leídas/normalizadas incremental | Consulta incremental ms | Reconstrucción ms |
|---|---:|---:|---:|
| Insertar |1|52.88|1333.58|
| Corregir (incluye histórico) |2|55.21|1306.09|
| Cambiar energía y consultar histórico |1|63.48|1272.81|
| Archivar |1|69.09|1337.81|
| Olvidar |0|73.68|1306.11|
| Editar desde otra conexión |1|60.30|1384.87|
Mediana 61.888 ms vs 1319.8435 ms (21.3x). En olvido se quitan referencias, no se reembebe una fila. Inserción original tardó 946 ms (incluye trabajo de engine.inject), el índice incremental mejora consulta posterior, no prueba aceleración de escrituras. Los tiempos de escritura no se compararon sin triggers. Muestra pequeña y repetitiva, orden fijo, sin concurrencia de carga alta.
## Siguiente
Validar sobre datos diversos y carga de escritura sostenida; evaluar persistencia binaria de vectores para arranque y reconstrucciones, coste de memoria y cierre de conexiones SQLite antiguas. Mantener mecanismo previo disponible. Luego retomar suficiencia sin imponer modelo generativo. Sin cambios a StoneWave original o StoneAgent, sin bases reales, commits ni pushes.
Reproducción: py -3.14 -u tests/bench_incremental_index.py incremental-index-NUEVO.json
