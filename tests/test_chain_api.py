"""Real authentication and chain configuration. Live node checks run in tests.live_chain."""
import unittest
from fastapi.testclient import TestClient
from backend import main
from tests.isolation import isolated, sign_in
from tests.environment import environment


class ChainApi(unittest.TestCase):
    def setUp(self):
        self.enterContext(environment(LEDGER_MODE="local", CHAIN_QUERY_MODE="local"))
        self.enterContext(isolated(with_samples=False))
        self.client = self.enterContext(TestClient(main.app))
        self.admin = sign_in(self.client, "admin")
        self.student = sign_in(self.client, "student")

    def test_authentication_and_roles(self):
        for path in ("overview", "nodes", "blocks", "transactions/"+"0x"+"0"*64):
            self.assertEqual(self.client.get("/api/v1/chain/"+path).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/chain/nodes", headers=self.student).status_code, 403)

    def test_chain_disabled(self):
        for path in ("overview", "nodes", "blocks"):
            response = self.client.get("/api/v1/chain/"+path, headers=self.admin)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["code"], "CHAIN_DISABLED")

    def test_configuration_failure(self):
        with environment(CHAIN_QUERY_MODE="fisco", FISCO_CERT_DIR="/nonexistent-certs", FISCO_CONTRACT=""):
            response = self.client.get("/api/v1/chain/overview", headers=self.admin)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["code"], "CHAIN_UNAVAILABLE")
