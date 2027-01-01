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
    rf"(?<![\w./-])(?:(openai|cartesia)/)?({_NAMES})(-\d{{4}}-\d{{2}}-\d{{2}})?(?![\w/-]|\.\d)", re.ASCII
)

_BEFORE = re.compile(
    r"(?:^|[\n=:(\[{,?|&+>]|\b(?:return|case|or|and|else|in|default|yield)|(?:^|\s)--?[a-zA-Z][\w-]*)\s*\Z",
    re.ASCII,
)
_AFTER = re.compile(r"""\s*(?:\Z|[^\w\s"'`]|(?<=\n)|(?:if|else|or|and|as|for)\b)""", re.ASCII)
_COMMENT = re.compile(r"^\s*(?:#|//|/?\*|<!--)|\s(?:#|//)\s")
_STRINGS = re.compile(r""""[^"\\\n]*(?:\\.[^"\\\n]*)*"|'[^'\\\n]*(?:\\.[^'\\\n]*)*'""")
_REST = re.compile(r"[ \t]*(?:#[^\n]*)?\r?(?:\n|\Z)")
_KEY = re.compile(r"\s*(?:-\s+)?(?:export\s+)?[\w.-]+\s*[:=]\s*", re.ASCII)
_ITEM = re.compile(r"\s*-\s+")
_MODEL_LIST = re.compile(
    r"(?:^|\n)[ \t]*(?:-[ \t]+)?[\w.-]*model[\w.-]*[ \t]*:[ \t]*(?:#[^\n]*)?\r?\n(?:[ \t]*-[ \t][^\n]*\n)*\Z",
    re.IGNORECASE | re.ASCII,
)


def _is_value(text: str, start: int, end: int) -> bool:
    """A quoted value in code, or the whole value of an .env or YAML line. Prose and comments do not count."""
    # Only nearby text is read, so one huge line stays fast.
    near = text[max(0, start - 2000) : start]
    at = near.rfind("\n")
    whole = at >= 0 or start <= 2000
    line_start = start - len(near) + at + 1
    quoted = near[-1:] in ("'", '"') and text[end : end + 1] == near[-1:]
    before = near[at + 1 : -1] if quoted else near[at + 1 :]
    after = text[end + quoted : end + 200]
    if quoted:
        if whole and _COMMENT.search(_STRINGS.sub("", before)):
            return False
        if _BEFORE.search(before[-40:]) and _AFTER.match(after):
            return True
    if not whole or not _REST.match(after):
        return False
    if not quoted and _KEY.fullmatch(before):
        return True
    # A YAML list item counts when the list belongs to a model setting.
    return bool(_ITEM.fullmatch(before) and _MODEL_LIST.search(text[max(0, line_start - 2000) : line_start]))


_TOKEN = re.compile(
    r'''"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"[^"\\\n]*(?:\\.[^"\\\n]*)*"|'[^'\\\n]*(?:\\.[^'\\\n]*)*\''''
    r"""|`[^`\\]*(?:\\[\s\S][^`\\]*)*`|/\*[\s\S]*?\*/|(?<!:)//[^\n]*|(?<!\S)\#[^\n]*"""
    r"""|[{}()\[\],;]|\n[ \t]*(?:-[ \t]+)?|[\w$][\w$./@-]*""",
    re.ASCII,
)
_IS_KEY = re.compile(r"\s{0,20}(?:=(?![=>])|:(?!:))")
_MODEL_HOME = {
    *("response_engine", "retell_llm", "conversation_flow", "model_config"),
    *("model_choice", "primary", "duplex", "llm"),
}
_SPEECH = re.compile(r"gpt-(?:live|realtime|4o-realtime|4o-mini-realtime)", re.IGNORECASE)
_VOICE_KEY = re.compile(r"voiceId\Z|voice_id\Z|.*VOICE_ID\Z")
_OPENAI_VOICE = re.compile(r"openai-[\w-]{1,60}\Z", re.IGNORECASE | re.ASCII)
_LIVE = {f"openai-{name}".lower() for name in _DATA["live_voices"]}
_CHECK_MODEL = (
    "Agents on GPT Realtime or GPT Live keep their OpenAI voices. Check which model this agent uses."
)
_LIST = "fallback_voice_ids"


class _Block:
    """One pair of brackets, or one level of YAML indentation."""

    __slots__ = (
        "backups",
        "beside",
        "indent",
        "key",
        "list_key",
        "mains",
        "models",
        "parent",
        "voice_models",
    )

    def __init__(self, key: str, parent: _Block | None, indent: int | None) -> None:
        self.key, self.parent, self.indent, self.list_key = key, parent, indent, ""
        self.mains: list[tuple[int, str]] = []
        self.backups: list[tuple[int, str]] = []
        self.voice_models: list[tuple[int, str]] = []
        self.models: list[str] = []
        self.beside: list[str] = []

    def add(self, name: str, index: int, value: str) -> None:
        block: _Block | None = self
        if _VOICE_KEY.match(name):
            self.mains.append((index, value))
        elif name == _LIST:
            owner = self
            while owner.parent and owner.key == name:
                owner = owner.parent
            owner.backups.append((index, value))
        elif name == "voice_model":
            self.voice_models.append((index, value))
        elif name in ("s2s_model", "model"):
            # A model counts for the block it is in and for the agent that block configures.
            while block:
                block.models.append(value)
                if block.key in ("retell_llm", "conversation_flow") and block.parent:
                    block.parent.beside.append(value)
                if block.key not in _MODEL_HOME:
                    break
                block = block.parent


def _blocks(text: str) -> list[_Block]:
    top = _Block("", None, 0)
    blocks = [top]
    key = pending = ""

    def enter(name: str, indent: int | None) -> _Block:
        blocks.append(_Block(name, top, indent))
        return blocks[-1]

    for match in _TOKEN.finditer(text):
        token, first, end = match[0], match[0][0], match.end()
        if first == "\n":
            # Outside brackets, indentation groups settings the way YAML does.
            if top.indent is None or end >= len(text) or text[end] in "\r\n#":
                continue
            lead = token[1:]
            dash = lead.find("-")
            column = len(lead) if dash < 0 else dash
            pending, key = key or pending, ""
            while top.parent and top.indent is not None and top.indent > column:
                top = top.parent
            if top.indent is not None and top.indent < column:
                top, pending = enter(pending, column), ""
            if dash >= 0:
                # A list may start at the same column as its key.
                top.list_key = pending or top.list_key
                top = enter(top.list_key or top.key, len(lead))
            else:
                top.list_key = ""
            pending = ""
        elif first == "#" or token.startswith(("//", "/*")):
            continue
        elif first in "{([":
            top, key = enter(key, None), ""
        elif first in "})]":
            block: _Block | None = top
            while block and block.indent is not None:
                block = block.parent
            if block and block.parent:
                top = block.parent
            key = ""
        elif first in ",;":
            key = ""
        else:
            quoted = first in "\"'`"
            if (quoted and len(token) > 5 and token.startswith(first * 3)) or (
                # A word right after a quote is the rest of a string that was never closed.
                not quoted and text[match.start() - 1] in "\"'`"
            ):
                key = ""
                continue
            value = token[1:-1] if quoted else token
            if _IS_KEY.match(text, end):
                key, pending = value.rsplit(".", 1)[-1], ""
                continue
            if key or top.key == _LIST:
                top.add(key or top.key, match.start() + quoted, value)
            key = ""
    return blocks


def _retell_hits(source: str) -> dict[int, tuple[str, dict[str, Any]]]:
    """Voices and voice models Retell is retiring, judged by the model set inside each agent's own block."""
    hits: dict[int, tuple[str, dict[str, Any]]] = {}
    if not re.search(r"openai-[a-z]|voice_model", source, re.IGNORECASE):
        return hits
    retell = _RULES["retell-openai-voices"]
    for block in _blocks("\n" + source):
        retired = [x for x in block.voice_models if x[1] in ("gpt-4o-mini-tts", "tts-1")]
        mains = [x for x in block.mains if _OPENAI_VOICE.match(x[1]) and x[1].lower() not in _LIVE]
        backups = [x for x in block.backups if _OPENAI_VOICE.match(x[1])]
        if not (retired or mains or backups):
            continue
        models = block.models + (block.parent.beside if block.parent else [])
        speech = any(map(_SPEECH.match, models)) or any(x[1].lower() in _LIVE for x in block.mains)
        several = len(block.mains) > 1
        if speech and not retired and not several:
            continue
        known = models or retired or (block.mains and not _OPENAI_VOICE.match(block.mains[0][1]))
        rule = {**retell, "note": _CHECK_MODEL} if several or speech or not known else retell
        for index, value in retired + mains + backups:
            hits[index - 1] = (value, rule)
    return hits


def find_shutdowns(text: str, today: str | None = None) -> list[dict[str, Any]]:
    """Every dated model or Retell voice in ``text``, with its line and column (both start at 1).

    Nothing here is ever changed by ``--fix``.
    """
    today = today or datetime.now(timezone.utc).date().isoformat()
    hits = _retell_hits(text)
    for match in _MODEL.finditer(text):
        rule = _BY_MODEL[match[2]]
        if match.start() in hits or (match[1] and match[1] != rule["provider"].lower()):
            continue
        if not _is_value(text, match.start(), match.end()):
            continue
        value = match[2] + (match[3] or "")
        hits[match.start()] = (value, {**rule, **_DATA["snapshots"].get(value, {})})
    found = []
    line, seen = 1, 0
    line_end = text.find("\n")
    for index, (value, rule) in sorted(hits.items(), key=lambda hit: hit[0]):
        while -1 < line_end < index:
            line, seen = line + 1, line_end + 1
            line_end = text.find("\n", seen)
        note = rule["note"]
        if rule["id"] == "openai-speech-models":
            note += " Ignore this if you call your own OpenAI-compatible server."
        found.append(
            {
                "line": line,
                "column": index - seen + 1,
                "provider": rule["provider"],
                "value": value,
                "rule": rule["id"],
                "date": rule["date"],
                "date_label": rule["dateLabel"],
                "stopped": rule["date"] < today,
                "move_to": rule["moveTo"],
                "note": note,
                "source": rule["source"],
                **({"guide_url": "https://aivoicedb.com" + rule["page"]} if "page" in rule else {}),
            }
        )
    return found
