"""Rate limits, input validation and the demo script, against a copy of the DB."""
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import agent, auth, employees, users
from app.security import governance

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "ChangeMe123!"


class ApiGuardCases(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / "test.db"
        shutil.copy2(ROOT / "agentic_hr.db", db)
        env = patch.dict(os.environ, {
            "SQLITE_PATH": str(db), "AI_REQUESTS_PER_MINUTE": "3", "LOGIN_FAILURES_PER_MINUTE": "3",
        })
        env.start()
        self.addCleanup(env.stop)
        governance._RATE_HITS.clear()
        self.addCleanup(governance._RATE_HITS.clear)
        app = FastAPI()
        for module in (agent, auth, employees, users):
            app.include_router(module.router)
        self.client = TestClient(app)

    def login(self, username, password=PASSWORD):
        return self.client.post("/auth/login", json={"username": username, "password": password})

    def headers(self, username):
        return {"Authorization": "Bearer " + self.login(username).json()["access_token"]}

    def test_agent_queries_are_limited_per_user(self):
        rana, mona = self.headers("EMP-0002"), self.headers("EMP-0001")
        with patch.object(agent, "OrchestratorAgent") as orchestrator:
            orchestrator.return_value.run.return_value = {"status": "PASS"}
            ask = lambda h: self.client.post("/agent/query", json={"query": "hi"}, headers=h).status_code
            self.assertEqual([ask(rana) for _ in range(4)], [200, 200, 200, 429])
            self.assertEqual(ask(mona), 200)
            self.assertEqual(orchestrator.return_value.run.call_count, 4)

    def test_repeated_failed_logins_are_limited(self):
        codes = [self.login("EMP-0002", "wrong").status_code for _ in range(4)]
        self.assertEqual(codes, [401, 401, 401, 429])
        self.assertEqual(self.login("EMP-0002").status_code, 429)
        self.assertEqual(self.login("EMP-0001").status_code, 200)

    def test_successful_logins_are_not_limited(self):
        self.assertEqual({self.login("EMP-0002").status_code for _ in range(6)}, {200})

    def test_profile_update_rejects_invalid_contact_details(self):
        rana = self.headers("EMP-0002")
        update = lambda body: self.client.patch("/employees/EMP-0002", json=body, headers=rana).status_code
        self.assertEqual(update({"email": "not-an-email"}), 422)
        self.assertEqual(update({"mobile": "abc"}), 422)
        self.assertEqual(update({"email": "rana@example.com", "mobile": "0551234567"}), 200)

    def test_unknown_role_is_a_validation_error(self):
        admin = self.headers("EMP-0048")
        response = self.client.patch("/users/USR00500", json={"role": "superuser"}, headers=admin)
        self.assertEqual(response.status_code, 422)


class DemoScenarioCases(unittest.TestCase):
    def test_leave_balance_in_the_script_matches_the_demo_database(self):
        script = (ROOT / "DEMO_SCENARIO.md").read_text(encoding="utf-8")
        stated = re.search(r"Expected: (\d+) remaining of (\d+) \((\d+) used\)", script)
        conn = sqlite3.connect(ROOT / "agentic_hr.db")
        try:
            row = conn.execute(
                "SELECT annual_remaining, annual_entitlement, annual_used FROM leave_balances "
                "WHERE employee_id = 'EMP-0002'").fetchone()
        finally:
            conn.close()
        self.assertEqual(tuple(map(float, stated.groups())), row)


if __name__ == "__main__":
    unittest.main()
