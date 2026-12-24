"""Who may do what, and what is kept in the visitor's cookie."""

import tempfile
import unittest
from pathlib import Path

from backend.core.data import SavedDatabase
from backend.settings import Settings
from backend.web.access import AccessPolicy
from backend.web.cookies import Seal, Session
from backend.web.limits import Limit


class TestCookie(unittest.TestCase):
    def setUp(self):
        self.seal = Seal(b"a secret for the tests")

    def test_a_session_comes_back_as_it_was(self):
        session = Session(databases=[SavedDatabase("Shop", "MySQL", "mysql://root:Secret99@h/shop")])
        text = self.seal.close(session)
        self.assertNotIn("Secret99", text)
        self.assertEqual(self.seal.open(text), session)

    def test_a_changed_or_foreign_cookie_is_a_new_visitor(self):
        text = self.seal.close(Session(login="x"))
        for bad in (text[:-4] + "AAAA", "nonsense", "", None, Seal(b"another").close(Session(login="x"))):
            opened = self.seal.open(bad)
            self.assertEqual((opened.login, opened.databases), (None, []))

    def test_visitors_have_different_numbers(self):
        self.assertNotEqual(self.seal.open(None).id, self.seal.open(None).id)


class TestSecret(unittest.TestCase):
    def mark(self, settings, file):
        return Seal.from_settings(settings, file).mark("x")

    def test_it_comes_from_the_settings(self):
        self.assertEqual(self.mark(Settings(session_secret="one"), Path("/a")), self.mark(Settings(session_secret="one"), Path("/b")))
        self.assertNotEqual(self.mark(Settings(session_secret="one"), Path("/a")), self.mark(Settings(session_secret="two"), Path("/a")))

    def test_without_a_setting_one_is_made_once_and_only_for_the_owner(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "secret"
            self.assertEqual(self.mark(Settings(), file), self.mark(Settings(), file))
            self.assertEqual(oct(file.stat().st_mode & 0o777), "0o600")

    def test_servers_that_cannot_write_agree_on_a_secret(self):
        # On Vercel, the next request may reach another machine. It has the same settings, but no common disk.
        nowhere = Path("/proc/nowhere/secret")
        self.assertEqual(self.mark(Settings(gemini_key="a-long-key"), nowhere), self.mark(Settings(gemini_key="a-long-key"), nowhere))
        self.assertNotEqual(self.mark(Settings(gemini_key="a-long-key"), nowhere), self.mark(Settings(gemini_key="another"), nowhere))


class TestLocal(unittest.TestCase):
    def test_only_a_direct_visit_from_this_computer_is_local(self):
        policy = AccessPolicy(Settings(), Seal(b"x"))
        here = {"host": "localhost:8000"}
        self.assertTrue(policy.is_local("127.0.0.1", here))
        self.assertTrue(policy.is_local("::1", {"host": "[::1]:8000"}))
        self.assertTrue(policy.is_local("127.0.0.1", {**here, "origin": "http://localhost:5173"}))
        for client, headers in (
            ("192.168.1.5", here),
            ("127.0.0.1", {"host": "example.com"}),  # a proxy, or a page that points its own name to this computer
            ("127.0.0.1", {**here, "x-forwarded-for": "1.2.3.4"}),
            ("127.0.0.1", {**here, "origin": "https://example.com"}),
            ("127.0.0.1", {}),
            (None, here),
        ):
            self.assertFalse(policy.is_local(client, headers), (client, headers))

    def test_a_visitor_cannot_invent_an_address(self):
        headers = {"x-forwarded-for": "9.9.9.9", "x-vercel-forwarded-for": "1.2.3.4"}
        self.assertEqual(AccessPolicy(Settings(), Seal(b"x")).address("5.5.5.5", headers), "5.5.5.5")
        self.assertEqual(AccessPolicy(Settings(on_vercel=True), Seal(b"x")).address("5.5.5.5", headers), "1.2.3.4")


class TestLimit(unittest.TestCase):
    def test_a_limit_counts_per_visitor_and_forgets_after_a_while(self):
        limit = Limit(most=2, seconds=60)
        self.assertEqual([limit.allow("a", now=t) for t in (0, 1, 2)], [True, True, False])
        self.assertTrue(limit.allow("b", now=2))
        self.assertTrue(limit.allow("a", now=61))

    def test_old_visitors_do_not_fill_the_memory(self):
        limit = Limit(most=2, seconds=60)
        for i in range(5000):
            limit.allow(str(i), now=i)
        self.assertLess(len(limit._times), 2000)


if __name__ == "__main__":
    unittest.main()
