from uuid import UUID

from app import database
from app.automation import work
from tests.support.models import python_plan

API = "/api/v1/"


def proposal(client, symbol):
    uid = UUID(client.post(API + "identity").json()["id"])
    spec = python_plan().model_dump() | dict(symbol=symbol)
    exp = work.add(uid, "experiment", spec, "research")
    with database.connect() as db:
        db.execute(
            """UPDATE work_items SET state='completed',
            result='{"result":{"fills":[{"day":1}]}}' WHERE id=%s""",
            (exp["id"],),
        )
    return dict(kind="publish", target=str(exp["id"]), capital=1000, usd=50)
