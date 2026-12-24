"""Exercise registration via FastAPI and an isolated PostgreSQL schema."""
import unittest
from fastapi.testclient import TestClient
from backend import main
from tests.isolation import isolated


class RegistrationContract(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated(with_samples=False))
        self.client = self.enterContext(TestClient(main.app))

    def test_username_and_password_are_sufficient(self):
        response = self.client.post("/api/v1/auth/register",
                                    json={"username":"  student01  ", "password":"test-pass-123"})
        self.assertEqual(response.status_code, 200, response.text)
        headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        user = self.client.get("/api/v1/auth/me", headers=headers).json()
        self.assertEqual((user["username"],user["display_name"]), ("student01","student01"))
        self.assertEqual((user["role"],user["org_id"]), ("student","student-office"))

    def test_registration_rejects_name_and_privilege_fields(self):
        body = {"username": "student01", "password": "test-pass-123"}
        for extra in ({"display_name": "姓名"}, {"role": "admin"}, {"org_id": "cs"}, {"account": "0x01"}):
            with self.subTest(extra=extra):
                response = self.client.post("/api/v1/auth/register", json=body | extra)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(set(response.json()), {"code", "message", "request_id"})
                with main.connection() as db:
                    self.assertFalse(db.execute("SELECT 1 FROM users WHERE username='student01'").fetchone())

    def test_missing_or_invalid_fields_do_not_reach_database(self):
        for body in ({"username": "student01"}, {"password": "test-pass-123"},
                     {"username": " ", "password": "test-pass-123"},
                     {"username": "student01", "password": "short"}):
            with self.subTest(body=body):
                response = self.client.post("/api/v1/auth/register", json=body)
                self.assertEqual(response.status_code, 422, response.text)
                with main.connection() as db:
                    self.assertFalse(db.execute("SELECT 1 FROM users WHERE username='student01'").fetchone())
