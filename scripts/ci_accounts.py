"""Provision actual accounts only inside the disposable CI compose project."""
import json
import os
import secrets
from pathlib import Path
from urllib.request import Request, urlopen


def post(route, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request("http://127.0.0.1:8080/api/v1/" + route, json.dumps(body).encode(), headers)
    with urlopen(request, timeout=15) as response:
        return json.load(response)


if __name__ == "__main__":
    if os.getenv("GITHUB_ACTIONS") != "true":
        raise SystemExit("Only for the ephemeral CI database")
    accounts = {"admin": os.environ["INITIAL_ADMIN_PASSWORD"]}
    token = post("auth/login", dict(username="admin", password=accounts["admin"]))["access_token"]
    try:
        for role in ("student", "publisher", "reviewer"):
            accounts[role] = secrets.token_urlsafe(20)
            post("users", dict(username=role, display_name=role, role=role,
                 org_id="student-office", password=accounts[role]), token)
        with Path("runtime/full/accounts.json").open("x", encoding="utf8") as out:
            json.dump(accounts, out)
    finally:
        post("auth/logout", {}, token)
