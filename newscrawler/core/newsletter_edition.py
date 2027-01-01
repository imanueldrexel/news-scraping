"""The 5-minute edition (SYS-83 #240): the day's 6-8 top stories, a 60-second
block and a one-line Sekilas list, in at most WORD_BUDGET words.

It is built from the full digest's shown clusters after SYS-82 summarized them --
no extra summary calls. One editor call reads the candidates' `inti` (not only
their headlines, so it sees two clusters that report the same event) and answers
JSON: which candidates are duplicates, which are `utama`, and the 60-second
sentences. `parse_editor` holds the answer to the owner's rules (2026-10-05):
6-8 stories, at most 2 per section, at least 2 non-finance when non-finance
stories carried by >= 3 portals exist, one story per event, 3-5 sentences of
<= 18 words about different top stories with no number the articles lack. A
refused answer is asked again once with the reason; then `deterministic` picks
by portal count under the same quotas, finance first, and the 60-second block is
the top four stories' `sekilas` lines. The fallback is counted, like SYS-68's.

The full digest is unchanged by this module: it stays the archive, the edition
is a second file, digests/YYYY-MM-DD-ringkas.md, in the same markdown grammar
(newsletter_pdf renders it for a phone, OPS-42).
"""
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Callable, Dict, FrozenSet, Hashable, List, NamedTuple, Optional, Sequence, Set, Tuple

if TYPE_CHECKING:
    from newscrawler.core.newsletter_generator import Story

from newscrawler.core import market_strip as market_strip_mod
from newscrawler.core import newsletter_copy as copy
from newscrawler.core import newsletter_relevance as relevance
from newscrawler.core import public_safe
from newscrawler.core import story_words
from newscrawler.core.constants import NEWSLETTER_FORMAT, SOURCE_AUTHORITY
from newscrawler.core.filter_rubric import TOPICS_FINANCE
from newscrawler.core.llm_json import Rejected, ask_json, json_object
from newscrawler.core.newsletter_schema import (
    EditionDoc,
    LeadStory,
    MarketTicker,
    QuickHit,
    SourceRef,
    TimelinePoint,
)
from newscrawler.core.price_source import PriceSource
from newscrawler.core.source_check import suspicious_entity_slashes, unhedged_future_dates, unsupported_number
from newscrawler.core.story_arc import REASONS as ARC_REASONS
from newscrawler.core.story_arc import StoryArc, write_arc
from newscrawler.core.story_summary import pick_articles, words
from newscrawler.core.summarizer import QuotaExhausted, SummarizerError
from newscrawler.core.thread_finder import find_thread

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CANDIDATES_PER_SECTION = 3
SEKILAS_PER_SECTION = 3
WORD_BUDGET = 1200
EDITION_SUFFIX = "-ringkas"
EDITION_JSON_SUFFIX = "-edition.json"
# CTO/owner decision 2026-10-05 (.10x/decisions/cto/newsletter-5min-edition.md):
# the day's GUARANTEED_TOP largest stories (by portal count) are always candidates and,
# when not a top story, always get a Sekilas line; and a Sekilas line that repeats a top
# story is hidden (`echoes`).
GUARANTEED_TOP = 6
GROUP_TERKAIT_MAX = 3          # SYS-135: members named on a top story's Terkait line
GROUP_TERKAIT_WRAP = 5         # SYS-230: a story naming more listed companies is a market wrap and has no line
GROUP_TERKAIT_MEMORY_DAYS = 7  # SYS-231: a line shown in an edition this many days back is not shown again
ECHO_MIN_EVENT_WORDS = 2       # shared content words that are not names: what happened, not only who
ECHO_MIN_EVENT_WORDS_UNNAMED = 4   # ... when no name is shared: a name that opens both sentences is not
                                   # recognised ("Komdigi ..."; 10-03's sisa-kuota story twice, v5 replay)

@dataclass(frozen=True)
class EditorPolicy:
    """SYS-149 (#339): the editor's rules in one record. `build_prompt` writes
    their numbers into the prompt and `parse_editor` / `deterministic` enforce
    the same record, so the two can never disagree. NEWSLETTER_ARCS picks the
    policy: today's 6-8 summaries, or the story arcs' 3-4 deep stories."""
    utama_min: int
    utama_max: int
    max_per_section: int
    min_non_finance: int          # when that many distinct non-finance events reached ...
    non_finance_min_portals: int  # ... this many portals (fewer qualify: fewer are asked)
    sixty_min: int
    sixty_max: int
    sixty_words: int
    fallback_utama: int           # the deterministic fallback's picks ...
    fallback_sixty: int           # ... and its 60-second sentences (their sekilas lines)


# The owner's rules of 2026-10-05 (SYS-83), unchanged.
POLICY_TODAY = EditorPolicy(utama_min=6, utama_max=8, max_per_section=2, min_non_finance=2, non_finance_min_portals=3,
                            sixty_min=3, sixty_max=5, sixty_words=18, fallback_utama=6, fallback_sixty=4)
# The story arcs (tracker #336, owner 2026-10-13): 3-4 deep stories. ">= 1 non-finance" is the scaled
# default of 2-of-6-8, flagged for the owner on SYS-149. A 60-second sentence per top story at most.
POLICY_ARCS = EditorPolicy(utama_min=3, utama_max=4, max_per_section=2, min_non_finance=1, non_finance_min_portals=3,
                           sixty_min=3, sixty_max=4, sixty_words=18, fallback_utama=4, fallback_sixty=3)
_EXAMPLE_UTAMA = (12, 3, 5, 18, 1, 9)

PROMPT = (
    "Kamu pemimpin redaksi briefing berita harian berbahasa Indonesia untuk pembaca yang mengikuti ekonomi\n"
    "dan bisnis. Seluruh edisi harus terbaca dalam 5 menit.\n"
    "\n"
    "Di bawah ada {n} kandidat berita {tanggal}, satu per baris:\n"
    "id | rubrik | jumlah portal | judul | inti\n"
    "\n"
    "TUGAS\n"
    "1. duplikat: kelompokkan id yang membahas peristiwa YANG SAMA (mis. dua berita tentang data IPO BEI yang\n"
    "   sama), bukan sekadar topik yang mirip.\n"
    "2. utama: pilih {utama_min}-{utama_max} id terpenting, urut dari yang terpenting. Utamakan keputusan resmi, "
    "dampak luas bagi\n"
    "   ekonomi, pasar, atau publik, dan jumlah portal yang tinggi. Maks {max_per_section} dari rubrik yang sama.\n"
    "   Satu id per peristiwa. Utamakan rubrik ekonomi, tetapi sertakan paling sedikit {min_non_finance} berita "
    "dari rubrik\n"
    "   non-ekonomi bila ada yang penting.\n"
    "3. ringkas_60_detik: {sixty_min}-{sixty_max} kalimat SAJA (bukan satu kalimat untuk setiap berita utama), "
    "masing-masing\n"
    "   maks {sixty_words} kata, tiap kalimat tentang satu berita utama yang berbeda dan terpenting, ditulis ulang dari\n"
    "   \"inti\" tanpa fakta baru.\n"
    "\n"
    "Balas HANYA dengan JSON valid:\n"
    "{{\"duplikat\": [[3, 7]], \"utama\": [{contoh_utama}],\n"
    "  \"ringkas_60_detik\": [{{\"id\": 12, \"kalimat\": \"...\"}}]}}\n"
    "\n"
    "KANDIDAT\n"
    "{kandidat}"
)

HOOK_MAX_WORDS = 25
STAT_OF_DAY_MAX_WORDS = 20

# SYS-311 (#666): Morning Brew + Smart Brevity v2 editor prompt returning hook,
# stat_of_day, utama, and ringkas_60_detik.
PROMPT_V2 = (
    "Kamu pemimpin redaksi briefing berita harian berbahasa Indonesia dengan gaya Smart Brevity dan Morning Brew:\n"
    "ringkas, jernih, percakapan cerdas, tanpa clickbait, tanpa tanda seru. Seluruh edisi harus terbaca dalam 5 menit.\n"
    "\n"
    "Di bawah ada {n} kandidat berita {tanggal}, satu per baris:\n"
    "id | rubrik | jumlah portal | judul | inti\n"
    "\n"
    "TUGAS\n"
    "1. duplikat: kelompokkan id yang membahas peristiwa YANG SAMA, bukan sekadar topik mirip.\n"
    "2. hook: 1 kalimat pembuka bernada percakapan cerdas tentang benang merah hari ini (maks 25 kata, tanpa fakta baru\n"
    "   atau angka yang tidak ada di kandidat).\n"
    "3. stat_of_day: 1 angka paling mencolok hari ini beserta konteks singkatnya dari salah satu berita utama\n"
    "   (maks 20 kata, salin angka persis seperti di teks kandidat).\n"
    "4. utama: pilih {utama_min}-{utama_max} id terpenting, urut dari yang terpenting. Utamakan keputusan resmi, dampak\n"
    "   luas bagi ekonomi, pasar, atau publik, dan jumlah portal tinggi. Maks {max_per_section} dari rubrik yang sama.\n"
    "   Satu id per peristiwa. Sertakan paling sedikit {min_non_finance} berita dari rubrik non-ekonomi bila ada.\n"
    "5. ringkas_60_detik: {sixty_min}-{sixty_max} kalimat SAJA (bukan satu kalimat untuk setiap berita utama),\n"
    "   masing-masing maks {sixty_words} kata, tiap kalimat tentang satu berita utama berbeda, tanpa fakta baru.\n"
    "\n"
    "Balas HANYA dengan JSON valid:\n"
    "{{\"duplikat\": [[3, 7]], \"hook\": \"...\", \"stat_of_day\": \"...\", \"utama\": [{contoh_utama}],\n"
    "  \"ringkas_60_detik\": [{{\"id\": 12, \"kalimat\": \"...\"}}]}}\n"
    "\n"
    "KANDIDAT\n"
    "{kandidat}"
)


@dataclass
class Candidate:
    """A shown cluster of the full digest, as the editor sees it. `id` is its
    1-based position: sections in SECTION_ORDER, clusters in rank order.
    `guaranteed`: one of the day's GUARANTEED_TOP largest stories."""
    id: int
    topic: str
    cluster: "Story"
    guaranteed: bool = False

    @property
    def story(self):
        return self.cluster.summary

    @property
    def summarized(self) -> bool:
        return self.story is not None

    @property
    def portals(self) -> int:
        return len(self.cluster.outlets)

    @property
    def finance(self) -> bool:
        return self.topic in TOPICS_FINANCE


@dataclass
class Choice:
    """The edition's picks: `utama` ids most important first, the 60-second
    sentences as (id, sentence), and the duplicate groups (sets of ids)."""
    utama: List[int]
    sixty: List[Tuple[int, str]]
    groups: List[set] = field(default_factory=list)
    sixty_trimmed: int = 0        # 60-second sentences past SIXTY_MAX that were left out (whole)
    hook: str = ""                # SYS-311: v2 conversational opening hook
    stat_of_day: str = ""         # SYS-311: v2 highlighted figure of the day


@dataclass
class Edition:
    markdown: str
    words: int
    utama: int
    sekilas: int
    unsummarized: int             # candidates left out because they have no summary
    editor_fallback: bool
    editor_rejections: List[str]  # each refused or failed editor answer's reason, in order
    sixty_trimmed: int = 0
    echoes_hidden: List[str] = field(default_factory=list)   # Sekilas lines hidden as repeats of a top story
    # DBT-75 (#347): what the edition was built from, for replays: the candidates, the choice, the kept
    # Sekilas lines and the ids hidden as echoes. Not part of stats() (not stored in the row).
    trace: dict = field(default_factory=dict)
    # SYS-149 (#339): with the story arcs, their counts (None without arcs). The edition's stories (judul,
    # terkait and alur sitemap ids, Terkait tickers) are stored with or without arcs (SYS-151, SYS-231).
    arcs: Optional[dict] = None
    stories: Optional[list] = None
    doc: Optional[EditionDoc] = None

    def stats(self) -> dict:
        """The `_edition` entry of newsletter_digests.categories."""
        out = {"built": True, "words": self.words, "utama": self.utama, "sekilas": self.sekilas,
               "unsummarized": self.unsummarized, "editor_fallback": self.editor_fallback,
               "editor_rejections": list(self.editor_rejections), "sixty_trimmed": self.sixty_trimmed,
               "echoes_hidden": list(self.echoes_hidden)}
        if self.arcs is not None:
            out["arcs"] = dict(self.arcs)
        if self.stories is not None:
            out["stories"] = list(self.stories)
        return out


@dataclass
class ArcInputs:
    """What the story arcs (SYS-149) need from the day's plan: NEWS_L1's search
    (thread_finder), the timeline rows' lookup, and a story's centroid (the
    normalized mean L1 vector of its articles)."""
    search: Callable
    lookup: Callable
    centroid: Callable[[list], Sequence[float]]
    past: Sequence[dict] = ()     # SYS-151: the last editions' {"day", "stories"}, newest first


class GroupNews(NamedTuple):
    """SYS-135 (ADR-034): what a top story's Terkait line is built from. No model call: KSEI owner groups only."""
    named: Dict[int, Set]           # sitemap_id -> the listed companies (entity ids) the article names
    groups: Sequence[FrozenSet]     # link_graph.build_groups on the latest KSEI as_of
    week: Dict[Hashable, int]       # listed company -> this week's articles that name it
    tickers: Dict[Hashable, str]    # the listed members' tickers
    shown: Sequence[FrozenSet[str]] = ()    # SYS-231: the ticker sets of the lines of the last editions


def group_members(cand: Candidate, news: GroupNews) -> List[str]:
    """The tickers of the other listed members of the groups the story's `terkait` articles name, that are
    in this week's news: at most GROUP_TERKAIT_MAX, most mentioned this week first. None on a market wrap."""
    related = cand.cluster.related or cand.cluster.articles
    named = set().union(*(news.named.get(a["sitemap_id"], ()) for a in related))
    if len(named & news.tickers.keys()) > GROUP_TERKAIT_WRAP:
        return []
    others = {m for g in news.groups if g & named for m in g
              if m not in named and m in news.tickers and news.week.get(m, 0) > 0}
    ranked = sorted(others, key=lambda m: (-news.week[m], news.tickers[m]))
    members = [news.tickers[m] for m in ranked[:GROUP_TERKAIT_MAX]]
    return [] if frozenset(members) in news.shown else members


def _terkait(cand: Candidate, news: Optional[GroupNews]) -> List[str]:
    members = group_members(cand, news) if news else []
    return [f"**{copy.GROUP_TERKAIT}** {', '.join(members)}", ""] if members else []


def edition_path(digest_path: str) -> str:
    """digests/2026-10-04.md -> digests/2026-10-04-ringkas.md"""
    root, ext = os.path.splitext(digest_path)
    return f"{root}{EDITION_SUFFIX}{ext or '.md'}"


def edition_json_path(digest_path: str) -> str:
    """digests/2026-10-04.md -> digests/2026-10-04-edition.json"""
    root, _ = os.path.splitext(digest_path)
    return f"{root}{EDITION_JSON_SUFFIX}"


def _edition_format(fmt: Optional[str] = None) -> str:
    if fmt is not None:
        return fmt.strip().lower() or "v1"
    env = os.getenv("NEWSLETTER_FORMAT")
    return (env if env is not None else NEWSLETTER_FORMAT).strip().lower() or "v1"


def candidates(sections: Sequence[dict]) -> List[Candidate]:
    """Each section's top CANDIDATES_PER_SECTION shown clusters, plus any of the
    day's GUARANTEED_TOP largest (by portal count; ties in section and rank
    order) that rank lower in a crowded section -- 2026-09-28's IHSG close, 14
    portals, was 4th in Pasar behind three 18-19-portal stories."""
    eligible_sections = [
        (section["topic"], [c for c in section["clusters"] if relevance.edition_eligible(Candidate(0, section["topic"], c))])
        for section in sections
    ]
    shown = [c for _, clusters in eligible_sections for c in clusters]
    top = {id(c) for c in sorted(shown, key=lambda c: -len(c.outlets))[:GUARANTEED_TOP]}
    out = []
    for topic, clusters in eligible_sections:
        for rank, cluster in enumerate(clusters):
            if rank < CANDIDATES_PER_SECTION or id(cluster) in top:
                out.append(Candidate(len(out) + 1, topic, cluster, guaranteed=id(cluster) in top))
    return out


def build_prompt(cands: Sequence[Candidate], digest_date: date, policy: EditorPolicy = POLICY_TODAY,
                 fmt: str = "v1") -> str:
    lines = [f"{c.id} | {copy.SECTION_NAMES.get(c.topic, c.topic)} | {c.portals} | {c.story.judul} | {c.story.inti}"
             for c in cands if c.summarized]
    example = ", ".join(str(i) for i in _EXAMPLE_UTAMA[:policy.utama_min])
    template = PROMPT_V2 if fmt == "v2" else PROMPT
    return template.format(n=len(lines), tanggal=copy.tanggal(digest_date), kandidat="\n".join(lines),
                           utama_min=policy.utama_min, utama_max=policy.utama_max, max_per_section=policy.max_per_section,
                           min_non_finance=policy.min_non_finance, sixty_min=policy.sixty_min, sixty_max=policy.sixty_max,
                           sixty_words=policy.sixty_words, contoh_utama=example)


# ── Rules ───────────────────────────────────────────────────────────────────

def _merge(groups: Sequence[Sequence[int]]) -> List[set]:
    """Duplicate groups with any shared id joined (the same event is one event)."""
    merged: List[set] = []
    for group in groups:
        group = set(group)
        for other in [m for m in merged if m & group]:
            group |= other
            merged.remove(other)
        if len(group) > 1:
            merged.append(group)
    return merged


def _group_of(cid: int, groups: Sequence[set]):
    for k, group in enumerate(groups):
        if cid in group:
            return k
    return ("own", cid)


def _pick(pool: Sequence[Candidate], limit: int, reserve_non_finance: int, groups: Sequence[set],
          max_per_section: int = POLICY_TODAY.max_per_section) -> List[Candidate]:
    """In `pool` order: at most `max_per_section` per section and one per event;
    the best `reserve_non_finance` non-finance stories first, then finance
    stories, then the remaining non-finance ones, up to `limit`."""
    picked: List[Candidate] = []

    def fits(c):
        return (c not in picked and len(picked) < limit
                and sum(p.topic == c.topic for p in picked) < max_per_section
                and all(_group_of(p.id, groups) != _group_of(c.id, groups) for p in picked))

    for c in pool:
        if not c.finance and sum(not p.finance for p in picked) < reserve_non_finance and fits(c):
            picked.append(c)
    for wanted in (True, False):
        for c in pool:
            if c.finance == wanted and fits(c):
                picked.append(c)
    return picked


def required_non_finance(cands: Sequence[Candidate], groups: Sequence[set] = (),
                         policy: EditorPolicy = POLICY_TODAY) -> int:
    """How many non-finance top stories the rules ask for: `policy.min_non_finance`, or
    fewer when fewer distinct non-finance events reached `policy.non_finance_min_portals`."""
    eligible = {_group_of(c.id, groups) for c in cands
                if c.summarized and not c.finance and c.portals >= policy.non_finance_min_portals}
    return min(policy.min_non_finance, len(eligible))


def _by_portals(cands: Sequence[Candidate]) -> List[Candidate]:
    return sorted((c for c in cands if c.summarized), key=lambda c: (-c.portals, c.id))


def deterministic(cands: Sequence[Candidate], groups: Sequence[set] = (), policy: EditorPolicy = POLICY_TODAY) -> Choice:
    """The editor's fallback: by portal count under the same quotas, finance first;
    the 60-second block is the top `policy.fallback_sixty` stories' `sekilas` lines."""
    pool = _by_portals(cands)
    picked = _pick(pool, policy.fallback_utama, required_non_finance(cands, groups, policy), groups,
                   policy.max_per_section)
    picked.sort(key=pool.index)
    return Choice([c.id for c in picked], [(c.id, c.story.sekilas) for c in picked[:policy.fallback_sixty]],
                  list(groups))


def _ids(value, known: set, what: str) -> List[int]:
    if not isinstance(value, list) or any(not isinstance(i, int) or isinstance(i, bool) for i in value):
        raise Rejected("json", f'"{what}" harus daftar id')
    unknown = [i for i in value if i not in known]
    if unknown:
        raise Rejected("json", f'"{what}" memuat id yang tidak ada di daftar kandidat: {unknown[:3]}')
    return value


def parse_editor(answer: Optional[str], cands: Sequence[Candidate], policy: EditorPolicy = POLICY_TODAY,
                 fmt: str = "v1", digest_date: Optional[date] = None) -> Choice:
    """The editor's answer as a Choice, or Rejected (reason json, rules, length, number, date or entity)."""
    data = json_object(answer)
    by_id: Dict[int, Candidate] = {c.id: c for c in cands if c.summarized}
    known = set(by_id)

    raw_groups = data.get("duplikat") or []
    if not isinstance(raw_groups, list):
        raise Rejected("json", '"duplikat" harus daftar kelompok id')
    groups = _merge([_ids(g, known, "duplikat") for g in raw_groups])
    utama = _ids(data.get("utama"), known, "utama")
    sixty_raw = data.get("ringkas_60_detik")
    if not isinstance(sixty_raw, list) or any(
            not isinstance(s, dict) or not isinstance(s.get("kalimat"), str) or not s["kalimat"].strip()
            for s in sixty_raw):
        raise Rejected("json", '"ringkas_60_detik" harus daftar {"id": ..., "kalimat": "..."}')
    sixty = [(s.get("id"), " ".join(s["kalimat"].split())) for s in sixty_raw]
    _ids([i for i, _ in sixty], known, "ringkas_60_detik")
    # The replays (2026-10-05) answered one sentence per top story, 8 of them, in 6 of 6 first answers,
    # even with the prompt saying "3-5 kalimat SAJA". The first sixty_max are kept whole (the model
    # orders them like `utama`, most important first); nothing is cut, and the count is reported.
    trimmed = max(0, len(sixty) - policy.sixty_max)
    if trimmed:
        logger.info(f"Editor wrote {len(sixty)} 60-second sentences; keeping the first {policy.sixty_max}.")
        sixty = sixty[:policy.sixty_max]

    if len(set(utama)) != len(utama):
        raise Rejected("rules", "utama memuat id yang sama dua kali")
    capacity = len(_pick(_by_portals(cands), policy.utama_max, 0, groups, policy.max_per_section))
    low = min(policy.utama_min, capacity)
    if not low <= len(utama) <= policy.utama_max:
        raise Rejected("rules", f"utama berisi {len(utama)} id, harus {low}-{policy.utama_max}")
    for topic in {by_id[i].topic for i in utama}:
        if sum(by_id[i].topic == topic for i in utama) > policy.max_per_section:
            raise Rejected("rules", f"lebih dari {policy.max_per_section} berita utama dari rubrik "
                                    f"{copy.SECTION_NAMES.get(topic, topic)}")
    if len({_group_of(i, groups) for i in utama}) != len(utama):
        raise Rejected("rules", "dua berita utama membahas peristiwa yang sama (lihat duplikat)")
    needed = required_non_finance(cands, groups, policy)
    if sum(not by_id[i].finance for i in utama) < needed:
        raise Rejected("rules", f"berita utama harus memuat paling sedikit {needed} berita non-ekonomi")

    sixty_low = min(policy.sixty_min, len(utama))
    if not sixty_low <= len(sixty) <= policy.sixty_max:
        raise Rejected("rules", f"ringkas_60_detik berisi {len(sixty)} kalimat, harus {sixty_low}-{policy.sixty_max}")
    ids = [i for i, _ in sixty]
    if len(set(ids)) != len(ids) or not set(ids) <= set(utama):
        raise Rejected("rules", "setiap kalimat 60 detik harus tentang berita utama yang berbeda")
    for cid, sentence in sixty:
        if words(sentence) > policy.sixty_words:
            raise Rejected("length", f"kalimat untuk id {cid} {words(sentence)} kata, maks {policy.sixty_words}")
        bad = unsupported_number(sentence, by_id[cid].cluster.source_text)
        if bad:
            raise Rejected("number", f'angka "{bad}" di kalimat untuk id {cid} tidak ada di artikelnya')
        if fmt == "v2":
            if digest_date is not None:
                unhedged = unhedged_future_dates(sentence, digest_date)
                if unhedged:
                    raise Rejected("date", f'tanggal "{unhedged[0]}" di ringkas_60_detik untuk id {cid} tanpa kata rencana/jadwal')
            related_texts = [
                f"{a.get('headline', '')}\n{a.get('l1_text', '')}"
                for a in (by_id[cid].cluster.related or by_id[cid].cluster.articles)
            ] or [by_id[cid].cluster.source_text]
            slashes = suspicious_entity_slashes(sentence, related_texts)
            if slashes:
                raise Rejected("entity", f'entitas "{slashes[0]}" di ringkas_60_detik untuk id {cid} tidak didukung mayoritas artikel')

    hook = ""
    stat_of_day = ""
    if fmt == "v2":
        raw_hook = data.get("hook", "")
        raw_stat = data.get("stat_of_day", "")
        if not isinstance(raw_hook, str):
            raise Rejected("json", '"hook" harus teks')
        if not isinstance(raw_stat, str):
            raise Rejected("json", '"stat_of_day" harus teks')
        hook = " ".join(raw_hook.split())
        stat_of_day = " ".join(raw_stat.split())
        if words(hook) > HOOK_MAX_WORDS:
            raise Rejected("length", f"hook {words(hook)} kata, maks {HOOK_MAX_WORDS}")
        if words(stat_of_day) > STAT_OF_DAY_MAX_WORDS:
            raise Rejected("length", f"stat_of_day {words(stat_of_day)} kata, maks {STAT_OF_DAY_MAX_WORDS}")
        utama_source = "\n\n".join(by_id[i].cluster.source_text for i in utama)
        utama_texts = [
            f"{a.get('headline', '')}\n{a.get('l1_text', '')}"
            for i in utama
            for a in (by_id[i].cluster.related or by_id[i].cluster.articles)
        ] or [utama_source]
        for key, text in (("hook", hook), ("stat_of_day", stat_of_day)):
            if not text:
                continue
            bad = unsupported_number(text, utama_source)
            if bad:
                raise Rejected("number", f'angka "{bad}" di {key} tidak ada di berita utama')
            if digest_date is not None:
                unhedged = unhedged_future_dates(text, digest_date)
                if unhedged:
                    raise Rejected("date", f'tanggal "{unhedged[0]}" di {key} tanpa kata rencana/jadwal')
            slashes = suspicious_entity_slashes(text, utama_texts)
            if slashes:
                raise Rejected("entity", f'entitas "{slashes[0]}" di {key} tidak didukung mayoritas artikel')

    return Choice(utama, sixty, groups, trimmed, hook=hook, stat_of_day=stat_of_day)


def choose(summarizer, cands: Sequence[Candidate], digest_date: date,
           no_call_reason: str = "no_provider", policy: EditorPolicy = POLICY_TODAY,
           market_strip: Sequence[MarketTicker] = (), fmt: str = "v1") -> Tuple[Choice, bool, List[str]]:
    """(choice, fallback used, reasons). One editor call, one retry with the
    reason (a failed call is retried without one); a daily quota stops at once
    (`llm_json.ask_json`, on_error="retry"). No summarizer: the fallback, no
    call, and `no_call_reason` says why (no provider, or the summaries' calls stopped)."""
    if market_strip:
        cands = market_strip_mod.filter_berita_utama_candidates(cands, market_strip)
    if summarizer is None:
        return deterministic(cands, policy=policy), True, [no_call_reason]
    outcome = ask_json(summarizer, build_prompt(cands, digest_date, policy, fmt=fmt),
                       lambda answer, attempt: parse_editor(answer, cands, policy, fmt=fmt, digest_date=digest_date),
                       on_error="retry", label="Editor answer")
    reasons = outcome.reasons
    if outcome.value is not None:
        return outcome.value, False, reasons
    logger.warning(f"Editor fell back to the portal-count ranking ({', '.join(reasons)}).")
    return deterministic(cands, policy=policy), True, reasons


# ── The edition ─────────────────────────────────────────────────────────────

def reader_words(markdown: str) -> int:
    """Words a reader reads: link targets, markup and separators are not words."""
    text = re.sub(r"\]\([^)]*\)", "]", markdown)
    return sum(1 for token in text.split() if re.search(r"\w", token))


def _story(cand: Candidate, news: Optional[GroupNews] = None) -> List[str]:
    story, links = cand.story, cand.cluster.links
    lead = links[0] if links else None
    lines = [f"### [{_md(story.judul)}]({lead['link']})" if lead else f"### {story.judul}", "", story.inti, ""]
    lines += [f"- {p}" for p in story.poin]
    if story.poin:
        lines.append("")
    if story.mengapa_penting:
        lines.append(f"**{copy.WHY_IT_MATTERS}** {story.mengapa_penting}")
    lines += _terkait(cand, news)
    reported = f"**{copy.REPORTED_BY.format(n=copy.angka(cand.portals))}**"
    if lead:
        reported += f" · [{copy.READ_AT.format(outlet=copy.outlet(lead['source']))}]({lead['link']})"
    return lines + [reported, ""]


def _prose_story(cand: Candidate, arc: Optional[StoryArc], news: Optional[GroupNews] = None) -> List[str]:
    """SYS-149 (owner 2026-10-13: pure prose, no labels): the arc's judul and
    its paragraphs (today, then the back-story closed by the agenda); a story
    whose arc failed is its summary as prose (inti and poin, then why it matters)."""
    story, links = cand.story, cand.cluster.links
    lead = links[0] if links else None
    judul = arc.judul if arc else story.judul
    if arc:
        paragraphs = arc.prose.split("\n\n")
    else:
        paragraphs = [p for p in (" ".join([story.inti] + list(story.poin)), story.mengapa_penting) if p]
    lines = [f"### [{_md(judul)}]({lead['link']})" if lead else f"### {judul}", ""]
    for paragraph in paragraphs:
        lines += [paragraph, ""]
    lines += _terkait(cand, news)
    reported = f"**{copy.REPORTED_BY.format(n=copy.angka(cand.portals))}**"
    if lead:
        reported += f" · [{copy.READ_AT.format(outlet=copy.outlet(lead['source']))}]({lead['link']})"
    return lines + [reported, ""]


def match_previous(timeline: Sequence, past: Sequence[dict]) -> Optional[tuple]:
    """SYS-151: (day, latar) of the newest past edition with a story whose cluster has an article in today's
    timeline, i.e. the edition that told this story before; None when none does or it wrote no latar.
    `cluster_ids`, not only `terkait_ids`: the timeline keeps one article per past day, and the at most six
    shown ones are rarely it. A row stored before `cluster_ids` matches on its `terkait_ids`."""
    ids = {t.sitemap_id for t in timeline}
    for edition in sorted(past, key=lambda e: e["day"], reverse=True):
        for story in edition["stories"]:
            if story.get("latar") and _overlaps(story, ids):
                return edition["day"], story["latar"]
    return None


def _overlaps(story: dict, ids: set) -> bool:
    return bool(ids & set((story.get("cluster_ids") or []) + (story.get("terkait_ids") or [])))


def fell_back_match(timeline: Sequence, past: Sequence[dict]) -> Optional[date]:
    """SYS-210: the newest past edition whose story overlaps today's timeline but fell back (no latar), the
    story `match_previous` skips; None when none does. Only for the log line."""
    ids = {t.sitemap_id for t in timeline}
    days = [e["day"] for e in past if any(not s.get("latar") and _overlaps(s, ids) for s in e["stories"])]
    return max(days) if days else None


def write_arcs(summarizer, cands: Sequence[Candidate], choice: "Choice", digest_date: date,
               inputs: ArcInputs, fmt: str = "v1") -> Tuple[Dict[int, StoryArc], dict, list]:
    """(arcs by candidate id, the arcs' stats, the trace) for the top stories.
    Each: thread_finder over NEWS_L1 from the centroid of the story's related
    articles (excluding today's own), then one arc call and one retry
    (story_arc). A refused arc, or a failed call, leaves that story to its
    summary as prose; a quota stops the arcs."""
    stats = {"built": 0, "fallback": 0, "refusals": {r: 0 for r in ARC_REASONS}, "alur_items": 0,
             "no_history": 0, "agenda": 0, "demoted": 0, "repaired": 0, "errors": 0, "stopped": None}
    by_id = {c.id: c for c in cands}
    arcs: Dict[int, StoryArc] = {}
    trace = []
    for cid in choice.utama:
        cand = by_id[cid]
        cluster = cand.cluster
        related = cluster.related or cluster.articles
        shown = pick_articles(cluster.articles)
        timeline = find_thread(inputs.centroid(related), digest_date, [a["sitemap_id"] for a in cluster.articles],
                               inputs.search, inputs.lookup)
        rejections: list = []
        arc = None
        if stats["stopped"] is None:
            try:
                previous = match_previous(timeline, inputs.past)
                if inputs.past:
                    skipped = None if previous else fell_back_match(timeline, inputs.past)
                    if previous:
                        found = f"edition of {previous[0]}"
                    elif skipped:
                        found = f"edition of {skipped} fell back (no latar), skipped"
                    else:
                        found = "no match"
                    logger.info(f"Story memory for {cand.story.judul!r}: {found}")
                arc = write_arc(summarizer, shown, timeline, digest_date, rejections, previous, fmt=fmt)
            except QuotaExhausted:
                stats["stopped"] = "quota"
                logger.warning("Arc calls stopped: the daily quota is spent; the rest are summaries as prose.")
            except SummarizerError as e:
                stats["errors"] += 1
                logger.warning(f"Arc call failed for {cand.story.judul!r}: {e}")
        for reason in rejections:
            stats["refusals"][reason] += 1
        if arc is None:
            stats["fallback"] += 1
        else:
            arcs[cid] = arc
            stats["built"] += 1
            stats["alur_items"] += len(arc.alur_items)
            stats["no_history"] += not arc.alur_items
            stats["agenda"] += bool(arc.agenda)
            stats["demoted"] += arc.demoted_alur
            stats["repaired"] += bool(arc.repaired)     # SYS-203: built by `story_arc.repair`, no model call
        trace.append({"id": cid, "timeline": timeline, "reasons": rejections, "arc": arc})
    return arcs, stats, trace


def _stories(cands: Sequence[Candidate], choice: "Choice", arcs: Dict[int, StoryArc],
             group_news: Optional[GroupNews] = None) -> list:
    """The edition's top stories as SYS-151's story memory and SYS-231's Terkait memory read them."""
    by_id = {c.id: c for c in cands}
    out = []
    for cid in choice.utama:
        cand, arc = by_id[cid], arcs.get(cid)
        related = cand.cluster.related or cand.cluster.articles
        out.append({"judul": arc.judul if arc else cand.story.judul,
                    "terkait_ids": [a["sitemap_id"] for a in related],
                    "cluster_ids": [a["sitemap_id"] for a in cand.cluster.articles],
                    "alur_ids": [t.sitemap_id for t in arc.alur_items] if arc else [],
                    "latar": arc.latar if arc else "",
                    "arc": arc is not None,
                    "terkait_tickers": group_members(cand, group_news) if group_news else []})
    return out


def _md(text: str) -> str:
    """Square brackets would end a markdown link label early."""
    return text.replace("[", "(").replace("]", ")")


class SekilasLine(NamedTuple):
    line: str
    id: int                     # the candidate's id
    guaranteed: bool = False    # one of the day's largest stories: never trimmed by the word budget


content_words = story_words.content_words    # QA's echo probes (scripts/experiments/qa_newsletter_244) read it here


def echoes(candidate: Candidate, top: Candidate) -> bool:
    """True when `candidate` repeats the top story `top`. Their texts share
    content words (`story_words`) of two kinds: names -- a name in both texts --
    and event words, which say what happened -- a name in neither. A repeat
    shares at least ECHO_MIN_EVENT_WORDS event words and a name ("Trump tolak
    proposal damai Iran" / "Iran tegaskan diplomasi, Trump tolak proposal
    damai": Trump and Iran, and tolak/proposal/damai), or
    ECHO_MIN_EVENT_WORDS_UNNAMED event words without one.

    A shared name alone is never enough: two stories about one person or
    place ("Presiden Prabowo Subianto ...", "Gubernur Jawa Barat ...") are
    different events unless they also share what happened (SYS-86: the first
    rule counted any capitalised word, so one shared title and name hid a
    distinct story). And a word that is a name in one text says who, not what,
    in the other too: "Prabowo" opening "Prabowo melantik dua Wamenkeu ..." is
    not an event word shared with "Presiden Prabowo melantik Suyudi ..."
    (replay 2026-10-05, 10-01: that pair was hidden). Pairwise only: it hides
    one Sekilas line and never merges stories, so SYS-67's finding (shared
    words cannot group a section's clusters) does not apply."""
    mine = story_words.story_content_words(candidate.story.judul, candidate.story.sekilas)
    theirs = story_words.story_content_words(top.story.judul, top.story.inti)
    return _same_event(mine, theirs)


def _same_event(mine: Dict[str, bool], theirs: Dict[str, bool]) -> bool:
    """`echoes`' rule on two texts' content words (word -> is a name there)."""
    shared = set(mine) & set(theirs)
    named = {w for w in shared if mine[w] and theirs[w]}
    events = len({w for w in shared if not mine[w] and not theirs[w]})
    return events >= ECHO_MIN_EVENT_WORDS_UNNAMED or (events >= ECHO_MIN_EVENT_WORDS and bool(named))


class Shown(NamedTuple):
    """One item of the previous edition: its content words and its text."""
    words: Dict[str, bool]
    text: str


def shown_before(markdown: Optional[str]) -> List[Shown]:
    """The previous edition's top stories (judul + body) and Sekilas lines, read back from its file
    (SYS-89: no schema change). The 60-second block repeats the top stories, so it is not read."""
    items, block, section = [], None, None

    def close():
        if block:
            items.append(Shown(story_words.story_content_words(block[0], " ".join(block[1:])), " ".join(block)))
    for line in (markdown or "").replace("\r\n", "\n").split("\n"):
        if line.startswith("## "):
            close()
            block, section = None, line[3:].strip()
        elif section == copy.TOP_STORIES and line.startswith("### "):
            close()
            block = [re.sub(r"^### \[?([^\]]*)\]?(\(.*)?$", r"\1", line)]
        elif section == copy.TOP_STORIES and block is not None and line.strip() and not line.startswith("**"):
            block.append(re.sub(r"^- ", "", line.strip()))
        elif section == copy.AT_A_GLANCE and line.startswith("- "):
            text = line[2:].split("·**", 1)[-1].strip()
            items.append(Shown(story_words.content_words(text), text))
    close()
    return items


# Event predicates: a story that writes one the earlier item lacks reports a new event, not a repeat (SYS-209).
EVENT_PREDICATES = frozenset("tersangka tetapkan vonis tuntut dakwa tahan sahkan lantik copot cabut".split())


def _event_predicates(words) -> set:
    return {p for p in EVENT_PREDICATES if story_words.meets(p, {story_words.root(w) for w in words})}


def repeats_previous(judul: str, body: str, previous: Sequence[Shown]) -> bool:
    """True when the story is one of the previous edition's and says nothing new: it shares its event
    (`_same_event`), every number it writes is in that earlier item (`unsupported_number`, by value: a
    number that moved, 3 -> 11 suspects, is a new fact and the story is shown, SYS-86's false hide) and it
    names no event predicate (arrest -> named suspect, bill -> passed) that item lacks (SYS-209)."""
    mine = story_words.story_content_words(judul, body)
    new_events = _event_predicates(mine)
    return any(_same_event(mine, item.words) and unsupported_number(f"{judul} {body}", item.text) is None
               and not (new_events - _event_predicates(item.words))
               for item in previous)


def _sekilas(cands: Sequence[Candidate], choice: Choice, previous: Sequence[Shown] = ()
             ) -> Tuple[List[SekilasLine], List[int]]:
    """(lines, ids hidden as echoes of a top story). A line for every summarized
    candidate that is neither a top story nor the same event as one -- by the
    editor's `duplikat` or by `echoes` -- one per duplicate group, at most
    SEKILAS_PER_SECTION per section unless it is one of the day's largest
    stories, in section order. A story without a summary is left to the full
    digest: its headline is a portal's, unchecked, and the editor never saw it,
    so it could repeat a top story (the 2026-10-04 replay showed "Kapolri
    Mutasi Sejumlah Perwira" under the Kapolri top story)."""
    by_id = {c.id: c for c in cands}
    tops = [by_id[i] for i in choice.utama]
    utama_groups = {_group_of(i, choice.groups) for i in choice.utama}
    seen_groups, per_section, lines, echoed = set(), {}, [], []
    for c in cands:
        group = _group_of(c.id, choice.groups)
        if not c.summarized or not relevance.edition_eligible(c, for_sekilas=True):
            continue
        if c.id in choice.utama or group in utama_groups or group in seen_groups:
            continue
        if not c.guaranteed and per_section.get(c.topic, 0) >= SEKILAS_PER_SECTION:
            continue
        if any(echoes(c, top) for top in tops):
            echoed.append(c.id)
            continue
        if repeats_previous(c.story.judul, c.story.sekilas, previous):    # SYS-89: the same story as yesterday's
            echoed.append(c.id)
            continue
        seen_groups.add(group)
        per_section[c.topic] = per_section.get(c.topic, 0) + 1
        lines.append(SekilasLine(f"- **{copy.SECTION_SHORT.get(c.topic, c.topic)} ·** {c.story.sekilas}", c.id,
                                 c.guaranteed))
    return lines, echoed


def _select_v2_sources(cand: Candidate, arc: Optional[StoryArc], limit: int = 3) -> List[SourceRef]:
    """SYS-311 (#666): 2-3 multi-outlet sources drawn strictly from `terkait` articles,
    ordered by `SOURCE_AUTHORITY` descending."""
    if arc is not None and arc.terkait and cand.cluster.articles:
        shown = pick_articles(cand.cluster.articles)
        pool = [shown[i] for i in arc.terkait if 0 <= i < len(shown)]
    elif cand.cluster.related:
        pool = list(cand.cluster.related)
    elif cand.cluster.articles:
        pool = list(cand.cluster.articles)
    else:
        pool = list(cand.cluster.links or [])

    with_links = [a for a in pool if a.get("link")]
    ranked = sorted(
        enumerate(with_links),
        key=lambda item: (-SOURCE_AUTHORITY.get((item[1].get("source") or "").upper(), 0.5), item[0]),
    )
    seen_outlets: Set[str] = set()
    sources: List[SourceRef] = []
    for _, art in ranked:
        src_key = (art.get("source") or "").upper()
        if src_key in seen_outlets:
            continue
        seen_outlets.add(src_key)
        sources.append(
            SourceRef(
                outlet=copy.outlet(art.get("source", "")),
                url=art["link"],
                headline=art.get("headline", ""),
                sitemap_id=art.get("sitemap_id"),
            )
        )
        if len(sources) >= limit:
            break
    return sources


def _build_doc(by_id: Dict[int, Candidate], choice: Choice, sekilas: Sequence[SekilasLine],
               unsummarized: int, digest_date: date, article_count: int, outlet_count: int,
               digest_stories: int, arcs: Optional[Dict[int, StoryArc]] = None,
               group_news: Optional[GroupNews] = None,
               market_strip: Sequence[MarketTicker] = (),
               editor_fallback: bool = False, fmt: str = "v1") -> EditionDoc:
    lead_stories: List[LeadStory] = []
    for cid in choice.utama:
        cand = by_id[cid]
        arc = arcs.get(cid) if arcs is not None else None
        story = cand.story
        if fmt == "v2":
            sources = _select_v2_sources(cand, arc, limit=3)
            what = (arc.what or arc.hari_ini) if arc is not None else story.inti
            why_it_matters = (
                (arc.why_it_matters or arc.latar)
                if arc is not None
                else (story.mengapa_penting or (story.poin[0] if story.poin else story.sekilas))
            )
            watch_next = (arc.watch_next or arc.agenda) if arc is not None else ""
        else:
            sources = [
                SourceRef(
                    outlet=copy.outlet(link["source"]),
                    url=link["link"],
                    headline=link.get("headline", ""),
                )
                for link in (cand.cluster.links or [])
            ]
            what = ""
            why_it_matters = ""
            watch_next = ""
        timeline = [
            TimelinePoint(
                date=t.day.isoformat(),
                label=t.headline,
                sitemap_id=t.sitemap_id,
                source=copy.outlet(t.source),
            )
            for t in (arc.alur_items if arc is not None else ())
        ]
        lead_stories.append(
            LeadStory(
                id=cid,
                topic=cand.topic,
                section_name=copy.SECTION_NAMES.get(cand.topic, cand.topic),
                judul=arc.judul if arc is not None else story.judul,
                inti=story.inti,
                poin=list(story.poin),
                mengapa_penting=story.mengapa_penting,
                prose=arc.prose if arc is not None else "",
                portals=cand.portals,
                sources=sources,
                timeline=timeline,
                terkait_tickers=group_members(cand, group_news) if group_news else [],
                is_arc=arc is not None,
                what=what,
                why_it_matters=why_it_matters,
                watch_next=watch_next,
            )
        )

    quick_hits: List[QuickHit] = []
    for item in sekilas:
        cand = by_id[item.id]
        lead = cand.cluster.links[0] if cand.cluster.links else None
        quick_hits.append(
            QuickHit(
                id=item.id,
                topic=cand.topic,
                section_short=copy.SECTION_SHORT.get(cand.topic, cand.topic),
                text=cand.story.sekilas,
                guaranteed=item.guaranteed,
                source_url=lead["link"] if lead else "",
                source_name=copy.outlet(lead["source"]) if lead else "",
            )
        )

    archive = copy.FOOTER_FULL_EDITION.format(n=copy.angka(digest_stories))
    if fmt == "v2":
        footer_text = f"{copy.footer_v2(article_count, outlet_count, arcs=arcs is not None)} {archive}"
    else:
        footer_text = f"{copy.footer(article_count, outlet_count, arcs=arcs is not None)} {archive}"
    return EditionDoc(
        date=digest_date.isoformat(),
        title=copy.TITLE,
        dateline=copy.DATELINE_EDITION.format(tanggal=copy.tanggal(digest_date)),
        sixty_seconds=[sentence for _, sentence in choice.sixty],
        market_strip=list(market_strip),
        lead_stories=lead_stories,
        quick_hits=quick_hits,
        article_count=article_count,
        outlet_count=outlet_count,
        digest_stories=digest_stories,
        unsummarized=unsummarized,
        editor_fallback=editor_fallback,
        arcs_enabled=arcs is not None,
        degraded_notice=copy.degraded_edition(unsummarized) if unsummarized else "",
        footer=footer_text,
        format=fmt,
        hook=choice.hook if fmt == "v2" else "",
        stat_of_day=choice.stat_of_day if fmt == "v2" else "",
    )


_DIRECTION_ARROW = {"up": "▲", "down": "▼", "flat": "•"}


def _render_v2_markdown(doc: EditionDoc) -> str:
    """SYS-310 (#665) / SYS-311 (#666): Smart-Brevity v2 markdown rendered directly from `EditionDoc`."""
    lines = [f"# {doc.title}", "", f"> {doc.dateline}", ""]
    if doc.degraded_notice:
        lines += [f"> {doc.degraded_notice}", ""]
    if doc.hook:
        lines += [doc.hook, ""]
    if doc.market_strip:
        lines += [f"## {copy.MARKET_STRIP}", ""]
        for ticker in doc.market_strip:
            arrow = _DIRECTION_ARROW.get(ticker.direction, "•")
            delta = f" ({ticker.change})" if ticker.change else ""
            label = f"[{_md(ticker.label)}]({ticker.source_url})" if ticker.source_url else ticker.label
            lines.append(f"- **{label}:** {ticker.value} {arrow}{delta}")
        lines.append("")
    if doc.stat_of_day:
        lines += [f"**{copy.STAT_OF_DAY}:** {doc.stat_of_day}", ""]
    lines += [f"## {copy.SIXTY_SECONDS}", ""] + [f"- {sentence}" for sentence in doc.sixty_seconds] + [""]
    lines += [f"## {copy.TOP_STORIES}", ""]
    for story in doc.lead_stories:
        lead = story.sources[0] if story.sources else None
        lines += [f"### [{_md(story.judul)}]({lead.url})" if lead else f"### {story.judul}", ""]
        if story.what:
            lines += [story.what, ""]
            if story.why_it_matters:
                lines += [f"**{copy.WHY_IT_MATTERS}** {story.why_it_matters}", ""]
            if story.watch_next:
                lines += [f"**{copy.WATCH_NEXT}** {story.watch_next}", ""]
        elif story.is_arc and story.prose:
            for paragraph in story.prose.split("\n\n"):
                lines += [paragraph, ""]
        else:
            lines += [story.inti, ""]
            lines += [f"- {p}" for p in story.poin]
            if story.poin:
                lines.append("")
            if story.mengapa_penting:
                lines.append(f"**{copy.WHY_IT_MATTERS}** {story.mengapa_penting}")
        if story.terkait_tickers:
            lines += [f"**{copy.GROUP_TERKAIT}** {', '.join(story.terkait_tickers)}", ""]
        reported = f"**{copy.REPORTED_BY.format(n=copy.angka(story.portals))}**"
        if len(story.sources) > 1:
            source_links = " · ".join(f"[{_md(src.outlet)}]({src.url})" for src in story.sources[:3])
            reported += f" · **{copy.SOURCES_LABEL}** {source_links}"
        elif lead:
            reported += f" · [{copy.READ_AT.format(outlet=lead.outlet)}]({lead.url})"
        lines += [reported, ""]
    if doc.quick_hits:
        lines += [f"## {copy.AT_A_GLANCE}", ""]
        for hit in doc.quick_hits:
            lines.append(f"- **{hit.section_short} ·** {hit.text}")
        lines.append("")
    lines += ["---", "", f"*{doc.footer}*"]
    return "\n".join(lines) + "\n"


def render(cands: Sequence[Candidate], choice: Choice, digest_date: date, article_count: int, outlet_count: int,
           digest_stories: int, arcs: Optional[Dict[int, StoryArc]] = None, previous: Sequence[Shown] = (),
           group_news: Optional[GroupNews] = None, market_strip: Sequence[MarketTicker] = (),
           fmt: Optional[str] = None) -> Tuple[str, int, List[SekilasLine]]:
    """(markdown, words, sekilas lines kept). While the edition is over
    WORD_BUDGET the lowest Sekilas line that is not one of the day's largest
    stories is dropped; top stories and guaranteed lines never are. With the
    story arcs (`arcs` given, SYS-149) the stories are prose, and once no Sekilas
    line is left to drop the last top story beyond POLICY_ARCS.utama_min becomes
    a Sekilas line (`choice` is then changed in place: the caller reports it)."""
    by_id = {c.id: c for c in cands}
    sekilas = _sekilas(cands, choice, previous)[0]
    unsummarized = sum(1 for c in cands if not c.summarized)
    mode = _edition_format(fmt)
    while True:
        if mode == "v2":
            doc = _build_doc(by_id, choice, sekilas, unsummarized, digest_date, article_count, outlet_count,
                             digest_stories, arcs, group_news, market_strip, fmt="v2")
            markdown = _render_v2_markdown(doc)
        else:
            markdown = _markdown(by_id, choice, sekilas, unsummarized, digest_date, article_count, outlet_count,
                                 digest_stories, arcs, group_news)
        count = reader_words(markdown)
        droppable = [k for k, s in enumerate(sekilas) if not s.guaranteed]
        if count <= WORD_BUDGET:
            return markdown, count, sekilas
        if droppable:
            sekilas = sekilas[:droppable[-1]] + sekilas[droppable[-1] + 1:]
            continue
        if arcs is not None and len(choice.utama) > POLICY_ARCS.utama_min:
            last = choice.utama.pop()
            choice.sixty[:] = [(i, sentence) for i, sentence in choice.sixty if i != last]
            logger.info(f"Edition over budget: top story {by_id[last].story.judul!r} moved to Sekilas.")
            sekilas = [s._replace(guaranteed=True) if s.id == last else s for s in _sekilas(cands, choice, previous)[0]]
            continue
        if mode == "v2" and sekilas:
            sekilas = sekilas[:-1]
            continue
        logger.warning(f"Edition is {count} words with nothing left to trim (budget {WORD_BUDGET}).")
        return markdown, count, sekilas


def _markdown(by_id, choice: Choice, sekilas, unsummarized: int, digest_date: date, article_count: int,
              outlet_count: int, digest_stories: int, arcs: Optional[Dict[int, StoryArc]] = None,
              group_news: Optional[GroupNews] = None) -> str:
    lines = [f"# {copy.TITLE}", "", f"> {copy.DATELINE_EDITION.format(tanggal=copy.tanggal(digest_date))}", ""]
    if unsummarized:      # candidates left out for want of a summary (SYS-84's notice, worded for the edition)
        lines += [f"> {copy.degraded_edition(unsummarized)}", ""]
    lines += [f"## {copy.SIXTY_SECONDS}", ""] + [f"- {sentence}" for _, sentence in choice.sixty] + [""]
    lines += [f"## {copy.TOP_STORIES}", ""]
    for cid in choice.utama:
        lines += (_story(by_id[cid], group_news) if arcs is None
                  else _prose_story(by_id[cid], arcs.get(cid), group_news))
    if sekilas:
        lines += [f"## {copy.AT_A_GLANCE}", ""] + [s.line for s in sekilas] + [""]
    archive = copy.FOOTER_FULL_EDITION.format(n=copy.angka(digest_stories))
    lines += ["---", "", f"*{copy.footer(article_count, outlet_count, arcs=arcs is not None)} {archive}*"]
    return "\n".join(lines) + "\n"


def _fill_utama(pool: Sequence[Candidate], choice: Choice, previous: Sequence[Shown], policy: EditorPolicy,
                target: int, excluded: Set[int]) -> None:
    """Appends the next stories by portal count until `choice.utama` holds `target`: one per duplicate group,
    the section quota, none of `excluded` and none that repeats the previous edition."""
    by_id = {c.id: c for c in pool}
    taken = {_group_of(i, choice.groups) for i in choice.utama}
    for c in _by_portals(pool):
        if len(choice.utama) >= target:
            break
        if (c.id in choice.utama or c.id in excluded or _group_of(c.id, choice.groups) in taken
                or sum(by_id[i].topic == c.topic for i in choice.utama) >= policy.max_per_section
                or repeats_previous(c.story.judul, c.story.inti, previous)):
            continue
        choice.utama.append(c.id)
        taken.add(_group_of(c.id, choice.groups))


def _fill_sixty(by_id: Dict[int, Candidate], choice: Choice, policy: EditorPolicy,
                usable: Callable[[str], bool] = lambda sentence: True) -> None:
    """Refills the 60-second block up to the policy minimum from the top stories that have no sentence."""
    for cid in choice.utama:
        if len(choice.sixty) >= min(policy.sixty_min, len(choice.utama)):
            break
        if cid not in {i for i, _ in choice.sixty} and usable(by_id[cid].story.sekilas):
            choice.sixty.append((cid, by_id[cid].story.sekilas))


def drop_repeated_tops(cands: Sequence[Candidate], choice: Choice, previous: Sequence[Shown],
                       policy: EditorPolicy = POLICY_TODAY) -> None:
    """SYS-89: a top story that repeats the previous edition without a new fact leaves `choice` (in place);
    the next stories by portal count under the section quota fill its place, and a 60-second sentence
    lost with it is refilled from a top story that has none. Without a previous edition: no change."""
    if not previous:
        return
    by_id = {c.id: c for c in cands}
    repeated = {i for i in choice.utama if repeats_previous(by_id[i].story.judul, by_id[i].story.inti, previous)}
    if not repeated:
        return
    logger.info(f"Top stories dropped as repeats of the previous edition: {[by_id[i].story.judul for i in repeated]}")
    choice.utama[:] = [i for i in choice.utama if i not in repeated]
    choice.sixty[:] = [(i, sentence) for i, sentence in choice.sixty if i not in repeated]
    _fill_utama(cands, choice, previous, policy, policy.utama_min, repeated)
    _fill_sixty(by_id, choice, policy)


def _has_public_body(cand: Candidate, arc: Optional[StoryArc], digest_date: date) -> bool:
    """SYS-406: whether the story, told by `arc` (None: its plain summary), still has a body after the
    public-safe scrub."""
    doc = _build_doc({cand.id: cand}, Choice([cand.id], []), [], 0, digest_date, 0, 0, 0,
                     {cand.id: arc} if arc is not None else None, fmt="v2")
    return public_safe._has_body(public_safe.scrub_edition_doc(doc).lead_stories[0])


def _replace_emptied_arcs(pool: Sequence[Candidate], choice: Choice, arcs: Dict[int, StoryArc],
                          previous: Sequence[Shown], policy: EditorPolicy, digest_date: date) -> None:
    """SYS-406: a top story whose arc the public-safe scrub would empty leaves `choice` and `arcs` (in
    place) for the next eligible story, appended last and told by its plain summary. With no other
    eligible story it keeps a place, by its own plain summary."""
    by_id = {c.id: c for c in pool}
    emptied = [i for i in choice.utama if i in arcs and not _has_public_body(by_id[i], arcs[i], digest_date)]
    if not emptied:
        return
    logger.info(f"Arc leads replaced, emptied by the public-safe scrub: {[by_id[i].story.judul for i in emptied]}")
    target = len(choice.utama)
    for cid in emptied:
        del arcs[cid]
    choice.utama[:] = [i for i in choice.utama if i not in emptied]
    _fill_utama(pool, choice, previous, policy, target, set(emptied))
    _fill_utama([by_id[i] for i in choice.utama + emptied], choice, previous, policy, target, set())
    choice.sixty[:] = [(i, sentence) for i, sentence in choice.sixty if i in choice.utama]
    _fill_sixty(by_id, choice, policy, usable=lambda sentence: not public_safe.is_benchmark_wrap(sentence))


def build(summarizer, sections: Sequence[dict], digest_date: date, article_count: int,
          outlet_count: int, no_call_reason: str = "no_provider",
          arcs: Optional[ArcInputs] = None, previous: Optional[str] = None,
          group_news: Optional[GroupNews] = None,
          price_source: Optional[PriceSource] = None,
          fmt: Optional[str] = None) -> Optional[Edition]:
    """The edition, or None when no shown story has a summary (nothing to edit).
    `arcs` (SYS-149, NEWSLETTER_ARCS): the 3-4 top stories told as arcs, in
    prose; None is today's edition, byte for byte. `previous` (SYS-89): the previous edition's
    markdown; its stories are not shown again without a new fact. `group_news` (SYS-135): a top story
    naming a grouped listed company gets a Terkait line; None, no line."""
    cands = candidates(sections)
    if not any(c.summarized for c in cands):
        return None          # the caller reports it (the operator's note, at ERROR)
    cands = market_strip_mod.drop_superseded_stale_benchmarks(cands, digest_date)
    mode = _edition_format(fmt)
    # SYS-348: no strip in public-safe mode (the lake is not read); the final scrub below also keeps
    # filter_berita_utama_candidates from letting a benchmark wrap bounce back into a lead or quick hit
    strip = [] if public_safe.is_public_safe() else \
        market_strip_mod.build_market_strip(sections, digest_date, price_source=price_source)
    policy = POLICY_TODAY if arcs is None else POLICY_ARCS
    # SYS-406: in a public-safe build only a story the scrub leaves a body may lead (the editor sees no other)
    public = public_safe.is_public_safe() and mode == "v2"
    pool = [c for c in cands if c.summarized and _has_public_body(c, None, digest_date)] if public else cands
    if public and not pool:
        logger.warning("No story can lead the public-safe edition (all are market wraps): quick hits only.")
        choice, fallback, reasons = Choice([], []), False, []
    else:
        choice, fallback, reasons = choose(
            summarizer, pool, digest_date, no_call_reason, policy,
            market_strip=strip if mode == "v2" else (),
            fmt=mode,
        )
    before = shown_before(previous)
    drop_repeated_tops(pool, choice, before, policy)
    written, arc_stats, arc_trace = None, None, None
    if arcs is not None:
        if summarizer is None:
            written, arc_trace = {}, []
            arc_stats = {"built": 0, "fallback": len(choice.utama), "refusals": {r: 0 for r in ARC_REASONS},
                         "alur_items": 0, "no_history": 0, "agenda": 0, "demoted": 0, "repaired": 0, "errors": 0,
                         "stopped": no_call_reason}
        else:
            written, arc_stats, arc_trace = write_arcs(summarizer, cands, choice, digest_date, arcs, fmt=mode)
        if public:
            _replace_emptied_arcs(pool, choice, written, before, policy, digest_date)
    digest_stories = sum(len(s["clusters"]) for s in sections)
    markdown, count, sekilas = render(cands, choice, digest_date, article_count, outlet_count, digest_stories,
                                      written, before, group_news, market_strip=strip, fmt=mode)
    by_id = {c.id: c for c in cands}
    hidden = _sekilas(cands, choice, before)[1]
    echoed = [by_id[i].story.sekilas for i in hidden]
    if echoed:
        logger.info(f"Sekilas lines hidden as repeats of a top story: {echoed}")
    trace = {"candidates": cands, "choice": choice, "kept": sekilas, "echoes": hidden}
    if written is not None:
        trace["arcs"] = arc_trace
    # SYS-231: stored with the arcs off too, so the next editions read the Terkait line it showed
    stories = _stories(cands, choice, written or {}, group_news)
    unsummarized = sum(1 for c in cands if not c.summarized)
    doc = _build_doc(by_id, choice, sekilas, unsummarized, digest_date, article_count, outlet_count,
                     digest_stories, written, group_news, strip, editor_fallback=fallback, fmt=mode)
    if public:
        doc = public_safe.reorder_edition_doc(public_safe.scrub_edition_doc(doc))    # OPS-98
        markdown = _render_v2_markdown(doc)
        count = reader_words(markdown)
    return Edition(markdown, count, len(choice.utama), len(sekilas), unsummarized,
                   fallback, reasons, choice.sixty_trimmed, echoed, trace=trace, arcs=arc_stats, stories=stories,
                   doc=doc)


def briefing(markdown: str) -> Tuple[List[str], int]:
    """(the 60-second sentences, the number of top stories) of an edition file,
    for the Telegram message (OPS-43)."""
    sentences, top, section = [], 0, None
    for line in markdown.replace("\r\n", "\n").split("\n"):
        if line.startswith("## "):
            section = line[3:].strip()
        elif section == copy.SIXTY_SECONDS and line.startswith("- "):
            sentences.append(line[2:].strip())
        elif section == copy.TOP_STORIES and line.startswith("### "):
            top += 1
    return sentences, top
