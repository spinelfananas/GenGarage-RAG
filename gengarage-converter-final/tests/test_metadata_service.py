import unittest

from converter.metadata_service import (
    decode_source_document,
    metadata_for_blob,
    merge_blob_metadata,
)
from converter.conversion_service import should_process


class MetadataServiceTests(unittest.TestCase):
    def test_metadata_for_all_supported_blob_formats(self):
        examples = {
            "folder/Manual.pdf": ("pdf", "Manual"),
            "folder/Manual.docx": ("docx", "Manual"),
            "folder/Manual.txt": ("txt", "Manual"),
            "folder/Manual.md": ("md", "Manual"),
        }

        for blob_name, expected in examples.items():
            with self.subTest(blob_name=blob_name):
                metadata = metadata_for_blob(blob_name)
                self.assertEqual(
                    (metadata["source_format"], metadata["source_document"]),
                    expected,
                )

    def test_derived_text_keeps_original_logical_document_id(self):
        self.assertEqual(
            metadata_for_blob("Manual__pdf.txt")["source_document"],
            "Manual",
        )
        self.assertEqual(
            metadata_for_blob("Manual__pdf.md")["source_document"],
            "Manual",
        )
        self.assertEqual(
            metadata_for_blob("Manual__docx.txt")["source_document"],
            "Manual",
        )
        self.assertEqual(
            metadata_for_blob("Manual__docx.md")["source_document"],
            "Manual",
        )

    def test_existing_source_document_metadata_is_preserved(self):
        metadata = metadata_for_blob(
            "renamed-copy.md",
            existing_metadata={"source_document": "Original Manual"},
        )

        self.assertEqual(metadata["source_format"], "md")
        self.assertEqual(metadata["source_document"], "Original Manual")

    def test_non_ascii_document_id_is_stored_as_reversible_ascii(self):
        logical_id = "Contractació Pública"
        metadata = metadata_for_blob("Contractació Pública.pdf")

        self.assertTrue(metadata["source_document"].isascii())
        self.assertEqual(
            decode_source_document(metadata["source_document"]),
            logical_id,
        )

    def test_merge_preserves_unrelated_metadata_and_changes_only_mismatches(self):
        merged, changed = merge_blob_metadata(
            {
                "owner": "team-a",
                "source_format": "pdf",
                "source_document": "Manual",
            },
            {"source_format": "md", "source_document": "Manual"},
        )

        self.assertTrue(changed)
        self.assertEqual(
            merged,
            {
                "owner": "team-a",
                "source_format": "md",
                "source_document": "Manual",
            },
        )

    def test_merge_does_not_rewrite_identical_metadata(self):
        existing = {
            "owner": "team-a",
            "source_format": "pdf",
            "source_document": "Manual",
        }

        merged, changed = merge_blob_metadata(
            existing,
            {"source_format": "pdf", "source_document": "Manual"},
        )

        self.assertFalse(changed)
        self.assertEqual(merged, existing)

    def test_trigger_only_accepts_original_pdf_and_docx(self):
        self.assertTrue(should_process("Manual.pdf"))
        self.assertTrue(should_process("Manual.docx"))
        self.assertFalse(should_process("Manual__pdf.txt"))
        self.assertFalse(should_process("Manual__docx.md"))
        self.assertFalse(should_process("Manual.txt"))
        self.assertFalse(should_process("Manual.md"))

    def test_unsupported_format_is_rejected(self):
        with self.assertRaises(ValueError):
            metadata_for_blob("Manual.xlsx")


if __name__ == "__main__":
    unittest.main()
