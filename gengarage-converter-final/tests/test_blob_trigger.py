import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import function_app


class BlobTriggerTests(unittest.TestCase):
    @patch.dict(os.environ, {"ENABLE_EXPERIMENTAL_CONVERSIONS": "false"})
    @patch("function_app.ensure_blob_metadata")
    def test_conversion_is_disabled_by_default(self, ensure_blob_metadata):
        blob = SimpleNamespace(name="input/document.pdf", length=3)

        function_app.process_document(blob)

        ensure_blob_metadata.assert_not_called()

    @patch.dict(
        os.environ,
        {
            "ENABLE_EXPERIMENTAL_CONVERSIONS": "true",
            "SOURCE_CONTAINER": "input",
            "OUTPUT_CONTAINER": "other",
        },
    )
    @patch("function_app.ensure_blob_metadata")
    def test_rejects_a_separate_output_container(self, ensure_blob_metadata):
        blob = SimpleNamespace(name="input/document.pdf", length=3)

        with self.assertRaisesRegex(ValueError, "debe coincidir"):
            function_app.process_document(blob)

        ensure_blob_metadata.assert_not_called()

    @patch.dict(
        os.environ,
        {
            "ENABLE_EXPERIMENTAL_CONVERSIONS": "true",
            "SOURCE_CONTAINER": "input",
            "OUTPUT_CONTAINER": "input",
        },
    )
    @patch("function_app.ensure_blob_metadata", return_value={
        "source_format": "pdf",
        "source_document": "document",
    })
    @patch("function_app.upload_converted_files")
    @patch("function_app.convert_document")
    @patch("function_app.blob_exists", side_effect=[True, True])
    def test_skips_conversion_when_both_outputs_exist(
        self, blob_exists, convert_document, upload_converted_files, ensure_blob_metadata
    ):
        blob = SimpleNamespace(name="input/document.pdf", length=3)

        function_app.process_document(blob)

        self.assertEqual(blob_exists.call_count, 2)
        ensure_blob_metadata.assert_called_once_with(
            "input",
            "document.pdf",
        )
        convert_document.assert_not_called()
        upload_converted_files.assert_not_called()

    @patch.dict(
        os.environ,
        {
            "ENABLE_EXPERIMENTAL_CONVERSIONS": "true",
            "SOURCE_CONTAINER": "input",
            "OUTPUT_CONTAINER": "input",
        },
    )
    @patch("function_app.ensure_blob_metadata", return_value={
        "source_format": "pdf",
        "source_document": "document",
    })
    @patch("function_app.upload_converted_files")
    @patch("function_app.convert_document")
    @patch("function_app.blob_exists", side_effect=[True, False])
    def test_converts_and_uploads_only_missing_output(
        self, blob_exists, convert_document, upload_converted_files, ensure_blob_metadata
    ):
        blob = SimpleNamespace(
            name="input/subfolder/document.pdf",
            length=3,
            read=lambda: b"pdf",
        )
        convert_document.return_value = {
            "document__pdf.txt": b"text",
            "document__pdf.md": b"markdown",
        }

        function_app.process_document(blob)

        self.assertEqual(blob_exists.call_count, 2)
        ensure_blob_metadata.assert_called_once_with(
            "input",
            "subfolder/document.pdf",
        )
        convert_document.assert_called_once_with("document.pdf", b"pdf")
        upload_converted_files.assert_called_once_with(
            "input",
            {"document__pdf.md": b"markdown"},
            source_document="document",
        )


if __name__ == "__main__":
    unittest.main()
