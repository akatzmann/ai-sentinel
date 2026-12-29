import base64
import fnmatch
import json
import os
import sys
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import parse_qs, urlparse
from cryptography.fernet import Fernet


DEFAULT_PROVIDER_ENDPOINTS = {
    "openai": "https://api.openai.com",
    "huggingface": "https://router.huggingface.co",
    "azure": "",
}


def normalize_endpoint(endpoint: str, provider: str = "azure") -> Tuple[str, Optional[str]]:
    """Normalizes an upstream endpoint URL, stripping accidental Azure deployment/query suffixes.

    Returns (clean_endpoint, extracted_api_version_or_none).
    """
    raw = (endpoint or "").strip()
    if not raw:
        return "", None
    parsed = urlparse(raw)
    extracted_version: Optional[str] = None
    if parsed.query:
        qs = parse_qs(parsed.query)
        ver_list = qs.get("api-version") or qs.get("api_version")
        if ver_list and ver_list[0].strip():
            extracted_version = ver_list[0].strip()
    if provider == "azure" and parsed.scheme and parsed.netloc:
        lower_path = (parsed.path or "").lower()
        if "/openai/" in lower_path or parsed.query:
            return f"{parsed.scheme}://{parsed.netloc}", extracted_version
    return raw, extracted_version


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


@dataclass(frozen=True)
class RouteRule:
    match: str
    upstream_name: str
    config: UpstreamConfig
    deployment: Optional[str] = None


class UpstreamRouter:
    """Ordered first-match-wins model router across one or more upstream endpoints."""

    def __init__(
        self,
        default_config: UpstreamConfig,
        upstreams: Optional[Dict[str, UpstreamConfig]] = None,
        rules: Optional[List[RouteRule]] = None,
    ) -> None:
        self.default_config = default_config
        self.upstreams: Dict[str, UpstreamConfig] = {"default": default_config}
        if upstreams:
            self.upstreams.update(upstreams)
        self.rules: List[RouteRule] = list(rules or [])

    def resolve(self, model: str) -> Tuple[UpstreamConfig, str]:
        """Evaluates ordered rules top-to-bottom (first match wins) using fnmatch globs."""
        target = (model or "").strip()
        norm = target.lower()
        for rule in self.rules:
            if fnmatch.fnmatchcase(norm, rule.match.lower()):
                return rule.config, (rule.deployment or target)
        return self.default_config, target

    def route_patterns(self) -> List[str]:
        """Returns sanitized pattern names only (never endpoints or keys)."""
        return [rule.match for rule in self.rules]

    def has_any_live_key(self) -> bool:
        """Returns True if the default config or any configured route has a usable key + endpoint."""
        candidates: List[UpstreamConfig] = [self.default_config, *(r.config for r in self.rules)]
        for cfg in candidates:
            if cfg.api_key and (cfg.provider != "azure" or cfg.endpoint):
                return True
        return False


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

    def _decrypt_route_key_file(self, raw_path: str) -> str:
        expanded = os.path.expanduser(raw_path.strip())
        base = os.path.basename(expanded)
        candidates = [expanded]
        if base:
            candidates.append(f"/keys/routes/{base}")
            candidates.append(f"/keys/{base}")
        for cand in candidates:
            if cand and os.path.isfile(cand):
                return self.decrypt_file(cand)
        raise FileNotFoundError(f"Encrypted route key file not found for {raw_path!r} (checked {candidates})")

    def _build_route_upstream(self, spec: Dict[str, Any], fallback: UpstreamConfig) -> UpstreamConfig:
        provider = str(spec.get("provider") or fallback.provider or "openai").strip().lower()
        raw_endpoint = spec.get("endpoint")
        if raw_endpoint is not None and str(raw_endpoint).strip():
            endpoint, extracted_ver = normalize_endpoint(str(raw_endpoint), provider=provider)
        else:
            endpoint, extracted_ver = fallback.endpoint, None

        api_version = str(
            spec.get("api_version") or extracted_ver or fallback.api_version or "2024-12-01-preview"
        ).strip()

        if "api_key" in spec and spec["api_key"] is not None:
            resolved_key = str(spec["api_key"]).strip()
        elif "api_key_env" in spec and str(spec["api_key_env"] or "").strip():
            env_name = str(spec["api_key_env"]).strip()
            resolved_key = (os.getenv(env_name) or "").strip()
        elif "key_file" in spec and str(spec["key_file"] or "").strip():
            resolved_key = self._decrypt_route_key_file(str(spec["key_file"]))
        else:
            resolved_key = fallback.api_key

        return UpstreamConfig(
            api_key=resolved_key,
            endpoint=endpoint,
            provider=provider,
            default_model=str(spec.get("default_model") or fallback.default_model),
            default_embedding_model=str(
                spec.get("default_embedding_model") or fallback.default_embedding_model
            ),
            api_version=api_version,
        )

    def resolve_upstream_router(
        self,
        default_config: UpstreamConfig,
        *,
        routes_file: Optional[str] = None,
        routes_json: Optional[str] = None,
    ) -> UpstreamRouter:
        """Loads optional multi-endpoint routing rules into an ordered first-match UpstreamRouter."""
        raw_payload: Optional[Dict[str, Any]] = None
        inline_raw = routes_json if routes_json is not None else os.getenv("SENTINEL_ROUTES_JSON")
        file_raw = routes_file if routes_file is not None else os.getenv("SENTINEL_ROUTES_FILE")

        if inline_raw and inline_raw.strip():
            parsed = json.loads(inline_raw)
            if not isinstance(parsed, dict):
                raise ValueError("SENTINEL_ROUTES_JSON must be a JSON object")
            raw_payload = parsed
        else:
            target_file = os.path.expanduser(file_raw.strip()) if file_raw and file_raw.strip() else ""
            if not target_file and os.path.isfile("/keys/routes.json"):
                target_file = "/keys/routes.json"
            if target_file:
                if not os.path.isfile(target_file):
                    raise FileNotFoundError(f"Routes file not found at: {target_file}")
                with open(target_file, "r", encoding="utf-8") as fh:
                    parsed = json.load(fh)
                if not isinstance(parsed, dict):
                    raise ValueError("Routes file must contain a JSON object")
                raw_payload = parsed

        if not raw_payload:
            return UpstreamRouter(default_config=default_config)

        upstreams: Dict[str, UpstreamConfig] = {"default": default_config}
        rules: List[RouteRule] = []

        if "upstreams" in raw_payload or "routes" in raw_payload:
            raw_upstreams = raw_payload.get("upstreams") or {}
            if not isinstance(raw_upstreams, dict):
                raise ValueError("'upstreams' must be a JSON object")
            for name, spec in raw_upstreams.items():
                if not isinstance(name, str) or not isinstance(spec, dict):
                    continue
                upstreams[name.strip()] = self._build_route_upstream(spec, default_config)

            raw_routes = raw_payload.get("routes") or []
            if isinstance(raw_routes, dict):
                normalized_entries: List[Dict[str, Any]] = []
                for pat, target in raw_routes.items():
                    if isinstance(target, str):
                        normalized_entries.append({"match": pat, "upstream": target})
                    elif isinstance(target, dict):
                        normalized_entries.append({"match": pat, **target})
            elif isinstance(raw_routes, list):
                normalized_entries = [item for item in raw_routes if isinstance(item, dict)]
            else:
                raise ValueError("'routes' must be a JSON list or object")

            for entry in normalized_entries:
                pattern = str(entry.get("match") or "").strip()
                if not pattern:
                    continue
                upstream_name = str(entry.get("upstream") or "default").strip()
                base_cfg = upstreams.get(upstream_name)
                if base_cfg is None:
                    raise ValueError(f"Route {pattern!r} references unknown upstream {upstream_name!r}")
                # Allow optional per-rule api_version / endpoint / deployment overrides
                rule_cfg = base_cfg
                override_ver = str(entry.get("api_version") or "").strip()
                if override_ver and override_ver != base_cfg.api_version:
                    rule_cfg = replace(rule_cfg, api_version=override_ver)
                deployment = str(entry.get("deployment") or "").strip() or None
                rules.append(
                    RouteRule(
                        match=pattern,
                        upstream_name=upstream_name,
                        config=rule_cfg,
                        deployment=deployment,
                    )
                )
        else:
            # Flat shorthand: {"gpt-4o-mini-tts": {"provider": "azure", "endpoint": "...", ...}}
            for pattern, spec in raw_payload.items():
                if not isinstance(pattern, str) or not isinstance(spec, dict):
                    continue
                pat = pattern.strip()
                if not pat:
                    continue
                cfg = self._build_route_upstream(spec, default_config)
                deployment = str(spec.get("deployment") or "").strip() or None
                upstreams[pat] = cfg
                rules.append(RouteRule(match=pat, upstream_name=pat, config=cfg, deployment=deployment))

        return UpstreamRouter(default_config=default_config, upstreams=upstreams, rules=rules)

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
        raw_endpoint = endpoint or os.getenv("UPSTREAM_ENDPOINT") or default_endpoint
        resolved_endpoint, extracted_ver = normalize_endpoint(raw_endpoint, provider=resolved_provider)
        resolved_model = default_model or os.getenv("DEFAULT_MODEL", "gpt-4o-mini")
        resolved_embedding_model = default_embedding_model or os.getenv(
            "DEFAULT_EMBEDDING_MODEL", "text-embedding-3-large"
        )
        resolved_version = api_version or os.getenv("AZURE_API_VERSION") or extracted_ver or "2024-12-01-preview"

        return UpstreamConfig(
            api_key=resolved_key,
            endpoint=resolved_endpoint,
            provider=resolved_provider,
            default_model=resolved_model,
            default_embedding_model=resolved_embedding_model,
            api_version=resolved_version,
        )
