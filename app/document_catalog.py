import os
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Iterable

from azure.storage.blob import BlobServiceClient

from app.config import load_project_environment
from app.document_ids import decode_source_document


_FORMAT_BY_EXTENSION = {
    ".pdf": "pdf",
    ".doc": "doc",
    ".docx": "docx",
    ".txt": "txt",
    ".md": "md",
}
_ORIGINAL_FORMATS = {"pdf", "doc", "docx"}


class AmbiguousDocumentError(ValueError):
    pass


@dataclass(frozen=True)
class BlobDocument:
    blob_name: str
    source_format: str
    source_document: str


class DocumentCatalog:
    def __init__(self, documents: Iterable[BlobDocument]):
        self.documents = tuple(documents)

    @classmethod
    def from_blob_items(cls, blobs: Iterable[object]) -> "DocumentCatalog":
        documents = []
        for blob in blobs:
            name = blob.name
            metadata = {
                str(key).lower(): value
                for key, value in (getattr(blob, "metadata", None) or {}).items()
            }
            extension_format = _FORMAT_BY_EXTENSION.get(
                PurePosixPath(name).suffix.lower()
            )
            if extension_format is None:
                continue

            source_format = metadata.get("source_format")
            source_document = metadata.get("source_document")
            if not source_format or not source_document:
                raise ValueError(
                    f"Faltan source_format/source_document en el blob {name}."
                )
            if source_format.lower() != extension_format:
                raise ValueError(
                    f"source_format no coincide con la extensión de {name}."
                )

            documents.append(
                BlobDocument(
                    blob_name=name,
                    source_format=source_format.lower(),
                    source_document=decode_source_document(source_document),
                )
            )
        return cls(documents)

    def resolve_original(self, reference: str) -> BlobDocument | None:
        requested = reference.strip()
        if not requested:
            return None

        originals = [
            item for item in self.documents
            if item.source_format in _ORIGINAL_FORMATS
        ]
        exact_blob_matches = [
            item for item in originals if item.blob_name == requested
        ]
        if len(exact_blob_matches) == 1:
            return exact_blob_matches[0]
        if len(exact_blob_matches) > 1:
            raise AmbiguousDocumentError(
                f"El nombre de blob {requested!r} no identifica un único original."
            )

        logical_matches = [
            item for item in originals if item.source_document == requested
        ]
        if len(logical_matches) == 1:
            return logical_matches[0]
        if len(logical_matches) > 1:
            raise AmbiguousDocumentError(
                f"El identificador lógico {requested!r} tiene varios originales; "
                "indica el nombre físico con extensión."
            )

        suffix = PurePosixPath(requested).suffix.lower()
        extension_format = _FORMAT_BY_EXTENSION.get(suffix)
        if extension_format not in _ORIGINAL_FORMATS:
            return None

        logical_id = requested[:-len(suffix)]
        matches = [
            item for item in originals
            if item.source_format == extension_format
            and item.source_document == logical_id
        ]
        return matches[0] if len(matches) == 1 else None

    def has_variant(self, source_document: str, source_format: str) -> bool:
        return any(
            item.source_document == source_document
            and item.source_format == source_format
            for item in self.documents
        )

    def normalize_source_document(self, reference: str) -> str | None:
        original = self.resolve_original(reference)
        return original.source_document if original else None

def load_document_catalog(
    container_name: str | None = None,
) -> DocumentCatalog:
    load_project_environment()
    connection_string = os.getenv("SOURCE_STORAGE_CONNECTION_STRING")
    account_url = os.getenv("SOURCE_STORAGE_BLOB_URL")
    container_name = container_name or os.getenv(
        "SOURCE_CONTAINER", "documentospdf"
    )

    if connection_string:
        service = BlobServiceClient.from_connection_string(connection_string)
    elif account_url:
        from azure.identity import DefaultAzureCredential

        service = BlobServiceClient(
            account_url=account_url,
            credential=DefaultAzureCredential(),
        )
    else:
        raise ValueError(
            "Configura SOURCE_STORAGE_CONNECTION_STRING o "
            "SOURCE_STORAGE_BLOB_URL para consultar el catálogo de documentos."
        )

    blobs = service.get_container_client(container_name).list_blobs(
        include=["metadata"]
    )
    return DocumentCatalog.from_blob_items(blobs)
