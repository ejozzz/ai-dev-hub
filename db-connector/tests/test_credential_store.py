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


def test_save_and_retrieve_mongodb_host_port(temp_store):
    profile = temp_store.save_connection(
        name="mongo-dev",
        db_type="mongodb",
        host="127.0.0.1",
        service_name="app_db",
        username="reader",
        auth_source="admin",
        tls=True,
        set_active=True,
    )

    assert profile.db_type == "mongodb"
    assert profile.port == 27017
    assert profile.host == "127.0.0.1"
    assert profile.service_name == "app_db"
    assert profile.auth_source == "admin"
    assert profile.tls is True
    assert profile.password is None

    loaded = temp_store.get_connection("mongo-dev")
    assert loaded is not None
    assert loaded.db_type == "mongodb"
    assert loaded.port == 27017
    assert loaded.auth_source == "admin"
    assert loaded.tls is True


def test_mongodb_uri_encrypted_and_masked(temp_store):
    secret_uri = "mongodb+srv://ro_user:SuperSecretPass!@cluster0.example.mongodb.net/orders_db"
    profile = temp_store.save_connection(
        name="mongo-atlas",
        db_type="mongodb",
        connection_uri=secret_uri,
        set_active=True,
    )

    raw_text = temp_store.connections_file.read_text(encoding="utf-8")
    assert "SuperSecretPass!" not in raw_text
    assert secret_uri not in raw_text
    assert "enc_connection_uri" in raw_text

    loaded = temp_store.get_connection("mongo-atlas")
    assert loaded is not None
    assert loaded.connection_uri == secret_uri

    safe = loaded.to_safe_dict()
    assert safe["db_type"] == "mongodb"
    assert safe["has_connection_uri"] is True
    assert "connection_uri" not in safe
    assert "password" not in safe
    assert "SuperSecretPass!" not in (safe["masked_uri"] or "")
    assert safe["masked_uri"] == "mongodb+srv://***@cluster0.example.mongodb.net/orders_db"


def test_legacy_oracle_profile_defaults(temp_store):
    import json

    legacy = {
        "legacy-ora": {
            "name": "legacy-ora",
            "host": "10.0.0.9",
            "service_name": "ORCL",
            "username": "scott",
            "enc_password": None,
            "is_active": True,
        }
    }
    temp_store.connections_file.write_text(json.dumps(legacy), encoding="utf-8")

    conn = temp_store.get_connection("legacy-ora")
    assert conn is not None
    assert conn.db_type == "oracle"
    assert conn.port == 1521

    all_conns = temp_store.list_connections()
    assert len(all_conns) == 1
    assert all_conns[0].db_type == "oracle"
    assert all_conns[0].port == 1521


def test_reject_invalid_db_type(temp_store):
    with pytest.raises(ValueError):
        temp_store.save_connection(name="bad", db_type="mysql", host="127.0.0.1")
