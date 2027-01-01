"""SYS-369 (#768): an English question searched in an Indonesian archive, at $0.

A fixed glossary of policy, macro and regulatory terms and an English stop list; no model. An
Indonesian question, loanwords and English names ("The Fed", "Bank of China") included, is searched
exactly as typed; `_is_english` says how the two are told apart. Words in neither list (names,
tickers) are kept.
"""
import os
import re
from typing import List, Optional

from newscrawler.core import story_words

_TOKEN = re.compile(r"\w[\w.,-]*\w|\w", re.UNICODE)

_ENGLISH_MARKERS = frozenset(
    "what how why who when where which whose is are was were do does did will would can could should has have had "
    "the of about for with from its their there this these that".split())
_INDONESIAN_MARKERS = frozenset(
    "apa apakah bagaimana kenapa mengapa siapa kapan berapa mana dimana gimana yang dan di ke dari untuk dengan "
    "pada ini itu akan dalam oleh atau juga sebagai karena soal tentang terkait terhadap bahwa antara sejak adalah "
    "ada tidak belum sudah bisa jadi saja kah".split())

# The words of an English question's grammar. A name seldom holds one, while "the", "of" or "for" sit in many.
_GRAMMAR_MARKERS = frozenset(
    "what how why who when where which whose is are was were do does did will would can could should has have "
    "had".split())

# Words seen in the Indonesian archive (ADR-032). Some are English: `_is_indonesian_word` takes those out.
_CORPUS_WORDS = story_words.read_words(os.path.join(os.path.dirname(os.path.abspath(__file__)), "common_words.txt"))

# English function words and question filler: none of them may steer the keyword search.
_STOPWORDS = _ENGLISH_MARKERS | frozenset(
    "a an and or but nor so if then than as at by in into on onto off out over under up down to be been being am "
    "i me my we us our you your he him his she her they them it not no yes any some all each every more most much "
    "many few other such own same too very just also only even still yet again ever never here now today "
    "yesterday tomorrow week month year this those both either neither may might must shall being having doing "
    "s t ll re ve m d isn aren wasn weren don doesn didn won wouldn can couldn shouldn hasn haven hadn "
    "get gets got getting give gives gave make makes made take takes took go goes going went come comes came "
    "say says said tell tells told talk talks show shows explain explains describe mean means know happen "
    "happens happened happening affect affects plan's please latest recent recently new news update updates "
    "current currently regarding regard between against during after before since until through without within "
    "per via whether while because there's let want wants need needs like related".split())

# English term (lower case, singular or as usually written) -> Indonesian search words.
_GLOSSARY = {
    "government": "pemerintah", "president": "presiden", "vice president": "wakil presiden",
    "minister": "menteri", "ministry": "kementerian", "finance ministry": "kementerian keuangan",
    "finance minister": "menteri keuangan", "parliament": "DPR", "house of representatives": "DPR",
    "central bank": "bank sentral", "regulator": "regulator", "regulation": "aturan", "rule": "aturan",
    "law": "undang-undang", "bill": "RUU", "draft": "rancangan", "decree": "keputusan",
    "presidential regulation": "perpres", "government regulation": "peraturan pemerintah",
    "constitutional court": "mahkamah konstitusi", "supreme court": "mahkamah agung", "court": "pengadilan",
    "corruption": "korupsi", "anti-corruption": "KPK", "police": "polisi", "prosecutor": "jaksa",
    "attorney general": "kejaksaan agung", "lawsuit": "gugatan", "ban": "larangan", "permit": "izin",
    "license": "izin", "licence": "izin", "sanction": "sanksi", "policy": "kebijakan", "plan": "rencana",
    "program": "program", "programme": "program", "budget": "anggaran", "state budget": "APBN",
    "deficit": "defisit", "surplus": "surplus", "debt": "utang", "bond": "obligasi", "tax": "pajak",
    "vat": "PPN", "value added tax": "PPN", "income tax": "PPh", "tax amnesty": "amnesti pajak",
    "customs": "bea cukai", "excise": "cukai", "tariff": "tarif", "duty": "bea", "subsidy": "subsidi",
    "fuel": "BBM", "fuel subsidy": "subsidi BBM", "fuel price": "harga BBM", "electricity": "listrik",
    "energy": "energi", "gas": "gas", "oil": "minyak", "palm oil": "sawit", "coal": "batu bara",
    "nickel": "nikel", "copper": "tembaga", "mining": "tambang", "mine": "tambang", "downstreaming": "hilirisasi",
    "downstream": "hilirisasi", "food": "pangan", "rice": "beras", "sugar": "gula", "fertilizer": "pupuk",
    "fertiliser": "pupuk", "farmer": "petani", "fisherman": "nelayan", "price": "harga", "inflation": "inflasi",
    "deflation": "deflasi", "interest rate": "suku bunga", "benchmark rate": "suku bunga acuan",
    "rate cut": "penurunan suku bunga", "rate hike": "kenaikan suku bunga", "exchange rate": "kurs",
    "currency": "mata uang", "rupiah": "rupiah", "reserve": "cadangan",
    "foreign exchange reserve": "cadangan devisa", "economy": "ekonomi", "economic": "ekonomi",
    "economic growth": "pertumbuhan ekonomi", "growth": "pertumbuhan", "gdp": "PDB", "recession": "resesi",
    "purchasing power": "daya beli", "consumption": "konsumsi", "investment": "investasi",
    "investor": "investor", "foreign investment": "investasi asing", "capital outflow": "modal keluar",
    "export": "ekspor", "import": "impor", "trade": "perdagangan", "trade balance": "neraca perdagangan",
    "trade war": "perang dagang", "industry": "industri", "manufacturing": "manufaktur", "factory": "pabrik",
    "job": "pekerjaan", "employment": "ketenagakerjaan", "unemployment": "pengangguran", "layoff": "PHK",
    "worker": "buruh", "labor": "buruh", "labour": "buruh", "wage": "upah", "minimum wage": "upah minimum",
    "salary": "gaji", "pension": "pensiun", "poverty": "kemiskinan", "social aid": "bansos",
    "social assistance": "bansos", "health": "kesehatan", "health insurance": "BPJS kesehatan",
    "education": "pendidikan", "school": "sekolah", "free meal": "makan bergizi gratis",
    "free meals": "makan bergizi gratis", "housing": "perumahan", "property": "properti",
    "infrastructure": "infrastruktur", "road": "jalan", "toll road": "jalan tol", "airport": "bandara",
    "port": "pelabuhan", "railway": "kereta", "train": "kereta", "airline": "maskapai",
    "new capital": "ibu kota nusantara", "capital city": "ibu kota", "region": "daerah",
    "regional government": "pemerintah daerah", "village": "desa", "cooperative": "koperasi",
    "state-owned enterprise": "BUMN", "soe": "BUMN", "sovereign wealth fund": "danantara",
    "company": "perusahaan", "bank": "bank", "banking": "perbankan", "loan": "kredit", "credit": "kredit",
    "insurance": "asuransi", "fintech": "fintech", "online loan": "pinjol", "online gambling": "judi online",
    "stock": "saham", "share": "saham", "stock market": "bursa saham", "stock exchange": "bursa efek",
    "market": "pasar", "capital market": "pasar modal", "dividend": "dividen", "merger": "merger",
    "acquisition": "akuisisi", "profit": "laba", "revenue": "pendapatan", "loss": "rugi",
    "election": "pemilu", "regional election": "pilkada", "party": "partai", "coalition": "koalisi",
    "cabinet": "kabinet", "reshuffle": "reshuffle", "military": "TNI", "defense": "pertahanan",
    "defence": "pertahanan", "protest": "demo", "flood": "banjir", "earthquake": "gempa",
    "disaster": "bencana", "climate": "iklim", "environment": "lingkungan", "forest": "hutan",
    "data center": "pusat data", "data centre": "pusat data", "electric vehicle": "kendaraan listrik",
    "digital": "digital", "tourism": "pariwisata", "china": "China", "united states": "AS",
    "japan": "Jepang", "singapore": "Singapura", "europe": "Eropa", "european union": "Uni Eropa",
    "middle east": "Timur Tengah", "war": "perang", "impact": "dampak", "target": "target",
    "increase": "kenaikan", "rise": "kenaikan", "decrease": "penurunan", "cut": "pemangkasan",
    "weaken": "melemah", "weakening": "melemah", "weakened": "melemah", "strengthen": "menguat",
    "strengthening": "menguat", "strengthened": "menguat", "fall": "turun", "falling": "turun",
    "drop": "turun", "rising": "naik", "approve": "setujui", "approved": "disetujui", "raise": "naikkan",
    "decision": "keputusan", "reform": "reformasi", "incentive": "insentif", "stimulus": "stimulus",
}
_LONGEST = max(len(k.split()) for k in _GLOSSARY)
_GLOSSARY_WORDS = frozenset(word for term in _GLOSSARY for word in term.split())


# What a headline says of a person, with no English reading (SYS-398): none of them has a "di-" verb.
_NAME_PREDICATES = frozenset("tewas buron meninggal wafat".split())


def _words(question: str) -> List[str]:
    return _TOKEN.findall(re.sub(r"[’']s\b", "", question or "").replace("’", " ").replace("'", " "))


def _singulars(phrase: str) -> List[str]:
    """`phrase` and what it may be the plural of: subsidies -> subsidy, taxes -> tax, wages -> wage."""
    forms = [phrase]
    if phrase.endswith("ies"):
        forms.append(phrase[:-3] + "y")
    if phrase.endswith("es"):
        forms.append(phrase[:-2])
    if phrase.endswith("s"):
        forms.append(phrase[:-1])
    return forms


def _is_indonesian_word(word: str) -> bool:
    """A word of the Indonesian archive that is neither English filler nor a glossary term."""
    low = word.lower()
    return low in _CORPUS_WORDS and low not in _STOPWORDS and not any(f in _GLOSSARY_WORDS for f in _singulars(low))


def _is_passive_verb(word: str) -> bool:
    """An Indonesian "di-" verb whose root the archive also uses, bare or with "me-": ditangkap, diadili
    ("mengadili")."""
    low = word.lower()
    return low.startswith("di") and _is_indonesian_word(low) and any(
        prefix + low[2:] in _CORPUS_WORDS for prefix in ("", "me", "mem", "men", "meng"))


def _in_name(words: List[str], i: int) -> bool:
    """Whether the marker at `i` belongs to a name: "The Boring ...", "Bank of China"."""
    after = words[i + 1] if i + 1 < len(words) else ""
    if not after[:1].isupper():
        return False
    if words[i] == "The":
        return True
    return words[i].lower() in ("of", "the") and i > 0 and words[i - 1][:1].isupper()


def _opens_in_english(words: List[str], low: List[str]) -> bool:
    """A grammar word first ("Is Telkom profitable?"), or "The" first with another English marker outside a
    name ("The outlook for IHSG"). An Indonesian question naming an English title opens with its own word.
    A grammar word before a capitalised word and a later passive verb or name predicate is a name ("Will Smith
    ditangkap", "Do Kwon buron")."""
    if not low:
        return False
    if low[0] in _GRAMMAR_MARKERS:
        return not (words[1:] and words[1][:1].isupper() and any(
            _is_passive_verb(w) or w.lower() in _NAME_PREDICATES for w in words[2:]))
    return low[0] == "the" and not _in_name(words, 0) and any(
        w in _ENGLISH_MARKERS and not _in_name(words, i) for i, w in enumerate(low) if i)


def _is_english(words: List[str]) -> bool:
    """No Indonesian function word, and English grammar. An English opening settles it, since the archive
    word list holds English words ("delayed", "profitable"). Otherwise an Indonesian word keeps the question
    Indonesian ("Dampak kebijakan The Fed"), unless there are two grammar words and no title: one opening
    with an Indonesian word and capitalising a later grammar word ("Lagu What Is Love")."""
    low = [w.lower() for w in words]
    if set(low) & _INDONESIAN_MARKERS:
        return False
    if _opens_in_english(words, low):
        return True
    grammar = [i for i, w in enumerate(low) if w in _GRAMMAR_MARKERS]
    if len(grammar) >= 2:
        return not (_is_indonesian_word(words[0]) and any(words[i][:1].isupper() for i in grammar))
    if any(_is_indonesian_word(w) for w in words):
        return False
    return bool(grammar) or any(w in _ENGLISH_MARKERS and not _in_name(words, i) for i, w in enumerate(low))


def _translated(words: List[str]) -> tuple:
    """(the search words, whether the first one is a kept word that did not open the question)."""
    out: List[str] = []
    name_moved = False
    i = 0
    while i < len(words):
        for n in range(min(_LONGEST, len(words) - i), 0, -1):
            phrase = " ".join(words[i:i + n]).lower()
            hit = next((_GLOSSARY[f] for f in _singulars(phrase) if f in _GLOSSARY), None)
            if hit:
                out.append(hit)
                i += n
                break
        else:
            word = words[i]
            if word == "US":
                out.append("AS")
            elif word.lower() not in _STOPWORDS or (len(word) > 1 and word.isupper() and word in ("IT", "WHO")):
                if not out and i > 0:
                    name_moved = True
                out.append(word)
            i += 1
    return " ".join(out), name_moved


def translate(question: str) -> Optional[str]:
    """The Indonesian search words of an English question, or None (not English, or nothing left).
    A leading dash keeps a name that did not open the question from reading as a first word."""
    words = _words(question)
    if not _is_english(words):
        return None
    found, name_moved = _translated(words)
    if not found:
        return None
    return f"- {found}" if name_moved else found


def with_indonesian(question: str) -> str:
    """The text the dense search reads: an English question followed by its Indonesian words."""
    found = translate(question)
    return f"{question} {found.lstrip('- ')}" if found else question
