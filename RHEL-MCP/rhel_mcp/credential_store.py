"""Credential and Host Profile Store for RHEL MCP Server.

Stores host configurations and credentials persistently on disk.
Sensitive fields (passwords, private key strings, passphrases) are encrypted using Fernet.
"""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime, timezone
from cryptography.fernet import Fernet

from rhel_mcp.models import HostProfile


class CredentialStore:
    """Manages persistent host profiles and encrypted credentials."""

    def __init__(self, config_dir: Optional[str] = None):
        if config_dir:
            self.base_dir = Path(config_dir).expanduser().resolve()
        else:
            env_dir = os.environ.get("RHEL_MCP_CONFIG_DIR")
            if env_dir:
                self.base_dir = Path(env_dir).expanduser().resolve()
            else:
                self.base_dir = Path.home() / ".rhel_mcp"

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
        """Write json profiles to disk."""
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
        alias: str,
        host: str,
        username: str,
        port: int = 22,
        password: Optional[str] = None,
        key_path: Optional[str] = None,
        key_data: Optional[str] = None,
        passphrase: Optional[str] = None,
        set_active: bool = False,
    ) -> HostProfile:
        """Save or update a host profile."""
        data = self._read_data()

        alias = alias.strip()
        existing = data.get(alias, {})

        # If set_active is true or this is the first host, make it active
        is_active = set_active or len(data) == 0 or existing.get("is_active", False)
        if set_active:
            for k in data:
                data[k]["is_active"] = False

        # Encrypt sensitive fields
        enc_password = self._encrypt(password) if password is not None else existing.get("enc_password")
        enc_key_data = self._encrypt(key_data) if key_data is not None else existing.get("enc_key_data")
        enc_passphrase = self._encrypt(passphrase) if passphrase is not None else existing.get("enc_passphrase")

        now = datetime.now(timezone.utc).isoformat()
        profile_dict = {
            "alias": alias,
            "host": host.strip(),
            "port": int(port),
            "username": username.strip(),
            "enc_password": enc_password,
            "key_path": key_path.strip() if key_path else existing.get("key_path"),
            "enc_key_data": enc_key_data,
            "enc_passphrase": enc_passphrase,
            "is_active": is_active,
            "created_at": existing.get("created_at", now),
            "updated_at": now,
            "last_tested_status": existing.get("last_tested_status"),
            "last_tested_at": existing.get("last_tested_at"),
        }

        data[alias] = profile_dict
        self._write_data(data)

        return HostProfile(
            alias=alias,
            host=host.strip(),
            port=int(port),
            username=username.strip(),
            password=password if password is not None else self._decrypt(existing.get("enc_password")),
            key_path=key_path.strip() if key_path else existing.get("key_path"),
            key_data=key_data if key_data is not None else self._decrypt(existing.get("enc_key_data")),
            passphrase=passphrase if passphrase is not None else self._decrypt(existing.get("enc_passphrase")),
            is_active=is_active,
            created_at=profile_dict["created_at"],
            updated_at=now,
            last_tested_status=profile_dict["last_tested_status"],
            last_tested_at=profile_dict["last_tested_at"],
        )

    def get_host(self, alias: Optional[str] = None) -> Optional[HostProfile]:
        """Get a host profile with decrypted credentials. If alias is None, gets the active host."""
        data = self._read_data()
        if not data:
            return None

        target_dict = None
        if alias:
            target_dict = data.get(alias.strip())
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

        return HostProfile(
            alias=target_dict["alias"],
            host=target_dict["host"],
            port=target_dict.get("port", 22),
            username=target_dict["username"],
            password=self._decrypt(target_dict.get("enc_password")),
            key_path=target_dict.get("key_path"),
            key_data=self._decrypt(target_dict.get("enc_key_data")),
            passphrase=self._decrypt(target_dict.get("enc_passphrase")),
            is_active=target_dict.get("is_active", False),
            created_at=target_dict.get("created_at", ""),
            updated_at=target_dict.get("updated_at", ""),
            last_tested_status=target_dict.get("last_tested_status"),
            last_tested_at=target_dict.get("last_tested_at"),
        )

    def list_hosts(self) -> List[HostProfile]:
        """List all host profiles with decrypted data."""
        data = self._read_data()
        profiles = []
        for d in data.values():
            profile = HostProfile(
                alias=d["alias"],
                host=d["host"],
                port=d.get("port", 22),
                username=d["username"],
                password=self._decrypt(d.get("enc_password")),
                key_path=d.get("key_path"),
                key_data=self._decrypt(d.get("enc_key_data")),
                passphrase=self._decrypt(d.get("enc_passphrase")),
                is_active=d.get("is_active", False),
                created_at=d.get("created_at", ""),
                updated_at=d.get("updated_at", ""),
                last_tested_status=d.get("last_tested_status"),
                last_tested_at=d.get("last_tested_at"),
            )
            profiles.append(profile)
        return profiles

    def set_active_host(self, alias: str) -> bool:
        """Set a specific host profile as the active one."""
        data = self._read_data()
        alias = alias.strip()
        if alias not in data:
            return False

        for k in data:
            data[k]["is_active"] = (k == alias)

        self._write_data(data)
        return True

    def remove_host(self, alias: str) -> bool:
        """Delete a host profile by alias."""
        data = self._read_data()
        alias = alias.strip()
        if alias not in data:
            return False

        was_active = data[alias].get("is_active", False)
        del data[alias]

        # If we deleted the active host, promote another one if available
        if was_active and data:
            first_key = next(iter(data.keys()))
            data[first_key]["is_active"] = True

        self._write_data(data)
        return True

    def update_test_status(self, alias: str, success: bool) -> None:
        """Update the last tested status of a host profile."""
        data = self._read_data()
        if alias in data:
            data[alias]["last_tested_status"] = "success" if success else "failed"
            data[alias]["last_tested_at"] = datetime.now(timezone.utc).isoformat()
            self._write_data(data)
