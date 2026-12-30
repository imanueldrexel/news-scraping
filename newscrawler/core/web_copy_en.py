"""English twin of `web_copy` (SYS-344): the UI chrome of the web pages when the reader picks EN.

Same public names, same nested keys, same `{placeholders}`, same formatter functions as
`web_copy` (a unit test enforces the parity). Only provider-authored chrome is here: news
content (headlines, summaries, moments, entity and outlet names, quotes, edition prose,
Tanya Berita answers), Indonesian URL paths, the sample questions and the LLM prompts are
never translated. The few values that are identical on purpose (BRAND, OMNI_SHORTCUT,
NOT_ENOUGH, EXAMPLES, ENTITY_ASK_QUESTION, EDISI_ASK_QUESTION) are pinned to the Indonesian
text and named in IDENTICAL_BY_DESIGN.

Dates and numbers use English notation: 1,798 / 55.25% / 5 Oct 2026.
"""
from datetime import date, datetime
from typing import Optional

from newscrawler.core import web_copy as _id
from newscrawler.core.newsletter_copy import outlet as _outlet  # outlet brand names are proper nouns

# Values that stay Indonesian on purpose: a brand, a keyboard shortcut, text the LLM must
# write verbatim, sample questions (the corpus is Indonesian) and the questions a link sends.
IDENTICAL_BY_DESIGN = frozenset({
    "BRAND", "OMNI_SHORTCUT", "NOT_ENOUGH", "EXAMPLES", "ENTITY_ASK_QUESTION", "EDISI_ASK_QUESTION",
    # The language names are endonyms and the codes are the toggle's own labels.
    "LANG_CODE_ID", "LANG_CODE_EN", "LANG_NAME_ID", "LANG_NAME_EN",
})

# ── Shared labels (newsletter_copy: 7 days + 12 + 12 months + 12 + 12 sections = 55) ────────────
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DAYS_SHORT = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
MONTHS_SHORT = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
SECTION_NAMES = {
    "markets":             "Markets",
    "macro_policy":        "Policy & Macroeconomy",
    "corporate":           "Corporate",
    "commodities_energy":  "Commodities & Energy",
    "consumer":            "Consumer & Business",
    "politics_government": "Politics & Government",
    "law_crime":           "Law & Crime",
    "disaster_accident":   "Disasters & Accidents",
    "international":       "International",
    "tech_science":        "Technology & Science",
    "health_education":    "Health & Education",
    "other_news":          "Other News",
}
SECTION_SHORT = {
    "markets":             "Markets",
    "macro_policy":        "Macro",
    "corporate":           "Corporate",
    "commodities_energy":  "Commodities",
    "consumer":            "Consumer",
    "politics_government": "Politics",
    "law_crime":           "Law",
    "disaster_accident":   "Disasters",
    "international":       "International",
    "tech_science":        "Tech",
    "health_education":    "Health & Education",
    "other_news":          "Other",
}

# ── Page, hero, search ──────────────────────────────────────────────────────
BRAND = _id.BRAND
NAV_LABEL = "Main navigation"
MOBILE_NAV_LABEL = "Bottom navigation"
THEME_TOGGLE = "Switch between light and dark theme"
THEME_LIGHT = "Light"
THEME_DARK = "Dark"
PAGE_TITLE = "Ask the News · NewsAggregator"
TITLE = "Ask the News"
HERO_HEADING = "Ask anything about today's Indonesian news."
HERO_LINE = ("Answers are drawn from {n} articles across {portals} news outlets, with their sources. "
             "Updated {kapan}.")
HERO_LINE_NO_STATS = "Answers are drawn from Indonesian news outlet articles, with their sources."
QUESTION_LABEL = "Question"
PLACEHOLDER = "Example: Why did the rupiah weaken this week?"
ASK = "Ask"
EXAMPLES_LABEL = "Example questions"
EXAMPLES = _id.EXAMPLES
TRENDING_EMPTY = "No people or institutions to show yet."
QUESTION_TOO_LONG = "The question is too long; the maximum is {n} characters."
QUESTION_EMPTY = "Write your question first."
GRAPH_PATH_ARIA = "Entity connection path"
GRAPH_PATH_HEADING = "Connection path (KSEI & co-mentions):"

# ── Filters ─────────────────────────────────────────────────────────────────
FILTER_TOGGLE = "Filters"
TOPIC_LABEL = "Topic"
TOPIC_ALL = "All topics"
PORTAL_LABEL = "Outlet"
PORTAL_ALL = "All outlets"
DATE_LABEL = "Date"
DATE_ALL = "All"
DATE_7 = "7 days"
DATE_30 = "30 days"
DATE_CUSTOM = "Pick dates"
DATE_FROM = "From"
DATE_TO = "To"
ACTIVE_FILTERS_LABEL = "Active filters"
REMOVE_FILTER = "Remove filter {label}"
RANGE_LAST = "last {n} days"
CLEAR_FILTERS = "Clear filters"

# ── Thread, loading, answer, sources ────────────────────────────────────────
LOADING_SEARCH = "Searching for relevant articles…"
LOADING_ANSWER = "Writing an answer from {n} articles…"
DISCLOSURE = ("Written by AI from the source articles and may be wrong. Check the sources for details. "
              "Answers are in Indonesian.")
SOURCES_HEADER = "Based on {n} articles"
READ_AT = "Read at {outlet}"
CITE_LABEL = "Source {n}"
CARD_ENTITIES_LABEL = "Related entities"
COPY_ANSWER = "Copy answer"
COPIED_ANSWER = "Copied"
FOLLOWUP_LABEL = "Ask a follow-up about this topic…"
NEW_QUESTION = "New question"

DISCLOSURE_ENGLISH_ANSWER = ("Written by AI in English from Indonesian source articles and may be wrong. "
                             "Check the sources for details.")
NOT_ENOUGH = _id.NOT_ENOUGH

# ── States ──────────────────────────────────────────────────────────────────
NO_HITS = "No articles cover this yet. Try other words or widen the date range."
NARROW = "No{topik} articles{portal}{rentang}."
UNAVAILABLE = "The AI summary is unavailable right now. Here are the articles most relevant to your question."
FAILED = "The answer could not be written. The relevant articles can still be read in the source list."
FAILED_NO_SOURCES = "The answer could not be written. Please try again shortly."
RETRY = "Try again"
UNVERIFIED = "Some figures are not verified; check the sources."
EXPIRED = "This question has expired. Ask it again to see the answer."

# ── Entity pages ────────────────────────────────────────────────────────────
ENTITY_PAGE_TITLE = "{name} · Entities · NewsAggregator"
ENTITY_SEARCH_TITLE = "Entities · NewsAggregator"
ENTITY_TITLE = "Entities"
ENTITY_HEADING = "Follow people and institutions, with a timeline of their events across all news outlets."
ENTITY_SUBTITLE = ("Search a person or institution to see their track record of events, how often they are "
                   "reported, and who often appears alongside them.")
ENTITY_FILTER_LABEL = "Filter entity type"
ENTITY_FILTER_ALL = "All"
ENTITY_COUNT = "{n} entities"
ENTITY_SEARCH_LABEL = "Name of a person or institution"
ENTITY_SEARCH_PLACEHOLDER = "Example: KPK, Sri Mulyani, OJK"
ENTITY_SEARCH = "Search"
ENTITY_RESULTS = "Results for “{q}”"
ENTITY_NO_RESULTS = "No person or institution matches “{q}”."
ENTITY_KINDS = {"PERSON": "Person", "ORGANIZATION": "Institution"}
ENTITY_MENTIONS = "mentioned in {n} articles"
ENTITY_WEEKS = "Articles per week, last 26 weeks"
ENTITY_WEEK = "Week of {tanggal}: {n} articles"
ENTITY_WEEKS_PEAK = "Peak: {n} articles (week of {tanggal})"
ENTITY_WEEKS_NONE = "No articles in the last 26 weeks."
ENTITY_HEADLINES = "Latest news"
ENTITY_NO_HEADLINES = "No news mentions them in the headline or the first two paragraphs yet."
ENTITY_RAIL_PAIRS = "Often appears with"
ENTITY_COMENTION = "appears together in {n} articles"
ENTITY_SHARED = "See the articles"
ENTITY_RAIL_STORIES = "In the same story"
ENTITY_NO_RAIL = "Not enough articles to show yet."
ENTITY_HOLDERS = "Shareholders above 1% (KSEI)"
ENTITY_AS_OF = "as of {tanggal}"
ENTITY_NO_HOLDERS = "No ownership data yet."
ENTITY_GROUP = "Same business group"
ENTITY_NO_GROUP = "Not recorded in a business group."
ENTITY_SECTOR = "Sector"
ENTITY_SECTOR_NONE = "Not recorded yet"
ENTITY_NOT_FOUND = "This page was not found."
ENTITY_BACK = "Search another person or institution"
ENTITY_BREADCRUMB = "All entities"
ENTITY_JUMP_LABEL = "Entity page sections"
ENTITY_JUMP_WEEKS = "26-week activity"
ENTITY_RAIL_LABEL = "Entity activity and network"
ENTITY_KSEI = "Issuer profile (KSEI)"
ENTITY_ASK_ABOUT = "Ask about {name}"
ENTITY_ASK_QUESTION = _id.ENTITY_ASK_QUESTION
ENTITY_TIMELINE = "Timeline"
ENTITY_TIMELINE_SUB = "Track record of events across outlets"
ENTITY_TIMELINE_COUNTS = "{articles} articles · {portals} outlets"
ENTITY_TIMELINE_ANGLES = "See {n} perspectives"
ENTITY_TIMELINE_MORE = "Load more"
SECTOR_NAMES = {
    "A": "Energy", "B": "Basic Materials", "C": "Industrials", "D": "Consumer Non-Cyclicals",
    "E": "Consumer Cyclicals", "F": "Healthcare", "G": "Financials", "H": "Properties & Real Estate",
    "I": "Technology", "J": "Infrastructures", "K": "Transportation & Logistics",
}

# ── Daily edition reader ────────────────────────────────────────────────────
EDISI_TITLE = "Daily Edition"
EDISI_ARCHIVE_TITLE = "Daily Edition · NewsAggregator"
EDISI_PAGE_TITLE = "{title} · {dateline} · NewsAggregator"
EDISI_ARCHIVE_HEADING = "Daily Edition Archive"
EDISI_ARCHIVE_SUBTITLE = "Selected news across Indonesian outlets in a compact five-minute format."
EDISI_ARCHIVE_EMPTY = "No daily edition is available yet."
EDISI_ARCHIVE_LATEST = "Latest edition"
EDISI_ARCHIVE_OPEN = "Read edition"
EDISI_ARCHIVE_BACK = "All editions"
EDISI_ARCHIVE_COUNTS = "{articles} articles · {portals} outlets"
EDISI_ARCHIVE_ARTICLES_ONLY = "{articles} articles"
EDISI_ARCHIVE_LEGACY_BADGE = "Archive format"
EDISI_MARKET_TITLE = "Market Board"
EDISI_MARKET_LABEL = "Market movement summary"
EDISI_MARKET_AS_OF = "as of {waktu}"
EDISI_SIXTY_TITLE = "In 60 Seconds"
EDISI_STORIES_TITLE = "Top Stories"
EDISI_WHY_MATTERS = "Why it matters:"
EDISI_SOURCES_LABEL = "News sources"
EDISI_TERKAIT_LABEL = "Related"
EDISI_TIMELINE_LABEL = "Event trail"
EDISI_QUICK_HITS_TITLE = "More at a Glance"
EDISI_STAT_TITLE = "Number of the Day"
EDISI_WATCH_NEXT_TITLE = "Watch Next"
EDISI_POLL_TITLE = "Reader Poll"
EDISI_POLL_TOTAL = "{n} votes"
EDISI_POLL_VOTED = "Thank you, your vote has been recorded."
EDISI_POLL_SUBMIT_LABEL = "Choose answer: {label}"
EDISI_SPONSOR_DEFAULT_LABEL = "Edition Partner"
EDISI_FALLBACK_NOTICE = "This edition is shown from the earlier text-summary archive."
EDISI_NOT_FOUND = "No edition was found for that date."
EDISI_INVALID_DATE = "Invalid date format. Use YYYY-MM-DD."
EDISI_FOOTER_DEFAULT = "Compiled by NewsAggregator from Indonesian news outlets."

# ── Workbench, Inspector & Omni-Router ──────────────────────────────────────
RAIL_NAV_LABEL = "Workspace navigation"
RAIL_EDISI_TODAY = "Today's Edition"
RAIL_ENTITAS_IDX = "Entities & IDX"
RAIL_EDISI_ARCHIVE = "Edition Archive"
RAIL_PINNED_HEADING = "Pinned entities"
RAIL_PINNED_EMPTY = "No pinned entities yet."
RAIL_FRESHNESS_BADGE = "{active}/{total} outlets active"
RAIL_FRESHNESS_FALLBACK = "News outlets active"
INSPECTOR_LABEL = "Entity inspector panel"
INSPECTOR_CLOSE = "Close panel"
INSPECTOR_PIN = "Pin"
INSPECTOR_UNPIN = "Unpin"
INSPECTOR_FULL_PAGE = "Open full profile"
INSPECTOR_SPARKBAR_LABEL = "26-week activity"
OMNI_OPEN_LABEL = "Open quick search"
OMNI_SHORTCUT = _id.OMNI_SHORTCUT
OMNI_TITLE = "Quick search"
OMNI_PLACEHOLDER = "Search entities, IDX tickers, or ask the news…"
OMNI_CLOSE = "Close quick search"
OMNI_ENTITIES_HEADING = "Entities & IDX Issuers"
OMNI_ASK_HEADING = "Ask the News"
OMNI_ASK_ACTION = "Ask about “{q}” in Ask the News"
OMNI_EMPTY_HINT = "Type the name of a person, institution, ticker (e.g. BBCA), or a question."
OMNI_NO_ENTITIES = "No matching entity or ticker."

# ── Edition consensus, arcs, grouped archive & entity discovery ─────────────
EDISI_CONSENSUS_PILL = "Covered by {n} outlets"
EDISI_ARC_LABEL = "30-Day Arc"
EDISI_ARC_COUNT = "{n} points"
EDISI_STORY_WATCH_NEXT = "Watch next:"
EDISI_JUMP_LABEL = "Jump to edition section"
EDISI_JUMP_MARKET = "Market Board"
EDISI_JUMP_SIXTY = "60 Seconds"
EDISI_JUMP_STORIES = "Top"
EDISI_JUMP_QUICK = "At a Glance"
EDISI_QUICK_FILTER_LABEL = "Filter more-at-a-glance topics"
EDISI_QUICK_FILTER_ALL = "All"
EDISI_ASK_FOLLOWUP = "Ask a follow-up"
EDISI_ASK_QUESTION = _id.EDISI_ASK_QUESTION
ENTITY_TABS_LABEL = "Entity browsing tabs"
ENTITY_TAB_EMITEN = "IDX Issuers"
ENTITY_TAB_MAKRO = "7D Macro Movers"
ENTITY_EMITEN_HEADING = "Listed IDX issuers (KSEI)"
ENTITY_MAKRO_HEADING = "7-Day Macro Movers"
ENTITY_MENTIONS_7D = "{n} articles in 7 days"
ENTITY_TAB_EMPTY = "No entities for this tab yet."

# ── Mobile parity ───────────────────────────────────────────────────────────
MOBILE_NAV_TODAY = "Today"
MOBILE_NAV_ARCHIVE = "Archive"

# ── SYS-347 (#720): links to /jaringan and the SVG pages ────────────────────
NAVLINK_JARINGAN = "Network"
NAVLINK_MORE = "More"
NAVLINK_MORE_LABEL = "More pages"
NAVLINK_ALUR = "News Flow"
NAVLINK_ENTITY_JARINGAN = "Explore in the Network"
MOBILE_PINNED_LABEL = "Pinned entities"
OMNI_QUICK_HEADING = "Quick access"
EDISI_ARCHIVE_MONTH_JUMP_LABEL = "Jump to archive month"
HOME_EDITION_LABEL = "Latest edition summary"
HOME_EDITION_LATEST = "Latest edition"

# ── Conglomerate Group Radar ────────────────────────────────────────────────
GRUP_TITLE = "Group Radar"
GRUP_INDEX_TITLE = "Conglomerate Group Radar · NewsAggregator"
GRUP_DETAIL_TITLE = "{name} · Group Radar · NewsAggregator"
GRUP_HEADING = "Conglomerate Group Radar"
GRUP_SUBTITLE = (
    "Indirect ownership (W_eff), cross-ownership cycles, "
    "structure gaps against the media, and new news bridges over 14 days—free of price data."
)
GRUP_BACK = "All groups"
GRUP_NOT_FOUND = "Conglomerate group not found."
GRUP_EMPTY = "No precomputed Group Radar data to show yet."
GRUP_AS_OF = "Data as of {tanggal}"
GRUP_STAT_GROUPS = "Conglomerate groups"
GRUP_STAT_CYCLES = "Groups with a 4-cycle"
GRUP_STAT_GAPS = "Structure gaps"
GRUP_STAT_DRIFT = "14-day bridges"
GRUP_LIST_HEADING = "Conglomerate groups (KSEI)"
GRUP_MEMBERS_COUNT = "{n} issuers"
GRUP_OPEN_DETAIL = "Open group radar"
GRUP_CYCLE_BADGE = "4-cycle"
GRUP_CYCLE_TITLE = "Member of a cross-ownership cycle (length ≤ 4)"
GRUP_WEFF_HEADING = "Effective ownership (W_eff)"
GRUP_WEFF_INCOMING = "Indirect effective holders"
GRUP_WEFF_OUTGOING = "Effective holdings in issuers"
GRUP_WEFF_COL_ENTITY = "Entity"
GRUP_WEFF_COL_DIRECT = "Direct"
GRUP_WEFF_COL_EFFECTIVE = "Effective (W_eff)"
GRUP_WEFF_COL_HOPS = "Layers"
GRUP_WEFF_HOP = "{n} layers"
GRUP_WEFF_EMPTY = "No effective ownership data yet."
GRUP_PPR_HEADING = "Personalized risk proximity (PPR)"
GRUP_PPR_KSEI = "KSEI ownership path"
GRUP_PPR_COMENTION = "Damped news network"
GRUP_PPR_EMPTY = "No proximity neighbours yet."
GRUP_GAPS_HEADING = "Structure gaps vs media"
GRUP_GAP_BLIND_SPOT = "KSEI blind spot"
GRUP_GAP_EMERGENT = "New media cluster"
GRUP_GAP_EVIDENCE = "{n} articles"
GRUP_GAP_ZERO_MEDIA = "0 shared news (90D)"
GRUP_GAPS_EMPTY = "No structure gaps recorded yet."
GRUP_DRIFT_HEADING = "New news bridges (14 days)"
GRUP_DRIFT_COUNTS = "{articles} articles · {outlets} outlets"
GRUP_DRIFT_CLASSES = {
    "idx_idx": "Issuer ↔ Issuer",
    "idx_regulator": "Issuer ↔ Regulator",
    "person_org": "Person ↔ Institution",
    "org_org": "Institution ↔ Institution",
}
GRUP_DRIFT_EMPTY = "No new news bridges in the last 14 days."
ENTITY_RADAR_HEADING = "Group Radar & Effective Ownership"
ENTITY_RADAR_JUMP = "Group Radar"
ENTITY_RADAR_OPEN_GROUP = "Open group {name}"

# ── Zero-build SVG intelligence surfaces ────────────────────────────────────
SVG_PETA_GRUP_TITLE = "Ownership Pyramid — {name}"
SVG_PETA_GRUP_HEADING = "Effective Ownership Pyramid"
SVG_PETA_GRUP_SUB = "Layered structure from the ultimate controller (W_eff ≥ 5% / KSEI ≥ 20%) down to IDX subsidiaries."
SVG_PETA_GRUP_EMPTY = "No effective ownership network for this entity yet."
SVG_PYRAMID_ROOT_TAG = "Main entity"
SVG_BADGE_CYCLE = "4-cycle"
SVG_BADGE_BLINDSPOT = "Blind spot"
SVG_ALUR_TITLE = "Story Flow — {name}"
SVG_ALUR_HEADING = "180-Day Story Flow (DAG)"
SVG_ALUR_SUB = "Chronological trail of events across media; dot size shows how widely outlets covered it."
SVG_ALUR_EMPTY = "No precomputed story flow for this entity yet."
SVG_ALUR_TURNING_BADGE = "Turning point"
SVG_SPEKTRUM_TITLE = "Event Spectrum"
SVG_SPEKTRUM_HEADING = "Media Cascade"
SVG_SPEKTRUM_GANTT_HEADING = "Media Group Cascade (minutes from the first mover)"
SVG_COVERAGE_GAP_BADGE = "Coverage gap"
SVG_INSPECTOR_EVENT_BADGE = "Event"
SVG_INSPECTOR_MEDIA_BADGE = "Outlet"
SVG_INSPECTOR_HINT = "Click or press Enter on a node to open its details in the inspector; press Esc to go back."
SVG_OUTLET_TAP_HINT = "Tap an outlet name to open its details."
SVG_TAP_HINT = "Tap an item to open its details."
SVG_MOBILE_TREE_LABEL = "Accessible hierarchy list"
SVG_COUNT_ARCS = "{n} arcs"
SVG_COUNT_PORTALS = "{n} outlets"
# SYS-368: Sidik Berita. Repeated text has one name, "nearly identical text", and no explanation of why.
SIDIK_HEADING = "Story Fingerprint"
SIDIK_HINT = "Paste a news link or a headline to see how many outlets and media groups reported the story."
SIDIK_SUBMIT = "Check link"
SIDIK_INVALID = "This is not a valid link. Paste the full address, starting with http:// or https://."
SIDIK_NOT_FOUND = "This link is not in our archive."
SIDIK_NOT_GROUPED = "This article is in our archive, but it is not grouped into an event yet."
SIDIK_OUTLETS = "{n} outlets"
SIDIK_GROUPS = "{n} independent media groups"
SIDIK_TEXTS = "{n} distinct texts"
SIDIK_TEXTS_NOTE = "Articles with nearly identical text count once."
SIDIK_LIST_HEADING = "Publications"
SIDIK_MORE = "+{n} more articles not shown"
# SYS-382: link or headline, and similar headlines. Word overlap, never a claim of the same story.
SIDIK_SEEN_FAST = "We have seen this link in our fast feed, but it is not grouped into an event yet."
SIDIK_HEADLINE_NOTE = "These headlines share words with yours and may be about different stories."
SIDIK_SIMILAR_OTHERS = "Similar headlines from other outlets"
SIDIK_SIMILAR_YOURS = "Headlines similar to yours"
SIDIK_SIMILAR_NONE = "No similar headlines yet. Try pasting the headline."
SIDIK_SIMILAR_NONE_HEADLINE = "No similar headlines in the last 3 days."
SIDIK_ORIGIN_ARCHIVE = "archive"
SIDIK_ORIGIN_FAST = "fast feed"
SIDIK_EVENT_PAGE = "Event page"

# Labels that used to be hardcoded in the SVG builders (SYS-344).
SVG_GROUP_INDEPENDENT = "Independent"
SVG_PORTAL_FALLBACK = "Outlet"
SVG_ENTITY_FALLBACK = "Entity"
SVG_EVENT_FALLBACK = "Event #{id}"
SVG_EVENT_ARIA = "{label} ({date}, {n} outlets)"
SVG_DELTA_MIN = "+{n} min"
SVG_DELTA_PIONEER = "First mover (0 min)"
SVG_DELTA_UNDATED = "time not recorded"
SVG_EVENT_SUBTITLE = "{date} · {n_outlets} outlets · {n_canonical} canonical articles"
SVG_CHANNEL_TITLE = "Beat {beat}"
SVG_CHANNEL_META = "{n} events · exclusivity {excl} · authority {auth}"
SVG_MEDIA_SUBTITLE = "Outlet code: {code} · Media group: {group}"

# Chrome of the language toggle itself (SYS-344).
LANG_TOGGLE_LABEL = "Interface language"
LANG_CODE_ID = "ID"
LANG_CODE_EN = "EN"
LANG_NAME_ID = "Bahasa Indonesia"
LANG_NAME_EN = "English"
NEWS_LANG_NOTE = "News content stays in Indonesian."


def freshness_badge(active_portals: Optional[int], total_portals: Optional[int]) -> str:
    if active_portals is None or total_portals is None or total_portals <= 0:
        return RAIL_FRESHNESS_FALLBACK
    return RAIL_FRESHNESS_BADGE.format(active=angka(active_portals), total=angka(total_portals))


def persen(value: float) -> str:
    """55.25 -> '55.25%', 6.1 -> '6.1%'."""
    return f"{value:.2f}".rstrip("0").rstrip(".") + "%"


def sector_name(code: Optional[str]) -> str:
    if not code:
        return ENTITY_SECTOR_NONE
    return SECTOR_NAMES[code]


def angka(n: int) -> str:
    """1798 -> '1,798'."""
    return f"{n:,}"


def tanggal_singkat(d: date) -> str:
    """'5 Oct 2026'."""
    return f"{d.day} {MONTHS_SHORT[d.month - 1]} {d.year}"


def format_as_of(raw: Optional[str]) -> str:
    text = (raw or "").strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            return tanggal_singkat(date.fromisoformat(text))
        except ValueError:
            return text
    return text


def waktu_wib(moment: datetime) -> str:
    """'25 Nov 2026, 01:30 WIB'. `moment` is WIB."""
    return f"{tanggal_singkat(moment.date())}, {moment.hour:02d}:{moment.minute:02d} WIB"


def bulan_tahun(d: date) -> str:
    """'December 2026'."""
    return f"{MONTHS[d.month - 1]} {d.year}"


def rentang_tanggal(first: Optional[date], last: Optional[date], fallback: Optional[date] = None) -> str:
    start = first or fallback
    end = last or fallback
    if start is None:
        return ""
    if end is None or start == end:
        return tanggal_singkat(start)
    if start.year == end.year and start.month == end.month:
        return f"{start.day}–{end.day} {MONTHS_SHORT[end.month - 1]} {end.year}"
    if start.year == end.year:
        return f"{start.day} {MONTHS_SHORT[start.month - 1]} – {end.day} {MONTHS_SHORT[end.month - 1]} {end.year}"
    return f"{tanggal_singkat(start)} – {tanggal_singkat(end)}"


def tanggal_kartu(d: Optional[date]) -> str:
    """'Mon, 5 Oct 2026'; '' when unknown."""
    return f"{DAYS_SHORT[d.weekday()]}, {tanggal_singkat(d)}" if d else ""


def tanggal_panjang(d: date) -> str:
    """'Sunday, 4 October 2026': an edition's dateline."""
    return f"{DAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]} {d.year}"


def kapan(moment: datetime, today: date) -> str:
    """'at 20:16 WIB' today, 'Tue, 6 Oct 2026 at 20:16 WIB' before."""
    jam = f"at {moment.hour:02d}:{moment.minute:02d} WIB"
    return jam if moment.date() == today else f"{tanggal_kartu(moment.date())} {jam}"


def hero_line(articles: Optional[int], portals: Optional[int], updated: Optional[datetime], today: date) -> str:
    if not articles or not portals or updated is None:
        return HERO_LINE_NO_STATS
    return HERO_LINE.format(n=angka(articles), portals=angka(portals), kapan=kapan(updated, today))


def topic_name(topic: Optional[str]) -> str:
    return SECTION_NAMES.get(topic or "", "")


def topic_short(topic: Optional[str]) -> str:
    return SECTION_SHORT.get(topic or "", "")


def range_chip(days: Optional[int], date_from: Optional[date], date_to: Optional[date]) -> str:
    if days:
        return RANGE_LAST.format(n=days)
    if date_from and date_to:
        return f"{tanggal_singkat(date_from)} – {tanggal_singkat(date_to)}"
    if date_from:
        return f"Since {tanggal_singkat(date_from)}"
    if date_to:
        return f"Until {tanggal_singkat(date_to)}"
    return ""


def _range_phrase(days: Optional[int], date_from: Optional[date], date_to: Optional[date]) -> str:
    if days:
        return f" in the {RANGE_LAST.format(n=days)}"
    if date_from and date_to:
        return f" between {tanggal_singkat(date_from)} and {tanggal_singkat(date_to)}"
    if date_from:
        return f" since {tanggal_singkat(date_from)}"
    if date_to:
        return f" until {tanggal_singkat(date_to)}"
    return ""


def narrow(topic: Optional[str], source: Optional[str], days: Optional[int],
           date_from: Optional[date], date_to: Optional[date]) -> str:
    """'No Markets articles from Kontan in the last 7 days.' -- only the set filters."""
    name = topic_name(topic)
    return NARROW.format(topik=f" {name}" if name else "",
                         portal=f" from {_outlet(source)}" if source else "",
                         rentang=_range_phrase(days, date_from, date_to))


# SYS-346 (#719, ADR-055): /jaringan, the Canvas explorer of the general entity network
JARINGAN_TITLE = "Entity Network"
JARINGAN_HEADING = "Explore the entity network"
JARINGAN_SUB = "Clusters of people, organisations and places that appear together; find hidden paths from A to Z."
JARINGAN_WINDOW_LABEL = "Time range"
JARINGAN_TYPES_LABEL = "Entity types"
JARINGAN_TYPE_P = "People"
JARINGAN_TYPE_O = "Organisations"
JARINGAN_TYPE_L = "Places"
JARINGAN_CLUSTER_LABEL = "Spotlight cluster"
JARINGAN_CLUSTER_ALL = "All clusters"
JARINGAN_CLUSTER_ITEM = "Cluster {n} ({size})"
JARINGAN_START_LABEL = "Start (A)"
JARINGAN_END_LABEL = "End (Z)"
JARINGAN_PICK_PLACEHOLDER = "Type a name, at least 2 letters"
JARINGAN_PICK_NONE = "No matching entity."
JARINGAN_FIND = "Find path"
JARINGAN_CLEAR = "Clear"
JARINGAN_PATH_HIDDEN = "Hidden path"
JARINGAN_PATH_DIRECT = "Direct link"
JARINGAN_NO_PATH = "No clean path found"
JARINGAN_EXPAND = "Expand next hop"
JARINGAN_DRAWER_HEADING = "Evidence"
JARINGAN_DRAWER_HOP = "Step {n}"
JARINGAN_DRAWER_EMPTY = "Pick two entities to see the path between them."
JARINGAN_DRAWER_CLOSE = "Close panel"
JARINGAN_CANVAS_LABEL = "Entity network map, interactive canvas"
JARINGAN_ZOOM_IN = "Zoom in"
JARINGAN_ZOOM_OUT = "Zoom out"
JARINGAN_ZOOM_RESET = "Fit to screen"
JARINGAN_LOADING = "Loading the network…"
JARINGAN_UNAVAILABLE = "The network has not been built yet. Run the general network builder first."
JARINGAN_STATS = "{nodes} entities · {edges} links"
JARINGAN_MEGA_NOTE = "Mega-hubs are never used as a middle step."
JARINGAN_ERROR = "The data could not be loaded. Try again."
JARINGAN_SHARED = "{n} shared articles"
# SYS-351 (#725): strict hop proof. "Named together" is not a claim of a relationship.
JARINGAN_NAMED_TOGETHER = "Named together in {n} articles from {outlets} outlets"
JARINGAN_BOTH_NAMED = "Both named in {n} articles from {outlets} outlets"
JARINGAN_OWNERSHIP_LINE = "KSEI · {kind} · {stake}% · as of {date}"
JARINGAN_OWN_KIND_CONTROLLER = "controller"
JARINGAN_OWN_KIND_AFFILIATE = "affiliate of the controller"
JARINGAN_OWN_KIND_HOLDER = "shareholder"
JARINGAN_HOLDS = "{holder} holds {stake}% of {issuer}"
JARINGAN_KSEI_META = "KSEI · {kind} · as of {date}"
JARINGAN_SECTION_HOLDERS = "Shareholders"
JARINGAN_SECTION_STAKES = "Stakes held"
JARINGAN_SECTION_NEWS = "News mentions"
JARINGAN_STRICT_NOTE = "Every hop is proven by KSEI ownership data, or by 2 articles from 2 outlets that name both ends."
# SYS-354 (#728): the ego graph and the proof card of one link. The disclaimer is not a claim of a relationship.
JARINGAN_EGO_UNKNOWN = "This entity is not in the network or the ownership data."
JARINGAN_PROOF_NONE = "No KSEI ownership row or 2 articles from 2 outlets prove this pair yet."
JARINGAN_PROOF_DISCLAIMER = "co-mentioned, not affiliation or wrongdoing"

# SYS-356 (#730, ADR-057): the 3D page. "Co-mentioned" is not a claim of a relationship; no copy says the two are linked.
JARINGAN_CONTROLS = "Map controls"
JARINGAN_ADVANCED = "Advanced"
JARINGAN_MOTION = "Motion settings"
JARINGAN_GRAVITY = "Gravity"
JARINGAN_STRETCH = "Stretch"
JARINGAN_FREEZE = "Freeze"
JARINGAN_MOTION_RESET = "Reset layout"
JARINGAN_LAYER_ALL = "All"
JARINGAN_LAYER_OWN = "Ownership"
JARINGAN_LAYER_NEWS = "News"
JARINGAN_COLOR_TYPE = "Colour: type"
JARINGAN_COLOR_CLUSTER = "Colour: cluster"
JARINGAN_LAYER_LABEL = "Link layer"
JARINGAN_COLOR_LABEL = "Node colouring"
JARINGAN_GROW = "Grow"
JARINGAN_SHARE = "Share"
JARINGAN_SHARE_TEXT = "Entity network map"
JARINGAN_NOTICE_FALLBACK = "The 3D map is not available on this device; showing the 2D map of the same data."
JARINGAN_NOTICE_2D = "2D view. Tap \u201c3D / 2D\u201d to return to the 3D map."
JARINGAN_KSEI_DISCLAIMER = "Ownership comes from KSEI data as of the latest report date; it is not an assessment of anyone."
JARINGAN_STAGE_LABEL = "3D network map, tap a node to focus"
JARINGAN_SHEET_LABEL = "Evidence panel"
JARINGAN_SHEET_PEEK = "Hide"
JARINGAN_SHEET_HALF = "Brief"
JARINGAN_SHEET_FULL = "Detail"
JARINGAN_SEARCH_HINT = "Search a name to centre the map"
JARINGAN_HOP_PREV = "Previous step"
JARINGAN_HOP_NEXT = "Next step"
JARINGAN_PROOF_LOADING = "Loading evidence\u2026"
JARINGAN_NODE_SUMMARY = "{shown} parties shown of {total}; {links} links"
JARINGAN_SHARE_COPIED = "Link copied"
JARINGAN_OG_TITLE = "{a} and {z} in the Entity Network"
JARINGAN_OG_TITLE_ONE = "The network around {a}"
JARINGAN_OG_DESC = "3D map of {a} and {z}: ownership per KSEI as of {date} and news that names them together; co-mentioned, not affiliation or wrongdoing."
JARINGAN_OG_DESC_ONE = "3D map around {a}: ownership per KSEI as of {date} and news that names parties together; co-mentioned, not affiliation or wrongdoing."
JARINGAN_OG_DESC_NONE = "3D map of the entity network: ownership per KSEI as of {date} and news that names parties together; co-mentioned, not affiliation or wrongdoing."


def jaringan_window_label(name: str) -> str:
    """'1m' -> '1 mo', '2y' -> '2 yr', 'all' -> 'All time'."""
    if name == "all":
        return "All time"
    if name.endswith("y") and name[:-1].isdigit():
        return f"{int(name[:-1])} yr"
    if name.endswith("m") and name[:-1].isdigit():
        return f"{int(name[:-1])} mo"
    return name
