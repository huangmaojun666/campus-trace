"""学生注册的 HTTP 契约测试，不连接数据库。数据库行为由 test_identity 覆盖。"""
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from backend import main, auth


class RegistrationContract(unittest.TestCase):
    def setUp(self):
        # 不进入 TestClient 上下文，避免触发生产库 lifespan。
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_username_and_password_are_sufficient(self):
        user = auth.User(id="student-id", username="student01", display_name="student01",
                         role="student", org_id="student-office", enabled=True)
        db = MagicMock()
        with patch.object(auth, "connection") as connection, \
                patch.object(auth, "insert_user", return_value=user.model_dump()) as insert, \
                patch.object(auth, "audit"), \
                patch.object(auth, "issue", return_value=auth.Session(access_token="test-only", user=user)):
            connection.return_value.__enter__.return_value = db
            response = self.client.post("/api/v1/auth/register",
                                        json={"username": "  student01  ", "password": "test-pass-123"})
        self.assertEqual(response.status_code, 200, response.text)
        args, kwargs = insert.call_args
        self.assertEqual(args[1].username, "student01")
        self.assertEqual(args[2:], ("student", "student-office"))
        self.assertEqual(kwargs["display_name"], "student01")
        self.assertEqual(response.json()["user"]["display_name"], "student01")

    def test_registration_rejects_name_and_privilege_fields(self):
        body = {"username": "student01", "password": "test-pass-123"}
        for extra in ({"display_name": "姓名"}, {"role": "admin"}, {"org_id": "cs"}, {"account": "0x01"}):
            with self.subTest(extra=extra), patch.object(auth, "connection") as connection:
                response = self.client.post("/api/v1/auth/register", json=body | extra)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(set(response.json()), {"code", "message", "request_id"})
                connection.assert_not_called()

    def test_missing_or_invalid_fields_do_not_reach_database(self):
        for body in ({"username": "student01"}, {"password": "test-pass-123"},
                     {"username": " ", "password": "test-pass-123"},
                     {"username": "student01", "password": "short"}):
            with self.subTest(body=body), patch.object(auth, "connection") as connection:
                response = self.client.post("/api/v1/auth/register", json=body)
                self.assertEqual(response.status_code, 422, response.text)
                connection.assert_not_called()
