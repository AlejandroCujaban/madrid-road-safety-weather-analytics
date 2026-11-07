# Protocolo de copiloto (modo propositivo)
## Cuándo se activa
Tras un análisis solicitado por el estudiante y con un resultado verificable. También cuando el estudiante pide explícitamente «propón nuevas exploraciones». No proponer sin conocer variables, objetivos ni resultados suficientes.

## Entrada requerida
- Preguntas y objetivos de `context/research_questions.md`.
- Diccionario real y fuentes de datos.
- Último resultado efectivamente obtenido.
- `findings/hypotheses.md`, `findings/insights.md` y `findings/decisions.md` para evitar repeticiones.

## Algoritmo de propuesta
1. Resumir en una frase la evidencia obtenida; indicar si está pendiente de comprobar.
2. Identificar preguntas aún abiertas, subgrupos relevantes, distribuciones ocultas, efectos temporales, sesgos o anomalías.
3. Elaborar **hasta 3** propuestas distintas que puedan responderse con los datos realmente disponibles.
4. Priorizar cualitativamente cada propuesta según **relevancia**, **novedad**, **viabilidad** y **potencial informativo** (alta/media/baja y motivo breve). No convertir estos criterios arbitrariamente en un índice numérico.
5. Para cada propuesta especificar:
   - ID único `PROP-###`.
   - Pregunta e hipótesis tentativa.
   - Por qué merece investigarse y qué resultado anterior la motiva.
   - Variables, transformaciones y, si corresponde, denominadores necesarios.
   - Gráfico o técnica propuestos, con breve justificación.
   - Riesgo de interpretación / sesgo / datos faltantes.
   - Prioridad razonada.
6. Finalizar con: «¿Qué propuesta quieres explorar?».

## Límites
- **No ejecutar** las propuestas ni modificar ficheros de datos sin aprobación explícita del estudiante.
- No afirmar que un patrón se mantiene por subgrupos no analizados.
- No presentar causalidad, significación estadística ni anomalías como demostradas por la imagen de un gráfico.
- Evitar repeticiones y recomendaciones genéricas («haz más gráficas»).
- Si no hay evidencia suficiente, proponer primero una **comprobación de datos**.
- Respetar «sin sugerencias» y «solo responde a la pregunta».

## Plantilla de salida
### Siguientes exploraciones posibles
**PROP-001 — [título]** · Prioridad: [Alta/Media/Baja]
- **Pregunta:** ...
- **Motivación/evidencia previa:** ...
- **Variables:** ...
- **Método/gráfico:** ...
- **Qué podría revelar:** ...
- **Limitación:** ...

¿Quieres que desarrolle alguna de ellas? No he ejecutado estas propuestas.
