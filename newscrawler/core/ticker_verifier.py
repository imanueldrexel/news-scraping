"""Arm B' verifier for the ticker tagger's `ambiguous` band (ADR-037 2026-12-05 amendment, SYS-291).

One call to an out-of-family model (`qwen3.8-flash`, thinking off; never deepseek or glm, the judge
panel's families) on the frozen SYS-286 prompt. Clear bands take no call. Every failure (error,
timeout, unparseable reply, cut-off reply, spent daily cap) fails closed to the digest, never Tier A.
Usage is logged as `ticker-verify:<model>`; the tag's evidence records `verifier:<model>:<label>`.
"""
from dataclasses import dataclass
import hashlib
from typing import Callable, Optional, Tuple

from newscrawler.core import judge_panel as jp
from newscrawler.core import ticker_tagger as tg
from newscrawler.core.extraction_provider import Completion, ProviderQuotaExhausted, ProviderTransientError


VERIFIER_MODEL = "qwen3.8-flash"
FROZEN_PROMPT_SHA256 = "d48ac94db23b607225228e3d10ea889c84d27ebbabb096fb8000936d1b715f1f"
FORBIDDEN_FAMILIES: Tuple[str, ...] = ("deepseek", "glm")
USAGE_PREFIX = tg.RULE_SET["verifier_usage_prefix"]
PRICE_PER_M = {"qwen3.8-flash": (0.10, 0.30)}   # USD per 1M (input, output) tokens
LEAD_CHARS = 600
TIMEOUT_S = 30.0
MAX_TOKENS = 200
_TEMPLATE_ITEM = {k: "{" + k + "}" for k in ("ticker", "company", "date", "source", "headline", "lead")}


class VerifierRejected(ValueError):
    """The verifier was configured with a model or prompt it was not frozen with."""


def validate_model(model: Optional[str]) -> str:
    m = (model or "").strip()
    if not m or any(fam in m.lower() for fam in FORBIDDEN_FAMILIES):
        raise VerifierRejected(f"verifier model {model!r} is empty or in a judge-panel family {FORBIDDEN_FAMILIES}")
    if m not in PRICE_PER_M:
        raise VerifierRejected(f"verifier model {model!r} has no price, so its daily dollar cap cannot be kept")
    return m


def prompt_sha256(guide_text: str) -> str:
    return hashlib.sha256(jp.TICKER.prompt(guide_text, _TEMPLATE_ITEM).encode("utf-8")).hexdigest()


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    p_in, p_out = PRICE_PER_M[model]
    return (max(0, input_tokens) * p_in + max(0, output_tokens) * p_out) / 1_000_000


@dataclass(frozen=True)
class TagDecision:
    route: str                  # 'alert' | 'digest'
    tier: Optional[str]         # 'A', 'L', 'F', 'M'
    band: str                   # the tagger's band
    evidence: Tuple[str, ...]


_CLEAR_TIER = {"clear_A": "A", "clear_L": "L", "F": "F", "M": "M"}


class TickerVerifier:
    def __init__(
        self,
        model: str,
        guide_text: str,
        complete_fn: Callable[[str], Completion],
        log_usage: Callable[[str, int, int, float], None],
        get_daily_spend: Callable[[str], float],
        daily_cap_usd: float,
        universe: tg.Universe,
    ):
        self.model = validate_model(model)
        if prompt_sha256(guide_text) != FROZEN_PROMPT_SHA256:
            raise VerifierRejected("verifier prompt is not the frozen Arm B' prompt (guide changed)")
        self.api_name = f"{USAGE_PREFIX}{self.model}"
        self.guide_text = guide_text
        self.complete_fn = complete_fn
        self.log_usage = log_usage
        self.get_daily_spend = get_daily_spend
        self.daily_cap_usd = float(daily_cap_usd)
        self.universe = universe

    def _closed(self, band: str, label: str) -> TagDecision:
        return TagDecision("digest", "M", band, (f"band:{band}", f"verifier:{self.model}:{label}"))

    def decide(
        self, headline: str, body: str, ticker: str, *, company: str = "", source: str = "", date_str: str = ""
    ) -> Optional[TagDecision]:
        """The routing of `(article, ticker)`, or None when the article does not tag the ticker."""
        band = tg.route(headline, body, ticker, self.universe)
        if band is None:
            return None
        if band != "ambiguous":
            tier = _CLEAR_TIER[band]
            return TagDecision("alert" if tier == "A" else "digest", tier, band, (f"band:{band}",))

        if self.get_daily_spend(self.api_name) >= self.daily_cap_usd:
            return self._closed(band, "fail_closed:daily_cap")
        item = {
            "ticker": ticker,
            "company": company or self.universe.company_names.get(ticker, ticker),
            "date": date_str,
            "source": source,
            "headline": headline or "",
            "lead": " ".join((body or "").split())[:LEAD_CHARS],
        }
        try:
            reply = self.complete_fn(jp.TICKER.prompt(self.guide_text, item))
        except Exception as e:  # noqa: BLE001 -- any failure (timeout, quota, HTTP) fails closed to the digest
            return self._closed(band, f"fail_closed:{type(e).__name__}")
        self.log_usage(self.api_name, reply.input_tokens, reply.output_tokens,
                       cost_usd(self.model, reply.input_tokens, reply.output_tokens))
        if reply.cut_at is not None:
            return self._closed(band, "fail_closed:cut_at_max_tokens")
        label = jp.parse_answer(jp.TICKER, reply.text)
        if label is None:
            return self._closed(band, "fail_closed:bad_json")
        if label == "about":
            return TagDecision("alert", "A", band, (f"band:{band}", f"verifier:{self.model}:about"))
        return self._closed(band, label)


class SumoPodVerifierClient:
    """OpenAI-compatible client with the frozen request: temperature 0, JSON mode, thinking off."""

    def __init__(self, model: str, api_key: str, base_url: Optional[str], timeout_s: float = TIMEOUT_S):
        from openai import OpenAI

        self.model = validate_model(model)
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s)

    def complete(self, prompt: str) -> Completion:
        from newscrawler.core.summarizer import QuotaExhausted, SummarizerError, call_guarded

        try:
            response = call_guarded(
                lambda: self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=tg.RULE_SET["verifier_temperature"],
                    max_tokens=MAX_TOKENS,
                    response_format=tg.RULE_SET["verifier_response_format"],
                    extra_body=tg.RULE_SET["verifier_extra_body"],
                )
            )
        except QuotaExhausted as e:
            raise ProviderQuotaExhausted(str(e), e.quota) from e
        except SummarizerError as e:
            raise ProviderTransientError(str(e)) from e
        choices = getattr(response, "choices", None) or []
        usage = getattr(response, "usage", None)
        cut_at = MAX_TOKENS if choices and getattr(choices[0], "finish_reason", None) == "length" else None
        return Completion(
            choices[0].message.content if choices else None,
            max(0, int(getattr(usage, "prompt_tokens", 0) or 0)),
            max(0, int(getattr(usage, "completion_tokens", 0) or 0)),
            cut_at,
        )
