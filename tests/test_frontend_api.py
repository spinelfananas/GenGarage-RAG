import io
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.datastructures import UploadFile

from app.main import (
    DeleteDocumentRequest,
    app,
    delete_document,
    get_documents,
    upload_document,
)


class FrontendApiTests(unittest.IsolatedAsyncioTestCase):
    @patch("app.main.list_source_documents")
    async def test_document_endpoint_returns_blob_listing(self, list_documents):
        list_documents.return_value = [{"name": "manual.pdf", "format": "pdf"}]

        response = get_documents()

        self.assertEqual(response["count"], 1)
        self.assertEqual(response["documents"][0]["name"], "manual.pdf")

    @patch("app.main.upload_source_document")
    async def test_upload_endpoint_accepts_file_and_returns_storage_status(
        self,
        upload,
    ):
        upload.return_value = {
            "name": "manual.pdf",
            "format": "pdf",
            "size": 20,
        }
        file = UploadFile(
            filename="manual.pdf",
            file=io.BytesIO(b"%PDF-1.7 sample"),
        )

        response = await upload_document(file)

        upload.assert_called_once_with("manual.pdf", b"%PDF-1.7 sample")
        self.assertEqual(response["document"]["name"], "manual.pdf")
        self.assertIn("indexación", response["message"])

    @patch("app.main.delete_source_document")
    async def test_delete_endpoint_deletes_requested_document(
        self,
        delete,
    ):
        delete.return_value = {"name": "manual.pdf", "format": "pdf"}

        response = delete_document(
            DeleteDocumentRequest(name="manual.pdf", confirmed=True)
        )

        delete.assert_called_once_with("manual.pdf")
        self.assertEqual(response["document"]["name"], "manual.pdf")
        self.assertIn("limpieza independiente", response["message"])

    def test_delete_endpoint_rejects_missing_blob(self):
        from azure.core.exceptions import ResourceNotFoundError

        with patch(
            "app.main.delete_source_document",
            side_effect=ResourceNotFoundError("missing"),
        ):
            with self.assertRaises(HTTPException) as raised:
                delete_document(
                    DeleteDocumentRequest(name="manual.pdf", confirmed=True)
                )
        self.assertEqual(raised.exception.status_code, 404)

    @patch("app.main.delete_source_document")
    def test_delete_requires_explicit_confirmation(self, delete):
        with self.assertRaises(HTTPException) as raised:
            delete_document(DeleteDocumentRequest(name="manual.pdf"))

        self.assertEqual(raised.exception.status_code, 400)
        delete.assert_not_called()

    def test_ui_and_document_routes_are_registered(self):
        routes = {(route.path, tuple(route.methods or ())) for route in app.routes}
        self.assertIn(("/", ("GET",)), routes)
        self.assertIn(("/api/documents", ("GET",)), routes)
        self.assertIn(("/api/documents", ("POST",)), routes)
        self.assertIn(("/api/documents", ("DELETE",)), routes)
