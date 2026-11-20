"""SYS-123 (#300) AC1-AC2: the link pilot's `sample` (the 150-link precision + 50-row recall hand-check
file) and `score` (G2: overall >= 0.85 and supplier_of / customer_of / lender_to each >= 0.80)."""
import csv
import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _pilot():
    spec = importlib.util.spec_from_file_location(
        "link_pilot", os.path.join(ROOT, "scripts", "experiments", "link_pilot.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _records(per_type):
    """One pilot article per link, cue groups alternating supply / contract so recall rows exist."""
    records, n = [], 0
    for relation, count in per_type.items():
        for _ in range(count):
            n += 1
            records.append({
                "sitemap_id": n, "cue_group": "supply" if n % 2 else "contract", "headline": f"Judul {n}",
                "text": f"A{n} memasok B{n}.", "entities": [f"A{n}", f"B{n}"],
                "links": [{"subject": 1, "relation": relation, "object": 2, "state": "berjalan",
                           "evidence": f"A{n} memasok B{n}."}],
                "drops": {},
            })
    return records


def _write_jsonl(path, records):
    with open(path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")


ENOUGH = {"supplier_of": 30, "customer_of": 30, "lender_to": 30, "contract_with": 40, "acquires": 40,
          "subsidiary_of": 30}


def test_ac1_sample_refuses_when_a_gated_type_has_fewer_than_20_links(tmp_path, capsys):
    pilot, out = tmp_path / "pilot.jsonl", tmp_path / "handcheck.csv"
    _write_jsonl(pilot, _records({**ENOUGH, "lender_to": 19}))
    code = _pilot().main(["sample", "--pilot", str(pilot), "--out", str(out)])
    err = capsys.readouterr()
    assert code != 0
    assert "lender_to" in err.out + err.err and "19" in err.out + err.err
    assert not out.exists()


def test_ac1_sample_writes_150_precision_rows_with_20_of_each_gated_type_and_50_recall_rows(tmp_path):
    pilot, out = tmp_path / "pilot.jsonl", tmp_path / "handcheck.csv"
    _write_jsonl(pilot, _records(ENOUGH))
    assert _pilot().main(["sample", "--pilot", str(pilot), "--out", str(out)]) == 0
    with open(out, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    precision = [r for r in rows if r["kind"] == "precision"]
    recall = [r for r in rows if r["kind"] == "recall"]
    assert len(precision) == 150 and len(recall) == 50
    for relation in ("supplier_of", "customer_of", "lender_to"):
        assert sum(r["relation"] == relation for r in precision) >= 20, relation
    assert all(r["verdict"] == "" for r in precision) and all(r["missed"] == "" for r in recall)


def _handcheck(path, wrong_by_type, blank_row=None):
    """150 precision rows: 20 each of the three gated types and 90 contract_with; `wrong_by_type` many
    of each type marked n, the rest y."""
    rows, row_id = [], 0
    for relation, n in (("supplier_of", 20), ("customer_of", 20), ("lender_to", 20), ("contract_with", 90)):
        for i in range(n):
            row_id += 1
            rows.append({"row_id": str(row_id), "kind": "precision", "relation": relation,
                         "verdict": "n" if i < wrong_by_type.get(relation, 0) else "y", "missed": ""})
    if blank_row is not None:
        rows[blank_row - 1]["verdict"] = ""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["row_id", "kind", "relation", "verdict", "missed"])
        writer.writeheader()
        writer.writerows(rows)


def test_ac2_score_passes_at_the_thresholds(tmp_path, capsys):
    path = tmp_path / "handcheck.csv"
    _handcheck(path, {"supplier_of": 4, "customer_of": 4, "lender_to": 4, "contract_with": 10})  # 0.80 each, 0.85
    _pilot().main(["score", "--csv", str(path)])
    out = capsys.readouterr().out
    assert "overall" in out and "supplier_of" in out and "customer_of" in out and "lender_to" in out
    assert "PASS" in out


def test_ac2_score_fails_when_one_gated_type_is_under_080(tmp_path, capsys):
    path = tmp_path / "handcheck.csv"
    _handcheck(path, {"supplier_of": 5})            # supplier_of 0.75, overall 0.967
    _pilot().main(["score", "--csv", str(path)])
    assert "PASS" not in capsys.readouterr().out


def test_ac2_score_fails_when_overall_is_under_085(tmp_path, capsys):
    path = tmp_path / "handcheck.csv"
    _handcheck(path, {"contract_with": 25})         # gated types 1.0, overall 125/150 = 0.833
    _pilot().main(["score", "--csv", str(path)])
    assert "PASS" not in capsys.readouterr().out


def test_ac2_a_blank_verdict_refuses_and_names_the_row(tmp_path, capsys):
    path = tmp_path / "handcheck.csv"
    _handcheck(path, {}, blank_row=17)
    code = _pilot().main(["score", "--csv", str(path)])
    out = capsys.readouterr()
    assert code != 0
    assert "17" in out.out + out.err and "PASS" not in out.out
