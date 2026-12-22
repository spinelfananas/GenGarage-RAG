import logging
import os
from pathlib import PurePosixPath
from typing import Mapping
from urllib.parse import unquote

import azure.functions as func
from azure.core.exceptions import HttpResponseError
from azure.identity import DefaultAzureCredential
from azure.search.documents.indexes import SearchIndexerClient


app = func.FunctionApp()
_SUPPORTED_EXTENSIONS = {".pdf", ".docx"}
_BLOB_CREATED_EVENT = "Microsoft.Storage.BlobCreated"


def _required_setting(name: str, settings: Mapping[str, str]) -> str:
    value = settings.get(name, "").strip()
    if not value:
        raise ValueError(f"Falta la configuración obligatoria {name}.")
    return value


def _blob_name_from_subject(subject: str, container: str) -> str | None:
    decoded_subject = unquote(subject)
    container_prefix = (
        f"/blobServices/default/containers/{container}/blobs/"
    )
    if not decoded_subject.startswith(container_prefix):
        return None

    blob_name = decoded_subject[len(container_prefix):]
    if not blob_name:
        return None
    if PurePosixPath(blob_name).suffix.lower() not in _SUPPORTED_EXTENSIONS:
        return None
    return blob_name


def process_blob_created(
    event: func.EventGridEvent,
    settings: Mapping[str, str] | None = None,
    credential_factory=None,
    client_factory=None,
) -> None:
    settings = os.environ if settings is None else settings
    if event.event_type != _BLOB_CREATED_EVENT:
        logging.info(
            "Evento ignorado: type=%s id=%s",
            event.event_type,
            event.id,
        )
        return

    container = _required_setting("SOURCE_CONTAINER", settings)
    blob_name = _blob_name_from_subject(event.subject, container)
    if blob_name is None:
        logging.info(
            "Blob ignorado (contenedor o extensión no admitidos): "
            "subject=%s event_id=%s",
            event.subject,
            event.id,
        )
        return

    endpoint = _required_setting("AZURE_SEARCH_ENDPOINT", settings)
    indexer_name = _required_setting("AZURE_SEARCH_INDEXER_NAME", settings)
    credential_factory = credential_factory or DefaultAzureCredential
    client_factory = client_factory or SearchIndexerClient

    client = client_factory(
        endpoint=endpoint,
        credential=credential_factory(),
    )
    try:
        logging.info(
            "Solicitando indexer=%s para blob=%s event_id=%s",
            indexer_name,
            blob_name,
            event.id,
        )
        client.run_indexer(indexer_name)
    except HttpResponseError as error:
        if error.status_code == 409:
            logging.warning(
                "El indexer %s ya está ejecutándose; se propaga el error "
                "para que Event Grid reintente event_id=%s.",
                indexer_name,
                event.id,
            )
        else:
            logging.exception(
                "Azure AI Search rechazó la ejecución del indexer %s "
                "para event_id=%s.",
                indexer_name,
                event.id,
            )
        raise
    except Exception:
        logging.exception(
            "No se pudo solicitar la ejecución del indexer %s "
            "para event_id=%s.",
            indexer_name,
            event.id,
        )
        raise
    finally:
        client.close()

    logging.info(
        "Solicitud aceptada por Azure AI Search: indexer=%s blob=%s "
        "event_id=%s",
        indexer_name,
        blob_name,
        event.id,
    )


@app.event_grid_trigger(arg_name="event")
def func_gengarage_indexer_trigger(event: func.EventGridEvent) -> None:
    process_blob_created(event)
