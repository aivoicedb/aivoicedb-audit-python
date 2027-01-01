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
_IN_URL = re.compile(r"[?&]model=\Z")
_URL_END = re.compile(r"""["'`&\s]|\Z""")
_REST = re.compile(r"[ \t]*(?:#[^\n]*)?\r?(?:\n|\Z)")
_KEY = re.compile(r"\s*(?:-\s+)?(?:(?:export|ENV)\s+)?[\w.-]+\s*[:=]\s*", re.ASCII)
_ITEM = re.compile(r"\s*-\s+")
_MODEL_LIST = re.compile(
    r"(?:^|\n)[ \t]*(?:-[ \t]+)?[\w.-]*model[\w.-]*[ \t]*:[ \t]*(?:#[^\n]*)?\r?\n(?:[ \t]*(?:-[ \t]|#)[^\n]*\n)*\Z",
    re.IGNORECASE | re.ASCII,
)


def _is_value(text: str, start: int, end: int) -> bool:
    """A quoted value in code, the model in a URL, or the whole value of an .env or YAML line."""
    # Only nearby text is read, so one huge line stays fast.
    near = text[max(0, start - 2000) : start]
    at = near.rfind("\n")
    whole = at >= 0 or start <= 2000
    line_start = start - len(near) + at + 1
    quoted = near[-1:] in ("'", '"') and text[end : end + 1] == near[-1:]
    before = near[at + 1 : -1] if quoted else near[at + 1 :]
    after = text[end + quoted : end + 200]
    if quoted:
        if _BEFORE.search(before[-40:]) and _AFTER.match(after):
            return True
    elif _IN_URL.search(before) and _URL_END.match(after):
        return True
    if not whole or not _REST.match(after):
        return False
    if not quoted and _KEY.fullmatch(before):
        return True
    # A YAML list item counts when the list belongs to a model setting.
    return bool(_ITEM.fullmatch(before) and _MODEL_LIST.search(text[max(0, line_start - 2000) : line_start]))


# Floor division looks like a // comment, and **/*.js looks like the start of a block comment.
_TOKEN = re.compile(
    r"""\"\"\"|\'\'\'|```[^\n`]*|["'`]|(?<![*\w])/\*(?!\.)|<!--"""
    r"""|(?<!:)//(?![ \t]*(?:\d+[ \t]*[-+*/%]|(?:\d+|[A-Za-z_][\w.]*)[ \t]*[,)\]}]))[^\n]*|(?<![A-Za-z_.&/:=-])\#[^\n]*"""
    r"""|[{}()\[\],;]|\n[ \t]*(?:-[ \t]+)?|[\w$][\w$.@-]*(?:/[\w$.@-]+)*""",
    re.ASCII,
)
_BODY = {
    '"': re.compile(r"""[^"\\\n]*(?:\\[^\n][^"\\\n]*)*"""),
    "'": re.compile(r"""[^'\\\n]*(?:\\[^\n][^'\\\n]*)*"""),
    "`": re.compile(r"""[^`\\]*(?:\\[\s\S][^`\\]*)*"""),
}
_IS_KEY = re.compile(r"\s{0,20}(?:=(?![=>])|\??:(?!:))")
# voice_id: str = and voice_id: Optional[str] = still set voice_id.
_TYPED = re.compile(
    r"\s{0,20}\??:\s{0,20}[A-Za-z_][\w.]*(?:\[[^\]\n]{0,80}\]|<[^>\n]{0,80}>)?"
    r"(?:\s?\|\s?[A-Za-z_]\w*){0,5}\s{0,20}=(?![=>])",
    re.ASCII,
)
_BLOCK_TEXT = re.compile(r"[ \t]{0,20}[|>][-+\d]{0,2}[ \t]*(?:#[^\n]*)?(?=\r?\n|\n)", re.ASCII)
_LINE_START = re.compile(r"\n[ \t]*\Z")
_LINE_END = re.compile(r"[ \t]*(?:#[^\n]*)?\r?(?:\n|\Z)")
_JSON_TEXT = re.compile(r"\s*[\[{]")
_CHOSEN = re.compile(r"\?\s*\Z")
_INDEXED = re.compile(r"[\w$)\].]", re.ASCII)
_NO_VALUE = re.compile(r"(?:|null|Null|~|str|string|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*)\Z")
# A plain word is a value only when it looks like one, or is all a YAML line holds. In code it is a variable.
_PLAIN_VALUE = re.compile(r"openai-|11labs-|gpt-", re.IGNORECASE)
_RETELL_WORDS = re.compile(r"openai-[a-z]|voice_model", re.IGNORECASE)
_MODEL_HOME = {
    *("response_engine", "retell_llm", "conversation_flow", "model_config"),
    *("model_choice", "primary", "duplex", "llm"),
}
_SPEECH = re.compile(r"gpt-(?:live|realtime|4o-realtime|4o-mini-realtime)", re.IGNORECASE)
_VOICE_KEY = re.compile(r"voiceId\Z|voice_id\Z|[\s\S]*VOICE_ID\Z")
_OPENAI_VOICE = re.compile(r"openai-[\w-]{1,60}\Z", re.IGNORECASE | re.ASCII)
_LIVE = {f"openai-{name}".lower() for name in _DATA["live_voices"]}
_CHECK_MODEL = (
    "Agents on GPT Realtime or GPT Live keep their OpenAI voices. Check which model this agent uses."
)
_LIST = "fallback_voice_ids"


class _Block:
    """One pair of brackets, or one level of YAML indentation."""

    __slots__ = (
        *("backups", "beside", "call", "indent", "key", "list_key"),
        *("mains", "models", "more", "parent", "voice_models"),
    )

    def __init__(self, key: str, parent: _Block | None, indent: int | None, call: bool = False) -> None:
        self.key, self.parent, self.indent, self.call, self.list_key = key, parent, indent, call, ""
        self.more = False
        self.mains: list[tuple[int, str]] = []
        self.backups: list[tuple[int, str]] = []
        self.voice_models: list[tuple[int, str]] = []
        self.models: list[str] = []
        self.beside: list[str] = []

    def add(self, name: str, index: int, value: str) -> None:
        # os.getenv("VOICE_ID", ...) names a setting. Empty values and type names say nothing either.
        if _NO_VALUE.match(value):
            return
        owner = self
        while owner.parent and owner.call and owner.key == name:
            owner = owner.parent
        if _VOICE_KEY.match(name):
            owner.mains.append((index, value))
        elif name == _LIST:
            while owner.parent and owner.key == name:
                owner = owner.parent
            owner.backups.append((index, value))
        elif name == "voice_model":
            owner.voice_models.append((index, value))
        elif name in ("s2s_model", "model"):
            # A model counts for the block it is in and for the agent that block configures.
            block: _Block | None = owner
            while block:
                block.models.append(value)
                if block.key in ("retell_llm", "conversation_flow") and block.parent:
                    block.parent.beside.append(value)
                if block.key not in _MODEL_HOME:
                    break
                block = block.parent


def _skip_block_text(text: str, at: int, indent: int) -> int:
    """Where the plain text after ``prompt: |`` ends."""
    while at < len(text):
        end = text.find("\n", at + 1)
        end = len(text) if end < 0 else end
        row = text[at + 1 : end]
        if row.strip() and len(row) - len(row.lstrip()) <= indent:
            break
        at = end
    return at


def _read(text: str) -> tuple[list[_Block], list[tuple[int, int]]]:
    """Split a file into blocks, one per pair of brackets or level of indentation, and note what is not code."""
    top = _Block("", None, 0)
    blocks = [top]
    skipped: list[tuple[int, int]] = []
    blocked = {'"': 0, "'": 0, "`": 0}
    key = pending = ""
    yaml = False
    # Where each kind of comment next closes, and where the line ends, so no part is searched twice.
    ahead: dict[str, int] = {}

    def next_at(what: str, start: int) -> int:
        if ahead.get(what, -1) < start:
            found = text.find(what, start)
            ahead[what] = len(text) if found < 0 else found
        return ahead[what]

    at = 0

    def enter(name: str, indent: int | None, call: bool = False) -> _Block:
        blocks.append(_Block(name, top, indent, call))
        return blocks[-1]

    while match := _TOKEN.search(text, at):
        token, first, start, at = match[0], match[0][0], match.start(), match.end()
        if first == "\n":
            # Outside brackets, indentation groups settings the way YAML does.
            if top.indent is None or at >= len(text) or text[at] in "\r\n#":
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
        elif token in ("/*", "<!--"):
            closer = "*/" if token == "/*" else "-->"
            close = next_at(closer, at)
            # path: /v1/* is a route. In the middle of a line, a comment has to close on that line.
            alone = token != "/*" or _LINE_START.search(text[max(0, start - 200) : start])
            if close < len(text) and (alone or close < next_at("\n", at)):
                skipped.append((start, close))
                at = close + len(closer)
        elif first == "#" or token.startswith("//"):
            skipped.append((start, at))
        elif first in "{([":
            call = first == "(" or (first == "[" and bool(_INDEXED.match(text[start - 1])))
            top, key = enter(key or (top.key if top.call else ""), None, call), ""
        elif first in "})]":
            block: _Block | None = top
            while block and block.indent is not None:
                block = block.parent
            # After a call, as in getenv("A") or "b", the same setting goes on.
            key = block.key if block and block.call else ""
            if block and block.parent:
                top = block.parent
        elif first in ",;":
            top.more = True
            key = ""
        elif token.startswith("```"):
            # Each fenced example in Markdown is read on its own.
            top = _Block("", None, 0)
            blocks.append(top)
            key = pending = ""
        elif token in ('"""', "'''"):
            close = text.find(token, at)
            if close >= 0:
                skipped.append((start, close))
                at, key = close + 3, ""
        else:
            quoted = first in _BODY
            value, stop = token, at
            if quoted:
                if start < blocked[first]:
                    continue
                body = _BODY[first].match(text, at)
                stop = body.end() if body else at
                if text[stop : stop + 1] != first:
                    blocked[first] = stop
                    continue
                value = text[at:stop]
                # JSON inside a shell command or a template: read what is in it.
                stop += 1
                if first != '"' and _JSON_TEXT.match(value) and value.rstrip()[-1:] in ("]", "}"):
                    blocked[first] = stop
                    continue
                at = stop
            elif text[start - 1] in "\"'`":
                # A word right after a quote is the rest of a string that was never closed.
                key = ""
                continue
            colon = _TYPED.match(text, stop) or _IS_KEY.match(text, stop)
            if colon and not _CHOSEN.search(text[max(0, start - 20) : start]):
                key, pending, at = value.rsplit(".", 1)[-1], "", colon.end()
                yaml = text[at - 1] == ":"
                plain = _BLOCK_TEXT.match(text, at) if top.indent is not None else None
                if plain and top.indent is not None:
                    # prompt: | starts plain text that runs until the indentation ends.
                    end = _skip_block_text(text, plain.end(), top.indent)
                    skipped.append((at, end))
                    at, key = end, ""
                continue
            name = key or (top.key if top.key == _LIST or top.call else "")
            # Otherwise the setting may still follow, as in env.ID or "x". The first thing in a lookup is its name.
            whole = key and yaml and top.indent is not None and _LINE_END.match(text, stop)
            if name and (
                (quoted and (key or not top.call or top.more)) or whole or _PLAIN_VALUE.match(value)
            ):
                top.add(name, start + quoted, value)
    return blocks, skipped


def _retell_hits(blocks: list[_Block]) -> dict[int, tuple[str, dict[str, Any]]]:
    """Voices and voice models Retell is retiring, judged by the model set inside each agent's own block."""
    hits: dict[int, tuple[str, dict[str, Any]]] = {}
    retell = _RULES["retell-openai-voices"]
    for block in blocks:
        retired = [x for x in block.voice_models if x[1] in ("gpt-4o-mini-tts", "tts-1")]
        mains = [x for x in block.mains if _OPENAI_VOICE.match(x[1]) and x[1].lower() not in _LIVE]
        backups = [x for x in block.backups if _OPENAI_VOICE.match(x[1])]
        if not (retired or mains or backups):
            continue
        models = block.models
        if not models and block.key == "agent" and block.parent:
            # agent_override keeps the model beside the agent object, not inside it.
            models = block.parent.beside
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
    # Windows editors may start a file with an invisible mark. It still counts as a column.
    mark = text.startswith("\ufeff")
    text = text[mark:]
    models = list(_MODEL.finditer(text))
    if not models and not _RETELL_WORDS.search(text):
        return []
    blocks, skipped = _read("\n" + text)
    hits = _retell_hits(blocks)
    part = 0
    for match in models:
        # Comments, docstrings and blocks of plain text do not count.
        while part < len(skipped) and skipped[part][1] <= match.start() + 1:
            part += 1
        if part < len(skipped) and skipped[part][0] <= match.start():
            continue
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
                "column": index - seen + 1 + (mark and line == 1),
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
