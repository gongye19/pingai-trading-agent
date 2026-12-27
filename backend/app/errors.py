"""Business outcomes a caller can act on. Only main.py maps them to HTTP.

`kind` tells the model why something failed so it can explain or work around it:
the venue lacks it, we have not built it, the data is flawed, policy blocks it, or
a source is temporarily unreachable.
"""


class Problem(Exception):
    status = 400
    kind = "invalid"

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = detail


class NotFound(Problem):
    status = 404
    kind = "not_found"


class Forbidden(Problem):
    status = 403
    kind = "policy_blocked"


class Conflict(Problem):
    status = 409
    kind = "conflict"


class AddressRequired(Conflict):
    access = "address"

    def __init__(self):
        super().__init__("Connect your public Testnet account address in Connections.")


class SigningRequired(Forbidden):
    access = "signing"

    def __init__(self):
        super().__init__("Enable a Testnet API Wallet for this account in Connections.")


class Invalid(Problem):
    status = 422


class Unavailable(Problem):
    status = 503
    kind = "unavailable"


class VenueUnsupported(Invalid):
    """Hyperliquid itself does not offer this market, size or order type."""

    kind = "venue_unsupported"


class NotBuilt(Invalid):
    """The venue may support it, but this product has not implemented it yet."""

    kind = "not_implemented"


class DataIssue(Unavailable):
    """A source answered, but rows are missing, stale or inconsistent."""

    kind = "data_issue"
