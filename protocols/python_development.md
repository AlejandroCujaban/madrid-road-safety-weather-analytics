# Guía de desarrollo Python

Aplicar `AGENTS.md`, en particular las reglas de idioma, reproducibilidad y protección de datos. Usar nombres técnicos en inglés y mantener los mensajes y la documentación de uso en español; conservar los nombres originales de las fuentes y sus interfaces cuando modificarlos rompa la compatibilidad.

## Código y documentación

- Separar lectura, transformaciones y salida; mantener interfaces claras y efectos secundarios identificables.
- Documentar dependencias, configuración, comandos y supuestos de forma que otra persona pueda reproducirlos. No sobrescribir datos originales.
- En Spark ML, evitar fuga temporal y comparar con una referencia apropiada; registrar particiones, parámetros y métricas. En streaming, documentar fuente, ventanas, estado y naturaleza real o simulada de los eventos.

## Pruebas unitarias

- Cubrir transformaciones y reglas significativas con ejemplos pequeños, incluidos nulos, límites y conflictos cuando sean relevantes. Usar datos sintéticos o agregados, sin datos personales.
- Registrar el comando y las dependencias necesarias. Una prueba propuesta no cuenta como ejecutada hasta comprobar su resultado.

## Pruebas de integración

- Comprobar los flujos entre componentes con entradas pequeñas y resultados esperados; incluir, cuando estén implementados, los recorridos pertinentes de Spark ML y Structured Streaming.
- Aislar archivos temporales y dependencias externas; documentar las condiciones del entorno y las pruebas que no puedan ejecutarse.

## Integración continua

Crear y mantener scripts de GitHub Actions que instalen las dependencias declaradas y ejecuten las comprobaciones y pruebas pertinentes, incluida la configuración de Java/Spark cuando haga falta. El flujo debe ser reproducible sin datos locales privados. Documentar cualquier omisión o prueba que requiera recursos externos; no afirmar que CI funciona hasta verificar una ejecución.
