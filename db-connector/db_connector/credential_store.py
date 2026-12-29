"""Credential and Connection Profile Store for the db-connector MCP Server.

Stores Oracle and MongoDB connection configurations and credentials persistently
on disk. Password and connection URI fields are encrypted using Fernet.
"""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime, timezone
from cryptography.fernet import Fernet

from db_connector.models import ConnectionProfile


class CredentialStore:
    """Manages persistent connection profiles and encrypted credentials."""

    def __init__(self, config_dir: Optional[str] = None):
        if config_dir:
            self.base_dir = Path(config_dir).expanduser().resolve()
        else:
            env_dir = os.environ.get("DB_CONNECTOR_CONFIG_DIR")
            if env_dir:
                self.base_dir = Path(env_dir).expanduser().resolve()
            else:
                self.base_dir = Path.home() / ".db_connector"

        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.key_file = self.base_dir / ".secret.key"
        self.connections_file = self.base_dir / "connections.json"
        self._fernet = self._init_fernet()

    def _init_fernet(self) -> Fernet:
        """Initialize or load the Fernet encryption cipher."""
        if self.key_file.exists():
            key = self.key_file.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            self.key_file.write_bytes(key)
            try:
                # Set permissions to read/write only by owner on Unix if supported
                os.chmod(self.key_file, 0o600)
            except Exception:
                pass
        return Fernet(key)

    def _encrypt(self, text: Optional[str]) -> Optional[str]:
        """Encrypt a string, returning a base64-encoded encrypted string."""
        if not text:
            return None
        return self._fernet.encrypt(text.encode("utf-8")).decode("utf-8")

    def _decrypt(self, token: Optional[str]) -> Optional[str]:
        """Decrypt an encrypted base64 string back to plaintext."""
        if not token:
            return None
        try:
            return self._fernet.decrypt(token.encode("utf-8")).decode("utf-8")
        except Exception:
            return None

    def _read_data(self) -> Dict[str, dict]:
        """Read raw json profiles from disk."""
        if not self.connections_file.exists():
            return {}
        try:
            with open(self.connections_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _write_data(self, data: Dict[str, dict]) -> None:
        """Write json profiles to disk atomically."""
        temp_file = self.connections_file.with_suffix(".tmp")
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        temp_file.replace(self.connections_file)
        try:
            os.chmod(self.connections_file, 0o600)
        except Exception:
            pass

    def save_connection(
        self,
        name: str,
        host: str = "",
        port: Optional[int] = None,
        service_name: str = "",
        username: str = "",
        password: Optional[str] = None,
        set_active: bool = False,
        db_type: str = "oracle",
        connection_uri: Optional[str] = None,
        auth_source: Optional[str] = None,
        tls: bool = False,
    ) -> ConnectionProfile:
        """Save or update an Oracle or MongoDB connection profile."""
        data = self._read_data()

        normalized_type = (db_type or "oracle").strip().lower()
        if normalized_type not in ("oracle", "mongodb"):
            raise ValueError(
                f"Unsupported db_type '{db_type}'. Expected 'oracle' or 'mongodb'."
            )

        name = name.strip()
        existing = data.get(name, {})

        resolved_port = (
            int(port)
            if port is not None
            else (27017 if normalized_type == "mongodb" else 1521)
        )

        # If set_active is true or this is the first connection, make it active
        is_active = set_active or len(data) == 0 or existing.get("is_active", False)
        if set_active:
            for k in data:
                data[k]["is_active"] = False

        # Encrypt sensitive fields (preserve existing when None; clear when "")
        if password is None:
            enc_password = existing.get("enc_password")
        elif password == "":
            enc_password = None
        else:
            enc_password = self._encrypt(password)

        if connection_uri is None:
            enc_connection_uri = existing.get("enc_connection_uri")
        elif connection_uri.strip() == "":
            enc_connection_uri = None
        else:
            enc_connection_uri = self._encrypt(connection_uri.strip())

        clean_auth_source = (
            auth_source.strip() or None
            if auth_source is not None
            else existing.get("auth_source")
        )

        now = datetime.now(timezone.utc).isoformat()
        profile_dict = {
            "name": name,
            "db_type": normalized_type,
            "host": (host or "").strip(),
            "port": resolved_port,
            "service_name": (service_name or "").strip(),
            "username": (username or "").strip(),
            "enc_password": enc_password,
            "enc_connection_uri": enc_connection_uri,
            "auth_source": clean_auth_source,
            "tls": bool(tls),
            "is_active": is_active,
            "created_at": existing.get("created_at", now),
            "updated_at": now,
            "last_tested_status": existing.get("last_tested_status"),
            "last_tested_at": existing.get("last_tested_at"),
        }

        data[name] = profile_dict
        self._write_data(data)

        return ConnectionProfile(
            name=name,
            db_type=normalized_type,  # type: ignore[arg-type]
            host=profile_dict["host"],
            port=resolved_port,
            service_name=profile_dict["service_name"],
            username=profile_dict["username"],
            password=self._decrypt(enc_password),
            connection_uri=self._decrypt(enc_connection_uri),
            auth_source=clean_auth_source,
            tls=bool(tls),
            is_active=is_active,
            created_at=profile_dict["created_at"],
            updated_at=now,
            last_tested_status=profile_dict["last_tested_status"],
            last_tested_at=profile_dict["last_tested_at"],
        )

    def _profile_from_dict(self, d: dict) -> ConnectionProfile:
        db_type = str(d.get("db_type") or "oracle").strip().lower()
        if db_type not in ("oracle", "mongodb"):
            db_type = "oracle"
        default_port = 27017 if db_type == "mongodb" else 1521
        return ConnectionProfile(
            name=d["name"],
            db_type=db_type,  # type: ignore[arg-type]
            host=d.get("host", ""),
            port=int(d.get("port", default_port)),
            service_name=d.get("service_name", ""),
            username=d.get("username", ""),
            password=self._decrypt(d.get("enc_password")),
            connection_uri=self._decrypt(d.get("enc_connection_uri")),
            auth_source=d.get("auth_source"),
            tls=bool(d.get("tls", False)),
            is_active=d.get("is_active", False),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
            last_tested_status=d.get("last_tested_status"),
            last_tested_at=d.get("last_tested_at"),
        )

    def get_connection(self, name: Optional[str] = None) -> Optional[ConnectionProfile]:
        """Get a connection profile with decrypted secrets. If name is None, gets the active connection."""
        data = self._read_data()
        if not data:
            return None

        target_dict = None
        if name:
            target_dict = data.get(name.strip())
        else:
            # Find active connection
            for item in data.values():
                if item.get("is_active"):
                    target_dict = item
                    break
            # Fallback to first if none marked active
            if not target_dict and data:
                target_dict = next(iter(data.values()))

        if not target_dict:
            return None

        return self._profile_from_dict(target_dict)

    def list_connections(self) -> List[ConnectionProfile]:
        """List all connection profiles with decrypted data."""
        data = self._read_data()
        return [self._profile_from_dict(d) for d in data.values()]

    def set_active_connection(self, name: str) -> bool:
        """Set a specific connection profile as the active one."""
        data = self._read_data()
        name = name.strip()
        if name not in data:
            return False

        for k in data:
            data[k]["is_active"] = (k == name)

        self._write_data(data)
        return True

    def remove_connection(self, name: str) -> bool:
        """Delete a connection profile by name."""
        data = self._read_data()
        name = name.strip()
        if name not in data:
            return False

        was_active = data[name].get("is_active", False)
        del data[name]

        # If we deleted the active connection, promote another one if available
        if was_active and data:
            first_key = next(iter(data.keys()))
            data[first_key]["is_active"] = True

        self._write_data(data)
        return True

    def update_test_status(self, name: str, success: bool) -> None:
        """Update the last tested status of a connection profile."""
        data = self._read_data()
        if name in data:
            data[name]["last_tested_status"] = "success" if success else "failed"
            data[name]["last_tested_at"] = datetime.now(timezone.utc).isoformat()
            self._write_data(data)
