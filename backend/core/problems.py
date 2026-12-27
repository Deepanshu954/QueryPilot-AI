"""Things that can go wrong, each with a message that is meant for people."""


class Problem(Exception):
    """`kind` is one word for the program. The message is a sentence for the user."""

    def __init__(self, message: str, kind: str = "other"):
        super().__init__(message)
        self.kind = kind


class AiProblem(Problem):
    """The AI cannot answer. Its kind is "busy", "slow", "quota", "key", "missing" or "other"."""


class DatabaseProblem(Problem):
    """A database cannot be connected."""


class FileMissing(DatabaseProblem):
    """The server does not have this file any more. Whoever has it can send it again."""


class QueryFailed(Problem):
    """A query did not work. Its kind is "sql", "timeout" or "connection": only the first is worth another try."""


class Refused(Problem):
    """The guard said no. "security" is final, "sql" can be cured by a better statement."""


class NotPossible(Problem):
    """The data does not allow this calculation."""


class NotFound(Problem):
    """The visitor has no such database or table. Whether somebody else has one is not said."""


class Abandoned(Exception):
    """Nobody waits for this answer any more."""
