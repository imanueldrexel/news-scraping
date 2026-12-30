"""
NewsAggregator RAG Search Web UI

Run with:
    uvicorn newscrawler.web.app:app --reload --port 8000
"""

# Load .env BEFORE importing newscrawler modules: core.constants reads GEMINI_MODEL
# (and other settings) via os.getenv at import time. override=True so the .env value
# wins over any stale variable left in the shell environment (e.g. an old GEMINI_MODEL).
import os
from dotenv import load_dotenv
load_dotenv(
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"),
    override=True,
)

from newscrawler.web.single_worker import refuse_extra_workers
refuse_extra_workers()  # OPS-74: before the heavy imports; sessions live in this process

import hashlib
import json
import logging
import re
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

from fastapi import FastAPI, Form, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_newsletter_data_source import (
    SQLAlchemyNewsletterDataSource,
)
from newscrawler.core import public_safe
from newscrawler.core import safe_log
from newscrawler.web import compress
from newscrawler.web import i18n
from newscrawler.web import jaringan
from newscrawler.web.request_log import RequestLogMiddleware
from newscrawler.web.web_headers import HEADERS, HeadersMiddleware
from newscrawler.web.i18n import copy as web_copy
from newscrawler.core.constants import RAG_QUESTION_MAX_CHARS, RAG_WARM_AT_STARTUP
from newscrawler.domain.repositories.chunk_search_repository import (
    HEALTH_UNAVAILABLE,
    ChunkSearchRepository,
)
from newscrawler.infrastructure.repositories.chunk_search import dense_backend
from newscrawler.infrastructure.repositories.chunk_search.port_dense_client import PortDenseClient
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient
from newscrawler.web import entity_pages
from newscrawler.web import filters as web_filters
from newscrawler.web import group_radar
from newscrawler.web import newsletter_pages
from newscrawler.web import similar_headlines
from newscrawler.web import svg_surfaces
from newscrawler.web.query_processor import FAILED, OK, AnswerResult, QueryProcessor, card
from newscrawler.web.session_manager import SessionManager
from newscrawler.web.site_stats import SiteStatsCache
from newscrawler.web.turn_store import TurnStore

logger = logging.getLogger(__name__)
_WIB = timezone(timedelta(hours=7))
logging.basicConfig(level=logging.INFO)
# Under uvicorn the root logger is already configured, so basicConfig above is a no-op and
# this module's INFO lines (the warm-up time, SYS-102) would be dropped at WARNING.
logger.setLevel(logging.INFO)

# ── App setup ────────────────────────────────────────────────────────────────


@asynccontextmanager
async def _lifespan(_app):
    # SYS-102: build the search reader (the embedding model) while the server starts accepting requests, so the first
    # question is not the slow one. A thread: start-up does not wait for it, and a
    # request that arrives first waits on _singleton_lock.
    # SYS-304: a retired or mistyped RAG_DENSE_BACKEND stops the server here, not at the first question
    # (OPERATIONS.md: "the web server ... fail[s] with that message").
    dense_backend.backend()
    safe_log.web_process = True      # SYS-361: no error message or question in this process's log, threads included
    if RAG_WARM_AT_STARTUP:
        threading.Thread(target=_warm_up, name="rag-warm-up", daemon=True).start()
    try:
        yield
    finally:
        safe_log.web_process = False


app = FastAPI(title="NewsAggregator RAG Search", version="2.0.0", lifespan=_lifespan)
app.add_middleware(i18n.LanguageMiddleware)
app.add_middleware(compress.JaringanGzipMiddleware)    # SYS-354: gzip for /api/jaringan/* and /static/jaringan.js
app.add_middleware(HeadersMiddleware)                  # SYS-360: report-only CSP; no docs pages in public
app.add_middleware(RequestLogMiddleware, error_headers=HEADERS)   # SYS-361: outermost, so it sees every error

_BASE = Path(__file__).parent
templates = Jinja2Templates(directory=str(_BASE / "templates"))
# SYS-101: every reader-facing string comes from the copy table.
i18n.install(templates.env)
templates.env.globals["max_chars"] = RAG_QUESTION_MAX_CHARS
# SYS-347: a nav link to /jaringan renders only while that route exists (no 404 link).
def _jaringan_href() -> str:
    """"/jaringan" while the route exists, else "" (the templates then omit the link)."""
    return "/jaringan" if any(getattr(r, "path", None) == "/jaringan" for r in app.routes) else ""


templates.env.globals["jaringan_href"] = _jaringan_href
# SYS-385: the one icon macro, for every template.
templates.env.globals["icon"] = templates.env.get_template("_icons.html").module.icon
# SYS-348: `noindex` only on the owner's private loopback view.
templates.env.globals["private_prices_allowed"] = public_safe.private_prices_allowed
app.mount("/static", StaticFiles(directory=str(_BASE / "static")), name="static")

# ── Singletons (initialised on first request to avoid slow startup) ───────────

_db_client: Optional[SQLAlchemyClient]       = None
_processor: Optional[QueryProcessor]         = None
_stats_ds:  Optional[SQLAlchemyNewsletterDataSource] = None
_site_stats: Optional[SiteStatsCache] = None
_entity_store: Optional[entity_pages.EntityStore] = None
_group_radar_store: Optional[group_radar.GroupRadarStore] = None
_svg_surface_store: Optional[svg_surfaces.SvgSurfaceStore] = None
_jaringan_service: Optional[jaringan.JaringanService] = None
_newsletter_store: Optional[newsletter_pages.NewsletterStore] = None
_dense_repo: Optional[ChunkSearchRepository] = None
_sessions = SessionManager()
_turns = TurnStore()

# DBT-15 (#50): guards _processor/_stats_ds/_db_client construction. Without
# it, two simultaneous first requests each pass the `is None` check before
# either finishes constructing, so both build a reader (two
# embedding-model loads) and one is discarded. Double-checked locking: the lock is only taken while the
# singleton is still None, so every call after warm-up is lock-free.
_singleton_lock = threading.Lock()
# SYS-303: their own locks. /api/health reads Postgres and Qdrant, and must not wait behind
# _singleton_lock, which the warm-up holds for the whole encoder load.
_db_client_lock = threading.Lock()
_stats_ds_lock = threading.Lock()
_dense_repo_lock = threading.Lock()
_newsletter_store_lock = threading.Lock()
_group_radar_store_lock = threading.Lock()
_svg_surface_store_lock = threading.Lock()
_jaringan_service_lock = threading.Lock()
# How long one Qdrant health() answer gates the dense half of the search.
DENSE_HEALTH_TTL_S = 30.0


def _get_dense_repo() -> ChunkSearchRepository:
    global _dense_repo
    if _dense_repo is None:
        with _dense_repo_lock:
            if _dense_repo is None:
                _dense_repo = dense_backend.build_read_repository()
    return _dense_repo


def _get_db_client() -> SQLAlchemyClient:
    global _db_client
    if _db_client is None:
        with _db_client_lock:
            if _db_client is None:
                _db_client = SQLAlchemyClient()
    return _db_client


def _get_processor() -> QueryProcessor:
    global _processor
    if _processor is None:
        with _singleton_lock:
            if _processor is None:
                db_client = _get_db_client()
                dense_backend.backend()   # a retired or mistyped RAG_DENSE_BACKEND refuses here (SYS-304)
                repo = _get_dense_repo()
                encoder = dense_backend.load_encoder()
                reader = PortDenseClient(repo, encoder.embed_query, encoder.embed_documents, db_client,
                                         health_ttl_s=DENSE_HEALTH_TTL_S)
                _processor = QueryProcessor(reader, db_client)
    return _processor


def _warm_up() -> None:
    start = time.monotonic()
    try:
        _get_processor().faiss_ds.search_l2("pemanasan", k=1)
        logger.info(f"RAG warm-up done in {time.monotonic() - start:.1f}s: the search reader is built.")
    except Exception as e:  # noqa: BLE001 -- the first request then loads them, as before
        logger.error(f"RAG warm-up failed after {time.monotonic() - start:.1f}s: {safe_log.describe(e)}")


def _get_site_stats() -> SiteStatsCache:
    global _site_stats
    if _site_stats is None:
        with _singleton_lock:
            if _site_stats is None:
                _site_stats = SiteStatsCache(_get_db_client())
    return _site_stats


def _get_stats_ds() -> SQLAlchemyNewsletterDataSource:
    global _stats_ds
    if _stats_ds is None:
        with _stats_ds_lock:
            if _stats_ds is None:
                _stats_ds = SQLAlchemyNewsletterDataSource(_get_db_client())
    return _stats_ds


def _get_entity_store() -> entity_pages.EntityStore:
    """SYS-133: Postgres only; an entity page never loads the embedding model or FAISS."""
    global _entity_store
    if _entity_store is None:
        with _singleton_lock:
            if _entity_store is None:
                _entity_store = entity_pages.EntityStore(_get_db_client())
    return _entity_store


def _get_newsletter_store() -> newsletter_pages.NewsletterStore:
    """SYS-312: Postgres/file only; /edisi routes never load MiniLM, Qdrant, or e5-large."""
    global _newsletter_store
    if _newsletter_store is None:
        with _newsletter_store_lock:
            if _newsletter_store is None:
                _newsletter_store = newsletter_pages.NewsletterStore(_get_db_client())
    return _newsletter_store


def _get_group_radar_store() -> group_radar.GroupRadarStore:
    """SYS-326 (#687, ADR-042): Postgres precomputed tables only; zero ML imports or graph solves."""
    global _group_radar_store
    if _group_radar_store is None:
        with _group_radar_store_lock:
            if _group_radar_store is None:
                _group_radar_store = group_radar.GroupRadarStore(_get_db_client())
    return _group_radar_store


def _get_svg_surface_store() -> svg_surfaces.SvgSurfaceStore:
    """SYS-341 (#707, ADR-054): Postgres precomputed tables only; zero ML imports."""
    global _svg_surface_store
    if _svg_surface_store is None:
        with _svg_surface_store_lock:
            if _svg_surface_store is None:
                _svg_surface_store = svg_surfaces.SvgSurfaceStore(_get_db_client())
    return _svg_surface_store


def _get_jaringan_service() -> jaringan.JaringanService:
    """SYS-346 (#719, ADR-055): npz windows + read-only Postgres; /jaringan never loads an embedding model."""
    global _jaringan_service
    if _jaringan_service is None:
        with _jaringan_service_lock:
            if _jaringan_service is None:
                _jaringan_service = jaringan.JaringanService(
                    os.environ.get("JARINGAN_NETWORK_DIR") or jaringan.DEFAULT_DIR, jaringan.postgres_db())
    return _jaringan_service


def _retrieve(question: str, filters, history: list) -> list:
    """DBT-15 (#50): the sync entry points handed to run_in_threadpool. _get_processor()
    itself must run inside the threadpool too -- calling it before the dispatch would block
    the event loop for the full model/index load if the warm-up has not finished."""
    processor = _get_processor()
    return processor.retrieve(question, filters, history=history)


def _answer(question: str, hits: list, history: list) -> AnswerResult:
    return _get_processor().answer(question, hits, history)


def _run_query(**kwargs) -> dict:
    processor = _get_processor()
    return processor.query(**kwargs)


def _question_notice(question: str) -> Optional[str]:
    if not question.strip():
        return web_copy.QUESTION_EMPTY
    if len(question) > RAG_QUESTION_MAX_CHARS:
        return web_copy.QUESTION_TOO_LONG.format(n=RAG_QUESTION_MAX_CHARS)
    return None


# ── Request/response models ───────────────────────────────────────────────────

class QueryRequest(BaseModel):
    query:      str
    topic:      Optional[str] = None
    source:     Optional[str] = None
    rentang:    Optional[str] = None    # "", "7", "30", "custom"; without it the dates decide
    date_from:  Optional[str] = None    # YYYY-MM-DD
    date_to:    Optional[str] = None
    session_id: Optional[str] = None


def _shell_context(stats=None) -> dict:
    """SYS-315: Postgres/file-only workbench rail metadata (latest edition + portal freshness)."""
    if stats is None:
        try:
            stats = _get_site_stats().get()
        except Exception:  # noqa: BLE001 -- shell renders cleanly without stats
            stats = None
    latest_date = None
    try:
        latest_date = _get_newsletter_store().latest_edition_date()
    except Exception:  # noqa: BLE001 -- rail falls back to /edisi
        latest_date = None
    active = getattr(stats, "active_portals", None) if stats is not None else None
    total = getattr(stats, "total_portals", None) if stats is not None else None
    portals = getattr(stats, "portals", None) if stats is not None else None
    if active is None:
        active = portals
    if total is None:
        total = portals
    return {
        "latest_edition_date": latest_date,
        "active_portals": active,
        "total_portals": total,
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request, q: str = ""):
    def _load():
        stats = _get_site_stats().get()
        shell = _shell_context(stats)
        latest_edition = None
        try:
            store = _get_newsletter_store()
            if hasattr(store, "latest_edition_summary"):
                latest_edition = store.latest_edition_summary()
        except Exception:  # noqa: BLE001 -- home renders cleanly without edition preview
            latest_edition = None
        return stats, shell, latest_edition

    stats, shell, latest_edition = await run_in_threadpool(_load)
    today = date.today()
    return templates.TemplateResponse(request, "index.html", {
        "dateline": web_copy.tanggal_panjang(today),
        "hero_line": web_copy.hero_line(stats.articles, stats.portals, stats.updated_wib, today),
        "topics": [(t, web_copy.topic_name(t)) for t in web_filters.TOPIC_CHOICES],
        "portals": stats.portal_options,
        "prefill_q": q.strip()[:RAG_QUESTION_MAX_CHARS],
        "active_nav": "home",
        "shell": shell,
        "latest_edition": latest_edition,
        "latest_edition_is_today": bool(latest_edition)
        and latest_edition["iso_date"] == datetime.now(_WIB).date().isoformat(),
    })


@app.get("/sidik", response_class=HTMLResponse)
async def sidik(request: Request, url: str = ""):
    """SYS-368 / SYS-382: a pasted news link -> its event page, else similar headlines; a pasted headline ->
    similar headlines. SQL and word matching only; the link is never fetched and no model is called."""
    value = url.strip()
    candidates = svg_surfaces.link_candidates(value)
    words = set()
    if candidates is not None:
        words = similar_headlines.slug_words(value)
    elif (len(value) <= svg_surfaces.MAX_LINK_CHARS and "\x00" not in value and re.search(r"\s", value)):
        words = similar_headlines.content_words(value)
    headline = candidates is None and len(words) >= similar_headlines.MIN_WORDS

    def _load():
        found, seen, event_id, similar, match_ms = False, False, None, None, None
        if candidates is not None or headline:
            store = _get_svg_surface_store()
            if candidates is not None:
                found, event_id = store.lookup_link(candidates)
                if event_id is not None:
                    return found, seen, event_id, similar, match_ms, None
                seen = not found and store.seen_in_fast_feed(candidates)
            similar = []
            if len(words) >= similar_headlines.MIN_WORDS:
                index = store.headline_index()
                started = time.perf_counter()
                matches = index.match(words, "" if headline else similar_headlines.site_of(value))
                match_ms = (time.perf_counter() - started) * 1000
                similar = store.similar_views(matches)
        return found, seen, event_id, similar, match_ms, _shell_context()

    found, seen, event_id, similar, match_ms, shell = await run_in_threadpool(_load)
    if event_id is not None:
        return RedirectResponse(f"/peristiwa/{event_id}/spektrum", status_code=303)
    status_code, similar_heading = 200, web_copy.SIDIK_SIMILAR_OTHERS
    if headline:
        notice = web_copy.SIDIK_HEADLINE_NOTE if similar else web_copy.SIDIK_SIMILAR_NONE_HEADLINE
        similar_heading, similar = web_copy.SIDIK_SIMILAR_YOURS, similar or None
    elif candidates is None:
        notice, status_code = web_copy.SIDIK_INVALID, 400
    elif found:
        notice = web_copy.SIDIK_NOT_GROUPED
    elif seen:
        notice = web_copy.SIDIK_SEEN_FAST
    else:
        notice, status_code = web_copy.SIDIK_NOT_FOUND, 404
    response = templates.TemplateResponse(request, "sidik.html", {
        "value": value[:svg_surfaces.MAX_LINK_CHARS], "notice": notice, "similar": similar,
        "similar_heading": similar_heading, "active_nav": "home", "shell": shell,
    }, status_code=status_code)
    if match_ms is not None:
        response.headers["Server-Timing"] = f"sidik-match;dur={match_ms:.2f}"
    return response


@app.get("/entitas", response_class=HTMLResponse)
async def entitas_search(request: Request, q: str = "", jenis: str = "", tab: str = ""):
    """SYS-133 / SYS-244 / SYS-316 / SYS-367: entity search and 2-tab Postgres-only discovery.

    SYS-279: `jenis` PERSON/ORGANIZATION keeps that kind only; anything else shows both.
    SYS-316: `tab` selects `emiten` (Emiten IDX, default) or `makro` (Penggerak Makro 7H)."""
    query = q.strip()
    kind = jenis if jenis in entity_pages.PAGE_TYPES else ""
    active_tab = tab if tab in entity_pages.DISCOVERY_TABS else "emiten"
    if not query and active_tab == "emiten":
        kind = ""   # SYS-371: the issuer directory takes no kind; a Tokoh/Lembaga chip opens `makro`
    hx = bool(request.headers.get("HX-Request"))

    def _load():
        store = _get_entity_store()
        today = date.today()
        res, issuers, leaders = [], [], []
        if query:
            res = entity_pages.search(store, query, kind)
        elif active_tab == "makro":
            leaders = entity_pages.macro_leaders_7d(store, today, kind=kind)
        else:
            issuers = entity_pages.listed_issuers(store)
        return res, issuers, leaders, None if hx else _shell_context()

    results, issuers, leaders, shell = await run_in_threadpool(_load)
    ctx = {
        "q": query, "jenis": kind, "tab": active_tab,
        "results": results, "issuers": issuers, "leaders": leaders,
        "notice": None, "active_nav": "entitas", "hx": hx, "shell": shell,
    }
    if hx:
        return templates.TemplateResponse(request, "_entitas_results.html", ctx)
    return templates.TemplateResponse(request, "entitas_cari.html", ctx)


@app.get("/entitas/{entity_id}", response_class=HTMLResponse)
async def entitas_page(request: Request, entity_id: int):
    """SYS-133 (ADR-034) / SYS-244 / SYS-326: one person's or organisation's page across every portal; 404 for a location.
    SYS-390: an id that was merged away answers 302 to its survivor."""
    def _load():
        store = _get_entity_store()
        view = entity_pages.page(store, entity_id, date.today())
        radar = None
        if view is None:
            target = entity_pages.survivor(store, entity_id)
            if target is not None:
                return None, None, None, target
        else:
            try:
                radar = group_radar.entity_view(_get_group_radar_store(), entity_id)
            except Exception as exc:  # noqa: BLE001 -- entity page renders cleanly without precomputed radar
                logger.warning("Group radar unavailable for an entity page: %s", safe_log.describe(exc))
        return view, radar, _shell_context(), None

    view, radar, shell, target = await run_in_threadpool(_load)
    if target is not None:      # 302, not 301: an undo brings the old page back
        lang = request.query_params.get("lang")
        query = "" if lang is None else "?" + urlencode({"lang": lang})
        return RedirectResponse(f"/entitas/{target}{query}", status_code=302)
    if view is None:
        return templates.TemplateResponse(request, "entitas_cari.html", {
            "q": "", "jenis": "", "tab": "", "results": [], "issuers": [], "leaders": [],
            "notice": web_copy.ENTITY_NOT_FOUND,
            "active_nav": "entitas", "shell": shell}, status_code=404)
    ask_href = "/?" + urlencode({"q": web_copy.ENTITY_ASK_QUESTION.format(name=view.entity.name)})
    return templates.TemplateResponse(request, "entitas.html", {
        "page": view, "radar": radar, "ask_href": ask_href, "active_nav": "entitas", "shell": shell})


@app.get("/grup", response_class=HTMLResponse)
async def grup_index(request: Request):
    """SYS-326 (#687, ADR-042): Price-free Conglomerate Group Radar index; precomputed Postgres only."""
    def _load():
        return group_radar.index_view(_get_group_radar_store()), _shell_context()

    radar, shell = await run_in_threadpool(_load)
    return templates.TemplateResponse(request, "grup_index.html", {
        "radar": radar,
        "notice": None,
        "active_nav": "grup",
        "shell": shell,
    })


@app.get("/grup/{group_key}", response_class=HTMLResponse)
async def grup_detail(request: Request, group_key: str):
    """SYS-326 (#687, ADR-042): Price-free Conglomerate Group Radar detail; 404 if unknown."""
    def _load():
        detail = group_radar.detail_view(_get_group_radar_store(), group_key)
        shell = _shell_context()
        if detail is None:
            return None, group_radar.index_view(_get_group_radar_store()), shell
        return detail, None, shell

    detail, fallback_index, shell = await run_in_threadpool(_load)
    if detail is None:
        return templates.TemplateResponse(request, "grup_index.html", {
            "radar": fallback_index,
            "notice": web_copy.GRUP_NOT_FOUND,
            "active_nav": "grup",
            "shell": shell,
        }, status_code=404)
    return templates.TemplateResponse(request, "grup_detail.html", {
        "group": detail,
        "active_nav": "grup",
        "shell": shell,
    })


@app.get("/entitas/{entity_id}/inspector", response_class=HTMLResponse)
async def entitas_inspector(request: Request, entity_id: int):
    """SYS-315: Postgres-only live Entity/KSEI inspector fragment; 404 for unknown or LOCATION."""
    view = await run_in_threadpool(lambda: entity_pages.inspector(_get_entity_store(), entity_id, date.today()))
    if view is None:
        return HTMLResponse("", status_code=404)
    ask_href = "/?" + urlencode({"q": web_copy.ENTITY_ASK_QUESTION.format(name=view.entity.name)})
    return templates.TemplateResponse(request, "_entity_inspector.html", {
        "page": view, "ask_href": ask_href,
    })


@app.get("/api/omni", response_class=HTMLResponse)
async def api_omni(request: Request, q: str = ""):
    """SYS-315: Postgres-only Cmd+K omni-search for entities, IDX tickers, and Tanya Berita routing."""
    query = q.strip()[:RAG_QUESTION_MAX_CHARS]
    entities = await run_in_threadpool(lambda: entity_pages.omni_search(_get_entity_store(), query)) if query else []
    ask_href = "/?" + urlencode({"q": query}) if query else ""
    return templates.TemplateResponse(request, "_omni_results.html", {
        "q": query,
        "entities": entities,
        "ask_href": ask_href,
    })


@app.get("/entitas/{entity_id}/linimasa", response_class=HTMLResponse)
async def entitas_timeline(request: Request, entity_id: int,
                           before_date: Optional[str] = None, before_id: Optional[int] = None):
    """SYS-262 (ADR-036): keyset-paginated Linimasa fragment for /entitas/{id}."""
    cursor_date: Optional[date] = None
    if before_date:
        try:
            cursor_date = date.fromisoformat(before_date)
        except ValueError:
            return HTMLResponse("", status_code=400)
    if cursor_date is None and before_id is not None:
        return HTMLResponse("", status_code=400)

    def _load():
        store = _get_entity_store()
        entity = store.entity(entity_id)
        if entity is None or entity.entity_type not in entity_pages.PAGE_TYPES:
            return False, None
        return True, entity_pages.timeline_page(store, entity_id, before_date=cursor_date, before_id=before_id)

    exists, timeline = await run_in_threadpool(_load)
    if not exists:
        return HTMLResponse("", status_code=404)
    if timeline is None:
        return HTMLResponse("", status_code=200)
    return templates.TemplateResponse(request, "_entitas_timeline.html", {"timeline": timeline})


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico():
    return HTMLResponse("", status_code=204)


@app.get("/entitas/{entity_id}/peta-grup", response_class=HTMLResponse)
async def entitas_peta_grup(request: Request, entity_id: int):
    """SYS-341 (#707, ADR-054): Layered Ownership Pyramid SVG + HTMX fragment."""
    is_hx = request.headers.get("hx-request") == "true"

    def _load():
        view = _get_svg_surface_store().load_ownership_pyramid(entity_id)
        shell = None if is_hx else _shell_context()
        return view, shell

    view, shell = await run_in_threadpool(_load)
    if view is None:
        return HTMLResponse("", status_code=404)
    tpl = "_svg_peta_grup.html" if is_hx else "svg_peta_grup.html"
    return templates.TemplateResponse(request, tpl, {"view": view, "active_nav": "grup", "shell": shell})


@app.get("/entitas/{entity_id}/alur", response_class=HTMLResponse)
async def entitas_alur(request: Request, entity_id: int):
    """SYS-341 (#707, ADR-054): Story Arc Swimlane DAG SVG + HTMX fragment."""
    is_hx = request.headers.get("hx-request") == "true"

    def _load():
        view = _get_svg_surface_store().load_story_arc_dag(entity_id)
        shell = None if is_hx else _shell_context()
        return view, shell

    view, shell = await run_in_threadpool(_load)
    if view is None:
        return HTMLResponse("", status_code=404)
    tpl = "_svg_alur.html" if is_hx else "svg_alur.html"
    return templates.TemplateResponse(request, tpl, {"view": view, "active_nav": "entitas", "shell": shell})


@app.get("/peristiwa/{event_id}/spektrum", response_class=HTMLResponse)
async def peristiwa_spektrum(request: Request, event_id: int):
    """SYS-341 (#707, ADR-054): Publication Cascade Gantt SVG + HTMX fragment."""
    is_hx = request.headers.get("hx-request") == "true"

    def _load():
        view = _get_svg_surface_store().load_event_spectrum(event_id)
        shell = None if is_hx else _shell_context()
        return view, shell

    view, shell = await run_in_threadpool(_load)
    if view is None:
        return HTMLResponse("", status_code=404)
    tpl = "_svg_spektrum.html" if is_hx else "svg_spektrum.html"
    return templates.TemplateResponse(request, tpl, {"view": view, "active_nav": "entitas", "shell": shell})


@app.get("/peristiwa/{event_id}/inspector", response_class=HTMLResponse)
async def peristiwa_inspector(request: Request, event_id: int):
    """SYS-341 (#707): Lightweight event inspector fragment for #context-inspector."""
    detail = await run_in_threadpool(lambda: _get_svg_surface_store().load_event_inspector(event_id))
    if detail is None:
        return HTMLResponse("", status_code=404)
    return templates.TemplateResponse(request, "_svg_detail_inspector.html", {"detail": detail})


@app.get("/media/{source}/inspector", response_class=HTMLResponse)
async def media_inspector(request: Request, source: str):
    """SYS-341 (#707): Lightweight portal inspector fragment for #context-inspector."""
    detail = await run_in_threadpool(lambda: _get_svg_surface_store().load_media_inspector(source))
    if detail is None:
        return HTMLResponse("", status_code=404)
    return templates.TemplateResponse(request, "_svg_detail_inspector.html", {"detail": detail})


# ── /jaringan: the Canvas explorer of the general entity network (SYS-346, #719, ADR-055) ──────────────────────

def _csv_ints(text: str) -> list:
    return [int(x) for x in text.split(",") if x.strip().lstrip("-").isdigit()]


async def _jaringan_json(call, *args, **kwargs):
    """The JSON APIs: 200 with the payload, or 503 with the (translated) error when Postgres cannot answer."""
    try:
        return JSONResponse(await run_in_threadpool(call, *args, **kwargs))
    except Exception as exc:  # noqa: BLE001
        logger.warning("jaringan api failed: %s", safe_log.describe(exc))
        return JSONResponse({"error": web_copy.JARINGAN_ERROR, "lang": i18n.current_lang()}, status_code=503)


_JARINGAN_STATIC = Path(__file__).parent / "static"
_asset_hashes: dict = {}


def _asset_hash(name: str) -> str:
    """SYS-356: 12 hex of a static file for `?v=`. The 3D bundle uses the sha256 its build file records."""
    path = _JARINGAN_STATIC / name
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return ""
    held = _asset_hashes.get(name)
    if held and held[0] == mtime:
        return held[1]
    digest = ""
    if name == "jaringan3d.js":
        try:
            built = json.loads((_JARINGAN_STATIC / "jaringan3d.build.json").read_text(encoding="utf-8"))
            digest = built["outputs"]["newscrawler/web/static/jaringan3d.js"]
        except (OSError, ValueError, KeyError):
            digest = ""
    if not digest:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    _asset_hashes[name] = (mtime, digest[:12])
    return digest[:12]


def _jaringan_3d_on() -> bool:
    """SYS-356: JARINGAN_3D=0 (also false/off/no) serves the SYS-346 page unchanged."""
    return os.environ.get("JARINGAN_3D", "1").strip().lower() not in {"0", "false", "off", "no"}


@app.get("/jaringan", response_class=HTMLResponse)
async def jaringan_page(request: Request, a: str = "", z: str = "", w: str = "", n: str = "", x: str = "",
                        l: str = "", c: str = "", m: str = "", hop: str = ""):
    a, z = (int(v) if v.strip().isdigit() else None for v in (a, z))     # a stray ?a= is no prefill, not a 422
    window = w if w in jaringan.WINDOW_NAMES else jaringan.DEFAULT_WINDOW
    three_d = _jaringan_3d_on()
    state = {
        "n": max(1, min(_int_or(n, 150), 2000)),
        "x": ",".join(str(v) for v in dict.fromkeys(_csv_ints(x)) if v > 0)[:200],
        "layer": l if l in ("all", "own", "news") else "all",
        "color": c if c in ("type", "cluster") else "type",
        "view": "2d" if m == "2d" else "3d",
        "hop": max(0, _int_or(hop, 0)),
    }
    state["x"] = ",".join(state["x"].split(",")[:8]).strip(",")

    def _load():
        picked = [i for i in (a, z) if i is not None]
        try:
            names = _get_jaringan_service().names(picked) if picked else {}
        except Exception:  # noqa: BLE001 -- the page still renders; the omnibox just starts empty
            names = {}
        try:
            ksei_day = _get_jaringan_service().ksei_as_of() if three_d else ""
        except Exception:  # noqa: BLE001 -- no date is no sentence about a date
            ksei_day = ""
        return names, ksei_day, _shell_context()

    names, ksei_day, shell = await run_in_threadpool(_load)
    name_a, name_z = (names.get(v, "") if v is not None else "" for v in (a, z))
    og = {}
    if three_d:
        c_ = web_copy
        if name_a and name_z:
            og = {"title": c_.JARINGAN_OG_TITLE.format(a=name_a, z=name_z),
                  "desc": c_.JARINGAN_OG_DESC.format(a=name_a, z=name_z, date=ksei_day)}
        elif name_a:
            og = {"title": c_.JARINGAN_OG_TITLE_ONE.format(a=name_a),
                  "desc": c_.JARINGAN_OG_DESC_ONE.format(a=name_a, date=ksei_day)}
        else:
            og = {"title": c_.JARINGAN_TITLE, "desc": c_.JARINGAN_OG_DESC_NONE.format(date=ksei_day)}
        if not ksei_day:                       # no snapshot, no date: the sentence is dropped, never printed with a hole
            og["desc"] = c_.JARINGAN_SUB
    return templates.TemplateResponse(request, "jaringan.html", {
        "window": window,
        "windows": [(nm, web_copy.jaringan_window_label(nm)) for nm in jaringan.WINDOW_NAMES],
        "pick_a": (a, name_a) if a is not None and name_a else None,
        "pick_z": (z, name_z) if z is not None and name_z else None,
        "active_nav": "jaringan",
        "shell": shell,
        "three_d": three_d,
        "state": state,
        "og": og,
        "bundle_hash": _asset_hash("jaringan3d.js"),
        "page_hash": _asset_hash("jaringan3d_page.js"),
    })


@app.get("/api/jaringan/slice")
async def jaringan_slice(w: str = "", limit: int = jaringan.DEFAULT_LIMIT, cluster: Optional[int] = None,
                         types: str = "POL"):
    return await _jaringan_json(lambda: _get_jaringan_service().slice(
        w, limit=limit, cluster=cluster, types=types, lang=i18n.current_lang()))


@app.get("/api/jaringan/path")
async def jaringan_path(a: int, z: int, w: str = ""):
    return await _jaringan_json(lambda: _get_jaringan_service().path(a, z, w, lang=i18n.current_lang()))


@app.get("/api/jaringan/expand")
async def jaringan_expand(entity_id: int, w: str = "", exclude: str = ""):
    return await _jaringan_json(lambda: _get_jaringan_service().expand(
        entity_id, w, exclude=_csv_ints(exclude), lang=i18n.current_lang()))


@app.get("/api/jaringan/entities")
async def jaringan_entities(q: str = ""):
    return await _jaringan_json(lambda: _get_jaringan_service().entities(q, lang=i18n.current_lang()))


def _int_or(text: str, default=None):
    text = (text or "").strip()
    return int(text) if text.lstrip("-").isdigit() else default


@app.get("/api/jaringan/ego")
async def jaringan_ego(a: str = "", n: str = "", x: str = "", w: str = ""):
    """SYS-354 (#728): one graph around one entity (KSEI ownership plus strict-proven news links); no `a` = a default."""
    return await _jaringan_json(lambda: _get_jaringan_service().ego(
        _int_or(a), n=_int_or(n, 150), x=_csv_ints(x), window=w, lang=i18n.current_lang()))


@app.get("/api/jaringan/proof")
async def jaringan_proof(a: int, b: int, w: str = ""):
    """SYS-354 (#728): the proof card of one link, fetched when the link is tapped."""
    return await _jaringan_json(lambda: _get_jaringan_service().proof(a, b, w, lang=i18n.current_lang()))


@app.get("/edisi", response_class=HTMLResponse)
async def edisi_archive(request: Request):
    """SYS-312 (#667): Daily edition archive; Postgres/file only, never loads MiniLM/Qdrant."""
    def _load():
        editions = _get_newsletter_store().list_editions()
        shell = _shell_context()
        if editions and not shell["latest_edition_date"]:
            shell["latest_edition_date"] = editions[0].iso_date
        return editions, shell

    editions, shell = await run_in_threadpool(_load)
    return templates.TemplateResponse(request, "edisi_arsip.html", {
        "editions": editions,
        "edition_groups": newsletter_pages.group_editions_by_month(editions),
        "notice": None,
        "active_nav": "edisi",
        "rail_section": "archive",
        "shell": shell,
    })


@app.get("/edisi/{digest_date}", response_class=HTMLResponse)
async def edisi_detail(request: Request, digest_date: str):
    """SYS-312 (#667): Daily edition reader; 400 on malformed date, 404 on missing date."""
    parsed = newsletter_pages.parse_digest_date(digest_date)
    if parsed is None:
        editions, shell = await run_in_threadpool(lambda: (_get_newsletter_store().list_editions(), _shell_context()))
        return templates.TemplateResponse(request, "edisi_arsip.html", {
            "editions": editions,
            "edition_groups": newsletter_pages.group_editions_by_month(editions),
            "notice": web_copy.EDISI_INVALID_DATE,
            "active_nav": "edisi",
            "rail_section": "archive",
            "shell": shell,
        }, status_code=400)

    edition, shell = await run_in_threadpool(lambda: (_get_newsletter_store().load_edition(parsed), _shell_context()))
    if edition is None:
        editions = await run_in_threadpool(lambda: _get_newsletter_store().list_editions())
        return templates.TemplateResponse(request, "edisi_arsip.html", {
            "editions": editions,
            "edition_groups": newsletter_pages.group_editions_by_month(editions),
            "notice": web_copy.EDISI_NOT_FOUND,
            "active_nav": "edisi",
            "rail_section": "archive",
            "shell": shell,
        }, status_code=404)

    return templates.TemplateResponse(request, "edisi.html", {
        "edition": edition,
        "dateline": edition.dateline,
        "active_nav": "edisi",
        "rail_section": "today" if shell.get("latest_edition_date") == parsed.isoformat() else "archive",
        "shell": shell,
    })


@app.post("/api/edisi/{digest_date}/poll", response_class=HTMLResponse)
async def api_edisi_poll(request: Request, digest_date: str, option_key: str = Form("")):
    """SYS-312 (#667): Record an aggregate poll vote (no PII) and return the HTMX partial."""
    parsed = newsletter_pages.parse_digest_date(digest_date)
    if parsed is None:
        return HTMLResponse("", status_code=400)

    def _vote():
        store = _get_newsletter_store()
        poll_cfg = store.load_poll_config(parsed)
        if poll_cfg is None:
            return 404, None
        question, options = poll_cfg
        valid_keys = {k for k, _ in options}
        cleaned = option_key.strip()
        if not cleaned or cleaned not in valid_keys:
            return 400, None
        counts = store.record_poll_vote(parsed, cleaned)
        return 200, newsletter_pages.build_poll_view(
            parsed.isoformat(), question, options, counts, voted_key=cleaned
        )

    status_code, poll_view = await run_in_threadpool(_vote)
    if status_code != 200 or poll_view is None:
        return HTMLResponse("", status_code=status_code)
    return templates.TemplateResponse(request, "_edisi_poll.html", {"poll": poll_view})


@app.post("/api/query/form", response_class=HTMLResponse)
async def api_query_form(
    request: Request,
    query:      str = Form(""),
    topic:      str = Form(""),
    source:     str = Form(""),
    rentang:    str = Form(""),
    date_from:  str = Form(""),
    date_to:    str = Form(""),
    session_id: str = Form(""),
):
    """Step one of a turn (ADR-005): find the articles and render the question with its
    sources; the answer placeholder then asks /api/answer/{turn_id}. The search box sends
    no session id, so it always starts a new conversation; the follow-up form sends one
    (SYS-97), and the follow-up is retrieved with the conversation's questions (SYS-104)."""
    question = query.strip()
    filters = web_filters.parse(topic, source, rentang, date_from, date_to)
    context = {"question": question, "filters": filters, "cards": [], "result": None,
               "notice": _question_notice(query), "session_id": session_id or None, "turn_id": "notice"}
    if context["notice"] is None:
        sid = session_id or _sessions.new_session_id()
        hits = await run_in_threadpool(_retrieve, question, filters, _sessions.get_questions(session_id))
        _sessions.record_question(sid, question)
        turn = _turns.put(question, sid, hits)
        context.update(session_id=sid, turn_id=turn.turn_id, cards=[card(h["n"], h) for h in hits])
    return templates.TemplateResponse(request, "_turn.html", context)


@app.post("/api/answer/{turn_id}", response_class=HTMLResponse)
async def api_answer(request: Request, turn_id: str):
    """Step two: the answer of a retrieved turn. A failed answer keeps the turn for
    "Coba lagi"; a final one (ok / unavailable / no_hits) releases it. Only an ok answer
    enters the conversation's history."""
    turn = _turns.get(turn_id)
    if turn is None:
        result = AnswerResult("expired")
    else:
        history = _sessions.get_history(turn.session_id)
        result = await run_in_threadpool(_answer, turn.question, turn.hits, history)
        if result.status != FAILED:
            _turns.done(turn_id)
        if result.status == OK:
            _sessions.update(turn.session_id, turn.question, result.text)
    return templates.TemplateResponse(request, "_answer.html", {"result": result, "turn_id": turn_id})


@app.post("/api/query")
async def api_query(body: QueryRequest):
    """The JSON API: retrieval and answer in one call."""
    notice = _question_notice(body.query)
    if notice is not None:
        return JSONResponse(status_code=422, content={"error": notice})
    session_id = body.session_id or _sessions.new_session_id()
    history = _sessions.get_history(session_id)
    thread = _sessions.get_questions(session_id)
    filters = web_filters.parse(body.topic, body.source, body.rentang, body.date_from, body.date_to)
    # DBT-15 (#50): blocking work (the dense search, the encoder, psycopg2, the model's HTTP call) runs
    # in the threadpool, never on the event loop that also serves /api/health.
    result = await run_in_threadpool(_run_query, question=body.query.strip(), session_history=history,
                                     filters=filters, thread=thread)
    _sessions.record_question(session_id, body.query.strip())
    if result["answer_status"] == OK:
        _sessions.update(session_id, body.query.strip(), result["answer"])
    result["session_id"] = session_id
    return JSONResponse(content=result)


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots_txt():
    """SYS-348: crawlers stay off the JSON API and the entity inspector fragments."""
    return PlainTextResponse("User-agent: *\nDisallow: /api/\nDisallow: /entitas/*/inspector\n")


@app.get("/api/health")
async def api_health():
    # OPS-14: the payload is Postgres + file I/O. Run it in the threadpool so a
    # poller hitting this endpoint never stalls the event loop that serves
    # /api/query (the handler is async; sync work here would block everything).
    # DBT-15 (#50) covers the same problem for the other routes.
    payload = await run_in_threadpool(_health_payload)
    # SYS-362: exception text is for the log. The caller learns that it failed, and which metrics.
    if "error" in payload:
        payload["error"] = "health check failed"
    if "errors" in payload:
        payload["errors"] = sorted(payload["errors"])
    # OPS-06: a monitor keyed on the HTTP code has to see the failure too, not
    # only one keyed on the body.
    status_code = 200 if payload.get("status") == "ok" else 503
    return JSONResponse(content=jsonable_encoder(payload), status_code=status_code)


def _health_payload() -> dict:
    """OPS-06 (#54): a failed stats query must not read as a healthy zero.

    `get_stats` never raised -- it returned `{}` (now `None` per metric), so every
    `.get(key, 0)` below resolved to its default and the endpoint answered
    `{"status": "ok", "articles_indexed": 0, ...}` with HTTP 200 while the
    database was unreachable or a table was missing. The `degraded` branch was
    unreachable for the failure it was written for. It now reports which metrics
    failed, and the caller turns that into a non-200."""
    try:
        dense_backend.backend()   # SYS-304: a retired or mistyped RAG_DENSE_BACKEND is a 503, never `dense: ok`
        stats = _get_stats_ds().get_stats()
        errors = stats.get(SQLAlchemyNewsletterDataSource.ERRORS_KEY) or {}
        payload = {
            "status":           "degraded" if errors else "ok",
            "articles_indexed": stats.get("total_articles"),
            "chunks_indexed":   stats.get("total_chunks"),
            "last_crawl":       stats.get("last_crawl"),
            "digests_generated": stats.get("digests_generated"),
            "public_safe":      public_safe.is_public_safe(),
        }
        # SYS-303: what this process searches (SYS-304: `dense_points` replaces OPS-04's `faiss_docs`; a gap
        # between it and chunks_indexed is what `check_store_consistency.py --qdrant` reports). A dense
        # outage is not a "degraded" 503: the page still answers from the keyword search.
        payload.update(_dense_health())
        if errors:
            # Named per metric: "which number is missing" is the operator's first
            # question, and it distinguishes one absent table from a dead DB.
            payload["errors"] = errors
        return payload
    except Exception as e:
        logger.warning(f"Health check failed: {safe_log.describe(e)}\n{safe_log.frames(e)}")
        return {"status": "degraded", "error": f"{type(e).__name__}: {e}", "public_safe": public_safe.is_public_safe()}


def _dense_health() -> dict:
    """{"dense": "ok"|"unavailable"|"encoder_mismatch", "dense_points": {"NEWS_L1": n|None, ...}}.
    Never raises; needs no embedding model."""
    points = {"NEWS_L1": None, "NEWS_L2": None}
    try:
        repo = _get_dense_repo()
        state = repo.health()
    except Exception as e:  # noqa: BLE001 -- reported as the store's state
        logger.warning(f"Dense health failed: {safe_log.describe(e)}")
        return {"dense": HEALTH_UNAVAILABLE, "dense_points": points}
    for name, level in (("NEWS_L1", 1), ("NEWS_L2", 2)):
        try:
            points[name] = repo.count(level)
        except Exception as e:  # noqa: BLE001 -- that level's count stays None
            logger.warning(f"Could not count {name} in Qdrant: {safe_log.describe(e)}")
    return {"dense": state, "dense_points": points}


@app.get("/api/stats")
async def api_stats():
    # DBT-15 (#50): get_stats() is a blocking Postgres call (and, on the
    # first request, blocking SQLAlchemyClient/SQLAlchemyNewsletterDataSource
    # construction) -- off the event loop, same as /api/health (OPS-14).
    return await run_in_threadpool(_stats_payload)


def _stats_payload() -> dict:
    try:
        return _get_stats_ds().get_stats()
    except Exception as e:
        return {"error": str(e)}
