from app import worker
from app.market import market_data
from tests.support.models import bars, call, feed, plan
from tests.support.workspace import P, model, post, wait_for_job


def experiment(client, monkeypatch, symbol="ETH", pct=3):
    spec = plan(name=f"{symbol} dip", symbol=symbol, pct=pct, condition=f"Down {pct}%")
    monkeypatch.setattr(market_data, "series", feed(bars))
    model(monkeypatch, call("propose_strategy", plan=spec.model_dump()), "回测中。")
    reply = post(
        client,
        "chat",
        session_id="research",
        question=f"回测 {symbol} 45天较前收跌{pct}%买100美元，持有2天，本金1000美元。",
    )
    key = reply["id"]
    assert key and not reply["approval"]
    wait_for_job(worker.once)
    run = client.get(P + "runs/" + key).json()
    assert run["status"] == "Completed"
    # At 5% only the last close triggers. No next open exists to fill it.
    assert run["result"]["pending"]
    assert bool(run["result"]["fills"]) == (pct == 3)
    return dict(kind="publish", target=key, capital=500, usd=25)


def start(card):
    return dict(id=card["id"], revision=card["revision"], action="start")
