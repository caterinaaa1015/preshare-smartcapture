"""Mocked model API only. The image payloads are signatures, not portraits."""
import json
import unittest
from http.client import InvalidURL
from unittest.mock import MagicMock, call, patch

from fastapi import HTTPException, Response

from backend.app import beauty


PNG = "iVBORw0KGgo="
PAGE = b"const defaultBare = {name:'bare.png', data:'iVBORw0KGgo='}; two_stage_reference"
BODY = beauty.BeautyRequest(makeup=PNG, style_reference=PNG)


def experiment(images):
    return json.dumps({
        "run_id": "demo_123", "delete_token": "test-only", "images": images
    }).encode()


class BeautyTests(unittest.TestCase):
    @patch.object(beauty, "request_model")
    def test_health_only_reads_readiness_and_reference(self, request):
        request.side_effect = [b'{"status":"ok"}', PAGE]
        response = Response()
        self.assertTrue(beauty.health(response)["online"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(request.call_args_list, [
            call("/api/health"), call("/", limit=12*1024*1024)
        ])

    @patch.object(beauty, "request_model")
    def test_no_upload_without_consent_and_valid_inputs(self, request):
        with self.assertRaises(HTTPException) as exc:
            beauty.run(BODY, Response(), "")
        self.assertEqual(exc.exception.status_code, 403)
        with self.assertRaises(HTTPException):
            beauty.run(beauty.BeautyRequest(makeup=PNG, style_reference="!"), Response(), "upload")
        request.assert_not_called()

    @patch.object(beauty, "request_model")
    def test_no_upload_without_default_reference(self, request):
        request.return_value = b"missing"
        with self.assertRaises(HTTPException):
            beauty.run(BODY, Response(), "upload")
        request.assert_called_once_with("/", limit=12*1024*1024)

    @patch.object(beauty, "request_model")
    def test_partial_result_retains_token_and_never_resubmits(self, request):
        image = "data:image/png;base64," + PNG
        request.side_effect = [
            PAGE,
            experiment({"removed": "/result/removed", "transferred": image}),
            HTTPException(504, "timed out"),
        ]
        response = Response()
        result = beauty.run(BODY, response, "upload")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(request.call_count, 3)
        self.assertEqual(result["images"], {"transferred": image})
        self.assertEqual(result["delete_token"], "test-only")
        self.assertIn("卸妝圖", result["warning"])
        self.assertIn("輸入圖", result["warning"])

    @patch.object(beauty, "build_opener")
    @patch.object(beauty, "destination", return_value="http://example.invalid")
    def test_bad_path_does_not_lose_deletion_access(self, destination, opener):
        reply = MagicMock()
        reply.__enter__.return_value.read.return_value = experiment({"removed": "/bad path"})
        opener.return_value.open.side_effect = [reply, InvalidURL("invalid asset path")]
        with patch.object(beauty, "default_bare", return_value={}):
            result = beauty.run(BODY, Response(), "upload")
        self.assertEqual(result["images"], {})
        self.assertEqual(result["run_id"], "demo_123")
        self.assertEqual(result["delete_token"], "test-only")

    @patch.object(beauty, "request_model")
    def test_delete_must_be_confirmed(self, request):
        request.side_effect = [b'{"ok":false}', b'{"ok":true}']
        with self.assertRaises(HTTPException):
            beauty.delete("demo_123", "test-only")
        self.assertTrue(beauty.delete("demo_123", "test-only")["deleted"])
        request.assert_called_with("/api/run/demo_123", "DELETE",
                                   headers={"X-Delete-Token": "test-only"}, timeout=20)
