"""The scoring of judges against hand labels (scripts/score_labels.py), with fake verdicts."""

import csv
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("score_labels", ROOT / "scripts/score_labels.py")
score_labels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(score_labels)

# 20 right/pass, 5 right/fail, 10 wrong/pass, 15 wrong/fail: kappa 0.4
TABLE = [("right", "right")] * 20 + [("right", "wrong")] * 5 + [("wrong", "right")] * 10 + [("wrong", "wrong")] * 15


def files(tmp_path, pairs, origins=None, encoding="utf-8-sig", delimiter=",", labels=None):
    ids = [f"L{i:03}" for i in range(len(pairs))]
    sheet, key, verdicts = tmp_path / "sheet.csv", tmp_path / "key.csv", tmp_path / "v.jsonl"
    with open(sheet, "w", encoding=encoding, errors="replace", newline="") as f:
        out = csv.writer(f, delimiter=delimiter)
        out.writerow(["id", "question", "reply", "my_label"])
        for i, (mine, _) in zip(ids, pairs):
            out.writerow([i, "கேள்வி, “q”", "two\nlines; here", (labels or {}).get(i, mine.title() + " ")])
    key.write_text("id,origin\n" + "".join(
        f"{i},{o}\n" for i, o in zip(ids, origins or ["real"] * len(ids))), encoding="utf-8")
    verdicts.write_text("".join(
        json.dumps({"id": i, "judge": "fake:one", "verdict": "pass" if theirs == "right" else "fail"}) + "\n"
        for i, (_, theirs) in zip(ids, pairs)), encoding="utf-8")
    return sheet, key, [verdicts]


def test_kappa_and_its_range():
    assert score_labels.kappa(TABLE) == pytest.approx(0.4)
    low, high = score_labels.interval(TABLE)
    assert 0.1 < low < 0.4 < high < 0.7
    assert score_labels.interval(TABLE) == (low, high)  # a fixed seed
    assert score_labels.kappa([("right", "right"), ("wrong", "wrong")]) == 1
    assert score_labels.kappa([("right", "wrong"), ("wrong", "right")]) == -1


@pytest.mark.parametrize("pairs", [
    [], [("wrong", "wrong"), ("wrong", "right")], [("right", "right"), ("wrong", "right")],
])
def test_kappa_is_not_made_up_when_one_side_gave_one_answer(pairs):
    assert score_labels.kappa(pairs) is None and score_labels.interval(pairs) is None


def test_real_and_altered_replies_are_reported_apart(tmp_path):
    altered = [("wrong", "wrong")] * 6 + [("wrong", "right")] * 2
    pairs = TABLE + altered
    sheet, key, verdicts = files(tmp_path, pairs, ["real"] * 50 + ["altered"] * 8)
    labels = score_labels.read_labels(sheet)
    judges = score_labels.read_verdicts(verdicts, set(labels))
    result = score_labels.score(labels, score_labels._by_id(key, "origin"), judges)["fake:one"]
    assert result["real"]["kappa"] == pytest.approx(0.4)
    assert result["altered"]["kappa"] is None
    assert (result["altered"]["wrong_failed"], result["altered"]["wrong_passed"]) == (6, 2)
    assert result["all"]["replies"] == 58 and result["unjudged"] == []
    text = score_labels.run(sheet, key, verdicts)
    assert "58 of 58 replies (25 right, 33 wrong)" in text and "altered: kappa not defined" in text
    assert "real: kappa 0.40 (95% range" in text


def test_unlabelled_and_unjudged_replies_are_counted_not_guessed(tmp_path):
    sheet, key, verdicts = files(tmp_path, TABLE, labels={"L000": "", "L001": ""})
    lines = verdicts[0].read_text(encoding="utf-8").splitlines()
    verdicts[0].write_text("\n".join(lines[:-3]), encoding="utf-8")
    text = score_labels.run(sheet, key, verdicts)
    assert "Labelled: 48 of 50" in text and "Unlabelled replies are left out" in text
    assert "no verdict for 3 labelled replies" in text and "of 45" in text


@pytest.mark.parametrize("encoding, delimiter", [("cp1252", ","), ("utf-8", ";")])
def test_a_sheet_saved_by_excel_is_read(tmp_path, encoding, delimiter):
    sheet, _, _ = files(tmp_path, TABLE, encoding=encoding, delimiter=delimiter)
    assert len(score_labels.read_labels(sheet)) == 50


@pytest.mark.parametrize("change, why", [
    ({"labels": {"L000": "yes"}}, "L000"),
    ({"labels": {f"L{i:03}": "" for i in range(50)}}, "no reply is labelled"),
])
def test_a_sheet_that_cannot_be_scored_is_refused(tmp_path, change, why):
    with pytest.raises(score_labels.ScoringError, match=why):
        score_labels.run(*files(tmp_path, TABLE, **change))


@pytest.mark.parametrize("line, why", [
    ('{"id": "L999", "judge": "j", "verdict": "pass"}', "no id L999"),
    ('{"id": "L000", "judge": "fake:one", "verdict": "pass"}', "already"),
    ('{"id": "L000", "judge": "j", "verdict": "maybe"}', "pass or fail"),
    ("not json", "line 51"),
])
def test_a_bad_verdict_is_refused(tmp_path, line, why):
    sheet, key, verdicts = files(tmp_path, TABLE)
    with open(verdicts[0], "a", encoding="utf-8") as f:
        f.write(line + "\n")
    with pytest.raises(score_labels.ScoringError, match=why):
        score_labels.run(sheet, key, verdicts)


def test_the_command_says_what_is_wrong(tmp_path, capsys):
    sheet, key, verdicts = files(tmp_path, TABLE)
    args = ["--sheet", str(sheet), "--key", str(key), "--verdicts", str(verdicts[0])]
    assert score_labels.main(args) == 0
    assert score_labels.main([*args[:-1], str(tmp_path / "none.jsonl")]) == 2
    assert "error:" in capsys.readouterr().err


def test_the_committed_sheet_key_and_items_belong_together():
    folder = ROOT / "docs/labelling"
    text = (folder / "correctness-items.jsonl").read_text(encoding="utf-8")
    ids = [json.loads(line)["id"] for line in text.split("\n") if line]  # not splitlines: U+2028
    assert len(ids) == len(set(ids)) == 100
    # Read as the script reads it: Excel may have saved the sheet again, in another order.
    assert set(score_labels._by_id(folder / "correctness-sheet.csv", "my_label")) == set(ids)
    assert set(score_labels._by_id(folder / "correctness-key.csv", "origin")) == set(ids)
