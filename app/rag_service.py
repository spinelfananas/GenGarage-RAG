import re
import time
from typing import Literal

import tiktoken

from app.azure_openai_client import NO_DOCUMENTAL_ANSWER, ask_model_with_context
from app.azure_search_client import search_hybrid
from app.document_catalog import DocumentCatalog, load_document_catalog
from app.errors import safe_exception_message


Scenario = Literal["original", "txt", "md"]
_SCENARIO_FORMATS = {"txt": "txt", "md": "md"}
_TOKEN_ENCODING = tiktoken.get_encoding("cl100k_base")
_SOURCE_CITATION_PATTERN = re.compile(r"\[S(\d+)\]")


def estimate_text_tokens(text: str) -> int:
    return len(_TOKEN_ENCODING.encode(text))


def _references(documents: list[dict]) -> list[dict]:
    return [
        {
            "title": document.get("title"),
            "sourcefile": document.get("sourcefile"),
            "source_document": document.get("source_document"),
            "source_format": document.get("source_format"),
            "parent_id": document.get("parent_id"),
            "chunk_id": document.get("chunk_id"),
            "page_number": document.get("page_number"),
            "score": document.get("score"),
        }
        for document in documents
    ]


def select_cited_documents(documents: list[dict], answer: str) -> list[dict]:
    cited_ids = {
        int(match.group(1))
        for match in _SOURCE_CITATION_PATTERN.finditer(answer)
    }
    return [
        document
        for index, document in enumerate(documents, start=1)
        if index in cited_ids
    ]


def run_rag_query(
    question: str,
    source_document: str,
    scenario: Scenario,
    catalog: DocumentCatalog | None = None,
    top: int = 5,
) -> dict:
    catalog = catalog or load_document_catalog()
    original = catalog.resolve_original(source_document)
    if original is None:
        return {
            "status": "NOT_AVAILABLE",
            "question": question,
            "document_consulted": source_document,
            "logical_document_id": None,
            "scenario": scenario,
            "scenario_used": scenario,
            "source_format": None,
            "real_format_used": None,
            "answer": None,
            "chunks": [],
            "references": [],
            "chunk_count": 0,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "query_embedding_tokens_estimated": None,
            "query_embedding_tokens_actual": None,
            "context_characters": None,
            "search_completed": False,
            "search_time_seconds": None,
            "generation_time_seconds": None,
            "total_time_seconds": None,
        }

    source_format = (
        original.source_format
        if scenario == "original"
        else _SCENARIO_FORMATS[scenario]
    )
    if not catalog.has_variant(original.source_document, source_format):
        return {
            "status": "NOT_AVAILABLE",
            "question": question,
            "document_consulted": original.blob_name,
            "logical_document_id": original.source_document,
            "scenario": scenario,
            "scenario_used": scenario,
            "source_format": source_format,
            "real_format_used": source_format,
            "answer": None,
            "chunks": [],
            "references": [],
            "chunk_count": 0,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "query_embedding_tokens_estimated": None,
            "query_embedding_tokens_actual": None,
            "context_characters": None,
            "search_completed": False,
            "search_time_seconds": None,
            "generation_time_seconds": None,
            "total_time_seconds": None,
        }

    query_embedding_tokens = estimate_text_tokens(question)
    total_start = time.perf_counter()
    search_start = time.perf_counter()
    try:
        documents = search_hybrid(
            question=question,
            top=top,
            source_format=source_format,
            source_document=original.source_document,
        )
    except Exception as error:
        search_time = time.perf_counter() - search_start
        return {
            "status": "ERROR",
            "question": question,
            "document_consulted": original.blob_name,
            "logical_document_id": original.source_document,
            "scenario": scenario,
            "scenario_used": scenario,
            "source_format": source_format,
            "real_format_used": source_format,
            "answer": None,
            "chunks": [],
            "references": [],
            "chunk_count": 0,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "query_embedding_tokens_estimated": query_embedding_tokens,
            "query_embedding_tokens_actual": None,
            "context_characters": None,
            "search_completed": False,
            "search_time_seconds": search_time,
            "generation_time_seconds": None,
            "total_time_seconds": time.perf_counter() - total_start,
            "error": safe_exception_message(error),
        }
    search_time = time.perf_counter() - search_start

    base_result = {
        "question": question,
        "document_consulted": original.blob_name,
        "logical_document_id": original.source_document,
        "scenario": scenario,
        "scenario_used": scenario,
        "source_format": source_format,
        "real_format_used": source_format,
        "chunks": documents,
        "references": _references(documents),
        "chunk_count": len(documents),
        "query_embedding_tokens_estimated": query_embedding_tokens,
        "query_embedding_tokens_actual": None,
        "search_completed": True,
        "search_time_seconds": search_time,
    }

    if not documents:
        return {
            **base_result,
            "status": "NO_RESULTS",
            "answer": NO_DOCUMENTAL_ANSWER,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "context_characters": 0,
            "generation_time_seconds": 0.0,
            "total_time_seconds": time.perf_counter() - total_start,
        }

    generation_start = time.perf_counter()
    try:
        generated = ask_model_with_context(
            question=question,
            documents=documents,
            return_usage=True,
        )
    except Exception as error:
        generation_time = time.perf_counter() - generation_start
        return {
            **base_result,
            "status": "ERROR",
            "answer": None,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "context_characters": None,
            "generation_time_seconds": generation_time,
            "total_time_seconds": time.perf_counter() - total_start,
            "error": safe_exception_message(error),
        }
    generation_time = time.perf_counter() - generation_start
    usage = generated["usage"]
    cited_documents = select_cited_documents(documents, generated["answer"])

    return {
        **base_result,
        "references": _references(cited_documents),
        "status": "SUCCESS",
        "answer": generated["answer"],
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
        "total_tokens": usage["total_tokens"],
        "context_characters": generated["context_characters"],
        "generation_time_seconds": generation_time,
        "total_time_seconds": time.perf_counter() - total_start,
    }
