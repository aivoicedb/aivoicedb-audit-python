import json
import time
from pathlib import Path

import pytest

import aivoicedb_audit as audit
from aivoicedb_audit.cli import main

CASES = json.loads((Path(__file__).parent / "provider-cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=range(len(CASES)))
def test_shared_cases(case):
    # The npm CLI runs the same file, so the two tools cannot drift apart.
    got = [
        {
            **{k: f[k] for k in ("value", "provider", "line", "column")},
            "check": f["note"].startswith("Agents on GPT"),
        }
        for f in audit.find_shutdowns(case["text"], "2027-01-01")
    ]
    assert got == case["want"]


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


@pytest.mark.parametrize("end", ["\n", ""])
def test_a_large_file_is_read_quickly(end):
    start = time.perf_counter()
    body = "[" + ('{"model":"tts-1","voice_id":"openai-Alloy"},' + end) * 40000 + "{}]"
    assert len(audit.find_shutdowns(body)) == 80000
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize(
    "bit", ["/* ", '\\"', "\\`", "'", "{", "# ", "a: |\n", '""" ', "x: ", "'{" + "\\'{" * 9 + "' ", "<!-- "]
)
@pytest.mark.parametrize("wrap", ["", "`{", "'{"])
def test_odd_input_stays_fast(bit, wrap):
    start = time.perf_counter()
    audit.find_shutdowns(wrap + bit * (300_000 // len(bit)) + "}" + wrap[:1] + " voice_model")
    assert time.perf_counter() - start < 5


def test_guide_link_and_notes(tmp_path, capsys):
    (tmp_path / "a.json").write_text(
        '{"voice_id":"openai-Alloy","response_engine":{"model":"gpt-4o"}}', encoding="utf-8"
    )
    (tmp_path / "b.json").write_text('{"voice_id":"openai-Echo"}', encoding="utf-8")
    main([str(tmp_path)])
    out = capsys.readouterr().out
    assert out.count("https://aivoicedb.com/retell-jan-25") == 2
    assert out.count("Check which model") == 1
