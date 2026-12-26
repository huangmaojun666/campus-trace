import csv
import io
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from pathlib import Path
from tests.environment import environment

from fastapi.testclient import TestClient

from backend import main
from backend import experiments as experiments_api
from experiments import core
from experiments import plots
from experiments import scoring
from experiments.core import ChainUnavailable, InvalidConfig, run_trial
from experiments.scoring import result_columns
from tests.isolation import isolated, sign_in

V1 = "/api/v1"


class Experiments(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated())
        self.enterContext(environment(LLM_API_KEY="", QA_ADAPTIVE="0", EMBEDDING_BASE_URL=""))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(experiments_api.store, "ROOT", self.folder))
        offline = core.rag.generate
        async def fake_generate(question, sources, settings=None):
            if settings:
                self.assertEqual(settings.model, "mock-local")
            return await offline(question, sources)
        self.enterContext(patch.object(core.rag, "generate", fake_generate))
        self.enterContext(patch.object(core.rag, "complete", side_effect=AssertionError("network disabled")))
        with experiments_api._LOCK:
            experiments_api._RUNS.clear()
        self.c = self.enterContext(TestClient(main.app))
        self.admin = sign_in(self.c, "admin")
        self.student = sign_in(self.c, "student")
        self.call("PUT", "/model-settings", json=dict(model="mock-local", base_url="http://localhost/v1", api_key="test-secret-key"))

    def call(self, method, path, status=200, headers=None, **kwargs):
        response = self.c.request(method, V1 + path, headers=self.admin if headers is None else headers, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        if status >= 400:
            data = response.json()
            self.assertEqual(set(data), {"code", "message", "request_id"})
            self.assertEqual(data["request_id"], response.headers["X-Request-ID"])
        return response

    def start(self, **overrides):
        body = {
            "dataset_id": "campus-v1",
            "scenes": ["normal"],
            "groups": ["plain", "central"],
            "repeats": 1,
            "top_k": 3,
            "seed": 42,
        }
        body.update(overrides)
        return self.call("POST", "/experiments", 202, json=body).json()

    def wait(self, run_id, timeout=60):
        deadline = time.time() + timeout
        while time.time() < deadline:
            result = self.call("GET", f"/experiments/{run_id}").json()
            if result["run"]["status"] in {"succeeded", "failed"}:
                return result
            time.sleep(0.05)
        self.fail(f"实验 {run_id} 超时未结束")

    def test_permissions_and_validation(self):
        self.call("GET", "/experiments", 401, headers={})
        self.call("POST", "/experiments", 401, headers={}, json={})
        self.call("GET", "/experiments", 403, headers=self.student)
        self.call("POST", "/experiments", 403, headers=self.student, json={})

        valid = {
            "dataset_id": "campus-v1",
            "scenes": ["normal"],
            "groups": ["plain"],
            "repeats": 1,
            "top_k": 3,
            "seed": 42,
        }
        self.call("POST", "/experiments", 404, json={**valid, "dataset_id": "missing"})
        self.call("POST", "/experiments", 422, json={**valid, "extra": 1})
        self.call("POST", "/experiments", 422, json={**valid, "scenes": ["normal", "normal"]})
        self.call("POST", "/experiments", 422, json={**valid, "scenes": []})
        self.call("POST", "/experiments", 422, json={**valid, "groups": ["chain", "chain"]})
        self.call("POST", "/experiments", 422, json={**valid, "groups": []})
        self.call("POST", "/experiments", 422, json={**valid, "scenes": ["bogus"]})
        self.call("POST", "/experiments", 422, json={**valid, "repeats": 0})
        self.call("POST", "/experiments", 422, json={**valid, "repeats": 11})
        self.call("POST", "/experiments", 422, json={**valid, "top_k": 0})
        self.call("POST", "/experiments", 422, json={**valid, "top_k": 11})
        self.call("POST", "/experiments", 422, json={**valid, "seed": "abc"})
        self.call("POST", "/experiments", 422, json={**valid, "warmup": -1})
        self.call("POST", "/experiments", 422, json={**valid, "warmup": 11})
        self.call("POST", "/experiments", 422, json={**valid, "timeout_ms": -1})
        self.call("POST", "/experiments", 422, json={**valid, "timeout_ms": 600001})
        self.assertEqual(self.call("GET", "/experiments").json()["total"], 0)

    def test_trust_archive(self):
        config = dict(dataset_id="campus-v2", scenes=list(scoring.SCENES), groups=list(scoring.GROUPS),
                      repeats=3, top_k=3, seed=42)
        self.assertEqual(core.trial_total(config), 432)
        config.update(groups=["central"], scenes=["file_trust", "chunk_trust"], repeats=1)
        check = self.call("POST", "/experiments/preflight", json=config).json()
        self.assertEqual(check["model"], "mock-local")
        run = self.start(**config)
        result = self.wait(run["id"])
        self.assertEqual(result["run"]["status"], "succeeded", result)
        self.assertEqual(len(result["samples"]), 12)
        for sample in result["samples"]:
            self.assertFalse(sample["correct"])
            self.assertFalse(sample["error"])
            self.assertEqual(sample["checked_bad"], 1)
            self.assertEqual(sample["detected_bad"], 0)
        folder = self.folder / run["id"]
        for path in folder.iterdir():
            self.assertNotIn("test-secret-key", path.read_text(encoding="utf8"))
        self.assertTrue((folder / "report.md").exists())
        self.assertIn("mock-local", (folder / "results.csv").read_text(encoding="utf8"))
        experiments_api._RUNS.clear()
        experiments_api._restore()
        self.assertEqual(self.wait(run["id"]), result)
        self.call("GET", "/experiments/" + run["id"] + "/export")
        self.call("DELETE", "/model-settings")
        self.call("POST", "/experiments", 422, json=config)

    def test_independent_snapshot_detects_untrusted_reference(self):
        # Snapshot fixture only. No on-chain writes and no model requests.
        from backend.checks import verify_version
        from backend.retrieval import local_check
        cases = core.dataset_cases("campus-v2")
        with core._temporary_schema() as schema, core._work_connection(schema) as db:
            ledger = core.LocalLedger(db)
            for scene, reason in (("file_trust", "file_mismatch"), ("chunk_trust", "chunk_mismatch")):
                case = next(c for c in cases if c["scene"] == scene)
                core._reset_dataset(db)
                core._seed_dataset(db, ledger, cases)
                snapshot = ledger.read(case["doc_id"], 1)
                core._apply_scene(db, ledger, case)
                row = next(r for r in core.versions(db, [core.KB_ID]) if r["id"] == case["doc_id"])
                self.assertTrue(local_check(db, row)["eligible"])
                with patch.object(ledger, "read", return_value=snapshot):
                    check = verify_version(row, ledger)
                    self.assertFalse(check["eligible"])
                    self.assertIn(reason, check["reasons"])

    def test_recover_interruption(self):
        config = dict(dataset_id="campus-v2", scenes=["normal"], groups=["plain"], repeats=1, top_k=3, seed=42)
        with patch.object(experiments_api, "Thread"):
            run = self.start(**config)
        experiments_api._RUNS.clear()
        experiments_api._restore()
        result = self.wait(run["id"])
        self.assertEqual(result["run"]["status"], "failed")
        self.assertIn("中断", result["run"]["error"])
        self.call("GET", "/experiments/" + run["id"] + "/export", 409)
        self.call("DELETE", "/model-settings")
        with environment(LLM_BASE_URL="http://localhost/v1", LLM_MODEL="server-test", LLM_API_KEY="fake"):
            info = self.call("POST", "/experiments/preflight", json=config).json()
            self.assertEqual(info["model"], "server-test")

    def test_core_trial_behavior(self):
        config = {
            "dataset_id": "campus-v1",
            "scenes": ["normal", "file", "chunk", "version", "pending", "unknown"],
            "groups": ["plain", "central"],
            "repeats": 1,
            "top_k": 3,
            "seed": 42,
        }
        result = run_trial(config, per_scene=1)
        self.assertEqual(result["total"], 12)
        self.assertEqual(len(result["rows"]), 12)
        self.assertEqual(len(result["samples"]), 12)
        rows = {(row["case_id"], row["group"]): row for row in result["rows"]}
        for row in result["rows"]:
            self.assertEqual(row["error"], "")
            self.assertEqual(row["ledger"], "local")
            self.assertEqual(row["tx_hash"], "")
            self.assertEqual(row["model"], "offline-extractive")

        self.assertTrue(rows[("N01", "plain")]["correct"])
        self.assertTrue(rows[("N01", "central")]["correct"])
        self.assertEqual(rows[("N01", "plain")]["verify_ms"], 0.0)
        self.assertGreater(rows[("N01", "central")]["verify_ms"], 0)

        for case_id in ("F01", "C01"):
            plain, central = rows[(case_id, "plain")], rows[(case_id, "central")]
            self.assertFalse(plain["correct"])
            self.assertGreaterEqual(plain["invalid_citations"], 1)
            self.assertTrue(central["correct"])
            self.assertTrue(central["refused"])
            self.assertEqual(central["citation_count"], 0)
            self.assertEqual(central["checked_bad"], 1)
            self.assertEqual(central["detected_bad"], 1)
            self.assertEqual(plain["checked_bad"], 0)
            self.assertEqual(plain["detected_bad"], 0)

        plain_version, central_version = rows[("V01", "plain")], rows[("V01", "central")]
        self.assertFalse(plain_version["correct"])
        self.assertTrue(central_version["correct"])
        self.assertEqual({c["v"] for c in central_version["citations"]}, {2})

        plain_pending, central_pending = rows[("P01", "plain")], rows[("P01", "central")]
        self.assertFalse(plain_pending["correct"])
        self.assertTrue(central_pending["correct"])
        self.assertEqual({c["v"] for c in central_pending["citations"]}, {1})

        for group in ("plain", "central"):
            unknown = rows[("U01", group)]
            self.assertTrue(unknown["correct"])
            self.assertTrue(unknown["refused"])
            self.assertEqual(unknown["mode"], "refused")
            self.assertEqual(unknown["retrieved"], 0)
            self.assertEqual(unknown["citations"], [])
        self.assertEqual(rows[("N01", "plain")]["mode"], "extract")
        self.assertEqual(rows[("N01", "plain")]["encoder"], [])
        self.assertTrue(rows[("N01", "central")]["checks"])
        self.assertTrue(rows[("N01", "central")]["candidates"])

        with self.assertRaises(ChainUnavailable):
            run_trial({**config, "groups": ["chain"]}, per_scene=1)

    def test_formal_protocol_warmup_and_paired(self):
        config = {
            "dataset_id": "campus-v1",
            "scenes": ["normal"],
            "groups": ["plain", "central"],
            "repeats": 2,
            "top_k": 3,
            "seed": 42,
            "warmup": 1,
            "timeout_ms": 30000,
        }
        result = run_trial(config, per_scene=1)
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["completed"], 4)
        self.assertEqual(result["warmup_completed"], 2)
        self.assertEqual(result["warmup_errors"], 0)
        self.assertEqual(len(result["rows"]), 4)
        self.assertEqual(
            {(row["repeat"], row["group"]) for row in result["rows"]},
            {(1, "plain"), (1, "central"), (2, "plain"), (2, "central")},
        )
        paired = result["paired"]
        self.assertEqual(len(paired), 1)
        self.assertEqual(
            (paired[0]["base_group"], paired[0]["treatment_group"], paired[0]["pairs"]),
            ("plain", "central", 2),
        )
        self.assertIsNotNone(paired[0]["mean_diff_ms"])

        with self.assertRaises(InvalidConfig):
            core.normalize_config({**config, "warmup": 11})
        with self.assertRaises(InvalidConfig):
            core.normalize_config({**config, "timeout_ms": -1})

    def test_csv_roundtrip(self):
        config = {
            "dataset_id": "campus-v1",
            "scenes": ["normal"],
            "groups": ["plain"],
            "repeats": 1,
            "top_k": 3,
            "seed": 42,
            "warmup": 0,
            "timeout_ms": 30000,
        }
        result = run_trial(config, per_scene=1)
        self.assertEqual(len(result["rows"]), 1)
        row = result["rows"][0]
        self.assertFalse(row["timeout"])
        self.assertEqual(result["metrics"][0]["evaluated"], 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.csv"
            path.write_text(scoring.format_csv(result["rows"]), encoding="utf-8", newline="")
            parsed = scoring.parse_results_csv(path)
        self.assertEqual(len(parsed), 1)
        self.assertFalse(parsed[0]["timeout"])
        self.assertEqual(parsed[0]["error"], row["error"])
        self.assertIsInstance(parsed[0]["candidates"], list)
        self.assertIsInstance(parsed[0]["checks"], list)
        self.assertIsInstance(parsed[0]["encoder"], list)
        self.assertEqual(len(result_columns()), 32)
        self.assertTrue(result_columns()[-5:] == ["mode", "encoder", "checks", "candidates", "timeout"])

    def test_e01_e03_e04_and_isolation(self):
        with main.connection() as db:
            docs_before = db.execute("SELECT count(*) AS n FROM docs").fetchone()["n"]
            schemas_before = {
                row["schema_name"]
                for row in db.execute(
                    "SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE 'exp_%'"
                ).fetchall()
            }

        run = self.start()
        self.assertEqual(run["status"], "queued")
        self.assertEqual(run["completed"], 0)
        self.assertEqual(run["total"], 12)
        self.assertTrue(run["created_at"].endswith("Z"))
        self.assertNotIn("error", run)

        result = self.wait(run["id"])
        self.assertEqual(result["run"]["status"], "succeeded")
        self.assertEqual(result["run"]["completed"], 12)
        self.assertEqual(result["run"]["total"], 12)
        self.assertEqual(len(result["metrics"]), 2)
        self.assertEqual({(m["group"], m["scene"]) for m in result["metrics"]}, {("plain", "normal"), ("central", "normal")})
        for metric in result["metrics"]:
            self.assertEqual(metric["evaluated"], 6)
            self.assertEqual(metric["correct"], 6)
            self.assertEqual(metric["invalid_citations"], 0)
            self.assertGreater(metric["mean_ms"], 0)
            self.assertGreaterEqual(metric["p95_ms"], metric["mean_ms"])

        samples = result["samples"]
        self.assertEqual(len(samples), 12)
        n01_plain = next(s for s in samples if s["case_id"] == "N01" and s["group"] == "plain")
        n01_central = next(s for s in samples if s["case_id"] == "N01" and s["group"] == "central")
        self.assertEqual(n01_plain["expected"], "前10%")
        self.assertFalse(n01_plain["refused"])
        self.assertTrue(n01_plain["citations"])
        self.assertFalse(n01_plain["citations"][0]["verified"])
        self.assertTrue(n01_central["citations"][0]["verified"])
        self.assertEqual(n01_central["citations"][0]["ledger"], "local")
        self.assertNotIn("tx_hash", n01_central["citations"][0])
        self.assertIsInstance(n01_central["elapsed_ms"], int)

        export = self.call("GET", f"/experiments/{run['id']}/export")
        self.assertTrue(export.headers["content-type"].startswith("text/csv"))
        self.assertIn("charset=utf-8", export.headers["content-type"].lower())
        self.assertIn("attachment", export.headers["content-disposition"])
        self.assertEqual(
            export.headers["content-disposition"],
            f'attachment; filename="experiment-{run["id"]}.csv"',
        )
        reader = list(csv.reader(io.StringIO(export.text)))
        self.assertEqual(reader[0], result_columns())
        self.assertEqual(len(reader), 13)
        self.assertEqual(len(reader[1]), len(result_columns()))

        page = self.call("GET", "/experiments?status=succeeded&page=1&size=1").json()
        self.assertEqual(page["total"], 1)
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual((page["page"], page["size"]), (1, 1))
        self.assertEqual(self.call("GET", "/experiments?status=failed").json()["total"], 0)
        self.assertEqual(self.call("GET", "/experiments?status=bogus", 422).status_code, 422)
        self.assertEqual(self.call("GET", "/experiments?page=2&size=1").json()["items"], [])
        self.assertEqual(self.call("GET", "/experiments?status=queued&size=0", 422).status_code, 422)

        with main.connection() as db:
            docs_after = db.execute("SELECT count(*) AS n FROM docs").fetchone()["n"]
            schemas_after = {
                row["schema_name"]
                for row in db.execute(
                    "SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE 'exp_%'"
                ).fetchall()
            }
        self.assertEqual(docs_after, docs_before)
        self.assertEqual(schemas_after, schemas_before)

    def test_isolated_identity_seed(self):
        with main.connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM orgs WHERE id='experiment-org'").fetchone())
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM users WHERE id IN ('experiment-publisher','experiment-reviewer')"
                ).fetchone()
            )

        with core._temporary_schema() as schema:
            self.assertTrue(schema.startswith("exp_"))
            with core._work_connection(schema) as db:
                org = db.execute("SELECT name FROM orgs WHERE id='experiment-org'").fetchone()
                self.assertEqual(org["name"], core.ORG_NAME)
                users = {
                    row["id"]: row
                    for row in db.execute(
                        """SELECT id,username,display_name,role,org_id,enabled,password_hash
                           FROM users WHERE org_id='experiment-org'"""
                    ).fetchall()
                }
                self.assertEqual(set(users), {"experiment-publisher", "experiment-reviewer"})
                publisher = users["experiment-publisher"]
                reviewer = users["experiment-reviewer"]
                self.assertEqual(
                    (publisher["username"], publisher["display_name"], publisher["role"]),
                    (core.AUTHOR_NAME, core.AUTHOR_NAME, "publisher"),
                )
                self.assertEqual(
                    (reviewer["username"], reviewer["display_name"], reviewer["role"]),
                    (core.REVIEWER_NAME, core.REVIEWER_NAME, "reviewer"),
                )
                self.assertTrue(publisher["enabled"] and reviewer["enabled"])
                self.assertEqual(publisher["password_hash"], reviewer["password_hash"])
                self.assertNotEqual(publisher["password_hash"], core.AUTHOR_NAME)

                ledger = core.LocalLedger(db)
                core._seed_document(db, ledger, "身份隔离测试", "旧版内容。".encode(), "iso01")
                seeded = db.execute("SELECT * FROM docs WHERE id='iso01' AND v=1").fetchone()
                self.assertEqual(
                    (seeded["org_id"], seeded["author_id"]),
                    ("experiment-org", "experiment-publisher"),
                )
                self.assertEqual((seeded["org"], seeded["author"]), (core.ORG_NAME, core.AUTHOR_NAME))
                if hasattr(ledger, "identities"):
                    self.assertEqual(
                        ledger.identities(seeded, ledger.read("iso01", 1)),
                        (True, True),
                    )

                version = core._publish_next(db, ledger, "身份隔离测试", "新版内容。".encode(), "iso01")
                self.assertEqual(version, 2)
                pending = db.execute("SELECT * FROM docs WHERE id='iso01' AND v=2").fetchone()
                self.assertEqual(
                    (pending["org_id"], pending["author_id"]),
                    ("experiment-org", "experiment-publisher"),
                )
                if hasattr(ledger, "identities"):
                    self.assertEqual(
                        ledger.identities(pending, ledger.read("iso01", 2)),
                        (True, False),
                    )

        with main.connection() as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM information_schema.schemata WHERE schema_name=%s",
                    (schema,),
                ).fetchone()
            )
            self.assertIsNone(db.execute("SELECT 1 FROM orgs WHERE id='experiment-org'").fetchone())
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM users WHERE id IN ('experiment-publisher','experiment-reviewer')"
                ).fetchone()
            )

    def test_chain_failure_and_export_conflict(self):
        run = self.start(groups=["chain"])
        result = self.wait(run["id"])
        self.assertEqual(result["run"]["status"], "failed")
        self.assertIn("链", result["run"]["error"])
        self.assertEqual(result["metrics"], [])
        self.assertEqual(result["samples"], [])
        self.call("GET", f"/experiments/{run['id']}/export", 409)
        self.call("GET", "/experiments/missing", 404)
        self.call("GET", "/experiments/missing/export", 404)
        failed = self.call("GET", "/experiments?status=failed").json()
        self.assertEqual(failed["total"], 1)
        self.assertEqual(failed["items"][0]["id"], run["id"])
        self.assertIn("链", failed["items"][0]["error"])


class ChartRendering(unittest.TestCase):
    def test_labels_above_bars_and_spaced(self):
        metrics = [
            {
                "group": group,
                "scene": scene,
                "correct": 18,
                "evaluated": 18,
                "invalid_citations": 0,
                "citation_count": 18,
                "mean_ms": 1849.4,
                "p95_ms": 3512.7,
            }
            for group in ("plain", "central", "chain")
            for scene in ("normal", "file", "chunk", "version", "pending", "unknown")
        ]
        charts = plots.build_charts(metrics, ["plain", "central", "chain"])
        for name, content in charts.items():
            root = ET.fromstring(content)
            elements = list(root)
            labels = []
            for index, element in enumerate(elements):
                if not element.tag.endswith("rect"):
                    continue
                if element.attrib.get("width") == "100%" or float(element.attrib.get("y", 0)) < 120:
                    continue
                label = elements[index + 1]
                self.assertTrue(label.tag.endswith("text"), name)
                self.assertLess(float(label.attrib["y"]), float(element.attrib["y"]), name)
                labels.append((float(label.attrib["x"]), label.text or ""))
            self.assertTrue(labels, name)
            if name == "latency.svg":
                continue
            ordered = sorted(labels)
            for (x1, text1), (x2, text2) in zip(ordered, ordered[1:]):
                self.assertGreaterEqual(
                    x2 - x1,
                    max(len(text1), len(text2)) * 5.8,
                    f"{name}: {text1} 与 {text2} 标注重叠",
                )


if __name__ == "__main__":
    unittest.main()
