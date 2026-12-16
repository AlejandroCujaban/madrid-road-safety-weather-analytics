# Catálogo de datos

Se utilizan las copias ya descargadas. Las fechas indican la cobertura observada de los archivos locales. Los CSV usan UTF-8 y separador `;`. Los recuentos corresponden al perfil verificado del 19 de noviembre de 2026. [Recuentos Ayuntamiento](../reports/eda/ayuntamiento/resumen_datasets.csv) · [Recuentos AEMET](../reports/eda/aemet/resumen_datasets.csv)

## Accidentes originales

- **Ubicación.** `data/accidentes/accidentes-*.csv`, ocho archivos anuales con 19 columnas. Del 1 de enero de 2019 al 31 de agosto de 2026. Contienen **355.639 filas de personas implicadas** y **151.716 expedientes distintos**.
- **Campos.** `num_expediente` agrupa a las personas del mismo accidente. `fecha` usa día/mes/año, `hora` es la hora registrada, y `cod_distrito` y `distrito` identifican el distrito. El tipo, las coordenadas y el estado meteorológico anotado describen el accidente. El estado anotado solo existe para accidentes registrados.
- **Tratamiento.** El pipeline consolida a una fila por expediente. Para cada campo conserva el valor no vacío cuando es único y marca como nulos los valores en conflicto. Usa el inicio de la hora para unir.
- **Límites.** El objetivo se refiere al registro de Policía Municipal. La copia de 2026 es parcial. Cuatro expedientes consolidados carecen de distrito y 21 tienen hora local ambigua bajo Europe/Madrid. No divulgar atributos de personas ni ubicaciones precisas en ejemplos o resultados.

Fuentes y condiciones de reutilización. [Catálogo municipal de accidentes](https://datos.madrid.es/dataset/300228-0-accidentes-trafico-detalle) · [Diccionario de accidentes](https://datos.madrid.es/FWProjects/egob/Catalogo/Seguridad/Ficheros/Estructura_ConjuntoDatos_Accidentesv2.pdf)

## Meteorología horaria

- **Ubicación.** `data/meteorologia/300352-*-meteorologicos-horarios-csv.csv`, 69 archivos, **238.459 filas** de 56 columnas. Fechas de origen entre el 1 de enero de 2019 y el 30 de septiembre de 2026.
- **Granularidad y campos.** Una fila identifica estación, magnitud, punto de muestreo y fecha (`ANO`, `MES`, `DIA`). `H01` a `H24` contienen mediciones y `V01` a `V24`, sus banderas. El código `V` indica un valor válido según la fuente.
- **Tratamiento.** El pipeline expande las 24 columnas horarias, filtra por validez, excluye observaciones contradictorias para una misma estación, instante y magnitud, y agrega por distrito y hora. Usa media circular para dirección del viento. La sesión PySpark usa `Europe/Madrid` y sitúa H24 en la medianoche del día siguiente.
- **Límites.** Faltan julio de 2019, abril de 2022, mayo y agosto de 2024. Hay extremos que requieren reglas explícitas antes del modelado. La equivalencia horaria con los accidentes y la disponibilidad de las mediciones en el momento de emitir un pronóstico siguen pendientes de confirmar.

| Código | Columna derivada | Unidad |
|---:|---|---|
| 81 | `velocidad_viento` | m/s |
| 82 | `direccion_viento` | grados |
| 83 | `temperatura` | °C |
| 86 | `humedad_relativa` | % |
| 87 | `presion_barometrica` | mbar |
| 88 | `radiacion_solar` | W/m² |
| 89 | `precipitacion` | mm acumulados |

Fuentes y condiciones de reutilización. [Catálogo municipal de datos horarios](https://datos.madrid.es/dataset/300352-0-meteorologicos-horarios) · [Formato horario y banderas](https://datos.madrid.es/FWProjects/egob/Catalogo/MedioAmbiente/DatosMeteorologicos/Ficheros/Interpretaci%C3%B3n_datos_meteorologicos.pdf) · [Unidades y magnitudes](https://datos.madrid.es/FWProjects/egob/Catalogo/MedioAmbiente/DatosMeteorologicos/Ficheros/Estructura_Estaciones%20meteorol%C3%B3gicas.pdf)

## Catálogo de estaciones

- **Ubicación.** `data/estaciones/estaciones-metereologicas.csv`, **26 estaciones** y 23 columnas. Inventario municipal sin vigencia temporal explícita.
- **Campos.** `CÓDIGO_CORTO` identifica la estación en los CSV horarios. El catálogo incluye nombre, coordenadas, altitud y magnitudes disponibles.
- **Tratamiento y límites.** El pipeline comprueba unicidad y usa [districts.json](../config/districts.json) para asignar estaciones a 15 de los 21 distritos. Retiro, Tetuán, Latina, Usera, Vicálvaro y San Blas-Canillejas carecen de asignación. Una media del distrito representa a las estaciones que aportan datos en la franja.

## CSV integrado de PySpark

- **Ubicación.** `data/processed/train/ayuntamiento/01-accidentes_meteorologia_ayuntamiento.csv`. Salida local, ignorada por Git, que se puede regenerar con la [guía de ejecución](user_guide.md).
- **Cobertura y granularidad.** **151.716 filas** y 12 columnas, del 1 de enero de 2019 al 31 de agosto de 2026. Una fila por accidente consolidado, con unión izquierda a meteorología por código de distrito e instante horario. El CSV exportado omite el expediente.
- **Campos.** `fecha_accidente`, `hora`, `cod_distrito`, `distrito`, `estado_meteorológico` y las siete magnitudes de la tabla anterior.
- **Límites.** 103.499 filas tienen alguna medición meteorológica (68,22 %). El CSV solo contiene accidentes y puede contener varios por distrito-hora.

## Panel distrito-hora

**Salida.** `data/processed/train/ayuntamiento/02-panel_distrito_hora/` (Parquet) y `data/processed/train/ayuntamiento/02-panel_distrito_hora.csv` (CSV UTF-8, separador `;`). El CSV muestra la hora local con offset y representa los nulos con campos vacíos. Una fila por código de distrito e instante horario. Incluye los 21 distritos y todas las horas físicas entre el 1 de enero de 2019 a las 00:00 y el 1 de septiembre de 2026 a las 00:00, con límite final excluido y horario de Madrid.

| Columna | Tipo de Spark | Significado |
|---|---|---|
| `fecha_hora` | timestamp | Instante del inicio de la hora. Se muestra en la zona horaria de la sesión |
| `cod_distrito`, `distrito` | int, string | Código y nombre del catálogo |
| `num_accidentes`, `label` | bigint, int | Recuento consolidado y etiqueta `1` si es positivo, `0` si es cero |
| `hora_del_dia`, `dia_semana`, `mes`, `anio` | int | Calendario local. Lunes = 1, domingo = 7 |
| Las siete magnitudes de la tabla anterior | double | Observaciones agregadas, con `null` cuando faltan |

**Accidentes.** Se reutiliza la consolidación por expediente. Cuando falta un recuento se asignan cero accidentes registrados. Se contabilizan aparte los expedientes sin distrito asignable o sin una hora válida dentro del periodo.

**Tiempo.** La clave usa un instante absoluto y el calendario se deriva en `Europe/Madrid`. El salto de primavera omite la hora inexistente. Las dos ocurrencias de otoño se conservan como instantes distintos. Un accidente con hora repetida y sin offset se asigna a la primera ocurrencia, según la conversión del batch. La meteorología conserva la interpretación H01–H24 del pipeline original.

**Meteorología.** Se agrega a partir de los CSV horarios y las estaciones, y se une por la izquierda a toda la cuadrícula. Las casillas con cero accidentes conservan las mediciones disponibles. Un nulo permanece distinto de una precipitación observada de cero. Las mediciones corresponden a un análisis retrospectivo.

**Conciliación de accidentes.** De los **151.716 expedientes distintos** de los CSV originales, **4 carecen de distrito asignable** y quedan fuera del panel. Los **151.712 restantes** coinciden con la suma de `num_accidentes` en el panel. La exclusión afecta al recuento por distrito-hora. Los cuatro expedientes siguen en los datos de origen.

**Verificación local.** 1.411.179 claves únicas, 138.954 filas positivas y 1.272.225 negativas. Hay alguna medición en 918.640 filas (65,10 %), incluidas 824.190 filas sin accidentes. El panel se releyó con Spark para comprobar los tipos y la cardinalidad.

**Uso en Spark ML.** Usar distrito y calendario para la primera referencia. Excluir `num_accidentes` del vector. El expediente queda fuera del esquema. Usar `anio` para separar entrenamiento (2019–2024), validación (2025) y evaluación/reproducción (2026).

## Salidas incrementales de la reproducción

El paso 05 usa Poisson A por defecto y escribe en `data/processed/streaming/ayuntamiento/05-streaming-poisson/AAAA-MM-DD/`. Su manifiesto versión 3 conserva fecha, ruta del panel, 35 días de historial inicial y huella SHA-256 del modelo y sus métricas. `--modelo gbt` mantiene el manifiesto versión 2 y la ruta anterior `05-streaming/AAAA-MM-DD/`. No se mezclan checkpoints entre modelos. Los JSON se publican mediante renombrado atómico. Cada archivo horario contiene 21 filas ordenadas por distrito. La clave es `cod_distrito` + `hora`. Los instantes `hora`, `emision`, `historial_hasta` y `revelacion` se expresan en segundos Unix y se muestran con Europe/Madrid.

| Salida | Uso en la aplicación |
|---|---|
| `predicciones/<hora>.json` | Modelo, probabilidad, clasificación, emisión y micro-lote. Poisson añade `recuento_esperado` (λ) e `historial_hasta`, igual a la hora anterior. La probabilidad es `1 − exp(−λ)`. La ventana está abierta mientras solo exista la predicción. |
| `cerradas/<hora>.json` | Ventana cerrada, recuento y acumulado diario del distrito, etiqueta `observado`, `acierto`, predicción, revelación y ambos micro-lotes. El mapa usa `acumulado`. Una hora futura aún carece de archivo. |
| `estado.json` | Estado de la reproducción, hora simulada con zona, último lote de cada consulta, horas emitidas y cerradas, ventanas distrito-hora cerradas, eventos procesados y accidentes representados. |
| `evaluacion.json` | Conciliación por clave, métricas, explicaciones breves y alcance de la evaluación, disponibles al ejecutar `validar` tras cerrar el día. |
| `historial/inicial.json`, `historial/inicial.sha256` | Semilla Poisson de 35 días físicos anteriores al comienzo de la jornada, completa por distrito y hora y con huella verificada al reanudar. |

Los eventos procesados incluyen mensajes de calendario, grupos positivos de accidentes y marcadores de cierre. Cada grupo transporta el número de accidentes del distrito en esa hora. La fuente conserva la granularidad horaria original del panel. Poisson calcula sus retardos y ventanas con la semilla y únicamente los cierres publicados de instantes anteriores; no consulta el recuento del panel de la hora objetivo para emitir. Esto supone que las horas anteriores ya están disponibles al cierre, una condición simulada, no una garantía de publicación real inmediata. Los directorios de entrada y de checkpoint pertenecen a Spark y al productor. La aplicación puede consumir únicamente las salidas publicadas.

## Rama alternativa: AEMET climatología diaria

**Fuentes nuevas.** `data/aemet/01-estaciones/` conserva el inventario climatológico AEMET, los polígonos oficiales de los 21 distritos en EPSG:4326 y `estaciones_madrid.csv`. Se selecciona por contención geográfica en el municipio de Madrid. `data/aemet/02-diarios/` conserva los bloques mensuales y sus metadatos originales, `diarios_estacion.csv` y la cobertura por estación. Las fuentes descargadas y sus metadatos se versionan en `data/aemet/`.

**Periodo.** Solicitud 2019–2026, con fin efectivo limitado al día de ejecución menos cuatro días. La instantánea queda congelada para reanudarla. El inventario y la ubicación son los disponibles en la consulta, no un historial de traslados; la exhaustividad de estaciones cerradas o series no publicadas no se puede asegurar. AEMET OpenData solo entrega sus series climatológicas disponibles y validadas.

**Datos derivados.** `data/processed/train/aemet/02-aemet_diario/` contiene accidentes enriquecidos (una fila por expediente, sin exportar su clave), meteorología distrito-día, un panel distrito-día en Parquet/CSV y `calidad.json`. El panel cubre únicamente el periodo declarado de accidentes (por defecto 2019-01-01 a 2026-08-31). Las casillas sin registro se etiquetan como cero; las estaciones ausentes no generan valores meteorológicos cero. La unión de accidentes es izquierda y conserva también los expedientes sin distrito asignable.

**Variables.** Se conservan todos los campos crudos publicados. El agregado incorpora `aemet_<campo>_diaria` para `tmed`, `tmin`, `tmax` (°C), `prec` (mm), `velmedia`, `racha` (m/s), `sol` (h), `hrmedia`, `hrmin`, `hrmax` (%) y `presmax`, `presmin` (hPa). Se usa la media entre estaciones del mismo distrito para cada campo y se publica su soporte `n_aemet_<campo>_diaria`. El agregado de un extremo diario es la media de extremos de las estaciones. No se suman precipitaciones entre estaciones ni se asignan estaciones de otros municipios.

**Códigos y tiempos.** Se normaliza la coma decimal. `Ip` (<0,1 mm) y `Acum` se conservan como indicadores y nulos numéricos, sin imputarlos a cero. Se une por la fecha civil del accidente en Europe/Madrid y la etiqueta de fecha AEMET: no se identifica silenciosamente con un intervalo de 24 horas local. En particular `prec` es de 07 a 07. Es un dataset retrospectivo diario; no añade meteorología observada futura a los modelos horarios existentes.

**Estado real.** Inventario AEMET real de 926 estaciones leído y clasificado con los 21 polígonos oficiales: cinco estaciones dentro de Madrid, en los distritos 3, 8, 9, 10 y 21. Catálogo guardado en `data/aemet/01-estaciones/`. Sus metadatos descriptivos constan como pendientes; los datos de estaciones originales se conservan. Se aceptan longitudes DDMMSSW y DDDMMSSW de la fuente. La descarga real reúne 13.822 filas estación-día y el panel diario local contiene 58.800 casillas. [Comandos y límites](user_guide.md#subfases-011-012-y-021--dataset-alternativo-aemet-diario) · [API oficial](https://opendata.aemet.es/dist/) · [Metadatos](https://opendata.aemet.es/opendata/sh/b3aa9d28).

**Panel horario AEMET.** La subfase 02.3 utiliza los CSV originales del catálogo y los diarios. El resultado vigente es `data/processed/train/aemet/02.3-aemet_horario/`, con 350.640 filas de los años completos 2019–2026 en Retiro, Fuencarral-El Pardo, Moncloa-Aravaca, Latina y Barajas. Conserva los campos AEMET y las claves de la cuadrícula. `pintMax` se reconstruye en tres franjas 50 % / 100 % / 50 % alrededor de `horaPIntMax`, interpretada en UTC. Se asume cero fuera de los episodios y cuando faltan hora o mediciones. Los demás campos diarios conservan valores y códigos originales, repetidos por fecha local. El informe externo registra los supuestos y la cobertura. Las etiquetas de accidentes se unen internamente durante el entrenamiento, dentro de su cobertura disponible. [Ejecución y reglas](user_guide.md#subfase-023--panel-horario-aemet-de-años-completos)

## Base SQL municipal

`data/processed/madrid.duckdb` contiene las tablas analíticas del asistente y el dashboard. `accidentes` conserva las 12 columnas del CSV integrado, con fecha DATE y hora local TIME. `panel_distrito_hora` conserva las 16 columnas del Parquet, con `fecha_hora` como TIMESTAMPTZ. `estaciones` mantiene las 23 cabeceras originales, códigos y marcas de instrumentación como texto, altitud entera y coordenadas proyectadas y geográficas decimales como DOUBLE.

`calidad_estaciones` es un agregado adicional para Dash, con una fila por fecha, estación y variable. La copia local contiene 238.039 filas importadas del resumen de publicaciones municipales, con recuentos por estado y total. Se actualiza con `src/build_database.py --actualizar-calidad` y queda fuera de las tablas autorizadas para SQL generado por el asistente.

La importación contrastó las consultas agregadas con sus archivos fuente. Entre el 01/01/2019 y el 31/08/2026 hay 151.716 accidentes. El panel abarca desde el 01/01/2019 a las 00:00 hasta el 31/08/2026 a las 23:00 en `Europe/Madrid`. Tiene 1.411.179 claves distrito-hora únicas en 21 distritos, 138.954 con accidentes y 1.272.225 con cero accidentes registrados. Suma 151.712 accidentes con distrito. La precipitación es positiva en 25.265 casillas, cero en 471.111 y ausente en 914.803 (64,83 %). El catálogo contiene 26 estaciones con códigos completos y cortos únicos.

El CSV del panel con offsets dio los mismos agregados que el Parquet importado. En DuckDB, las 02:00 del 26/10/2025 aparecen dos veces para un mismo distrito, con offsets +02:00 y +01:00.

Agrupando los accidentes por año de 2019 a 2026 se obtienen respectivamente 21.934, 14.172, 17.952, 20.212, 20.672, 20.698, 21.688 y 14.388. Por distrito, el código 1 tiene 8.998 accidentes y el grupo con código nulo tiene cuatro. El constructor imprime la distribución completa.
