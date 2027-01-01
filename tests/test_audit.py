import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import aivoicedb_audit as audit
from aivoicedb_audit.cli import is_link, main

SARAH, TALIA = "EXAVITQu4vr4xnSDxMaL", "OZ0L6eISlOejga3XjDFt"
RACHEL, ADAM = "21m00Tcm4TlvDq8ikWAM", "pNInz6obpgDQGcFmaJgB"
CLYDE = "2EiwWnXFnvU5JabPnv8n"  # rerouted, and the ID it goes to is known
CALLUM, DEAD, CALLUM_OK = "N2lVS1w4EtoT3dr4eOWO", "fs2OqxduwXgp9foh2xjK", "5OSluWlAJntR1KG2pWaB"


def test_data_is_well_formed():
    ids = audit._IDS
    assert len(ids) == 54
    for voice_id, item in ids.items():
        assert len(voice_id) == 20 and voice_id.isalnum()
        new = item["replacement_id"]
        assert new is None or (len(new) == 20 and new.isalnum() and new not in ids)
        assert bool(new) == bool(item["replacement_name"])
        if item["status"] == "rerouted":
            assert new is None and item["now_returns"]
        else:
            assert new or item["name"] in ("Adam", "Bella")
        assert item["guide"].startswith("https://aivoicedb.com/")
    statuses = [i["status"] for i in ids.values()]
    assert (statuses.count("expiring"), statuses.count("broken"), statuses.count("rerouted")) == (21, 1, 32)


def test_the_dead_callum_id_is_never_a_replacement():
    assert audit.lookup(CALLUM)["replacement_id"] == audit.lookup(DEAD)["replacement_id"] == CALLUM_OK
    assert DEAD not in [i["replacement_id"] for i in audit._IDS.values()]


def test_find_reports_position_and_needs_whole_ids():
    hits = audit.find_ids(f'a\r\nvoice = "{SARAH}"\rx\n')
    assert [(h["line"], h["column"], h["name"]) for h in hits] == [(2, 10, "Sarah")]
    for text in (f"x{SARAH}", f"{SARAH}9", f"_{SARAH}", SARAH.lower(), TALIA, ""):
        assert audit.find_ids(text) == []
    assert len(audit.find_ids(f"/v1/text-to-speech/{SARAH}/stream?x={SARAH}")) == 2


def test_fix_changes_only_ids_with_a_known_replacement():
    assert audit.fix_text(f"{SARAH} {RACHEL} {ADAM} {CLYDE} {DEAD}") == (
        f"{TALIA} {RACHEL} {ADAM} {CLYDE} {CALLUM_OK}"
    )
    assert audit.lookup(CLYDE)["now_returns_id"] and not audit.fixable(audit.lookup(CLYDE))
    grace = "oWAxZDx7w5VEj9dCyTzz"
    assert audit.fix_text(grace) == grace


@pytest.mark.parametrize("use", sorted(audit._PICKS))
def test_picks_exist_and_disclose(use):
    voice = audit.pick_voice(use)
    assert voice["voice_id"] in audit._DATA["voices"]
    assert voice["is_catalog"] and voice["paid_plan_required"] and "may earn rewards" in voice["disclosure"]
    assert audit.lookup(voice["voice_id"]) is None


def test_unknown_pick_and_id():
    with pytest.raises(ValueError, match="audiobook"):
        audit.pick_voice("opera")
    assert audit.lookup("nope") is None


def test_scan_skips_what_it_should(tmp_path, capsys):
    (tmp_path / "a.py").write_text(f'V = "{SARAH}"\n')
    (tmp_path / "bin.dat").write_bytes(b"\0" + SARAH.encode())
    (tmp_path / "latin.txt").write_bytes(b"\xe9 " + SARAH.encode())
    (tmp_path / "big.txt").write_text(SARAH + " " * (2 * 1024 * 1024))
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "b.js").write_text(SARAH)
    assert main([str(tmp_path), "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["scanned_files"] == 1 and out["files_changed"] == 0
    assert [os.path.basename(f["file"]) for f in out["findings"]] == ["a.py"]


def test_dry_run_writes_nothing_and_fix_keeps_line_endings(tmp_path, capsys):
    path = tmp_path / "a.txt"
    before = f"\ufeffé {SARAH}\r\n{CALLUM}\n".encode()
    path.write_bytes(before)
    assert main([str(path), "--fix", "--dry-run"]) == 1
    assert path.read_bytes() == before
    assert "1 file scanned, 2 old IDs found, 1 file would change" in capsys.readouterr().out
    assert main([str(path), "--fix"]) == 0
    assert path.read_bytes() == f"\ufeffé {TALIA}\r\n{CALLUM_OK}\n".encode()
    assert main([str(path)]) == 0


def test_fix_still_exits_1_when_a_person_must_choose(tmp_path, capsys):
    path = tmp_path / "a.txt"
    path.write_text(f"{SARAH} {RACHEL}")
    assert main([str(path), "--fix"]) == 1
    assert path.read_text() == f"{TALIA} {RACHEL}"
    out = capsys.readouterr().out
    assert "changed to Talia" in out and "Choose one yourself" in out


def test_the_scan_prints_one_tagged_fix_link_per_id_and_no_local_data(tmp_path, capsys):
    source = tmp_path / "private-name.py"
    ids = list(audit._IDS)
    source.write_text("\n".join([*ids, ids[0] + " # secret-marker"]), encoding="utf-8")
    assert main([str(source)]) == 1
    out = capsys.readouterr().out
    links = re.findall(r"^  \S.* (https://\S+)$", out, re.MULTILINE)
    assert set(links) == {item["guide"] + "?src=py-report" for item in audit._IDS.values()}
    assert len(links) == len(set(links))
    assert "secret-marker" not in out
    assert not any("private" in link for link in re.findall(r"https://\S+", out))
    source.write_text("voice = 'OZ0L6eISlOejga3XjDFt'", encoding="utf-8")
    assert main([str(source)]) == 0
    assert "https://" not in capsys.readouterr().out


def test_links_are_not_followed(tmp_path):
    real = tmp_path / "real.txt"
    real.write_text(SARAH)
    folder = tmp_path / "scan"
    folder.mkdir()
    try:
        (folder / "link.txt").symlink_to(real)
    except OSError:
        pytest.skip("links need extra rights here")
    assert main([str(folder), "--fix"]) == 0
    assert real.read_text() == SARAH


def test_errors_exit_2(tmp_path):
    assert main([str(tmp_path / "missing")]) == 2
    with pytest.raises(SystemExit) as error:
        main([str(tmp_path), "--dry-run"])
    assert error.value.code == 2


def test_runs_as_a_module_with_an_ascii_console(tmp_path):
    (tmp_path / "é文.py").write_text(SARAH)
    run = subprocess.run(
        [sys.executable, "-m", "aivoicedb_audit", str(tmp_path)],
        check=False, capture_output=True, text=True, env={**os.environ, "PYTHONIOENCODING": "ascii"},
    )  # fmt: skip
    assert run.returncode == 1, run.stderr
    assert "Use Talia" in run.stdout


def test_dry_run_json_says_what_would_change(tmp_path, capsys):
    (tmp_path / "a.txt").write_text(f"{SARAH} {CLYDE}")
    assert main([str(tmp_path), "--fix", "--dry-run", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert (out["dry_run"], out["files_would_change"], out["files_changed"]) == (True, 1, 0)
    assert [(f["fixable"], f["fixed"]) for f in out["findings"]] == [(True, False), (False, False)]


@pytest.mark.skipif(os.name != "nt", reason="junctions are a Windows feature")
def test_junctions_are_not_followed(tmp_path):
    outside, folder = tmp_path / "outside", tmp_path / "scan"
    outside.mkdir()
    folder.mkdir()
    (outside / "a.txt").write_text(SARAH)
    link = folder / "junction"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
    assert main([str(folder), "--fix"]) == 0
    assert main([str(link), "--fix"]) == 2
    assert (outside / "a.txt").read_text() == SARAH


@pytest.mark.skipif(os.name != "nt", reason="reparse points are a Windows feature")
@pytest.mark.parametrize(("tag", "expected"), [(0x9000001A, False), (0x80000017, False), (0xA0000003, True)])
def test_onedrive_and_compressed_files_are_not_links(monkeypatch, tag, expected):
    info = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=0x400, st_reparse_tag=tag)
    monkeypatch.setattr(Path, "lstat", lambda self: info)
    assert is_link(Path("a.txt")) is expected


def test_a_link_as_the_target_is_an_error(tmp_path):
    (tmp_path / "real.txt").write_text(SARAH)
    try:
        (tmp_path / "link.txt").symlink_to(tmp_path / "real.txt")
    except OSError:
        pytest.skip("links need extra rights here")
    assert main([str(tmp_path / "link.txt"), "--fix"]) == 2
    assert (tmp_path / "real.txt").read_text() == SARAH


def test_hard_linked_copies_outside_the_folder_stay_as_they_were(tmp_path):
    outside, folder = tmp_path / "a.txt", tmp_path / "scan"
    outside.write_text(SARAH)
    folder.mkdir()
    os.link(outside, folder / "a.txt")
    assert main([str(folder), "--fix"]) == 0
    assert outside.read_text() == SARAH
    assert (folder / "a.txt").read_text() == TALIA
    assert [p.name for p in folder.iterdir()] == ["a.txt"]


def test_a_failed_write_says_what_already_changed(tmp_path, capsys, monkeypatch):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(SARAH)
    real = os.replace

    def replace(source, target):
        if Path(target).name == "b.txt":
            raise OSError("disk full")
        real(source, target)

    monkeypatch.setattr(os, "replace", replace)
    assert main([str(tmp_path), "--fix"]) == 2
    error = capsys.readouterr().err
    assert "disk full" in error and "Already changed: " in error and "a.txt" in error
    assert (tmp_path / "b.txt").read_text() == SARAH
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.txt", "b.txt"]


def test_read_only_files_are_not_replaced(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text(SARAH)
    path.chmod(0o444)
    assert main([str(path), "--fix"]) == 2
    assert path.read_text() == SARAH
    path.chmod(0o644)


def test_version_matches_the_package_file(capsys):
    project = (Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^version = "(.+)"$', project, re.MULTILINE)[1] == audit.__version__
    with pytest.raises(SystemExit) as error:
        main(["--version"])
    assert error.value.code == 0 and audit.__version__ in capsys.readouterr().out


def test_picks_match_the_site():
    assert audit.pick_voice("ai-receptionist")["name"] == "Marcus"
    assert audit.pick_voice("audiobook")["name"] == "Colby"
