import os
import tempfile
import base64
import unittest
from cryptography.fernet import Fernet
from ai_sentinel.crypto import FernetKeyManager, UpstreamConfig

class TestFernetKeyManager(unittest.TestCase):
    def setUp(self):
        self.raw_key = b'0123456789abcdef0123456789abcdef'
        self.fernet = Fernet(base64.b64encode(self.raw_key))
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

if __name__ == '__main__':
    unittest.main()
