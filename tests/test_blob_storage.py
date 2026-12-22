import io
import unittest
import zipfile
from unittest.mock import Mock, patch

from app.blob_storage import delete_source_document, validate_document


class BlobStorageValidationTests(unittest.TestCase):
    def test_accepts_pdf_and_docx_documents(self):
        self.assertEqual(
            validate_document("licitacion.pdf", b"%PDF-1.7 content"),
            ("licitacion.pdf", "pdf"),
        )

        docx = io.BytesIO()
        with zipfile.ZipFile(docx, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", "<document/>")
        self.assertEqual(
            validate_document("licitacion.docx", docx.getvalue()),
            ("licitacion.docx", "docx"),
        )

    def test_rejects_unsupported_or_malformed_documents(self):
        cases = [
            ("informe.txt", b"texto", "Formato no compatible"),
            ("archivo.pdf", b"texto", "no parece ser un PDF"),
            ("archivo.docx", b"texto", "no parece ser un DOCX"),
            ("../archivo.pdf", b"%PDF-1.7", "nombre del archivo"),
        ]
        for filename, data, message in cases:
            with self.subTest(filename=filename):
                with self.assertRaisesRegex(ValueError, message):
                    validate_document(filename, data)


class BlobStorageListingTests(unittest.TestCase):
    @patch("app.blob_storage.get_source_container_client")
    def test_lists_only_supported_original_documents(self, get_container):
        pdf = Mock(name="licitacion.pdf", size=1024, last_modified=None)
        pdf.name = "licitacion.pdf"
        docx = Mock(name="anexo.docx", size=2048, last_modified=None)
        docx.name = "anexo.docx"
        derived = Mock(name="licitacion__pdf.txt", size=50, last_modified=None)
        derived.name = "licitacion__pdf.txt"
        get_container.return_value.list_blobs.return_value = [docx, derived, pdf]

        from app.blob_storage import list_source_documents
        documents = list_source_documents()

        self.assertEqual([document["name"] for document in documents], [
            "anexo.docx",
            "licitacion.pdf",
        ])


class BlobStorageDeletionTests(unittest.TestCase):
    @patch("app.blob_storage.get_source_container_client")
    def test_deletes_exact_blob_and_returns_its_format(self, get_container):
        blob = Mock()
        container = get_container.return_value
        container.get_blob_client.return_value = blob

        result = delete_source_document("folder/manual.pdf")

        container.get_blob_client.assert_called_once_with("folder/manual.pdf")
        blob.delete_blob.assert_called_once_with()
        self.assertEqual(result, {"name": "folder/manual.pdf", "format": "pdf"})

    @patch("app.blob_storage.get_source_container_client")
    def test_rejects_unsupported_document_without_accessing_storage(
        self,
        get_container,
    ):
        with self.assertRaisesRegex(ValueError, "Solo se pueden eliminar"):
            delete_source_document("manual.txt")
        get_container.assert_not_called()
