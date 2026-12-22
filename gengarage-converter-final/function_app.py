import logging
import os
from pathlib import PurePosixPath

import azure.functions as func
from converter.conversion_service import convert_document, output_names_for, should_process
from converter.metadata_service import decode_source_document
from converter.output_service import upload_converted_files
from converter.storage_service import blob_exists, ensure_blob_metadata

app = func.FunctionApp()

@app.blob_trigger(
    arg_name="myblob",
    path="%SOURCE_CONTAINER%/{name}",
    connection="SOURCE_STORAGE"
)
def process_document(myblob: func.InputStream):
    if os.getenv("ENABLE_EXPERIMENTAL_CONVERSIONS", "false").strip().lower() not in {
        "1",
        "true",
        "yes",
    }:
        logging.info("Conversiones experimentales deshabilitadas; blob omitido.")
        return

    source_container = os.getenv("SOURCE_CONTAINER", "documentospdf")
    configured_output_container = os.getenv("OUTPUT_CONTAINER")
    if configured_output_container and configured_output_container != source_container:
        raise ValueError("OUTPUT_CONTAINER debe coincidir con SOURCE_CONTAINER.")
    container = source_container
    blob_name = myblob.name
    container_prefix = f"{source_container}/"
    if blob_name.startswith(container_prefix):
        blob_name = blob_name[len(container_prefix):]
    name = PurePosixPath(blob_name).name
    if not should_process(name):
        logging.info("Ignorado (formato no procesable): %s", name)
        return

    source_metadata = ensure_blob_metadata(
        source_container,
        blob_name,
    )
    expected_names = output_names_for(name)
    missing_names = [
        output_name for output_name in expected_names
        if not blob_exists(container, output_name)
    ]
    if not missing_names:
        logging.info("Ya existen las salidas para %s; no se convierte.", name)
        return

    logging.info("Procesando %s (%s bytes)", name, myblob.length)
    content = myblob.read()
    outputs = convert_document(name, content)
    missing_outputs = {key: value for key, value in outputs.items() if key in missing_names}
    urls = upload_converted_files(
        container,
        missing_outputs,
        source_document=decode_source_document(source_metadata["source_document"]),
    )
    logging.info("Conversión completada. Salidas: %s", urls)
