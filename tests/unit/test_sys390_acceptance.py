"""SYS-390 (#792, ADR-058 "Redirect (Phase 0)") AC1-AC2: /entitas/{id} of a merged entity redirects to the live
survivor. The route runs for real; a fake store holds the entities and the open merges."""
import pytest
from fastapi.testclient import TestClient

import newscrawler.web.app as app_mod
from newscrawler.core import web_copy as copy
from newscrawler.web import entity_pages


class FakeStore:
    def __init__(self):
        self.entities = {}      # id -> entity_type
        self.merges = {}        # merged id -> survivor id (open merges only)

    def entity(self, entity_id):
        kind = self.entities.get(entity_id)
        return None if kind is None else entity_pages.EntityRow(entity_id, f"Sys390 {entity_id}", kind, 1, None)

    def merged_into(self, entity_id):
        return self.merges.get(entity_id)


@pytest.fixture
def store(monkeypatch):
    s = FakeStore()
    monkeypatch.setattr(app_mod, "_get_entity_store", lambda: s)
    return s


@pytest.fixture
def client(store):
    return TestClient(app_mod.app, cookies={"ns2_lang": "id"}, follow_redirects=False)


def _chain(store, start, steps):
    for i in range(steps):
        store.merges[start + i] = start + i + 1
    return start + steps


def _not_found(response):
    assert response.status_code == 404
    assert "location" not in response.headers
    assert copy.ENTITY_NOT_FOUND in response.text


# ── AC1 ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("kind", ["PERSON", "ORGANIZATION"])
def test_ac1_a_chain_of_merges_redirects_to_the_live_survivor(store, client, kind):
    store.merges.update({5: 6, 6: 7})
    store.entities[7] = kind

    response = client.get("/entitas/5")

    assert response.status_code == 302
    assert response.headers["location"] == "/entitas/7"


@pytest.mark.parametrize("query, location", [
    ("?lang=id", "/entitas/7?lang=id"),
    ("?lang=en", "/entitas/7?lang=en"),
    ("?utm_source=x&lang=id&q=y", "/entitas/7?lang=id"),
    ("?utm_source=x", "/entitas/7"),
])
def test_ac1_only_the_lang_parameter_is_kept(store, client, query, location):
    store.merges.update({5: 6, 6: 7})
    store.entities[7] = "PERSON"

    response = client.get("/entitas/5" + query)

    assert response.status_code == 302
    assert response.headers["location"] == location


def test_ac1_a_chain_of_ten_steps_still_redirects(store, client):
    end = _chain(store, 100, 10)
    store.entities[end] = "PERSON"

    response = client.get("/entitas/100")

    assert response.status_code == 302
    assert response.headers["location"] == f"/entitas/{end}"


# ── AC2 ──────────────────────────────────────────────────────────────────────

def test_ac2_no_open_merge_is_404(store, client):
    _not_found(client.get("/entitas/5"))


@pytest.mark.parametrize("merges", [{5: 5}, {5: 6, 6: 5}, {5: 6, 6: 7, 7: 6}])
def test_ac2_a_looping_chain_is_404(store, client, merges):
    store.merges.update(merges)

    _not_found(client.get("/entitas/5"))


def test_ac2_a_chain_ending_at_no_entity_is_404(store, client):
    store.merges.update({5: 6, 6: 7})

    _not_found(client.get("/entitas/5"))


def test_ac2_a_chain_ending_at_a_location_is_404(store, client):
    store.merges.update({5: 6, 6: 7})
    store.entities[7] = "LOCATION"

    _not_found(client.get("/entitas/5"))


def test_ac2_a_chain_of_eleven_steps_is_404(store, client):
    end = _chain(store, 100, 11)
    store.entities[end] = "PERSON"

    _not_found(client.get("/entitas/100"))
