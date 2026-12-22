import json
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from app.azure_openai_client import NO_DOCUMENTAL_ANSWER
from app.main import ask_rag, ask_rag_experimental, app


def make_request(payload, content_type="application/json", path="/ask-rag"):
    body = (
        json.dumps(payload).encode("utf-8")
        if content_type == "application/json"
        else payload.encode("utf-8")
    )
    messages = [
        {"type": "http.request", "body": body, "more_body": False}
    ]

    async def receive():
        if messages:
            return messages.pop(0)
        return {"type": "http.disconnect"}

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": [(b"content-type", content_type.encode("ascii"))],
        "client": ("test", 1234),
        "server": ("test", 80),
    }
    return Request(scope, receive)


class RagApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_standard_rag_searches_originals_and_returns_page_references(self):
        documents = [
            {
                "title": "Manual.pdf",
                "sourcefile": "Manual.pdf",
                "source_format": "pdf",
                "page_number": 2,
                "chunk": "Evidencia",
            }
        ]
        generated = {
            "answer": "Respuesta [S1]",
            "usage": {
                "input_tokens": 15,
                "output_tokens": 3,
                "total_tokens": 18,
            },
            "context_characters": 20,
        }
        with (
            patch("app.main.search_hybrid", return_value=documents) as search,
            patch("app.main.ask_model_with_context", return_value=generated),
        ):
            response = await ask_rag(
                make_request({"question": "Pregunta"})
            )

        search.assert_called_once_with(
            question="Pregunta",
            top=5,
            originals_only=True,
        )
        self.assertEqual(response["answer"], "Respuesta [S1]")
        self.assertEqual(response["sources"][0]["sourcefile"], "Manual.pdf")
        self.assertEqual(response["sources"][0]["page_number"], 2)

    async def test_standard_rag_returns_only_cited_chunk_sources(self):
        documents = [
            {
                "title": "Manual.pdf",
                "sourcefile": "Manual.pdf",
                "source_document": "Manual",
                "page_number": 2,
            },
            {
                "title": "Anexo.pdf",
                "sourcefile": "Anexo.pdf",
                "source_document": "Anexo",
                "page_number": 8,
            },
        ]
        generated = {
            "answer": "Respuesta respaldada [S2]",
            "usage": {
                "input_tokens": 15,
                "output_tokens": 3,
                "total_tokens": 18,
            },
            "context_characters": 20,
        }
        with (
            patch("app.main.search_hybrid", return_value=documents),
            patch("app.main.ask_model_with_context", return_value=generated),
        ):
            response = await ask_rag(make_request({"question": "Pregunta"}))

        self.assertEqual(len(response["sources"]), 1)
        self.assertEqual(response["sources"][0]["sourcefile"], "Anexo.pdf")
        self.assertEqual(response["sources"][0]["page_number"], 8)
        self.assertEqual(len(response["retrieved_chunks"]), 2)

    async def test_standard_rag_does_not_generate_without_retrieved_chunks(self):
        with (
            patch("app.main.search_hybrid", return_value=[]),
            patch("app.main.ask_model_with_context") as ask_model,
        ):
            response = await ask_rag(
                make_request({"question": "Pregunta"})
            )

        ask_model.assert_not_called()
        self.assertEqual(response["answer"], NO_DOCUMENTAL_ANSWER)
        self.assertEqual(response["sources"], [])
        self.assertEqual(response["chunk_count"], 0)

    async def test_standard_endpoint_rejects_experimental_parameters(self):
        with self.assertRaises(HTTPException) as raised:
            await ask_rag(
                make_request(
                    {"question": "Pregunta", "scenario": "txt"}
                )
            )
        self.assertEqual(raised.exception.status_code, 422)

    @patch("app.main.run_rag_query")
    async def test_document_representation_comparison_remains_available(
        self,
        run_rag,
    ):
        run_rag.return_value = {
            "status": "SUCCESS",
            "question": "Pregunta",
            "document_consulted": "Manual.pdf",
            "logical_document_id": "Manual",
            "scenario": "txt",
            "source_format": "txt",
            "answer": "Respuesta",
            "chunks": [{"chunk": "Evidencia"}],
            "references": [{"sourcefile": "Manual__pdf.txt"}],
            "chunk_count": 1,
            "input_tokens": 15,
            "output_tokens": 3,
            "total_tokens": 18,
        }

        response = await ask_rag_experimental(
            make_request(
                {
                    "question": "Pregunta",
                    "source_document": "Manual.pdf",
                    "scenario": "txt",
                },
                path="/experimental/ask-rag",
            )
        )

        run_rag.assert_called_once()
        self.assertEqual(response["scenario"], "txt")
        self.assertEqual(response["source_format"], "txt")
        self.assertTrue(response["rag_used"])

    def test_experimental_endpoints_are_preserved(self):
        paths = {route.path for route in app.routes}
        self.assertIn("/ask-direct", paths)
        self.assertIn("/ask-rag", paths)
        self.assertIn("/experimental/ask-rag", paths)

    def test_swagger_documents_question_json_body(self):
        operation = app.openapi()["paths"]["/ask-rag"]["post"]
        request_body = operation["requestBody"]
        schema = request_body["content"]["application/json"]["schema"]

        self.assertTrue(request_body["required"])
        self.assertIn("question", schema["properties"])
        self.assertIn("question", schema["required"])


if __name__ == "__main__":
    unittest.main()
