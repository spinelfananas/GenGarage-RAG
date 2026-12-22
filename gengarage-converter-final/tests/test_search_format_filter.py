import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app import azure_search_client


class SearchFormatFilterTests(unittest.TestCase):
    @patch("app.azure_search_client.get_search_client")
    def test_default_search_is_isolated_to_pdf(self, get_client):
        client = Mock()
        client.search.return_value = []
        get_client.return_value = client

        azure_search_client.search_hybrid("pregunta")

        self.assertEqual(
            client.search.call_args.kwargs["filter"],
            "source_format eq 'pdf'",
        )

    @patch("app.azure_search_client.get_search_client")
    def test_search_filters_and_returns_metadata_for_selected_format(self, get_client):
        client = Mock()
        client.search.return_value = [
            {
                "chunk_id": "chunk-1",
                "parent_id": "parent-1",
                "title": "Manual",
                "chunk": "contenido",
                "source_format": "md",
                "source_document": "utf8:Contractaci%C3%B3 Pública",
                "sourcefile": "Manual.md",
                "@search.score": 0.9,
            }
        ]
        get_client.return_value = client

        results = azure_search_client.search_hybrid(
            "pregunta",
            top=3,
            source_format="md",
        )

        self.assertEqual(results[0]["source_format"], "md")
        self.assertEqual(results[0]["source_document"], "Contractació Pública")
        self.assertEqual(results[0]["sourcefile"], "Manual.md")
        self.assertEqual(
            client.search.call_args.kwargs["filter"],
            "source_format eq 'md'",
        )

    @patch("app.azure_search_client.get_search_client")
    def test_rejects_unrecognized_format_before_search(self, get_client):
        with self.assertRaises(ValueError):
            azure_search_client.search_hybrid("pregunta", source_format="html")

        get_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
