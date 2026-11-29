"""Talking to an AI model over HTTP (platform/llm): OpenAI-compatible or Anthropic protocol."""
from __future__ import annotations

from feid_quality.platform.llm import transport

from ..application.model_access import ModelUnavailable


class HttpModelClient:
    def is_local(self, base_url: str) -> bool:
        return transport.is_local(base_url)

    def complete(self, config: dict, key: str | None, system: str, user: str, *, max_tokens: int,
                 image_b64: str | None = None, image_media_type: str = 'image/png') -> str:
        try:
            return transport.complete(transport.ModelEndpoint.from_config(config), key, system, user,
                                      max_tokens=max_tokens, image_b64=image_b64, image_media_type=image_media_type)
        except transport.ModelError as exc:
            raise ModelUnavailable(str(exc)) from exc
