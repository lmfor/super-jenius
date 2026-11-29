"""One chat call, three providers. Grok, Claude, and GPT take the same job."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx

from super_jenius.settings import Settings


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, settings: Settings):
        ready = settings.llm_ready()
        if ready is None:
            raise LLMError("No LLM key is set.")
        self.provider, self.model, self.key = ready

    async def complete(self, system: str, user: str, *, images: list[Path] | None = None, max_tokens: int = 1200) -> str:
        images = images or []
        async with httpx.AsyncClient(timeout=60) as client:
            if self.provider == "anthropic":
                return await self._anthropic(client, system, user, images, max_tokens)
            return await self._openai_shape(client, system, user, images, max_tokens)

    async def _openai_shape(self, client: httpx.AsyncClient, system: str, user: str, images: list[Path], max_tokens: int) -> str:
        if self.provider == "xai":
            url = "https://api.x.ai/v1/chat/completions"
        else:
            url = "https://api.openai.com/v1/chat/completions"
        content: str | list[dict] = user
        if images:
            content = [{"type": "text", "text": user}]
            for path in images:
                content.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": _data_url(path)},
                    }
                )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "temperature": 0.1,
            "max_tokens": max_tokens,
        }
        response = await client.post(
            url,
            headers={"Authorization": f"Bearer {self.key}"},
            json=payload,
        )
        if response.status_code >= 400:
            raise LLMError(f"{self.provider} HTTP {response.status_code}: {response.text[:300]}")
        data = response.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected {self.provider} response") from exc

    async def _anthropic(self, client: httpx.AsyncClient, system: str, user: str, images: list[Path], max_tokens: int) -> str:
        blocks: list[dict] = [{"type": "text", "text": user}]
        for path in images:
            raw = path.read_bytes()
            blocks.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": base64.b64encode(raw).decode("ascii"),
                    },
                }
            )
        response = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": self.model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": [{"role": "user", "content": blocks}],
            },
        )
        if response.status_code >= 400:
            raise LLMError(f"anthropic HTTP {response.status_code}: {response.text[:300]}")
        data = response.json()
        parts = []
        for block in data.get("content", []):
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        if not parts:
            raise LLMError("Anthropic response had no text")
        return "\n".join(parts)


def _data_url(path: Path) -> str:
    suffix = path.suffix.lower()
    media = "image/png" if suffix == ".png" else "image/jpeg"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{media};base64,{encoded}"


def parse_json_block(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        text = text.rsplit("```", 1)[0]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise LLMError("Model did not return JSON")
    return json.loads(text[start : end + 1])
