"""SYS-370 (#769): the spektrum cascade and the event inspector print no benchmark figure in public-safe mode.

AC1  public-safe: `/peristiwa/{id}/spektrum` and `/peristiwa/{id}/inspector` carry no figure of a member headline.
AC2  NUSARADAR_PUBLIC_SAFE=0: both pages print the member headline unchanged.

The event is SYS-367's benchmark event; its world (SQLite-backed store, app client) is reused.
"""
import pytest

import newscrawler.web.app as app_mod

from tests.unit.test_sys367_acceptance import BENCHMARK, BENCHMARK_LATER, EV_BENCH, _get, world  # noqa: F401

PAGES = (f"/peristiwa/{EV_BENCH}/spektrum", f"/peristiwa/{EV_BENCH}/inspector")


@pytest.mark.parametrize("lang", ["id", "en"])
@pytest.mark.parametrize("hx", [False, True])
def test_ac1_public_safe_pages_carry_no_benchmark_figure(world, lang, hx):
    for path in PAGES:
        html = _get(world, path, lang, hx=hx)
        assert "1,2%" not in html and "8.500" not in html, path


def test_ac1_stubbed_member_keeps_its_place_in_the_inspector(world):
    html = _get(world, PAGES[1])
    assert html.count("IHSG: ringkasan pasar di Kompas") == 2  # the event title and the member's item
    assert BENCHMARK_LATER in html


def test_ac2_private_mode_prints_the_member_headline_unchanged(world):
    world.monkeypatch.setenv("NUSARADAR_PUBLIC_SAFE", "0")
    bar = next(b for b in _cascade(EV_BENCH) if b["source"] == "KOMPAS")
    assert bar["headline"] == BENCHMARK
    for path in PAGES:
        assert BENCHMARK in _get(world, path), path


def _cascade(event_id):
    return app_mod._get_svg_surface_store().load_event_spectrum(event_id)["cascade_bars"]
