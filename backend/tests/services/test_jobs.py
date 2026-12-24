"""Work that goes on while a page reloads, and stops when nobody waits any more."""

import asyncio
import threading
import time
import unittest

from backend.core.problems import Abandoned
from backend.services.jobs import Job, Jobs


def listen(job, stop_after=None):
    async def collect():
        events = []
        async for event in job.listen():
            events.append(event)
            if stop_after and len(events) >= stop_after:
                break
        return events

    return asyncio.run(collect())


class TestJobs(unittest.TestCase):
    def test_everybody_hears_the_whole_story_from_the_beginning(self):
        release = threading.Event()

        def work(notify, stop):
            notify({"type": "step", "text": "one"})
            release.wait(5)
            notify({"type": "step", "text": "two"})

        job = Job(work).start()
        early = listen(job, stop_after=1)
        release.set()
        late = listen(job)
        self.assertEqual([e["text"] for e in early], ["one"])
        self.assertEqual([(e["type"], e.get("text")) for e in late], [("step", "one"), ("step", "two"), ("done", None)])

    def test_every_event_says_when_it_happened(self):
        def work(notify, stop):
            notify({"type": "step"})
            time.sleep(0.2)

        first, last = listen(Job(work).start())
        self.assertLess(first["at"], 0.1)
        self.assertAlmostEqual(last["at"], 0.2, delta=0.1)

    def test_a_crash_is_told_without_details(self):
        def work(notify, stop):
            raise RuntimeError("secret detail")

        job = Job(work).start()
        event = listen(job)[-1]
        self.assertEqual(event["type"], "error")
        self.assertNotIn("secret", event["message"])
        self.assertTrue(job.failed)

    def test_when_everybody_leaves_the_work_stops(self):
        stopped = threading.Event()

        def work(notify, stop):
            while not stop():
                time.sleep(0.01)
            stopped.set()
            raise Abandoned()

        Job(work, seconds_alone=0.05).start()
        self.assertTrue(stopped.wait(2))

    def test_the_same_request_is_the_same_job(self):
        jobs = Jobs()
        job = jobs.start("asha", "one", lambda notify, stop: None)
        job.thread.join(2)
        self.assertIs(jobs.find("asha", "one"), job)
        self.assertIsNone(jobs.find("ravi", "one"))
        self.assertIsNone(jobs.find("asha", "two"))
        self.assertIsNone(jobs.find("asha", None))

    def test_one_that_failed_may_be_tried_again(self):
        jobs = Jobs()
        jobs.start("asha", "one", lambda notify, stop: 1 / 0).thread.join(2)
        self.assertIsNone(jobs.find("asha", "one"))

    def test_old_ones_are_forgotten(self):
        jobs = Jobs(most=3)
        for i in range(6):
            jobs.start("asha", str(i), lambda notify, stop: None).thread.join(2)
        self.assertEqual([bool(jobs.find("asha", str(i))) for i in range(6)], [False, False, False, True, True, True])
        jobs = Jobs(seconds_kept=-1)
        jobs.start("asha", "old", lambda notify, stop: None).thread.join(2)
        jobs.start("asha", "new", lambda notify, stop: None)
        self.assertIsNone(jobs.find("asha", "old"))


if __name__ == "__main__":
    unittest.main()
