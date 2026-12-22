import os
from pathlib import Path
from dotenv import load_dotenv
from converter.conversion_service import SUPPORTED_INPUTS, convert_document
from converter.output_service import upload_converted_files
from converter.metadata_service import decode_source_document, metadata_for_blob
from converter.storage_service import (
    ensure_blob_metadata,
    ensure_container,
    get_blob_metadata,
    list_blobs,
)

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

def main():
    container = os.getenv("SOURCE_CONTAINER", "documentospdf")
    samples = sorted(
        path for path in (ROOT / "test_documents").iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_INPUTS
    )
    if not samples:
        raise SystemExit("No hay archivos de prueba. Copia un PDF o DOCX a test_documents/.")
    ensure_container(container)
    existing = set(list_blobs(container))
    expected = set()
    expected_source_documents = {}
    uploaded_count = 0
    skipped_count = 0
    for source in samples:
        outputs = convert_document(source.name, source.read_bytes())
        expected.update(outputs)
        expected_source_documents.update(
            {name: source.stem for name in outputs}
        )
        pending = {name: data for name, data in outputs.items() if name not in existing}
        skipped_count += len(outputs) - len(pending)
        if not pending:
            print(f"Ya existían todos los resultados de '{source.name}'; no se subieron.")
            continue
        urls = upload_converted_files(
            container,
            pending,
            source_document=source.stem,
        )
        uploaded_count += len(pending)
        existing.update(pending)
        print(f"Subidas para '{source.name}':")
        for url in urls:
            print(url)
    stored = set(list_blobs(container))
    missing = expected - stored
    if missing:
        raise AssertionError(f"No se encuentran en Blob Storage: {sorted(missing)}")
    for name in expected:
        ensure_blob_metadata(
            container,
            name,
            metadata_for_blob(
                name,
                source_document=expected_source_documents[name],
            ),
        )
        metadata = get_blob_metadata(container, name)
        expected_format = Path(name).suffix.lstrip(".").lower()
        if metadata.get("source_format") != expected_format:
            raise AssertionError(f"source_format incorrecto en Blob Storage para {name}.")
        actual_source_document = decode_source_document(
            metadata.get("source_document", "")
        )
        if actual_source_document != expected_source_documents[name]:
            raise AssertionError(f"source_document incorrecto en Blob Storage para {name}.")
    print(
        f"SUCCESS: {len(samples)} documentos procesados; {uploaded_count} archivos subidos, "
        f"{skipped_count} ya existentes, verificados en '{container}'."
    )

if __name__ == "__main__":
    main()
