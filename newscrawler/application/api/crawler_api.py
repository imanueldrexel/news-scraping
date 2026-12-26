import logging
from datetime import date, timedelta
from typing import List

from newscrawler.core.crawler_dict_list import CRAWLER_DICT
from newscrawler.domain.dtos.dataflow.news_information_dto import NewsInformationDTO
from newscrawler.domain.services.crawler_service import CrawlerService

logging.basicConfig()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# SYS-21: crawl_website dispatched on a free-form string with no exhaustive
# else/validation, so a typo'd CRAWL_TASK or a missing "task" key ran the whole
# website list, called no service method, wrote no crawl_log row, raised nothing,
# and exited 0 -- indistinguishable from a healthy run everywhere we look.
VALID_TASKS = ("sitemap", "full_text", "all", "extract_knowledge", "extract_links", "newsletter")
# These ignore website_name entirely (process everything pending across all
# sources), so an empty/absent website list is expected for them, not an error.
WEBSITE_AGNOSTIC_TASKS = ("extract_knowledge", "extract_links", "newsletter")
# The tasks that write articles and chunks (crawl_newsdetails). The name is from when they wrote FAISS
# (SYS-304 stopped that: they queue chunks for the Qdrant reconciler); it stays for its importers.
FAISS_WRITING_TASKS = ("full_text", "all")


def default_newsletter_date() -> date:
    """OPS-38: the previous full day (local time, WIB on the production machine)."""
    return date.today() - timedelta(days=1)


class CrawlerAPI:
    def __init__(self, crawler_service: CrawlerService):
        self.crawler_service = crawler_service

    def crawl_website(self, website_name: str, task: str, target_date=None, deadline=None):
        """`deadline` (SYS-139): a time.monotonic() value; the full-text crawl starts no batch that
        would end after it. None (every caller but the scheduled crawl's worker): no soft limit."""
        if task == "sitemap":
            self.crawler_service.crawl_sitemaps(website_name=website_name)
        elif task == "full_text":
            self.crawler_service.crawl_newsdetails(website_name=website_name, deadline=deadline)
        elif task == "all":
            self.crawler_service.crawl_sitemaps(website_name=website_name)
            # SYS-07: don't hand crawl_sitemaps' own return value to crawl_newsdetails
            # as specific_sitemaps -- that list is every sitemap the site currently
            # lists (existing rows included, since save_sitemaps' dedup returns their
            # ids too), so it bypassed load_all_sitemaps' "no articles row yet AND
            # cooldown elapsed" filter entirely and re-fetched every URL a site lists
            # on every single run (no articles row -> duplicate row every time,
            # since articles has no per-sitemap uniqueness before DBT-07, and even
            # after it, wasted full-text fetches forever). Passing no specific_sitemaps
            # makes crawl_newsdetails load from the DB instead, which gives the
            # cooldown + no-article filter + 1,000-row limit for free.
            self.crawler_service.crawl_newsdetails(website_name=website_name, deadline=deadline)
        elif task == "extract_knowledge":
            # website-agnostic: processes all pending articles across all sources
            self.crawler_service.extract_knowledge()
        elif task == "extract_links":
            # website-agnostic (SYS-122): links between the entities of extracted articles
            self.crawler_service.extract_links()
        elif task == "newsletter":
            # website-agnostic. OPS-38: the digest of a finished day -- the one asked
            # for, else yesterday. Today's would be a partial day.
            self.crawler_service.generate_newsletter(target_date or default_newsletter_date())
        else:
            # Backstop: crawl_websites_in_batch already validates task up front, but
            # this method can be called directly too, and a silent no-op here is
            # exactly the SYS-21 bug -- fail loudly instead.
            raise ValueError(f"Unknown task {task!r}; must be one of {VALID_TASKS}")

    def crawl_websites_in_batch(self, website_names: List[str], task: str, target_date=None):
        if task not in VALID_TASKS:
            raise ValueError(f"Unknown task {task!r}; must be one of {VALID_TASKS}")
        if target_date is not None and task != "newsletter":
            raise ValueError(f"a date only applies to task 'newsletter', not {task!r}")

        if task not in WEBSITE_AGNOSTIC_TASKS:
            # SYS-30: the third silent input after SYS-21's two. lambda_handler maps
            # an absent "website" key to [] because the agnostic tasks need none, so
            # process_event({"task": "all"}) reached here with nothing to crawl,
            # called no service method, logged "ok=0 failed=0" and exited 0.
            if not website_names:
                raise ValueError(
                    f"task {task!r} needs at least one website "
                    f"(only {WEBSITE_AGNOSTIC_TASKS} run without one)"
                )
            # Validate every name before any work starts -- a batch that's already
            # crawled 3 sites shouldn't discover the 4th name was a typo only when
            # it crashes crawl_sitemaps with an AttributeError on None.
            unknown = [w for w in website_names if w not in CRAWLER_DICT]
            if unknown:
                raise ValueError(f"Unknown website name(s): {', '.join(unknown)}")

        if task in WEBSITE_AGNOSTIC_TASKS:
            logger.info(f"Running task '{task}' (website-agnostic)...")
            self.crawl_website(website_name="", task=task, target_date=target_date)
            return

        # One source must not take the rest of the run down with it (SYS-12). The
        # service layer already records each failure in crawl_log and re-raises; here
        # we isolate per source, keep going, and surface a single error at the end.
        succeeded, failed = [], {}
        for website_name in website_names:
            logger.info(f"Start scraping data for {website_name}...")
            try:
                self.crawl_website(website_name=website_name, task=task)
                succeeded.append(website_name)
            except Exception as e:
                failed[website_name] = f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"
                logger.error(f"{website_name} failed ({task}): {failed[website_name]}", exc_info=True)

        logger.info(
            f"Batch '{task}' finished: ok={len(succeeded)} failed={len(failed)}"
            + (f" | failed: {', '.join(f'{w} ({m})' for w, m in failed.items())}" if failed else "")
        )
        if failed:
            raise RuntimeError(
                f"{len(failed)} of {len(website_names)} sources failed: {', '.join(failed)}"
            )
