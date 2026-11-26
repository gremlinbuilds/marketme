# MarketMe — AI Marketing Audits for Local Businesses

An evidence-grounded, three-stage AI pipeline that audits a local business's
online presence and writes marketing recommendations where **every claim is
tied to evidence** — built to measure how much grounding actually reduces
hallucination versus an ungrounded baseline.

## Results (30 synthetic business profiles, computed by running the code)

| Metric | Grounded (evidence + citations) | Baseline (no evidence) |
|---|---|---|
| Claims checked | 173 | 360 |
| Factuality (% claims verified) | **100.0%** | **14.2%** |
| Hallucination rate | **0.0%** | **85.8%** |
| Usefulness, pairwise wins | **30/30** | 0/30 |
| Voice match (own voice wins) | **30/30** | — |

Full numbers: [RESULTS_SUMMARY.md](RESULTS_SUMMARY.md) · raw data in `results/`

![Hallucination by tier](results/chart_hallucination.png)

## How it works

1. **Scout** — assembles a structured presence record and labels every
   observation with an evidence ID.
2. **Voice profiler** — computes tone, vocabulary, signature phrases and
   consistency from the business's own posts.
3. **Audit writer** — generates the audit; a claim verifier then checks every
   claim against the evidence record.

## Run it (zero-cost, deterministic)

```bash
cd implementation
python3 dataset.py    # regenerates data/profiles.json (seed 380)
python3 evaluate.py   # runs 30 profiles x 2 variants, writes ../results/
```

Python 3 standard library only (plus matplotlib for charts). No API key, no
network, no spend. An optional paid OpenAI-compatible provider is pluggable
via `model_provider.py` for a real-model cross-check.

*COMP 380 (Intro Artificial Intelligence) course project — Japheth Oyewale, solo.*
