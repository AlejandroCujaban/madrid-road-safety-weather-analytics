# Contexto del dominio

El proyecto estudia accidentes registrados en el municipio de Madrid y su distribución temporal y espacial. El origen, cobertura y condiciones de registro de los archivos locales deben contrastarse con la documentación de la fuente.

Un **accidente** se identifica provisionalmente mediante `num_expediente`, previa comprobación de unicidad. El **estado meteorológico** de los archivos es una categoría registrada en cada accidente. La **exposición** representa el tráfico o tiempo de circulación bajo cada condición: sin ella, los recuentos no son tasas de riesgo comparables.

Hora, estacionalidad, tráfico, infraestructura y cambios de registro pueden influir en los patrones. Una asociación no demuestra causalidad; los datos de accidentes no describen por sí solos los periodos sin accidentes ni permiten calcular la probabilidad por viaje.

