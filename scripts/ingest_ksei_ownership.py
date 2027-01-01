#!/usr/bin/env python3
"""
SYS-121 (#298, ADR-009): load one month of KSEI's > 1% holder file into entity_relations (source 'ksei',
relation 'shareholder_of', subject = holder, object = issuer), as the ownership backbone of owner groups.

The file is read and its layout checked before the database is opened (core/ksei_ownership.py). The issuer is
the entity of its SHARE_CODE, which must be in listed_companies; the holder is resolved like an extracted name
(an alias of its type, else the listed company its name earns, else the organisation of the same normalise_org
name, which takes the ticker if it has none, ADR-058), and a
holder nobody knows becomes a new entity (PERSON when the file says Individual). holder_kind is custodian,
controller, affiliate or holder (core.ksei_ownership.holder_kind). Rows are upserted by (subject, object, as_of)
and a stored pair of that as_of the file no longer gives is removed, so loading a month again changes no row
count and leaves no row under a holder that now resolves elsewhere. One file is one transaction.

Usage:
    python scripts/ingest_ksei_ownership.py data/ksei/<file>.xlsx              # dry run: the report, nothing written
    python scripts/ingest_ksei_ownership.py data/ksei/<file>.xlsx --apply
    python scripts/ingest_ksei_ownership.py <file> --as-of 2026-10-30 --apply  # instead of the file's DATE

Exit codes: 0 ok, 1 the listed-company anchor is empty (load it with scripts/load_listed_companies.py).
"""
import argparse
import logging
import os
import sys
from collections import Counter, defaultdict
from datetime import date
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from sqlalchemy import text  # noqa: E402

from newscrawler.core.entity_normalizer import EntityNormalizer  # noqa: E402
from newscrawler.core.entity_resolution import (AnchorIndex, find_organisation, normalise_org,  # noqa: E402
                                               resolve)
from newscrawler.core.ksei_ownership import (Holding, KseiLayoutError, compact_anchors, holder_kind,  # noqa: E402
                                            holder_ticker, read_holdings)
from newscrawler.infrastructure.datasource.dataflow.model.entity_model import EntityModel  # noqa: E402
from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (  # noqa: E402
    SQLAlchemyKnowledgeDataSource)
from newscrawler.infrastructure.network.clients.sqlalchemy_client import SQLAlchemyClient  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logger = logging.getLogger("ingest_ksei_ownership")

TOP_HOLDERS = 50
UPSERT = text(
    "INSERT INTO entity_relations (subject_id, object_id, relation_type, source, stake_pct, as_of, holder_kind) "
    "VALUES (:s, :o, 'shareholder_of', 'ksei', :p, :d, :k) "
    "ON CONFLICT (subject_id, object_id, as_of) WHERE source = 'ksei' "
    "DO UPDATE SET stake_pct = EXCLUDED.stake_pct, holder_kind = EXCLUDED.holder_kind")
STORED = text("SELECT subject_id, object_id FROM entity_relations WHERE source = 'ksei' AND as_of = :d")
DELETE = text("DELETE FROM entity_relations WHERE source = 'ksei' AND subject_id = :s AND object_id = :o "
              "AND as_of = :d")


class _Resolver:
    """Entity ids for issuers and holders, from what the store already has; `create` adds the missing ones."""

    def __init__(self, ds: SQLAlchemyKnowledgeDataSource, session, legal_names: Dict[str, str]):
        self.ds, self.session, self.legal_names = ds, session, legal_names
        self.normalizer = EntityNormalizer()
        self.aliases = ds.load_alias_map()
        self.anchors = AnchorIndex(ds.load_listed_anchors())
        self.compact = compact_anchors(self.anchors)
        self.tickers = ds.load_ticker_entities()
        self.orgs: Dict[str, int] = {}
        for entity_id, name in ds.load_organization_names():    # most mentioned first
            self._remember(name, entity_id)
        self.created = 0

    def _upsert(self, name: str, entity_type: str, ticker: Optional[str] = None) -> int:
        self.created += 1
        return self.ds.upsert_entity(EntityModel(name=name, normalized_name=self.normalizer.normalize(name),
                                                 entity_type=entity_type, ticker=ticker), session=self.session)

    def _remember(self, name: str, entity_id: int) -> None:
        key = normalise_org(name)
        if key:
            self.orgs.setdefault(key, entity_id)

    def _find(self, ticker: Optional[str], tier: int, name: str) -> Optional[int]:
        return find_organisation(ticker, tier, normalise_org(name), self.tickers, self.orgs,
                                 lambda e, t: self.ds.attach_ticker(e, t, session=self.session))

    def issuer(self, ticker: str, create: bool) -> Optional[int]:
        if ticker not in self.tickers and create:
            name = self.legal_names[ticker]
            entity_id = self._find(ticker, 1, name)
            if entity_id is None:
                entity_id = self.tickers[ticker] = self._upsert(name, "ORGANIZATION", ticker)
                self._remember(name, entity_id)
            return entity_id
        return self.tickers.get(ticker)

    def holder(self, h: Holding, create: bool) -> Optional[int]:
        entity_type = "PERSON" if h.classification == "Individual" else "ORGANIZATION"
        alias = (entity_type, self.normalizer.normalize(h.holder))
        entity_id = self.aliases.get(alias)
        if entity_id is None and entity_type == "ORGANIZATION":
            ticker = holder_ticker(h.holder, self.anchors, self.compact)
            # A name `holder_ticker` reads only with its spaces ignored is the company itself (tier 1).
            tier = 2 if ticker and resolve(h.holder, None, self.anchors).tier == 2 else 1
            entity_id = self._find(ticker, tier, h.holder)
            if entity_id is None and ticker and tier == 1:
                entity_id = self.issuer(ticker, create)
        if entity_id is None and create:
            entity_id = self._upsert(h.holder, entity_type)
            self.aliases[alias] = entity_id
            if entity_type == "ORGANIZATION":
                self._remember(h.holder, entity_id)
        return entity_id


def report(holdings: List[Holding], kinds: Dict[str, str], listed: set, as_of: date) -> None:
    kept = [h for h in holdings if h.ticker in listed]
    issuers = defaultdict(set)
    for h in kept:
        issuers[h.holder].add(h.ticker)
    print("as_of %s: %d rows, %d issuers (%d rows of %d issuers not in listed_companies)" % (
        as_of, len(holdings), len({h.ticker for h in kept}), len(holdings) - len(kept),
        len({h.ticker for h in holdings} - listed)))
    print("rows per holder_kind: %s" % dict(Counter(kinds[h.holder + "\0" + (h.flag or "")] for h in kept)))
    print("top %d holders by issuer count:" % TOP_HOLDERS)
    print("issuers  kind        holder")
    for name, tickers in sorted(issuers.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:TOP_HOLDERS]:
        flags = {h.flag for h in kept if h.holder == name}
        print("%7d  %-10s  %s" % (len(tickers), "/".join(sorted({holder_kind(name, f) for f in flags})), name))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", help="the KSEI > 1% holder file (.xlsx)")
    parser.add_argument("--as-of", type=date.fromisoformat, help="the month's date (default: the file's DATE)")
    parser.add_argument("--apply", action="store_true", help="Write the rows (default: report only)")
    args = parser.parse_args(argv)

    holdings = read_holdings(args.file)       # the layout check, before any connection
    dates = {h.as_of for h in holdings}
    if args.as_of is None and len(dates) != 1:
        raise KseiLayoutError(f"the file has {len(dates)} DATE values; pass --as-of")
    as_of = args.as_of or dates.pop()
    kinds = {h.holder + "\0" + (h.flag or ""): holder_kind(h.holder, h.flag) for h in holdings}

    client = SQLAlchemyClient()
    ds = SQLAlchemyKnowledgeDataSource(client)
    with client.get_session() as session:
        legal_names = {r.ticker: r.legal_name for r in session.execute(
            text("SELECT ticker, legal_name FROM listed_companies"))}
        if not legal_names:
            logger.error("listed_companies is empty: load it with scripts/load_listed_companies.py")
            return 1
        report(holdings, kinds, set(legal_names), as_of)
        if not args.apply:
            return 0
        resolver = _Resolver(ds, session, legal_names)
        pairs: Dict[Tuple[int, int], Tuple[float, str]] = {}
        self_held = 0
        for h in holdings:
            if h.ticker not in legal_names:
                continue
            issuer, holder = resolver.issuer(h.ticker, True), resolver.holder(h, True)
            if holder == issuer:            # the issuer's own shares (treasury)
                self_held += 1
                continue
            stake, kind = pairs.get((holder, issuer), (0.0, None))
            # Two names of one entity on the same issuer: the stakes add up, the larger one's kind stays.
            pairs[(holder, issuer)] = (stake + h.stake_pct,
                                       kinds[h.holder + "\0" + (h.flag or "")] if h.stake_pct > stake else kind)
        # The month's file is the month: a stored pair it no longer gives (its holder now resolves to another
        # entity, SYS-219) is removed, so a re-load leaves no row behind under the old holder.
        stale = [(s, o) for s, o in session.execute(STORED, {"d": as_of}) if (s, o) not in pairs]
        for s, o in stale:
            session.execute(DELETE, {"s": s, "o": o, "d": as_of})
        for (holder, issuer), (stake, kind) in pairs.items():
            session.execute(UPSERT, {"s": holder, "o": issuer, "p": round(stake, 4), "d": as_of, "k": kind})
        session.commit()
    print("as_of %s: %d relation(s) upserted, %d stale relation(s) removed, %d entit(y/ies) upserted, "
          "%d self-held row(s) skipped" % (as_of, len(pairs), len(stale), resolver.created, self_held))
    return 0


if __name__ == "__main__":
    sys.exit(main())
