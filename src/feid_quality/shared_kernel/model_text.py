"""Text to and from a language model, whatever it is about: what is sent is clipped to what a local model takes, and
an answer that must be JSON is read from wherever the model put it (alone, or in a ```json block)."""
from __future__ import annotations

import json
import re

MAX_PROMPT_CHARS = 14000


def clip(text: str, limit: int = MAX_PROMPT_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + '\n… [recortado]'


def json_object(answer: str):
    """The JSON object in a model's answer; ValueError when there is none or it does not parse."""
    fenced = re.search(r'```(?:json)?\s*(.*?)```', answer, flags=re.S)
    candidate = fenced.group(1) if fenced else answer
    start, end = candidate.find('{'), candidate.rfind('}')
    if start < 0 or end <= start:
        raise ValueError('La respuesta no contiene un objeto JSON')
    return json.loads(candidate[start:end + 1])
