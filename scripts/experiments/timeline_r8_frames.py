"""SYS-255 (#542): ADR-036 kill test E1 -- per-article event frames on SYS-254's 100 sampled moments.

SYS-254's winner arm (`central_strict_edge_c007`) FAILS purity (87/100): in 11 of its 13 mixed moments the judges
name a conflicting date, number, actor/branch or decision. E1 asks whether a code-compared event frame would have
split them: one LLM call per article extracts {actor, action, event_date, date_kind, key_numbers, is_roundup}, and
`frame_conflict` compares two frames slot by slot (a slot missing on either side never conflicts). A moment is
frame-split when any two of its members conflict.

KEEP when >= 9 of the 13 mixed moments are frame-split and <= 15 of the 87 pure ones are; else KILL.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r8_frames.py --dev

The winner arm is re-formed from SYS-254's judge cache and the same seed (20261124): a cache miss stops the arm
(listed in `incomplete`), it never pays. Read-only on prod tables (`SET TRANSACTION READ ONLY`); spend logged only
as `eval:<model>` and capped at MAX_USD ($1.00). Reads, never writes, SYS-241/249/252/254's reports and caches.
Writes reports/timeline_eval/r8_frames_dev.json and r8_frames_cache.jsonl; exits 1 when the arm or any article's
frame is missing.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402
import timeline_r3_atom_cut as r3  # noqa: E402
import timeline_r5_gates as r5g  # noqa: E402
import timeline_r5_search as r5s  # noqa: E402
import timeline_r6_search as r6  # noqa: E402
import timeline_r7_search as r7  # noqa: E402

SEED = r7.SEED
MAX_USD = 1.00
PURITY_SAMPLE = r7.PURITY_SAMPLE
WINNER_ARM = next(a for a in r7.SWEEP_ARMS if a["name"] == "central_strict_edge_c007")   # SYS-254's winner
KEEP_MIXED = (9, 13)        # frame-split mixed moments needed, of 13
KEEP_PURE = (15, 87)        # frame-split pure moments allowed, of 87
FRAME_REPORT = "r8_frames_dev.json"
FRAME_CACHE = "r8_frames_cache.jsonl"
FRAME_ATTEMPTS = 3
FRAME_EST_USD = 0.001
FRAME_MAX_TOKENS = 600      # SYS-255: 4 of 450 replies were cut at 300
BODY_CHARS = 1800

# the closed action type list: what the actor does in the article's one event; `other` says nothing
ACTIONS = ("announce", "state", "decide", "meet", "visit", "arrest", "charge", "rule", "appoint", "propose",
           "respond", "launch", "report_figures", "warn", "other")
DATE_KINDS = ("occurred", "scheduled", "deadline", "target")
FIELDS = ("actor", "action", "event_date", "date_kind", "key_numbers", "is_roundup")
RELATIVE_DAYS = {"hari ini": 0, "kemarin": -1, "besok": 1, "lusa": 2}
WEEKDAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TOKEN = re.compile(r"\w+")

load_dev_dataset = r7.load_dev_dataset
exit_status = r6.exit_status


# ---------------------------------------------------------------------------------------------- the frame

class FrameRefused(ValueError):
    """A reply that is not a usable frame; `reason` names the slot, nothing is defaulted."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Frame(NamedTuple):
    actor: Optional[str]
    action: str
    event_date: Optional[str]
    date_kind: Optional[str]
    key_numbers: list
    is_roundup: bool


def _publication_date(published_at: datetime) -> date:
    return published_at.astimezone(r5s.WIB).date() if published_at.tzinfo else published_at.date()


def parse_frame(reply: str, published_at: datetime) -> Frame:
    """The model's JSON reply as a Frame, or FrameRefused naming the first bad slot."""
    try:
        d = json.loads(reply)
    except (TypeError, ValueError):
        raise FrameRefused("not_json: the reply is not JSON")
    if not isinstance(d, dict):
        raise FrameRefused("not_json: the reply is not a JSON object")
    for field in FIELDS:
        if field not in d:
            raise FrameRefused(f"missing_field:{field}")
    actor = d["actor"]
    if actor is not None and not (isinstance(actor, str) and actor.strip()):
        raise FrameRefused(f"actor: {actor!r} is neither a name nor null")
    if d["action"] not in ACTIONS:
        raise FrameRefused(f"action: {d['action']!r} is not on the closed list")
    kind = d["date_kind"]
    if kind is not None and kind not in DATE_KINDS:
        raise FrameRefused(f"date_kind: {kind!r} is not one of {list(DATE_KINDS)}")
    when = d["event_date"]
    if when is not None:
        if isinstance(when, str) and when.strip().lower() in RELATIVE_DAYS:
            when = (_publication_date(published_at) + timedelta(days=RELATIVE_DAYS[when.strip().lower()])).isoformat()
        else:
            try:
                if not (isinstance(when, str) and _ISO.match(when)):
                    raise ValueError
                date.fromisoformat(when)
            except ValueError:
                raise FrameRefused(f"event_date: {when!r} is not an ISO date")
        if kind is None:
            raise FrameRefused("date_kind: a stated date needs its kind")
    numbers = d["key_numbers"]
    if not isinstance(numbers, list) or not all(
            isinstance(n, list) and len(n) == 3 and isinstance(n[0], (int, float)) and not isinstance(n[0], bool)
            and isinstance(n[1], str) and isinstance(n[2], str) for n in numbers):
        raise FrameRefused("key_numbers: expected [[value, unit, measure], ...] with a numeric value")
    if not isinstance(d["is_roundup"], bool):
        raise FrameRefused(f"is_roundup: {d['is_roundup']!r} is not a boolean")
    return Frame(actor.strip() if actor else None, d["action"], when, kind, numbers, d["is_roundup"])


def frame_prompt(row, entity_name: Optional[str] = None) -> str:
    pub = _publication_date(row.published_at)
    focus = f" It was filed under {entity_name}; describe the event that involves them." if entity_name else ""
    return (
        "Extract the event frame of this Indonesian news article: the ONE real-world occurrence its headline "
        f"reports.{focus}\n"
        f"Published: {pub.isoformat()} ({WEEKDAYS[pub.weekday()]}). Resolve every relative date ('kemarin', 'Senin', "
        "'pekan depan') against this publication date.\n\n"
        f"Headline: {row.title}\n"
        f"Text: {' '.join((row.body or '').split())[:BODY_CHARS]}\n\n"
        "Answer JSON only with exactly these keys:\n"
        '- "actor": who does the act, as the article names them: full name plus office, branch or region if stated '
        "(e.g. 'Partai Gerindra Sulawesi Barat'); null if none.\n"
        f'- "action": what the actor does, one of {list(ACTIONS)}.\n'
        '- "event_date": the ISO date (YYYY-MM-DD) the article gives this occurrence; null if it states none.\n'
        f'- "date_kind": {list(DATE_KINDS)} -- whether that date is when it happened, will happen, a deadline or a '
        "target; null with a null date.\n"
        '- "key_numbers": [[value, unit, measure], ...] the figures that define this occurrence; value a number, '
        "unit and measure short lowercase Indonesian words (e.g. [300, \"rupiah\", \"dividen per saham\"]); [] if none.\n"
        '- "is_roundup": true if the article lists several unrelated stories.'
    )


# ---------------------------------------------------------------------------------------------- the conflict rule

def _number_values(frame: Frame) -> Dict[tuple, set]:
    out: Dict[tuple, set] = {}
    for value, unit, measure in frame.key_numbers:
        out.setdefault((" ".join(unit.lower().split()), " ".join(measure.lower().split())), set()).add(float(value))
    return out


def _tokens(name: str) -> set:
    return set(_TOKEN.findall(name.lower()))


def frame_conflict(a: Frame, b: Frame) -> Optional[str]:
    """The first of conflicting_event_date, conflicting_number, different_actor, different_action that two frames
    show, else None. A missing slot on either side never conflicts, and a roundup states no single event."""
    if a.is_roundup or b.is_roundup:
        return None
    if a.event_date and b.event_date and a.date_kind and a.date_kind == b.date_kind and a.event_date != b.event_date:
        return "conflicting_event_date"
    na, nb = _number_values(a), _number_values(b)
    if any(na[k].isdisjoint(nb[k]) for k in na.keys() & nb.keys()):
        return "conflicting_number"
    if a.actor and b.actor:
        ta, tb = _tokens(a.actor), _tokens(b.actor)
        if ta and tb and not (ta <= tb or tb <= ta):       # a less specific name of the same actor is not a conflict
            return "different_actor"
    if a.action != "other" and b.action != "other" and a.action != b.action:
        return "different_action"
    return None


def frame_split(frames: Sequence[Frame]) -> Optional[str]:
    """The reason a moment is frame-split (any two members conflict), else None."""
    for i, a in enumerate(frames):
        for b in frames[i + 1:]:
            reason = frame_conflict(a, b)
            if reason:
                return reason
    return None


def decide(mixed_split: int, mixed_n: int, pure_split: int, pure_n: int) -> str:
    """KEEP at >= 9 of 13 mixed and <= 15 of 87 pure; other sample sizes keep the same rates."""
    keep = (mixed_split * KEEP_MIXED[1] >= KEEP_MIXED[0] * mixed_n) and (pure_split * KEEP_PURE[1] <= KEEP_PURE[0] * pure_n)
    return "KEEP" if keep else "KILL"


# ---------------------------------------------------------------------------------------------- the $0 replay judge

def pair_key(card_a, card_b) -> str:
    """SYS-254's cache key for a branch pair (timeline_r7_search.py main)."""
    ka = f"{card_a.span}|{card_a.atom_count}|{card_a.headline[:60]}"
    kb = f"{card_b.span}|{card_b.atom_count}|{card_b.headline[:60]}"
    return f"r7_strict|branch|ab|{ka}||{kb}"


def make_cached_pair_judge(cache: Dict[str, dict]) -> Callable:
    """A pair judge that answers from SYS-254's cache and refuses a miss: the replay never pays."""
    from newscrawler.core import event_moments as em

    def make_pair_judge(_tracker, _log_fn):
        def _judge(card_a, card_b) -> str:
            rec = cache.get(pair_key(card_a, card_b))
            if rec is None:
                raise em.BudgetSpent("pair not in SYS-254's judge cache")
            return rec["verdict"]
        return _judge, (lambda: 0.0), (lambda: 0.0)
    return make_pair_judge


# ---------------------------------------------------------------------------------------------- the run

def _sample_check(reference: dict, mixed_keys: set, sample_n: int) -> List[str]:
    ref_mixed = {c["key"] for c in reference["failure_breakdown"]["purity"]["cases"]}
    problems = []
    if reference["gates"]["purity"]["n"] != sample_n:
        problems.append(f"{sample_n} sampled moments, SYS-254 sampled {reference['gates']['purity']['n']}")
    if mixed_keys != ref_mixed:
        problems.append(f"mixed keys differ from SYS-254's: only here {sorted(mixed_keys - ref_mixed)}, "
                        f"only there {sorted(ref_mixed - mixed_keys)}")
    return ["sample drift: " + "; ".join(problems)] if problems else []


def run_frames(rows_by_entity: dict, rows_by_id: dict, event_types: dict, vecs: dict, *, out_dir: str,
               make_pair_judge: Callable, make_panels: Callable, frame_fn: Callable, log_usage: Callable,
               reference_report: Optional[dict] = None, max_usd: float = MAX_USD,
               purity_sample: int = PURITY_SAMPLE, seed: int = SEED) -> dict:
    """Re-form SYS-254's winner arm, frame every article of its purity sample, count the frame-split moments.
    `frame_fn(tracker, row, log_usage) -> (Frame | None, refusal reason | None, attempts)`."""
    log_usage = r6.eval_usage(log_usage)
    tracker = r5s.SpendTracker(max_usd=max_usd)
    m_panel = r6._UnjudgedOnError(make_panels(tracker, log_usage)[0])
    summary, _, extra = r7._evaluate_arm(WINNER_ARM, rows_by_entity, rows_by_id, event_types, vecs, make_pair_judge,
                                         m_panel, tracker, log_usage, seed, purity_sample, pair_cap_limit=None)
    incomplete: List[str] = []
    if summary["merge_stopped_components"]:
        incomplete.append(f"arm {WINNER_ARM['name']}: {summary['merge_stopped_components']} component(s) stopped, "
                          f"{summary['merge_proposals_unjudged']} merge proposals unjudged "
                          f"{summary['merge_stop_reasons']} (not replayed from SYS-254's cache)")
    if summary["purity_unjudged"] or summary["purity_stopped"]:
        incomplete.append(f"purity: {summary['purity_unjudged']} unjudged, stopped={summary['purity_stopped']}")

    sample, verdicts = extra["pur_sample"], extra["pur_verdicts"]
    keyed = [(r5s._moment_key("r5s_pur", m["entity_id"], m["sids"]), m, arts) for m, arts in sample]
    mixed_keys = {k for k, _, _ in keyed if k in verdicts and verdicts[k].label != "pure"}
    if reference_report is not None and not incomplete:
        incomplete += _sample_check(reference_report, mixed_keys, len(sample))

    articles = {r.sitemap_id: r for _, _, arts in keyed for r in arts}
    frames: Dict[int, Frame] = {}
    unparsed: Dict[str, str] = {}
    attempts_total = refused_attempts = 0
    if not incomplete:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {pool.submit(frame_fn, tracker, row, log_usage): sid for sid, row in sorted(articles.items())}
            for done, fut in enumerate(as_completed(futs), 1):
                sid = futs[fut]
                frame, reason, attempts = fut.result()
                attempts_total += attempts
                refused_attempts += attempts - (1 if frame is not None else 0)
                if frame is None:
                    unparsed[str(sid)] = reason or "no frame"
                else:
                    frames[sid] = frame
                if done % 100 == 0 or done == len(futs):
                    print(f"    frames {done}/{len(futs)} (spend=${tracker.spent:.4f})", flush=True)
        if unparsed:
            incomplete.append(f"frames: {len(unparsed)} of {len(articles)} article(s) without a parsed frame: "
                              f"sitemap_id {sorted(int(s) for s in unparsed)}")

    moments, split_by_reason = [], {"mixed": Counter(), "pure": Counter()}
    n = {"mixed": 0, "pure": 0}
    roundup_moments = 0
    for key, m, arts in keyed:
        if key not in verdicts:
            continue
        label = "pure" if verdicts[key].label == "pure" else "mixed"
        member_frames = [frames[r.sitemap_id] for r in arts if r.sitemap_id in frames]
        reason = frame_split(member_frames)
        roundup_moments += any(f.is_roundup for f in member_frames)
        n[label] += 1
        if reason:
            split_by_reason[label][reason] += 1
        moments.append({"key": key, "entity_name": m["entity_name"], "n_articles": len(arts), "panel": label,
                        "frame_split": reason, "sids": m["sids"]})
    mixed_split, pure_split = sum(split_by_reason["mixed"].values()), sum(split_by_reason["pure"].values())
    decision = "INCOMPLETE" if incomplete else decide(mixed_split, n["mixed"], pure_split, n["pure"])

    report = {
        "seed": seed, "max_usd": max_usd, "arm": WINNER_ARM["name"], "sample_n": len(sample),
        "mixed_n": n["mixed"], "mixed_split": mixed_split, "mixed_split_by_reason": dict(split_by_reason["mixed"]),
        "pure_n": n["pure"], "pure_split": pure_split, "pure_split_by_reason": dict(split_by_reason["pure"]),
        "bar": {"mixed_split_min": f"{KEEP_MIXED[0]} of {KEEP_MIXED[1]}",
                "pure_split_max": f"{KEEP_PURE[0]} of {KEEP_PURE[1]}"},
        "roundup_moments": roundup_moments,
        "frames_total": len(articles), "frames_unparsed": unparsed,
        "frame_attempts": attempts_total, "frame_refused_attempts": refused_attempts,
        "frame_refusal_rate": (refused_attempts / attempts_total) if attempts_total else 0.0,
        "decision": decision, "incomplete": incomplete,
        "spend_usd": {"total": round(tracker.spent, 6), "moment_panel": round(m_panel.spent, 6)},
        "moments": moments,
        "frames": {str(sid): f._asdict() for sid, f in sorted(frames.items())},
    }
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, FRAME_REPORT)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        f.write("\n")
    _print_report(report, out_path)
    return report


def _print_report(report: dict, out_path: str) -> None:
    print("\n=== SYS-255 E1: EVENT-FRAME KILL TEST ===", flush=True)
    print(f"arm {report['arm']}: {report['sample_n']} sampled moments "
          f"({report['mixed_n']} mixed, {report['pure_n']} pure by the panel)", flush=True)
    print(f"mixed moments frame-split: {report['mixed_split']}/{report['mixed_n']} "
          f"[bar >= {report['bar']['mixed_split_min']}] by reason {report['mixed_split_by_reason']}", flush=True)
    print(f"pure moments frame-split:  {report['pure_split']}/{report['pure_n']} "
          f"[bar <= {report['bar']['pure_split_max']}] by reason {report['pure_split_by_reason']}", flush=True)
    print(f"moments with a roundup member: {report['roundup_moments']}", flush=True)
    print(f"frame refusal rate: {report['frame_refusal_rate']:.3f} "
          f"({report['frame_refused_attempts']}/{report['frame_attempts']} attempts refused; "
          f"{len(report['frames_unparsed'])}/{report['frames_total']} articles without a frame)", flush=True)
    for stage in report["incomplete"]:
        print(f"INCOMPLETE {stage}", flush=True)
    print(f"spend: ${report['spend_usd']['total']:.4f} of <= ${report['max_usd']:.2f}; wrote {out_path}", flush=True)
    print(report["decision"], flush=True)


# ---------------------------------------------------------------------------------------------- live CLI

def _read_jsonl_by_key(path: str) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    row = json.loads(line)
                    out[row["key"]] = row
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="SYS-255: ADR-036 kill test E1, event frames on SYS-254's sample.")
    parser.add_argument("--dev", action="store_true", help="Run on SYS-254's frozen R0 dev sample")
    args = parser.parse_args()
    if not args.dev:
        raise SystemExit("pass --dev (the held-out gate run is out of scope for SYS-255)")

    from dotenv import load_dotenv
    load_dotenv(os.path.join(te.ROOT, ".env"))
    from newscrawler.core import judge_panel as jp
    from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL
    from newscrawler.core.extraction_provider import OpenAICompatProvider
    from newscrawler.infrastructure.datasource.dataflow.write.sqlalchemy.sql_alchemy_knowledge_data_source import (
        SQLAlchemyKnowledgeDataSource,
    )

    encoder = json.load(open(r5g.R3_REPORT, encoding="utf-8"))["encoder"]
    vecs = r3.load_vec_cache(encoder)
    if not vecs:
        raise SystemExit(f"no cached {encoder} vectors: run timeline_r3_atom_cut.py first")
    reference = json.load(open(os.path.join(te.OUT_DIR, r7.SEARCH_REPORT), encoding="utf-8"))
    pair_cache = _read_jsonl_by_key(os.path.join(te.OUT_DIR, r7.SEARCH_JUDGE_CACHE))

    db = te.client()
    rows_by_entity, rows_by_id, event_types = load_dev_dataset(db, te.dev_entities(), vecs)

    usage_ds = SQLAlchemyKnowledgeDataSource(db)
    usage_lock = threading.Lock()

    def safe_log_usage(model_key: str, inp: int, out: int, usd: float) -> None:
        if not model_key.startswith("eval:"):
            raise ValueError(f"SYS-255: refusing non-eval usage key {model_key!r}")
        with usage_lock:
            usage_ds.increment_api_call_count(model_key, inp, out, usd)

    api_key = os.environ.get("OPENAI_API_KEY") or OPENAI_API_KEY
    base_url = os.environ.get("OPENAI_BASE_URL") or OPENAI_BASE_URL
    model = os.environ.get("OPENAI_MODEL") or OPENAI_MODEL
    if not api_key:
        raise SystemExit("SYS-255 requires OPENAI_API_KEY for SumoPod")
    provider = OpenAICompatProvider(model, api_key, base_url, timeout_s=30, max_tokens=FRAME_MAX_TOKENS, reasoning_effort="none")

    cache_path = os.path.join(te.OUT_DIR, FRAME_CACHE)
    cache = _read_jsonl_by_key(cache_path)
    cache_lock = threading.Lock()

    def frame_fn(tracker, row, log_usage):
        key = f"r8_frame|{row.sitemap_id}"
        with cache_lock:
            rec = cache.get(key)
        if rec is not None:
            return parse_frame(rec["reply"], row.published_at), None, rec["attempts"]
        reason = "no attempt"
        for attempt in range(1, FRAME_ATTEMPTS + 1):
            if not tracker.try_reserve(FRAME_EST_USD):
                return None, "budget_spent", attempt - 1
            usd = 0.0
            try:
                reply = provider.complete(frame_prompt(row))
                usd = jp._cost(provider.name, reply.input_tokens, reply.output_tokens)
                log_usage(f"eval:{provider.name}", reply.input_tokens, reply.output_tokens, usd)
            except Exception as e:      # SumoPod drops connections under load: one drop is a retry, not a hole
                reason = f"error:{type(e).__name__}"
                time.sleep(2.0 * attempt)
                continue
            finally:
                tracker.settle(FRAME_EST_USD, usd)
            try:
                frame = parse_frame(reply.text, row.published_at)
            except FrameRefused as e:
                reason = e.reason
                continue
            rec = {"key": key, "model": provider.name, "reply": reply.text, "cost_usd": usd, "attempts": attempt}
            with cache_lock:
                cache[key] = rec
                with open(cache_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            return frame, None, attempt
        return None, reason, FRAME_ATTEMPTS

    def make_panels(tracker, _log_fn):
        m_raw, _ = te.panel(jp.MOMENT, db)
        return (r5s._BudgetPanel(m_raw, tracker),)

    print(f"SYS-255 E1: re-forming {WINNER_ARM['name']} from {len(pair_cache)} cached pair verdicts, "
          f"cap ${MAX_USD:.2f}...", flush=True)
    report = run_frames(rows_by_entity, rows_by_id, event_types, vecs, out_dir=te.OUT_DIR,
                        make_pair_judge=make_cached_pair_judge(pair_cache), make_panels=make_panels,
                        frame_fn=frame_fn, log_usage=safe_log_usage, reference_report=reference)
    return exit_status(report)


if __name__ == "__main__":
    sys.exit(main())
