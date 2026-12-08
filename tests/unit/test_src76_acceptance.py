"""SRC-76 (#574): ANTARANEWS has no sitemap index (its `website_url` is the `ekonomi` RSS
feed); its branches are AntaraNewsNetwork's RSS feeds. Every hard-news feed is listed,
keyed by its slug; soft and dead feeds are not."""
from newscrawler.infrastructure.datasource.scrapers.antara_news import antara_news_crawler
from newscrawler.infrastructure.datasource.scrapers.antara_news.antara_news_crawler import AntaraNewsCrawler
from newscrawler.infrastructure.datasource.scrapers.antara_news.antaranews_branch import AntaraNewsNetwork

RSS = "https://www.antaranews.com/rss/{}.xml"
HARD = {
    "Bisnis": "ekonomi-bisnis", "Bursa": "ekonomi-bursa", "Kriminalitas": "metro-kriminalitas",
    "DuniaAsean": "dunia-asean", "OtomotifGoGreen": "otomotif-go-green", "Terkini": "terkini",
}
SOFT = {
    "SepakbolaIndonesia": "sepakbola-liga-indonesia", "OlahragaTenis": "olahraga-tenis",
    "Hiburan": "hiburan", "Lifestyle": "lifestyle",
    # the explainer stream ("Apa itu Ombudsman?", CPNS tips) and car reviews, sampled 2026-12-04
    "Politik": "politik", "OtomotifReview": "otomotif-review",
}
DEAD = {"BUMNUntukNegeri": "ekonomi-bumn-untuk-negeri", "TeknoUmum": "tekno-umum", "RilisPers": "rilis-pers"}


class _FixtureNetwork(AntaraNewsNetwork):
    @staticmethod
    def get_all_url():
        feeds = {name: RSS.format(slug) for name, slug in {**HARD, **SOFT, **DEAD}.items()}
        feeds["NotAFeed"] = "https://www.antaranews.com/feed"
        return feeds


def test_ac2_key_set_is_exactly_the_hard_news_feeds(monkeypatch):
    monkeypatch.setattr(antara_news_crawler, "AntaraNewsNetwork", _FixtureNetwork)
    branches = AntaraNewsCrawler._get_branches(None)
    assert branches == {slug: RSS.format(slug) for slug in HARD.values()}
    assert not [k for k in branches if AntaraNewsCrawler.is_soft_branch(k)]
    assert not [k for k in branches if k.lower().startswith("http") or "://" in k]
