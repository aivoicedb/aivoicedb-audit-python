"""Command line: aivoicedb-audit [path] [--json] [--fix [--dry-run]]"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import CHECKED, __version__, find_ids, find_shutdowns, fix_text, fixable

SKIP_DIRS = {
    ".git", ".hg", ".next", ".tox", ".venv", "__pycache__", "build", "dist",
    "node_modules", "site-packages", "venv",
}  # fmt: skip
# Only this fixed tag is added to links, so AIVoiceDB can count visits from this tool.
SOURCE = "?src=py-report"
CALLUM = "5OSluWlAJntR1KG2pWaB"
MAX_BYTES = 2 * 1024 * 1024


# OneDrive and compressed files are reparse points too, but they are not links.
_LINK_REPARSE_TAGS: frozenset[int] = frozenset(
    tag
    for name in ("IO_REPARSE_TAG_SYMLINK", "IO_REPARSE_TAG_MOUNT_POINT")
    if (tag := getattr(stat, name, 0))
)


def is_link(path: Path) -> bool:
    """A symbolic link, or a Windows junction or mount point."""
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) in _LINK_REPARSE_TAGS


def walk(target: Path) -> Iterator[Path]:
    """Regular files under ``target``. Links and junctions are never followed."""
    if target.is_file():
        yield target
        return
    for folder, dirs, names in os.walk(target):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not is_link(Path(folder, d)))
        for name in sorted(names):
            path = Path(folder, name)
            if not is_link(path) and path.is_file():
                yield path


def read(path: Path) -> str | None:
    """The file's text, or None for large, binary or non-UTF-8 files."""
    if path.stat().st_size > MAX_BYTES:
        return None
    raw = path.read_bytes()
    if b"\0" in raw:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def save(path: Path, text: str) -> None:
    """Replace the file in one step, so a crash cannot leave half of it. Hard-linked copies stay as they were."""
    if not os.access(path, os.W_OK):
        raise PermissionError(f"{path} is read-only")
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".aivoicedb-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(text.encode("utf-8"))
        os.chmod(temp, stat.S_IMODE(path.stat().st_mode))
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def describe(item: dict[str, Any]) -> str:
    new = f"{item['replacement_name']} {item['replacement_id']}"
    if item["replacement_id"] == CALLUM:
        new += " (a Voice Library voice from a different publisher)"
    if item["status"] == "rerouted":
        return f"already returns a different voice, {item['now_returns']}. Choose one yourself"
    if item["replacement_id"] is None:
        return "had a December 31, 2026 expiry date. No replacement is listed, so choose one yourself"
    if item["status"] == "broken":
        return f"returns voice_not_found. Use {new}"
    return f"had a December 31, 2026 expiry date. Use {new}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="aivoicedb-audit",
        description="Find old ElevenLabs voice IDs in your files. Runs offline and needs no API key.",
        epilog="Exit codes: 0 nothing left to do, 1 IDs need attention, 2 error.",
    )
    parser.add_argument("path", nargs="?", default=".", help="file or folder (default: this folder)")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument("--fix", action="store_true", help="replace expiring IDs in place")
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 for OpenAI, Cartesia and Retell shutdowns too"
    )
    parser.add_argument("--dry-run", action="store_true", help="with --fix, show changes but write nothing")
    parser.add_argument("--version", action="version", version=f"{__version__} (IDs checked {CHECKED})")
    args = parser.parse_args(argv)
    if args.dry_run and not args.fix:
        parser.error("--dry-run needs --fix")

    # Old Windows consoles cannot print every file name.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    target = Path(args.path)
    if not target.exists():
        print(f"No such file or folder: {target}", file=sys.stderr)
        return 2
    if is_link(target) or not (target.is_file() or target.is_dir()):
        print(f"{target} is a link or special file. Give the real path instead.", file=sys.stderr)
        return 2

    scanned = 0
    changed: list[str] = []
    findings: list[dict[str, Any]] = []
    shutdowns: list[dict[str, Any]] = []
    try:
        for path in walk(target):
            text = read(path)
            if text is None:
                continue
            scanned += 1
            hits = find_ids(text)
            shutdowns += ({"file": str(path), **hit} for hit in find_shutdowns(text))
            write = args.fix and any(map(fixable, hits))
            if write:
                if not args.dry_run:
                    save(path, fix_text(text))
                changed.append(str(path))
            for hit in hits:
                fixed = write and not args.dry_run and fixable(hit)
                findings.append({"file": str(path), "fixed": fixed, "fixable": fixable(hit), **hit})
    except OSError as error:
        print(f"Could not finish: {error}", file=sys.stderr)
        if changed and not args.dry_run:
            print("Already changed: " + ", ".join(changed), file=sys.stderr)
        return 2

    code = 1 if any(not f["fixed"] for f in findings) or (args.strict and shutdowns) else 0
    if args.json:
        out: dict[str, Any] = {
            "scanned_files": scanned,
            "files_changed": 0 if args.dry_run else len(changed),
            "findings": findings,
            "shutdowns": shutdowns,
        }
        if args.dry_run:
            out.update(dry_run=True, files_would_change=len(changed))
        print(json.dumps(out, indent=2))
        return code

    for f in findings:
        note = f"changed to {f['replacement_name']} {f['replacement_id']}" if f["fixed"] else describe(f)
        print(f"{f['file']}:{f['line']}:{f['column']} {f['name']} {f['voice_id']} {note}")
    summary = f"{count(scanned, 'file')} scanned, {count(len(findings), 'old ID')} found"
    if args.fix:
        summary += f", {count(len(changed), 'file')} {'would change' if args.dry_run else 'changed'}"
    print(summary)
    if findings:
        print("The replacements are Voice Library voices, which need a paid ElevenLabs plan over the API.")
        print("Listen before you switch. How to fix each one:")
        for guide, name in {f["guide"]: f["name"].split()[0] for f in findings}.items():
            print(f"  {name:<9} {guide}{SOURCE}")
    if shutdowns:
        print(
            f"\nOther speech models and voices with a shutdown date: {len(shutdowns)}. Nothing is changed for you."
        )
        explained = set()
        for f in shutdowns:
            verb = "stopped" if f["stopped"] else "stops"
            print(
                f"{f['file']}:{f['line']}:{f['column']} {f['value']} {verb} {f['date_label']}"
                f" ({f['provider']}). Move to {f['move_to']}."
            )
            if (f["rule"], f["note"]) not in explained:
                explained.add((f["rule"], f["note"]))
                link = f["guide_url"] + SOURCE if "guide_url" in f else f["source"]
                print(f"    {f['note']} {link}")
        if not args.strict:
            print("These do not change the exit code. Add --strict to fail on them.")
    left = {f["voice_id"] for f in findings if not f["fixed"]} | {f["value"] for f in shutdowns}
    if len(left) >= 3 and not os.environ.get("CI"):
        print(
            "\nWant it done for you? AIVoiceDB sells a flat-price migration pull request: "
            "https://aivoicedb.com/services?for=dec31_migration_audit&src=py-report"
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
