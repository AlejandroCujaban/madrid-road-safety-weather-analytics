# Protocolo de calidad de datos
## Inspección mínima
- Dimensiones, tipos inferidos y tipos esperados.
- Ausencias por variable y patrón de ausencia por subgrupo/tiempo.
- Duplicados: definir clave y distinguir registros repetidos legítimos.
- Valores imposibles, rangos y categorías inconsistentes.
- Fechas, zonas horarias, granularidad, cobertura y frecuencia de muestreo.
- Outliers: no asumir automáticamente que son errores.
- Consistencia de joins, cardinalidad y recuentos antes/después de unir.
- Sesgo de selección/cobertura y sensibilidad de denominadores.

## Salida exigida
Tabla de incidencias: variable, problema, número/porcentaje real, impacto potencial, acción propuesta y estado. Ninguna corrección automática sin comunicar su impacto; conservar datos brutos.
