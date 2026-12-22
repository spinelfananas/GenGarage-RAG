from .storage_service import upload_bytes
from .metadata_service import metadata_for_blob


def upload_converted_files(
    container_name: str,
    outputs: dict[str, bytes],
    source_document: str | None = None,
) -> list[str]:
    uploaded = []
    for name, data in outputs.items():
        content_type = "text/markdown; charset=utf-8" if name.endswith(".md") else "text/plain; charset=utf-8"
        metadata = metadata_for_blob(name, source_document=source_document)
        uploaded.append(upload_bytes(container_name, name, data, content_type, metadata=metadata))
    return uploaded
