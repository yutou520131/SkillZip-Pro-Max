<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.png">
  <img src="assets/logo.png" alt="SkillZip Pro Max logo" width="132">
</picture>

# SkillZip Pro Max

**Bridging the Last Gap from Skill Compression<br/>to Real Billing Cost Savings for Self-Evolving Agents**

<p>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/License-Apache%202.0-blue.svg"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.8%2B-3776AB.svg?logo=python&logoColor=white">
  <img alt="Dependencies" src="https://img.shields.io/badge/core%20dependencies-none%20(stdlib)-success.svg">
  <img alt="Harness" src="https://img.shields.io/badge/agent%20harness-unchanged-success.svg">
  <img alt="Status" src="https://img.shields.io/badge/status-research%20release-orange.svg">
</p>


</div>

---


## Overview

A production agent skill is a **bundle**: a root `SKILL.md` loaded at activation,
plus references, schemas, scripts, assets, and nested subskills disclosed only
along the execution path that needs them. As the agent evolves, lessons and
exceptions accumulate and repeat existing instructions, inflating both the
deployed text and the per-request input charge.

[SkillZip Pro](https://arxiv.org/abs/2608.30785) compresses such a bundle without
changing the agent harness, preserving loading routes and public entries.
**SkillZip Pro Max** keeps that structural kernel and asks the next question:
*which faithful representation costs least to serve?* Token count alone is not
the answer, because inference engines reuse key--value states for matching
request prefixes and cached tokens are billed at a discount.

SkillZip Pro Max adds three cache-aware capabilities on top of the Pro kernel:

1. **A request ledger and serving-cost objective.** Complete assembled requests
   are tokenized and replayed against a declared cache profile; each candidate is
   priced as `U + rho*H` (new tokens at unit price, cached hits at price `rho`)
   plus its incremental build cost. Selection is evaluation-free: it reads only
   skill text, request scenarios, and the cache profile — never tasks or rewards.
2. **Cache-friendly rendering.** Unguarded instruction lines repeated in *every*
   private branch are hoisted into the common root prefix, so one cached copy
   serves all routes. The move is accepted only when it raises the cache hit rate
   without raising serving cost; partially shared and guarded lines stay in their
   legal scope.
3. **A selective repack gate.** Every source patch is applied immediately to the
   current representation; optional recompression is published only when replay
   of the remaining declared workload shows that the forecast saving covers the
   rebuild and cache-migration cost. Prefix-stable updates keep the cached root
   reusable across versions.

Two properties are structural, not configurable:

- 🔒 **Evaluation-free.** Compression reads only skill text and declared request
  scenarios; it cannot overfit to an evaluation set.
- 🛡️ **Never inflates / never regresses.** The verbatim source and the valid
  incumbent are always candidates. A candidate ships only if it passes the
  cross-file contract audit and does not cost more than the incumbent.

The output remains an ordinary directory of Markdown files with ordinary
relative links: no resolver, no hook, no protocol change.

## Deployment modes

| | One-shot | Continual |
| :-- | :-- | :-- |
| **Persistent** | Compile a complete canonical bundle | Apply patches, update affected artifacts, optionally repack |
| **Transient** | Build an entry-specific disposable view | Reuse valid views; invalidate and rebuild affected views |

## Quick start

The deterministic path needs no third-party packages and no API key:

```bash
python compress_demo.py                   # one-shot compression (deterministic, no key)
python lifecycle_demo.py                  # bundle lifecycle + selective repack (no key)
python -m unittest discover -s tests -v   # core test suite
```

Both demos run the fully deterministic path by default (no network, no key).
To compress your own bundle with the Pro Max publish pipeline, call
`promax.compress_promax(source_dir, output_dir)` as shown below.

Optional model-assisted stages (contract extraction, relation checking, structural
audit) call an OpenAI-compatible endpoint. Supply the key at runtime through the
`SKILLZIP_API_KEY` environment variable and the model through `SKILLZIP_MODEL`.

```python
from skillzip import promax
from skillzip.lifecycle import compress_persistent

# One-shot Pro Max publish: cache-aware selection + prefix-stable hoisting.
report = promax.compress_promax("examples/minimal_bundle", "/tmp/promax_out",
                                read_price=0.1, capacity_tokens=2000)
print(report["cache"])                 # serving cost / hit rate of published bundle
print(report["cache_friendly_render"])  # shared-prefix hoisting decision

# Continual publication with the selective repack gate.
compress_persistent("examples/minimal_bundle", "/tmp/promax_live")
```


## Citation

If you find this work useful, please cite our paper:

> **SkillZip Pro Max: Bridging the Last Gap from Skill Compression to Real
> Billing Cost Savings for Self-Evolving Agents.**

```bibtex
@article{skillzippromax2026,
  title         = {SkillZip Pro Max: Bridging the Last Gap from Skill Compression
                   to Real Billing Cost Savings for Self-Evolving Agents},
  author        = {Bai, Xiaofan and Lin, Hongqiang and Liu, Chao and
                   Zhang, Yantao and Jin, Xuan and Cao, Xipeng and Li, Yuhong},
  year          = {2026},
  note          = {arXiv preprint}
}
```

## License

Released under the [Apache License 2.0](LICENSE).

```text
Copyright 2026 Alibaba Group
```

