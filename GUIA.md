# Guía del proyecto GenGarage RAG

Esta guía explica qué hace el proyecto, dónde se implementa cada parte, cómo se conectan sus componentes y cómo interpretar las respuestas y los resultados de evaluación. Está escrita para recorrer el código y entender el sistema de extremo a extremo.

## 1. Qué hace el proyecto

GenGarage RAG es una prueba de concepto de consulta documental compuesta por tres flujos:

1. **Preparación de documentos:** una Azure Function toma PDF y DOCX, los convierte a TXT y Markdown y guarda las representaciones junto al original en Azure Blob Storage.
2. **Consulta:** una API FastAPI ofrece una modalidad RAG, que busca fragmentos indexados con Azure AI Search y genera una respuesta con Azure OpenAI, y otra modalidad directa, que envía un PDF a Azure OpenAI sin búsqueda.
3. **Evaluación:** dos ejecutores comparan respuestas y registran tiempos, tokens, fuentes y estados. Los datos registrados ayudan a analizar resultados, pero no asignan una nota automática de calidad.

La aplicación presupone que los recursos de Azure y el índice ya existen. El repositorio contiene el código de conversión, consulta y evaluación; **no** contiene el despliegue completo ni la configuración del indexador de Azure AI Search.

## 2. Mapa del repositorio

| Ruta | Responsabilidad |
|---|---|
| `app/main.py` | Endpoints HTTP, validación de peticiones y traducción de errores a respuestas HTTP. |
| `app/rag_service.py` | Flujo RAG filtrado por documento y escenario; agrega búsqueda, generación y métricas. |
| `app/azure_search_client.py` | Consulta híbrida de Azure AI Search, filtros y formato de los fragmentos recuperados. |
| `app/azure_openai_client.py` | Cliente de Azure OpenAI; generación con contexto, consulta con PDF y tokens reportados por el modelo. |
| `app/document_catalog.py` | Lectura del catálogo de Blob y resolución de nombres originales, formatos y variantes disponibles. |
| `app/document_ids.py` | Codificación y decodificación de identificadores lógicos de documento para metadatos compatibles con Blob. |
| `gengarage-converter-final/function_app.py` | Trigger de Blob que decide si convertir un archivo y sube las salidas que falten. |
| `gengarage-converter-final/converter/` | Conversión PDF/DOCX, generación TXT/MD, metadatos y subida a Blob. |
| `evaluation/golden_dataset.json` | Preguntas, respuestas de referencia e identificación de documentos para la evaluación. |
| `evaluation/run_evaluation.py` | Comparación histórica entre PDF directo y RAG. |
| `evaluation/runruneo_evaluation.py` | Comparación RAG de original, TXT y Markdown para cada pregunta. |
| `evaluation/results/` | Resultados exportados y, para la evaluación histórica, informes existentes. |
| `tests/` | Pruebas unitarias de API, búsqueda, catálogo, RAG y evaluador. |
| `gengarage-converter-final/tests/` | Pruebas de conversión, metadatos, Blob y trigger. |

Para instrucciones de instalación y ejecución, consulta también el [README principal](README.md), la [guía de uso](GUIA_USO.md), el [README del conversor](gengarage-converter-final/README.md) y el [README de evaluación](evaluation/README.md).

## 3. Flujo de datos: del documento a la respuesta

```text
PDF o DOCX original
        |
        v
Azure Function (gengarage-converter-final)
        |-- original
        |-- TXT extraído
        `-- Markdown extraído
                |
                v
       Azure Blob Storage
                |
       indexador/proyección de Azure AI Search
                |
                v
       índice con fragmentos y metadatos
                |
pregunta -> FastAPI -> búsqueda híbrida -> fragmentos
                                      -> Azure OpenAI -> respuesta + fuentes
```

### Conversión y almacenamiento

La función `process_document` de `gengarage-converter-final/function_app.py` se activa al subir un archivo al contenedor. Solo procesa PDF y DOCX; ignora TXT/MD para evitar que las salidas vuelvan a activar el flujo.

- Para PDF, el conversor extrae texto por página. 
- Para DOCX, primero utiliza LibreOffice para generar un PDF temporal y después extrae TXT y Markdown de ese PDF. La conversión DOCX local requiere que `soffice` esté instalado y disponible en `PATH`.
- Los nombres derivados siguen el patrón `<nombre>__pdf.txt`, `<nombre>__pdf.md`, `<nombre>__docx.txt` y `<nombre>__docx.md`.
- Si ya existen las dos salidas, el trigger no vuelve a convertir el original. Si solo existe una, genera y carga únicamente la que falte.
- Los blobs guardan `source_format` y `source_document`. Este último es el identificador lógico común para el original y sus variantes; así se pueden comparar sin confundir el nombre físico del blob con el documento de origen.

La conversión y el guardado se implementan principalmente en `converter/conversion_service.py`, `converter/metadata_service.py`, `converter/output_service.py` y `converter/storage_service.py`.

### Indexación

Azure AI Search debe dividir el contenido en fragmentos, generar o asociar vectores y copiar los metadatos necesarios a cada fragmento. El código consulta los campos `chunk_id`, `parent_id`, `title`, `chunk`, `text_vector`, `source_format`, `source_document` y `sourcefile`.

La API construye filtros por formato y, cuando se especifica, por identificador lógico de documento. Por eso, la proyección del indexador debe conservar `source_format` y `source_document` en cada fragmento. `sourcefile` permite identificar el nombre físico del blob. La definición desplegada del indexador no está versionada en este repositorio: los cambios y su reindexación deben verificarse en Azure.

### Consulta RAG

Para la ruta RAG filtrada por documento, `app/rag_service.py`:

1. Consulta el catálogo de Blob y resuelve el original solicitado.
2. Comprueba que la representación solicitada existe.
3. Determina el formato real: formato original (`pdf`, `doc` o `docx`), `txt` o `md`.
4. Busca hasta cinco fragmentos mediante consulta híbrida textual y vectorial, filtrando por formato y documento.
5. Si hay fragmentos, los envía a Azure OpenAI como contexto y devuelve respuesta, fragmentos, referencias, tiempos y uso de tokens.

Azure OpenAI recibe instrucciones para basarse en el contexto, no inventar información e indicar si la documentación no contiene una respuesta. Esto orienta la generación, pero no garantiza por sí solo que todas las afirmaciones sean correctas; hay que revisar fuentes y respuesta.

## 4. API: qué hace cada endpoint

Inicia la API desde la raíz del repositorio:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

La interfaz interactiva de FastAPI queda disponible en <http://127.0.0.1:8000/docs>.

| Endpoint | Para qué sirve |
|---|---|
| `GET /` | Devuelve información básica de la aplicación. |
| `GET /health` | Comprueba que la API responde; no certifica por sí solo que Azure esté accesible. |
| `POST /ask-rag` | Recupera fragmentos y genera una respuesta. Puede filtrar por documento y escenario, o usar el modo compatible que filtra por formato. |
| `POST /ask-direct` | Recibe un PDF y una pregunta y los envía directamente a Azure OpenAI; no utiliza Azure AI Search. |

Ejemplo de consulta RAG específica:

```json
{
  "question": "¿Qué requisitos describe el documento?",
  "source_document": "documento.pdf",
  "scenario": "txt"
}
```

`scenario` admite `original`, `txt` o `md`. Para `original`, la búsqueda usa el formato del original registrado en Blob; un DOCX, por ejemplo, se consulta como DOCX, no como PDF temporal. `source_document` y `scenario` deben enviarse juntos. Si se omiten ambos, el modo compatible usa `source_format` (PDF por defecto) y no limita la búsqueda a un documento específico.

`/ask-direct` valida que el archivo tenga extensión PDF, contenido no vacío, cabecera `%PDF-` y tamaño máximo de 50 MB. La ruta envía el documento a Azure OpenAI directamente; los resultados no son una comparación RAG equivalente a una búsqueda sobre el índice.

## 5. Evaluaciones disponibles

### A. Evaluación histórica: PDF directo frente a RAG

Se ejecuta desde la raíz:

```powershell
python .\evaluation\run_evaluation.py
```

Por cada caso de `evaluation/golden_dataset.json`:

- **Directo:** se envía el PDF local indicado por `source_document` y la pregunta a Azure OpenAI.
- **RAG:** Azure AI Search recupera hasta cinco fragmentos del formato configurado y Azure OpenAI responde usando esos fragmentos.

El script guarda `evaluation/results/evaluation_results.csv`. Entre sus columnas están las dos respuestas, `expected_answer`, tokens reportados, tiempos y fuentes recuperadas. Si una pregunta falla, se informa y se continúa con las demás; el CSV puede contener solo los casos completados. El informe HTML existente es una instantánea y no se actualiza automáticamente con una nueva ejecución.

La respuesta esperada es una referencia para revisión, no una calificación calculada por el script. Las métricas históricas consignadas en la documentación para una ejecución anterior fueron: 20.193 tokens medios y 3,81 s para directo, frente a 5.995 tokens medios y 4,37 s para RAG. Eso equivale aproximadamente a 70,3 % menos tokens de modelo y 0,56 s más de tiempo medio para RAG en aquella muestra; no debe interpretarse como garantía para futuras ejecuciones.

### B. Evaluación de representaciones: original, TXT y Markdown

Se ejecuta desde la raíz:

```powershell
python -m evaluation.runruneo_evaluation
```

Este evaluador lee el mismo Golden Dataset, consulta el catálogo del contenedor configurado y ejecuta tres escenarios por pregunta: `original`, `txt` y `md`. Para cada escenario compara una representación concreta del mismo documento lógico y filtra la búsqueda por `source_format` y `source_document`.

Es una evaluación de **tres variantes RAG**, no una comparación con el flujo de PDF completo enviado directamente al modelo. El evaluador no modifica blobs, el índice ni el indexador. Verifica antes de ejecutarse que los cuatro archivos de salida no existan; para repetirlo hay que archivar o renombrar los resultados anteriores.

#### Archivos que produce

| Archivo | Qué contiene | Cuándo consultarlo |
|---|---|---|
| `evaluation/results/evaluation_results.json` | Registro completo por pregunta y escenario: estado, respuesta, fragmentos, referencias, métricas y errores. | Para investigar un caso concreto y conservar todos los detalles. |
| `evaluation/results/evaluation_comparison.csv` | Los registros en formato tabular, una fila por pregunta y escenario; fragmentos y referencias están serializados como JSON. | Para filtrar y comparar preguntas o escenarios en una hoja de cálculo. |
| `evaluation/results/evaluation_summary.json` | Conteos, inventario de originales y agregados por escenario. | Para entender el panorama global sin revisar todas las respuestas. |
| `evaluation/results/evaluation_summary.csv` | Los agregados del resumen en formato tabular. | Para comparar los indicadores de los tres escenarios. |

#### Cómo interpretar estados y métricas

- `SUCCESS`: se recuperaron fragmentos y se generó una respuesta.
- `NOT_AVAILABLE`: no existe el original o la variante solicitada en el catálogo de Blob; no equivale a una búsqueda sin resultados.
- `NO_RESULTS`: la variante existe, se completó la búsqueda, pero no se encontraron fragmentos para esa pregunta.
- `ERROR`: falló la búsqueda o la generación; revisa el campo `error`.

Los contadores se complementan: `executions` es el número de intentos registrados; `successful_executions` solo cuenta `SUCCESS`; `not_available`, `no_results` y `errors` explican resultados que no son satisfactorios. Un total de ejecuciones esperado es tres por cada pregunta del dataset.

Para interpretar consumo y rendimiento:

- `input_tokens`, `output_tokens` y `total_tokens` proceden del uso informado por Azure OpenAI para las respuestas generadas. No están disponibles si no hubo generación.
- `search_time_seconds` mide búsqueda; `generation_time_seconds`, generación; `total_time_seconds`, el tiempo total de ese flujo.
- `query_embedding_tokens_estimated` e `index_embedding_tokens_estimated` son estimaciones con `cl100k_base`, no uso histórico ni consumo facturado de embeddings. El evaluador no puede recuperar el uso histórico de embeddings por documento desde Search.
- `quality_score` queda vacío (`null`) y `quality_method` indica revisión manual pendiente. No se debe concluir que una variante es “mejor” únicamente porque usa menos tokens o tarda menos.
- No se calcula coste monetario: no hay precios por deployment y región configurados en este evaluador.

Para juzgar calidad, compara cada respuesta con `expected_answer`, verifica que las referencias correspondan al documento esperado y confirma manualmente que las afirmaciones estén respaldadas por los fragmentos.

## 6. Qué dicen los resultados guardados actualmente

El resumen guardado en `evaluation/results/evaluation_summary.json` indica que la ejecución más reciente registrada se creó el **14 de diciembre de 2026**:

| Escenario | Ejecuciones satisfactorias | Tokens medios del modelo | Búsqueda media | Generación media | Tiempo total medio |
|---|---:|---:|---:|---:|---:|
| `original` | 10/10 | 5.073,4 | 0,7501 s | 3,7890 s | 4,5392 s |
| `txt` | 10/10 | 5.435,9 | 0,6302 s | 3,7415 s | 4,3718 s |
| `md` | 10/10 | 5.388,3 | 0,6677 s | 3,5728 s | 4,2405 s |

En total se registran **30 de 30 ejecuciones satisfactorias**, sin `NO_RESULTS`, `NOT_AVAILABLE` ni `ERROR` en los conteos de esos tres escenarios. El inventario del resumen contiene tres originales: dos PDF y un DOCX. El dataset actual asigna tres preguntas al primer PDF, tres al segundo y cuatro al DOCX.

Los valores son agregados de una ejecución concreta, no una comparación estadística ni una nota de calidad. La diferencia de longitud entre representaciones, la variabilidad de Azure y el contenido de los fragmentos pueden afectar tiempos y tokens. Aunque en este snapshot los tres escenarios terminaron correctamente, ante cambios del índice o del dataset conviene volver a revisar estados, respuestas y fuentes.

**Nota sobre documentación anterior:** hay texto previo en `evaluation/README.md` que menciona preguntas apuntando a un PDF Localret ausente y metadatos de Search vacíos. Esa descripción no coincide con el resumen JSON más reciente ni con el Golden Dataset actualmente guardado. Para el estado de la última corrida, toma como referencia los archivos de `evaluation/results/`; para una corrida futura, vuelve a comprobar el catálogo y el índice.

## 7. Configuración y ejecución local

La API requiere configuración local de Azure OpenAI y Azure AI Search. El nuevo evaluador de representaciones también necesita acceso de lectura al contenedor Blob para enumerar los originales y variantes. Usa `app/.env.example` como referencia, guarda tus valores en archivos locales no versionados y nunca incluyas claves en informes o cambios de código.

La carga de configuración de la aplicación se implementa en `app/config.py`: intenta leer primero `app/.env` y después `gengarage-converter-final/.env`, sin sustituir valores ya cargados. El host local de Azure Functions tiene configuración propia (`local.settings.json`); los scripts de conversión pueden cargar `.env`. Consulta los archivos de ejemplo del componente correspondiente antes de ejecutarlos.

Configuración del entorno Python principal e inicio del servidor:

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Las pruebas unitarias del backend no requieren llamadas reales a Azure:

```powershell
python -m unittest discover -s tests -v
```

Las pruebas de integración `app/test_azure_openai.py`, `app/test_search.py` y `app/test_rag.py` sí requieren credenciales, conectividad y recursos configurados. Para el conversor, consulta `gengarage-converter-final/README.md`; allí se describen las pruebas unitarias, las pruebas con Blob y el requisito de LibreOffice para DOCX. El conversor recomienda Python 3.11 o 3.12 para Azure Functions; no asumas que el entorno 3.15 de la API es el adecuado para desplegar esa función.

Las evaluaciones hacen llamadas reales a Azure OpenAI y Azure AI Search, pueden consumir cuota y generar costes. La evaluación nueva además consulta Blob. Ejecuta las pruebas de integración o los evaluadores solo cuando quieras comprobar esos recursos.

## 8. Cómo orientarse cuando algo falla

1. **La API no arranca:** confirma que el entorno virtual está activo, instala las dependencias desde la raíz y ejecuta Uvicorn desde la raíz para que el paquete `app` sea localizable.
2. **`/health` responde pero RAG falla:** `/health` solo comprueba la API. Revisa credenciales, endpoints, acceso de red, nombre del índice, campos y vectorizador de Azure AI Search.
3. **RAG devuelve `NO_RESULTS`:** confirma que el formato y documento estén indexados y que el índice haya recibido `source_format` y `source_document` para los fragmentos.
4. **La evaluación devuelve `NOT_AVAILABLE`:** compara `source_document` del dataset con los metadatos del original y sus variantes en el contenedor. Revisa que el nombre físico y el identificador lógico no se estén confundiendo.
5. **La evaluación registra `ERROR`:** consulta `error` en el JSON o CSV y separa el fallo de búsqueda del de generación usando `search_completed` y los tiempos.
6. **No se inicia la nueva evaluación porque existen salidas:** es el comportamiento previsto para evitar sobrescribir resultados. Archiva o renombra los cuatro archivos indicados por el mensaje de error y ejecuta de nuevo.
7. **DOCX no convierte localmente:** instala LibreOffice y comprueba que `soffice` esté disponible. La disponibilidad del código local no implica que LibreOffice esté instalado en el entorno Azure de despliegue.

## 9. Límites y lectura prudente de resultados

- La recuperación depende de que Azure AI Search esté correctamente indexado y de que los filtros de metadatos coincidan con los datos.
- El modelo puede redactar afirmaciones que necesiten verificación; inspecciona los fragmentos y las referencias, no solo el texto de respuesta.
- Una ejecución completa y rápida no demuestra por sí sola precisión, cobertura ni ausencia de alucinaciones.
- Las estimaciones de tokens de embeddings no son métricas de facturación. Los tokens generativos son los que informa Azure OpenAI para esa respuesta.
- No se debe exponer la API en una red pública sin añadir autenticación y controles de acceso. La configuración descrita la liga a `127.0.0.1`.
- Los documentos y preguntas se envían a los recursos de Azure configurados.

## 10. Lectura recomendada

1. Empieza por el [README principal](README.md) para una vista rápida y requisitos.
2. Sigue esta guía para entender los componentes y el flujo de datos.
3. Usa la [guía de uso](GUIA_USO.md) para pasos operativos y ejemplos de llamadas.
4. Consulta el [README de evaluación](evaluation/README.md) y, para los valores más recientes, revisa `evaluation/results/evaluation_summary.json` y `evaluation/results/evaluation_results.json`.
5. Si trabajas con preparación de documentos, continúa con el [README del conversor](gengarage-converter-final/README.md).
