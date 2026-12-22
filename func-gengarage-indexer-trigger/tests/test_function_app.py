import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

import azure.functions as func
from azure.core.exceptions import HttpResponseError

from function_app import process_blob_created


SETTINGS = {
    "SOURCE_CONTAINER": "documentospdf",
    "AZURE_SEARCH_ENDPOINT": "https://search.example.net",
    "AZURE_SEARCH_INDEXER_NAME": "existing-indexer",
}


def event(
    subject="/blobServices/default/containers/documentospdf/blobs/guide.pdf",
    event_type="Microsoft.Storage.BlobCreated",
    event_id="event-1",
):
    return func.EventGridEvent(
        id=event_id,
        data={},
        topic="/subscriptions/test",
        subject=subject,
        event_type=event_type,
        event_time=datetime.now(timezone.utc),
        data_version="1.0",
    )


class FunctionAppTests(unittest.TestCase):
    def setUp(self):
        self.credential = Mock()
        self.client = Mock()
        self.client_factory = Mock(return_value=self.client)
        self.credential_factory = Mock(return_value=self.credential)

    def process(self, event_to_process):
        process_blob_created(
            event_to_process,
            settings=SETTINGS,
            credential_factory=self.credential_factory,
            client_factory=self.client_factory,
        )

    def test_pdf_upload_requests_existing_indexer_with_managed_identity(self):
        self.process(event())

        self.credential_factory.assert_called_once_with()
        self.client_factory.assert_called_once_with(
            endpoint=SETTINGS["AZURE_SEARCH_ENDPOINT"],
            credential=self.credential,
        )
        self.client.run_indexer.assert_called_once_with("existing-indexer")
        self.client.close.assert_called_once_with()

    def test_docx_upload_requests_existing_indexer(self):
        self.process(
            event(
                subject=(
                    "/blobServices/default/containers/documentospdf/"
                    "blobs/subfolder/guide.DOCX"
                )
            )
        )

        self.client.run_indexer.assert_called_once_with("existing-indexer")

    def test_ignores_other_containers_extensions_and_event_types(self):
        ignored_events = [
            event(
                subject="/blobServices/default/containers/other/blobs/a.pdf"
            ),
            event(
                subject=(
                    "/blobServices/default/containers/documentospdf/"
                    "blobs/a.md"
                )
            ),
            event(event_type="Microsoft.Storage.BlobDeleted"),
        ]

        for ignored_event in ignored_events:
            with self.subTest(subject=ignored_event.subject):
                self.process(ignored_event)

        self.client_factory.assert_not_called()
        self.credential_factory.assert_not_called()

    def test_decodes_escaped_blob_names(self):
        self.process(
            event(
                subject=(
                    "/blobServices/default/containers/documentospdf/"
                    "blobs/Informe%20final.PDF"
                )
            )
        )

        self.client.run_indexer.assert_called_once_with("existing-indexer")

    def test_missing_configuration_fails_explicitly(self):
        with self.assertRaisesRegex(ValueError, "AZURE_SEARCH_ENDPOINT"):
            process_blob_created(
                event(),
                settings={"SOURCE_CONTAINER": "documentospdf"},
                credential_factory=self.credential_factory,
                client_factory=self.client_factory,
            )

        self.client_factory.assert_not_called()

    def test_search_failure_is_propagated_for_event_grid_retry(self):
        self.client.run_indexer.side_effect = RuntimeError("temporary failure")

        with self.assertRaisesRegex(RuntimeError, "temporary failure"):
            self.process(event())

        self.client.close.assert_called_once_with()

    def test_indexer_conflict_is_propagated_for_event_grid_retry(self):
        conflict = HttpResponseError("Indexer is already running")
        conflict.status_code = 409
        self.client.run_indexer.side_effect = conflict

        with self.assertRaises(HttpResponseError):
            self.process(event())

        self.client.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
