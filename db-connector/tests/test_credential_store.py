import shutil
import tempfile
import pytest

from db_connector.credential_store import CredentialStore


@pytest.fixture
def temp_store():
    temp_dir = tempfile.mkdtemp()
    store = CredentialStore(config_dir=temp_dir)
    yield store
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_save_and_retrieve_connection(temp_store):
    profile = temp_store.save_connection(
        name="ora-test",
        host="192.168.1.100",
        port=1522,
        service_name="ORCLPDB1",
        username="dbreader",
        password="SecretPassword123!",
        set_active=True,
    )

    assert profile.name == "ora-test"
    assert profile.host == "192.168.1.100"
    assert profile.service_name == "ORCLPDB1"
    assert profile.username == "dbreader"
    assert profile.port == 1522
    assert profile.password == "SecretPassword123!"
    assert profile.is_active is True

    retrieved = temp_store.get_connection("ora-test")
    assert retrieved is not None
    assert retrieved.password == "SecretPassword123!"

    active = temp_store.get_connection()
    assert active is not None
    assert active.name == "ora-test"


def test_encryption_at_rest(temp_store):
    temp_store.save_connection(
        name="ora-prod",
        host="10.0.0.5",
        service_name="XEPDB1",
        username="dbreader",
        password="UltraSecretPassword!",
    )

    with open(temp_store.connections_file, "r", encoding="utf-8") as f:
        raw_text = f.read()

    # The plaintext password MUST NOT appear in the JSON file
    assert "UltraSecretPassword!" not in raw_text
    assert "enc_password" in raw_text


def test_multi_connection_and_active_switch(temp_store):
    temp_store.save_connection(
        name="conn-1",
        host="10.0.0.1",
        service_name="ORCLPDB1",
        username="dbreader",
        password="p1",
        set_active=True,
    )
    temp_store.save_connection(
        name="conn-2",
        host="10.0.0.2",
        service_name="ORCLPDB2",
        username="dbreader",
        password="p2",
        set_active=False,
    )

    conns = temp_store.list_connections()
    assert len(conns) == 2

    assert temp_store.get_connection().name == "conn-1"

    assert temp_store.set_active_connection("conn-2") is True
    assert temp_store.get_connection().name == "conn-2"

    safe = temp_store.get_connection().to_safe_dict()
    assert "password" not in safe
    assert safe["has_password"] is True
    assert safe["name"] == "conn-2"


def test_remove_active_promotes_another(temp_store):
    temp_store.save_connection(
        name="c1", host="1.1.1.1", service_name="S1", username="u1", password="p1", set_active=True
    )
    temp_store.save_connection(
        name="c2", host="2.2.2.2", service_name="S2", username="u2", password="p2", set_active=False
    )

    assert temp_store.remove_connection("c1") is True
    remaining = temp_store.list_connections()
    assert len(remaining) == 1
    # c2 should automatically become active since c1 was active
    assert temp_store.get_connection().name == "c2"
