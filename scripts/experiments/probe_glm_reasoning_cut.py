"""OPS-56: why does glm-5.3-flash spend its whole max_tokens on reasoning under reasoning_effort="none"?
Re-asks the rail items whose GLM reply was cut, once per request variant, and prints finish reason, completion
and reasoning tokens. Spend is not logged to api_usage_log (a probe). Usage:
python probe_glm_reasoning_cut.py [--trials N] [--variants a,b] [--max-tokens 3000]"""
import argparse
import importlib.util
import os
import sys

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
load_dotenv(os.path.join(ROOT, ".env"))

from newscrawler.core import judge_panel as jp  # noqa: E402
from newscrawler.core.constants import OPENAI_API_KEY, OPENAI_BASE_URL  # noqa: E402

CUT_KEYS = ["ho3|Bank Negara Indonesia|Grha BNI", "ho4|Agus Gumiwang Kartasasmita|PT Ferron Par Pharmaceuticals",
            "ho3|Soekarno|Abadi Soesman"]
VARIANTS = {
    "current": dict(reasoning_effort="none", extra_body={"thinking": {"type": "disabled"}}),
    "no_effort": dict(extra_body={"thinking": {"type": "disabled"}}),
    "no_flags": dict(),
    "chat_template": dict(extra_body={"chat_template_kwargs": {"enable_thinking": False}}),
    "effort_low": dict(reasoning_effort="low"),
    "effort_low_thinking_off": dict(reasoning_effort="low", extra_body={"thinking": {"type": "disabled"}}),
    "no_json": dict(reasoning_effort="none", extra_body={"thinking": {"type": "disabled"}}, response_format=None),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=2)
    parser.add_argument("--variants", default=",".join(VARIANTS))
    parser.add_argument("--max-tokens", type=int, default=3000)
    args = parser.parse_args()
    from openai import OpenAI
    client = OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL, timeout=180)
    spec = importlib.util.spec_from_file_location("judge_panel_script", os.path.join(ROOT, "scripts", "judge_panel.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    items, _ = script.rail_anchors(script.ANCHORS["rail"])
    guide = open(os.path.join(ROOT, jp.RAIL.guide), encoding="utf-8").read()
    for name in args.variants.split(","):
        cut = total = out = 0
        for trial in range(args.trials):
            for key in CUT_KEYS:
                kwargs = dict(model=script.GLM_JUDGE, temperature=0, max_tokens=args.max_tokens,
                              messages=[{"role": "user", "content": jp.RAIL.prompt(guide, items[key])}],
                              response_format={"type": "json_object"})
                kwargs.update(VARIANTS[name])
                if kwargs.get("response_format") is None:
                    kwargs.pop("response_format")
                try:
                    r = client.chat.completions.create(**kwargs)
                except Exception as e:  # noqa: BLE001 -- a probe: print and go on
                    print(f"{name} t{trial} {key}: ERROR {e}")
                    continue
                c = r.choices[0]
                details = getattr(r.usage, "completion_tokens_details", None)
                reasoning = getattr(details, "reasoning_tokens", None)
                total += 1
                cut += c.finish_reason == "length"
                out += r.usage.completion_tokens
                print(f"{name} t{trial} {key}: finish={c.finish_reason} completion={r.usage.completion_tokens} "
                      f"reasoning={reasoning} text={(c.message.content or '')[:80]!r}")
        print(f"== {name}: cut {cut} of {total}, mean completion {out / max(total, 1):.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
