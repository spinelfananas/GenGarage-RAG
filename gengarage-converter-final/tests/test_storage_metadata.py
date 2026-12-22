import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from converter.storage_service import ensure_blob_metadata


class StorageMetadataTests(unittest.TestCase):
    @patch("converter.storage_service.get_blob_service_client")
    def test_ensure_metadata_preserves_existing_logical_id_and_other_values(
        self, get_service
    ):
        blob = Mock()
        blob.get_blob_properties.return_value = SimpleNamespace(
            metadata={
                "owner": "team-a",
                "source_document": "Logical ID",
            }
        )
        container = Mock()
        container.get_blob_client.return_value = blob
        get_service.return_value.get_container_client.return_value = container
        get_service.return_value.get_blob_client.return_value = blob

        result = ensure_blob_metadata("documentospdf", "Manual.pdf")

        self.assertEqual(result["owner"], "team-a")
        self.assertEqual(result["source_format"], "pdf")
        self.assertEqual(result["source_document"], "Logical ID")
        blob.set_blob_metadata.assert_called_once_with(
            metadata={
                "owner": "team-a",
                "source_document": "Logical ID",
                "source_format": "pdf",
            }
        )

    @patch("converter.storage_service.get_blob_service_client")
    def test_ensure_metadata_does_not_write_when_already_correct(self, get_service):
        blob = Mock()
        blob.get_blob_properties.return_value = SimpleNamespace(
            metadata={
                "source_format": "pdf",
                "source_document": "Manual",
            }
        )
        get_service.return_value.get_blob_client.return_value = blob

        ensure_blob_metadata("documentospdf", "Manual.pdf")

        blob.set_blob_metadata.assert_not_called()


if __name__ == "__main__":
    unittest.main()
