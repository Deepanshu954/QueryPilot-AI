"""Who may do what, and what is kept in the visitor's cookie."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import access


class TestCookie(unittest.TestCase):
    def setUp(self):
        self.seal = access.Seal(b"a secret for the tests")

    def test_a_session_comes_back_as_it_was(self):
        session = access.Session(databases=[{"name": "Shop", "kind": "MySQL", "address": "mysql://root:Secret99@h/shop"}])
        text = self.seal.close(session)
        self.assertNotIn("Secret99", text)
        self.assertEqual(self.seal.open(text), session)

    def test_a_changed_or_foreign_cookie_is_a_new_visitor(self):
        text = self.seal.close(access.Session(login="x"))
        for bad in (text[:-4] + "AAAA", "nonsense", "", None, access.Seal(b"another").close(access.Session(login="x"))):
            opened = self.seal.open(bad)
            self.assertEqual((opened.login, opened.databases), (None, []))

    def test_visitors_have_different_numbers(self):
        self.assertNotEqual(self.seal.open(None).id, self.seal.open(None).id)

    def test_the_secret_comes_from_the_settings(self):
        with patch.dict(os.environ, {"SESSION_SECRET": "one"}):
            text = access.seal_from_settings().close(access.Session(login="me"))
            self.assertEqual(access.seal_from_settings().open(text).login, "me")

    def test_without_a_setting_a_secret_is_made_once_and_only_for_the_owner(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ), patch.object(access, "SECRET_FILE", Path(folder) / "secret"):
            os.environ.pop("SESSION_SECRET", None)
            text = access.seal_from_settings().close(access.Session(login="me"))
            self.assertEqual(access.seal_from_settings().open(text).login, "me")
            self.assertEqual(oct((Path(folder) / "secret").stat().st_mode & 0o777), "0o600")


    def test_servers_that_cannot_write_agree_on_a_secret(self):
        # On Vercel, the next request may reach another machine. It has the same settings, but no common disk.
        with patch.dict(os.environ, {"GEMINI_API_KEY": "a-long-key"}), patch.object(access, "SECRET_FILE", Path("/proc/nowhere/secret")):
            os.environ.pop("SESSION_SECRET", None)
            text = access.seal_from_settings().close(access.Session(login="me"))
            with patch.object(access, "_fallback_secret", "another machine"):
                self.assertEqual(access.seal_from_settings().open(text).login, "me")
                with patch.dict(os.environ, {"GEMINI_API_KEY": "a-different-key"}):
                    self.assertIsNone(access.seal_from_settings().open(text).login)


class TestLocal(unittest.TestCase):
    def test_only_a_direct_visit_from_this_computer_is_local(self):
        here = {"host": "localhost:8000"}
        self.assertTrue(access.is_local("127.0.0.1", here))
        self.assertTrue(access.is_local("::1", {"host": "[::1]:8000"}))
        self.assertTrue(access.is_local("127.0.0.1", {**here, "origin": "http://localhost:5173"}))
        for client, headers in (
            ("192.168.1.5", here),
            ("127.0.0.1", {"host": "example.com"}),  # a proxy, or a page that points its own name to this computer
            ("127.0.0.1", {**here, "x-forwarded-for": "1.2.3.4"}),
            ("127.0.0.1", {**here, "origin": "https://example.com"}),
            ("127.0.0.1", {}),
            (None, here),
        ):
            self.assertFalse(access.is_local(client, headers), (client, headers))


class TestLimit(unittest.TestCase):
    def test_a_limit_counts_per_visitor_and_forgets_after_a_while(self):
        limit = access.Limit(seconds=60)
        self.assertEqual([limit.allow("a", 2, now=t) for t in (0, 1, 2)], [True, True, False])
        self.assertTrue(limit.allow("b", 2, now=2))
        self.assertTrue(limit.allow("a", 2, now=61))

    def test_old_visitors_do_not_fill_the_memory(self):
        limit = access.Limit(seconds=60)
        for i in range(5000):
            limit.allow(str(i), 2, now=i)
        self.assertLess(len(limit._times), 2000)


if __name__ == "__main__":
    unittest.main()
