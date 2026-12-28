"""Public API rejects incomplete Railway config and untrusted browser headers."""

import pytest
from fastapi.testclient import TestClient

from app import public_access as access
from app import worker
from app.automation import signals, sources
from app.errors import Unavailable
from app.main import app, group

ORIGIN = "https://workspace.example"
TOKEN = "test-only-" * 5
HEADERS = {
    "origin": ORIGIN,
    "x-pingai": "workspace",
    "x-pingai-service": TOKEN,
    "x-pingai-client-ip": "192.0.2.1",
}


def configure(monkeypatch):
    monkeypatch.setenv("PINGAI_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("PINGAI_SERVICE_TOKEN", TOKEN)
    monkeypatch.setenv("GLM_PROFILE", "standard")
    monkeypatch.setenv("LLM_API_KEY", "fixture")


@pytest.mark.parametrize(
    "name,value",
    [
        ("PINGAI_PUBLIC_ORIGIN", "http://workspace.example"),
        ("PINGAI_PUBLIC_ORIGIN", ORIGIN + "/"),
        ("PINGAI_PUBLIC_ORIGIN", ""),
        ("PINGAI_SERVICE_TOKEN", "short"),
        ("LLM_API_KEY", ""),
        ("GLM_PROFILE", "coding"),
        ("DATABASE_URL", ""),
        ("PINGAI_SITE_DAILY_REQUESTS", "-1"),
    ],
)
def test_fail_closed(monkeypatch, name, value):
    configure(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.setenv(name, value)
    with pytest.raises(Unavailable):
        access.ready()


@pytest.mark.parametrize(
    "flag",
    [
        "PINGAI_SERVICE_TOKEN",
        "RAILWAY_ENVIRONMENT_ID",
        "RAILWAY_PROJECT_ID",
        "RAILWAY_NEW_FLAG",
    ],
)
def test_railway_without_origin_is_not_local(monkeypatch, flag):
    monkeypatch.setenv(flag, "fixture")
    monkeypatch.delenv("PINGAI_PUBLIC_ORIGIN", raising=False)
    monkeypatch.setenv("TREG_TOKEN", "fixture")
    assert access.enabled()
    with pytest.raises(Unavailable):
        access.ready()
    with pytest.raises(Unavailable), TestClient(app):
        pytest.fail("Started without a public origin")
    with pytest.raises(Unavailable):
        worker.run()
    assert signals.x_token("u") is None and sources.treg_credentials() is None


def test_service_and_source_required_before_parsing(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("DATABASE_URL", "unused")
    with_client = TestClient(app)
    assert with_client.get("/api/v1/status").status_code == 200
    for name, value in [
        ("origin", "https://another.example"),
        ("x-pingai", ""),
        ("x-pingai-service", "unknown"),
        ("x-pingai-client-ip", ""),
        ("x-pingai-client-ip", "1.2.3.4, 2.3.4.5"),
        ("x-pingai-client-ip", "fe80::1%zone"),
    ]:
        assert (
            with_client.post(
                "/api/v1/chat", headers=HEADERS | {name: value}, content=b"{"
            ).status_code
            == 403
        )
    duplicate = [*HEADERS.items(), ("x-pingai-service", TOKEN)]
    assert with_client.get("/api/v1/model", headers=duplicate).status_code == 403
    assert (
        with_client.post(
            "/api/v1/register", headers=HEADERS, content=b" " * 65537
        ).status_code
        == 413
    )
    assert access.authenticate(
        ORIGIN, TOKEN, "::ffff:192.0.2.1"
    ) == access.authenticate(ORIGIN, TOKEN, "192.0.2.1")
    assert access.authenticate(ORIGIN, TOKEN, "2001:db8::1") == access.authenticate(
        ORIGIN, TOKEN, "2001:db8::2"
    )
    for action in ("prepare", "confirm"):
        assert group(f"wallet/agent/{action}", "POST") == "authorize"


def test_railway_testnet_needs_explicit_mode_and_separate_wallet_storage(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "test")
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.delenv("PINGAI_AGENT_KEY", raising=False)
    for flag in ("", "1", "mainnet", "TESTNET"):
        monkeypatch.setenv("PINGAI_WORKSPACE_MODE", flag)
        assert access.enabled() and access.research_only()
    monkeypatch.setenv("PINGAI_WORKSPACE_MODE", "testnet")
    assert access.enabled() and not access.research_only()
    with pytest.raises(Unavailable, match="wallet storage"):
        access.ready()


def test_hosted_providers_are_independent_env_only(monkeypatch, tmp_path):
    from app.automation import alpha_vantage as alpha

    monkeypatch.setenv("RAILWAY_PROJECT_ID", "test")
    monkeypatch.setenv("TREG_TOKEN", "example")
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "example")
    monkeypatch.setenv("PINGAI_HOSTED_ALPHA_VANTAGE", "1")
    monkeypatch.setenv("PINGAI_HOSTED_TREG", "1")
    monkeypatch.delenv("PINGAI_WORKSPACE_MODE", raising=False)
    assert alpha.api_key() is sources.treg_credentials() is None
    monkeypatch.setenv("PINGAI_WORKSPACE_MODE", "testnet")
    monkeypatch.setenv("PINGAI_HOSTED_TREG", "true")
    assert alpha.api_key() == "example"
    assert sources.treg_credentials() is None
    monkeypatch.setenv("PINGAI_HOSTED_ALPHA_VANTAGE", "0")
    monkeypatch.setenv("PINGAI_HOSTED_TREG", "1")
    assert alpha.api_key() is None
    assert sources.treg_credentials()[1] == "example"
    monkeypatch.setenv("PINGAI_HOSTED_ALPHA_VANTAGE", "1")
    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY")
    monkeypatch.delenv("TREG_TOKEN")
    monkeypatch.setattr(alpha, "local_env", lambda: pytest.fail("local file"))
    config = tmp_path / "config.json"
    config.write_text('{"token":"local"}')
    monkeypatch.setenv("TREG_CONFIG", str(config))
    assert alpha.api_key() is sources.treg_credentials() is None
