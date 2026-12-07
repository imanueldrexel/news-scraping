"""QA 2026-12-07: mutation check of SYS-291 / OPS-67 acceptance tests in a scratch copy of the tree.

    venv\\Scripts\\python.exe scripts/experiments/qa_2026-12-07/mutants_sys291_ops67.py <scratch_root>

Each mutant re-introduces one fixed behaviour's bug in <scratch_root>, runs the named AC test there,
expects it red, then restores the file. The live tree is never touched.
"""
from pathlib import Path
import subprocess
import sys

PY = r"C:\Users\bdrex\Documents\Personal\news-scraping 2\venv\Scripts\python.exe"
T291 = "tests/unit/test_sys291_acceptance.py"
T67 = "tests/unit/test_ops67_acceptance.py"

MUTANTS = [
    # (name, file, old, new, test)
    ("tagger: Tier-L exemption ignored", "newscrawler/core/ticker_tagger.py",
     "if not e.is_exempt and (e.is_list", "if (e.is_list", f"{T291}::test_ac1_tagger_routes_m4_m5_and_sys287_cases_to_frozen_arm_b_prime_bands"),
    ("tagger: Tier F after clear_L", "newscrawler/core/ticker_tagger.py",
     "    if e.is_f:\n        return \"F\"\n", "", f"{T291}::test_ac1_tagger_routes_m4_m5_and_sys287_cases_to_frozen_arm_b_prime_bands"),
    ("tagger: collision list ignored for soft anchors", "newscrawler/core/ticker_tagger.py",
     "if tok in universe.valid_tickers and tok not in universe.collisions:", "if tok in universe.valid_tickers:",
     f"{T291}::test_ac1_tagger_routes_m4_m5_and_sys287_cases_to_frozen_arm_b_prime_bands"),
    ("tagger: brand collision not stripped", "newscrawler/core/ticker_tagger.py",
     "cleaned = BRAND_COLLISION_RE.sub(\" \", text)", "cleaned = text",
     f"{T291}::test_ac1_tagger_routes_m4_m5_and_sys287_cases_to_frozen_arm_b_prime_bands"),
    ("badges: Tier F does not win", "newscrawler/core/ticker_badges.py",
     "not TIER_F_RE.search(head)\n        and ", "", f"{T291}::test_ac2_badges_emit_only_suspensi_uma_and_paywall"),
    ("badges: finance context dropped", "newscrawler/core/ticker_badges.py",
     "and SUSPENSI_CTX_RE.search(f\"{head} {(lead or '')[:600]}\")", "",
     f"{T291}::test_ac2_badges_emit_only_suspensi_uma_and_paywall"),
    ("verifier: glm family allowed", "newscrawler/core/ticker_verifier.py",
     'FORBIDDEN_FAMILIES: Tuple[str, ...] = ("deepseek", "glm")', 'FORBIDDEN_FAMILIES: Tuple[str, ...] = ("deepseek",)',
     f"{T291}::test_ac3_verifier_is_out_of_family_logged_capped_and_fails_closed"),
    ("verifier: error fails open", "newscrawler/core/ticker_verifier.py",
     'return self._closed(band, f"fail_closed:{type(e).__name__}")',
     'return TagDecision("alert", "A", band, (f"verifier:{self.model}:x",))',
     f"{T291}::test_ac3_verifier_is_out_of_family_logged_capped_and_fails_closed"),
    ("verifier: cap ignored", "newscrawler/core/ticker_verifier.py",
     "if self.get_daily_spend(self.api_name) >= self.daily_cap_usd:", "if False:",
     f"{T291}::test_ac3_verifier_is_out_of_family_logged_capped_and_fails_closed"),
    ("verifier: cut reply accepted", "newscrawler/core/ticker_verifier.py",
     "if reply.cut_at is not None:", "if False:",
     f"{T291}::test_ac3_verifier_is_out_of_family_logged_capped_and_fails_closed"),
    ("heldout: window includes 11-30", "scripts/experiments/ticker_t2_heldout.py",
     "if int(posted_at) <= WINDOW_AFTER:", "if int(posted_at) < WINDOW_AFTER:",
     f"{T291}::test_ac4_heldout_window_frozen_draw_guard_and_lb_recall_gate"),
    ("heldout: overwrite allowed", "scripts/experiments/ticker_t2_heldout.py",
     "if out is None and target.exists():", "if False:",
     f"{T291}::test_ac4_heldout_window_frozen_draw_guard_and_lb_recall_gate"),
    ("heldout: recall bar dropped", "scripts/experiments/ticker_t2_heldout.py",
     'return "PASS" if wilson_lb >= LB_BAR and recall >= RECALL_BAR else "FAIL"',
     'return "PASS" if wilson_lb >= LB_BAR else "FAIL"',
     f"{T291}::test_ac4_heldout_window_frozen_draw_guard_and_lb_recall_gate"),
    ("ops67: port on all interfaces", "docker/docker-compose.yaml",
     '"127.0.0.1:6333:6333"', '"6333:6333"', f"{T67}::test_ac1_compose_defines_pinned_local_qdrant_on_a_named_volume"),
    ("ops67: bind mount", "docker/docker-compose.yaml",
     "- qdrant_storage:/qdrant/storage", "- ./qdrant:/qdrant/storage",
     f"{T67}::test_ac1_compose_defines_pinned_local_qdrant_on_a_named_volume"),
    ("ops67: empty snapshot kept", "scripts/backup_qdrant.py",
     'raise QdrantBackupError(f"{collection}: downloaded snapshot {name} is empty")', "pass",
     f"{T67}::test_ac2_snapshot_atomic_out_of_wsl_retention_and_check"),
    ("ops67: prune before download", "scripts/backup_qdrant.py",
     "    written = [_download_one(http, c, backup_dir) for c in collections]\n    for c in collections:\n        prune(c, keep, backup_dir)\n",
     "    for c in collections:\n        prune(c, keep, backup_dir)\n    written = [_download_one(http, c, backup_dir) for c in collections]\n",
     f"{T67}::test_ac2_snapshot_atomic_out_of_wsl_retention_and_check"),
    ("ops67: written direct, no .partial", "scripts/backup_qdrant.py",
     'partial = final.with_name(final.name + ".partial")', "partial = final",
     f"{T67}::test_ac2_snapshot_atomic_out_of_wsl_retention_and_check"),
    ("ops67: check ignores age", "scripts/backup_qdrant.py",
     "if age is None or age > max_age_hours:", "if age is None:",
     f"{T67}::test_ac2_snapshot_atomic_out_of_wsl_retention_and_check"),
    ("ops67: restore missing file ok", "scripts/backup_qdrant.py",
     "    if not path.is_file():\n        raise QdrantBackupError(f\"{path} does not exist\")\n", "",
     f"{T67}::test_ac3_restore_uploads_and_recovers_and_fails_loudly"),
    ("ops67: restore http error swallowed", "scripts/backup_qdrant.py",
     '        _call(http.post, f"{QDRANT_URL}/collections/{m.group(1)}/snapshots/upload",',
     '        http.post(f"{QDRANT_URL}/collections/{m.group(1)}/snapshots/upload",',
     f"{T67}::test_ac3_restore_uploads_and_recovers_and_fails_loudly"),
]


def main() -> int:
    root = Path(sys.argv[1])
    killed = 0
    for name, rel, old, new, test in MUTANTS:
        p = root / rel
        src = p.read_text(encoding="utf-8")
        if src.count(old) != 1:
            print(f"SKIP (anchor x{src.count(old)}): {name}")
            continue
        p.write_text(src.replace(old, new), encoding="utf-8")
        try:
            r = subprocess.run([PY, "-m", "pytest", test, "-q", "-x", "-p", "no:cacheprovider"],
                               cwd=root, capture_output=True, text=True)
        finally:
            p.write_text(src, encoding="utf-8")
        red = r.returncode != 0
        killed += red
        print(f"{'KILLED' if red else 'SURVIVED'}: {name}")
    print(f"{killed}/{len(MUTANTS)} killed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
