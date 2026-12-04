# StoneWave: checkpoint experimental 2026-12-04

R004–R010 y R005-waves: código, documentación y resultados de pruebas sintéticas conservados para continuar la investigación. No es una versión estable ni sustituye el motor principal.

## Estado

- Motor unificado experimental: continuidad, episodios y citas originales, recuperación semántica, índices, cambios confirmados, borrado de fuentes y mesa de energía. Última regresión local del motor antes de este respaldo: 204 pruebas, OK.
- Investigación de temas, ramas, atención, energía, recuperación contextualizada y dreaming: consultar los README de cada carpeta. R010 es el punto de continuación; falta validar relaciones a distancia, elegir mecanismos, integrar y probar en conjunto.
- Prototipos de investigación separados del motor: no se han desplegado ni migrado datos reales.

## Reproducción

Se conserva el código de los experimentos sin modificar sus rutas relativas. En el entorno original, el repositorio experimental se llama `StoneWave-unified` y estas carpetas viven en `Research/stonewave`, ambos bajo el mismo directorio padre. Para reproducir las pruebas desde otro equipo, clonar esta rama como `StoneWave-unified` y copiar las carpetas R* de aquí a la ruta hermana `Research/stonewave`. R005-waves requiere además una copia del StoneWave original (base 31017ec). Las pruebas de agente necesitan StoneAgent como repositorio hermano. Algunos benchmarks requieren Ollama con los modelos indicados en la documentación y/o dependencias opcionales y el reranker descargado aparte. Las salidas JSON existentes deben conservarse y elegir un nombre nuevo al repetir pruebas.

Se excluyen deliberadamente bases de datos reales, credenciales, modelos descargados, cachés y registros de consola locales. Los resultados JSON y la documentación conservan las métricas experimentales. No se incluye investigación ajena a StoneWave.
