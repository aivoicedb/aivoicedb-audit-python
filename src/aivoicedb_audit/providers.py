"""Speech models and Retell voices that OpenAI, Cartesia or Retell have set a shutdown date for."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from importlib.resources import files
from typing import Any

_DATA = json.loads(files(__package__).joinpath("providers.json").read_text(encoding="utf-8"))
_RULES: dict[str, dict[str, Any]] = {rule["id"]: rule for rule in _DATA["rules"]}
_BY_MODEL = {model: rule for rule in _DATA["rules"] for model in rule["models"]}
# Longest first, so gpt-realtime-mini is never read as gpt-realtime.
_NAMES = "|".join(map(re.escape, sorted(_BY_MODEL, key=len, reverse=True)))
_MODEL = re.compile(
    rf"(?<![\w./-])(?:(?:openai|cartesia)/)?({_NAMES})(-\d{{4}}-\d{{2}}-\d{{2}})?(?![\w/-]|\.\d)", re.ASCII
)
_KEY = re.compile(r"\s*(?:-\s+)?(?:export\s+)?[\w.-]+\s*[:=]\s*")
_REST = re.compile(r"\s*(?:#.*)?")

_RETELL_MAIN = re.compile(
    r"""(?:voice_id|voiceId)["']?\s{0,20}[:=]\s{0,20}["'](openai-[\w-]{1,60})["']""", re.IGNORECASE
)
_RETELL_LIST = re.compile(r"""fallback_voice_ids["']?\s{0,20}[:=]\s{0,20}\[([^\]]{0,2000})\]""")
_RETELL_ITEM = re.compile(r"""["'](openai-[\w-]{1,60})["']""", re.IGNORECASE)
_RETELL_MODEL = re.compile(r"""voice_model["']?\s{0,20}[:=]\s{0,20}["'](gpt-4o-mini-tts|tts-1)["']""")
_SPEECH = re.compile(r"""(?:s2s_model|model)["']?\s{0,20}[:=]\s{0,20}["']gpt-(?:live|realtime)""")


def _is_value(text: str, start: int, end: int) -> bool:
    """A whole quoted value, or the whole value of an .env or YAML line. Prose does not count."""
    if start and text[start - 1] in "\"'" and text[end : end + 1] == text[start - 1]:
        return True
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    rest = text[end : len(text) if line_end < 0 else line_end].rstrip("\r")
    return bool(_KEY.fullmatch(text[max(line_start, start - 200) : start]) and _REST.fullmatch(rest))


def find_shutdowns(text: str, today: str | None = None) -> list[dict[str, Any]]:
    """Every dated model or Retell voice in ``text``, with its line and column (both start at 1).

    Nothing here is ever changed by ``--fix``.
    """
    today = today or datetime.now(timezone.utc).date().isoformat()
    hits: dict[int, tuple[str, dict[str, Any]]] = {}
    retell = _RULES["retell-openai-voices"]
    models = list(_RETELL_MODEL.finditer(text))
    for match in models:
        hits[match.start(1)] = (match[1], retell)
    # Agents on GPT Realtime or GPT Live keep their OpenAI voices.
    if models or not _SPEECH.search(text):
        for match in _RETELL_MAIN.finditer(text):
            hits[match.start(1)] = (match[1], retell)
        for block in _RETELL_LIST.finditer(text):
            for item in _RETELL_ITEM.finditer(block[1]):
                hits[block.start(1) + item.start(1)] = (item[1], retell)
    for match in _MODEL.finditer(text):
        if match.start() in hits or not _is_value(text, match.start(), match.end()):
            continue
        value = match[1] + (match[2] or "")
        hits[match.start()] = (value, {**_BY_MODEL[match[1]], **_DATA["snapshots"].get(value, {})})
    found = []
    line, seen = 1, 0
    for index, (value, rule) in sorted(hits.items()):
        line, seen = line + text.count("\n", seen, index), index
        found.append(
            {
                "line": line,
                "column": index - text.rfind("\n", 0, index),
                "provider": rule["provider"],
                "value": value,
                "rule": rule["id"],
                "date": rule["date"],
                "date_label": rule["dateLabel"],
                "stopped": rule["date"] < today,
                "move_to": rule["moveTo"],
                "note": rule["note"],
                "source": rule["source"],
            }
        )
    return found
