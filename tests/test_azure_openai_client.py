import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import azure_openai_client
from app.azure_openai_client import (
    NO_DOCUMENTAL_ANSWER,
    ask_model_with_context,
    get_response_metrics,
)


class AzureOpenAIClientTests(unittest.TestCase):
    def test_configures_full_responses_endpoint_and_api_version(self):
        azure_openai_client._client = None
        self.addCleanup(setattr, azure_openai_client, "_client", None)
        environment = {
            "AZURE_OPENAI_ENDPOINT": (
                "https://aoai-gengarage-poc.openai.azure.com/openai/responses"
                "?api-version=2025-04-01-preview"
            ),
            "AZURE_OPENAI_API_KEY": "test-key",
            "AZURE_OPENAI_CHAT_DEPLOYMENT": "gpt-6-luna",
        }
        with patch.dict(os.environ, environment), patch(
            "app.azure_openai_client.OpenAI"
        ) as openai:
            client, deployment = azure_openai_client._get_client_and_deployment()

        self.assertIs(client, openai.return_value)
        self.assertEqual(deployment, "gpt-6-luna")
        openai.assert_called_once_with(
            api_key="test-key",
            base_url="https://aoai-gengarage-poc.openai.azure.com/openai/",
            default_query={"api-version": "2025-04-01-preview"},
            default_headers={"api-key": "test-key"},
        )

    def test_usage_none_has_stable_metric_keys(self):
        self.assertEqual(
            get_response_metrics(SimpleNamespace(usage=None)),
            {
                "input_tokens": None,
                "output_tokens": None,
                "total_tokens": None,
            },
        )

    @patch("app.azure_openai_client._get_client_and_deployment")
    def test_context_generation_returns_usage_and_context_length(self, get_client):
        response = SimpleNamespace(
            output_text="Respuesta",
            usage=SimpleNamespace(
                input_tokens=31,
                output_tokens=7,
                total_tokens=38,
            ),
        )
        client = SimpleNamespace(
            responses=SimpleNamespace(create=Mock(return_value=response))
        )
        get_client.return_value = (client, "gpt-4.1-mini")

        result = ask_model_with_context(
            "Pregunta",
            [{"title": "Manual", "chunk": "Evidencia"}],
            return_usage=True,
        )

        self.assertEqual(result["answer"], "Respuesta")
        self.assertEqual(result["usage"]["input_tokens"], 31)
        self.assertEqual(result["usage"]["output_tokens"], 7)
        self.assertGreater(result["context_characters"], len("Evidencia"))

    @patch("app.azure_openai_client._get_client_and_deployment")
    def test_context_prompt_includes_original_name_and_only_known_page(
        self,
        get_client,
    ):
        client = SimpleNamespace(
            responses=SimpleNamespace(
                create=Mock(
                    return_value=SimpleNamespace(
                        output_text="Respuesta",
                        usage=None,
                    )
                )
            )
        )
        get_client.return_value = (client, "gpt-4.1-mini")

        ask_model_with_context(
            "Pregunta",
            [
                {
                    "sourcefile": "Manual.pdf",
                    "page_number": 4,
                    "chunk": "Contenido",
                },
                {
                    "sourcefile": "Guia.docx",
                    "page_number": None,
                    "chunk": "Otro contenido",
                },
            ],
        )

        prompt = client.responses.create.call_args.kwargs["input"]
        self.assertIn("Documento original: Manual.pdf", prompt)
        self.assertIn("Página: página física 4", prompt)
        self.assertIn("Documento original: Guia.docx", prompt)
        self.assertIn("Página: página no disponible", prompt)
        self.assertIn("[S1]", prompt)
        self.assertIn("Evalúa cada fragmento por separado", prompt)
        self.assertIn("ignora los irrelevantes", prompt)
        self.assertIn("preferiblemente una", prompt)
        self.assertIn("Cita cada afirmación factual", prompt)
        self.assertIn(NO_DOCUMENTAL_ANSWER, prompt)
        self.assertNotIn("Si deseas una respuesta más extensa", prompt)

    @patch("app.azure_openai_client._get_client_and_deployment")
    def test_no_context_returns_no_usage_without_calling_model(self, get_client):
        result = ask_model_with_context(
            "Pregunta",
            [],
            return_usage=True,
        )

        get_client.assert_not_called()
        self.assertEqual(result["answer"], NO_DOCUMENTAL_ANSWER)
        self.assertIsNone(result["usage"]["total_tokens"])
        self.assertEqual(result["context_characters"], 0)


if __name__ == "__main__":
    unittest.main()
