"""Single-worker, session-scoped model credentials. Never persist or echo keys."""
import os
import time
from threading import Lock

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class ModelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    base_url: str = Field(min_length=1, max_length=512)
    model: str = Field(min_length=1, max_length=160)
    api_key: SecretStr = SecretStr("")

    @field_validator("model")
    @classmethod
    def check_model(cls, value):
        if any(word in value.lower() for word in ("rerank", "embedding")):
            raise ValueError("请使用对话生成模型")
        return value

    @field_validator("api_key")
    @classmethod
    def check_key(cls, value):
        key = value.get_secret_value()
        if len(key) > 4096 or not all(33 <= ord(c) <= 126 for c in key):
            raise ValueError("无效的密钥格式")
        return value

    @field_validator("base_url")
    @classmethod
    def check_url(cls, value):
        try:
            url = httpx.URL(value)
        except httpx.InvalidURL as exc:
            raise ValueError("无效的服务地址") from exc
        if (url.scheme not in ("http", "https") or not url.host or url.userinfo
                or url.query or url.fragment or "\\" in value or "@" in value):
            raise ValueError("请使用 HTTP 或 HTTPS 模型地址")
        return str(url).rstrip("/").removesuffix("/chat/completions").rstrip("/")

    def destination(self):
        endpoint = httpx.URL(self.base_url + "/chat/completions")
        # In Docker Desktop the user's local model runs on the host.
        host = os.getenv("MODEL_LOCAL_HOST")
        if host and endpoint.host in ("localhost", "127.0.0.1", "::1"):
            endpoint = endpoint.copy_with(host=host)
        key = self.api_key.get_secret_value()
        return endpoint, {"headers": {"Authorization": "Bearer " + key} if key else {}}


_sessions: dict[str, tuple[float, ModelSettings]] = {}
_lock = Lock()


def current(digest):
    with _lock:
        now = time.time()
        for key in [key for key, (expiry, _) in _sessions.items() if expiry <= now]:
            del _sessions[key]
        return _sessions.get(digest, (None, None))[1]


def remember(digest, expiry, settings):
    with _lock:
        _sessions[digest] = (expiry, settings)


def forget(digest):
    with _lock:
        _sessions.pop(digest, None)
