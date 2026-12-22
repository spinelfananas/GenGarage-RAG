import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from update_blob_metadata import update_container_metadata


class MetadataUpdateTests(unittest.TestCase):
    def test_dry_run_reports_changes_without_writing(self):
        blob = SimpleNamespace(
            name="Manual__pdf.md",
            metadata={"owner": "team-a"},
        )
        container = Mock()
        container.list_blobs.return_value = [blob]
        report = Mock()

        summary = update_container_metadata(container, dry_run=True, report=report)

        self.assertEqual(summary["would_update"], 1)
        self.assertEqual(summary["updated"], 0)
        container.get_blob_client.assert_not_called()
        report.assert_called_once()

    def test_apply_preserves_existing_metadata(self):
        blob = SimpleNamespace(
            name="Manual.pdf",
            metadata={"owner": "team-a"},
        )
        blob_client = Mock()
        container = Mock()
        container.list_blobs.return_value = [blob]
        container.get_blob_client.return_value = blob_client

        summary = update_container_metadata(container, dry_run=False, report=Mock())

        self.assertEqual(summary["updated"], 1)
        blob_client.set_blob_metadata.assert_called_once_with(
            metadata={
                "owner": "team-a",
                "source_format": "pdf",
                "source_document": "Manual",
            }
        )

    def test_per_blob_failure_does_not_stop_later_updates(self):
        blobs = [
            SimpleNamespace(name="bad.pdf", metadata={}),
            SimpleNamespace(name="good.docx", metadata={}),
        ]
        container = Mock()
        container.list_blobs.return_value = blobs
        container.get_blob_client.side_effect = [RuntimeError("storage failure"), Mock()]
        report = Mock()

        summary = update_container_metadata(container, dry_run=False, report=report)

        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["updated"], 1)
        self.assertEqual(container.get_blob_client.call_count, 2)

    def test_verify_mode_reports_missing_metadata_without_writing(self):
        blob = SimpleNamespace(name="Manual.txt", metadata={})
        container = Mock()
        container.list_blobs.return_value = [blob]

        summary = update_container_metadata(
            container,
            dry_run=True,
            report=Mock(),
            verify_only=True,
        )

        self.assertEqual(summary["missing"], 1)
        container.get_blob_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
