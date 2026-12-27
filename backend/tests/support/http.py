import json

from tests.support.workspace import P

NDJSON = {"accept": "application/x-ndjson"}


def stream(client, path, **body):
    res = client.post(P + path, json=body, headers=NDJSON)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in res.text.splitlines()]
