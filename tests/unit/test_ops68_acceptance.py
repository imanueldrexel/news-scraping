"""OPS-68 (#614): the verify-web project skill is registered and its feature map is complete."""
import re
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "verify-web"
FEATURE_H2S = ("## Sub-features", "## How to get to it (user POV)", "## Driving it with", "## Gotchas")


def _frontmatter(text: str) -> dict:
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    assert m, "SKILL.md has no YAML frontmatter, so the skill never registers"
    out = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            out[key.strip()] = value.strip().strip('"')
    return out


def test_ac3_skill_frontmatter_names_verify_web():
    fm = _frontmatter((SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"))
    assert fm.get("name") == "verify-web"
    assert fm.get("description")


def test_ac3_feature_map_lists_at_least_three_files_with_the_four_h2s():
    features = SKILL_DIR / "features"
    index = (features / "README.md").read_text(encoding="utf-8")
    linked = re.findall(r"\]\(([^)#]+\.md)\)", index)
    assert len(set(linked)) >= 3, f"features/README.md links {linked}"
    for name in set(linked):
        path = features / name
        assert path.is_file(), f"{name} is listed but missing"
        body = path.read_text(encoding="utf-8")
        for h2 in FEATURE_H2S:
            assert any(line.startswith(h2) for line in body.splitlines()), f"{name} lacks '{h2}'"
