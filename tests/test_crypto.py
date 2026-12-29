import os
import tempfile
import base64
import unittest
from cryptography.fernet import Fernet
import ai_sentinel.crypto as crypto_mod
from ai_sentinel.crypto import FernetKeyManager


class TestFernetKeyManager(unittest.TestCase):
    def setUp(self):
        # Synthetic deterministic 32-byte test key (never a real credential)
        self.raw_key = b"0123456789abcdef0123456789abcdef"
        self.b64_key = Fernet.generate_key()
        self.fernet = Fernet(base64.urlsafe_b64encode(self.raw_key))
        self.test_secret = "sk-test-secret-synthetic-key-12345"
        self.encrypted_bytes = self.fernet.encrypt(self.test_secret.encode("latin1"))

    def test_no_hardcoded_default_fernet_key_exported(self):
        self.assertFalse(hasattr(crypto_mod, "DEFAULT_FERNET_KEY"))

    def test_decrypt_from_bytes_raw_32_byte_key(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        secret = manager.decrypt_bytes(self.encrypted_bytes)
        self.assertEqual(secret, self.test_secret)

    def test_decrypt_from_standard_44_byte_fernet_key_env(self):
        token = Fernet(self.b64_key).encrypt(self.test_secret.encode("utf-8"))
        prev = os.environ.get("SENTINEL_FERNET_KEY")
        try:
            os.environ["SENTINEL_FERNET_KEY"] = self.b64_key.decode("ascii")
            manager = FernetKeyManager()
            self.assertEqual(manager.decrypt_bytes(token), self.test_secret)
        finally:
            if prev is None:
                os.environ.pop("SENTINEL_FERNET_KEY", None)
            else:
                os.environ["SENTINEL_FERNET_KEY"] = prev

    def test_missing_fernet_key_fails_closed_on_decrypt(self):
        prev = os.environ.get("SENTINEL_FERNET_KEY")
        try:
            os.environ.pop("SENTINEL_FERNET_KEY", None)
            manager = FernetKeyManager()
            with self.assertRaises(ValueError):
                manager.decrypt_bytes(self.encrypted_bytes)
        finally:
            if prev is not None:
                os.environ["SENTINEL_FERNET_KEY"] = prev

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

    def test_missing_file_raises_file_not_found(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        with self.assertRaises(FileNotFoundError):
            manager.decrypt_file("/nonexistent/path/oai_key.enc")

    def test_portable_default_upstream_config(self):
        saved = {
            k: os.environ.pop(k, None)
            for k in ("UPSTREAM_PROVIDER", "UPSTREAM_ENDPOINT", "UPSTREAM_API_KEY", "SENTINEL_FERNET_KEY")
        }
        try:
            manager = FernetKeyManager()
            cfg = manager.resolve_upstream_config(api_key=self.test_secret)
            self.assertEqual(cfg.provider, "openai")
            self.assertEqual(cfg.endpoint, "https://api.openai.com")
            self.assertEqual(cfg.default_model, "gpt-4o-mini")

            cfg_azure = manager.resolve_upstream_config(api_key=self.test_secret, provider="azure")
            self.assertEqual(cfg_azure.provider, "azure")
            self.assertEqual(cfg_azure.endpoint, "")
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_upstream_config_resolution_explicit_azure(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        config = manager.resolve_upstream_config(
            api_key=self.test_secret,
            endpoint="https://example.openai.azure.com/",
            provider="azure",
            default_model="gpt-4o-mini",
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

    def test_upstream_router_ordered_first_match_and_fernet_keys(self):
        from ai_sentinel.crypto import UpstreamRouter

        manager = FernetKeyManager(fernet_key=self.raw_key)
        default_cfg = manager.resolve_upstream_config(
            api_key="sk-default-key",
            endpoint="https://primary.openai.azure.com/",
            provider="azure",
            api_version="2024-12-01-preview",
        )
        tts_secret = "sk-secondary-tts-key-999"
        tts_enc = self.fernet.encrypt(tts_secret.encode("latin1"))

        with tempfile.TemporaryDirectory() as tmpdir:
            tts_key_path = os.path.join(tmpdir, "oai_key_tts.enc")
            with open(tts_key_path, "wb") as f:
                f.write(tts_enc)

            routes_payload = {
                "upstreams": {
                    "azure-tts": {
                        "provider": "azure",
                        # Deliberately include full deployment path + query to test defensive normalization
                        "endpoint": "https://secondary.cognitiveservices.azure.com/openai/deployments/gpt-4o-mini-tts/audio/speech?api-version=2025-03-01-preview",
                        "key_file": tts_key_path,
                    },
                    "azure-eu2": {
                        "provider": "azure",
                        "endpoint": "https://eu2.openai.azure.com/",
                        "api_version": "2024-12-01-preview",
                        "api_key_env": "TEST_SENTINEL_EU2_KEY",
                    },
                },
                "routes": [
                    {"match": "gpt-4o-mini-tts", "upstream": "azure-tts"},
                    {"match": "gpt-5*", "upstream": "azure-eu2", "api_version": "2025-04-01-preview", "deployment": "gpt-5-prod"},
                    {"match": "*", "upstream": "default"},
                ],
            }
            routes_file = os.path.join(tmpdir, "sentinel_routes.json")
            with open(routes_file, "w", encoding="utf-8") as f:
                import json
                json.dump(routes_payload, f)

            prev_env = os.environ.get("TEST_SENTINEL_EU2_KEY")
            try:
                os.environ["TEST_SENTINEL_EU2_KEY"] = "sk-eu2-env-key"
                router: UpstreamRouter = manager.resolve_upstream_router(
                    default_cfg,
                    routes_file=routes_file,
                )

                # First rule wins for gpt-4o-mini-tts
                cfg_tts, dep_tts = router.resolve("gpt-4o-mini-tts")
                self.assertEqual(cfg_tts.endpoint, "https://secondary.cognitiveservices.azure.com")
                self.assertEqual(cfg_tts.api_version, "2025-03-01-preview")
                self.assertEqual(cfg_tts.api_key, tts_secret)
                self.assertEqual(dep_tts, "gpt-4o-mini-tts")

                # Wildcard rule with per-rule api_version & deployment override
                cfg_g5, dep_g5 = router.resolve("gpt-5-mini")
                self.assertEqual(cfg_g5.endpoint, "https://eu2.openai.azure.com/")
                self.assertEqual(cfg_g5.api_version, "2025-04-01-preview")
                self.assertEqual(cfg_g5.api_key, "sk-eu2-env-key")
                self.assertEqual(dep_g5, "gpt-5-prod")

                # Catch-all '*' routes tts-hd and chat models to built-in default
                cfg_hd, dep_hd = router.resolve("tts-hd")
                self.assertEqual(cfg_hd.endpoint, "https://primary.openai.azure.com/")
                self.assertEqual(cfg_hd.api_key, "sk-default-key")
                self.assertEqual(dep_hd, "tts-hd")

                self.assertEqual(router.route_patterns(), ["gpt-4o-mini-tts", "gpt-5*", "*"])
                self.assertTrue(router.has_any_live_key())
            finally:
                if prev_env is None:
                    os.environ.pop("TEST_SENTINEL_EU2_KEY", None)
                else:
                    os.environ["TEST_SENTINEL_EU2_KEY"] = prev_env

    def test_upstream_router_earlier_rule_overrides_later_rule_and_flat_shorthand(self):
        manager = FernetKeyManager(fernet_key=self.raw_key)
        default_cfg = manager.resolve_upstream_config(
            api_key="sk-default",
            endpoint="https://primary.openai.azure.com/",
            provider="azure",
        )
        # Earlier catch-all '*' overrides later specific rule (strict top-to-bottom first-match-wins)
        router = manager.resolve_upstream_router(
            default_cfg,
            routes_json='{"upstreams":{"alt":{"provider":"azure","endpoint":"https://alt.openai.azure.com","api_key":"sk-alt"}},"routes":[{"match":"*","upstream":"default"},{"match":"gpt-4o-mini-tts","upstream":"alt"}]}',
        )
        cfg, _ = router.resolve("gpt-4o-mini-tts")
        self.assertEqual(cfg.endpoint, "https://primary.openai.azure.com/")

        # Flat shorthand dict also works cleanly
        flat_router = manager.resolve_upstream_router(
            default_cfg,
            routes_json='{"gpt-4o-mini-tts":{"provider":"azure","endpoint":"https://flat.openai.azure.com","api_version":"2025-03-01-preview","api_key":"sk-flat"}}',
        )
        cfg_flat, _ = flat_router.resolve("gpt-4o-mini-tts")
        self.assertEqual(cfg_flat.endpoint, "https://flat.openai.azure.com")
        self.assertEqual(cfg_flat.api_key, "sk-flat")
        cfg_other, _ = flat_router.resolve("tts-hd")
        self.assertEqual(cfg_other.endpoint, "https://primary.openai.azure.com/")


if __name__ == "__main__":
    unittest.main()
