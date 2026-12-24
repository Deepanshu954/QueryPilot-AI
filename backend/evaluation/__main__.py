"""python -m backend.evaluation asks all questions. It needs a key for the AI, and about 90 requests."""

import logging
import sys

from ..container import Container
from ..settings import Settings
from .judge import QUESTIONS, Judge

logging.basicConfig(level=logging.ERROR)
judge = Judge(Container(Settings.load()))
right = 0
for entry in QUESTIONS:
    verdict = judge.ask(entry)
    right += verdict.right
    print(f"{'right' if verdict.right else 'WRONG'}  {verdict.question}")
    if not verdict.right:
        print(f"       {verdict.reason}\n       {verdict.sql}")
print(f"\n{right} of {len(QUESTIONS)} right")
sys.exit(right < len(QUESTIONS))
