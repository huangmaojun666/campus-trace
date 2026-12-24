"""Export the running API contract and real isolated verification results."""
import json
from fastapi.testclient import TestClient
from backend import main
from tests.isolation import isolated
from tests.environment import environment
from tests.demo_verification import run


def export():
    docs = main.BASE / "docs"
    with environment(LLM_API_KEY="", LEDGER_MODE="local"), isolated(), TestClient(main.app) as client:
        spec = client.get("/openapi.json").json()
        assert all(path.startswith("/api/v1/") for path in spec["paths"])
        results = run(client)
    for name, data in [("openapi", spec), ("verification-examples", results)]:
        (docs / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    export()
