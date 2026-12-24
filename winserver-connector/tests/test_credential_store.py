"""Credential store round-trip tests using a temp config dir via env override."""

import json

import pytest

from winserver_connector.credential_store import CredentialStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("WINSERVER_CONNECTOR_CONFIG_DIR", str(tmp_path))
    return CredentialStore()


def test_save_and_get_round_trip(store):
    profile = store.save_host(
        name="prod",
        host="10.0.0.5",
        username="Administrator",
        password="S3cret!",
        port=5986,
        transport="ntlm",
        use_https=True,
    )
    assert profile.name == "prod"
    assert profile.use_https is True
    assert profile.port == 5986

    fetched = store.get_host("prod")
    assert fetched is not None
    assert fetched.password == "S3cret!"
    assert fetched.transport == "ntlm"


def test_password_encrypted_at_rest(store, tmp_path):
    store.save_host(name="h1", host="1.1.1.1", username="admin", password="PlaintextPass123")
    on_disk = (tmp_path / "hosts.json").read_text(encoding="utf-8")
    data = json.loads(on_disk)
    assert "PlaintextPass123" not in on_disk
    assert data["h1"]["enc_password"]
    assert data["h1"]["enc_password"] != "PlaintextPass123"


def test_first_save_becomes_active(store):
    store.save_host(name="first", host="1.1.1.1", username="a", password="p", set_active=False)
    # Even with set_active=False, the first saved host becomes active.
    assert store.get_host("first").is_active is True


def test_set_active_promotes_and_demotes(store):
    store.save_host(name="a", host="1.1.1.1", username="u", password="p")
    store.save_host(name="b", host="2.2.2.2", username="u", password="p", set_active=False)
    assert store.get_host("a").is_active is True
    assert store.get_host("b").is_active is False

    assert store.set_active_host("b") is True
    assert store.get_host("a").is_active is False
    assert store.get_host("b").is_active is True


def test_list_hosts(store):
    store.save_host(name="a", host="1.1.1.1", username="u", password="p")
    store.save_host(name="b", host="2.2.2.2", username="u", password="p")
    names = {p.name for p in store.list_hosts()}
    assert names == {"a", "b"}


def test_remove_promotes_another_active(store):
    store.save_host(name="a", host="1.1.1.1", username="u", password="p")
    store.save_host(name="b", host="2.2.2.2", username="u", password="p", set_active=False)
    # 'a' is active; removing it should promote 'b'.
    assert store.remove_host("a") is True
    assert store.get_host("a") is None
    assert store.get_host("b").is_active is True


def test_remove_missing_returns_false(store):
    assert store.remove_host("nope") is False


def test_update_test_status(store):
    store.save_host(name="a", host="1.1.1.1", username="u", password="p")
    store.update_test_status("a", True)
    assert store.get_host("a").last_tested_status == "success"
    store.update_test_status("a", False)
    assert store.get_host("a").last_tested_status == "failed"
