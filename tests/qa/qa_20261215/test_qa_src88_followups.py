"""QA of SRC-88 (#655), round 1: follow-up reproduction. No AC names this; it does not block SRC-88."""
import pytest

from tests.unit.test_src88_acceptance import PAGES, _details, crawler  # noqa: F401  -- `crawler` is the fixture


@pytest.mark.parametrize("page", PAGES)
def test_the_body_does_not_open_with_the_headline(crawler, page):  # noqa: F811
    sitemap, details = _details(crawler, page)
    first_line = "\n".join(details.extracted_text).split("\n")[0].strip()
    assert first_line != sitemap.headline.strip()


@pytest.mark.parametrize("page", PAGES)
def test_control_the_body_is_the_article(crawler, page):  # noqa: F811
    _, details = _details(crawler, page)
    assert len("\n".join(details.extracted_text)) > 1000
