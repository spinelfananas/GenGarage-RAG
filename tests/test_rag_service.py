import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.document_catalog import DocumentCatalog
from app.document_ids import encode_source_document
from app.azure_openai_client import NO_DOCUMENTAL_ANSWER
from app.rag_service import run_rag_query


def blob(name, source_format, logical_id):
    return SimpleNamespace(
        name=name,
        metadata={
            "source_format": source_format,
            "source_document": encode_source_document(logical_id),
        },
    )


class RagServiceTests(unittest.TestCase):
    def setUp(self):
        self.catalog = DocumentCatalog.from_blob_items(
            [
                blob("Original.docx", "docx", "Original"),
                blob("Original.txt", "txt", "Original"),
                blob("Original.md", "md", "Original"),
            ]
        )

    @patch("app.rag_service.ask_model_with_context")
    @patch("app.rag_service.search_hybrid")
    def test_original_scenario_uses_actual_docx_not_intermediate_pdf(
        self,
        search_hybrid,
        ask_model,
    ):
        search_hybrid.return_value = [
            {
                "chunk": "evidence",
                "title": "Original.docx",
                "sourcefile": "Original.docx",
                "source_format": "docx",
                "source_document": "Original",
                "chunk_id": "chunk-1",
                "page_number": 2,
            }
        ]
        ask_model.return_value = {
            "answer": "Respuesta [S1]",
            "usage": {
                "input_tokens": 10,
                "output_tokens": 4,
                "total_tokens": 14,
            },
            "context_characters": 8,
        }

        result = run_rag_query(
            "Pregunta",
            "Original.docx",
            "original",
            catalog=self.catalog,
        )

        search_hybrid.assert_called_once_with(
            question="Pregunta",
            top=5,
            source_format="docx",
            source_document="Original",
        )
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["source_format"], "docx")
        self.assertEqual(result["total_tokens"], 14)
        self.assertEqual(result["context_characters"], 8)
        self.assertEqual(result["references"][0]["sourcefile"], "Original.docx")
        self.assertEqual(result["references"][0]["page_number"], 2)

    @patch("app.rag_service.ask_model_with_context")
    @patch("app.rag_service.search_hybrid")
    def test_only_cited_chunks_are_returned_as_references(
        self,
        search_hybrid,
        ask_model,
    ):
        search_hybrid.return_value = [
            {
                "chunk": "Evidencia pertinente",
                "sourcefile": "Original.docx",
                "source_document": "Original",
                "source_format": "docx",
                "page_number": 2,
            },
            {
                "chunk": "Contenido no relacionado",
                "sourcefile": "Otro.docx",
                "source_document": "Otro",
                "source_format": "docx",
                "page_number": 7,
            },
            {
                "chunk": "Evidencia complementaria",
                "sourcefile": "Original.docx",
                "source_document": "Original",
                "source_format": "docx",
                "page_number": 4,
            },
        ]
        ask_model.return_value = {
            "answer": "Respuesta respaldada [S1][S3]",
            "usage": {
                "input_tokens": 10,
                "output_tokens": 4,
                "total_tokens": 14,
            },
            "context_characters": 50,
        }

        result = run_rag_query(
            "Pregunta",
            "Original.docx",
            "original",
            catalog=self.catalog,
        )

        self.assertEqual(result["chunk_count"], 3)
        self.assertEqual(
            [reference["page_number"] for reference in result["references"]],
            [2, 4],
        )
        self.assertTrue(
            all(
                reference["sourcefile"] == "Original.docx"
                for reference in result["references"]
            )
        )

    @patch("app.rag_service.search_hybrid")
    def test_missing_blob_is_not_available_without_search(self, search_hybrid):
        result = run_rag_query(
            "Pregunta",
            "NoExiste.pdf",
            "txt",
            catalog=self.catalog,
        )

        self.assertEqual(result["status"], "NOT_AVAILABLE")
        search_hybrid.assert_not_called()

    @patch("app.rag_service.search_hybrid")
    def test_existing_representation_without_chunks_is_no_results(
        self,
        search_hybrid,
    ):
        search_hybrid.return_value = []

        result = run_rag_query(
            "Pregunta",
            "Original.docx",
            "md",
            catalog=self.catalog,
        )

        self.assertEqual(result["status"], "NO_RESULTS")
        self.assertEqual(result["answer"], NO_DOCUMENTAL_ANSWER)
        self.assertEqual(result["source_format"], "md")
        self.assertEqual(result["chunk_count"], 0)
        self.assertIsNone(result["total_tokens"])
        search_hybrid.assert_called_once_with(
            question="Pregunta",
            top=5,
            source_format="md",
            source_document="Original",
        )


if __name__ == "__main__":
    unittest.main()
