"""SRC-94 (#662): a KATADATA body does not open with its headline. The saved pages are SRC-88's."""
import pytest

from tests.unit.test_src88_acceptance import PAGES, _details, crawler  # noqa: F401  -- `crawler` is the fixture


@pytest.mark.parametrize("page", PAGES)
def test_ac1_the_first_line_is_not_the_headline(crawler, page):  # noqa: F811
    sitemap, details = _details(crawler, page)
    first_line = "\n".join(details.extracted_text).split("\n")[0].strip()
    assert first_line != sitemap.headline.strip()


@pytest.mark.parametrize("page", PAGES)
def test_ac2_the_body_is_the_article_without_promo_lines(crawler, page):  # noqa: F811
    _, details = _details(crawler, page)
    body = "\n".join(details.extracted_text)
    assert len(body) > 1000
    assert "Baca Juga" not in body
