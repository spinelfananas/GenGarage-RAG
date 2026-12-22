# func-gengarage-indexer-trigger

Azure Function independiente que recibe eventos `Microsoft.Storage.BlobCreated`
de Event Grid y solicita la ejecución del indexer existente de Azure AI Search.
No descarga ni transforma archivos y no crea ni modifica recursos de Search.

## Comportamiento

- Solo procesa eventos de creación de blobs PDF/DOCX dentro del contenedor
  `SOURCE_CONTAINER`.
- Llama una vez a `SearchIndexerClient.run_indexer` con
  `AZURE_SEARCH_INDEXER_NAME`.
- Usa `DefaultAzureCredential`: Managed Identity en Azure y la identidad de
  desarrollador disponible al ejecutar localmente.
- Si Search devuelve HTTP 409 porque el indexer ya está ejecutándose, la
  excepción se propaga para que Event Grid reintente la entrega. También se
  propagan otros errores transitorios.
- Event Grid entrega eventos al menos una vez. Un evento duplicado puede
  solicitar una ejecución incremental adicional; la detección de cambios del
  indexer evita duplicar documentos. La ejecución adicional puede ser
  innecesaria, pero no cambia la arquitectura de indexación.

La Function solo confirma que Azure AI Search aceptó iniciar el indexer; no
espera a que termine. El estado y los errores de indexación se consultan en el
historial del indexer.

## Configuración en Azure

1. Despliega este directorio como una Function App Python v2 independiente,
   con Azure Functions runtime v4.
2. Habilita la identidad administrada asignada por el sistema de la Function
   App.
3. Habilita la autenticación basada en Microsoft Entra ID/RBAC en Azure AI
   Search si todavía no está habilitada y asigna a esa identidad el rol
   **Search Service Contributor** en el recurso que contiene el indexer. Ese
   rol permite ejecutar y administrar indexers. No se requiere ni se debe
   configurar una API key de Search en la aplicación.
4. Configura estas Application Settings:
   - `SOURCE_CONTAINER`: `documentospdf`.
   - `AZURE_SEARCH_ENDPOINT`: endpoint del servicio Search existente.
   - `AZURE_SEARCH_INDEXER_NAME`: nombre del indexer existente
     (`rag-1795178863710-indexer` según la configuración compartida).
   - `AzureWebJobsStorage`: almacenamiento requerido por el host de Functions.
     Para producción, puede configurarse con identidad administrada y los
     roles de datos requeridos por Azure Functions; no se incluye aquí una
     cuenta ni credencial inventada.
5. En la cuenta de Blob Storage, crea una suscripción de Event Grid:
   - Tipo de evento: `Microsoft.Storage.BlobCreated`.
   - Filtro de subject que comienza por
     `/blobServices/default/containers/documentospdf/blobs/`.
   - Endpoint: la Function `func_gengarage_indexer_trigger` de esta nueva
     Function App.
   - Configura una política de reintentos y un destino de dead-letter en Blob
     Storage. Event Grid entrega al menos una vez y, por defecto, reintenta
     hasta 30 veces o 1440 minutos. Si se agotan los límites, el dead-letter
     conserva el evento para inspección/reentrega. Sin dead-letter, algunos
     fallos terminales pueden descartar eventos.

La Function filtra además la extensión `.pdf`/`.docx`, por lo que eventos de
TXT/MD u otros tipos se aceptan y descartan sin ejecutar el indexer.

La Function no mantiene un registro de IDs de eventos: una entrega duplicada
puede solicitar una ejecución incremental adicional. El indexer existente
mantiene la indexación mediante sus claves/proyecciones; el efecto es
idempotente sobre los documentos, aunque puede haber una ejecución redundante.
Si el indexer ya está ocupado, el 409 se propaga y Event Grid reintenta; los
eventos que agoten reintentos deben recuperarse desde el dead-letter.

## Ejecución local

Requisitos: Azure Functions Core Tools v4, Python 3.11/3.12 y Azurite.

Desde este directorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .\local.settings.example.json .\local.settings.json
az login
func start
```

La configuración local usa Azurite para el almacenamiento del host. La
identidad local debe tener permiso **Search Service Contributor** en el Search
existente. Para probar el handler sin Azure, ejecuta las pruebas unitarias.

## Pruebas

```powershell
python -m unittest discover -s tests -v
```

## Prueba integrada

Después de desplegar y crear la suscripción Event Grid, carga un PDF o DOCX
nuevo en `documentospdf`. Comprueba:

1. El historial de entregas de la suscripción Event Grid (incluidos reintentos
   o dead-letter, si los hubiera).
2. Los logs de la Function, que deben mostrar que se solicitó el indexer.
3. El estado/historial del indexer existente en Azure AI Search.
4. La aparición de fragmentos del documento original en el índice y, por
   último, una respuesta desde `POST /ask-rag`.

No se ejecuta el indexer directamente desde el navegador/API ni se añade un
segundo flujo de extracción. El indexer actual sigue siendo responsable de
Data Source, Skillset, extracción, fragmentación, embeddings e indexación.
