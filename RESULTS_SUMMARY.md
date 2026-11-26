# MarketMe — Results Summary

Implementation and evaluation for the COMP 380 course project (Japheth
Oyewale, solo). Everything here was computed by running the code in
`implementation/` on 30 synthetic business profiles — no number below was
hand-written. Full data: `results/results.json`,
`results/results_per_profile.csv`, `results/results_aggregates.csv`;
every audit and claim verdict: `implementation/data/audits.json`.

## Headline numbers

| Metric | Grounded (evidence + citations) | Baseline (no evidence) |
|---|---|---|
| Claims checked | 173 | 360 |
| Supported | 173 (100.0%) | 51 (14.2%) |
| Contradicted | 0 | 129 |
| Unverifiable (no checkable assertion) | 0 | 180 |
| **Factuality** (% claims verified supported) | **100.0%** | **14.2%** |
| **Hallucination rate** (contradicted + unverifiable) | **0.0%** | **85.8%** |
| Usefulness, pairwise wins (of 30 pairs) | **30 wins (100%)** | 0 wins, 0 ties |
| Voice match (own voice beats mismatched voice) | **30/30 (100%)** | — |

Usefulness was scored by a rule-based automated proxy on fixed criteria
(specificity: concrete numbers tied to named evidence; actionability:
concrete actions with an owner and a timeframe). It is a proxy, not a
human or LLM judgement — the LLM judge is the planned paid-path
cross-check. Voice-match closeness: mean 0.371 for the own-voice post vs
0.298 for the mismatched-voice post (median margin 0.043 — a real but
thin gap).

## Breakdown by tier

| Tier | Grounded factuality | Grounded hallucination | Baseline factuality | Baseline hallucination | Mean audit score (/100) |
|---|---|---|---|---|---|
| Strong (n=10) | 100.0% | 0.0% | 17.5% | 82.5% | 95.2 (range 84–100) |
| Average (n=10) | 100.0% | 0.0% | 16.7% | 83.3% | 61.2 (range 54–71) |
| Neglected (n=10) | 100.0% | 0.0% | 8.3% | 91.7% | 24.6 (range 18–28) |

Two patterns worth reporting: the baseline hallucinates worst exactly
where evidence is thinnest (neglected tier, 91.7%), and the audit scores
separate the tiers cleanly (95 / 61 / 25), which is a sanity check that
the synthetic tiers behave as designed. The baseline's 51 supported
claims are mostly the one trivially true claim per audit ("You run a
local restaurant business…") plus 21 cases where an invented claim
happened to be right (e.g. claiming online booking exists when the
business does have it) — the verifier caught both kinds honestly.

## Example findings (one per tier, with evidence citations)

**Strong — Maple & Main Kitchen, restaurant, overall score 99/100.**
The grounded audit found little to fix: "You reply to 89% of your
reviews — customers see that you listen. [E4]" and "You post about 5.8
times a week, so the feed never goes quiet. [E2]" Its only win was to
hold the rhythm: "Keep the posting rhythm you have and reply to every
new review within 48 hours this week. [E2, E4]" The baseline for the
same business invented a lower follower count and a weaker rating than
the business actually has — flattery in the wrong direction, still wrong.

**Average — The Copper Skillet, restaurant, overall score 62/100.**
Grounded: "Your website has only 2 of the 5 basic features — missing:
contact form, opening hours, photo gallery. [E5]" and "Your average
rating is 3.8 stars — below the 4-star line most customers filter on.
[E4]" The win that follows is concrete: "Add the missing basics to your
website this month: contact form, opening hours, photo gallery. [E5]"
The baseline instead said "Your online booking is easy to find and works
well" — this business does have booking, so that one accidentally
passed, but it also claimed a 4.4-star rating (actual 3.8) and an 82%
review response rate (actual 42%).

**Neglected — Noodle House on 8th, restaurant, overall score 24/100.**
Grounded: "Only 7% of your reviews get a reply. [E4]", "You post about
0.1 times a week — the feed looks abandoned. [E2]", "Your last post was
107 days ago. [E2]", "Your bio is 0 characters long. [E3]" Wins: reply
to the 5 oldest unanswered reviews this week, post 3 times next week,
rewrite the bio today. The baseline for the same business claimed 3.1
posts a week (actual 0.1), a 4.0-star rating (actual 3.4), a 47%
response rate (actual 7%), 700 followers (actual 93), and an online
booking system that does not exist — 5 invented specifics in one audit,
all 5 contradicted, plus 6 vague claims ("Engage more with your
audience") that assert nothing checkable at all.

## What worked

- **Grounding eliminates hallucination in this setup.** 173/173 grounded
  claims verified against the data; the citation-enforcement step rejected
  nothing because the generator only emits cited claims (0 rejections in
  30 audits), and the verifier independently confirmed every one.
- **The gap is biggest where it matters most.** Neglected businesses —
  the ones most likely to buy an audit — are where the baseline is most
  wrong (91.7% hallucination) and where grounded findings are most
  specific (8 claims per audit on average, vs 4 for strong profiles).
- **Voice is recoverable.** Signature phrases and vocabulary were
  recovered from the sample posts in 30/30 profiles, and a post generated
  from the extracted voice profile was closer to the business's own posts
  than a mismatched-voice post in 30/30 cases.
- **The pipeline is genuinely pluggable.** The same code runs the
  zero-cost local path and the paid OpenAI-compatible path; the paid
  provider enforces its $20 cap and logs every call, and no paid call has
  been made.

## What didn't work (or worked weakly)

- **The voice profiler's tone label is unreliable.** It matched the
  planted voice archetype in only 7/30 profiles — the tone lexicons
  overlap (e.g. "fresh" scores for several tones), so the label is often
  wrong even when the vocabulary and signature phrases are right. The
  voice-match result stands because it uses the full voice profile, not
  the tone label alone, but the tone classifier needs better features.
- **The voice-match margin is thin.** Median closeness gap 0.043
  (own 0.371 vs mismatched 0.298). With short generated posts and a
  Jaccard-based metric, the signal is real but small; a human judgement
  or longer generated samples would be a stronger test.
- **The usefulness judge is a proxy, and it favours the grounded side
  by construction.** It only credits numbers that carry an evidence
  citation, which is the right rule, but it means the 30/30 win rate is
  partly a consequence of the metric design. The LLM-judge cross-check
  (paid path) is the honest next step before claiming this strongly in
  the report.
- **Grounded 100% is a ceiling, not a prediction.** Claims are generated
  from ground truth and citation-checked, so 100% is what the design
  guarantees. A real LLM writing grounded prose would likely score lower;
  the experiment measures the gap grounding creates, not a deployable
  accuracy figure.
- **One verifier blind spot was found and fixed.** The verifier checks
  each claim's assertion, not the prose around it: an early website claim
  said "no booking link" for a business that has one, while its assertion
  (fewer than 3 features) passed. Claim wording now names only features
  verified missing. Any future claim template needs the same check.

## Limits (for the report's limitations section)

- All 30 profiles are synthetic by design; nothing here generalises to
  real businesses beyond the resemblance of the synthetic tiers.
- No LLM was called in the default run; audit prose is deterministic
  template generation by the agent, and the usefulness judge is a
  rule-based proxy. Both are labelled as such wherever they appear.
- No human evaluation was done (the proposal allowed an opportunistic
  3–5 person check; it was not run).
- The dataset's voice archetypes are planted and consistent by
  construction, which flatters the voice profiler; real business voices
  are messier.

## How to reproduce

```bash
cd implementation
python3 dataset.py    # regenerates data/profiles.json (seed 380)
python3 evaluate.py   # reruns everything, rewrites ../results/
```

## Files for the report writer

- This summary: `RESULTS_SUMMARY.md`
- Numbers: `results/results.json`, `results/results_per_profile.csv`,
  `results/results_aggregates.csv`
- Charts: `results/chart_hallucination.png` (hallucination rate by tier
  and variant), `results/chart_factuality.png` (factuality by tier and
  variant)
- Every audit, claim, and verdict: `implementation/data/audits.json`
- Method and paid-provider instructions: `implementation/README.md`
- Code: `implementation/dataset.py`, `implementation/pipeline.py`,
  `implementation/model_provider.py`, `implementation/evaluate.py`
