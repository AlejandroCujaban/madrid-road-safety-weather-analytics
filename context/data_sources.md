# Fuentes de datos

| ID | Fuente | Cobertura y granularidad | Estado y limitaciones |
|---|---|---|---|
| DS-001 | `data/accidentes-2019.csv` a `accidentes-2026.csv` | Archivos anuales con expedientes y datos de implicados. | URL de origen, licencia, descarga, cobertura efectiva y cambios de esquema pendientes de verificar. 2026 puede ser parcial. |
| DS-002 | `data/processed/accidentes_unificados.csv` | Derivado de `src/data_processing.py`. | Agrupa por expediente y replica filas por tipos de vehículo distintos; elimina el expediente. Sus filas no son accidentes ni vehículos identificados. |
| DS-003 | Meteorología histórica independiente | Pendiente de selección; preferiblemente por hora y estación, con periodos sin accidentes. | Proveedor, licencia, cobertura, unidades y disponibilidad pendientes. |
| DS-004 | Tráfico o exposición | Fuente pendiente. | Necesaria para comparar tasas por exposición. |

## Uniones y carga

Validar separador, codificación, esquemas, fechas, nulos y claves. Comprobar unicidad de expediente y conflictos antes de consolidar. Para unir meteorología definir zona horaria, intervalos, asignación de estación a distrito, tolerancia y tratamiento de faltantes; para predecir usar solo información disponible previamente.

## Privacidad

Los originales contienen atributos de personas y ubicaciones precisas. Usar el mínimo necesario y publicar agregados; revisar grupos pequeños y condiciones de licencia antes de compartir.

