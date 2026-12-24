"""Private per-user settings. No model downloads or remote inference."""
import os
from pathlib import Path
import subprocess
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def secure_storage_directory(path: Path) -> None:
    """Enforce strict user-only permissions on sensitive memory storage directories."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        try:
            username = os.environ.get('USERNAME')
            if username:
                subprocess.run(
                    ['icacls', str(path), '/inheritance:r', '/grant:r', f'{username}:(OI)(CI)F'],
                    capture_output=True,
                    check=False
                )
        except Exception:
            pass
    else:
        try:
            os.chmod(path, 0o700)
        except Exception:
            pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra='ignore')
    data_dir: Path = Path.home() / '.mcp_memory'
    db_name: str = 'memory.db'
    enable_vector_search: bool = False
    embedding_model_name: str = 'all-MiniLM-L6-v2'  # legacy display value only
    embedding_model_path: Path | None = None
    embedding_model_revision: str = ''
    min_confidence_threshold: float = Field(default=0.2, ge=0, le=1)
    max_event_bytes: int = Field(default=65536, ge=1024, le=1048576)
    max_context_chars: int = Field(default=6000, ge=500, le=24000)
    busy_timeout_ms: int = Field(default=5000, ge=100, le=30000)
    ipc_enabled: bool = True
    ipc_port: int = 0

    @property
    def db_path(self) -> Path:
        if Path(self.db_name).name != self.db_name:
            raise ValueError('DB_NAME must be a filename, not a path')
        secure_storage_directory(self.data_dir)
        return self.data_dir / self.db_name


settings = Settings()
