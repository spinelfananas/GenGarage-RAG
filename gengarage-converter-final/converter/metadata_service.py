from pathlib import PurePosixPath
from typing import Mapping
from urllib.parse import unquote_to_bytes


_FORMAT_BY_EXTENSION = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
    ".md": "md",
}
_DERIVED_SUFFIXES = ("__pdf", "__docx")


def encode_source_document(value: str) -> str:
    encoded_value = "".join(
        character
        if ord(character) < 128 and character != "%"
        else "".join(f"%{byte:02X}" for byte in character.encode("utf-8"))
        for character in value
    )
    if encoded_value == value and not value.startswith("utf8:"):
        return value
    return f"utf8:{encoded_value}"


def decode_source_document(value: str) -> str:
    if not value.startswith("utf8:"):
        return value
    return unquote_to_bytes(value[5:]).decode("utf-8")


def _normalize_document_id(value: str) -> str:
    document_id = value.strip()
    if PurePosixPath(document_id).suffix.lower() in _FORMAT_BY_EXTENSION:
        document_id = PurePosixPath(document_id).stem
    return document_id


def metadata_for_blob(
    blob_name: str,
    existing_metadata: Mapping[str, str] | None = None,
    source_document: str | None = None,
) -> dict[str, str]:
    path = PurePosixPath(blob_name)
    extension = path.suffix.lower()
    source_format = _FORMAT_BY_EXTENSION.get(extension)
    if source_format is None:
        raise ValueError(f"Formato de blob no soportado: {extension}")

    stored_source_document = next(
        (
            value
            for key, value in (existing_metadata or {}).items()
            if key.lower() == "source_document" and value.strip()
        ),
        None,
    )
    if stored_source_document is not None:
        stored_source_document = decode_source_document(stored_source_document)
    document_id = source_document or stored_source_document
    if document_id is not None:
        document_id = _normalize_document_id(document_id)
    else:
        document_id = path.stem
        if source_format in {"txt", "md"}:
            for suffix in _DERIVED_SUFFIXES:
                if document_id.lower().endswith(suffix):
                    document_id = document_id[: -len(suffix)]
                    break

    if not document_id:
        raise ValueError(f"No se pudo determinar source_document para {blob_name}")

    return {
        "source_format": source_format,
        "source_document": encode_source_document(document_id),
    }


def merge_blob_metadata(
    existing_metadata: Mapping[str, str] | None,
    required_metadata: Mapping[str, str],
) -> tuple[dict[str, str], bool]:
    merged = dict(existing_metadata or {})
    existing_keys = {key.lower(): key for key in merged}
    changed = False

    for key, value in required_metadata.items():
        existing_key = existing_keys.get(key.lower())
        if existing_key is None:
            merged[key] = value
            existing_keys[key.lower()] = key
            changed = True
        elif merged[existing_key] != value:
            merged[existing_key] = value
            changed = True

    return merged, changed
