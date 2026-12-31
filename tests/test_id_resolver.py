import io
import json
import os
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

import pandas as pd

from mpds_cl_and_pipeline.id_resolver import resolve_database_id
from mpds_cl_and_pipeline.id_resolver.model_client import chat
from mpds_cl_and_pipeline.find_chemical_data import identify_chemical_columns


class ResolverTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"MODEL_BACKEND": "ollama", "MODEL_NAME": "test"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.candidates = {"row": [1, 2, 3], "SOURCE_ID": ["DB001", "DB002", "DB003"]}

    def test_selection_and_bounded_context(self):
        with patch("mpds_cl_and_pipeline.id_resolver.resolver.chat", return_value=json.dumps({"selected_column": "SOURCE_ID", "reason": "Source accession"})) as model:
            answer = resolve_database_id({"row": list(range(20)), "SOURCE_ID": ["x" * 300] * 20}, "DB", "file.csv")
        self.assertEqual(answer["selected_column"], "SOURCE_ID")
        context = json.loads(model.call_args[0][0][1]["content"])
        self.assertEqual(context["source_file"], "file.csv")
        self.assertEqual(len(context["candidates"][1]["sample_values"]), 5)
        self.assertEqual(len(context["candidates"][1]["sample_values"][0]), 200)

    def test_abstention(self):
        with patch("mpds_cl_and_pipeline.id_resolver.resolver.chat", return_value='{"selected_column": null, "reason": "unclear"}'):
            self.assertEqual(resolve_database_id(self.candidates)["status"], "ambiguous")

    def test_fenced_json_validated_and_prose_rejected(self):
        for content, status in [
            ('```json\n{"selected_column":"SOURCE_ID","reason":"source"}\n```', 'selected'),
            ('```json\n{"selected_column":"invented","reason":"source"}\n```', 'unavailable'),
            ('Here is JSON: {"selected_column":"SOURCE_ID","reason":"source"}', 'unavailable'),
        ]:
            with self.subTest(content=content), patch("mpds_cl_and_pipeline.id_resolver.resolver.chat", return_value=content):
                self.assertEqual(resolve_database_id(self.candidates)["status"], status)

    def test_gemini_requests_schema_output(self):
        answer = '{"selected_column":"SOURCE_ID","reason":"source"}'
        envelope = {"choices": [{"message": {"content": answer}, "finish_reason": "stop"}]}
        with patch.dict(os.environ, {"MODEL_BACKEND": "openai", "MODEL_API_BASE": "https://generativelanguage.googleapis.com/v1beta/openai"}), patch("mpds_cl_and_pipeline.id_resolver.model_client.urlopen", return_value=io.BytesIO(json.dumps(envelope).encode())) as send:
            self.assertEqual(resolve_database_id(self.candidates)["status"], "selected")
            payload = json.loads(send.call_args[0][0].data)
            self.assertEqual(payload["response_format"]["type"], "json_schema")
            schema = payload["response_format"]["json_schema"]["schema"]
            self.assertEqual(schema["properties"]["selected_column"]["anyOf"][0]["enum"], list(self.candidates))

    def test_response_errors_identify_stage(self):
        cases = [(b'not JSON', 'response envelope'),
                 (json.dumps({"choices": [{"message": {"content": '{'}, "finish_reason": "length"}]}).encode(), 'truncated'),
                 (json.dumps({"choices": [{"message": {"content": ''}}]}).encode(), 'no answer text')]
        for body, expected in cases:
            with self.subTest(expected=expected), patch.dict(os.environ, {"MODEL_BACKEND": "openai"}), patch("mpds_cl_and_pipeline.id_resolver.model_client.urlopen", return_value=io.BytesIO(body)):
                result = resolve_database_id(self.candidates)
                self.assertEqual(result["status"], "unavailable")
                self.assertIn(expected, result["reason"])

    def test_invalid_responses(self):
        for response in ['not JSON', '[]', '{}', '{"selected_column": "invented", "reason": "x"}', '{"selected_column": [], "reason": "x"}', '{"selected_column": "row", "reason": 2}']:
            with self.subTest(response=response), patch("mpds_cl_and_pipeline.id_resolver.resolver.chat", return_value=response):
                self.assertEqual(resolve_database_id(self.candidates)["status"], "unavailable")

    def test_outage_does_not_expose_error_details(self):
        with patch("mpds_cl_and_pipeline.id_resolver.resolver.chat", side_effect=TimeoutError("secret")):
            answer = resolve_database_id(self.candidates)
        self.assertEqual(answer["status"], "unavailable")
        self.assertNotIn("secret", answer["reason"])

    def test_no_calls_for_disabled_empty_or_single(self):
        with patch.dict(os.environ, {"MODEL_BACKEND": "disabled"}), patch("mpds_cl_and_pipeline.id_resolver.resolver.chat") as model:
            self.assertEqual(resolve_database_id(self.candidates)["status"], "disabled")
            self.assertEqual(resolve_database_id({})["status"], "ambiguous")
            self.assertEqual(resolve_database_id({"id": [1]})["selected_column"], "id")
            model.assert_not_called()

    def test_both_transports(self):
        for backend, suffix in [("ollama", "/api/chat"), ("openai", "/chat/completions")]:
            envelope = {"message": {"content": "answer"}} if backend == "ollama" else {"choices": [{"message": {"content": "answer"}}]}
            with self.subTest(backend=backend), patch.dict(os.environ, {"MODEL_BACKEND": backend, "MODEL_API_BASE": "https://example.org/v1/", "MODEL_API_KEY": "test-key"}), patch("mpds_cl_and_pipeline.id_resolver.model_client.urlopen", return_value=io.BytesIO(json.dumps(envelope).encode())) as send:
                self.assertEqual(chat([], {}), "answer")
                request = send.call_args[0][0]
                self.assertTrue(request.full_url.endswith(suffix))
                self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
                self.assertEqual(request.get_header("User-agent"), "mpds-cl-pipeline/1.0")
                self.assertEqual(request.get_header("Accept"), "application/json")

    def test_bad_configuration_does_not_send(self):
        for config in [{"MODEL_TIMEOUT": "nan"}, {"MODEL_TIMEOUT": "0"}, {"MODEL_BACKEND": "unknown"}, {"MODEL_NAME": ""}, {"MODEL_API_BASE": "file:///tmp/x"}]:
            with self.subTest(config=config), patch.dict(os.environ, config), patch("mpds_cl_and_pipeline.id_resolver.model_client.urlopen") as send:
                self.assertEqual(resolve_database_id(self.candidates)["status"], "unavailable")
                send.assert_not_called()

    def test_http_status_and_redacted_provider_message(self):
        key = "gsk_example_secret_123456789"
        for status in (400, 401, 403, 404, 429, 503):
            body = json.dumps({"error": {"message": "Rejected " + key + "\nBearer another-token"}}).encode()
            error = HTTPError("https://example.org", status, "failure", {}, io.BytesIO(body))
            with self.subTest(status=status), patch.dict(os.environ, {"MODEL_API_KEY": key}), patch("mpds_cl_and_pipeline.id_resolver.model_client.urlopen", side_effect=error):
                answer = resolve_database_id(self.candidates)
                self.assertEqual(answer["status"], "unavailable")
                self.assertIn("HTTP {}".format(status), answer["reason"])
                self.assertNotIn(key, answer["reason"])
                self.assertNotIn("another-token", answer["reason"])
                self.assertNotIn("\n", answer["reason"])

    def test_http_non_json_body_is_not_logged(self):
        error = HTTPError("https://example.org", 403, "failure", {}, io.BytesIO(b'<html>private proxy response</html>'))
        with patch("mpds_cl_and_pipeline.id_resolver.model_client.urlopen", side_effect=error):
            answer = resolve_database_id(self.candidates)
        self.assertIn("HTTP 403", answer["reason"])
        self.assertNotIn("private proxy", answer["reason"])

    def test_gateway_code_is_reported_without_raw_body(self):
        error = HTTPError("https://example.org", 403, "failure", {}, io.BytesIO(b'error code: 1010\nprivate-response-data'))
        with patch("mpds_cl_and_pipeline.id_resolver.model_client.urlopen", side_effect=error):
            answer = resolve_database_id(self.candidates)
        self.assertIn("Gateway error 1010", answer["reason"])
        self.assertNotIn("private-response-data", answer["reason"])

    def frame(self):
        return pd.DataFrame({**self.candidates, "SMILES": ["CCO", "CCC", "CCCC"], "nullable": [None, "a", "b"], "repeated": [1, 1, 2]})

    def test_detector_filters_and_maps_selection(self):
        with patch("mpds_cl_and_pipeline.find_chemical_data.resolve_database_id", return_value={"status": "selected", "selected_column": "SOURCE_ID"}) as resolver:
            self.assertEqual(identify_chemical_columns(self.frame(), "DB", "file.csv")["ID"], ["SOURCE_ID"])
            self.assertEqual(set(resolver.call_args[0][0]), {"row", "SOURCE_ID"})
            self.assertEqual(resolver.call_args.kwargs["source_database"], "DB")

    def test_detector_single_skips_model(self):
        with patch("mpds_cl_and_pipeline.find_chemical_data.resolve_database_id") as resolver:
            self.assertEqual(identify_chemical_columns(self.frame().drop(columns="row"))["ID"], ["SOURCE_ID"])
            resolver.assert_not_called()

    def test_detector_abstention_and_identical_fallback(self):
        with patch("mpds_cl_and_pipeline.find_chemical_data.resolve_database_id", return_value={"status": "ambiguous"}):
            self.assertEqual(identify_chemical_columns(self.frame())["ID"], [])
            df = self.frame().drop(columns="row")
            df["copy"] = df["SOURCE_ID"]
            self.assertEqual(identify_chemical_columns(df)["ID"], ["SOURCE_ID"])


if __name__ == "__main__":
    unittest.main()
