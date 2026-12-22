# GenGarage RAG

POC de una API de consulta documental. Usa **FastAPI**, **Azure AI Search** para recuperar fragmentos y **Azure OpenAI** para generar respuestas basadas en esos fragmentos.

## Funcionalidades

- **Consulta RAG (`POST /ask-rag`)**: busca hasta cinco fragmentos de documentos originales PDF/DOCX con búsqueda híbrida en Azure AI Search y los envía como contexto a Azure OpenAI. El modelo usa solo los fragmentos pertinentes, responde de forma concisa y cita los que respaldan la respuesta; la interfaz muestra únicamente esas fuentes y agrupa sus páginas por documento.
- **Interfaz web**: desde `/` permite cargar PDF/DOCX en Blob Storage, consultar el repositorio RAG, ver respuestas y fuentes, y revisar el listado actualizado de documentos.
- **Catálogo y gestión (`GET`/`POST`/`DELETE /api/documents`)**: muestra los originales PDF/DOCX del contenedor configurado, carga nuevos documentos con metadatos compatibles y permite eliminar un original. Las cargas no sobrescriben archivos existentes; la interfaz siempre solicita confirmación y la API requiere `confirmed: true` para eliminar.
- **Demostraciones experimentales**: conserva la consulta directa de PDF (`POST /ask-direct`), la consulta de comparación (`POST /experimental/ask-rag`) y ambos evaluadores.
- **Conversión experimental**: la Azure Function que genera TXT/Markdown está desactivada por defecto; se puede habilitar para demostraciones.
- **Disparo del indexer**: una Function independiente recibe eventos de Event Grid para PDF/DOCX nuevos y solicita ejecutar el indexer de Azure AI Search ya existente. No transforma ni duplica los documentos.
- **Comprobación de estado (`GET /health`)**.

La API presupone que los recursos de Azure AI Search ya existen y que el índice está creado, poblado y configurado para consultas vectoriales y metadatos de fuentes. La indexación la realiza el indexer de Azure ya configurado; [func-gengarage-indexer-trigger](func-gengarage-indexer-trigger/README.md) solo solicita su ejecución tras una carga detectada por Event Grid.

## Requisitos

- Python y PowerShell en Windows.
- Una suscripción y recursos accesibles de Azure OpenAI y Azure AI Search.
- Un índice de Azure AI Search con los campos que consulta el código: `chunk_id`, `parent_id`, `title`, `chunk`, `sourcefile`, `source_format`, `source_document`, `page_number_int` y el campo vectorial `text_vector`.
- Un vectorizador configurado en el índice para que Azure AI Search genere el embedding de la pregunta mediante Azure OpenAI. La aplicación envía el texto de la pregunta a Azure AI Search; no calcula directamente el embedding.

## Instalación

Desde la carpeta raíz del proyecto:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Para configurar y desplegar el disparador de indexación, consulta [func-gengarage-indexer-trigger/README.md](func-gengarage-indexer-trigger/README.md). Es una Function App separada de `gengarage-converter-final`.

Si ya existe `.venv`, actívalo y ejecuta la instalación de dependencias:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Configuración

Crea `app\.env` (no subas este archivo al repositorio) y configura:

```dotenv
AZURE_OPENAI_ENDPOINT=https://aoai-gengarage-poc.openai.azure.com/openai/responses?api-version=2025-04-01-preview
AZURE_OPENAI_API_KEY=<pega-aqui-la-clave-de-Azure-OpenAI>
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-6-luna

AZURE_SEARCH_ENDPOINT=https://<servicio-search>.search.windows.net
AZURE_SEARCH_API_KEY=<clave-de-azure-search>
AZURE_SEARCH_INDEX=<nombre-del-indice>

# El evaluador y /ask-rag resuelven el catálogo de Blob.
# Localmente también se carga desde gengarage-converter-final\.env.
SOURCE_STORAGE_CONNECTION_STRING=<cadena-de-conexion-rotada>
SOURCE_CONTAINER=documentospdf
```

Para esta configuración, el endpoint es la URL de Responses API indicada arriba y el deployment es `gpt-6-luna`. Introduce la clave del recurso en `AZURE_OPENAI_API_KEY`: en Azure Portal, abre el recurso `aoai-gengarage-poc`, ve a **Keys and Endpoint** y copia una de sus claves. Guarda el valor solo en `app\.env`, no en el ejemplo ni en el repositorio. Si Azure AI Search usa un endpoint privado, el equipo debe tener acceso a la red y al DNS privados correspondientes.

El ejemplo completo, sin credenciales reales, está en [app/.env.example](app/.env.example).

## Iniciar la API

Desde la raíz del proyecto:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

La interfaz web está en <http://127.0.0.1:8000/> y la documentación interactiva de la API en <http://127.0.0.1:8000/docs>. Para detener el servidor, pulsa `Ctrl+C` en la terminal.

La interfaz acepta PDF y DOCX de hasta 50 MB. La carga escribe en `SOURCE_CONTAINER`; la indexación de PDF/DOCX depende de que Event Grid y el indexer de Azure estén configurados y activos. Un archivo recién cargado puede tardar en aparecer en los resultados RAG. El borrado elimina el original de Blob Storage, pero no garantiza la eliminación de fragmentos ya indexados en Azure AI Search; eso depende de la política de borrado del indexer. La API sigue ligada a `127.0.0.1` por defecto y no incluye autenticación.

## Uso y pruebas

Consulta la [guía de uso](GUIA_USO.md) para probar la API desde Swagger UI o desde PowerShell, ejecutar los scripts de integración y lanzar la evaluación comparativa.

Las pruebas unitarias del backend se ejecutan sin llamadas a Azure:

```powershell
python -m unittest discover -s tests -v
```

`POST /ask-rag` acepta una pregunta en JSON o formulario. Los parámetros de comparación no forman parte del contrato normal:

```json
{
  "question": "¿Qué exige el documento?"
}
```

Las referencias devueltas incluyen el nombre físico del documento original. `page_number` se devuelve solo para PDF cuando el indexador proporciona un entero positivo; para DOCX se devuelve `null`, porque los page units que Document Intelligence calcula para Word (bloques de hasta 3000 caracteres) no equivalen a páginas físicas/impresas. No se infiere una página. Las consultas experimentales por documento/representación se conservan en `POST /experimental/ask-rag`.

### Contrato requerido del índice y trazabilidad

La definición del índice y el skillset/indexer no están versionados en este repositorio. La API lee `page_number_int` para PDF (entero positivo o ausente) y lo presenta en la respuesta como `page_number`. Para DOCX devuelve `page_number: null`: Document Intelligence calcula unidades de página para Word según bloques de hasta 3000 caracteres, que no representan su paginación física/impresa. Antes de desplegar, comprueba que `source_format`, `source_document` y `sourcefile` se proyectan correctamente. Después de ajustar las proyecciones, reindexa los originales PDF/DOCX.

El número de página no se obtiene del identificador del chunk ni del TXT/Markdown experimental. El original en Blob sigue siendo la entrada del flujo principal.

## Evaluación comparativa de representaciones

Desde la raíz, ejecuta:

```powershell
python -m evaluation.runruneo_evaluation
```

El nuevo ejecutor lee `evaluation\golden_dataset.json`, consulta el catálogo Blob y realiza tres ejecuciones RAG por pregunta: documento original, TXT y MD. Escribe `evaluation\results\evaluation_results.json`, `evaluation_comparison.csv`, `evaluation_summary.csv` y `evaluation_summary.json`. Usa `source_format` y `source_document` en el filtro híbrido de Azure AI Search y no modifica los recursos de Azure.

Las puntuaciones de calidad quedan pendientes de revisión manual. Los tokens generativos vienen de la respuesta de Azure OpenAI; los tokens de embeddings se informan como estimaciones, no como uso facturado. No se calcula coste monetario porque no se han configurado precios vigentes por región y deployment. Los archivos nuevos no se sobrescriben automáticamente.

**Bloqueo de datos actual:** el Golden Dataset referencia `ES Localret BCN - PPT (1).pdf` para las preguntas 7–10, pero ese original no está en el contenedor que contiene `1-CPM...pdf`, `2-CPM...pdf` y `4-CPM...docx`. Se mantienen las preguntas y respuestas; esas ejecuciones constarán como `NOT_AVAILABLE`. Además, los campos de trazabilidad consultados en Search están actualmente vacíos, por lo que habrá que corregir/verificar la proyección y reindexar manualmente antes de obtener resultados comparables.

La comparación anterior entre PDF directo y RAG se conserva en `evaluation\run_evaluation.py`:

```powershell
python .\evaluation\run_evaluation.py
```

## Evaluación histórica directa vs RAG

El evaluador usa `evaluation\golden_dataset.json` y los PDFs de `evaluation\documents\`. El dataset actual contiene diez casos; la última ejecución registrada completó los diez flujos directos y RAG. Para cada pregunta compara:

1. Azure OpenAI con el PDF completo (`direct`).
2. Búsqueda híbrida en Azure AI Search y generación con los fragmentos recuperados (`RAG`).

Registra las respuestas, la respuesta esperada, tokens de entrada/salida reportados por Azure OpenAI, tiempos y fuentes recuperadas en `evaluation\results\evaluation_results.csv`. También registra una estimación de tokens para la consulta vectorial; no es una medición de coste facturado. El script no calcula una puntuación automática de calidad: `expected_answer` queda disponible para revisión.

La ejecución actual indica una reducción media del 70,3 % en tokens de Azure OpenAI con RAG, pero un tiempo total medio 0,56 s mayor. El informe visual está en [`evaluation/results/INFORME_EVALUACION.html`](evaluation/results/INFORME_EVALUACION.html). Consulta el [README de evaluación](evaluation/README.md) para ver el estado y los pendientes, y la [guía de uso](GUIA_USO.md) para los pasos y el comando.

## Estructura principal

```text
app/
  main.py                 API FastAPI
  azure_openai_client.py  Cliente y generación de respuestas
  azure_search_client.py  Recuperación híbrida de Azure AI Search
  test_azure_openai.py    Prueba de conexión con Azure OpenAI
  test_search.py          Prueba de recuperación de documentos
  test_rag.py             Prueba completa de recuperación y generación
  .env                    Configuración local (no versionar)
evaluation/
  golden_dataset.json     Preguntas y respuestas esperadas
  documents/              PDFs usados por la evaluación
  run_evaluation.py       Ejecución comparativa y exportación CSV
  results/                CSV e informe visual de la ejecución actual
requirements.txt
GUIA_USO.md
```

## Seguridad y costes

- No publiques ni compartas las claves. Si una clave se expone, rótala en Azure y actualiza `app\.env`.
- La API no implementa autenticación. Está ligada a `127.0.0.1`; no la expongas a una red pública sin añadir controles de acceso.
- Las consultas de prueba contactan servicios de Azure y pueden consumir cuota o generar costes.
- Los documentos y preguntas se envían a los servicios de Azure configurados.
#   G e n G a r a g e - R A G _ 2  
 