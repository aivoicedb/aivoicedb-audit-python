"""Find and replace old ElevenLabs voice IDs. Offline, no dependencies."""

from __future__ import annotations

import json
import re
from importlib.resources import files
from typing import Any

from .providers import find_shutdowns

__version__ = "0.2.1"
__all__ = [
    "CHECKED",
    "DISCLOSURE",
    "find_ids",
    "find_shutdowns",
    "fix_text",
    "fixable",
    "lookup",
    "pick_voice",
]

_DATA = json.loads(files(__package__).joinpath("data.json").read_text(encoding="utf-8"))
_IDS: dict[str, dict[str, Any]] = _DATA["ids"]
_TOKEN = re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(_IDS) + r")(?![A-Za-z0-9_])")

#: The day the ID list was last checked against ElevenLabs.
CHECKED: str = _DATA["checked"]

DISCLOSURE = (
    "AIVoiceDB creates and promotes some catalog voices and may earn rewards when you use those voices."
)

# Our own pick for each job. ElevenLabs' replacements never come from this table.
_PICKS = {
    "ai-receptionist": "marcus",
    "audiobook": "colby",
    "explainer": "marcus",
    "horror": "dean",
    "history": "colby",
    "shorts": "tim-hook",
    "sleep-story": "summer",
    "true-crime": "jake",
}


def lookup(voice_id: str) -> dict[str, Any] | None:
    """What happens to an old ID, or None if it is not on the list.

    ``status`` is "expiring", "broken" (already returns voice_not_found) or
    "rerouted" (ElevenLabs already answers with a different voice, ``now_returns``).
    ``replacement_id`` is None when there is no listed replacement.
    """
    item = _IDS.get(voice_id)
    return {"voice_id": voice_id, **item} if item else None


def find_ids(text: str) -> list[dict[str, Any]]:
    """Every old ID in ``text``, with its line and column (both start at 1)."""
    found = []
    for number, line in enumerate(re.split(r"\r\n?|\n", text), 1):
        for match in _TOKEN.finditer(line):
            found.append(
                {"line": number, "column": match.start() + 1, "voice_id": match[0], **_IDS[match[0]]}
            )
    return found


def fixable(item: dict[str, Any]) -> bool:
    """Only expiring or broken IDs with a known replacement are changed for you."""
    return item["replacement_id"] is not None


def fix_text(text: str) -> str:
    """Swap expiring IDs for their replacements. IDs that need a person's choice stay."""

    def swap(match: re.Match[str]) -> str:
        item = _IDS[match[0]]
        return item["replacement_id"] if fixable(item) else match[0]

    return _TOKEN.sub(swap, text)


def pick_voice(use: str) -> dict[str, Any]:
    """An AIVoiceDB catalog voice for a job, such as "audiobook" or "ai-receptionist".

    These are our picks, not ElevenLabs' replacements. See DISCLOSURE.
    """
    try:
        slug = _PICKS[use]
    except KeyError:
        raise ValueError(f"Unknown use {use!r}. Choose from: {', '.join(sorted(_PICKS))}") from None
    voice_id, voice = next((i, v) for i, v in _DATA["voices"].items() if v["slug"] == slug)
    return {
        "voice_id": voice_id,
        "name": voice["name"],
        "best_for": voice["use"],
        "words_per_minute": voice["wpm"],
        "is_catalog": True,
        "paid_plan_required": True,
        "listen": f"https://aivoicedb.com/voices/{slug}",
        "disclosure": DISCLOSURE,
    }
