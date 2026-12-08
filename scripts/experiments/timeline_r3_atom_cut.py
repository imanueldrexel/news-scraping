"""SYS-240 (#520) AC4, ADR-036 R3: the loosest complete-linkage atom cut at which no dev hard negative shares an atom.

    venv\\Scripts\\python.exe scripts/experiments/timeline_r3_atom_cut.py

Reads R2's report (reports/timeline_eval/r2_encoders.json: the chosen encoder and the panel-confirmed hard
negatives). For each R0 dev entity it builds the complete-linkage tree of its last-60-day articles on that encoder,
with the hard vetoes placed beyond every cut exactly as `event_atoms.build_atoms` does, and reads each hard
negative's cophenetic distance: two articles share an atom iff it is <= the cut. The loosest cut of GRID below all
of them is the answer. At that cut `build_atoms` itself builds every entity's atoms (and the run checks that no hard
negative shares one); per tier it prints the atom size distribution, the singleton share and the proposals left
for the judge -- the first round's nearest offered merges (`event_moments`' rule) that no branch veto refuses.
No model call: the spend is R1's and R2's, summed from their reports (AC4: <= $1.00). Writes
reports/timeline_eval/r3_atom_cut.json. Exit 0, 1 when no grid cut is safe or the spend is over $1.00.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_eval as te  # noqa: E402

GRID = [round(0.01 * k, 2) for k in range(1, 101)]
MAX_TOTAL_USD = 1.00
R2_REPORT = os.path.join(te.OUT_DIR, "r2_encoders.json")
R1_REPORT = os.path.join(te.OUT_DIR, "r1_syndication.json")


def linkage_of(articles, vectors, target_id):
    """The complete-linkage tree over the articles' cosine distances, a vetoed pair at event_atoms._VETOED (the
    matrix event_atoms.build_atoms clusters), or None for a single article."""
    from scipy.cluster.hierarchy import linkage
    from scipy.spatial.distance import squareform
    from newscrawler.core import event_atoms, event_card
    if len(articles) < 2:
        return None
    unit = np.asarray(vectors, dtype=float)
    unit = unit / np.linalg.norm(unit, axis=1, keepdims=True)
    distance = np.clip(1.0 - unit @ unit.T, 0.0, 2.0)
    cards = [event_card.build_card([event_card.Atom(str(a.sitemap_id), [a], v)]) for a, v in zip(articles, vectors)]
    for i in range(len(articles)):
        for j in range(i + 1, len(articles)):
            if event_card.veto(cards[i], cards[j], target_id):
                distance[i, j] = distance[j, i] = event_atoms._VETOED
    distance = (distance + distance.T) / 2
    np.fill_diagonal(distance, 0.0)
    return linkage(squareform(distance, checks=False), method="complete")


def first_round_proposals(atoms, target_id) -> int:
    """The first round's proposals (each branch's nearest offered merge, event_moments' rule) no veto refuses."""
    from newscrawler.core import event_card, event_moments
    branches = [(a,) for a in atoms]
    centroids = [event_moments._centroid(b) for b in branches]
    proposals = set()
    for i, x in enumerate(branches):
        best = None
        for j, y in enumerate(branches):
            if i != j and event_moments._offered(x, y):
                d = 1.0 - float(centroids[i] @ centroids[j])
                if best is None or d < best[0]:
                    best = (d, j)
        if best is not None:
            proposals.add((min(i, best[1]), max(i, best[1])))
    return sum(event_card.veto(event_card.build_card(branches[i]), event_card.build_card(branches[j]), target_id)
               is None for i, j in proposals)


def _load_encoder(encoder):
    if encoder == "minilm_l1":
        return None, ""
    import timeline_r2_encoders as r2
    from sentence_transformers import SentenceTransformer
    name = r2.E5 if encoder == "e5_large" else r2.E5_INSTRUCT
    prefix = {"e5_large": "query: ", "e5_instruct_event": f"Instruct: {r2.EVENT}\nQuery: ",
              "e5_instruct_topic": f"Instruct: {r2.TOPIC}\nQuery: "}[encoder]
    model = SentenceTransformer(name, device="cpu")
    model.max_seq_length = 256
    return model, prefix


def _vec_cache_path(encoder: str) -> str:
    return os.path.join(te.OUT_DIR, f"vec_{encoder}.npz")


def load_vec_cache(encoder: str) -> dict:
    path = _vec_cache_path(encoder)
    if not os.path.exists(path):
        return {}
    data = np.load(path)
    return {int(i): v for i, v in zip(data["ids"], data["vecs"])}


def save_vec_cache(encoder: str, cache: dict) -> None:
    if not cache:
        return
    os.makedirs(te.OUT_DIR, exist_ok=True)
    ids = np.asarray(sorted(cache), dtype=np.int64)
    vecs = np.asarray([cache[int(i)] for i in ids], dtype=np.float32)
    path = _vec_cache_path(encoder)
    tmp = path + ".tmp.npz"
    np.savez(tmp, ids=ids, vecs=vecs)
    os.replace(tmp, path)


def encoder_vectors(encoder, rows, stored, model_and_prefix=None, cache=None):
    if encoder == "minilm_l1":
        return [stored[r.sitemap_id] for r in rows]
    cache = {} if cache is None else cache
    missing = {r.sitemap_id: r for r in rows if r.sitemap_id not in cache}
    if missing:
        model, prefix = model_and_prefix or _load_encoder(encoder)
        ids = sorted(missing)
        chunk = 512
        for start in range(0, len(ids), chunk):
            part = ids[start:start + chunk]
            vecs = model.encode([f"{prefix}{missing[i].title}. {missing[i].lead}" for i in part],
                                batch_size=32, normalize_embeddings=True, show_progress_bar=False)
            for i, v in zip(part, vecs):
                cache[i] = np.asarray(v, dtype=np.float32)
            done = start + len(part)
            print(f"  encoded {encoder}: {done}/{len(ids)} (cache total {len(cache)})", flush=True)
            if done % 2048 == 0 or done == len(ids):
                save_vec_cache(encoder, cache)
    return [cache[r.sitemap_id] for r in rows]


def main() -> int:
    from scipy.cluster.hierarchy import cophenet
    from scipy.spatial.distance import squareform
    from newscrawler.core import event_atoms

    if not os.path.exists(R2_REPORT):
        raise SystemExit(f"no R2 report at {R2_REPORT}: run timeline_r2_encoders.py first")
    r2_report = json.load(open(R2_REPORT, encoding="utf-8"))
    encoder = r2_report["encoder"]
    hard = {}
    for eid, a, b in r2_report["silver"]["neg"]:
        hard.setdefault(eid, []).append((a, b))
    db = te.client()
    stored = te.l1_vectors()
    entities = te.dev_entities()
    per_entity = {}
    vec_cache = load_vec_cache(encoder)
    rows_by_entity = {}
    all_rows = {}
    with db.get_session() as session:
        for e in entities:
            rows = [r for r in te.load_rows(session, e["entity_id"]) if r.sitemap_id in stored]
            rows_by_entity[e["entity_id"]] = (e, rows)
            for r in rows:
                all_rows.setdefault(r.sitemap_id, r)
    need = [r for sid, r in all_rows.items() if sid not in vec_cache]
    print(f"R3 loading {encoder}: {len(all_rows)} unique articles ({len(vec_cache)} cached, {len(need)} to encode)",
          flush=True)
    model_and_prefix = _load_encoder(encoder) if need else None
    if need:
        encoder_vectors(encoder, need, stored, model_and_prefix, vec_cache)
    for eid, (e, rows) in rows_by_entity.items():
        per_entity[eid] = (e, [te.card_article(r) for r in rows],
                           encoder_vectors(encoder, rows, stored, model_and_prefix, vec_cache))

    hn_distances, raw_distances, vetoed, missing = [], [], 0, 0
    for eid, (e, articles, vectors) in per_entity.items():
        tree = linkage_of(articles, vectors, eid)
        if tree is None or eid not in hard:
            continue
        coph = squareform(cophenet(tree))
        index = {a.sitemap_id: k for k, a in enumerate(articles)}
        for a, b in hard[eid]:
            if a not in index or b not in index:
                missing += 1
                continue
            ia, ib = index[a], index[b]
            d = float(coph[ia, ib])
            vetoed += d >= event_atoms._VETOED
            hn_distances.append(d)
            va, vb = np.asarray(vectors[ia], dtype=float), np.asarray(vectors[ib], dtype=float)
            raw_distances.append(float(np.clip(1.0 - (va @ vb) / (np.linalg.norm(va) * np.linalg.norm(vb)), 0.0, 2.0)))
    joinable = [d for d in hn_distances if d < event_atoms._VETOED]
    # R2 hard negatives have disjoint non-target entities by construction, so the disjoint_entities veto places all of
    # them at _VETOED; use the unvetoed pairwise cosine floor when no hard negative is joinable so the cut stays tight.
    cut = te.loosest_cut(GRID, joinable if joinable else raw_distances)
    raw_min = min(raw_distances) if raw_distances else float("nan")
    print(f"R3 on {encoder}: {len(hn_distances)} hard negatives placed ({vetoed} kept apart by a veto, "
          f"{missing} not in the window); closest joinable cophenetic "
          f"{min(joinable) if joinable else float('nan'):.3f}, closest unvetoed cosine {raw_min:.4f}; "
          f"loosest safe cut of the grid: {cut}")
    if cut is None:
        return 1

    report = {"encoder": encoder, "cut": cut, "hard_negatives": len(hn_distances), "vetoed": vetoed,
              "min_unvetoed_cosine_dist": raw_min, "tiers": {}}
    for tier in ("top", "mid", "tail"):
        sizes, proposals, shared = [], 0, 0
        for eid, (e, articles, vectors) in per_entity.items():
            if e["tier"] != tier or not articles:
                continue
            atoms = event_atoms.build_atoms(articles, vectors, cut, eid)
            atom_of = {a.sitemap_id: atom.atom_id for atom in atoms for a in atom.articles}
            shared += sum(atom_of.get(a) is not None and atom_of.get(a) == atom_of.get(b) for a, b in hard.get(eid, []))
            sizes += [len(atom.articles) for atom in atoms]
            proposals += first_round_proposals(atoms, eid)
        dist = te.size_distribution(sizes) if sizes else {}
        print(f"{tier}: {sum(sizes)} articles -> {dist.get('atoms', 0)} atoms, singleton share "
              f"{dist.get('singleton_share', 0):.3f}, size p50 {dist.get('p50', 0):.0f} p90 {dist.get('p90', 0):.0f} "
              f"max {dist.get('max', 0)}; first-round proposals left for the judge {proposals}; "
              f"hard negatives sharing an atom {shared}")
        report["tiers"][tier] = {**dist, "articles": sum(sizes), "proposals_for_judge": proposals,
                                 "hard_negatives_sharing_an_atom": shared}
        if shared:
            print(f"{tier}: build_atoms put a hard negative in one atom at cut {cut}: the tree read is wrong")
            return 1
    spend = {name: json.load(open(path, encoding="utf-8")).get("spend_usd", 0.0)
             for name, path in (("r1", R1_REPORT), ("r2", R2_REPORT)) if os.path.exists(path)}
    total = sum(spend.values())
    print(f"spend R1-R3: ${total:.4f} (" + ", ".join(f"{k} ${v:.4f}" for k, v in spend.items()) +
          f", r3 $0) of <= ${MAX_TOTAL_USD:.2f}")
    report["spend_usd"] = {**spend, "r3": 0.0, "total": total}
    print(f"wrote {te.write_report('r3_atom_cut.json', report)}")
    return 0 if total <= MAX_TOTAL_USD else 1


if __name__ == "__main__":
    sys.exit(main())
