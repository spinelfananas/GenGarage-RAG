import unittest
from unittest.mock import patch

from converter.output_service import upload_converted_files


class OutputServiceTests(unittest.TestCase):
    @patch("converter.output_service.upload_bytes")
    def test_upload_adds_format_and_parent_document_metadata(self, upload_bytes):
        upload_bytes.side_effect = ["txt-url", "md-url"]

        urls = upload_converted_files(
            "documentospdf",
            {
                "Manual__pdf.txt": b"text",
                "Manual__pdf.md": b"markdown",
            },
            source_document="Manual",
        )

        self.assertEqual(urls, ["txt-url", "md-url"])
        self.assertEqual(
            upload_bytes.call_args_list[0].kwargs["metadata"],
            {"source_format": "txt", "source_document": "Manual"},
        )
        self.assertEqual(
            upload_bytes.call_args_list[1].kwargs["metadata"],
            {"source_format": "md", "source_document": "Manual"},
        )


if __name__ == "__main__":
    unittest.main()
