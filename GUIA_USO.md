# Guía de uso

Esta guía cubre la configuración local, las pruebas y las dos operaciones de consulta de GenGarage RAG.

## 1. Preparar el entorno

Abre PowerShell en la carpeta raíz del proyecto:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Si todavía no tienes el entorno virtual:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## 2. Configurar Azure

Crea `app\.env` con los datos de tus recursos. No uses las claves de ejemplo ni compartas las claves reales:

```dotenv
AZURE_OPENAI_ENDPOINT=https://aoai-gengarage-poc.openai.azure.com/openai/responses?api-version=2025-04-01-preview
AZURE_OPENAI_API_KEY=<pega-aqui-la-clave-de-Azure-OpenAI>
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-6-luna

AZURE_SEARCH_ENDPOINT=https://<servicio-search>.search.windows.net
AZURE_SEARCH_API_KEY=<clave-de-azure-search>
AZURE_SEARCH_INDEX=<nombre-del-indice>
```

Pega la clave en el valor `AZURE_OPENAI_API_KEY` de `app\.env`. En Azure Portal, abre el recurso `aoai-gengarage-poc` y copia una clave desde **Keys and Endpoint**. No compartas ni subas ese archivo al repositorio. El deployment configurado es `gpt-6-luna`; el endpoint incluye la ruta Responses y `api-version` que necesita el cliente. El índice debe estar poblado y contener `chunk_id`, `parent_id`, `title`, `chunk`, `sourcefile`, `source_format`, `source_document`, `page_number_int` y `text_vector`. Para la consulta vectorial, `text_vector` debe estar configurado con un vectorizador compatible con Azure OpenAI. La aplicación envía el texto de la pregunta y Azure AI Search aplica ese vectorizador.

El índice debe proyectar `sourcefile` desde el nombre del blob original. Para PDF, `page_number_int` puede ser un entero recuperable cuando corresponda a la página física del fragmento. Para DOCX, la API devuelve `page_number: null`: las unidades de página que Document Intelligence calcula para Word (bloques de hasta 3000 caracteres) no equivalen a páginas físicas/impresas. No uses el sufijo del `chunk_id` como página. El esquema y las proyecciones no están versionados en este repositorio: actualízalos y reindexa antes de desplegar esta versión de la API.

## 3. Ejecutar las pruebas de integración

Desde PowerShell, sitúate en la carpeta `app`:

```powershell
Set-Location .\app
```

Ejecuta la prueba que necesites:

```powershell
python .\test_azure_openai.py
python .\test_search.py
python .\test_rag.py
```

- `test_azure_openai.py` comprueba una consulta directa a Azure OpenAI.
- `test_search.py` comprueba la búsqueda híbrida en Azure AI Search.
- `test_rag.py` ejecuta la búsqueda y después genera una respuesta usando los fragmentos recuperados.

Son pruebas de integración: necesitan credenciales y conectividad con Azure. Las pruebas de búsqueda y RAG dependen además de que el endpoint, el índice y el vectorizador estén disponibles.

## 4. Ejecutar la evaluación comparativa

La evaluación compara dos formas de contestar las mismas preguntas:

- **Directa**: envía el PDF completo y la pregunta a Azure OpenAI.
- **RAG**: recupera hasta cinco fragmentos con Azure AI Search y genera una respuesta con Azure OpenAI.

### Preparar el dataset

El dataset actual de `evaluation\golden_dataset.json` contiene diez casos completos y sus PDFs están en `evaluation\documents\`. Puedes añadir o modificar casos; el [README de evaluación](evaluation/README.md) resume el estado y los pendientes. Cada registro debe incluir:

```json
{
  "id": "1",
  "question": "Pregunta que se evaluará",
  "expected_answer": "Respuesta de referencia para revisión",
  "source_document": "documento.pdf"
}
```

`source_document` debe coincidir con el nombre de un PDF guardado en `evaluation\documents\`. El índice de Azure AI Search también debe contener documentos relevantes para que la prueba RAG pueda recuperarlos.

### Lanzar el evaluador

Desde la raíz del proyecto y con el entorno virtual activo:

```powershell
python .\evaluation\run_evaluation.py
```

El script crea `evaluation\results\` si no existe y guarda las preguntas completadas en `evaluation\results\evaluation_results.csv`. Cada fila incluye las respuestas directa y RAG, la respuesta esperada, tokens de entrada/salida/total reportados por Azure OpenAI, tiempos de búsqueda/generación y fuentes recuperadas. La estimación `embedding_query_tokens_estimated` usa `cl100k_base`; es orientativa y no equivale al coste facturado.

La última ejecución registrada completó **10/10 preguntas**. Como referencia, el CSV mostró medias de 20.193 tokens y 3,81 s para directo, frente a 5.995 tokens y 4,37 s para RAG. El informe de esa ejecución está en [`evaluation/results/INFORME_EVALUACION.html`](evaluation/results/INFORME_EVALUACION.html).

La evaluación hace llamadas reales a Azure OpenAI y Azure AI Search, por lo que puede tardar y consumir cuota. Los errores se informan por pregunta; solo se exportan las preguntas completadas. Si no se completa ninguna, no se genera el CSV. No se calcula automáticamente una nota de exactitud o calidad: compara las respuestas con `expected_answer` manualmente. Si vuelves a ejecutar el evaluador, el CSV se sustituye, pero el informe HTML es una instantánea y no se actualiza automáticamente.

## 5. Iniciar el servidor

Vuelve a la raíz del proyecto y arranca FastAPI:

```powershell
Set-Location ..
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Abre <http://127.0.0.1:8000/docs>. Expande la operación y pulsa **Try it out** para introducir los campos.

## 6. Consultar documentos con RAG

En Swagger UI, usa `POST /ask-rag`:

1. Pulsa **Try it out**.
2. Escribe la pregunta en el campo `question`.
3. Pulsa **Execute**.

La respuesta contiene `answer`, `rag_used` y `sources`. El modelo evalúa los cinco chunks recuperados, ignora los que no aportan evidencia y responde de forma directa, normalmente en una frase y como máximo en dos. Si no encuentra la respuesta en los fragmentos, muestra exactamente: **“Información no disponible en la base documental actual”**. Cita los chunks usados con identificadores como `[S1]`; la API solo devuelve como `sources` los documentos/páginas asociados a esas citas. La interfaz agrupa las páginas repetidas y muestra cada documento una sola vez (por ejemplo, `Manual.pdf · pág. 2, 4`). Para DOCX no se infiere paginación física; la referencia aparece sin número cuando no está disponible.

Las preguntas y respuestas se guardan en el historial del navegador actual (no en el servidor) y aparecen debajo de los documentos de Blob en el panel izquierdo. Selecciona una pregunta para abrir su respuesta anterior y usa **Vaciar** para restablecer el historial. Al enviar una consulta, el campo se limpia y la pregunta queda visible sobre su respuesta. Las confirmaciones de carga y borrado de documentos aparecen en ventanas modales que se cierran con **OK**.

Ejemplo desde PowerShell con `curl.exe`:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/ask-rag" `
  -F "question=¿Qué principios deben respetarse en la consulta?"
```

## 7. Demostraciones experimentales

Las rutas de esta sección se mantienen para futuras comparaciones y no forman parte del flujo principal.

### Consultar un PDF directamente

En Swagger UI, usa `POST /ask-direct` (etiquetado como **Experimental**):

1. Pulsa **Try it out**.
2. Escribe la pregunta en `question`.
3. Selecciona un archivo PDF en `file`.
4. Pulsa **Execute**.

El endpoint valida que el archivo tenga extensión `.pdf`, no esté vacío, empiece con la cabecera `%PDF-` y no supere 50 MB. Esta operación **no usa Azure AI Search ni RAG**; envía el PDF directamente a Azure OpenAI.

Ejemplo con `curl.exe`:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/ask-direct" `
  -F "question=Resume el propósito del documento" `
  -F "file=@C:\ruta\al\documento.pdf;type=application/pdf"
```

### Comparar representaciones de un documento

Usa `POST /experimental/ask-rag` con `question`, `source_document` y `scenario` (`original`, `txt` o `md`). Los ejecutores de evaluación comparativa se mantienen en `evaluation\run_evaluation.py` y `evaluation\runruneo_evaluation.py`.

La conversión automática a TXT/Markdown también está desactivada por defecto. Consulta [gengarage-converter-final/README.md](gengarage-converter-final/README.md) para habilitarla en un entorno de demostración aislado.

## 8. Endpoints

| Método | Ruta | Uso |
|---|---|---|
| `GET` | `/` | Información básica del servicio |
| `GET` | `/health` | Comprobación de disponibilidad |
| `POST` | `/ask-rag` | Flujo RAG estándar sobre originales PDF/DOCX |
| `POST` | `/ask-direct` | **Experimental**: pregunta en `question` y PDF en `file`; consulta directa |
| `POST` | `/experimental/ask-rag` | **Experimental**: compara escenarios/representaciones |

## 9. Errores frecuentes

- **`ModuleNotFoundError: No module named 'app'`**: inicia Uvicorn desde la raíz con `python -m uvicorn app.main:app ...`. Para las pruebas anteriores, sitúate en `app` antes de ejecutarlas.
- **`Failed to resolve ...search.windows.net`**: el hostname del endpoint de Search no resuelve. Comprueba el endpoint copiado de Azure Portal, que el servicio exista y, si tiene Private Endpoint, que estés conectado a la red/VPN con DNS privado.
- **`401` o `403` de Azure**: revisa la clave y los permisos del servicio correspondiente.
- **`404` en una ruta**: comprueba que abriste la documentación del servidor y puerto correctos.
- **`400` o `413` en `/ask-direct`**: revisa que el archivo sea un PDF válido y no supere 50 MB.
- **`422`**: falta un campo obligatorio o la petición no se envió como formulario. En Swagger, usa **Try it out** y completa `question` y, para `/ask-direct`, `file`.
- **Error de campo o vectorizador en `/ask-rag`**: verifica que el índice tenga los campos requeridos y su perfil/vectorizador configurado.
- **No aparecen fuentes o la consulta devuelve cero resultados**: comprueba que las proyecciones de Search incluyen `source_format`, `source_document` y `sourcefile`, y que el índice se reindexó con esos metadatos y `page_number_int`.
- **No se encuentra el PDF de evaluación**: confirma que el nombre de `source_document` coincide exactamente con un archivo dentro de `evaluation\documents\`.
- **Faltan módulos al ejecutar el evaluador**: instala las dependencias actualizadas con `python -m pip install -r requirements.txt` desde la raíz del proyecto.
