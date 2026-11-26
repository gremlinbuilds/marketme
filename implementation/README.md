# MarketMe — Implementation

Three-stage audit pipeline (scout → voice profiler → audit writer) plus a
grounded-vs-baseline evaluation, built for the COMP 380 course project
"MarketMe: AI Marketing Audits for Local Businesses" (Japheth Oyewale, solo).

## How to rerun (zero-cost, default)

```bash
cd implementation
python3 dataset.py    # regenerates data/profiles.json (deterministic, seed 380)
python3 evaluate.py   # runs all 30 profiles x 2 variants, writes ../results/
```

Python 3, standard library only, plus matplotlib for the charts.
No network, no API key, no spend. Rerunning reproduces the same numbers.

## Files

| File | What it is |
|---|---|
| `dataset.py` | Generates the 30 synthetic profiles → `data/profiles.json` |
| `model_provider.py` | Pluggable `ModelProvider`: local (default) + paid OpenAI-compatible |
| `pipeline.py` | Scout, voice profiler, scoring, audit writer, claim verifier |
| `evaluate.py` | Evaluation runner: factuality, usefulness, voice match + charts |
| `data/profiles.json` | 30 profiles: 6 types × 5, 10 per tier, 5–8 posts each |
| `data/audits.json` | All 60 audits with every claim and its verification verdict |
| `../results/` | `results.json`, `results_per_profile.csv`, `results_aggregates.csv`, charts |

## How it works

**Stage 1 — Scout.** Assembles the structured presence record from a
profile and labels every observation with an evidence ID (E1 platforms and
followers, E2 cadence/recency, E3 bio, E4 reviews, E5 website, E6 sample
posts, E7 profile photo, E8 opening hours).

**Stage 2 — Voice profiler.** Computes tone (lexicon scoring), top
vocabulary, signature phrases (repeated 2–3 word sequences), sentence
length, emoji/exclamation/question rates, and a consistency score from the
sample posts. Everything is computed from the text.

**Stage 3 — Audit writer.** Produces a structured audit: five 0–100
sub-scores (posting, completeness, reviews, website, voice), what is
working, what is not, and three easiest wins. In the **grounded** variant
every claim is built from the presence record, carries evidence citations,
and carries a machine-checkable assertion; any claim without a citation is
rejected and dropped (rejections are counted). In the **baseline** variant
the writer sees only the business name and type: it invents
plausible-looking specifics and makes vague, uncited claims. Every invented
specific is recorded in the audit's `invented_specifics` list so the
hallucination check is real.

**Verifier.** Every claim is machine-checked against the profile ground
truth (`supported` / `contradicted` / `unverifiable`). Nothing in an audit
is taken on trust.

## Generation method — read this before citing the numbers

There is **no LLM API key and no external API call in the default run**.
Audit prose is produced by the agent as deterministic claim templates
filled with the profile's real numbers (grounded) or deliberately invented
numbers (baseline), rendered through the active `ModelProvider`. The
default provider is local and rule-based — it is **not a language model**
and must never be described as one. The grounded 100% factuality is
therefore a property of this design (claims are generated from ground
truth and citation-checked), not proof that a real LLM would score 100%.
The baseline's 85.8% hallucination rate is likewise a property of a
writer that never sees the evidence. What the experiment genuinely shows
is the size of the gap grounding creates, and that the gap is largest
where the evidence is thinnest (neglected tier).

## Metrics (all computed by `evaluate.py`)

- **Factuality** = % of audit claims verified `supported` against ground truth.
- **Hallucination rate** = % of claims `contradicted` or `unverifiable`.
- **Usefulness** = pairwise preference, grounded vs baseline, on fixed
  criteria — specificity (concrete numbers tied to named evidence) and
  actionability (concrete actions with an owner and a timeframe). With the
  local provider this is a **rule-based automated proxy**, labelled as
  such in the results; it is not a human or LLM judgement.
- **Voice match** = a post generated from the extracted voice profile is
  closer to the business's own posts than a post from a mismatched
  profile's voice, where closeness = 0.6 × lexical Jaccard on content
  words + 0.4 × style similarity (emoji rate, exclamation rate, sentence
  length). Mismatched voice = the first other profile with a different
  detected tone (deterministic).

## Paid provider (opt-in only)

The pipeline is pluggable: `model_provider.py` defines a `ModelProvider`
interface with two implementations. The paid one is OpenAI-compatible and
changes only the prose rendering and the pairwise judge (real LLM
generation and LLM-as-judge per Zheng et al. 2023) — never the claim
facts, the scoring, or the verifier.

Enable it with environment variables only:

```bash
export MARKETME_PROVIDER=openai
export MARKETME_API_KEY="<your key>"     # never put a key in code or any file
export MARKETME_MODEL="gpt-4o-mini"      # optional, this is the default
export MARKETME_SPEND_CAP_USD=20         # optional, default $20
python3 evaluate.py --provider openai
```

Guardrails, all in `model_provider.py`:

- The key is read **only** from `MARKETME_API_KEY` (or `OPENAI_API_KEY`).
  It is never hardcoded, never written to any file, and never logged.
- Every call is logged to `data/paid_calls_log.jsonl` with model, tokens
  in/out, and estimated cost (no key, no prompt contents).
- A **hard spend cap** (default $20) is enforced before each call: if the
  worst-case cost of the call would exceed the cap, the call is refused
  and `SpendCapReached` is raised. The cap is read from the log, so it
  holds across runs.
- The zero-cost local run stays the primary deliverable; the paid path is
  a cross-check, not a dependency. **No paid API call has been made in
  this project so far.**

## Honest limits

- Profiles are synthetic by design; results generalise to real businesses
  only as far as the synthetic tiers resemble them.
- The usefulness judge is a rule-based proxy in the default run; the LLM
  judge is the planned cross-check (paid path).
- The voice profiler's tone label agreed with the planted voice archetype
  in only 7/30 profiles (lexicon overlap, e.g. "fresh" matching several
  tones). Signature phrases and vocabulary were recovered in 30/30, and
  the voice-match experiment (which uses the full voice profile, not just
  the tone label) succeeded in 30/30 — but with a small median margin
  (0.043), so the voice result is real but thin.
- The verifier checks each claim's assertion; it cannot catch prose that
  goes beyond its assertion. One such case was found and fixed during
  development (a website claim naming a missing feature that was actually
  present); claim wording now names only features verified missing.
- The grounded writer only emits claims the evidence supports, so its
  audits are shorter (173 claims total) than the baseline's (360).
