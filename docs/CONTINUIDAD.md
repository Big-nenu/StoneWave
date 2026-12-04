# Memoria de continuidad (fase 1)

## Objetivo

Conservar el contexto original de una conversación para retomar proyectos y recuperar detalles, enlaces y decisiones aunque no se hayan convertido en recuerdos individuales. No pretende copiar la implementación interna de ChatGPT.

La primera pieza es `episode_store.py`, un almacén local independiente. No se cambia el motor de recuerdos, el sueño, los modelos ni los nombres de los proyectos. No se activa captura automática ni se modifica la base de memoria existente.

## Contrato de la capa episódica

Cada mensaje conserva namespace, identificador de conversación, identificador de mensaje, rol (usuario o asistente), texto original, fecha UTC y orden de inserción dentro de la conversación. El cliente aporta identificadores estables. Si reenvía el mismo mensaje, no se duplica; si reutiliza un identificador con contenido o fecha distintos, se rechaza el lote entero. La transacción preserva el orden con escritores concurrentes. Las fechas explícitas permiten importar conversaciones fuera de orden cronológico; la ventana conserva el orden de inserción.

Ejemplo con una base NUEVA dedicada a episodios:

```python
from episode_store import EpisodeStore

episodes = EpisodeStore("test-episodes.db")
episodes.record("stoneagent", "chat-001", [
    {"message_id": "u1", "role": "user",
     "content": "Quiero investigar memoria episodica."},
    {"message_id": "u2", "role": "user",
     "content": "https://example.org/docs/memory"},
])
hits = episodes.search("stoneagent", "memoria episodica")
source = episodes.read("stoneagent", "chat-001", "u2")
neighbors = episodes.window("stoneagent", "chat-001", "u1")
links = episodes.links("stoneagent", "chat-001")
recent = episodes.recent("stoneagent")
```

- `record`: registra explícitamente un lote atómico de mensajes.
- `search`: busca coincidencias léxicas mediante SQLite FTS5 (acentos normalizados para búsqueda, texto original intacto). Devuelve vistas previas y referencias.
- `recent`: mensajes más recientes por fecha, no por energía.
- `window`: contexto de mensajes vecinos, sin cambiar el orden.
- `read`: recupera el mensaje completo, incluidos saltos de línea y espacios.
- `links`: devuelve enlaces extraídos y su mensaje de origen.
- `delete_conversation`: eliminación local explícita, limitada al namespace y conversación.

El namespace lo proporciona el cliente confiable; no es una autenticación de usuarios. Las operaciones no hacen peticiones de red. La recuperación no escribe ni altera los hechos de StoneWave. La base de datos de episodios debe ser independiente; el constructor rechaza una base de datos existente con un esquema ajeno.

## Límites y seguridad

Este es un componente de biblioteca experimental, no un servicio MCP activo. No captura historial de ChatGPT, Claude, archivos, herramientas ni conversaciones por sí solo. Los datos originales pueden ser privados; será necesario habilitar captura por proyecto, controlar qué se conserva y decidir políticas de retención y sincronización antes de integrarlo. No registra mensajes de sistema o resultados de herramientas. La eliminación local no garantiza borrado forense, eliminación de copias de seguridad, ni impide que un cliente vuelva a registrar una conversación eliminada. No se incluye sincronización de episodios.

No se añaden embeddings ni búsqueda semántica todavía. FTS5 no recupera necesariamente paráfrasis sin vocabulario común. La extracción de URLs es heurística (puede confundir signos finales); el mensaje original siempre permite recuperar el valor exacto. Las vistas previas son limitadas y no sustituyen a la lectura original. El texto de cada mensaje tiene un máximo de 100000 caracteres; los lotes y resultados también están acotados. No se ha probado todavía con un agente real ni con una biblioteca grande.

## Verificación del 2 de diciembre de 2026

12 pruebas nuevas, todas aprobadas: persistencia y fecha, enlace original y contexto, continuidad por fechas, aislamiento, búsqueda literal/acentos, conflictos y reintentos, vistas previas, eliminación, rechazo de una base ajena, validación y escritura concurrente.

Se ejecutaron también test_engine, test_api, test_doctor, test_setup, test_benchmark, test_notes, test_historial, test_mcp_namespace, test_recent_notes y test_dream_activity sobre el código base 2ae7fb9. Doctor tenía una prueba dependiente de la configuración: espera que CONCLUSION_MODEL sea igual a SYNTHESIS_MODEL. Al ejecutar los fixtures con esta variable ajustada únicamente en ese proceso, pasaron todos los scripts. La configuración persistente no se modificó.

## Fase 2: recuperaci?n sem?ntica y s?ntesis del proyecto

### ?ndice de conversaciones

`episode_search.EpisodeSearch(store, embedder=None)` utiliza la interfaz Embedder existente, con EmbeddingGemma por defecto. `index(namespace, limit=50)` procesa mensajes pendientes en lotes acotados; divide textos largos en fragmentos de 1200 caracteres con 200 de solapamiento. Los vectores se guardan separados del texto, identificados por modelo, prefijos y versi?n del esquema. Un fallo de embedding deja el mensaje pendiente; el resultado indica errores y cobertura. Cambiar el esquema requiere indexar de nuevo; no se migran los hechos ni se eliminan ?ndices antiguos autom?ticamente. La eliminaci?n del mensaje elimina tambi?n sus vectores. No se hace inferencia dentro de una transacci?n de escritura.

`search(namespace, query, conversation_id=None, limit=10)` devuelve candidatos sem?nticos y l?xicos por separado, sus referencias y offsets del fragmento. `results` prioriza la clasificaci?n sem?ntica y completa con resultados l?xicos no repetidos si caben; `lexical` sigue disponible para nombres exactos, identificadores y URLs. Si falla Ollama, se conserva la b?squeda textual y se indica `partial`. Los scores no son probabilidades de verdad ni hay un umbral de ausencia calibrado: hasta consultas sin relaci?n pueden traer candidatos. La b?squeda recorre como m?ximo 20000 fragmentos y, si excede el l?mite, informa del fallo sem?ntico en vez de ocultar un subconjunto. No se ha medido todav?a con miles de conversaciones. Las referencias permiten usar `read`, `window` y `links` para consultar el original.

```python
from episode_search import EpisodeSearch
search = EpisodeSearch(episodes)
index_report = search.index("stoneagent")
results = search.search("stoneagent", "la herramienta para retomar chats anteriores")
```

### Resumen de continuidad

`episode_profile.EpisodeProfile(store, generator=None)` usa el modelo configurado para conclusiones (en el experimento, Nemotron E4B). `refresh(namespace)` genera un resumen expl?citamente solicitado a partir de una ventana reciente: hasta 32 mensajes, 9000 caracteres de texto y 1800 por mensaje. El modelo recibe los extractos con fechas, roles y referencias; devuelve un esquema JSON con estado, decisiones, pendientes, completados, preferencias o referencias. Cada ?tem requiere citas literales que Python contrasta con el texto suministrado y vincula al mensaje original. Es una comprobaci?n estructural y textual, no una prueba de implicaci?n sem?ntica ni de exhaustividad. No se considera un hecho del usuario. `coverage.complete` significa que todos los mensajes entraron sin truncar, no que todas las decisiones aparezcan en el resumen.

El resumen se guarda en la base epis?dica. `get(namespace)` lo recupera sin inferencia. Si se registra un mensaje nuevo, devuelve `stale` sin presentar el resumen viejo como vigente; `refresh` lo regenera. Si se elimina una conversaci?n, se invalida y borra su resumen de proyecto. Si la fuente cambia mientras el modelo genera, se rechaza el resultado. Una respuesta inv?lida no reemplaza una s?ntesis v?lida de la misma revisi?n. Los res?menes no se insertan autom?ticamente en la biblioteca original. Todav?a no se sintetizan conversaciones largas de forma incremental ni se conserva una memoria expl?cita independiente de la ventana reciente. El par?metro opcional `format_schema` del generador Ollama no cambia las llamadas anteriores.

```python
from episode_profile import EpisodeProfile
profile = EpisodeProfile(episodes)
profile.refresh("stoneagent")
current = profile.get("stoneagent")
```

### Resultados de las pruebas (2026-12-02)

- 12 pruebas de almacenamiento, 7 de ?ndice sem?ntico y 7 de s?ntesis: 26/26. Tambi?n pas? el script de pruebas del motor original tras a?adir el argumento opcional al generador.
- B?squeda real con EmbeddingGemma-2:270m, 30 mensajes en 14 conversaciones de prueba, 8 preguntas en espa?ol. Por conversaci?n distinta: l?xica top-1 1/8 y top-3 3/8; sem?ntica top-1 7/8 y top-3 8/8; fusi?n por ranking top-1 3/8 y top-3 5/8. Se descart? la fusi?n como estrategia principal en esta muestra. Repetici?n con prioridad sem?ntica: top-1 7/8, top-3 8/8 y lectura exacta de los ocho enlaces en los chats esperados presentes en el top-3. El benchmark conoce el chat esperado para verificar los enlaces; no prueba elecci?n aut?noma por un agente. Informes `continuidad-benchmark-20261202.json` y `continuidad-semantic-first-20261202.json`. Corpus peque?o y reutilizado; no hay calibraci?n negativa ni validaci?n independiente de la ventaja del ranking.
- S?ntesis real con Nemotron: dos perfiles iniciales v?lidos. La actualizaci?n de Atlas conserv? incorrectamente un pendiente anterior y produjo una categor?a no admitida, por lo que el validador rechaz? el resultado. Se explicit? que se quiere el estado vigente, no una cronolog?a, se admiti? la categor?a completado y se solicit? JSON estructurado a Ollama. La repetici?n produjo tres perfiles v?lidos, incluyendo Atlas actualizado: CSV terminado, JSON pendiente, SQLite conservado y logo sin cambios; se recuper? tras reabrir la base y Boreal permaneci? intacto. En un ejemplo distinto (Cedar), acert? el cambio de interfaz, MP3 completado, WAV pendiente y publicaci?n a?n no decidida, pero omiti? la restricci?n de procesamiento local y la cancelaci?n de FLAC. Esto demuestra recuperaci?n de contexto y actualizaci?n parcial, no s?ntesis exhaustiva. Se conservaron los informes de fallos y ?xitos `continuidad-profile-*-20261202.json` (la primera ejecuci?n est? en `continuidad-profile-20261202.json`).

Reproducir con bases temporales:

```powershell
python tests/test_episode_store.py
python tests/test_episode_search.py
python tests/test_episode_profile.py
python tests/bench_episode_search.py --output docs/otro-benchmark-episodios.json
python tests/bench_episode_profile.py --output docs/otro-benchmark-perfiles.json
```

## Siguientes fases

1. Resolver las correcciones de integridad de la rama main y sincronización, y revisar cómo vincular hechos con mensajes originales.
2. Probar búsqueda híbrida léxica/semántica y recuperación de enlaces con paráfrasis en un conjunto de conversaciones sintéticas.
3. Construir resúmenes de estado por proyecto con referencias a los mensajes, permitiendo actualizar o invalidar sus fuentes.
4. Añadir una interfaz de recuperación estructurada y captura opcional en el cliente, incluida la memoria explícitamente solicitada. Distinguir lo dicho por el usuario de las inferencias del asistente.
5. Validar con StoneAgent entre sesiones antes de activar captura automática. El modelo decide cuándo consultar; no se añade un clasificador de intenciones basado en palabras.

## Fase 3: memoria acumulativa experimental

`episode_memory.EpisodeMemory` mantiene entradas derivadas con referencias a mensajes originales. Es independiente de `EpisodeProfile`: no reemplaza los resumenes ni la biblioteca de hechos. `advance(namespace)` procesa hasta 12 mensajes nuevos por orden de insercion, con cursor persistente y transaccion atomica. Cada cambio propone `replace: "new"` o un identificador `entry-N` existente. El esquema de generacion enumera los objetivos y mensajes permitidos. Las citas deben existir literalmente en los nuevos mensajes. No se retiran entradas por omision; una sustitucion crea una entrada nueva y conserva la anterior enlazada en el historial. Se rechazan referencias invalidas, reemplazos repetidos, evidencia anterior a la entrada sustituida y decisiones/preferencias sin evidencia de usuario. Esto no demuestra que la evidencia implique semanticamente la afirmacion. Los cambios se validan antes de confirmar el cursor; si cambia la fuente durante inferencia se rechaza la operacion. El borrado de una conversacion invalida toda la memoria derivada del namespace para permitir reconstruccion. No se toca la memoria original.

```python
from episode_memory import EpisodeMemory
memory = EpisodeMemory(episodes)
report = memory.advance("stoneagent")  # una tanda explicita
current = memory.get("stoneagent")
history = memory.get("stoneagent", history=True)
```

`get` indica mensajes pendientes, estado parcial y paginacion por ID. No implica exhaustividad ni ausencia de contradicciones. Se conservan hasta 40 entradas activas para esta primera prueba; al exceder ese limite, el presupuesto de 20000 caracteres del prompt o los 8000 caracteres de fuentes por tanda, se bloquea sin eliminar entradas ni avanzar el cursor. Un mensaje individual demasiado largo bloquea hasta que se implemente su procesamiento por fragmentos. El historial no tiene un limite de almacenamiento implementado. Una importacion tardia no puede reemplazar una entrada mas reciente, pero el modelo aun podria proponer una entrada nueva contradictoria. No hay captura automatica, guardado explicito ni integracion MCP.

Pruebas: 9 nuevas (35/35 entre almacen, indice, perfil y memoria), incluyendo 44 mensajes posteriores, persistencia, historial, atomicidad, roles, orden temporal, aislamiento, eliminacion y paginacion. Los fixtures emplean modelos simulados. Tres experimentos reales con Nemotron E4B sobre los mismos chats sinteticos de Coral y un segundo proyecto:

- `continuidad-memory-20261202.json`: siete tandas procesadas; el modelo agrupo restricciones independientes, reemplazo una entrada compuesta y omitio el pendiente FLAC. El historial conservo las fuentes pero la memoria activa perdio la restriccion de procesamiento local hasta que fue mencionada de nuevo.
- `continuidad-memory-atomic-20261202.json`: se pidieron entradas atomicas. El modelo confundio IDs de fuentes con IDs de reemplazo; tres tandas se rechazaron por objetivos invalidos. En tandas siguientes omitio datos importantes. No se cuenta como exito.
- `continuidad-memory-targets-20261202.json`: objetivos `new`/`entry-N` enumerados por tanda, separados de fuentes numericas. Las siete tandas se procesaron, la restriccion local se conservo desde el inicio durante 36 mensajes casuales, la exportacion WAV paso a completada, el cambio a interfaz clara se registro y las entradas persistieron al reabrir la base. El segundo proyecto no cambio. Sin embargo, el modelo omitio el pendiente de importar FLAC, sustituyo la preferencia de interfaz oscura por la indicacion de no cambiar el tema y mantuvo esta ultima vigente al registrar la interfaz clara. Tambien duplico semanticamente la restriccion local. Duracion 6.41 s. La validacion estructural funciona; la seleccion semantica de cambios y la completitud todavia no son fiables. No es una prueba de memoria autonoma lista para produccion.

Siguiente: separar la extraccion de afirmaciones nuevas de la reconciliacion de entradas existentes, ampliar pruebas de contradicciones y omisiones, soportar mensajes largos y crecimiento sin truncamiento silencioso, y anadir memoria explicitamente solicitada. No se han modificado ni fusionado las otras ramas ni la base real.

Reproducir: `python tests/test_episode_memory.py` y `python tests/bench_episode_memory.py --output docs/otro-benchmark-memoria.json`.


## Fase 4.1 — extracción y reconciliación separadas (2026-12-03)

Se añade `SplitEpisodeMemory` en `episode_memory_split.py`, opt-in, sobre el escritor atómico y las validaciones de `EpisodeMemory`. El motor anterior sigue siendo el predeterminado. La extracción no recibe memorias previas; devuelve afirmaciones y citas. La reconciliación recibe afirmaciones y entradas activas y debe resolver cada afirmación como add, replace o equivalent. No reescribe las afirmaciones ni la evidencia. Se rechaza el lote completo si falta una decisión, apunta a un objetivo inválido o infringe las validaciones existentes. No hay actualización automática del motor original ni de su base real.

Pruebas de fixtures: 41/41 (35 previas, 6 nuevas). Los resultados reales no equivalen a pruebas unitarias:
- `continuidad-memory-split-20261203.json`: Coral recuperó nombre, FLAC, WAV completado y deduplicó inicialmente procesamiento local. Falló filtrado de saludos y quedaron mensajes sin procesar.
- `continuidad-memory-split-retest-20261203.json`: se aclaró que solo se extrae información útil para continuidad y se permite una lista vacía. Los 7 lotes terminaron, se ignoraron los 36 saludos, se conservó FLAC y cambió la interfaz. Persistencia y aislamiento correctos. Todavía quedaron duplicado de procesamiento local, orden antigua de no cambiar tema y omisión del servicio nube del proyecto secundario. No es un éxito completo.
- `continuidad-memory-split-holdout-20261203.json`: Delta, escenario sintético nuevo con estructura similar. Conservó enlace exacto, copias locales y tarea JSON; CSV completado; ignoró los saludos. Añadió migración a PostgreSQL pero no retiró SQLite ni la indecisión previa. Persistencia y aislamiento correctos; tampoco éxito completo.
- `continuidad-reconcile-d1-20261203.jsonl`: D1 acertó 4/8 pares dirigidos seleccionados para diagnóstico; reconoció la migración SQLite y el cierre WAV, pero propuso sustituir WAV por FLAC y SQLite por una propuesta no confirmada. No usar D1 como autoridad exclusiva de escritura. Los pares no son holdout y las etiquetas son juicios de diseño.

Siguiente: recuperar candidatos relevantes con EmbeddingGemma 2, comparar reconciliación dirigida de pares con un modelo generativo y decisión explícita incierta, antes de cambiar el escritor. No ampliar prompts indefinidamente. Límites actuales: 40 entradas, 12 afirmaciones por extracción, no captura explícita, equivalencia semántica no verificada ni conserva nuevas citas como refuerzo, no actualización de varias entradas por una única afirmación; los cambios contradictorios dentro del mismo lote pueden quedar activos. No se ha integrado el commit de integridad 31017ec de main. Mantener variante experimental hasta resolver estos puntos. Investigación R003 queda aparcada.


## Fase 4.2 — candidatos semánticos (2026-12-03)

`episode_memory_candidates.candidates` utiliza la interfaz Embedder existente, normalización de episode_search y ranking coseno para cada afirmación. No decide equivalencia ni contradicción; no escribe en SQLite. Los vectores se calculan en lote por llamada, aún sin índice persistente para las entradas acumulativas. Se valida longitud, dimensión y norma, y se rechazan embeddings incompletos. Cinco fixtures nuevos aprobados; total acumulado 46/46.

`tests/bench_episode_candidates.py`: seis escenarios sintéticos, seis entradas por escenario, top-4 con EmbeddingGemma-2:270m y evaluación dirigida de 24 pares con Nemotron E4B, cuatro relaciones (replace, equivalent, compatible, uncertain). Informe `docs/continuidad-candidates-20261203.json`. Los seis objetivos de reemplazo etiquetados aparecieron en top-4 (6/6, todos los objetivos presentes en los cuatro casos positivos). La selección del conjunto exacto de reemplazos acertó 4/6 escenarios. Cinco reemplazos correctos de seis esperados, un reemplazo incorrecto entre los 18 pares recuperados que no debían reemplazarse. Se distinguieron los hermanos, WAV frente a FLAC, proyectos diferentes y la propuesta de nube no confirmada. Fallos: no invalidó la orden temporal de no cambiar el tema; interpretó el cifrado del SSD como sustitución del lugar de almacenamiento. Duración externa 26.07 s. Las etiquetas de migración representan la decisión de cambiar, no prueban que la migración ya se ejecutó; la distinción entre decisión y estado realizado requiere evaluación adicional. Casos pequeños, construidos manualmente; sin evidencia de escalabilidad ni garantía de generalización.

No se conecta todavía esta clasificación al escritor: el falso reemplazo podría perder un dato vigente. Siguiente: validar semánticamente que cualquier sustitución invalida exactamente el estado anterior sin descartar información compatible, representar estados de decisión vs ejecución y permitir varios objetivos con historial atómico. No aplicar umbrales de similitud como reglas de verdad. Comparar contra controles antes de integrar. Mantener motor original y DB real intactos.


## Fase 4.3 — verificación de reemplazos (2026-12-03)

`episode_memory_verify.py` añade un verificador independiente del escritor: safe/preserve/uncertain (error ante salida inválida). Solo permite reemplazo si la propuesta original es replace y el verificador devuelve safe; no promueve otras acciones. Cuatro fixtures nuevos. Experimento `tests/bench_episode_verify.py`, informe `docs/continuidad-verify-20261203.json`. 36 pares: 24 propuestas congeladas del benchmark anterior y 12 controles nuevos; 11 sustituciones esperadas, 25 casos de conservación. Etiquetas de diseño manuales, no benchmark independiente amplio.

| Pipeline | TP | FP | TN | FN | Aciertos | Tiempo auditoría 36 pares |
|---|---:|---:|---:|---:|---:|---:|
| Nemotron sin auditor | 10 | 3 | 22 | 1 | 32/36 | — |
| Nemotron + Nemotron | 6 | 2 | 23 | 5 | 29/36 | 9.41 s |
| Nemotron + D1 | 10 | 2 | 23 | 1 | 33/36 | 8.23 s |
| Nemotron + Gemma4 E4B | 7 | 1 | 24 | 4 | 31/36 | 19.27 s |

Sin errores de API. D1 y Gemma bloquearon el falso reemplazo del cifrado SSD. D1 no bloqueó pérdida de TLS al cambiar puerto. Todos permitieron sustituir 'La app usa Python y SQLite' por cambio a PostgreSQL, perdiendo Python. Nemotron y Gemma bloquearon cambios válidos (ej. GPU de hermano, fecha reunión). La regla de acuerdo D1+Gemma (análisis posterior, no prueba nueva) da TP7 FP1 TN24 FN4, igual a Gemma; triple acuerdo TP6 FP1 TN24 FN5. No hay evidencia para añadir tres modelos. Distinción de decisión vs ejecución requiere etiquetas consistentes: el caso previo db:entry-1 refleja intención de migración, no confirma cambio de estado real, y se mantiene etiqueta original solo para comparabilidad. Control planned etiqueta conservación. No promover estas métricas a precisión de producción.

Conclusión: auditar reemplazos mejora algunos errores pero no resuelve pérdidas de atributos en memorias compuestas. Próximo experimento: representar afirmaciones atómicas con entidad, propiedad, modalidad y evidencia; verificar explícitamente qué queda válido, y considerar actualización parcial sin eliminar el resto. Validar que no se pierde información al dividir memorias. No integrar aún al escritor ni sustituir modelos predeterminados.


## Fase 4.4 — memoria atómica (2026-12-03)

`episode_memory_atomic.py`: extractor experimental de entidad, propiedad, valor, modalidad, calificador, tipo, texto y evidencia. No modifica almacenamiento. Valida esquema, citas literales y autoría de decisiones; no verifica exhaustividad, implicación semántica ni consistencia de campos. Seis fixtures nuevos. Se prueban 13 escenarios manuales (11 informativos y dos negativos), comparando Nemotron E4B estructurado, Nemotron E4B simple (perfil existente, prompt alternativo) y Gemma4 E4B estructurado. Archivos `docs/continuidad-atomic-20261203.json`, `docs/continuidad-atomic-light-20261203.json`, `docs/continuidad-atomic-gemma-20261203.json`; scripts `tests/bench_episode_atomic*.py`.

Observación manual:
- Nemotron estructurado separa Python/SQLite, portátil/PC, estado actual/plan y conserva URL, condición VPN en texto y fechas. Omite dos pendientes (JSON y cifrado), plan incierto Redis, excepción de informes públicos en la prohibición nube y puerto producción. Separa la excepción de respaldos sin conservar su alcance en la afirmación general. Etiquetas tipo/propiedad poco consistentes.
- Nemotron simple pierde SQLite, portátil/PC, negación y Redis; falla validación de cita en tareas. Conserva excepción, puertos y fechas, pero afirma que el manual fue guardado, cuando solo se solicitó guardarlo.
- Gemma estructurado separa Python/SQLite, portátil/PC, estado/plan, puertos y conserva excepción y Redis incierto; falla evidencia de negación, omite JSON/cifrado. Valor 'no' contradictorio con el texto de condición VPN; permiso temporal convertido en tarea pendiente, calificadores temporales ausentes del texto. No confiar en campos sin validación.
- Los tres omiten saludos y propuestas aisladas del asistente. No se atribuye una precisión general: escenarios pequeños, varias dimensiones de evaluación, prompts diferentes en variante simple y estructurada, sin repeticiones ni control de temperatura.

Siguiente: diagnóstico de cobertura por mensaje/cláusula mediante una segunda pasada que identifica información faltante o alterada, no solo citas válidas. Comparar contra una extracción única y conservar texto original como fuente de verdad. No usar claves entidad/propiedad como identificadores definitivos. No migrar recuerdos ni conectar al escritor mientras haya omisiones y contradicciones. Sin modificaciones a StoneWave original.


## Fase 4.5 — revisión de cobertura (2026-12-03)

`episode_memory_coverage.py`: auditor independiente que contrasta extracción con fuentes, devuelve complete/incomplete/uncertain, correcciones propuestas y problemas. Valida esquema, evidencia literal, coherencia básica del resultado y autoría de decisiones/preferencias. No aplica correcciones automáticamente. Seis fixtures nuevos (62 pruebas acumuladas).

`tests/bench_episode_coverage.py`: 23 casos por modelo, 13 extracciones estructuradas congeladas de Nemotron y 10 controles nuevos con omisiones y alteraciones deliberadas o sin defecto conocido. Resultados en `docs/continuidad-coverage-nemotron-20261203.json` y `docs/continuidad-coverage-gemma-20261203.json`. Evaluación manual de 11 defectos de cobertura/alcance/modalidad conocidos; no mide todos los posibles defectos de campos estructurados. Ambos detectaron 11/11. Nemotron no marcó casos restantes como incompletos; Gemma marcó dos adicionales (plan confirmado y saludo). Ambos fallaron validación en la propuesta aislada del asistente (decisión sin fuente usuario). Tiempo agregado por modelo: 29.87 s Nemotron, 40.03 s Gemma, incluyendo carga.

Detección no equivale a reparación: Nemotron recuperó JSON y cifrado, pero los etiquetó como decisiones, no pendientes; corrigió la excepción de informes públicos y puerto de producción. En otros casos perdió detalles de la intención futura y contratación externa. Gemma detectó ambos pendientes pero solo propuso uno y lo etiquetó completed; también perdió incertidumbre de Redis en la corrección. No se adopta ninguna corrección como memoria autoritativa. Los textos originales permanecen recuperables. Muestras pequeñas, sintéticas, evaluación no ciega.

Decisión provisional: usar cobertura como diagnóstico fuera del escritor; no añadir más rondas automáticas de LLM sin beneficio demostrado. Siguiente paso práctico: memoria explícita con evidencia literal, revisiones e historial, sin depender de inferencia para capturar instrucciones expresas de guardar. Preparar integración experimental y prueba de continuidad extremo a extremo antes de migrar a main. Mantener cambios aislados.


## Fase 5.1 — memoria explícita (2026-12-03)

`episode_explicit.py` implementa ExplicitMemory sobre EpisodeStore, sin llamadas a modelos. Tablas separadas para extractos literales y marcas de retiro. API: save(namespace, conversation_id, message_id, quote, request_id, replaces_id=None), list, read, retire. El cliente selecciona una cita exacta de un mensaje de usuario y autoriza la operación; la biblioteca no infiere intención ni autentica al cliente. La cita conserva referencia al mensaje original y enlaces. No interpreta una cita como verdad verificada. Reintento idempotente por request_id dentro del namespace; conflictos, fuentes ajenas o del asistente, reemplazos obsoletos y fuentes cronológicamente anteriores se rechazan. Reemplazo atómico con historial; retiro no borra el mensaje. Borrado de conversación elimina las citas dependientes por FK, sin reactivar antecesores retirados. No garantiza borrado de copias de seguridad. Paginación sin límite global de 40 entradas. Aislamiento respecto al escritor de recuerdos derivados.

11 fixtures nuevos, total 73/73 si la suite completa termina correctamente. Demo `tests/bench_episode_explicit.py`, informe `docs/continuidad-explicit-20261203.json`: base temporal, dos conversaciones y dos namespaces. Guarda Python, SQLite y URL literal; reabre la base, actualiza explícitamente SQLite a PostgreSQL; Python y URL se conservan, SQLite queda en historial y el otro proyecto sigue con MongoDB. Cero llamadas a LLM. El cliente de prueba selecciona manualmente los extractos y los IDs; no prueba comprensión de peticiones en lenguaje natural ni integración con StoneAgent.

Siguiente: interfaz de continuidad acotada por namespace para combinar recuperación de citas explícitas, episodios originales y recuerdos derivados, con paginación y procedencia. Después exponer por MCP y probar con StoneAgent en una base experimental. No integrar aún la reconciliación automática ni migrar main; mantener las citas explícitas fuera de sus mutaciones.


## Fase 5.2 — interfaz unificada de continuidad (2026-12-03)

`episode_context.py` reúne páginas independientes de memoria explícita y derivada, mensajes recientes, coincidencias léxicas en entradas activas de ambos tipos y búsqueda de episodios originales. La búsqueda semántica es opcional (EpisodeSearch configurado sobre la misma base); no indexa automáticamente ni ejecuta síntesis. Se muestran procedencia, estado pendiente y truncamiento; los resultados de cada capa siguen separados. Cada página admite hasta diez elementos; las vistas previas de recuerdos se limitan a 800 caracteres y los textos íntegros se consultan en sus APIs originales. La búsqueda de recuerdos utiliza coincidencia de tokens, no similitud semántica; recorre entradas activas y limita resultados. Las lecturas de cada componente son instantáneas independientes, no una única transacción global. La inicialización crea tablas experimentales; get no escribe. La autorización del namespace sigue siendo responsabilidad del cliente.

Diez pruebas nuevas. Demo `tests/bench_episode_context.py`, informe `docs/continuidad-context-20261203.json`: base temporal, 101 recuerdos explícitos, un recuerdo derivado mediante fixture, dos proyectos y reapertura de base. Encontró Python fuera de la primera página y FLAC en derivados; paginación correcta, 100 mensajes pendientes de síntesis visibles, sin contaminación entre proyectos. Consulta léxica conjunta: 3.37 ms en una ejecución (no prueba de rendimiento general). En otro namespace, EmbeddingGemma real indexó tres mensajes sin errores y recuperó primero el pendiente de restauración de copias al consultar "recuperar un respaldo", sin coincidencia léxica. La búsqueda semántica aplica a episodios, no todavía a las entradas explícitas/derivadas. No se elimina el límite de 40 entradas derivadas del escritor anterior.

Siguiente: servidor MCP de continuidad opt-in, con ruta de base explícita y namespace fijado por configuración, herramientas de lectura y captura controlada; no importar el servidor legacy que arranca el motor real. Probar STDIO en una base temporal, verificar contratos de herramientas y luego conectar StoneAgent con autorización. No se han modificado el repositorio StoneWave original ni StoneAgent.


## Fase 5.3 — MCP de continuidad (2026-12-03)

Servidor independiente `mcp_continuity.py`, STDIO exclusivamente, sin importar el motor legacy ni abrir su base de hechos. Requiere ruta absoluta de EpisodeStore y namespace fijado al iniciar. Por defecto ofrece cuatro herramientas de consulta: continuity_context, continuity_read_message, continuity_read_explicit, continuity_list_explicit. Con --allow-capture habilita continuity_record, continuity_save_explicit y continuity_retire_explicit; con --semantic y --allow-capture habilita continuity_index. La consulta semántica requiere --semantic y un índice existente. No expone síntesis automática ni las variantes experimentales de reconciliación. La inicialización puede crear tablas; el modo de consulta no permite escritura mediante herramientas. El cliente anfitrión es responsable de autenticidad del mensaje y autorización de captura/reemplazo/retiro; la bandera y anotaciones MCP no constituyen autenticación ni consentimiento. No entregar herramientas de captura a un modelo sin control del anfitrión.

Pruebas reales STDIO en bases temporales: `tests/test_mcp_continuity.py`, tres pruebas aprobadas; catálogo de 4/7/8 herramientas según configuración, rechazo de captura en modo consulta, cita inventada rechazada, recuperación después de reiniciar proceso, actualización e historial, aislamiento de otro proyecto y retiro explícito. `tests/bench_mcp_continuity.py` / `docs/continuidad-mcp-20261203.json`: tres mensajes indexados con EmbeddingGemma local; otro proceso de consulta recuperó primero el pendiente de restaurar copias ante "recuperar un respaldo", conservó el enlace explícito y mostró tres mensajes pendientes de síntesis. Sin modificaciones a bases reales.

Ejemplo local de arranque (ruta de ejemplo, el directorio debe ser una ubicación autorizada):

```powershell
py -3.14 mcp_continuity.py --db "C:\ruta\experimental\episodes.db" --namespace "faro" --semantic
```

El proceso STDIO espera un cliente MCP; no es una interfaz interactiva. Para pruebas de escritura el anfitrión puede añadir --allow-capture y controlar las llamadas. Siguiente fase: inspeccionar el mecanismo MCP de StoneAgent y su separación host/modelo; configurar una conexión de consulta primero, base experimental y proyecto fijado, sin activar memoria real ni captura autónoma. El escritor derivado sigue limitado a 40 entradas y no está disponible por MCP.


## Fase 5.4 — StoneAgent, prueba de consulta real (2026-12-03)

Se añade `tests/bench_stoneagent_continuity.py`, que ejecuta el CLI real de StoneAgent con Nemotron y su cliente MCP existente. Configuración efímera con namespace faro, base de episodios temporal, cuatro herramientas de consulta permitidas por nombre y resto denegado; sin --write, --commands ni --allow-capture. El modo workspace de StoneAgent es necesario para llamadas externas autorizadas (su modo read-only bloquea MCP). No se modificó código ni configuración permanente de StoneAgent.

`docs/continuidad-stoneagent-20261203.json`: 2/2 sesiones correctas, petición explícita de consultar MCP. Primera sesión recuperó SQLite, Python, FLAC pendiente y URL exacta; segunda sesión en nuevo proceso recuperó PostgreSQL tras actualización explícita del fixture, conservó los otros tres elementos. Tiempos totales 16.94 y 9.48 s. `docs/continuidad-stoneagent-natural-20261203.json`: 2/2 sesiones correctas con petición natural sin mencionar MCP (10.60 y 8.02 s), aunque se enumeran los datos solicitados. En las cuatro sesiones se observó llamada exitosa a continuity_context; sin escrituras en workspace, sin cambios en el historial explícito durante la consulta y sin texto del otro proyecto. La salida final fue inspeccionada manualmente; las comprobaciones de texto del script no constituyen una evaluación semántica general. No se demuestra que el agente consulte automáticamente en todas las sesiones.

La captura y actualización del fixture fueron realizadas directamente por el anfitrión de prueba, no por StoneAgent. Siguiente paso: incorporar un puente opcional de captura controlada en el anfitrión, registrar mensajes reales con IDs estables, separar captura de la autoridad para modificar memoria explícita, probar autorización, reintentos, reinicio y recuperación en una base experimental. No habilitar escritura MCP general al modelo. Antes de incorporar cambios a main, revisar integridad y escalabilidad pendientes y validar la integración en sesiones de uso real.


## Pendiente de investigación SW — R004 (2026-12-03)

Tecnologías de representación y recuperación vectorial, inspiradas por Memanto (https://github.com/moorcheh-ai/memanto). Comparar el motor de continuidad actual (EmbeddingGemma, float32, coseno, búsqueda exhaustiva NumPy, FTS5/BM25) con representación binaria/MIB, puntuación ITS, Hamming, índices HNSW/IVF, cuantización, reranking y búsqueda híbrida. Priorizar calidad de recuperación, incluyendo negaciones, entidades y cambios de estado; medir también coste/latencia/espacio. Mantener mismo corpus, consultas y modelo para aislar variables; verificar documentación e implementación de MIB/ITS antes de atribuir resultados. Investigar en NucleoStone Research, no sustituir motor ni detener integración actual.

## Fase 5.5 — captura controlada por anfitrión (2026-12-03)

`continuity_capture.py` conserva entrada real antes de inferencia y respuesta final devuelta por el agente; rechaza repetición de turn_id, mantiene entrada ante fallo, no registra trazas ni concede escritura al modelo. `stoneagent_continuity_demo.py` ejecuta agente real con cuatro herramientas MCP de consulta, captura opt-in, ruta explícita de base y namespace. Seis fixtures nuevos aprobados (92 pruebas acumuladas; no se repitió la suite completa en esta fase). `tests/bench_continuity_capture.py` e informe `docs/continuidad-capture-20261203.json`: dos procesos reales, sin recuerdos preparados manualmente. Primera sesión captura mensaje y respuesta (118.27 s); segunda recupera Rust, DuckDB, TOML pendiente y URL exacta vía MCP (6.56 s). Todas las comprobaciones del benchmark pasan, salida 0; tiempo total 125.13 s. Solo base temporal; la demora de primera inferencia no se atribuye a una causa confirmada. No es todavía captura integrada al CLI normal ni memoria explícita autónoma. Siguiente: gestión explícita mediante autorización del anfitrión y prueba de actualización controlada.

## Fase 5.6 — gestión explícita desde StoneAgent (2026-12-03)

`continuity_manage.py` implementa `MemoryManagement`; el anfitrión experimental habilita sus herramientas locales `remember_explicit`, `replace_explicit`, `retire_explicit` solo con `--manage-memory`. El MCP conserva sus cuatro herramientas de consulta. Cada solicitud requiere turno de usuario registrado, cita literal del mensaje actual en guardar/reemplazar, destino activo del mismo namespace para reemplazar/retirar, y confirmación terminal individual que muestra operación, ID, texto previo y nuevo. Solo `y` autoriza; EOF, interrupción, ausencia de respuesta o negativa no autorizan. No se permite aprobar una sesión completa. El anfitrión fija proyecto y origen, no el modelo. Identificador de solicitud derivado de turno y propuesta; reintentos idénticos no duplican escrituras ni repiten confirmación, máximo tres propuestas distintas por turno. Autoridad descartada al terminar el turno incluso si falla. El retiro conserva historial y fuente, no implica borrado; el rechazo de guardar explícitamente no borra el mensaje del registro episódico cuando la captura está habilitada. Una acción ya autorizada y realizada no se deshace si falla una inferencia posterior.

Nueve fixtures nuevos (`tests/test_continuity_manage.py`). Suite completa: 101/101 aprobadas. Benchmark real `tests/bench_continuity_manage.py`, base temporal y respuestas de autorización simuladas. Primer informe `docs/continuidad-manage-20261203.json`: guardar y rechazar correctos; reemplazar falló porque Nemotron inventó `mcp__continuity__replace_explicit`. No se alteró el recuerdo previo. Se aclaró en las instrucciones del anfitrión la diferencia entre nombres de herramientas locales de gestión y MCP de lectura; no se añadieron reglas por dominio. Repetición `docs/continuidad-manage-retest-20261203.json`: 4/4 casos correctos, guardar SQLite, denegar MongoDB, reemplazar SQLite por PostgreSQL y retirar PostgreSQL con historial de dos entradas, total 14.63 s. Reemplazo y retiro solicitaron IDs explícitos; falta comprobar resolución fiable de objetivos por lenguaje natural sin IDs. La confirmación no prueba por sí sola comprensión semántica ni seguridad de todos los entornos. No se modificaron StoneWave ni StoneAgent originales, ni bases reales; git diff --check sin errores (aviso LF/CRLF). No se ha hecho commit.

Siguiente: fase 5.7, piloto de continuidad con petición natural sin ID, prueba de recuperación tras reinicio, contraste de memoria explícita frente a mensajes históricos, y diseño de integración opt-in en StoneAgent; revisar límites de memoria derivada y autorización antes de activar captura real o incorporar a main.

## Validación integral (2026-12-03)

Ejecutados 40 grupos en 226.32 s con `tests/run_continuity_validation.py`, sin detenerse por defectos semánticos. Informe: `docs/validacion-integral-20261203/INFORME.md` y artefactos en ese directorio. 232/232 pruebas automatizadas (131 motor original con fixtures y 101 continuidad), 12/12 controles de integridad y escala léxica (5000 mensajes, 500 explícitos), búsqueda semántica top-3 8/8, recuperación/captura/gestión por StoneAgent 8/8 sesiones de pruebas dirigidas, y 3/4 escenarios naturales completos. Actualización sin ID encontró objetivo correcto pero añadió una frase relativa fuera de alcance y propuso una segunda acción no autorizada; el permiso impidió la escritura adicional. Memoria derivada mantiene decisiones obsoletas y omite detalles; no activar su escritura automática. Siguiente: corregir contrato de actualización explícita, priorizar estado vigente sobre historial, piloto opt-in de StoneAgent con captura y consulta, resolver límites de síntesis y validar índice semántico a escala. Mantener R004 separado. No migración, commit, push ni bases reales.
