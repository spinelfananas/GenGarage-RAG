import csv
import tempfile
import unittest
from pathlib import Path

from app.document_catalog import DocumentCatalog
from app.document_ids import encode_source_document
from evaluation.runruneo_evaluation import (
    SCENARIOS,
    build_summary,
    evaluate_dataset,
    load_dataset,
    write_results,
)


def blob(name, source_format, logical_id):
    from types import SimpleNamespace

    return SimpleNamespace(
        name=name,
        metadata={
            "source_format": source_format,
            "source_document": encode_source_document(logical_id),
        },
    )


def dataset_item(question_id, source_document="Manual.pdf"):
    return {
        "id": str(question_id),
        "question": f"Pregunta {question_id}",
        "expected_answer": f"Esperado {question_id}",
        "source_document": source_document,
    }


def successful_result(question, source_document, scenario, catalog):
    original = catalog.resolve_original(source_document)
    if original is None:
        return {
            "status": "NOT_AVAILABLE",
            "question": question,
            "document_consulted": source_document,
            "logical_document_id": None,
            "scenario": scenario,
            "source_format": None,
            "answer": None,
            "chunks": [],
            "references": [],
            "chunk_count": 0,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "query_embedding_tokens_estimated": None,
            "context_characters": None,
            "search_time_seconds": None,
            "generation_time_seconds": None,
            "total_time_seconds": None,
        }
    source_format = (
        original.source_format if scenario == "original" else scenario
    )
    return {
        "status": "SUCCESS",
        "question": question,
        "document_consulted": original.blob_name,
        "logical_document_id": original.source_document,
        "scenario": scenario,
        "source_format": source_format,
        "answer": "Respuesta",
        "chunks": [{"chunk": "evidence"}],
        "references": [],
        "chunk_count": 1,
        "input_tokens": 11,
        "output_tokens": 5,
        "total_tokens": 16,
        "query_embedding_tokens_estimated": 3,
        "context_characters": 8,
        "search_time_seconds": 0.1,
        "generation_time_seconds": 0.2,
        "total_time_seconds": 0.3,
    }


class RunruneoEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.catalog = DocumentCatalog.from_blob_items(
            [
                blob("Manual.pdf", "pdf", "Manual"),
                blob("Manual.txt", "txt", "Manual"),
                blob("Manual.md", "md", "Manual"),
            ]
        )

    def test_dataset_has_three_runs_per_question_without_edits(self):
        dataset = load_dataset()
        self.assertEqual(len(dataset), 10)
        self.assertEqual(
            len(evaluate_dataset(dataset, self.catalog, successful_result)),
            len(dataset) * 3,
        )

    def test_missing_source_produces_three_not_available_records(self):
        records = evaluate_dataset(
            [dataset_item(1, "Missing.pdf")],
            self.catalog,
            successful_result,
        )

        self.assertEqual(len(records), 3)
        self.assertEqual({row["scenario"] for row in records}, set(SCENARIOS))
        self.assertEqual({row["status"] for row in records}, {"NOT_AVAILABLE"})

    def test_scenario_error_does_not_stop_later_runs(self):
        def sometimes_fails(question, source_document, scenario, catalog):
            if scenario == "txt":
                raise RuntimeError("Search unavailable")
            return successful_result(
                question,
                source_document,
                scenario,
                catalog,
            )

        records = evaluate_dataset(
            [dataset_item(1)],
            self.catalog,
            sometimes_fails,
            lambda _source_format, _source_document: [],
        )

        self.assertEqual(len(records), 3)
        self.assertEqual(
            [row["status"] for row in records],
            ["SUCCESS", "ERROR", "SUCCESS"],
        )
        self.assertEqual(records[1]["error"], "RuntimeError: Search unavailable")

    def test_index_embedding_tokens_are_estimated_once_per_representation(self):
        calls = []

        def chunk_searcher(source_format, source_document):
            calls.append((source_format, source_document))
            return [{"chunk": "indexed text"}]

        records = evaluate_dataset(
            [dataset_item(1), dataset_item(2)],
            self.catalog,
            successful_result,
            chunk_searcher,
        )

        self.assertEqual(len(calls), 3)
        self.assertEqual(
            {row["index_embedding_tokens_estimated"] for row in records},
            {2},
        )

    def test_summary_excludes_not_available_and_errors_from_token_averages(self):
        records = [
            {
                "scenario": "txt",
                "status": "SUCCESS",
                "logical_document_id": "Manual",
                "input_tokens": 10,
                "output_tokens": 4,
                "total_tokens": 14,
                "query_embedding_tokens_estimated": 3,
                "index_embedding_tokens_estimated": 5,
                "search_time_seconds": 0.1,
                "generation_time_seconds": 0.2,
                "total_time_seconds": 0.3,
                "quality_score": None,
            },
            {
                "scenario": "txt",
                "status": "ERROR",
                "logical_document_id": "Manual",
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "query_embedding_tokens_estimated": None,
                "index_embedding_tokens_estimated": None,
                "search_time_seconds": None,
                "generation_time_seconds": None,
                "total_time_seconds": None,
                "quality_score": None,
            },
            {
                "scenario": "txt",
                "status": "NOT_AVAILABLE",
                "logical_document_id": None,
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
                "query_embedding_tokens_estimated": None,
                "index_embedding_tokens_estimated": None,
                "search_time_seconds": None,
                "generation_time_seconds": None,
                "total_time_seconds": None,
                "quality_score": None,
            },
        ]

        summary = build_summary(records, question_count=1)
        txt_summary = next(
            row for row in summary["scenarios"] if row["scenario"] == "txt"
        )

        self.assertEqual(txt_summary["average_input_tokens"], 10.0)
        self.assertEqual(txt_summary["not_available"], 1)
        self.assertEqual(txt_summary["errors"], 1)
        self.assertIsNone(txt_summary["quality_mean"])

    def test_result_exports_preserve_rows_and_refuse_overwrite(self):
        record = {
            "id": "1",
            "source_document": "Manual.pdf",
            "scenario": "txt",
            "source_format": "txt",
            "expected_answer": "Expected",
            "answer": "Answer",
            "quality_score": None,
            "quality_method": "pending_manual_review",
            "chunk_count": 1,
            "references": [{"sourcefile": "Manual.txt"}],
            "input_tokens": 1,
            "output_tokens": 2,
            "total_tokens": 3,
            "query_embedding_tokens_estimated": 4,
            "index_embedding_tokens_estimated": 5,
            "context_characters": 6,
            "search_time_seconds": 0.1,
            "generation_time_seconds": 0.2,
            "total_time_seconds": 0.3,
            "status": "SUCCESS",
            "error": None,
            "chunks": [{"chunk": "evidence"}],
        }
        summary = build_summary([record], question_count=1)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            write_results([record], summary, output_dir)
            comparison_path = output_dir / "evaluation_comparison.csv"
            with comparison_path.open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["scenario"], "txt")
            self.assertTrue((output_dir / "evaluation_results.json").is_file())
            self.assertTrue((output_dir / "evaluation_summary.csv").is_file())
            self.assertTrue((output_dir / "evaluation_summary.json").is_file())

            with self.assertRaises(FileExistsError):
                write_results([record], summary, output_dir)
            self.assertEqual(len(list(output_dir.iterdir())), 4)

    def test_exports_accept_full_evaluation_record_shape(self):
        records = evaluate_dataset(
            [dataset_item(1)],
            self.catalog,
            successful_result,
            lambda _source_format, _source_document: [{"chunk": "indexed"}],
        )
        summary = build_summary(records, question_count=1, catalog=self.catalog)

        with tempfile.TemporaryDirectory() as temp_dir:
            write_results(records, summary, Path(temp_dir))
            with (Path(temp_dir) / "evaluation_comparison.csv").open(
                encoding="utf-8-sig",
                newline="",
            ) as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["logical_document_id"], "Manual")
            self.assertEqual(rows[0]["prompt_tokens"], "11")


if __name__ == "__main__":
    unittest.main()
