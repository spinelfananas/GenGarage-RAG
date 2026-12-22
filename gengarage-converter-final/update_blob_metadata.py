import argparse
from pathlib import Path, PurePosixPath
from typing import Callable

from dotenv import load_dotenv

from converter.metadata_service import (
    decode_source_document,
    metadata_for_blob,
    merge_blob_metadata,
)
from converter.storage_service import get_blob_service_client


DEFAULT_CONTAINER = "documentospdf"
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}


def update_container_metadata(
    container_client,
    dry_run: bool,
    report: Callable[[str], None] = print,
    verify_only: bool = False,
) -> dict[str, int]:
    summary = {
        "scanned": 0,
        "would_update": 0,
        "updated": 0,
        "unchanged": 0,
        "missing": 0,
        "skipped": 0,
        "errors": 0,
    }

    for blob in container_client.list_blobs(include=["metadata"]):
        summary["scanned"] += 1
        if PurePosixPath(blob.name).suffix.lower() not in SUPPORTED_EXTENSIONS:
            summary["skipped"] += 1
            continue

        try:
            existing_metadata = blob.metadata or {}
            required_metadata = metadata_for_blob(blob.name, existing_metadata)
            merged_metadata, changed = merge_blob_metadata(
                existing_metadata,
                required_metadata,
            )
            if not changed:
                summary["unchanged"] += 1
                continue

            if verify_only:
                summary["missing"] += 1
                report(f"MISSING {blob.name}: required metadata differs or is absent.")
                continue

            if dry_run:
                summary["would_update"] += 1
                report(
                    f"DRY-RUN {blob.name}: "
                    f"source_format={required_metadata['source_format']}, "
                    f"source_document="
                    f"{decode_source_document(required_metadata['source_document'])}"
                )
                continue

            container_client.get_blob_client(blob.name).set_blob_metadata(
                metadata=merged_metadata
            )
            summary["updated"] += 1
            report(f"UPDATED {blob.name}")
        except Exception as exc:
            summary["errors"] += 1
            status_code = getattr(exc, "status_code", None)
            status = f" ({status_code})" if status_code is not None else ""
            report(f"ERROR {blob.name}: {type(exc).__name__}{status}")

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Añade source_format y source_document a los blobs compatibles."
    )
    parser.add_argument(
        "--container",
        default=DEFAULT_CONTAINER,
        help=f"Contenedor de Blob Storage (por defecto: {DEFAULT_CONTAINER}).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Simula los cambios (comportamiento por defecto).",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Escribe los metadatos en Blob Storage.",
    )
    mode.add_argument(
        "--verify",
        action="store_true",
        help="Comprueba los metadatos sin escribir cambios.",
    )
    args = parser.parse_args()

    load_dotenv(Path(__file__).resolve().parent / ".env")
    container_client = get_blob_service_client().get_container_client(args.container)
    dry_run = not args.apply
    summary = update_container_metadata(
        container_client,
        dry_run=dry_run,
        verify_only=args.verify,
    )

    mode_label = (
        "VERIFICACIÓN"
        if args.verify
        else "SIMULACIÓN"
        if dry_run
        else "ACTUALIZACIÓN"
    )
    print(
        f"{mode_label} finalizada para '{args.container}': "
        f"revisados={summary['scanned']}, "
        f"actualizados={summary['updated']}, "
        f"pendientes={summary['would_update']}, "
        f"faltantes={summary['missing']}, "
        f"sin_cambios={summary['unchanged']}, "
        f"omitidos={summary['skipped']}, "
        f"errores={summary['errors']}."
    )
    if summary["errors"] or (args.verify and summary["missing"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
