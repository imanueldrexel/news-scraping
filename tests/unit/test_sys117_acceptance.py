"""SYS-117 (#294, ADR-009): the resolution table of the architecture file, as `resolve` reads it."""
import pytest

ANCHORS = {
    "bank central asia": "BBCA", "bca": "BBCA", "bbca": "BBCA",
    "bank rakyat indonesia": "BBRI", "bri": "BBRI", "bbri": "BBRI",
    "bank syariah indonesia": "BRIS",
    "garuda indonesia": "GIAA", "giaa": "GIAA",
    "perusahaan gas negara": "PGAS", "pgn": "PGAS", "pgas": "PGAS",
    "indofood sukses makmur": "INDF", "indofood cbp sukses makmur": "ICBP",
}


@pytest.mark.parametrize("name, model_ticker, tier, ticker", [
    ("PT Bank BCA Syariah", "BBCA", 3, None),              # a different company that shares a word
    ("Pertamina MOR V", "PGAS", 3, None),                  # a model-written ticker is no evidence
    ("Bank Syariah Indonesia", "BSI", 1, "BRIS"),          # the alias decides, not the model's ticker
    ("Garuda Indonesia", None, 1, "GIAA"),
    ("BRI Cabang Sumbawa", None, 2, "BBRI"),               # alias + a closed branch word
    ("BRI Medan", "BBRI", 3, None),                        # a place is not a branch word
    ("Kantor KCP BRI Sudirman", None, 2, "BBRI"),          # the reversed form
    ("Indofood Sukses Makmur Tbk", "ICBP", 1, "INDF"),
    ("Indofood CBP Sukses Makmur", "INDF", 1, "ICBP"),     # INDF and ICBP are two companies
    ("PT Bank Rakyat Indonesia (Persero) Tbk (BRI)", None, 1, "BBRI"),
])
def test_ac1_the_resolution_table(name, model_ticker, tier, ticker):
    from newscrawler.core.entity_resolution import resolve    # imported here: a missing `resolve` fails each row
    result = resolve(name, model_ticker, ANCHORS)
    assert (result.tier, result.ticker) == (tier, ticker)
