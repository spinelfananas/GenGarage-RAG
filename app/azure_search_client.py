#
# Autor: Carlos Galán
# Fecha: 25/11/26
#


import os

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizableTextQuery

if __package__:
    from .config import load_project_environment
    from .document_ids import decode_source_document, encode_source_document
else:
    from config import load_project_environment
    from document_ids import decode_source_document, encode_source_document

load_project_environment()

# Configuración de Azure AI Search
SEARCH_ENDPOINT = os.getenv("AZURE_SEARCH_ENDPOINT")
SEARCH_API_KEY = os.getenv("AZURE_SEARCH_API_KEY")
SEARCH_INDEX = os.getenv("AZURE_SEARCH_INDEX")
SUPPORTED_SOURCE_FORMATS = {"pdf", "doc", "docx", "txt", "md"}


def get_search_client():
    """
    Crea la conexión con Azure AI Search.
    """

    if not SEARCH_ENDPOINT:
        raise ValueError("Falta AZURE_SEARCH_ENDPOINT en .env")

    if not SEARCH_API_KEY:
        raise ValueError("Falta AZURE_SEARCH_API_KEY en .env")

    if not SEARCH_INDEX:
        raise ValueError("Falta AZURE_SEARCH_INDEX en .env")

    return SearchClient(
        endpoint=SEARCH_ENDPOINT,
        index_name=SEARCH_INDEX,
        credential=AzureKeyCredential(SEARCH_API_KEY)
    )


def _odata_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _validated_page_number(value: object) -> int | None:
    if type(value) is int and value > 0:
        return value
    return None


def build_source_filter(
    source_format: str,
    source_document: str | None = None,
    originals_only: bool = False,
) -> str:
    if originals_only:
        filters = ["(source_format eq 'pdf' or source_format eq 'docx')"]
    else:
        if source_format not in SUPPORTED_SOURCE_FORMATS:
            raise ValueError("Formato de origen no soportado.")
        filters = [f"source_format eq {_odata_string(source_format)}"]
    if source_document is not None:
        if not source_document.strip():
            raise ValueError("source_document no puede estar vacío.")
        stored_document_id = encode_source_document(source_document)
        filters.append(
            f"source_document eq {_odata_string(stored_document_id)}"
        )
    return " and ".join(filters)


def search_hybrid(
    question: str,
    top: int = 5,
    source_format: str = "pdf",
    source_document: str | None = None,
    originals_only: bool = False,
):
    """
    Realiza una búsqueda híbrida:
    - Búsqueda textual.
    - Búsqueda vectorial mediante el vectorizer de Azure.
    - Filtro por formato para comparar formatos sin mezclar resultados.
    """

    source_filter = build_source_filter(
        source_format,
        source_document,
        originals_only=originals_only,
    )
    client = get_search_client()

    vector_query = VectorizableTextQuery(
        text=question,
        k_nearest_neighbors=top,
        fields="text_vector"
    )

    results = client.search(
        search_text=question,
        vector_queries=[vector_query],
        filter=source_filter,
        select=[
            "chunk_id",
            "parent_id",
            "title",
            "chunk",
            "source_format",
            "source_document",
            "sourcefile",
            "page_number_int",
        ],
        top=top
    )

    documents = []

    for result in results:
        source_format_value = result.get("source_format")
        documents.append({
            "chunk_id": result.get("chunk_id"),
            "parent_id": result.get("parent_id"),
            "title": result.get("title"),
            "chunk": result.get("chunk"),
            "source_format": source_format_value,
            "source_document": decode_source_document(result["source_document"])
            if result.get("source_document")
            else None,
            "sourcefile": result.get("sourcefile"),
            "page_number": (
                _validated_page_number(result.get("page_number_int"))
                if source_format_value == "pdf"
                else None
            ),
            "score": result.get("@search.score")
        })

    return documents


def search_document_chunks(
    source_format: str,
    source_document: str,
) -> list[dict]:
    """Return all indexed chunks for one exact document representation."""
    client = get_search_client()
    results = client.search(
        search_text="*",
        filter=build_source_filter(source_format, source_document),
        select=["chunk"],
    )
    return [{"chunk": result.get("chunk") or ""} for result in results]