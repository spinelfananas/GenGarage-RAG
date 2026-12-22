import csv
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import tiktoken

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.azure_search_client import search_document_chunks
from app.config import load_project_environment
from app.document_catalog import DocumentCatalog, load_document_catalog
from app.errors import safe_exception_message
from app.rag_service import run_rag_query


EVALUATION_DIR = Path(__file__).resolve().parent
DATASET_PATH = EVALUATION_DIR / "golden_dataset.json"
RESULTS_DIR = EVALUATION_DIR / "results"
SCENARIOS = ("original", "txt", "md")
_ENCODING = tiktoken.get_encoding("cl100k_base")
_OUTPUT_NAMES = (
    "evaluation_results.json",
    "evaluation_comparison.csv",
    "evaluation_summary.csv",
    "evaluation_summary.json",
)


def load_dataset(path: Path = DATASET_PATH) -> list[dict]:
    with path.open("r", encoding="utf-8") as dataset_file:
        dataset = json.load(dataset_file)
    if not isinstance(dataset, list):
        raise ValueError("Golden dataset debe ser un array JSON.")
    required = {"id", "question", "expected_answer", "source_document"}
    for index, item in enumerate(dataset):
        if not isinstance(item, dict) or not required.issubset(item):
            raise ValueError(
                f"El elemento {index} del Golden dataset no contiene "
                "id, question, expected_answer y source_document."
            )
    return dataset


def _error_result(item: dict, scenario: str, message: str) -> dict:
    return {
        "status": "ERROR",
        "question": item["question"],
        "document_consulted": item["source_document"],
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
        "error": message,
    }


def _index_embedding_token_estimate(chunks: list[dict]) -> int | None:
    if not chunks:
        return None
    return sum(
        len(_ENCODING.encode(chunk.get("chunk") or ""))
        for chunk in chunks
    )


def evaluate_dataset(
    dataset: list[dict],
    catalog: DocumentCatalog | None,
    rag_runner: Callable = run_rag_query,
    chunk_searcher: Callable = search_document_chunks,
) -> list[dict]:
    records = []
    index_token_cache: dict[tuple[str, str], int | None] = {}
    index_token_errors: dict[tuple[str, str], str] = {}

    for item in dataset:
        for scenario in SCENARIOS:
            if catalog is None:
                result = _error_result(
                    item,
                    scenario,
                    "No se pudo consultar el catálogo de documentos Blob.",
                )
            else:
                try:
                    result = rag_runner(
                        question=item["question"],
                        source_document=item["source_document"],
                        scenario=scenario,
                        catalog=catalog,
                    )
                except Exception as error:
                    result = _error_result(
                        item,
                        scenario,
                        safe_exception_message(error),
                    )

            source_id = result.get("logical_document_id")
            source_format = result.get("source_format")
            if (
                catalog is not None
                and (
                    result.get("status") in {"SUCCESS", "NO_RESULTS"}
                    or (
                        result.get("status") == "ERROR"
                        and result.get("chunk_count", 0) > 0
                    )
                )
                and source_id
                and source_format
            ):
                cache_key = (source_format, source_id)
                if cache_key not in index_token_cache:
                    try:
                        chunks = chunk_searcher(source_format, source_id)
                        index_token_cache[cache_key] = (
                            _index_embedding_token_estimate(chunks)
                        )
                    except Exception as error:
                        index_token_cache[cache_key] = None
                        index_token_errors[cache_key] = safe_exception_message(error)
                result["index_embedding_tokens_estimated"] = (
                    index_token_cache[cache_key]
                )
                result["index_embedding_estimation"] = (
                    "cl100k_base over indexed chunk text; estimate, not billed usage"
                )
                if cache_key in index_token_errors:
                    result["index_embedding_estimation_error"] = (
                        index_token_errors[cache_key]
                    )
            else:
                result["index_embedding_tokens_estimated"] = None
                result["index_embedding_estimation"] = (
                    "Unavailable: no indexed chunks for this exact representation"
                )

            records.append(
                {
                    "id": item["id"],
                    "question": item["question"],
                    "expected_answer": item["expected_answer"],
                    "source_document": item["source_document"],
                    **result,
                    "prompt_tokens": result.get("input_tokens"),
                    "completion_tokens": result.get("output_tokens"),
                    "quality_score": None,
                    "quality_method": "pending_manual_review",
                    "index_embedding_tokens_actual": None,
                    "query_embedding_tokens_actual": None,
                }
            )
    return records


def _mean(values: list[float | int]) -> float | None:
    return round(statistics.fmean(values), 4) if values else None


def build_summary(
    records: list[dict],
    question_count: int,
    catalog: DocumentCatalog | None = None,
) -> dict:
    scenario_summaries = []
    for scenario in SCENARIOS:
        selected = [record for record in records if record["scenario"] == scenario]
        successes = [r for r in selected if r["status"] == "SUCCESS"]
        searches = [
            r for r in selected
            if r.get(
                "search_completed",
                r["status"] in {"SUCCESS", "NO_RESULTS"},
            )
        ]
        available_ids = {
            r["logical_document_id"]
            for r in selected
            if r.get("logical_document_id")
            and r["status"] != "NOT_AVAILABLE"
        }
        query_embedding_tokens = [
            r["query_embedding_tokens_estimated"]
            for r in searches
            if r.get("query_embedding_tokens_estimated") is not None
        ]
        unique_index_estimates = {}
        for record in selected:
            estimate = record.get("index_embedding_tokens_estimated")
            key = (
                record.get("logical_document_id"),
                record.get("source_format"),
            )
            if estimate is not None and all(key):
                unique_index_estimates[key] = estimate

        scenario_summaries.append(
            {
                "scenario": scenario,
                "questions": question_count,
                "executions": len(selected),
                "successful_executions": len(successes),
                "available_documents": len(available_ids),
                "no_results": sum(r["status"] == "NO_RESULTS" for r in selected),
                "not_available": sum(
                    r["status"] == "NOT_AVAILABLE" for r in selected
                ),
                "errors": sum(r["status"] == "ERROR" for r in selected),
                "quality_mean": _mean(
                    [
                        r["quality_score"]
                        for r in successes
                        if r.get("quality_score") is not None
                    ]
                ),
                "average_input_tokens": _mean(
                    [r["input_tokens"] for r in successes if r["input_tokens"] is not None]
                ),
                "average_output_tokens": _mean(
                    [r["output_tokens"] for r in successes if r["output_tokens"] is not None]
                ),
                "average_total_tokens": _mean(
                    [r["total_tokens"] for r in successes if r["total_tokens"] is not None]
                ),
                "average_query_embedding_tokens_estimated": _mean(
                    query_embedding_tokens
                ),
                "average_index_embedding_tokens_estimated": _mean(
                    list(unique_index_estimates.values())
                ),
                "average_search_time_seconds": _mean(
                    [
                        r["search_time_seconds"]
                        for r in searches
                        if r["search_time_seconds"] is not None
                    ]
                ),
                "average_generation_time_seconds": _mean(
                    [
                        r["generation_time_seconds"]
                        for r in successes
                        if r["generation_time_seconds"] is not None
                    ]
                ),
                "average_total_time_seconds": _mean(
                    [
                        r["total_time_seconds"]
                        for r in successes
                        if r["total_time_seconds"] is not None
                    ]
                ),
            }
        )

    inventory = []
    if catalog is not None:
        inventory = [
            {
                "blob_name": document.blob_name,
                "source_format": document.source_format,
                "source_document": document.source_document,
            }
            for document in catalog.documents
            if document.source_format in {"pdf", "doc", "docx"}
        ]
    referenced_documents = {
        record["logical_document_id"]
        for record in records
        if record.get("logical_document_id")
    }
    return {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "question_count": question_count,
        "expected_execution_count": question_count * len(SCENARIOS),
        "actual_execution_count": len(records),
        "blob_original_documents": inventory,
        "blob_original_documents_without_questions": [
            document
            for document in inventory
            if document["source_document"] not in referenced_documents
        ],
        "dataset_sources_not_available_in_blob": sorted(
            {
                record.get("source_document")
                for record in records
                if record["status"] == "NOT_AVAILABLE"
                and record.get("source_document")
            }
        ),
        "quality_note": (
            "quality_score is intentionally null; answers require manual review."
        ),
        "embedding_note": (
            "Azure AI Search does not return historical per-document embedding "
            "usage here. Index and query token counts are estimates using "
            "cl100k_base, not billed usage."
        ),
        "scenarios": scenario_summaries,
    }


def _csv_record(record: dict) -> dict:
    csv_record = dict(record)
    for key in ("chunks", "references"):
        csv_record[key] = json.dumps(record.get(key, []), ensure_ascii=False)
    return csv_record


def write_results(
    records: list[dict],
    summary: dict,
    results_dir: Path = RESULTS_DIR,
) -> None:
    results_dir.mkdir(parents=True, exist_ok=True)
    targets = [results_dir / name for name in _OUTPUT_NAMES]
    existing = [path.name for path in targets if path.exists()]
    if existing:
        raise FileExistsError(
            "No se sobrescriben resultados anteriores. Archiva o renombra "
            f"estos archivos antes de ejecutar otra comparación: {', '.join(existing)}"
        )

    (results_dir / "evaluation_results.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    comparison_fields = [
        "id",
        "question",
        "source_document",
        "logical_document_id",
        "document_consulted",
        "scenario",
        "scenario_used",
        "source_format",
        "real_format_used",
        "expected_answer",
        "answer",
        "chunks",
        "quality_score",
        "quality_method",
        "chunk_count",
        "references",
        "input_tokens",
        "output_tokens",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "query_embedding_tokens_estimated",
        "query_embedding_tokens_actual",
        "index_embedding_tokens_estimated",
        "index_embedding_tokens_actual",
        "index_embedding_estimation",
        "index_embedding_estimation_error",
        "context_characters",
        "search_completed",
        "search_time_seconds",
        "generation_time_seconds",
        "total_time_seconds",
        "status",
        "error",
    ]
    with (results_dir / "evaluation_comparison.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=comparison_fields)
        writer.writeheader()
        writer.writerows(_csv_record(record) for record in records)

    summary_fields = list(summary["scenarios"][0].keys()) if summary["scenarios"] else []
    with (results_dir / "evaluation_summary.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=summary_fields)
        writer.writeheader()
        writer.writerows(summary["scenarios"])

    (results_dir / "evaluation_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def ensure_result_paths_available(results_dir: Path = RESULTS_DIR) -> None:
    existing = [
        name for name in _OUTPUT_NAMES if (results_dir / name).exists()
    ]
    if existing:
        raise FileExistsError(
            "No se sobrescriben resultados anteriores. Archiva o renombra "
            f"estos archivos antes de ejecutar otra comparación: {', '.join(existing)}"
        )


def main() -> None:
    load_project_environment()
    dataset = load_dataset()
    ensure_result_paths_available()
    try:
        catalog = load_document_catalog()
        catalog_error = None
    except Exception as error:
        catalog = None
        catalog_error = safe_exception_message(error)

    if catalog_error:
        records = []
        for item in dataset:
            for scenario in SCENARIOS:
                records.append(_error_result(item, scenario, catalog_error))
                records[-1].update(
                    {
                        "id": item["id"],
                        "expected_answer": item["expected_answer"],
                        "source_document": item["source_document"],
                        "quality_score": None,
                        "quality_method": "pending_manual_review",
                        "index_embedding_tokens_actual": None,
                        "query_embedding_tokens_actual": None,
                        "index_embedding_tokens_estimated": None,
                    }
                )
    else:
        records = evaluate_dataset(dataset, catalog)

    summary = build_summary(records, len(dataset), catalog)
    write_results(records, summary)
    print(
        f"Evaluación registrada: {len(records)} ejecuciones "
        f"({len(dataset)} preguntas x {len(SCENARIOS)} escenarios)."
    )
    print(f"Resultados: {RESULTS_DIR}")


if __name__ == "__main__":
    main()
