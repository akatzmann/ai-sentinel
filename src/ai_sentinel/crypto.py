import base64
import os
from dataclasses import dataclass
from typing import Optional, Union
from cryptography.fernet import Fernet


DEFAULT_PROVIDER_ENDPOINTS = {
    "openai": "https://api.openai.com",
    "huggingface": "https://router.huggingface.co",
    "azure": "",
}


def _normalize_fernet_key(raw_key: Union[bytes, str]) -> bytes:
    """Accepts either a raw 32-byte key or a standard 44-byte URL-safe base64 Fernet key."""
    key_bytes = raw_key.encode("utf-8") if isinstance(raw_key, str) else bytes(raw_key)
    key_bytes = key_bytes.strip()
    if len(key_bytes) == 32:
        return base64.urlsafe_b64encode(key_bytes)
    # Validate standard base64-encoded Fernet key (32 decoded bytes)
    Fernet(key_bytes)
    return key_bytes


@dataclass
class UpstreamConfig:
    api_key: str
    endpoint: str
    provider: str = "openai"  # "openai", "azure", or "huggingface"
    default_model: str = "gpt-4o-mini"
    default_embedding_model: str = "text-embedding-3-large"
    api_version: str = "2024-12-01-preview"


class FernetKeyManager:
    """Decrypts and manages upstream credentials in memory without disk persistence."""

    def __init__(self, fernet_key: Optional[Union[bytes, str]] = None):
        source_key: Optional[Union[bytes, str]] = (
            fernet_key if fernet_key is not None else os.getenv("SENTINEL_FERNET_KEY")
        )
        self.fernet_key: Optional[bytes] = None
        self.encoded_key: Optional[bytes] = None
        self.cipher: Optional[Fernet] = None

        if source_key is not None:
            raw_bytes = source_key.encode("utf-8") if isinstance(source_key, str) else bytes(source_key)
            if raw_bytes.strip():
                self.fernet_key = raw_bytes
                self.encoded_key = _normalize_fernet_key(raw_bytes)
                self.cipher = Fernet(self.encoded_key)

    def decrypt_bytes(self, enc_bytes: bytes) -> str:
        """Decrypts raw Fernet encrypted bytes into a plaintext string."""
        if self.cipher is None:
            raise ValueError(
                "SENTINEL_FERNET_KEY is not configured; set SENTINEL_FERNET_KEY or pass UPSTREAM_API_KEY."
            )
        return self.cipher.decrypt(enc_bytes.strip()).decode("latin1")

    def decrypt_file(self, file_path: str) -> str:
        """Reads and decrypts a Fernet encrypted key file."""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Encrypted key file not found at: {file_path}")
        with open(file_path, "rb") as f:
            content = f.read()
        return self.decrypt_bytes(content)

    def resolve_upstream_config(
        self,
        api_key: Optional[str] = None,
        key_file_path: Optional[str] = None,
        endpoint: Optional[str] = None,
        provider: Optional[str] = None,
        default_model: Optional[str] = None,
        default_embedding_model: Optional[str] = None,
        api_version: Optional[str] = None,
    ) -> UpstreamConfig:
        """Resolves upstream configuration from explicit args, key files, or environment variables."""
        if api_key is not None:
            resolved_key = api_key
        else:
            resolved_key = os.getenv("UPSTREAM_API_KEY")

        if resolved_key is None:
            target_file = key_file_path or os.getenv("SENTINEL_KEY_FILE", "/keys/oai_key.enc")
            try:
                if target_file and os.path.exists(target_file):
                    resolved_key = self.decrypt_file(target_file)
                elif os.path.exists(os.path.expanduser("~") + "/oai_key.enc"):
                    resolved_key = self.decrypt_file(os.path.expanduser("~") + "/oai_key.enc")
                else:
                    resolved_key = ""
            except Exception:
                resolved_key = ""

        resolved_provider = (provider or os.getenv("UPSTREAM_PROVIDER") or "openai").strip().lower()
        default_endpoint = DEFAULT_PROVIDER_ENDPOINTS.get(resolved_provider, "https://api.openai.com")
        resolved_endpoint = endpoint or os.getenv("UPSTREAM_ENDPOINT") or default_endpoint
        resolved_model = default_model or os.getenv("DEFAULT_MODEL", "gpt-4o-mini")
        resolved_embedding_model = default_embedding_model or os.getenv(
            "DEFAULT_EMBEDDING_MODEL", "text-embedding-3-large"
        )
        resolved_version = api_version or os.getenv("AZURE_API_VERSION", "2024-12-01-preview")

        return UpstreamConfig(
            api_key=resolved_key,
            endpoint=resolved_endpoint,
            provider=resolved_provider,
            default_model=resolved_model,
            default_embedding_model=resolved_embedding_model,
            api_version=resolved_version,
        )
