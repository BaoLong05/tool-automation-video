"""Ask an LLM (through LiteLLM, or Claude Code for a Claude plan) for JSON and validate it with a Pydantic model."""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

log = logging.getLogger("llm")
PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
M = TypeVar("M", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class LLMLimitError(LLMError):
    """The plan's usage limit is reached: worth trying again later, nothing is wrong."""


def prompt(name: str, **values) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").format(**values)


ModelCfg = tuple  # (litellm model string, api key or None, api base or None)


def _complete(text: str, cfg: ModelCfg) -> str:
    model, key, base = cfg
    if model.startswith("claude_code/"):
        from . import claude_code
        return claude_code.complete(text, model.split("/", 1)[1])
    import litellm  # imported lazily: slow to import, and tests replace this function

    try:
        # No temperature/top_p: current Claude models answer 400 when they are sent.
        # Claude thinks before answering, so leave room for that plus the JSON itself.
        extra = {"max_tokens": 16000} if model.startswith("anthropic/") else {}
        resp = litellm.completion(model=model, api_key=key, api_base=base, timeout=240,
                                  messages=[{"role": "user", "content": text}], **extra)
    except Exception as e:  # make provider errors readable in the UI / Telegram
        msg = str(e).replace(key, "<key>") if key else str(e)
        raise LLMError(f"Gọi AI ({model}) lỗi: {type(e).__name__}: {msg[:300]}") from None
    return resp.choices[0].message.content or ""


def extract_json(text: str) -> dict:
    """Take the JSON object out of a reply, also when it is wrapped in ``` fences or prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("không thấy JSON trong câu trả lời")
    return json.loads(text[start:end + 1])


def ask_json(text: str, model_cls: type[M], cfg: ModelCfg, attempts: int = 3) -> M:
    last = ""
    for i in range(attempts):
        raw = _complete(text if i == 0 else
                        f"{text}\n\nLần trước bạn trả về JSON sai ({last}). Chỉ trả về JSON hợp lệ đúng schema.",
                        cfg)
        try:
            return model_cls.model_validate(extract_json(raw))
        except (ValueError, ValidationError) as e:
            last = str(e).splitlines()[0][:200]
            log.warning("LLM trả JSON sai (lần %s): %s", i + 1, last)
    raise LLMError(f"AI trả về JSON sai sau {attempts} lần: {last}")
