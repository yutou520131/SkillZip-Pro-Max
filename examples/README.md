# Examples

Three real examples. The two evolved ones are verbatim output of
self-evolution runs. Full provenance and every measured number is in
[`evolved_math_library_PROVENANCE.md`](evolved_math_library_PROVENANCE.md).

| Example | What it is | Measured saving | Fidelity |
| :-- | :-- | --: | :-- |
| [`evolved_math_library/`](evolved_math_library/) | **Real progressive-loading bundle.** Four topic specialists (algebra / geometry / number theory / combinatorics), each evolved independently with SkillOpt | −8.8% deploy, −6.0% per-run | retention **1.000**, routing **1.000** |
| [`evolved_livemath_skill.md`](evolved_livemath_skill.md) | **Real long-evolved document.** One skill after 17 rounds of append-only evolution | **−29.1%** | audit-restored, no dangling refs |
| [`minimal_bundle/`](minimal_bundle/) | Hand-written, deliberately tiny smoke fixture | ~0% (correctly) | — |

## The bundle: `evolved_math_library/`

```bash
python lifecycle_demo.py     # runs on this bundle by default
```

This is the example to judge the bundle behaviour by, because its branches are
genuinely independent rather than versions of one document:

```text
SKILL.md                        always loaded: shared rule + reference index   (public)
├── references/algebra.md       polynomials, equations, sequences, sums        (private)
├── references/geometry.md      triangles, circles, areas, angles             (private)
├── references/number_theory.md primes, divisors, modular arithmetic          (private)
└── sub/SKILL.md                counting and combinatorics                     (public)
```

A run loads the root plus **one** branch. Algebra text does not help a geometry
problem, so the branches are not interchangeable — which is precisely why removing
text from a branch is risky and why entry contracts exist.

The redundancy is emergent: the four topics were evolved in **separate** runs from
the same seed, so each independently kept its own copy of the shared core (42.9%
duplicate lines; 2 lines appear in all four branches). Nobody copied them between
files.

**Effect preservation is verified, not assumed.** Compression keeps knowledge
retention at 1.000 and routing fidelity at 1.000, both public entries stay
callable, and the identical bundle scored **0.407 vs 0.333** for uncompressed on 27
real LiveMath problems with deterministic sympy grading.

## The document: `evolved_livemath_skill.md`

```bash
python compress_demo.py      # runs on this file by default
```

One skill document after 17 rounds of append-only evolution. Because every round
appended what it had just learned without checking whether it was already written,
the output-format section restates the same constraint several times with growing
qualifiers. That is where the **29.1%** saving comes from.

Only 7.7% of its lines are *exact* duplicates, so most of the saving is from
near-duplicate restatement — which a string-equality deduplicator would miss and a
shortest-cover objective finds.

## The fixture: `minimal_bundle/`

A tiny hand-written bundle (root, one subskill, three references, one script) so you
can read the whole format at once and so the tests have a fast fixture. It has
almost no redundancy, so **compression correctly reports little or no saving** — the
right answer for tidy input, not a failure. Paired with
[`minimal_environment.json`](minimal_environment.json), which shows the
environment-contract format.

## Why the two savings differ so much

8.8% on the bundle and 29.1% on the document are both reasonable, and the gap is the
point rather than an inconsistency:

- The bundle's branches are **short and already lean**, so beyond the shared core
  there is little to remove. Its value is that compression is *safe* here —
  retention and routing stay perfect and both public entries stay callable.
- The document has **accumulated real bloat** over 17 rounds, so there is a lot to
  remove.

A single headline number for "skill compression" would hide this. How much can be
removed depends on how the artifact was produced, which is why aggregate claims
belong to the paper's evaluation across benchmarks, models, and evolution runs — not
to a demo.
