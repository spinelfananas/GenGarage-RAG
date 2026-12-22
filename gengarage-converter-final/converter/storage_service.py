import os
from collections.abc import Mapping

from azure.core.exceptions import ResourceExistsError
from azure.storage.blob import BlobServiceClient, ContentSettings
from azure.identity import DefaultAzureCredential

from .metadata_service import merge_blob_metadata, metadata_for_blob


def get_blob_service_client() -> BlobServiceClient:
    connection = os.getenv("SOURCE_STORAGE_CONNECTION_STRING")
    if connection:
        return BlobServiceClient.from_connection_string(connection)
    account_url = os.getenv("SOURCE_STORAGE_BLOB_URL")
    if not account_url:
        raise ValueError(
            "Configura SOURCE_STORAGE_CONNECTION_STRING (local) o "
            "SOURCE_STORAGE_BLOB_URL (Azure con Managed Identity)."
        )
    return BlobServiceClient(account_url=account_url, credential=DefaultAzureCredential())

def ensure_container(container_name: str):
    container = get_blob_service_client().get_container_client(container_name)
    try:
        container.create_container()
    except ResourceExistsError:
        pass
    return container

def upload_bytes(
    container_name: str,
    blob_name: str,
    data: bytes,
    content_type: str,
    metadata: Mapping[str, str] | None = None,
):
    container = ensure_container(container_name)
    blob = container.get_blob_client(blob_name)
    blob.upload_blob(
        data,
        overwrite=True,
        content_settings=ContentSettings(content_type=content_type),
        metadata=dict(metadata) if metadata is not None else None,
    )
    return blob.url


def ensure_blob_metadata(
    container_name: str,
    blob_name: str,
    required_metadata: Mapping[str, str] | None = None,
) -> dict[str, str]:
    blob = get_blob_service_client().get_blob_client(container_name, blob_name)
    existing_metadata = blob.get_blob_properties().metadata or {}
    if required_metadata is None:
        required_metadata = metadata_for_blob(blob_name, existing_metadata)
    merged_metadata, changed = merge_blob_metadata(existing_metadata, required_metadata)
    if changed:
        blob.set_blob_metadata(metadata=merged_metadata)
    return merged_metadata


def get_blob_metadata(container_name: str, blob_name: str) -> dict[str, str]:
    blob = get_blob_service_client().get_blob_client(container_name, blob_name)
    return blob.get_blob_properties().metadata or {}


def download_bytes(container_name: str, blob_name: str) -> bytes:
    service = get_blob_service_client()
    return service.get_blob_client(container_name, blob_name).download_blob().readall()

def blob_exists(container_name: str, blob_name: str) -> bool:
    service = get_blob_service_client()
    return service.get_blob_client(container_name, blob_name).exists()

def list_blobs(container_name: str):
    service = get_blob_service_client()
    return [b.name for b in service.get_container_client(container_name).list_blobs()]
