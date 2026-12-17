"""Cache-aware inference cost: what the serving system actually pays.

Why this module exists
----------------------
SkillZip Pro minimizes *tokens*: deployment bytes and the tokens a run loads.
But a modern serving stack (vLLM automatic prefix caching, SGLang radix tree)
does not charge every token equally.  Tokens that match a cached KV prefix are
served from cache at a small fraction of the prefill cost; only the mismatched
suffix is prefilled.  The true cost of a run is therefore

    cost = miss_tokens * 1.0 + hit_tokens * read_price

and a compression that shrinks text which was *going to be a cache hit anyway*
buys almost nothing, while a compression that rewrites a stable shared prefix
pays a one-time invalidation across every branch that hangs off that prefix
(block hashes are chained, so changing bytes at position p invalidates all
downstream blocks of every sequence that shared them).

Matching is a published, deterministic rule, not a statistical phenomenon:
the cache compares token blocks along the prefix and the hit length is the
block-aligned longest common prefix.  Given (a) the bytes of each resource,
(b) the order in which a run assembles them, and (c) block size / capacity /
eviction policy, the hit length of every run is computable *without running
any model*.  That keeps this module evaluation-free, exactly like the rest of
the compressor.

Stated serving convention (the same kind of assumption the paper makes for
path costs, and stated here so it can be audited):
    A run's skill context is assembled as one deterministic token sequence:
    the root document first, then each reference it loads, in first-load
    order.  The task conversation follows.  Cross-run prefix sharing is
    therefore exactly the sharing of (root + reference-prefix) sequences,
    which is what a radix tree over skill contexts retains.

What this file provides
-----------------------
``tokenize``            deterministic tokenizer (token list, not just a count)
``block_hashes``        chained per-block hashes (the radix-tree key)
``PrefixCache``         block-aligned LCP matching + LRU eviction + capacity
``simulate_workload``   replay a run/edit stream, return the true cost report
``workload_from_bundle`` derive a deterministic workload from the bundle graph
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

#: vLLM/SGLang default KV block size, in tokens.
DEFAULT_BLOCK_SIZE = 16

#: Relative price of a cache-hit token vs a prefilled token.  0.1 matches
#: common prompt-caching pricing (read at one tenth); 0.0 models self-hosted
#: prefill compute, where a hit costs (almost) no FLOPs.
DEFAULT_READ_PRICE = 0.1

_TOKEN_RE = re.compile(r"\w+|[^\w\s]")


def tokenize(text: str) -> List[str]:
    """Deterministic whitespace/punctuation tokenizer.

    The server-side tokenizer is unknown offline; any fixed tokenizer gives a
    consistent block structure, and every comparison in the study uses the same
    one, so relative conclusions are unaffected by this choice.
    """
    return _TOKEN_RE.findall(text or "")


def chunk_blocks(tokens: Sequence[str], block_size: int) -> List[Tuple[str, ...]]:
    """Full blocks only: a trailing partial block is never cacheable."""
    return [tuple(tokens[i:i + block_size])
            for i in range(0, len(tokens) - block_size + 1, block_size)]


def block_hashes(blocks: Sequence[Tuple[str, ...]]) -> List[str]:
    """Chained block hashes: block i's key commits to the whole prefix.

    This is what makes prefix caching prefix-*only*: two sequences share block
    i's cache entry iff they share blocks 0..i.  It is also why rewriting bytes
    early in a sequence invalidates everything after it.
    """
    out: List[str] = []
    prev = ""
    for block in blocks:
        digest = hashlib.sha256()
        digest.update(prev.encode("utf-8"))
        digest.update("\x1f".join(block).encode("utf-8"))
        prev = digest.hexdigest()
        out.append(prev)
    return out


class _Node:
    __slots__ = ("children", "ts")

    def __init__(self) -> None:
        self.children: Dict[str, "_Node"] = {}
        self.ts: int = 0


class PrefixCache:
    """A radix tree over chained block hashes with LRU eviction.

    Semantics mirror the published behaviour of vLLM/SGLang prefix caching:
    match walks the tree while block hashes agree (hit length = block-aligned
    longest common prefix), insert extends the tree with the mismatched suffix,
    and capacity pressure evicts least-recently-used blocks.  Stale branches
    (bytes that were republished) are *not* special-cased: they simply stop
    matching and keep occupying capacity until evicted, which is what happens
    on a real server.
    """

    def __init__(self, block_size: int = DEFAULT_BLOCK_SIZE,
                 capacity_tokens: Optional[int] = None) -> None:
        self.block_size = block_size
        self.capacity_blocks = (capacity_tokens // block_size
                                if capacity_tokens else None)
        self.root = _Node()
        self.clock = 0
        self.live_blocks = 0
        self.evictions = 0

    def _touch(self, node: _Node) -> None:
        self.clock += 1
        node.ts = self.clock

    def match(self, hashes: Sequence[str]) -> int:
        """Hit length in blocks for one request's block-hash chain."""
        node = self.root
        hit = 0
        for h in hashes:
            child = node.children.get(h)
            if child is None:
                break
            self._touch(child)
            node = child
            hit += 1
        return hit

    def insert(self, hashes: Sequence[str]) -> None:
        node = self.root
        for h in hashes:
            child = node.children.get(h)
            if child is None:
                child = _Node()
                node.children[h] = child
                self.live_blocks += 1
            self._touch(child)
            node = child
        self._evict_if_needed()

    def _evict_if_needed(self) -> None:
        if self.capacity_blocks is None or self.live_blocks <= self.capacity_blocks:
            return
        # Batch eviction: one leaf scan brings usage back below a watermark,
        # instead of rescanning the tree for every single block evicted.
        watermark = int(self.capacity_blocks * 0.9)
        leaves = self._collect_leaves()
        leaves.sort(key=lambda item: item[0])
        for _ts, parent, h in leaves:
            if self.live_blocks <= watermark:
                break
            if h in parent.children and not parent.children[h].children:
                del parent.children[h]
                self.live_blocks -= 1
                self.evictions += 1

    def _collect_leaves(self) -> List[Tuple[int, "_Node", str]]:
        leaves: List[Tuple[int, "_Node", str]] = []
        stack: List[Tuple[_Node, str]] = [(self.root, h)
                                          for h in self.root.children]
        while stack:
            node, h = stack.pop()
            child_node = node.children.get(h)
            if child_node is None:
                continue
            if not child_node.children:
                leaves.append((child_node.ts, node, h))
            else:
                for ch in child_node.children:
                    stack.append((child_node, ch))
        return leaves


@dataclass
class RunEvent:
    """One agent run: the ordered resource texts it assembles."""
    segments: List[str]
    label: str = ""


@dataclass
class EditEvent:
    """A republish: subsequent runs see the new bytes (cache naturally misses)."""
    segments_by_name: Dict[str, str]
    label: str = ""


@dataclass
class SimReport:
    runs: int = 0
    total_tokens: int = 0
    hit_tokens: int = 0
    miss_tokens: int = 0
    cost: float = 0.0
    cold_cost: float = 0.0          # first epoch only (warm-up)
    steady_cost_per_run: float = 0.0
    evictions: int = 0
    hit_rate: float = 0.0

    def to_json(self) -> dict:
        d = dict(self.__dict__)
        d["hit_rate"] = round(self.hit_tokens / max(1, self.total_tokens), 4)
        d["cost"] = round(self.cost, 2)
        d["cold_cost"] = round(self.cold_cost, 2)
        d["steady_cost_per_run"] = round(self.steady_cost_per_run, 2)
        return d


def simulate_workload(events: Sequence[object],
                      read_price: float = DEFAULT_READ_PRICE,
                      block_size: int = DEFAULT_BLOCK_SIZE,
                      capacity_tokens: Optional[int] = None,
                      steady_epoch_runs: int = 0) -> SimReport:
    """Replay a stream of runs (and republishes) against the prefix cache.

    Epoch 0 is the stream itself (includes warm-up and any invalidation caused
    by ``EditEvent``s).  Afterwards the same run multiset is replayed
    ``steady_epoch_runs`` times to measure the warm steady state separately;
    ``steady_cost_per_run`` covers those epochs only.
    """
    cache = PrefixCache(block_size=block_size, capacity_tokens=capacity_tokens)
    rep = SimReport()
    state = {"epoch0_cost": 0.0, "epoch0_runs": 0,
             "steady_cost": 0.0, "steady_runs": 0}

    def run_once(segments: List[str], epoch: int) -> None:
        tokens: List[str] = []
        for seg in segments:
            tokens.extend(tokenize(seg))
        hashes = block_hashes(chunk_blocks(tokens, block_size))
        hit_tokens = cache.match(hashes) * block_size
        miss_tokens = len(tokens) - hit_tokens
        cost = miss_tokens * 1.0 + hit_tokens * read_price
        cache.insert(hashes)

        rep.runs += 1
        rep.total_tokens += len(tokens)
        rep.hit_tokens += hit_tokens
        rep.miss_tokens += miss_tokens
        rep.cost += cost
        if epoch == 0:
            state["epoch0_cost"] += cost
            state["epoch0_runs"] += 1
        else:
            state["steady_cost"] += cost
            state["steady_runs"] += 1

    for event in events:
        if isinstance(event, RunEvent):
            run_once(event.segments, 0)
        # An EditEvent carries no cost of its own: the runs that follow simply
        # stop matching the republished bytes.  That miss *is* the invalidation
        # charge, and it emerges from the matching rule without special cases.

    rep.cold_cost = state["epoch0_cost"]
    for _ in range(steady_epoch_runs):
        for event in events:
            if isinstance(event, RunEvent):
                run_once(event.segments, 1)
    if state["steady_runs"]:
        rep.steady_cost_per_run = state["steady_cost"] / state["steady_runs"]
    rep.evictions = cache.evictions
    rep.hit_rate = round(rep.hit_tokens / max(1, rep.total_tokens), 4)
    return rep


def workload_from_bundle(root_text: str, ref_texts: Dict[str, str],
                         paths: Sequence[Sequence[str]],
                         repeats: int = 1,
                         skew: float = 0.0,
                         max_paths: int = 16,
                         max_count: int = 8) -> List[RunEvent]:
    """Deterministic run multiset from (root, references, load paths).

    ``paths`` are ordered reference-name sequences (one per execution path).
    ``skew`` > 0 reweights paths Zipf-style by repeating popular paths more
    often; ``skew`` == 0 keeps the uniform multiset.  The multiset is bounded
    (``max_paths`` distinct paths, at most ``max_count`` runs each) so the
    simulation cost stays proportional to the study, not to graph density.
    Everything is derived from the bundle itself, so no trace or task is read.
    """
    events: List[RunEvent] = []
    order = list(paths)[:max_paths]
    counts = [1] * len(order)
    if skew > 0 and order:
        for i in range(len(order)):
            counts[i] = min(max_count,
                            1 + int(round(skew * (len(order) - i))))
    for _ in range(repeats):
        for path, n in zip(order, counts):
            for _ in range(max(1, n)):
                segments = [root_text] + [ref_texts[r] for r in path
                                          if r in ref_texts]
                events.append(RunEvent(segments=segments,
                                       label=">".join(path) or "root"))
    return events
