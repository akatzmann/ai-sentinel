import os
import base64
from dataclasses import dataclass
from typing import Optional
from cryptography.fernet import Fernet

DEFAULT_FERNET_KEY = b'0123456789abcdef0123456789abcdef'

@dataclass
class UpstreamConfig:
    api_key: str
    endpoint: str
    provider: str = "azure"  # "azure", "openai", or "huggingface"
    default_model: str = "gpt-4o-mini"
    default_embedding_model: str = "text-embedding-3-large"
    api_version: str = "2024-12-01-preview"

class FernetKeyManager:
    """Decrypts and manages upstream credentials in memory without disk persistence."""
    
    def __init__(self, fernet_key: bytes = DEFAULT_FERNET_KEY):
        self.fernet_key = fernet_key
        self.encoded_key = base64.urlsafe_b64encode(self.fernet_key)
        self.cipher = Fernet(self.encoded_key)

    def decrypt_bytes(self, enc_bytes: bytes) -> str:
        """Decrypts raw Fernet encrypted bytes into a plaintext string."""
        return self.cipher.decrypt(enc_bytes.strip()).decode('latin1')

    def decrypt_file(self, file_path: str) -> str:
        """Reads and decrypts a Fernet encrypted key file."""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Encrypted key file not found at: {file_path}")
        with open(file_path, 'rb') as f:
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
        api_version: Optional[str] = None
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

        resolved_endpoint = (
            endpoint
            or os.getenv("UPSTREAM_ENDPOINT")
            or "https://example.openai.azure.com/"
        )
        resolved_provider = provider or os.getenv("UPSTREAM_PROVIDER", "azure")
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
            api_version=resolved_version
        )
