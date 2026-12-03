import os
import tempfile
import base64
import unittest
from cryptography.fernet import Fernet
from ai_sentinel.crypto import FernetKeyManager, UpstreamConfig

class TestFernetKeyManager(unittest.TestCase):
    def setUp(self):
        self.raw_key = b'0123456789abcdef0123456789abcdef'
        self.fernet = Fernet(base64.urlsafe_b64encode(self.raw_key))
        self.test_secret = "sk-test-secret-azure-openai-key-12345"
        self.encrypted_bytes = self.fernet.encrypt(self.test_secret.encode('latin1'))

    def test_decrypt_from_bytes(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        secret = manager.decrypt_bytes(self.encrypted_bytes)
        self.assertEqual(secret, self.test_secret)

    def test_decrypt_from_file(self):
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(self.encrypted_bytes)
            temp_path = f.name

        try:
            manager = FernetKeyManager(fernet_key=self.raw_key)
            secret = manager.decrypt_file(temp_path)
            self.assertEqual(secret, self.test_secret)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_missing_file_raises_or_handles(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        with self.assertRaises(FileNotFoundError):
            manager.decrypt_file("/nonexistent/path/oai_key.enc")

    def test_upstream_config_resolution(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        config = manager.resolve_upstream_config(
            api_key=self.test_secret,
            endpoint="https://example.openai.azure.com/",
            provider="azure",
            default_model="gpt-4o-mini"
        )
        self.assertEqual(config.api_key, self.test_secret)
        self.assertEqual(config.endpoint, "https://example.openai.azure.com/")
        self.assertEqual(config.provider, "azure")
        self.assertEqual(config.default_model, "gpt-4o-mini")
        self.assertEqual(config.default_embedding_model, "text-embedding-3-large")

    def test_urlsafe_fernet_key_derivation_and_cross_decrypt(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        urlsafe_fernet = Fernet(base64.urlsafe_b64encode(self.raw_key))
        token = urlsafe_fernet.encrypt(self.test_secret.encode("latin1"))
        self.assertEqual(manager.decrypt_bytes(token), self.test_secret)
        # Ensure encoded key uses urlsafe base64 alphabet (no '+' or '/')
        self.assertNotIn(b"+", manager.encoded_key)
        self.assertNotIn(b"/", manager.encoded_key)

    def test_default_embedding_model_env_and_explicit_override(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        prev = os.environ.get("DEFAULT_EMBEDDING_MODEL")
        try:
            os.environ["DEFAULT_EMBEDDING_MODEL"] = "text-embedding-3-small"
            cfg_env = manager.resolve_upstream_config(api_key=self.test_secret)
            self.assertEqual(cfg_env.default_embedding_model, "text-embedding-3-small")

            cfg_explicit = manager.resolve_upstream_config(
                api_key=self.test_secret,
                default_embedding_model="custom-embed-deploy",
            )
            self.assertEqual(cfg_explicit.default_embedding_model, "custom-embed-deploy")
        finally:
            if prev is None:
                os.environ.pop("DEFAULT_EMBEDDING_MODEL", None)
            else:
                os.environ["DEFAULT_EMBEDDING_MODEL"] = prev

if __name__ == '__main__':
    unittest.main()
