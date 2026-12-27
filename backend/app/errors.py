"""Business outcomes a caller can act on. Only main.py maps them to HTTP."""


class Problem(Exception):
    status = 400

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = detail


class NotFound(Problem):
    status = 404


class Forbidden(Problem):
    status = 403


class Conflict(Problem):
    status = 409


class Invalid(Problem):
    status = 422


class Unavailable(Problem):
    status = 503
