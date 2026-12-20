import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import accounts


class Accounts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        sender = patch("accounts.send_code")
        self.send = sender.start()
        self.addCleanup(sender.stop)
        self.fields = dict(name="Alice", email="alice@example.org", password="local test only!")
        self.alice, self.token = self.call("signup", code=self.code(), **self.fields)

    def code(self, purpose="signup", email="alice@example.org"):
        self.assertEqual(self.call("code", email=email, purpose=purpose)[0], {"sent": True})
        return self.send.call_args.args[2]

    def test_visit_aggregates_are_admin_only(self):
        now = int(accounts.time.time())
        for offset in (0, 0, 6, 7, 29, 30):
            with patch("accounts.time.time", return_value=now - 86400 * offset):
                self.assertEqual(self.call("visit")[0], {"ok": True})
        self.assertNotIn("visits", self.call("profile", self.token)[0])
        self.assertIn("error", self.call("admin", self.token)[0])
        with patch.dict(os.environ, INVESTO_ADMIN_IDS=self.alice["user"]["id"]):
            report = self.call("admin", self.token)[0]
            self.assertEqual(report["visits"], {"today": 2, "week": 3, "month": 5, "total": 6})
            self.assertEqual(len(report["activity"]), 1)

    def test_reset(self):
        code = self.code("reset")
        fields = dict(self.fields, password="a different password", code=code)
        self.assertIn("error", self.call("reset", **dict(fields, code="invalid"))[0])
        self.assertEqual(self.call("reset", **fields)[0], {"reset": True})
        self.assertIsNone(self.call("profile", self.token)[0]["user"])
        self.assertIn("error", self.call("reset", **fields)[0])
        self.assertIn("error", self.call("login", **self.fields)[0])
        self.assertTrue(self.call("login", **fields)[1])

    def test_code_scope_expiration_and_limits(self):
        fields = dict(self.fields, email="new@example.org")
        code = self.code(email=fields["email"])
        self.assertIn("error", self.call("signup", **fields)[0])
        self.assertIn("error", self.call("reset", code=code, **fields)[0])
        self.assertIn("error", self.call("signup", code=code, **dict(fields,email="b@example.org"))[0])
        self.assertNotIn(code.encode(), (self.folder / "accounts.sqlite3").read_bytes())
        with patch("accounts.time.time", return_value=10**10):
            self.assertIn("error", self.call("signup", code=code, **fields)[0])

    def test_delivery_limits(self):
        self.code("reset")
        self.code("reset")
        self.assertIn("error", self.call("code", email=self.fields["email"], purpose="reset")[0])

    def test_legacy_account_requires_verification(self):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.folder / "accounts.sqlite3")) as db:
            db.execute("DELETE FROM verified")
            db.commit()
        self.assertIsNone(self.call("profile", self.token)[0]["user"])
        self.assertIn("Forgot password", self.call("login", **self.fields)[0]["error"])
        self.assertTrue(self.call("reset", code=self.code("reset"), **self.fields)[0]["reset"])
        self.assertIsNone(self.call("profile", self.token)[0]["user"])
        self.assertTrue(self.call("login", **self.fields)[1])

    def test_delivery_failure(self):
        self.send.side_effect = ValueError("Delivery failed")
        self.assertIn("error", self.call("code", email=self.fields["email"], purpose="reset")[0])
        code = self.send.call_args.args[2]
        self.assertIn("error", self.call("reset", code=code, **self.fields)[0])

    def test_storage_guard(self):
        with patch.dict(os.environ, RENDER="true"), patch("os.path.ismount", return_value=False):
            self.assertIn("disk", self.call("profile", self.token)[0]["error"])

    def call(self, action, token="", **fields):
        return accounts.dispatch(self.folder, token, dict(action=action, **fields), "localhost")

    def test_history_and_admin(self):
        bob, other = self.call("signup", code=self.code(email="bob@example.org"), **dict(self.fields, name="Bob", email="bob@example.org"))
        self.call("track", self.token, event="Growth Stocks")
        profile, _ = self.call("profile", other, uid=self.alice["user"]["id"])
        self.assertEqual(profile, bob)
        self.assertIn("error", self.call("admin", other, admin="true")[0])
        with patch.dict(os.environ, INVESTO_ADMIN_IDS=self.alice["user"]["id"]):
            dashboard, _ = self.call("admin", self.token)
            self.assertEqual(dashboard["total"], 2)
            self.assertEqual(dashboard["activity"][0]["event"], "Growth Stocks")
            self.assertIn("error", self.call("admin", other)[0])
        self.assertIn("error", self.call("admin", self.token)[0])
        self.assertIn("error", self.call("track", other, event="arbitrary text")[0])

    def test_sessions(self):
        self.assertIn("error", self.call("signup", code=self.code(), **self.fields)[0])
        self.call("edit", self.token, name="Alice B")
        self.call("logout", self.token)
        self.assertIsNone(self.call("profile", self.token)[0]["user"])
        self.assertIn("error", self.call("login", **dict(self.fields, password="wrong password"))[0])
        profile, token = self.call("login", **self.fields)
        self.assertEqual(profile["user"]["name"], "Alice B")
        self.assertNotEqual(token, self.token)
        with patch("accounts.time.time", return_value=10**10):
            self.assertIsNone(self.call("profile", token)[0]["user"])
        raw = (self.folder / "accounts.sqlite3").read_bytes()
        self.assertNotIn(token.encode(), raw)
        self.assertNotIn(self.fields["password"].encode(), raw)

    def test_limits(self):
        for i in range(102):
            self.call("track", self.token, event="Refresh")
        self.assertEqual(len(self.call("profile", self.token)[0]["activity"]), 100)
        for i in range(8):
            self.call("login", **dict(self.fields, password="wrong password"))
        self.assertIn("Too many", self.call("login", **self.fields)[0]["error"])

    def test_http(self):
        start = Mock()
        body = json.dumps(dict(action="login", **self.fields)).encode()
        env = {"REQUEST_METHOD": "POST", "CONTENT_LENGTH": str(len(body)),
               "wsgi.input": io.BytesIO(body), "wsgi.url_scheme": "https"}
        accounts.api(self.folder, env, start)
        self.assertIn("403", start.call_args.args[0])
        result = accounts.api(self.folder, dict(env, HTTP_X_INVESTO="1"), start)
        cookie = dict(start.call_args.args[1])["Set-Cookie"]
        for flag in ("HttpOnly", "SameSite=Strict", "Secure", "__Host-"):
            self.assertIn(flag, cookie)
        self.assertEqual(json.loads(result[0])["user"], self.alice["user"])
