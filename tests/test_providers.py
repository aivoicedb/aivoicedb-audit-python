import json
import time

import pytest

import aivoicedb_audit as audit
from aivoicedb_audit.cli import main


def values(text):
    return [
        (f["value"], f["provider"], f["line"], f["column"]) for f in audit.find_shutdowns(text, "2027-01-01")
    ]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ('x = {"model": "tts-1"}', [("tts-1", "OpenAI", 1, 16)]),
        ("A=1\r\nTTS_MODEL=tts-1-hd\r\n", [("tts-1-hd", "OpenAI", 2, 11)]),
        ("model: gpt-realtime-mini # old", [("gpt-realtime-mini", "OpenAI", 1, 8)]),
        ("model='openai/gpt-4o-mini-tts'", [("gpt-4o-mini-tts", "OpenAI", 1, 8)]),
        ('model_id="sonic-turbo-2025-03-07"', [("sonic-turbo-2025-03-07", "Cartesia", 1, 11)]),
        ('{"voice_id":"openai-Alloy"}', [("openai-Alloy", "Retell", 1, 14)]),
        ('{"fallback_voice_ids":["cartesia-Cimo","openai-Echo"]}', [("openai-Echo", "Retell", 1, 41)]),
        ('{"voice_model":"tts-1"}', [("tts-1", "Retell", 1, 17)]),
    ],
)
def test_finds(text, want):
    assert values(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "We used tts-1 before.",
        "# old: `tts-1`",
        '"gpt-realtime-2.1"',
        '"gpt-realtime-2.1-mini"',
        '"sonic-3.6"',
        '"sonic-3-2026-01-12"',
        '"https://example.com/tts-1"',
        '"my-tts-1"',
        '"tts-1-extra"',
        '{"voice_id":"openai-Marin","response_engine":{"s2s_model":"gpt-realtime-2.1"}}',
    ],
)
def test_leaves_alone(text):
    assert values(text) == []


def test_dates_decide_the_wording():
    assert [audit.find_shutdowns('"tts-1"', day)[0]["stopped"] for day in ("2027-01-06", "2027-01-07")] == [
        False,
        True,
    ]


def test_exit_code_and_fix(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    file = tmp_path / "a.py"
    file.write_text('a="tts-1"\nb="sonic-2"\n', encoding="utf-8")
    before = file.read_bytes()
    assert main([str(tmp_path)]) == 0
    assert "/services" not in capsys.readouterr().out
    assert main([str(tmp_path), "--strict", "--fix"]) == 1
    assert file.read_bytes() == before
    file.write_text('a="tts-1"\nb="sonic-2"\nc="gpt-realtime"\n', encoding="utf-8")
    capsys.readouterr()
    assert main([str(tmp_path)]) == 0
    assert capsys.readouterr().out.count("/services") == 1
    monkeypatch.setenv("CI", "true")
    main([str(tmp_path)])
    assert "/services" not in capsys.readouterr().out
    main([str(tmp_path), "--json"])
    assert len(json.loads(capsys.readouterr().out)["shutdowns"]) == 3


def test_a_large_file_is_read_quickly():
    start = time.perf_counter()
    assert len(audit.find_shutdowns('{"model":"tts-1","voice_id":"openai-Alloy"},\n' * 40000)) == 80000
    assert time.perf_counter() - start < 10
