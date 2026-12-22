import mimetypes
import os
import zipfile
from io import BytesIO
from pathlib import PurePosixPath

from azure.core.exceptions import ResourceExistsError
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContentSettings

from app.config import load_project_environment
from app.document_ids import encode_source_document


MAX_DOCUMENT_SIZE = 50 * 1024 * 1024
SUPPORTED_UPLOAD_FORMATS = {".pdf": "pdf", ".docx": "docx"}


def _container_name() -> str:
    load_project_environment()
    return os.getenv("SOURCE_CONTAINER", "documentospdf")


def get_source_container_client():
    load_project_environment()
    connection_string = os.getenv("SOURCE_STORAGE_CONNECTION_STRING")
    account_url = os.getenv("SOURCE_STORAGE_BLOB_URL")
    if connection_string:
        service = BlobServiceClient.from_connection_string(connection_string)
    elif account_url:
        service = BlobServiceClient(
            account_url=account_url,
            credential=DefaultAzureCredential(),
        )
    else:
        raise ValueError(
            "Configura SOURCE_STORAGE_CONNECTION_STRING o "
            "SOURCE_STORAGE_BLOB_URL para acceder al almacenamiento."
        )
    return service.get_container_client(_container_name())


def list_source_documents() -> list[dict]:
    container = get_source_container_client()
    documents = []
    for blob in container.list_blobs():
        extension = PurePosixPath(blob.name).suffix.lower()
        if extension not in SUPPORTED_UPLOAD_FORMATS:
            continue
        documents.append({
            "name": blob.name,
            "format": SUPPORTED_UPLOAD_FORMATS[extension],
            "size": blob.size,
            "last_modified": blob.last_modified,
        })
    return sorted(documents, key=lambda document: document["name"].lower())


def validate_document(filename: str, data: bytes) -> tuple[str, str]:
    normalized_name = filename.replace("\\", "/")
    if not filename or PurePosixPath(normalized_name).name != normalized_name:
        raise ValueError("El nombre del archivo no es válido.")

    extension = PurePosixPath(normalized_name).suffix.lower()
    source_format = SUPPORTED_UPLOAD_FORMATS.get(extension)
    if source_format is None:
        raise ValueError("Formato no compatible. Carga un archivo PDF o DOCX.")
    if not data:
        raise ValueError("El documento está vacío.")
    if len(data) > MAX_DOCUMENT_SIZE:
        raise ValueError("El documento supera el límite de 50 MB.")

    if source_format == "pdf" and not data.startswith(b"%PDF-"):
        raise ValueError("El archivo no parece ser un PDF válido.")
    if source_format == "docx":
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                valid_docx = {
                    "[Content_Types].xml",
                    "word/document.xml",
                }.issubset(archive.namelist())
        except zipfile.BadZipFile as error:
            raise ValueError("El archivo no parece ser un DOCX válido.") from error
        if not valid_docx:
            raise ValueError("El archivo no parece ser un DOCX válido.")

    return normalized_name, source_format


def upload_source_document(filename: str, data: bytes) -> dict:
    name, source_format = validate_document(filename, data)
    container = get_source_container_client()
    blob = container.get_blob_client(name)
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    try:
        blob.upload_blob(
            data,
            overwrite=False,
            content_settings=ContentSettings(content_type=content_type),
            metadata={
                "source_format": source_format,
                "source_document": encode_source_document(
                    PurePosixPath(name).stem
                ),
            },
        )
    except ResourceExistsError:
        raise
    return {
        "name": name,
        "format": source_format,
        "size": len(data),
    }


def delete_source_document(blob_name: str) -> dict:
    if not blob_name.strip():
        raise ValueError("Indica el nombre del documento.")
    extension = PurePosixPath(blob_name).suffix.lower()
    source_format = SUPPORTED_UPLOAD_FORMATS.get(extension)
    if source_format is None:
        raise ValueError("Solo se pueden eliminar documentos PDF o DOCX.")

    blob = get_source_container_client().get_blob_client(blob_name)
    blob.delete_blob()
    return {"name": blob_name, "format": source_format}
