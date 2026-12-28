"""What happens when the AI is busy, out of quota or not set up."""

import os
import unittest
from unittest.mock import patch

from backend.adapters.ai.chain import FirstToAnswer, Patient
from backend.adapters.ai.factory import language_model
from backend.adapters.ai.models import GeminiModel, problem_from
from backend.core.ports import LanguageModel
from backend.core.problems import AiProblem
from backend.settings import Settings
from backend.tests.helpers import FakeGemini


class Scripted(LanguageModel):
    """Answers with one text after the other. A word such as "busy" stands for that kind of problem."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), 0

    def ask(self, prompt):
        reply = self.replies[min(self.asked, len(self.replies) - 1)]
        self.asked += 1
        if reply in ("busy", "slow", "quota", "key", "other"):
            raise AiProblem("x", reply)
        return reply


class TestPatience(unittest.TestCase):
    def test_a_busy_model_is_asked_again(self):
        model, waited = Scripted("busy", "busy", "fine"), []
        self.assertEqual(Patient(model, sleep=waited.append).ask("hello"), "fine")
        self.assertEqual(waited, [1.0, 2.0])

    def test_after_three_times_it_gives_up(self):
        model = Scripted("busy")
        with self.assertRaises(AiProblem):
            Patient(model, sleep=lambda _: None).ask("hello")
        self.assertEqual(model.asked, 3)

    def test_other_problems_do_not_go_away_by_waiting(self):
        for kind in ("slow", "quota", "key", "other"):  # who was silent for 20 seconds will be silent again
            model = Scripted(kind)
            with self.assertRaises(AiProblem):
                Patient(model, sleep=lambda _: self.fail("waited")).ask("hello")
            self.assertEqual(model.asked, 1)


class TestChain(unittest.TestCase):
    def test_the_next_one_steps_in(self):
        first, second = Scripted("quota"), Scripted("fine")
        self.assertEqual(FirstToAnswer([first, second]).ask("hello"), "fine")

    def test_the_one_that_worked_is_asked_first_the_next_time(self):
        first, second = Scripted("quota"), Scripted("one", "two")
        chain = FirstToAnswer([first, second])
        self.assertEqual([chain.ask("a"), chain.ask("b")], ["one", "two"])
        self.assertEqual(first.asked, 1)

    def test_the_favourite_gets_another_chance_after_a_minute(self):
        """A limit per minute is over by then, and the first model is the quickest. Even when questions never stop coming."""
        now = [0.0]
        favourite, reserve = Scripted("quota", "back again"), Scripted("yes")
        chain = FirstToAnswer([favourite, reserve], clock=lambda: now[0])
        answers = []
        for now[0] in (0, 20, 40, 59, 61, 62):
            answers.append(chain.ask("?"))
        self.assertEqual(answers, ["yes", "yes", "yes", "yes", "back again", "back again"])
        self.assertEqual((favourite.asked, reserve.asked), (3, 4))

    def test_some_problems_end_the_chain(self):
        second = Scripted("fine")
        with self.assertRaises(AiProblem) as caught:
            FirstToAnswer([Scripted("key"), second], final={"key"}).ask("hello")
        self.assertEqual((caught.exception.kind, second.asked), ("key", 0))

    def test_when_nobody_answers_the_last_problem_counts(self):
        with self.assertRaises(AiProblem) as caught:
            FirstToAnswer([Scripted("busy"), Scripted("quota")]).ask("hello")
        self.assertEqual(caught.exception.kind, "quota")

    def test_a_chain_is_a_model_too(self):
        inner = FirstToAnswer([Scripted("key"), Scripted("never asked")], final={"key"})
        self.assertEqual(FirstToAnswer([inner, Scripted("reserve")]).ask("hello"), "reserve")

    def test_it_does_not_go_on_for_ever(self):
        times = iter([0, 10, 70, 80])
        third = Scripted("fine")
        with self.assertRaises(AiProblem):
            FirstToAnswer([Scripted("busy"), Scripted("busy"), third], seconds=60, clock=lambda: next(times)).ask("hello")
        self.assertEqual(third.asked, 0)


class TestPreparing(unittest.TestCase):
    def test_only_the_model_that_is_asked_first_is_prepared(self):
        class Large(Scripted):
            ready = 0

            def prepare(self):
                self.ready += 1

        first, second = Large("fine"), Large("fine")
        FirstToAnswer([FirstToAnswer([Patient(first)]), second]).prepare()
        self.assertEqual((first.ready, second.ready), (1, 0))

    def test_the_library_is_there_before_the_first_question(self):
        model = GeminiModel("gemini-test", "x")
        model.prepare()
        with patch.object(GeminiModel, "_connect", side_effect=AssertionError("connected twice")):
            with self.assertRaises(AiProblem):  # nobody answers here, but nothing is loaded either
                with patch.dict(os.environ, {"GOOGLE_GEMINI_BASE_URL": "http://127.0.0.1:9"}):
                    model.ask("hello")

    def test_a_problem_while_preparing_is_kept_for_the_first_question(self):
        with patch.object(GeminiModel, "_connect", side_effect=ValueError("API key not valid")):
            model = GeminiModel("gemini-test", "x")
            model.prepare()
            with self.assertRaises(AiProblem) as caught:
                model.ask("hello")
        self.assertEqual(caught.exception.kind, "key")


class TestGemini(unittest.TestCase):
    """Google's own client, talking to a server on this computer."""

    def ask(self, answers, **settings):
        fake = FakeGemini(answers)
        self.addCleanup(fake.close)
        with patch.dict(os.environ, fake.environment), patch.object(Patient, "PAUSES", (0.01, 0.02)):
            model = language_model(Settings(gemini_key="test-key", **settings))
            try:
                return model.ask("hello"), fake
            except AiProblem as problem:
                return problem, fake

    def test_a_reply_is_plain_text(self):
        self.assertEqual(self.ask([(200, "SELECT 1")])[0], "SELECT 1")

    def test_a_busy_model_is_asked_again(self):
        reply, fake = self.ask([(503, "overloaded"), (200, "fine")])
        self.assertEqual((reply, len(fake.models), len(set(fake.models))), ("fine", 2, 1))

    def test_a_model_without_quota_is_replaced(self):
        reply, fake = self.ask([(429, "quota"), (200, "fine")])
        self.assertEqual((reply, len(set(fake.models))), ("fine", 2))

    def test_a_model_from_the_settings_is_asked_first(self):
        self.assertEqual(self.ask([(200, "fine")], gemini_model="my-model")[1].models, ["my-model"])

    def test_when_nobody_answers_the_message_is_for_people(self):
        problem, fake = self.ask([(503, "The model is overloaded {'error': 1}")])
        self.assertEqual(str(problem), "The AI is busy at the moment. Please try again in a minute.")
        self.assertEqual(len(fake.models), 6)  # three times the first, once each of the others

    def test_a_wrong_key_is_not_tried_again(self):
        problem, fake = self.ask([(400, "API key not valid. Please pass a valid API key.")])
        self.assertIn("key", str(problem))
        self.assertEqual(len(fake.models), 1)

    def test_what_an_error_means(self):
        for text, kind in (("503 UNAVAILABLE", "busy"), ("429 RESOURCE_EXHAUSTED", "quota"), ("404 NOT_FOUND", "quota"), ("API key not valid", "key"), ("Read timed out: timeout", "slow"), ("504 DEADLINE_EXCEEDED", "slow"), ("something new", "other")):
            self.assertEqual(problem_from(RuntimeError(text)).kind, kind, text)

    def test_a_reply_in_blocks_becomes_one_text(self):
        self.assertEqual(GeminiModel.text_of([{"type": "text", "text": "a"}, "b", {"type": "other"}]), "ab")


class TestFactory(unittest.TestCase):
    def test_no_key_is_explained(self):
        with self.assertRaisesRegex(AiProblem, "GEMINI_API_KEY"):
            language_model(Settings()).ask("hello")

    def test_groq_is_the_reserve_or_works_alone(self):
        with patch("backend.adapters.ai.factory.GroqModel", return_value=Scripted("from groq")):
            both = language_model(Settings(gemini_key="g", groq_key="q"))
            alone = language_model(Settings(gemini_key="g", groq_key="q", groq_only=True))
        with patch.object(GeminiModel, "ask", side_effect=AiProblem("x", "key")):
            self.assertEqual(both.ask("hello"), "from groq")
        with patch.object(GeminiModel, "ask", side_effect=AssertionError("asked")):
            self.assertEqual(alone.ask("hello"), "from groq")


if __name__ == "__main__":
    unittest.main()
