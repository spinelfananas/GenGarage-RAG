import unittest
from types import SimpleNamespace

from app.document_catalog import (
    AmbiguousDocumentError,
    DocumentCatalog,
)
from app.document_ids import encode_source_document


def blob(name, source_format, source_document):
    return SimpleNamespace(
        name=name,
        metadata={
            "source_format": source_format,
            "source_document": encode_source_document(source_document),
        },
    )


class DocumentCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = DocumentCatalog.from_blob_items(
            [
                blob("Manual.pdf", "pdf", "Manual"),
                blob("Manual.txt", "txt", "Manual"),
                blob("Manual.md", "md", "Manual"),
                blob("Guia.docx", "docx", "Guia"),
                blob("Guia.txt", "txt", "Guia"),
                blob("Guia.md", "md", "Guia"),
            ]
        )

    def test_resolves_physical_filename_before_normalizing_extension(self):
        document = self.catalog.resolve_original("Guia.docx")

        self.assertEqual(document.blob_name, "Guia.docx")
        self.assertEqual(document.source_format, "docx")
        self.assertEqual(document.source_document, "Guia")

    def test_resolves_logical_document_id_without_extension(self):
        document = self.catalog.resolve_original("Manual")

        self.assertEqual(document.blob_name, "Manual.pdf")
        self.assertEqual(document.source_document, "Manual")
        self.assertEqual(
            self.catalog.normalize_source_document("Manual.pdf"),
            "Manual",
        )

    def test_does_not_guess_between_original_formats(self):
        catalog = DocumentCatalog.from_blob_items(
            [
                blob("Shared.pdf", "pdf", "Shared"),
                blob("Shared.docx", "docx", "Shared"),
            ]
        )

        with self.assertRaises(AmbiguousDocumentError):
            catalog.resolve_original("Shared")
        self.assertEqual(
            catalog.resolve_original("Shared.docx").source_format,
            "docx",
        )

    def test_non_ascii_blob_metadata_is_decoded(self):
        catalog = DocumentCatalog.from_blob_items(
            [blob("Contractacio.pdf", "pdf", "Contractació")]
        )

        self.assertEqual(
            catalog.resolve_original("Contractacio.pdf").source_document,
            "Contractació",
        )

    def test_rejects_missing_or_inconsistent_metadata(self):
        missing = SimpleNamespace(name="Manual.pdf", metadata={})
        inconsistent = blob("Manual.docx", "pdf", "Manual")

        with self.assertRaisesRegex(ValueError, "Faltan"):
            DocumentCatalog.from_blob_items([missing])
        with self.assertRaisesRegex(ValueError, "no coincide"):
            DocumentCatalog.from_blob_items([inconsistent])

    def test_checks_representation_availability_by_both_metadata_values(self):
        self.assertTrue(self.catalog.has_variant("Manual", "md"))
        self.assertFalse(self.catalog.has_variant("Guia", "pdf"))


if __name__ == "__main__":
    unittest.main()
