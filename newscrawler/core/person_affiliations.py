"""SYS-335 (#699, ADR-049): Zero-cost person-organization affiliation builder with is_former guard.

Matches persisted `entity_mentions.role_text` (SYS-319) against SYS-320 clean-graph
`('PERSON', 'ORGANIZATION')` entities at $0/day LLM cost. A row needs one clause of `role_text` with an
office title that also names the organisation (#799); co-mention alone is never an affiliation (G49-2).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from newscrawler.core.clean_graph import (
    CLEAN_ENTITY_TYPES,
    COLLISION_TICKERS,
    is_clean_node,
    is_ksei_person_guarded,
    load_credited_source_names,
    load_verified_ticker_aliases,
)
from newscrawler.core.entity_normalizer import EntityNormalizer

_NORMALIZER = EntityNormalizer()

# Strict guard for former officers: mantan, eks, eks-, bekas, purnawirawan, ex-, former
FORMER_ROLE_RE = re.compile(
    r"(?:\b(?:mantan|eks|bekas|purnawirawan|former|ex)\b|\beks-|\bex-)",
    re.IGNORECASE,
)

# Corporate Secretary, IR, Humas, Dirut, Juru Bicara, and C-suite/management spokesperson roles
CORSEC_SPOKESPERSON_RE = re.compile(
    r"\b(?:"
    r"corporate\s+secretary|corsec|sekretaris\s+perusahaan|"
    r"investor\s+relations?|hubungan\s+investor|"
    r"humas|public\s+relations?|corporate\s+communications?|komunikasi\s+perusahaan|komunikasi\s+korporat|"
    r"juru\s+bicara|jubir|spokesperson|spokesman|spokeswoman|"
    r"direktur\s+utama|dirut|presiden\s+direktur|presdir|ceo|chief\s+executive\s+officer|"
    r"wakil\s+direktur\s+utama|wadirut|direktur\s+keuangan|cfo|direktur\s+operasional|coo|"
    r"direktur\s+kepatuhan|direktur\s+komersial|direktur\s+bisnis|direktur\s+manajemen\s+risiko|"
    r"direktur|komisaris\s+utama|komut|manajemen\s+perusahaan|manajemen\s+perseroan|"
    r"kepala\s+departemen\s+komunikasi|kepala\s+biro\s+humas|kepala\s+divisi\s+sekretaris"
    r")\b",
    re.IGNORECASE,
)

# Well-known Indonesian institutional/corporate shorthands -> canonical distinctive keywords
_ORG_ACRONYM_MAP: Dict[str, Tuple[str, ...]] = {
    "bri": ("bank rakyat indonesia", "bbri"),
    "bni": ("bank negara indonesia", "bbni"),
    "btn": ("bank tabungan negara", "bbtn"),
    "bca": ("bank central asia", "bbca"),
    "bsi": ("bank syariah indonesia", "bris"),
    "bi": ("bank indonesia",),
    "ojk": ("otoritas jasa keuangan",),
    "bei": ("bursa efek indonesia", "idx"),
    "idx": ("bursa efek indonesia", "bei"),
    "kpk": ("komisi pemberantasan korupsi",),
    "pln": ("perusahaan listrik negara", "pln"),
    "telkom": ("telekomunikasi indonesia", "telkom indonesia", "telkom", "tlkm"),
    "pertamina": ("pertamina",),
    "garuda": ("garuda indonesia", "giaa"),
    "mandiri": ("bank mandiri", "bmri"),
    "antam": ("aneka tambang", "antm"),
    "kemenkeu": ("kementerian keuangan",),
    "esdm": ("energi dan sumber daya mineral", "kementerian esdm"),
    "bumn": ("kementerian bumn", "badan usaha milik negara"),
    "kemendag": ("kementerian perdagangan",),
    "kemenperin": ("kementerian perindustrian",),
    "kemenhub": ("kementerian perhubungan",),
    "kemenkes": ("kementerian kesehatan",),
    "kementan": ("kementerian pertanian",),
    "kemensos": ("kementerian sosial",),
    "kejagung": ("kejaksaan agung",),
    "polri": ("kepolisian negara republik indonesia", "polri"),
    "tni": ("tentara nasional indonesia", "tni"),
    "dpr": ("dewan perwakilan rakyat", "dpr"),
    "mpr": ("majelis permusyawaratan rakyat", "mpr"),
    "mk": ("mahkamah konstitusi",),
    "ma": ("mahkamah agung",),
    "kpu": ("komisi pemilihan umum",),
    "bpk": ("badan pemeriksa keuangan",),
    "lps": ("lembaga penjamin simpanan",),
    "bps": ("badan pusat statistik",),
    "bpjs": ("bpjs",),
    "danantara": ("danantara",),
    "goto": ("goto gojek tokopedia", "goto"),
    "astra": ("astra international", "asii"),
    "indofood": ("indofood", "indf", "icbp"),
    "unilever": ("unilever", "unvr"),
    "indosat": ("indosat", "isat"),
    "xl": ("xl axiata", "excl"),
}

# Ranks, temporary-office and former markers that may precede the office title of a clause.
_LEAD = (
    r"(?:(?:mantan|eks|bekas|purnawirawan|former|ex|kini|sekarang|juga|yang|saat ini|sebagai|merangkap|selaku|"
    r"plt|plh|pj|pjs|ps|penjabat|pelaksana tugas|pelaksana harian|ad interim|senior|kombes|akbp|irjen|brigjen|"
    r"letjen|mayjen|jenderal|laksamana|kompol|akp|iptu|pol|tni)[\s.\-]+)*"
)
# Office titles. Suspects, victims, candidates, outside lawyers, shareholders and family are not titles.
_HEAD_WORDS = (
    r"wakil|waka|kepala(?!\s+keluarga)|menteri|wamen\w*|menko\w*|mensesneg|direktur|dirut|wadirut|presdir|"
    r"dir\w*krim\w*|dirres\w*|dirlantas|dirjen|direksi|ketua|waketum|ketum|sekjen|wasekjen|sekretaris|sekda|"
    r"anggota(?!\s+keluarga)|gubernur|wagub|bupati|wabup|wali\s*kota|walikota|camat|lurah|kapol\w*|wakapol\w*|"
    r"kasat\w*|wakasat\w*|kasi\w*|kabid\w*|kasub\w*|kanit\w*|kabag\w*|karo\w*|kadiv\w*|kakor\w*|kabareskrim|"
    r"wakabareskrim|kapuspen\w*|kapusdat\w*|kapus\w*|kajati|wakajati|kajari|kasipenkum|kadis\w*|kadin\w*|kaban|"
    r"kbo|dan(?:dim|rem|kor\w*|sat\w*|lan\w*|pus\w*|jen\w*|yon\w*)|wadan\w*|pangdam|pangkog\w*|panglima|komandan|"
    r"irwasum|irwasda|inspektur|irjen|juru\s+bicara|jubir|humas|komisaris|komut|komisioner|komite|"
    r"general\s+manager|gm|manager|manajer|assistant|asisten|asdep|deputi|staf|tenaga\s+ahli|"
    r"penasihat(?!\s+hukum)|koordinator|korwil|pimpinan|pemimpin|pendiri|founder|co-?founder|chairman|chairwoman|"
    r"chief|co-?ceo|ceo|cfo|coo|cto|cmo|president|vice\s+president|vp|svp|evp|avp|head|director|managing|"
    r"executive|sevp|panit\w*|dirtipid\w*|dirpol\w*|project|region|corporate|public\s+relations|"
    r"investor\s+relations|country|regional|area|group|department|southeast|rektor|dekan|dosen|guru\s+besar|"
    r"profesor|peneliti|analis|analyst|ekonom|economist|prakirawan|forecaster|hakim|jaksa|presiden|"
    r"perdana\s+menteri|sultan|uskup|bendahara|pengurus|pembina|pengawas|dewan|board|partner|penyidik|"
    r"karopenmas|spokesperson|spokesman|secretary|senator|duta\s+besar|dubes|rais|katib|widyaiswara|penyuluh|"
    r"petinggi|pejabat|bos|pemilik(?!\s+saham)|owner"
)
# The clause starts with a title, or ends it English style ("Digital Strategy Head BTN").
_HEAD_RE = re.compile(
    rf"^{_LEAD}(?:{_HEAD_WORDS})\b|^(?:[\w&,.\-]+\s+){{1,6}}(?:director|head|manager|officer|president)\b",
    re.IGNORECASE,
)
# A former marker counts at the clause start or before a title, so "Asosiasi Mobil Bekas" is not former.
_FORMER_CLAUSE_RE = re.compile(
    rf"(?:^|\b)(?:mantan|eks|bekas|former|ex)[\s-]+(?={_LEAD}(?:{_HEAD_WORDS})\b)"
    r"|^(?:mantan|eks|bekas|purnawirawan|former|ex)\b"
    r"|\(\s*(?:mantan|eks|bekas|purnawirawan|former|ex)\s*\)",    # "Direktur Utama Telkom (mantan)"
    re.IGNORECASE,
)
# "(mantan Kapolresta Tangerang)" is an earlier post in brackets, not a marker on the title before it (#801).
_EARLIER_POST_RE = re.compile(r"\(\s*(?:mantan|eks|bekas|former|ex)\b[\s-]+[^()\s][^()]*\)", re.IGNORECASE)
_PARTY = (
    r"(?:tersangka|terdakwa|korban|saksi|terpidana|terlapor|pelapor|penggugat|tergugat|calon|kandidat|bakal|"
    r"cawapres|capres|kuasa|pengacara|pengamat|politisi|politikus|kader|kini|sekarang)"
)
_NEW_CLAUSE = rf"(?:{_LEAD}(?:{_HEAD_WORDS})|{_PARTY}|mantan|eks|bekas)\b"
_SPLIT_RE = re.compile(
    r"\s*[;|]\s*|\s+/\s+|/(?=\s*(?:mantan|eks|bekas))"
    rf"|\s*,\s*(?={_NEW_CLAUSE})"
    rf"|\s+(?:yang\s+juga|sekaligus|merangkap|serta)\s+(?={_NEW_CLAUSE})"
    r"|\s+(?=\b(?:kini|sekarang)\b)",
    re.IGNORECASE,
)
_AND_RE = re.compile(rf"\s+(?:dan|and|&)\s+(?={_NEW_CLAUSE})", re.IGNORECASE)
# What follows these names a case, a counterpart or a scope, not the employer.
_CUT_RE = re.compile(
    r"\b(?:untuk|terhadap|kepada|kasus|terkait|asal|melawan|periode|bidang\s+hubungan\s+dengan|for\s+the)\b.*$",
    re.IGNORECASE,
)
_NOT_PERSON_RE = re.compile(
    r"^(?:istri|suami|anak|ibu(?:nda)?|ayah(?:anda)?|orang\s?tua|keluarga|adik|kakak|sepupu|korban|warga|pelaku|"
    r"tersangka|terdakwa|saksi|penggugat|tergugat|penulis|sopir|pengemudi|pekerja|seorang|petugas|juru\s+bicara|"
    r"jubir|kuasa\s+hukum|pihak|pengacara|admin|pemilik|oknum|pria|wanita|perempuan|narasumber|kepala|ketua|"
    r"direktur|menteri|manajemen|humas|karyawan|pegawai)\b",
    re.IGNORECASE,
)
_OFFICE_NAME_RE = re.compile(r"(?:waka|ka)(?:pol(?:da|res\w*|sek|ri)|jati|jari)\b", re.IGNORECASE)
_INITIALS_ALIAS_RE = re.compile(r"[A-Z]{1,4}\s+alias\b")
_COUNTRIES = frozenset(
    "as amerika israel iran inggris jepang china tiongkok cina korea korsel korut malaysia singapura filipina "
    "thailand vietnam india pakistan rusia ukraina prancis jerman italia spanyol australia belanda turki turkiye "
    "mesir qatar lebanon suriah irak yaman palestina uea kuba venezuela brasil argentina meksiko kanada myanmar "
    "kamboja laos brunei arab saudi eropa taiwan hongkong afghanistan yordania kuwait oman bahrain swiss swedia "
    "norwegia denmark finlandia polandia hungaria austria belgia portugal yunani selandia nigeria sudan libya "
    "aljazair maroko tunisia kolombia chile peru bangladesh nepal sri timor".split()
)
# Words that cannot identify an organisation on their own.
_SINGLE_BLOCK = frozenset(
    "pemerintah kementerian polisi kepolisian dinas partai universitas istana kabinet kota kabupaten provinsi "
    "negara yayasan koperasi bank grup group rumah sakit sekolah kampus pengadilan kejaksaan dewan komisi lembaga "
    "badan direktorat sekretariat perusahaan perseroan indonesia jakarta bandung surabaya bali jawa media tim "
    "satgas polda polres polsek kodim koramil fraksi dpp dpd dpw dpc bumn bumd umkm asn pers nasional daerah pusat "
    "presiden menteri direktur ketua kepala humas komite forum asosiasi federasi serikat aliansi hakim jaksa "
    "mahkamah dprd kpud pt cv tbk persero rs puskesmas kantor cabang unit divisi biro departemen agung republik ri "
    "keuangan hukum energi pangan pendidikan kesehatan digital global asia utama umum senior riset ekonomi bisnis "
    "teknologi investasi capital energy agama pertanian perdagangan perhubungan sekuritas securities markets "
    "research chief lantas reskrim satreskrim satlantas ditreskrimum ditlantas direksi komisaris sekjen warga islam "
    "kristen katolik pemuda mahasiswa buruh desa kelurahan kecamatan".split()
)
# Real institutions whose two words are both in _SINGLE_BLOCK.
_TWO_WORD_ORGS = frozenset(
    ["bank indonesia", "kejaksaan agung", "mahkamah agung", "dewan pers", "badan pangan"]
    + ["kementerian " + w for w in "keuangan agama hukum pertanian perdagangan perhubungan kesehatan pendidikan umum".split()]
)
_LEGAL_WORDS = frozenset("pt tbk persero perum cv inc ltd corp co llc plc perumda limited".split())
# An office title that implies its institution (exact name only).
_OFFICE_INSTITUTION = (
    (re.compile(r"^kapol(?=(?:resta|restabes|res|sek|da)\b)(\w+)(.*)$"), r"pol\1\2"),
    (re.compile(r"^kapolri$"), "polri"),
    (re.compile(r"^bupati (.+)$"), r"pemerintah kabupaten \1"),
    (re.compile(r"^wali ?kota (.+)$"), r"pemerintah kota \1"),
    (re.compile(r"^gubernur (?!bank\b|the fed|bi$|boj|federal)(.+)$"), r"pemerintah provinsi \1"),
    (re.compile(r"^menteri (.+)$"), r"kementerian \1"),
    (re.compile(r"^jaksa agung$"), "kejaksaan agung"),
    (re.compile(r"^kajati (.+)$"), r"kejaksaan tinggi \1"),
    (re.compile(r"^kajari (.+)$"), r"kejaksaan negeri \1"),
    (re.compile(r"^(?:kepala dinas|kadis) (.+)$"), r"dinas \1"),
    (re.compile(r"^camat (.+)$"), r"kecamatan \1"),
    (re.compile(r"^lurah (.+)$"), r"kelurahan \1"),
    (re.compile(r"^rektor (.+)$"), r"\1"),
)
_PREFIX_ALIASES = (
    ("pemkab ", "pemerintah kabupaten "),
    ("pemkot ", "pemerintah kota "),
    ("pemprov ", "pemerintah provinsi "),
    ("kejati ", "kejaksaan tinggi "),
    ("kejari ", "kejaksaan negeri "),
    ("pemerintah kelurahan ", "kelurahan "),
    ("kepolisian daerah ", "polda "),
    ("kepolisian resor ", "polres "),
    ("kepolisian sektor ", "polsek "),
)
# Shorthands too ambiguous to expand on their own.
_AMBIGUOUS_ACRONYMS = frozenset("bumn ma mandiri xl garuda astra".split())
_LEAD_RE = re.compile(rf"^{_LEAD}", re.IGNORECASE)
_REPUBLIC_SUFFIX_RE = re.compile(r"\s+(?:ri|republik indonesia)$")
# After a company name, these name a branch of it rather than a longer-named subsidiary.
_BRANCH_TAIL_RE = re.compile(r"(?:unit|cabang|area|wilayah|regional|region|divisi|divre|daop|daerah|kantor|up3|uid|uiw|uip)\b")


@dataclass(frozen=True)
class EntityNode:
    entity_id: int
    name: str
    entity_type: str
    ticker: Optional[str] = None
    subtype: Optional[str] = None


@dataclass(frozen=True)
class MentionInput:
    sitemap_id: int
    entity_id: int
    role_text: Optional[str] = None
    posted_at: Optional[int] = None


@dataclass(frozen=True)
class ComentionInput:
    entity_a: int
    entity_b: int
    co_count: int
    npmi: float


@dataclass(frozen=True)
class AffiliationRecord:
    person_entity_id: int
    org_entity_id: int
    role_label: str
    is_former: bool
    is_corsec_or_spokesperson: bool
    evidence_count: int
    confidence: float
    first_seen: Optional[date]
    last_seen: Optional[date]


def is_former_role(role_text: Optional[str]) -> bool:
    """Return True if role_text indicates a former officer (mantan/eks/bekas/purnawirawan/ex-)."""
    if not role_text:
        return False
    return bool(FORMER_ROLE_RE.search(role_text))


def is_corsec_or_spokesperson_role(role_text: Optional[str]) -> bool:
    """Return True if role_text indicates a Corporate Secretary, IR, Humas, Dirut, or official spokesperson."""
    if not role_text:
        return False
    return bool(CORSEC_SPOKESPERSON_RE.search(role_text))


def _posted_at_to_date(posted_at: Optional[object]) -> Optional[date]:
    if posted_at is None:
        return None
    if isinstance(posted_at, date):
        return posted_at
    if isinstance(posted_at, int) and posted_at >= 19000101:
        y = posted_at // 10000
        m = (posted_at // 100) % 100
        d = posted_at % 100
        try:
            return date(y, m, d)
        except ValueError:
            return None
    return None


def _norm(text: str) -> str:
    return _NORMALIZER.normalize(text or "")


def _fold(text: str) -> str:
    for short, full in _PREFIX_ALIASES:
        if text.startswith(short):
            text = full + text[len(short):]
    return _REPUBLIC_SUFFIX_RE.sub("", text)


def _name_form(text: str) -> str:
    """Normalized words without legal forms."""
    return " ".join(t for t in _norm(re.sub(r"[/,()\[\]]", " ", text)).split() if t not in _LEGAL_WORDS)


@lru_cache(maxsize=None)
def _org_names(name: str) -> frozenset:
    """Complete name forms of an organisation: without legal words, the bracketed name, exact acronym equivalents."""
    raws = [re.sub(r"\([^)]*\)", " ", name), name] + re.findall(r"\(([^)]+)\)", name)
    forms = {form for form in (_fold(_name_form(raw)) for raw in raws) if form}
    for acronym, expansions in _ORG_ACRONYM_MAP.items():
        if acronym in _AMBIGUOUS_ACRONYMS:
            continue
        full = {_fold(_name_form(e)) for e in expansions if len(e.split()) > 1}
        if acronym in forms or full & forms:
            forms |= {acronym} | full

    def identifies(form: str) -> bool:
        words = form.split()
        if len(words) == 1:
            w = words[0]
            return len(w) >= 2 and not w.isdigit() and w not in _SINGLE_BLOCK and w not in _COUNTRIES
        return len(words) > 2 or form in _TWO_WORD_ORGS or not all(w in _SINGLE_BLOCK for w in words)

    return frozenset(filter(identifies, forms))


@lru_cache(maxsize=None)
def _issuer_short_names(name: str, ticker: str) -> frozenset:
    """Listed issuers only: verified aliases (data/reference) and leading short forms of two or more words."""
    forms = set()
    for alias in load_verified_ticker_aliases().get(ticker, ()):
        form = _name_form(alias)
        if form and not (len(form.split()) == 1 and (form in _SINGLE_BLOCK or len(form) < 4)):
            forms.add(form)
    words = _name_form(re.sub(r"\([^)]*\)", " ", name)).split()
    for base in [words] + ([words[1:]] if words[:1] == ["bank"] else []):
        for n in range(2, len(words)):
            if not all(w in _SINGLE_BLOCK or w == "internasional" for w in base[:n]):
                forms.add(" ".join(base[:n]))
    return frozenset(forms)


@lru_cache(maxsize=None)
def _split_clauses(role: str) -> Tuple[Tuple[str, bool], ...]:
    """(clause, is_former) pairs. A former marker covers its own clause and those joined to it by 'dan'."""
    out: List[Tuple[str, bool]] = []
    for part in _SPLIT_RE.split(" ".join(role.split())):
        former = False
        for clause in _AND_RE.split(part or ""):
            clause = clause.strip(" ,;/-")
            if not clause:
                continue
            if _FORMER_CLAUSE_RE.search(_EARLIER_POST_RE.sub("", clause)):
                former = True
            elif re.match(r"(?:kini|sekarang|saat ini)\b", clause, re.IGNORECASE):
                former = False
            out.append((clause, former))
    return tuple(out)


def _match_clause(clause: str, orgs, company_names: Set[str]) -> Optional[Tuple[float, int]]:
    """Return (score, org_entity_id) for the organisation this clause names after its title, else None.

    `orgs` holds (entity_id, name forms, ticker) of the article. Longest name wins, then the leftmost.
    """
    if not _HEAD_RE.match(clause):
        return None
    cut = _CUT_RE.sub("", clause)
    text = _name_form(cut)
    if not text:
        return None
    core = _REPUBLIC_SUFFIX_RE.sub("", re.sub(r"^wakil ", "", _LEAD_RE.sub("", text + " ").strip()))
    implied = next((_fold(rx.sub(repl, core)) for rx, repl in _OFFICE_INSTITUTION if rx.match(core)), None)
    folded = " " + text + " "
    for short, full in _PREFIX_ALIASES:
        folded = folded.replace(" " + short, " " + full)

    # (words matched, -position, -entity_id, score, matched span in `folded`)
    candidates = []
    for oid, names, ticker in orgs:
        if ticker:
            found = re.search(rf"(?<!\w){re.escape(ticker)}(?!\w)", cut)
            if found and found.start() > 0:
                candidates.append((1, -found.start(), -oid, 0.95, None))
        for name in names:
            if name == implied:
                candidates.append((len(name.split()) + 1, 0, -oid, 0.92, None))
            start = folded.find(f" {name} ")
            while start >= 0:
                end = start + len(name) + 1
                following = folded[end:].split()[:1]
                # A title has to come before the organisation; a country after it names a foreign body.
                if start > 0 and not (following and following[0] in _COUNTRIES):
                    candidates.append((len(name.split()), -start, -oid, 1.0, (start + 1, end)))
                start = folded.find(f" {name} ", start + 1)
    if not candidates:
        return None
    _, _, neg_oid, score, span = max(candidates, key=lambda c: c[:3])
    if span is not None:
        name, tail = folded[span[0]:span[1]], folded[span[1]:].split()
        longer = any(f"{name} {' '.join(tail[:n])}" in company_names for n in range(1, min(6, len(tail)) + 1))
        # "Bursa Efek Indonesia (BEI)": a bracket after the name is its own acronym, not a longer company.
        if longer and not _BRANCH_TAIL_RE.match(tail[0]) and not re.search(
            rf"\(\s*(?:pt\s+)?{re.escape(tail[0])}\b", cut, re.IGNORECASE
        ):
            return None
    return score, -neg_oid


def _is_not_a_person(name: str) -> bool:
    """Descriptors, offices, lower-case phrases and initials with an alias that NER tagged as PERSON."""
    n = name.strip()
    return bool(
        n[:1].islower() or _NOT_PERSON_RE.match(n) or _OFFICE_NAME_RE.match(n) or _INITIALS_ALIAS_RE.match(n)
    )


def build_affiliations(
    *,
    entities: Sequence[EntityNode],
    mentions: Sequence[MentionInput],
    comentions: Sequence[ComentionInput] = (),
    min_comention_count: int = 5,
    min_comention_npmi: float = 0.45,
    allow_comention_fallback: bool = True,
) -> List[AffiliationRecord]:
    """Build person-organization affiliations at $0/day LLM cost.

    Enforces:
    - SYS-320 CLEAN_ENTITY_TYPES = ('PERSON', 'ORGANIZATION') and credited-source filtering.
    - Multi-word & KSEI homonym guard on PERSON entities (0 single-word homonym merges).
    - One clause of `role_text` with an office title that also names the organisation; `role_label` is that
      clause, and `mantan`/`eks`/`bekas` set `is_former` per clause.

    `comentions`, `min_comention_*` and `allow_comention_fallback` are accepted for existing callers and
    ignored: a co-mention is not evidence of a role (#799).
    """
    credited = load_credited_source_names()
    persons: Set[int] = set()
    orgs: Dict[int, EntityNode] = {}
    for ent in entities:
        if ent.entity_type not in CLEAN_ENTITY_TYPES or not is_clean_node(ent, credited_names=credited):
            continue
        if ent.entity_type == "PERSON":
            if not is_ksei_person_guarded(ent.name) and not _is_not_a_person(ent.name):
                persons.add(ent.entity_id)
        else:
            orgs[ent.entity_id] = ent

    # Multi-word names of "PT ..." companies: a clause naming a longer one names the subsidiary, not the parent.
    company_names = {
        form
        for o in orgs.values()
        if re.match(r"PT\b", o.name)
        for form in _org_names(o.name)
        if len(form.split()) > 1
    }

    orgs_by_sitemap: Dict[int, Set[int]] = defaultdict(set)
    person_role_mentions: List[MentionInput] = []
    for m in mentions:
        if m.entity_id in orgs:
            orgs_by_sitemap[m.sitemap_id].add(m.entity_id)
        elif m.entity_id in persons and m.role_text and m.role_text.strip():
            person_role_mentions.append(m)

    def org_entry(oid: int):
        o = orgs[oid]
        ticker = (o.ticker or "").strip().upper()
        ticker = "" if ticker in COLLISION_TICKERS else ticker
        names = _org_names(o.name)
        return oid, (names | _issuer_short_names(o.name, ticker)) if ticker else names, ticker

    # Accumulators keyed by (person_entity_id, org_entity_id, is_former)
    role_counts: Dict[Tuple[int, int, bool], Counter] = defaultdict(Counter)
    ev_sitemaps: Dict[Tuple[int, int, bool], Set[int]] = defaultdict(set)
    score_sum: Dict[Tuple[int, int, bool], float] = defaultdict(float)
    corsec_flag: Dict[Tuple[int, int, bool], bool] = defaultdict(bool)
    seen_dates: Dict[Tuple[int, int, bool], List[date]] = defaultdict(list)

    for m in person_role_mentions:
        article_orgs = [org_entry(oid) for oid in sorted(orgs_by_sitemap.get(m.sitemap_id, ()))]
        if not article_orgs:
            continue
        for clause, former in _split_clauses(m.role_text):
            matched = _match_clause(clause, article_orgs, company_names)
            if matched is None:
                continue
            score, oid = matched
            key = (m.entity_id, oid, former)
            if m.sitemap_id in ev_sitemaps[key]:
                continue
            ev_sitemaps[key].add(m.sitemap_id)
            role_counts[key][clause] += 1
            score_sum[key] += min(0.95, 0.84 + 0.10 * score)
            corsec_flag[key] |= is_corsec_or_spokesperson_role(clause)
            dt = _posted_at_to_date(m.posted_at)
            if dt is not None:
                seen_dates[key].append(dt)

    results: List[AffiliationRecord] = []
    for key in sorted(ev_sitemaps):
        pid, oid, former = key
        cnt = len(ev_sitemaps[key])
        conf = round(min(0.99, score_sum[key] / cnt + min(0.05, 0.01 * (cnt - 1))), 4)
        results.append(
            AffiliationRecord(
                person_entity_id=pid,
                org_entity_id=oid,
                role_label=role_counts[key].most_common(1)[0][0],
                is_former=former,
                is_corsec_or_spokesperson=corsec_flag[key],
                evidence_count=cnt,
                confidence=conf,
                first_seen=min(seen_dates[key], default=None),
                last_seen=max(seen_dates[key], default=None),
            )
        )
    return results
