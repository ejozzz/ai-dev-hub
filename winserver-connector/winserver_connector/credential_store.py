"""Credential and Connection Profile Store for the Windows Server Connector MCP Server.

Stores host configurations and credentials persistently on disk.
Sensitive fields (passwords) are encrypted using Fernet.
"""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime, timezone
from cryptography.fernet import Fernet

from winserver_connector.models import ConnectionProfile


class CredentialStore:
    """Manages persistent connection profiles and encrypted credentials."""

    def __init__(self, config_dir: Optional[str] = None):
        if config_dir:
            self.base_dir = Path(config_dir).expanduser().resolve()
        else:
            env_dir = os.environ.get("WINSERVER_CONNECTOR_CONFIG_DIR")
            if env_dir:
                self.base_dir = Path(env_dir).expanduser().resolve()
            else:
                self.base_dir = Path.home() / ".winserver_connector"

        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.key_file = self.base_dir / ".secret.key"
        self.hosts_file = self.base_dir / "hosts.json"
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
        if not self.hosts_file.exists():
            return {}
        try:
            with open(self.hosts_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _write_data(self, data: Dict[str, dict]) -> None:
        """Write json profiles to disk atomically."""
        temp_file = self.hosts_file.with_suffix(".tmp")
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        temp_file.replace(self.hosts_file)
        try:
            os.chmod(self.hosts_file, 0o600)
        except Exception:
            pass

    def save_host(
        self,
        name: str,
        host: str,
        username: str,
        port: int = 5985,
        password: Optional[str] = None,
        transport: str = "ntlm",
        use_https: bool = False,
        set_active: bool = False,
    ) -> ConnectionProfile:
        """Save or update a connection profile."""
        data = self._read_data()

        name = name.strip()
        existing = data.get(name, {})

        # If set_active is true or this is the first host, make it active
        is_active = set_active or len(data) == 0 or existing.get("is_active", False)
        if set_active:
            for k in data:
                data[k]["is_active"] = False

        # Encrypt sensitive fields
        enc_password = self._encrypt(password) if password is not None else existing.get("enc_password")

        now = datetime.now(timezone.utc).isoformat()
        profile_dict = {
            "name": name,
            "host": host.strip(),
            "port": int(port),
            "username": username.strip(),
            "enc_password": enc_password,
            "transport": transport.strip() if transport else "ntlm",
            "use_https": bool(use_https),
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
            host=host.strip(),
            port=int(port),
            username=username.strip(),
            password=password if password is not None else self._decrypt(existing.get("enc_password")),
            transport=profile_dict["transport"],
            use_https=profile_dict["use_https"],
            is_active=is_active,
            created_at=profile_dict["created_at"],
            updated_at=now,
            last_tested_status=profile_dict["last_tested_status"],
            last_tested_at=profile_dict["last_tested_at"],
        )

    def _dict_to_profile(self, d: dict) -> ConnectionProfile:
        return ConnectionProfile(
            name=d["name"],
            host=d["host"],
            port=d.get("port", 5985),
            username=d["username"],
            password=self._decrypt(d.get("enc_password")),
            transport=d.get("transport", "ntlm"),
            use_https=d.get("use_https", False),
            is_active=d.get("is_active", False),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
            last_tested_status=d.get("last_tested_status"),
            last_tested_at=d.get("last_tested_at"),
        )

    def get_host(self, name: Optional[str] = None) -> Optional[ConnectionProfile]:
        """Get a profile with decrypted credentials. If name is None, gets the active host."""
        data = self._read_data()
        if not data:
            return None

        target_dict = None
        if name:
            target_dict = data.get(name.strip())
        else:
            # Find active host
            for item in data.values():
                if item.get("is_active"):
                    target_dict = item
                    break
            # Fallback to first if none marked active
            if not target_dict and data:
                target_dict = next(iter(data.values()))

        if not target_dict:
            return None

        return self._dict_to_profile(target_dict)

    def list_hosts(self) -> List[ConnectionProfile]:
        """List all profiles with decrypted data."""
        data = self._read_data()
        return [self._dict_to_profile(d) for d in data.values()]

    def set_active_host(self, name: str) -> bool:
        """Set a specific profile as the active one."""
        data = self._read_data()
        name = name.strip()
        if name not in data:
            return False

        for k in data:
            data[k]["is_active"] = (k == name)

        self._write_data(data)
        return True

    def remove_host(self, name: str) -> bool:
        """Delete a profile by name."""
        data = self._read_data()
        name = name.strip()
        if name not in data:
            return False

        was_active = data[name].get("is_active", False)
        del data[name]

        # If we deleted the active host, promote another one if available
        if was_active and data:
            first_key = next(iter(data.keys()))
            data[first_key]["is_active"] = True

        self._write_data(data)
        return True

    def update_test_status(self, name: str, success: bool) -> None:
        """Update the last tested status of a profile."""
        data = self._read_data()
        if name in data:
            data[name]["last_tested_status"] = "success" if success else "failed"
            data[name]["last_tested_at"] = datetime.now(timezone.utc).isoformat()
            self._write_data(data)
