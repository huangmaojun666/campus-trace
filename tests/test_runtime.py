"""运行信息只披露配置类型，不泄露密钥或误称依赖健康。"""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.main import app
from backend.auth import current_user


class Runtime(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.overrides = app.dependency_overrides.copy()

    def tearDown(self):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(self.overrides)
        self.client.close()

    def read(self, **env):
        app.dependency_overrides[current_user] = lambda: object()
        defaults = dict(LEDGER_MODE="local", LLM_API_KEY="", LLM_BASE_URL="", LLM_MODEL="",
                        EMBEDDING_BASE_URL="", EMBEDDING_MODEL="BAAI/bge-small-zh-v1.5")
        with patch.dict(os.environ, defaults | env):
            response = self.client.get("/api/v1/runtime")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()

    def test_authentication(self):
        self.assertEqual(self.client.get("/api/v1/runtime").status_code, 401)

    def test_offline(self):
        self.assertEqual(self.read(), dict(ledger="local", generation="extract", model=None,
                                          retrieval="keyword", embedding_model=None))

    def test_configured_not_health_and_no_secrets(self):
        result = self.read(LEDGER_MODE="fisco", LLM_API_KEY="private-test-value",
                           LLM_BASE_URL="http://private-model-address/v1", LLM_MODEL="Qwen/test",
                           EMBEDDING_BASE_URL="http://private-embedding-address/v1")
        self.assertEqual(result, dict(ledger="fisco", generation="configured", model="Qwen/test",
                                      retrieval="hybrid", embedding_model="BAAI/bge-small-zh-v1.5"))
        self.assertNotIn("private", str(result))

    def test_incomplete_config_is_not_extract_fallback(self):
        self.assertEqual(self.read(LLM_API_KEY="private-test-value")["generation"], "incomplete")
        self.assertEqual(self.read(LLM_API_KEY="   ")["generation"], "incomplete")
        self.assertIsNone(self.read(LLM_MODEL="unused-model")["model"])
