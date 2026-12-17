# Provenance of the evolved examples

Nothing in `examples/` was written by hand to make compression look good. Both
evolved examples are verbatim output of self-evolution runs stored in the research
repository, and every number below is measured on the files as shipped.

---

## 1. `evolved_math_library/` — a real progressive-loading bundle

### Where it comes from

| | |
| :-- | :-- |
| Task | LiveMath (competition-style mathematics, single answer) |
| Evolution | SkillOpt, 6 generations **per topic**, each topic evolved **independently** |
| Source | `results/skillopt_topics/<topic>/best_skill.md` |
| Topics | `algebra`, `geometry`, `number_theory`, `combinatorics` |

Each branch is the best skill its own evolution run produced, copied byte-for-byte.
Only the root document and its four routing lines were written for this example;
all behavioural content is evolved output.

### Why the branches are genuinely independent

This is the property that makes it a progressive-loading bundle rather than a pile
of versions of one file. The four branches cover **different mathematics**, and
each has a real activation condition an agent can evaluate:

```text
SKILL.md                        always loaded: the shared rule + the reference index
├── references/algebra.md       when the problem involves polynomials, equations, sequences, sums
├── references/geometry.md      when the problem involves triangles, circles, areas, angles
├── references/number_theory.md when the problem involves primes, divisors, modular arithmetic
└── sub/SKILL.md                when the problem involves counting or combinatorics
```

A run loads the root plus **one** branch, never all four. Algebra content is not
useful for a geometry problem, so the branches are not substitutes for each other —
which is exactly why deleting text from a branch is dangerous and why the entry
contracts matter.

The root and `sub/SKILL.md` both declare `name` and `description`, so both are
**public** entries a host can invoke directly. The three references are `private`:
they are only ever reached through the root.

### Where the redundancy comes from

The four runs evolved separately from the same seed, so each independently kept its
own copy of the shared core. Measured on the shipped files
([`evolved_math_library_redundancy.json`](evolved_math_library_redundancy.json)):

| Metric | Value |
| :-- | --: |
| Behaviour-bearing lines | 14 |
| Distinct lines | 8 |
| **Duplicate rate** | **42.9%** |
| Lines present in **every** branch | 2 |

The two lines every branch carries are the evolved core:

- *"Read the problem carefully and solve it step by step."*
- *"End your reply with the final result on its own line as `\boxed{...}`."*

No run copied them from another; each learned them on its own. That is the
redundancy cross-file compression is for.

### Measured result: compression with no loss of effect

Deterministic run, no model calls:

| Measure | Before | After | Change |
| :-- | --: | --: | --: |
| Deployment text (tokens) | 693 | 632 | **−8.8%** |
| Per-run context, mean path (tokens) | 315 | 296 | **−6.0%** |
| Knowledge retention | — | **1.0000** | nothing lost |
| Routing fidelity (4 pairs) | 1.000 | **1.000** | all preserved |
| Public-entry audit | — | **PASS** | both entries callable |

The same bundle was also evaluated on **27 real LiveMath problems** with
deterministic grading (boxed answer + sympy) in `results/solve_eval`. The files
shipped here are **byte-identical** to the ones used in that evaluation. Accuracy
did not degrade — the compressed condition scored **at or above** the uncompressed
bundle (0.407 vs 0.333) while keeping routing fidelity at 1.000, whereas root-only
and per-file compression dropped routing fidelity to 0.000 on the same bundle.

### Read this honestly

8.8% is a real number for a bundle like this, and it is *supposed* to be modest.
Each branch here is short and already lean, so there is little to remove beyond the
shared core. Large savings require an artifact that has actually accumulated bloat,
which is what the second example shows. Reporting 8.8% here and 29.1% there is the
honest description of both regimes; a single headline number for "skill
compression" would be misleading.

---

## 2. `evolved_livemath_skill.md` — a long-evolved single document

| | |
| :-- | :-- |
| Task | LiveMath |
| Evolution | Append-only, Reflexion-style, **17 rounds** (`round_00` … `round_16`) |
| Source | `results/zipwrite_test/qwen3.7-max/normal_skills/round_16.md` |
| Shipped snapshot | `round_16` — the final state, copied verbatim |

This is one skill document after long append-only evolution: every round appended
what the agent had just learned, with no step that noticed a lesson was already
written. The result is a document whose output-format section restates the same
constraint several times with accumulating qualifiers.

Measured with `compress_demo.py`:

| Measure | Value |
| :-- | --: |
| Original | 1096 tokens |
| Compressed | 777 tokens |
| **Remaining ratio** | **0.7089** (**−29.1%**) |

Note that only 7.7% of its lines are *exact* duplicates. The remaining saving comes
from near-duplicate restatement — the same obligation expressed several ways — which
is why a shortest-cover objective finds far more than a string-equality deduplicator
would.

---

## Reproducing these examples

Both are regenerated from the research repository by `make_opensource_example.py`,
which is deterministic: the same sources always produce the same files.

## What one example can and cannot establish

These files demonstrate the *mechanism* — which resources carry duplicated
obligations, what compression removes, which entries the audit protects, and what a
transient view costs. They are not an evaluation. Compression rates depend heavily
on how an artifact was produced, so aggregate claims belong to the paper's
evaluation across benchmarks, models, and evolution runs, not to a demo.
