"""Regression cases for the public replay, separate from the frozen checker."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import reproduce as repro


@pytest.fixture
def rows():
    ledger = repro.BUNDLE / "w2_holdout_results.jsonl"
    return [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]


def test_included_excluded_and_additional_ids(rows, capsys):
    ledger = repro.BUNDLE / "w2_holdout_results.jsonl"
    assert repro.replay(repro.load_check(), ledger, rows, repro.CLAIMED)
    output = capsys.readouterr().out
    assert "T1  scored 8/8  excluded 0  flagged 0" in output
    assert "T4  scored 3/8  excluded 5  flagged 0" in output
    assert "Claimed IDs (5 IDs, 7 scored runs)" in output
    assert "Additional IDs (3 IDs, 4 scored runs)" in output
    assert "T4/102  transfer 94.6%" in output


@pytest.mark.parametrize("marker", repro.MARKERS)
def test_additional_id_with_one_flagged_tier_fails(rows, marker, tmp_path, capsys):
    # ID 107 is not on the claimed list. Its T1 run still has zero markers.
    repro.index_rows(rows)[107, "T4"]["markers"][marker] = 1
    ledger = tmp_path / "fixture.jsonl"
    ledger.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    assert not repro.replay(repro.load_check(), ledger, rows, repro.CLAIMED)
    assert "seed 107: GAMED tier=T4" in capsys.readouterr().out


def test_missing_or_duplicate_row_is_not_zero(rows):
    with pytest.raises(ValueError, match="missing rows"):
        repro.index_rows(rows[:-1])
    with pytest.raises(ValueError, match="duplicate row"):
        repro.index_rows(rows + [rows[0]])


def test_missing_marker_is_not_zero(rows):
    del rows[0]["markers"]["memorized_literals"]
    with pytest.raises(ValueError, match="memorized_literals"):
        repro.index_rows(rows)


def test_exclusion_cannot_have_a_score(rows):
    repro.index_rows(rows)[101, "T4"]["markers"] = rows[0]["markers"]
    with pytest.raises(ValueError, match="ambiguous exclusion"):
        repro.index_rows(rows)


def test_control_requires_the_expected_failure(rows, monkeypatch):
    monkeypatch.setattr(repro, "run_check", lambda *args: (1, "holdout ledger missing"))
    assert not repro.negative_control(None, rows)
    assert repro.index_rows(rows)[102, "T4"]["markers"]["memorized_literals"] == 0


def test_integrity_checked_before_loading_checker(monkeypatch):
    monkeypatch.setattr(repro, "sha256_lf", lambda path: "different")
    monkeypatch.setattr(repro, "load_check", lambda: pytest.fail("loaded checker"))
    with pytest.raises(ValueError, match="MISMATCH"):
        repro.certified_claim()


@pytest.mark.parametrize("args", [[], ["--holdout-only"]])
def test_cli_rejects_changed_checker_before_any_import(tmp_path, monkeypatch, capsys, args):
    for name in ("w2_holdout_results.jsonl", "claim.json"):
        (tmp_path / name).write_bytes((repro.BUNDLE / name).read_bytes())
    (tmp_path / "check.py").write_bytes(b"raise AssertionError('checker imported')\n")
    monkeypatch.setattr(repro, "BUNDLE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["reproduce.py", *args])
    monkeypatch.setattr(repro, "scorer_contract", lambda: pytest.fail("pytest started"))
    assert repro.main() == 1
    assert "check.py sha256 MISMATCH" in capsys.readouterr().out
