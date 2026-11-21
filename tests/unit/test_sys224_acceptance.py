"""SYS-224 (#496, ADR-034 §2): a Wikidata QID is accepted for a top-500 person or organisation only when exactly
one candidate of the entity's kind has a label or a multi-word alias equal to its normalised name; anything else
is queued with its reason. Responses come from a cache file, so a cached name makes no HTTP request."""
import json

import pytest

import newscrawler.core as core


def _wk():
    try:
        from newscrawler.core import wikidata_keys
    except ImportError:
        wikidata_keys = None
    assert wikidata_keys is not None, f"SYS-224: {core.__name__}.wikidata_keys does not exist"
    return wikidata_keys


def _no_http(name):
    raise AssertionError(f"HTTP request made for {name!r}")


def _cached(tmp_path, records):
    """A cache file holding `records` ({normalised name: [candidate dicts]}), read with a fetch that fails."""
    path = tmp_path / "wikidata_cache.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    return _wk().WikidataCache(str(path), fetch=_no_http)


def _cand(qid, labels=(), aliases=(), human=False, org=False):
    return {"qid": qid, "labels": list(labels), "aliases": list(aliases), "human": human, "org": org}


def test_ac1_one_candidate_of_the_right_kind_is_accepted_as_exact(tmp_path):
    cache = _cached(tmp_path, {
        "prabowo subianto": [_cand("Q1", labels=["Prabowo Subianto"], human=True),
                             _cand("Q2", labels=["Prabowo Subianto"], org=True)],   # wrong kind: not counted
        "komisi pemberantasan korupsi": [_cand("Q3", labels=["Corruption Eradication Commission"],
                                               aliases=["Komisi Pemberantasan Korupsi", "KPK"], org=True)],
    })
    wk = _wk()
    assert wk.match("PERSON", "prabowo subianto", cache.lookup("prabowo subianto")) == ("Q1", "exact")
    assert wk.match("ORGANIZATION", "komisi pemberantasan korupsi",
                    cache.lookup("komisi pemberantasan korupsi")) == ("Q3", "exact")


@pytest.mark.parametrize("entity_type, name, candidates, reason", [
    ("PERSON", "joko widodo", [_cand("Q10", labels=["Joko Widodo"], human=True),
                               _cand("Q11", aliases=["Joko Widodo"], human=True)], "ambiguous"),
    ("ORGANIZATION", "polri", [_cand("Q20", labels=["Polri"], org=True)], "single_word"),
    ("PERSON", "prabowo", [_cand("Q1", labels=["Prabowo Subianto"], aliases=["Prabowo"], human=True)],
     "single_word"),
    ("PERSON", "bank indonesia", [_cand("Q30", labels=["Bank Indonesia"], org=True)], "kind"),
    ("ORGANIZATION", "donald trump", [_cand("Q40", labels=["Donald Trump"], human=True)], "kind"),
])
def test_ac2_no_qid_and_queued_with_its_reason(tmp_path, entity_type, name, candidates, reason):
    cache = _cached(tmp_path, {name: candidates})
    assert _wk().match(entity_type, name, cache.lookup(name)) == (None, reason)


def test_ac3_a_cached_name_makes_no_http_request(tmp_path):
    calls = []

    def fetch(name):
        calls.append(name)
        return [_cand("Q28", labels=["Bank Indonesia"], org=True)]

    path = str(tmp_path / "wikidata_cache.json")
    first = _wk().WikidataCache(path, fetch=fetch)
    got = first.lookup("bank indonesia")
    first.save()
    again = _wk().WikidataCache(path, fetch=_no_http)
    assert calls == ["bank indonesia"]
    assert again.lookup("bank indonesia") == got
