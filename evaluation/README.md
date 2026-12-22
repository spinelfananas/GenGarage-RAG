# Evaluación comparativa de GenGarage RAG

## Comparación ORIGINAL / TXT / MD

Ejecuta la evaluación nueva desde la raíz del repositorio:

```powershell
python -m evaluation.runruneo_evaluation
```

Cada pregunta se ejecuta en tres escenarios sobre el mismo identificador lógico:

- `original`: usa la extensión del blob original registrada en sus metadatos. Un DOCX original se consulta como `docx`, nunca como un PDF intermedio.
- `txt`: consulta exclusivamente chunks TXT.
- `md`: consulta exclusivamente chunks Markdown.

El evaluador consulta el catálogo del contenedor configurado en `SOURCE_CONTAINER` (por defecto `documentospdf`). Usa `SOURCE_STORAGE_CONNECTION_STRING` o `SOURCE_STORAGE_BLOB_URL`; localmente puede reutilizar la configuración de `gengarage-converter-final/.env`. No modifica blobs, índices ni indexadores.

La búsqueda de cada ejecución filtra en Azure AI Search, dentro de la propia consulta híbrida, por `source_format` y `source_document`. Los filtros se construyen internamente; no se aceptan expresiones OData del usuario.

Los resultados nuevos son:

- `results/evaluation_results.json`: registros completos, respuestas, fragmentos, referencias, estados y métricas.
- `results/evaluation_comparison.csv`: una fila por pregunta y escenario.
- `results/evaluation_summary.csv` y `results/evaluation_summary.json`: agregados por escenario.

Estados: `SUCCESS`, `NOT_AVAILABLE`, `NO_RESULTS` y `ERROR`. Se crean exactamente tres registros por pregunta. El evaluador no asigna puntuaciones automáticas: `quality_score` queda vacío para revisión manual. Los tokens generativos proceden de `response.usage`; los tokens de embeddings se etiquetan como estimaciones `cl100k_base`, porque Search no devuelve el uso histórico por documento. Los errores y documentos ausentes no se contabilizan como consumos cero.

No se calcula un coste monetario: no hay precios configurados para la región y el deployment de Azure. Los tokens medidos/estimados quedan exportados para poder calcularlo cuando se proporcione esa tarifa.

Para no perder resultados anteriores, el ejecutor se niega a sobrescribir los cuatro archivos de la nueva evaluación. Archívalos o renómbralos antes de repetirla.

### Estado de los datos comprobados

El contenedor contiene los originales `1-CPM...pdf`, `2-CPM...pdf` y `4-CPM...docx`, con sus versiones TXT y MD y metadatos coherentes. El DOCX es el original Word; el formato indexable esperado para el escenario original es `docx`.

El Golden Dataset actual asigna las preguntas 7–10 a `ES Localret BCN - PPT (1).pdf`, que no está en ese contenedor, mientras que no tiene preguntas asignadas al DOCX `4-CPM...`. El dataset se conserva sin cambios: esas doce ejecuciones se registrarán como `NOT_AVAILABLE`; no se reasignarán preguntas a otro documento.

Azure AI Search devuelve 59 chunks, pero en la consulta de solo lectura `source_format`, `source_document` y `sourcefile` aparecen nulos. Por ello, aunque las pruebas locales validan la construcción de filtros, la evaluación real no podrá recuperar chunks de forma aislada hasta que un administrador corrija/verifique las proyecciones y vuelva a indexar manualmente. El acceso de lectura a la definición del índice devolvió HTTP 403. No se modificó ni ejecutó ningún recurso de Azure.

## Evaluación histórica directa vs RAG (`run_evaluation.py`)

El script histórico compara dos flujos:

Comparar, sobre un conjunto de preguntas y documentos de referencia, dos flujos:

1. **GPT directo**: se envía el PDF completo y la pregunta a Azure OpenAI.
2. **GPT + RAG**: Azure AI Search recupera hasta cinco fragmentos y Azure OpenAI genera una respuesta a partir de ellos.

El evaluador recoge datos de ejecución para facilitar el análisis. **No determina automáticamente cuál respuesta es mejor ni calcula una puntuación de calidad.**

## Resultados históricos

El script `run_evaluation.py` está implementado y el dataset ya contiene diez casos concretos. Los tres PDFs incluidos en `documents/` cubren todos los nombres de archivo referenciados por el dataset.

La ejecución registrada el 25/11/2026 completó las **10 de 10 preguntas** en ambos flujos y recuperó cinco fuentes RAG por pregunta. El CSV contiene las respuestas directas y RAG para los diez casos.

### Resultado de la ejecución actual

| Indicador | GPT directo | RAG |
|---|---:|---:|
| Tokens medios reportados por Azure OpenAI | 20.193 | 5.995 |
| Tiempo medio total | 3,81 s | 4,37 s |
| Tiempo medio de búsqueda | — | 0,83 s |

En esta muestra, RAG usó aproximadamente un **70,3 % menos de tokens del modelo**, pero tardó **0,56 s más de media**. Una revisión manual inicial encontró la idea principal esperada en las respuestas de ambos métodos para las diez preguntas; esto no es una puntuación formal ni comprueba cada afirmación frente a las fuentes.

Por cada pregunta completada, el script registra en `results/evaluation_results.csv`:

- Pregunta, respuesta esperada y documento de referencia.
- Respuestas generadas por el flujo directo y por RAG.
- Tokens de entrada, salida y total reportados por Azure OpenAI.
- Tiempo del flujo directo, de búsqueda y generación RAG, y tiempo RAG total.
- Una estimación de tokens de la pregunta para la consulta vectorial.
- Fuentes recuperadas por Azure AI Search, serializadas como JSON en una celda CSV.

La estimación de tokens usa `cl100k_base`; no representa el consumo facturado exacto. El valor `expected_answer` se guarda para comparación posterior, pero no se usa para juzgar las respuestas.

## Preparación para el evaluador histórico

1. Instala las dependencias desde la raíz del proyecto:

   ```powershell
   python -m pip install -r requirements.txt
   ```

2. Configura las credenciales de Azure en `app\.env`. Deben estar disponibles Azure OpenAI y Azure AI Search.
3. Revisa o amplía `golden_dataset.json` con preguntas y respuestas esperadas. Los diez casos actuales ya están cumplimentados.
4. Para cada nueva entrada, coloca el PDF indicado por `source_document` dentro de `documents/` y usa el nombre exacto del archivo.
5. Comprueba que Azure AI Search tenga indexado el material pertinente, con los campos y vectorizador que necesita la aplicación.

### Formato del dataset

El archivo debe ser un array JSON. Cada objeto debe contener:

```json
[
  {
    "id": "1",
    "question": "Pregunta concreta que se evaluará",
    "expected_answer": "Respuesta de referencia revisada",
    "source_document": "documento.pdf",
    "source_format": "pdf"
  }
]
```

Usa identificadores únicos y respuestas de referencia que permitan una revisión consistente. El campo `source_document` es el nombre de un archivo en `evaluation\documents\`, no una ruta absoluta. `source_format` acepta `pdf`, `docx`, `txt` o `md`; si se omite, la evaluación consulta `pdf`. Cada búsqueda filtra por un solo formato.

## Ejecución histórica

Desde la raíz del proyecto, con el entorno virtual activado:

```powershell
python .\evaluation\run_evaluation.py
```

El script crea `evaluation\results\` automáticamente y escribe `evaluation_results.csv`. Los errores se informan por pregunta. Si algunas preguntas fallan, se puede generar un CSV parcial con las que sí finalizaron; si ninguna termina, no se escribe el CSV. Revisa el resumen de completadas y los mensajes de error antes de comparar resultados.

El informe visual de la ejecución actual está en [`results/INFORME_EVALUACION.html`](results/INFORME_EVALUACION.html). El evaluador **no lo regenera**: si vuelves a ejecutar el script, el CSV se reemplaza y el informe HTML debe actualizarse para representar esa nueva ejecución.

La ejecución realiza llamadas reales a Azure OpenAI y Azure AI Search. Puede tardar y consumir cuota o generar costes.

## Pendiente antes de considerar la evaluación completa

- [ ] Ampliar el dataset y probar casos variados, incluidos preguntas sin respuesta en los documentos.
- [ ] Puntuar sistemáticamente corrección, cobertura y respaldo en fuentes. No hay una métrica automática de calidad; la revisión actual es preliminar.
- [ ] Validar que la fuente esperada aparece entre los documentos recuperados y que las afirmaciones adicionales están sustentadas.
- [ ] Corregir el caso en que la búsqueda RAG no devuelve documentos: con `return_usage=True`, el flujo puede devolver un tipo distinto al que espera el evaluador y hacer que esa pregunta se omita.
- [ ] Automatizar la actualización del informe agregado y HTML. El informe actual es una instantánea manual del CSV existente.
- [ ] Si se necesita estimar costes, incorporar precios vigentes por modelo y separar claramente el coste medido del estimado. El CSV actual no calcula costes.
- [ ] Mejorar la señal de fallo en ejecuciones parciales: actualmente el script continúa con otras preguntas y puede guardar un CSV parcial.

## Estructura

```text
evaluation/
  README.md                 Este documento
  run_evaluation.py         Ejecutor de la comparación
  golden_dataset.json       Dataset actual de diez casos
  documents/                PDFs de referencia
  results/
    evaluation_results.csv  Resultados de la última ejecución disponible
    INFORME_EVALUACION.html Informe visual de esa ejecución
```
