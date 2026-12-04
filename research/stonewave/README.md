# StoneWave: checkpoint experimental 2026-12-04

R004?R010 y R005-waves: c?digo, documentaci?n y resultados de pruebas sint?ticas conservados para continuar la investigaci?n. No es una versi?n estable ni sustituye el motor principal.

## Estado

- Motor unificado experimental: continuidad, episodios y citas originales, recuperaci?n sem?ntica, ?ndices, cambios confirmados, borrado de fuentes y mesa de energ?a. ?ltima regresi?n local del motor antes de este respaldo: 204 pruebas, OK.
- Investigaci?n de temas, ramas, atenci?n, energ?a, recuperaci?n contextualizada y dreaming: consultar los README de cada carpeta. R010 es el punto de continuaci?n; falta validar relaciones a distancia, elegir mecanismos, integrar y probar en conjunto.
- Prototipos de investigaci?n separados del motor: no se han desplegado ni migrado datos reales.

## Reproducci?n

Se conserva el c?digo de los experimentos sin modificar sus rutas relativas. En el entorno original, el repositorio experimental se llama `StoneWave-unified` y estas carpetas viven en `Research/stonewave`, ambos bajo el mismo directorio padre. Para reproducir las pruebas desde otro equipo, clonar esta rama como `StoneWave-unified` y copiar las carpetas R* de aqu? a la ruta hermana `Research/stonewave`. R005-waves requiere adem?s una copia del StoneWave original (base 31017ec). Las pruebas de agente necesitan StoneAgent como repositorio hermano. Algunos benchmarks requieren Ollama con los modelos indicados en la documentaci?n y/o dependencias opcionales y el reranker descargado aparte. Las salidas JSON existentes deben conservarse y elegir un nombre nuevo al repetir pruebas.

Se excluyen deliberadamente bases de datos reales, credenciales, modelos descargados, cach?s y registros de consola locales. Los resultados JSON y la documentaci?n conservan las m?tricas experimentales. No se incluye investigaci?n ajena a StoneWave.
