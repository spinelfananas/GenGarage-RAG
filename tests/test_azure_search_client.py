import unittest
from unittest.mock import patch

from app.azure_search_client import (
    build_source_filter,
    search_hybrid,
)


class FakeSearchClient:
    def __init__(self, results=None):
        self.results = results or []
        self.kwargs = None

    def search(self, **kwargs):
        self.kwargs = kwargs
        return self.results


class AzureSearchClientTests(unittest.TestCase):
    @patch("app.azure_search_client.get_search_client")
    def test_hybrid_search_filters_format_and_document_together(self, get_client):
        client = FakeSearchClient(
            [
                {
                    "chunk_id": "chunk-1",
                    "chunk": "fragment",
                    "source_format": "docx",
                    "source_document": "Guia",
                    "sourcefile": "Guia.docx",
                    "page_number_int": 3,
                    "@search.score": 1.2,
                }
            ]
        )
        get_client.return_value = client

        results = search_hybrid(
            "Pregunta",
            top=4,
            source_format="docx",
            source_document="Guia",
        )

        self.assertEqual(
            client.kwargs["filter"],
            "source_format eq 'docx' and source_document eq 'Guia'",
        )
        self.assertEqual(client.kwargs["search_text"], "Pregunta")
        self.assertEqual(client.kwargs["vector_queries"][0].text, "Pregunta")
        self.assertEqual(client.kwargs["vector_queries"][0].fields, "text_vector")
        self.assertEqual(results[0]["source_document"], "Guia")
        self.assertIsNone(results[0]["page_number"])

    @patch("app.azure_search_client.get_search_client")
    def test_pdf_page_number_is_returned_when_it_is_a_positive_integer(
        self,
        get_client,
    ):
        client = FakeSearchClient(
            [{"source_format": "pdf", "page_number_int": 3}]
        )
        get_client.return_value = client

        results = search_hybrid("Pregunta")

        self.assertEqual(results[0]["page_number"], 3)

    @patch("app.azure_search_client.get_search_client")
    def test_original_search_includes_pdf_and_docx_but_not_derived_formats(
        self,
        get_client,
    ):
        client = FakeSearchClient()
        get_client.return_value = client

        search_hybrid("Pregunta", originals_only=True)

        self.assertEqual(
            client.kwargs["filter"],
            "(source_format eq 'pdf' or source_format eq 'docx')",
        )
        self.assertIn("page_number_int", client.kwargs["select"])

    @patch("app.azure_search_client.get_search_client")
    def test_invalid_page_number_is_not_returned_as_a_citation(
        self,
        get_client,
    ):
        client = FakeSearchClient([{"page_number_int": "chunk-4"}])
        get_client.return_value = client

        results = search_hybrid("Pregunta")

        self.assertIsNone(results[0]["page_number"])

    def test_odata_escapes_quotes_and_encodes_non_ascii_ids(self):
        filter_value = build_source_filter("pdf", "L'été")

        self.assertEqual(
            filter_value,
            "source_format eq 'pdf' and "
            "source_document eq 'utf8:L''%C3%A9t%C3%A9'",
        )
        self.assertEqual(
            build_source_filter("pdf", "O'Brien"),
            "source_format eq 'pdf' and source_document eq 'O''Brien'",
        )

    @patch("app.azure_search_client.get_search_client")
    def test_legacy_search_still_accepts_format_only(self, get_client):
        client = FakeSearchClient()
        get_client.return_value = client

        self.assertEqual(
            search_hybrid("Pregunta", source_format="pdf"),
            [],
        )
        self.assertEqual(client.kwargs["filter"], "source_format eq 'pdf'")

    @patch("app.azure_search_client.get_search_client")
    def test_rejects_unsupported_format_before_creating_client(self, get_client):
        with self.assertRaises(ValueError):
            search_hybrid("Pregunta", source_format="pdf' or true")
        get_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
