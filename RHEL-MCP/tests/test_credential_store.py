import os
import shutil
import tempfile
import pytest
from pathlib import Path

from rhel_mcp.credential_store import CredentialStore
from rhel_mcp.models import HostProfile


@pytest.fixture
def temp_store():
    temp_dir = tempfile.mkdtemp()
    store = CredentialStore(config_dir=temp_dir)
    yield store
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_save_and_retrieve_host(temp_store):
    profile = temp_store.save_host(
        alias="rhel-test",
        host="192.168.1.100",
        username="rheladmin",
        port=2222,
        password="SecretPassword123!",
        set_active=True,
    )

    assert profile.alias == "rhel-test"
    assert profile.host == "192.168.1.100"
    assert profile.username == "rheladmin"
    assert profile.port == 2222
    assert profile.password == "SecretPassword123!"
    assert profile.is_active is True

    # Retrieve by alias
    retrieved = temp_store.get_host("rhel-test")
    assert retrieved is not None
    assert retrieved.password == "SecretPassword123!"

    # Retrieve active host (alias=None)
    active = temp_store.get_host()
    assert active is not None
    assert active.alias == "rhel-test"


def test_encryption_at_rest(temp_store):
    temp_store.save_host(
        alias="rhel-prod",
        host="10.0.0.5",
        username="root",
        password="UltraSecretPassword!",
    )

    # Read raw JSON file on disk
    hosts_json_path = temp_store.hosts_file
    with open(hosts_json_path, "r", encoding="utf-8") as f:
        raw_text = f.read()

    # The plaintext password MUST NOT appear in the JSON file
    assert "UltraSecretPassword!" not in raw_text
    assert "enc_password" in raw_text


def test_multi_host_and_active_switch(temp_store):
    temp_store.save_host(
        alias="host-1",
        host="10.0.0.1",
        username="admin",
        set_active=True,
    )
    temp_store.save_host(
        alias="host-2",
        host="10.0.0.2",
        username="admin",
        set_active=False,
    )

    hosts = temp_store.list_hosts()
    assert len(hosts) == 2

    # Active should currently be host-1
    assert temp_store.get_host().alias == "host-1"

    # Switch active to host-2
    assert temp_store.set_active_host("host-2") is True
    assert temp_store.get_host().alias == "host-2"

    # Verify safe dict masks credentials
    safe = temp_store.get_host().to_safe_dict()
    assert "password" not in safe
    assert safe["alias"] == "host-2"


def test_remove_host(temp_store):
    temp_store.save_host(alias="h1", host="1.1.1.1", username="user1", set_active=True)
    temp_store.save_host(alias="h2", host="2.2.2.2", username="user2", set_active=False)

    assert temp_store.remove_host("h1") is True
    remaining = temp_store.list_hosts()
    assert len(remaining) == 1
    # h2 should automatically become active since h1 was active
    assert temp_store.get_host().alias == "h2"
