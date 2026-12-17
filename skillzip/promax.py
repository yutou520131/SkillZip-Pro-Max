"""SkillZip Pro Max: optimize what the inference system actually pays.

SkillZip Pro minimizes tokens.  Pro Max minimizes the *serving* cost, which under
prefix caching (vLLM / SGLang radix tree) is

    cost(run) = miss_tokens * 1.0 + hit_tokens * read_price

and therefore depends on three things a token count cannot see:

1. **Position.**  Bytes that sit in a stable common prefix are cached once and
   read cheaply by every run.  The same bytes loaded late, inside one branch,
   are cached only along that branch.  Where shared content sits changes its
   price.
2. **Stability.**  Block hashes are chained, so rewriting bytes at position p
   invalidates every downstream block of every sequence that shared them.  A
   republish is therefore not free: it charges one full-price miss per branch
   that hangs off the rewritten prefix.
3. **Footprint.**  Cached blocks compete for a bounded KV cache; a slimmer
   bundle evicts less and keeps its hits.

All three are computable from the bundle alone, deterministically, because the
matching rule is public (block-aligned longest common prefix) -- so Pro Max
stays evaluation-free exactly like Pro.

The three levers, applied on top of the unchanged Pro kernel:

``select_by_cache_cost``   run several kernel configurations, score each by
                           simulated serving cost under a workload derived from
                           the bundle, publish the best.  Pro scores candidates
                           by tokens; Pro Max scores them by what the server
                           pays.
``hoist_shared_prefix``    a shared module that most branches need is moved to a
                           mandatory read right after the root, turning it from
                           branch-local content into a stable common prefix.
                           Accepted only when the simulated cost goes down.
``repack_worth_it``        continual mode: repack only when the cache-aware gain
                           over the horizon exceeds the one-time invalidation
                           the republish charges.  Pro repacks on token/drift
                           triggers and pays invalidation whether or not it was
                           worth it.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional, Sequence, Tuple

from . import cache as C
from .bundle import resolve_bundle
from .bundle_api import compress_bundle
from .bundle_cost import measure_bundle_cost
from .lifecycle.contracts import LINK_RE

#: A shared module is hoisted only if at least this fraction of execution
#: paths need it: below that, runs that never use it would pay for it.
HOIST_MIN_PATH_SHARE = 0.5

#: Kernel configurations Pro Max considers.  Same kernel, different switches.
CANDIDATE_CFGS: List[Dict] = [
    {},                                        # Pro default
    {"capsules": False},                       # no on-demand capsules
    {"promote_cross_file": False},             # no cross-file factoring
]


# --------------------------------------------------------------------- graph

_SEQ_CACHE: Dict[Tuple[str, float], Tuple[str, Dict[str, str], List[List[str]]]] = {}


def _mtime_key(bundle: str) -> float:
    """Cheap fingerprint: newest mtime among markdown files in the bundle."""
    newest = 0.0
    for path in Path(bundle).rglob("*.md"):
        newest = max(newest, path.stat().st_mtime)
    return newest


def bundle_sequences(bundle: str, max_paths: int = 64
                     ) -> Tuple[str, Dict[str, str], List[List[str]]]:
    """(root text, {path: text}, ordered reference sequences per path).

    Paths are walked in document order from the root, following local markdown
    links, exactly the order a run assembles its skill context under the
    serving convention stated in ``skillzip.cache``.  Results are memoized per
    (directory, mtime) because studies score the same published bundle many
    times and graph resolution is the expensive part.
    """
    key = (str(Path(bundle).resolve()), _mtime_key(bundle))
    hit = _SEQ_CACHE.get(key)
    if hit is not None:
        return hit

    graph = resolve_bundle(bundle)
    root = graph.entry
    texts: Dict[str, str] = {}
    for path, node in graph.nodes.items():
        if node.text is not None:
            texts[path] = node.text

    adj: Dict[str, List[str]] = {p: [] for p in texts}
    for edge in graph.local_edges():
        if edge.source in adj and edge.target in texts:
            if edge.target not in adj[edge.source]:
                adj[edge.source].append(edge.target)

    paths: List[List[str]] = []

    def walk(node: str, seq: List[str]) -> None:
        children = [c for c in adj.get(node, []) if c not in seq]
        if not children or len(paths) >= max_paths:
            paths.append(list(seq))
            return
        for child in children:
            walk(child, seq + [child])

    walk(root, [root])
    result = (texts.get(root, ""), texts, paths or [[root]])
    if len(_SEQ_CACHE) > 64:
        _SEQ_CACHE.clear()
    _SEQ_CACHE[key] = result
    return result


def workload_for(bundle: str, repeats: int = 2, skew: float = 0.0
                 ) -> Tuple[List[C.RunEvent], Dict]:
    """Deterministic workload derived from the bundle graph alone."""
    root_text, texts, paths = bundle_sequences(bundle)
    ref_seqs = [[p for p in seq if p != paths[0][0]] for seq in paths]
    events = C.workload_from_bundle(root_text, texts, ref_seqs,
                                    repeats=repeats, skew=skew)
    return events, {"paths": len(paths), "resources": len(texts)}


def cache_cost(bundle: str, read_price: float = C.DEFAULT_READ_PRICE,
               capacity_tokens: Optional[int] = None,
               repeats: int = 1, skew: float = 0.0,
               steady_epochs: int = 1) -> Dict:
    """Simulated serving cost of running this bundle as-is."""
    events, meta = workload_for(bundle, repeats=repeats, skew=skew)
    rep = C.simulate_workload(events, read_price=read_price,
                              capacity_tokens=capacity_tokens,
                              steady_epoch_runs=steady_epochs)
    out = rep.to_json()
    out.update(meta)
    return out


# --------------------------------------------------------------------- levers

def select_by_cache_cost(source: str, output: str,
                         read_price: float = C.DEFAULT_READ_PRICE,
                         capacity_tokens: Optional[int] = None,
                         skew: float = 0.0, cli=None) -> Dict:
    """Publish the kernel configuration with the lowest simulated serving cost."""
    import tempfile
    import os

    scored = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, cfg in enumerate(CANDIDATE_CFGS):
            cand = os.path.join(tmp, f"cand{i}")
            from .lifecycle import compress_persistent
            report = compress_persistent(source, cand, cli=cli,
                                         cfg=dict(cfg))
            cost = cache_cost(cand, read_price=read_price,
                              capacity_tokens=capacity_tokens, skew=skew)
            scored.append((cost["steady_cost_per_run"] or cost["cost"],
                           i, cfg, cand, report, cost))
        scored.sort(key=lambda item: item[0])
        best = scored[0]
        if Path(output).exists():
            shutil.rmtree(output)
        shutil.copytree(best[3], output)
    return {
        "chosen_cfg": best[2],
        "candidates": [{"cfg": s[2],
                        "steady_cost_per_run": round(s[0], 2),
                        "deploy_tokens": s[4]["ratios"].get(
                            "deployment_text_remaining_ratio")}
                       for s in scored],
        "report": best[4],
        "cache": best[5],
    }


def _fan_in(paths: List[List[str]], shared: str) -> float:
    using = sum(1 for p in paths if shared in p)
    return using / max(1, len(paths))


def hoist_shared_prefix(bundle: str, read_price: float = C.DEFAULT_READ_PRICE,
                        capacity_tokens: Optional[int] = None) -> Dict:
    """Move high-fan-in shared modules into the root's mandatory prefix.

    After cross-file promotion, a shared module is linked *from the branches
    that use it*, so each branch loads it at its own position and it is cached
    once per branch.  Hoisting it to a mandatory read right after the root puts
    it at position 1 for every run that needs it: one cached block range, read
    cheaply by all, and a longer common prefix for the branches behind it.

    Runs that need none of the hoisted modules pay their tokens, so the move is
    gated by path share and accepted only if simulated cost decreases.
    """
    root_text, texts, paths = bundle_sequences(bundle)
    root = paths[0][0]
    shared = sorted(p for p in texts
                    if ".skillzip_shared" in p and p != root)
    if not shared:
        return {"hoisted": [], "reason": "no shared modules"}

    eligible = [s for s in shared if _fan_in(paths, s) >= HOIST_MIN_PATH_SHARE]
    if not eligible:
        return {"hoisted": [], "reason": "no shared module meets path share"}

    before = cache_cost(bundle, read_price=read_price,
                        capacity_tokens=capacity_tokens)

    root_path = Path(bundle) / root
    text = root_path.read_text(encoding="utf-8")
    added = []
    for s in eligible:
        rel = PurePosixPath(s).name
        line = (f"- Before executing any branch, always read "
                f"[shared requirements {rel[:8]}]"
                f"({PurePosixPath(s).as_posix()}).")
        if line in text:
            continue
        # Insert at the end of the first list block after the first heading,
        # i.e. as early in the assembled sequence as the document allows.
        idx = text.find("\n## ")
        if idx == -1:
            idx = text.find("\n# ")
        if idx == -1:
            text = text.rstrip("\n") + "\n\n## Mandatory context\n" + line + "\n"
        else:
            nl = text.find("\n", idx + 2)
            text = text[:nl] + "\n" + line + text[nl:]
        added.append(s)
    if not added:
        return {"hoisted": [], "reason": "already hoisted"}

    root_path.write_text(text, encoding="utf-8")
    after = cache_cost(bundle, read_price=read_price,
                       capacity_tokens=capacity_tokens)
    if after["steady_cost_per_run"] >= before["steady_cost_per_run"]:
        # Revert: the hoist did not pay for the runs that never use it.
        original = text
        for s in added:
            rel = PurePosixPath(s).name
            line = (f"- Before executing any branch, always read "
                    f"[shared requirements {rel[:8]}]"
                    f"({PurePosixPath(s).as_posix()}).")
            original = original.replace(line + "\n", "")
        root_path.write_text(original, encoding="utf-8")
        return {"hoisted": [], "reason": "rejected: simulated cost not lower",
                "before": before["steady_cost_per_run"],
                "after": after["steady_cost_per_run"]}
    return {"hoisted": added,
            "before": before["steady_cost_per_run"],
            "after": after["steady_cost_per_run"]}


def repack_worth_it(prev: str, candidate: str, runs_until_next: int,
                    read_price: float = C.DEFAULT_READ_PRICE,
                    capacity_tokens: Optional[int] = None) -> Dict:
    """Cache-aware gate for continual repacking, by direct counterfactual.

    Republishing rewrites bytes, and chained block hashes make every branch
    that shared them miss once.  Whether that is worth it cannot be decided
    from tokens: it depends on the horizon the repack will serve and on the
    cache state it destroys.  So the gate simulates both futures over the
    stated horizon from the same warm cache state:

      * without: the next ``runs_until_next`` runs served from ``prev`` bytes;
      * with:    the same run pattern served from ``candidate`` bytes, paying
                 whatever invalidation the byte change causes.

    Repack iff the ``with`` arm is cheaper.  Deterministic, bundle-only.
    """
    events_prev, _ = workload_for(prev, repeats=1, skew=0.0)
    events_new, _ = workload_for(candidate, repeats=1, skew=0.0)
    if not events_prev:
        return {"repack": False, "reason": "no workload"}

    horizon = max(1, runs_until_next)
    tail_prev = [events_prev[i % len(events_prev)] for i in range(horizon)]
    tail_new = [events_new[i % len(events_new)] for i in range(horizon)]

    def tail_cost(tail) -> float:
        warm = C.simulate_workload(events_prev, read_price=read_price,
                                   capacity_tokens=capacity_tokens)
        full = C.simulate_workload(events_prev + tail, read_price=read_price,
                                   capacity_tokens=capacity_tokens)
        return full.cost - warm.cost

    without = tail_cost(tail_prev)
    with_repack = tail_cost(tail_new)
    return {"cost_without": round(without, 2),
            "cost_with_repack": round(with_repack, 2),
            "invalidation_proxy": round(max(0.0, with_repack - without), 2),
            "repack": bool(with_repack < without)}


def selective_repack(prev: str, cand: str, horizon_runs: int,
                     read_price: float = C.DEFAULT_READ_PRICE,
                     capacity_tokens: Optional[int] = None,
                     warm_events: Optional[List[C.RunEvent]] = None) -> Dict:
    """Per-file counterfactual repack: publish only the rewrites that pay.

    A full repack rewrites every resource, and chained block hashes charge one
    full-price miss per branch hanging off each rewritten file -- the root
    (fan-in = all branches) being the most expensive byte in the bundle to
    touch.  A *token* objective cannot see that; a per-file counterfactual can.

    Starting from ``prev``, each changed file is offered to the publish in
    ascending (fan-in, size) order and kept only if serving the next
    ``horizon_runs`` runs from the trial bundle is cheaper than from the
    current mix, both measured from the same warm state (``warm_events``, the
    ledger of runs actually served since the last repack, when provided).
    Files whose rewrite does not pay keep their old bytes, so their cached
    prefix survives.  Deterministic, bundle-only, evaluation-free.

    Returns the mix directory (caller owns it) plus the per-file decisions.
    """
    import os
    import shutil as _sh
    import tempfile

    prev_root_text, prev_texts, prev_paths = bundle_sequences(prev)
    cand_root_text, cand_texts, cand_paths = bundle_sequences(cand)
    fanin = {p: sum(1 for seq in prev_paths if p in seq) / max(1, len(prev_paths))
             for p in set(prev_texts) | set(cand_texts)}
    changed = [p for p in cand_texts
               if prev_texts.get(p) is not None and prev_texts[p] != cand_texts[p]]
    added = [p for p in cand_texts if p not in prev_texts]
    order = sorted(changed + added,
                   key=lambda p: (fanin.get(p, 0.0), len(cand_texts[p])))

    mix = Path(tempfile.mkdtemp(prefix="mix_")) / "mix"
    _sh.copytree(prev, mix)

    horizon = max(1, horizon_runs)

    def tail_cost(directory: Path) -> float:
        evs = workload_for(str(directory), repeats=1)[0]
        if not evs:
            return 0.0
        warm = list(warm_events) if warm_events else evs
        tail = [evs[i % len(evs)] for i in range(horizon)]
        base = C.simulate_workload(warm, read_price=read_price,
                                   capacity_tokens=capacity_tokens)
        full = C.simulate_workload(warm + tail, read_price=read_price,
                                   capacity_tokens=capacity_tokens)
        return full.cost - base.cost

    current = tail_cost(mix)
    decisions = []
    for path in order:
        trial = Path(tempfile.mkdtemp(prefix="trial_")) / "trial"
        _sh.copytree(mix, trial)
        dest = trial / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(cand_texts[path], encoding="utf-8")
        # Stale memo: the trial directory has new bytes.
        _SEQ_CACHE.pop((str(trial.resolve()), _mtime_key(str(trial))), None)
        cost_trial = tail_cost(trial)
        if cost_trial < current - 1e-9:
            _sh.rmtree(mix, ignore_errors=True)
            mix = trial
            current = cost_trial
            decisions.append({"file": path, "decision": "accept",
                              "tail_cost": round(current, 2)})
        else:
            _sh.rmtree(trial, ignore_errors=True)
            decisions.append({"file": path, "decision": "restore",
                              "tail_cost": round(cost_trial, 2)})
    return {"mix_dir": str(mix), "decisions": decisions,
            "tail_cost": round(current, 2),
            "files_offered": len(order),
            "files_accepted": sum(1 for d in decisions
                                  if d["decision"] == "accept")}


def price_class_report(source: str, published: str) -> Dict:
    """Where did the deletions land: stable shared prefix, or miss-path content?

    Under prefix caching a token removed from a stable, high-fan-in file (the
    root, or a module most paths load) saves only its read price per run, while
    a token removed from a branch-tail file saves its full prefill price on the
    runs that miss it.  This report attributes every removed line to one of the
    two classes so the cache-aware value of a publish can be read directly.
    Deterministic and bundle-only.
    """
    src_text, src_texts, paths = bundle_sequences(source)
    _, pub_texts, _ = bundle_sequences(published)
    n_paths = max(1, len(paths))
    stable_tokens = miss_tokens = 0
    for path, text in src_texts.items():
        pub = pub_texts.get(path)
        if pub is None or pub == text:
            continue
        fan = sum(1 for seq in paths if path in seq) / n_paths
        removed = _removed_line_tokens(text, pub)
        if path == paths[0][0] or fan >= HOIST_MIN_PATH_SHARE:
            stable_tokens += removed
        else:
            miss_tokens += removed
    read_price = C.DEFAULT_READ_PRICE
    return {"stable_prefix_tokens_removed": stable_tokens,
            "miss_path_tokens_removed": miss_tokens,
            "steady_value_per_run": round(
                read_price * stable_tokens + 1.0 * miss_tokens, 2),
            "token_value_naive": stable_tokens + miss_tokens}


def _removed_line_tokens(before: str, after: str) -> int:
    from .cache import tokenize
    before_lines = [l for l in before.splitlines() if l.strip()]
    after_set = set(l.strip() for l in after.splitlines() if l.strip())
    removed = [l for l in before_lines if l.strip() not in after_set]
    return sum(len(tokenize(l)) for l in removed)


def hoist_universal_shared(bundle: str,
                           read_price: float = C.DEFAULT_READ_PRICE,
                           capacity_tokens: Optional[int] = None) -> Dict:
    """Cache-hit-rate-maximizing render: hoist universally-shared lines to root.

    Pro Max explicitly optimizes the cache hit rate H/N of the RENDERED skill.
    A line that appears in EVERY private branch is already loaded by every
    request (each request walks the root plus one branch), so moving one exact
    copy into the root's mandatory prefix and deleting the per-branch copies
    leaves each request's token count unchanged while putting those lines in the
    common prefix shared by ALL routes: they are cached once and hit by everyone,
    so the hit rate rises and the serving cost falls or stays.  Only
    exact-duplicate lines present in every private branch are moved, so content
    is preserved verbatim and the retention / routing / public-entry audits are
    unaffected.  The move is reverted unless the replayed hit rate rises and the
    serving cost does not increase, so Pro Max is never worse than Pro.
    """
    root_text, texts, paths = bundle_sequences(bundle)
    root = paths[0][0]

    def is_public(rel: str) -> bool:
        t = texts.get(rel, "")
        return (t.lstrip().startswith("---") and t.count("---") >= 2
                and "name:" in t.split("---")[1])

    priv = [r for r in texts if r != root and not is_public(r)]
    if len(priv) < 2:
        return {"hoisted_lines": 0, "reason": "fewer than two private branches"}

    sets = []
    for rel in priv:
        sets.append({l.strip() for l in texts[rel].splitlines()
                     if len(l.strip()) >= 40
                     and not l.strip().startswith(('#', '['))})
    universal = sorted(set.intersection(*sets)) if sets else []
    if not universal:
        return {"hoisted_lines": 0, "reason": "no universally shared lines"}

    before = cache_cost(bundle, read_price=read_price,
                        capacity_tokens=capacity_tokens)
    root_path = Path(bundle) / root
    rtext = root_path.read_text(encoding="utf-8")
    uni = set(universal)
    # Append the shared lines verbatim (no new heading, no bullet prefix) so each
    # request's token count is unchanged: the lines simply move from the branch
    # into the always-loaded root prefix.
    block = "".join(f"{u}\n" for u in universal)
    root_path.write_text(rtext.rstrip("\n") + "\n\n" + block, encoding="utf-8")
    originals: Dict[str, str] = {}
    for rel in priv:
        t = texts[rel]
        keep = [l for l in t.splitlines() if l.strip() not in uni]
        if len(keep) != len(t.splitlines()):
            originals[rel] = t
            (Path(bundle) / rel).write_text("\n".join(keep) + "\n",
                                            encoding="utf-8")
    after = cache_cost(bundle, read_price=read_price,
                       capacity_tokens=capacity_tokens)
    ok = (after["hit_rate"] > before["hit_rate"]
          and after["steady_cost_per_run"] <= before["steady_cost_per_run"])
    if not ok:
        root_path.write_text(rtext, encoding="utf-8")
        for rel, t in originals.items():
            (Path(bundle) / rel).write_text(t, encoding="utf-8")
        return {"hoisted_lines": 0, "reason": "rejected: no net gain",
                "before_hit": before["hit_rate"], "after_hit": after["hit_rate"]}
    return {"hoisted_lines": len(universal),
            "before_hit": before["hit_rate"], "after_hit": after["hit_rate"],
            "before_cost": before["steady_cost_per_run"],
            "after_cost": after["steady_cost_per_run"]}


def compress_promax(source: str, output: str,
                    read_price: float = C.DEFAULT_READ_PRICE,
                    capacity_tokens: Optional[int] = None,
                    skew: float = 0.0, cli=None) -> Dict:
    """Pro Max publish: cache-aware selection, then prefix-stable hoisting."""
    sel = select_by_cache_cost(source, output, read_price=read_price,
                               capacity_tokens=capacity_tokens, skew=skew,
                               cli=cli)
    hoist = hoist_shared_prefix(output, read_price=read_price,
                                capacity_tokens=capacity_tokens)
    render = hoist_universal_shared(output, read_price=read_price,
                                    capacity_tokens=capacity_tokens)
    final = cache_cost(output, read_price=read_price,
                       capacity_tokens=capacity_tokens, skew=skew)
    return {"selection": sel["candidates"], "chosen_cfg": sel["chosen_cfg"],
            "hoist": hoist, "cache_friendly_render": render,
            "cache": final, "kernel_report": sel["report"]}
