# GenGarage Converter

## Flujo
- PDF: extrae cada página y genera TXT y Markdown con cabeceras de página.
- DOCX: LibreOffice lo convierte primero a PDF; desde ese PDF se generan TXT y MD.
- Los outputs se guardan en el contenedor indicado. El trigger procesa únicamente PDF/DOCX originales; TXT/MD no vuelven a activar la conversión.
- Antes de convertir, el trigger comprueba si existen ambos outputs (`.txt` y `.md`) y solo convierte/sube los que falten.
- Los originales y outputs llevan los metadatos Blob `source_format` y `source_document`. Para los outputs `__pdf`/`__docx`, el identificador lógico es el nombre del original sin extensión ni sufijo de conversión. Los identificadores con caracteres no ASCII se guardan en una representación UTF-8 percent-encoded con prefijo `utf8:` (Azure Blob exige metadatos ASCII); la API los decodifica al devolverlos.
- `sourcefile` es el nombre físico del blob y se obtiene del metadato estándar `metadata_storage_name` al indexar.

## Preparación local
1. Python 3.11 o 3.12 recomendado para Azure Functions (no Python 3.15).
2. Instala LibreOffice y asegúrate de que `soffice` esté en PATH para convertir DOCX.
3. `python -m venv .venv`
4. Windows: `.venv\\Scripts\\activate`
5. `pip install -r requirements.txt`
6. Copia `.env.example` a `.env` y configura `SOURCE_STORAGE_CONNECTION_STRING` y `SOURCE_CONTAINER`.
7. Añade PDF/DOCX a `test_documents/`.
8. Ejecuta las pruebas unitarias con `python -m unittest discover -s tests -v`.
9. Ejecuta `python -m tests.test_conversion` para generar los outputs locales (DOCX requiere LibreOffice).
10. Ejecuta `python -m tests.test_blob_upload` como integración real con Blob Storage.

## Metadatos de Blob Storage

Desde esta carpeta, primero simula la actualización del contenedor `documentospdf`:

```powershell
python .\update_blob_metadata.py --dry-run
```

Para escribir los metadatos sin cambiar el contenido:

```powershell
python .\update_blob_metadata.py --apply
```

Para comprobar después qué blobs no tienen los metadatos requeridos:

```powershell
python .\update_blob_metadata.py --verify
```

La conexión se obtiene de `.env` mediante `SOURCE_STORAGE_CONNECTION_STRING` o `SOURCE_STORAGE_BLOB_URL`. El script conserva los demás metadatos y solo llama a `set_blob_metadata` cuando hay cambios.

## Procesamiento automático
- La conversión está desactivada por defecto mediante `ENABLE_EXPERIMENTAL_CONVERSIONS=false`. Para una demostración local, cambia ese ajuste a `true`, inicia el host con `func start` y configura `SOURCE_STORAGE` en `local.settings.json` con la conexión del Blob Trigger. Configura también `SOURCE_STORAGE_CONNECTION_STRING` para que el código pueda consultar y escribir blobs.
- En producción, mantén la conversión desactivada. Para que el host de Azure Functions tampoco escuche el trigger, configura `AzureWebJobs.process_document.Disabled=true` en los ajustes de la Function App.
- Sube PDF o DOCX al contenedor `SOURCE_CONTAINER` (por defecto `documentospdf`) solo en el entorno de demostración habilitado. La función añade sus metadatos, convierte el documento y sube solo las salidas que falten al mismo contenedor. Si `OUTPUT_CONTAINER` está configurado con otro nombre, la función falla explícitamente para evitar separar los formatos.
- El archivo `.env` sirve para los scripts de prueba; el host local de Azure Functions toma la configuración de `local.settings.json`.

## Azure AI Search: contrato de metadatos

No hay un JSON del skillset/indexer versionado en este repositorio. La consulta de solo lectura al skillset existente no se pudo completar (HTTP 403), así que no se ha cambiado ni validado el recurso desplegado. Para un `indexProjections.selectors[].mappings` con `sourceContext` `/document/pages/*`, los mapeos que deben repetirse en cada chunk son:

```json
[
  {"name": "source_format", "source": "/document/source_format"},
  {"name": "source_document", "source": "/document/source_document"},
  {"name": "sourcefile", "source": "/document/metadata_storage_name"}
]
```

`source_format` y `source_document` son metadatos personalizados de Blob con esos nombres exactos; `sourcefile` debe leer el campo estándar del nombre físico del blob. Azure AI Search requiere que los tres campos estén incluidos explícitamente en los mapeos de la proyección para que se copien a cada chunk. Confirma los nodos en una sesión de depuración de Search antes de actualizar el skillset.

El flujo RAG normal consulta solo los originales con `source_format` `pdf` o `docx`. Añade además el campo recuperable `page_number` (entero, nullable) al índice y a la proyección de cada chunk. La extracción debe proporcionar ese valor desde una página verificable del original; no derives el número del `chunk_id`. Si el indexador no conoce una página —por ejemplo, en DOCX sin paginación estable— déjalo nulo. Verifica los paths de origen del skillset antes de configurar la asignación y reindexa después de actualizar el índice/proyecciones.

Las búsquedas por `txt` y `md` siguen disponibles en las rutas y evaluadores experimentales; no forman parte del flujo principal.

## Configuración Azure
- `SOURCE_CONTAINER`: contenedor de entrada.
- `OUTPUT_CONTAINER`: opcional, debe estar vacío o coincidir con `SOURCE_CONTAINER`; los cuatro formatos comparten contenedor.
- `SOURCE_STORAGE_BLOB_URL`: URL de la cuenta, por ejemplo https://cuenta.blob.core.windows.net
- `SOURCE_STORAGE__blobServiceUri` y `SOURCE_STORAGE__queueServiceUri`: configuración de conexión por identidad para el Blob Trigger.
- `SOURCE_STORAGE_CONNECTION_STRING`: solo para desarrollo local o pruebas con connection string.

IMPORTANTE: LibreOffice no viene incluido en Flex Consumption. Este código DOCX→PDF no se desplegará en Azure Flex Consumption estándar sin proporcionar un entorno que incluya LibreOffice o sustituir esa etapa por un servicio externo de conversión. El código local no implica que la conversión DOCX funcione ya en Azure.
