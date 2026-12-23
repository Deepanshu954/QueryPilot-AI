"""What happens when the AI is busy, out of quota or not set up."""

import os
import unittest
from unittest.mock import patch

from backend import ai
from backend.tests.helpers import FakeGemini


class TestAi(unittest.TestCase):
    def ask(self, answers, **settings):
        fake = FakeGemini(answers)
        self.addCleanup(fake.close)
        with patch.dict(os.environ, {**fake.settings, **settings}, clear=False), patch.object(ai, "PAUSES", (0.01, 0.02)):
            for name in ("GROQ_API_KEY", "GEMINI_MODEL", "LLM_PROVIDER"):
                if name not in settings:
                    os.environ.pop(name, None)
            model = ai.Ai()
            try:
                return model.ask("hello"), fake
            except ai.AiProblem as problem:
                return problem, fake

    def test_a_reply_is_plain_text(self):
        self.assertEqual(self.ask([(200, "SELECT 1")])[0], "SELECT 1")

    def test_a_busy_model_is_asked_again(self):
        reply, fake = self.ask([(503, "overloaded"), (200, "fine")])
        self.assertEqual((reply, len(fake.models), len(set(fake.models))), ("fine", 2, 1))

    def test_a_model_without_quota_is_replaced(self):
        reply, fake = self.ask([(429, "quota"), (200, "fine")])
        self.assertEqual((reply, len(set(fake.models))), ("fine", 2))

    def test_a_model_that_stays_busy_is_replaced(self):
        reply, fake = self.ask([(503, "x"), (503, "x"), (503, "x"), (200, "fine")])
        self.assertEqual(reply, "fine")
        self.assertEqual(len(set(fake.models)), 2)

    def test_groq_is_the_reserve(self):
        with patch.object(ai.Ai, "_ask_groq", return_value="from groq") as groq:
            reply, _ = self.ask([(503, "x")], GROQ_API_KEY="test")
        self.assertEqual((reply, groq.call_count), ("from groq", 1))

    def test_when_nobody_answers_the_message_is_for_people(self):
        problem, fake = self.ask([(503, "The model is overloaded {'error': 1}")])
        self.assertIsInstance(problem, ai.AiProblem)
        self.assertIn("busy", str(problem))
        self.assertNotIn("{", str(problem))
        self.assertLessEqual(len(fake.models), 8)

    def test_a_wrong_key_is_not_tried_again(self):
        problem, fake = self.ask([(400, "API key not valid. Please pass a valid API key.")])
        self.assertIn("key", str(problem))
        self.assertEqual(len(fake.models), 1)

    def test_no_key_is_explained(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ai.AiProblem, "GEMINI_API_KEY"):
                ai.Ai().ask("hello")

    def test_a_model_that_worked_is_used_first_next_time(self):
        fake = FakeGemini([(429, "quota"), (200, "one"), (200, "two")])
        self.addCleanup(fake.close)
        with patch.dict(os.environ, fake.settings):
            model = ai.Ai()
            model.ask("a")
            model.ask("b")
        self.assertEqual(fake.models[1], fake.models[2])


if __name__ == "__main__":
    unittest.main()
