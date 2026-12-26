"""QA of OPS-96 (#746): the premium count leads the note, so the 60-character table column keeps it."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

_SPEC = importlib.util.spec_from_file_location(
    "qa_ops96_base", Path(__file__).resolve().parents[2] / "unit" / "test_ops96_acceptance.py")
base = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(base)


def test_premium_count_is_first_and_visible_in_the_table():
    rescued = SimpleNamespace(extracted_text=["body"], meta_data={"extractor": "trafilatura"})
    r = base._check([base._premium(), rescued])
    assert r["note"].startswith("1 premium preview(s) of 2 sampled; ")
    assert "1 premium preview(s) of 2 sampled" in base.cc.render_table([r])
