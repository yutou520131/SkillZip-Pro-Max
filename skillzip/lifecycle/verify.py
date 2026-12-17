"""Verify that compression did not change what the skill can do.

Compression is only useful if the agent still behaves the same way, so the package
ships the two checks that matter and does not ask you to take them on faith:

``knowledge_retention``
    What share of the source's behaviour-bearing statements is still reachable in
    the published bundle.  ``1.0`` means nothing was lost.

``routing_fidelity``
    What share of the source's "when X happens, read Y" pairs still resolve to a
    real file in the published bundle.  This is Pillar 2 stated as a number: a
    smaller bundle with a broken route is a regression, not a saving.

Both are deterministic and model-free, so they can run in CI on every publish.
Neither needs tasks, rewards, or rollouts -- consistent with the evaluation-free
design of the compressor itself.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from ._text import (LINK_RE, MD_SUFFIXES, entailed_units, is_present, norm,
                    read_markdown_text, units_of_file)
from .contracts import reachable_from

#: Files whose text is behaviour-bearing for retention purposes.
_SKIP_PREFIX = "."


def _all_units(bundle: str) -> List[str]:
    """Behaviour-bearing statements of a whole bundle, in file order."""
    root = Path(bundle)
    out: List[str] = []
    for path in sorted(root.rglob("*.md")):
        if path.name.startswith(_SKIP_PREFIX):
            continue
        out.extend(units_of_file(path))
    return out


def knowledge_retention(source: str, published: str,
                        environment_contract: Optional[str] = None) -> Dict:
    """Share of the source's statements still reachable in ``published``.

    A statement counts as retained when it appears verbatim or lightly reworded
    somewhere the agent can reach from the root.  A statement that an environment
    contract explicitly guarantees is excused rather than counted as lost, because
    the host supplies it; without a contract nothing is excused.

    Returns a report whose ``retention`` is ``1.0`` when no knowledge was lost.
    """
    units = _all_units(source)
    if not units:
        return {"units": 0, "retention": 1.0, "retained": 0, "lost": 0,
                "entailed_removals": 0, "lost_examples": []}

    published_root = Path(published).resolve()
    haystack = read_markdown_text(published_root,
                                  reachable_from(published, "SKILL.md"))
    guaranteed = entailed_units(environment_contract)

    retained, excused, lost = 0, 0, []
    for unit in units:
        unit_norm = norm(unit)
        if is_present(unit_norm, haystack):
            retained += 1
        elif any(is_present(unit_norm, g) or is_present(g, unit_norm) for g in guaranteed):
            excused += 1
        else:
            lost.append(unit)

    considered = len(units) - excused
    return {
        "units": len(units),
        "retained": retained,
        "lost": len(lost),
        "entailed_removals": excused,
        "retention": round(retained / considered, 4) if considered else 1.0,
        "lost_examples": lost[:4],
    }


def _routing_pairs(bundle: str) -> List[str]:
    """Local link targets, normalized to bundle-relative paths.

    These are the edges progressive loading depends on: each one is a promise that
    a named file can be opened when its condition applies.
    """
    root = Path(bundle).resolve()
    pairs: List[str] = []
    for path in sorted(root.rglob("*.md")):
        if path.name.startswith(_SKIP_PREFIX):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in LINK_RE.finditer(text):
            target = match.group(2).split("#")[0].strip()
            if not target or target.startswith("http"):
                continue
            resolved = (path.parent / target).resolve()
            try:
                pairs.append(str(resolved.relative_to(root)))
            except ValueError:
                continue          # escapes the bundle: not a routing edge
    return pairs


def routing_fidelity(source: str, published: str) -> Dict:
    """Share of the source's routing edges that still resolve in ``published``.

    A target counts as kept when a file exists at that path in the published
    bundle, allowing the ``SKILL.md`` -> ``SUBSKILL.md`` rename that bundle
    compression may perform.  ``routing_fidelity`` of ``1.0`` means every branch
    the agent could reach before is still reachable.
    """
    before = _routing_pairs(source)
    published_root = Path(published).resolve()

    kept, lost = 0, []
    for target in before:
        candidate = published_root / target
        alternative = published_root / re.sub(r"SKILL\.md$", "SUBSKILL.md", target)
        if candidate.exists() or alternative.exists():
            kept += 1
        else:
            lost.append(target)

    return {
        "pairs_before": len(before),
        "pairs_kept": kept,
        "lost_pairs": sorted(set(lost)),
        "routing_fidelity": round(kept / len(before), 4) if before else 1.0,
    }


def verify_publish(source: str, published: str,
                   environment_contract: Optional[str] = None) -> Dict:
    """Run every safety check a publish should pass, and summarize the verdict.

    ``ok`` is ``True`` only when nothing was lost, every route still resolves, and
    every declared public entry is still independently callable.  Use it as a
    release gate: if it returns ``False``, ship the source bundle instead.
    """
    from .persistent import audit_public_entries

    retention = knowledge_retention(source, published, environment_contract)
    routing = routing_fidelity(source, published)
    entries = audit_public_entries(source, published, environment_contract)

    return {
        "ok": bool(retention["retention"] >= 1.0
                   and routing["routing_fidelity"] >= 1.0
                   and entries["ok"]),
        "retention": retention["retention"],
        "routing_fidelity": routing["routing_fidelity"],
        "public_entries_ok": entries["ok"],
        "worst_public_effective": entries["worst_public_effective"],
        "details": {"retention": retention, "routing": routing, "entries": entries},
    }
