"""Cliente HTTP mínimo da API, usado pela CLI e pelo servidor MCP."""

import os
from pathlib import Path
from typing import Any

import httpx

ENV = Path(__file__).resolve().parent / ".env"


def setting(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ[name]
    if ENV.is_file():
        for line in ENV.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip()
    return default


class ApiError(Exception):
    pass


def call(method: str, path: str, *, params: dict | None = None, body: Any = None) -> Any:
    url = setting("LINGUE_API_URL", "http://127.0.0.1:8790").rstrip("/")
    params = {k: v for k, v in (params or {}).items() if v is not None}
    try:
        r = httpx.request(method, f"{url}/api/v1{path}", params=params, json=body, timeout=60,
                          headers={"Authorization": f"Bearer {setting('LINGUE_API_TOKEN')}"})
    except httpx.HTTPError as e:
        raise ApiError(f"A API não respondeu em {url} ({e}). Ela está no ar? docker-compose up -d") from None
    if r.is_success:
        return r.json()
    try:
        data = r.json()
    except ValueError:
        raise ApiError(f"HTTP {r.status_code}") from None
    lines = [f"{i['path']}: {i['message']}" for i in data.get("issues", [])]
    raise ApiError("\n".join([str(data.get("detail", r.status_code)), *lines]))
