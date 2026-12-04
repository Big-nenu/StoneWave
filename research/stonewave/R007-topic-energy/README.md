# R007 — Residencia de temas y foco temporal
2026-12-04. Simulación aislada, no implementación de almacenamiento ni validación del agente. 12 temas, mesa de 4, 90 días x 3 sesiones/día x 3 semillas x 4 patrones = 3240 eventos de uso confirmado oracle. No se cuenta una continuación como nueva predicción independiente. Políticas: energía base .5 refuerzo .1, media vida 14 días, piso .15; uso reciente, frecuencia, alternancia reciente/frecuente. Valores experimentales.
| Patrón (810 eventos cada uno) | Reciente | Frecuencia | Energía | Híbrido |
|---|---:|---:|---:|---:|
| Estable |646|726|724|655|
| Rotación cada 10 días |637|311|407|520|
| Mixto |403|474|479|473|
| Ráfagas cada 2 días |397|263|262|399|
| Total |2083|1774|1872|2047|
No ganador universal. Reciente gana total en esta distribución, no evidencia general. Mesa anticipada no sabe el siguiente tema.
## Ciclo SW
15 días de uso diario; otros cinco temas durante 90 días. Energía SW día15 .952, día30 .453 (ya fuera de mesa por capacidad), día60 .103, día90 .023, día104 .0116. Día105 el usuario retoma SW: foco se activa inmediatamente, energía .111, sigue fuera de mesa habitual. Por eso bench_topic_energy_overlay.py añade espacio temporal para foco, desplazando el último tema anticipado sin superar capacidad. Día105 mesa efectiva [SW,Other,SA,SB], mesa habitual [Other,SA,SB,SG]. Tres referencias de fixture intactas (invariante en simulación, no prueba de DB real). No hay eliminación ni movimientos de datos.
Resultados topic-energy-20261204.json y topic-energy-overlay-20261204.json (segunda repetición mismos eventos, añade overlay). Falta validar energía con focos inferidos y errores, reactivación por recuperación real, persistencia, temas simultáneos, fijados, selección de capacidad y media vida, y comparar calidad de respuesta del agente.
## Decisión
Mantener separados foco actual y prioridad habitual. Tema activado no depende de energía; salida de mesa no equivale a olvido. No usar energía como criterio de verdad o filtro de búsqueda. No adoptar aún arquitectura de árboles. Probar una pequeña maqueta persistente de mapa de temas con fuentes y recuperación global antes de cambiar SW.
