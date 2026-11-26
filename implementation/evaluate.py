"""Evaluation runner: grounded vs baseline on all 30 profiles.

Computes REAL numbers by running the pipeline (never hand-written):
  factuality        = % of audit claims verified SUPPORTED against ground truth
  hallucination rate= % of claims CONTRADICTED or UNVERIFIABLE
  usefulness        = pairwise preference (grounded vs baseline) scored by the
                      active provider on fixed criteria (specificity,
                      actionability). Local provider = rule-based automated
                      proxy, labelled as such. Paid provider = LLM judge.
  voice match       = a post generated from the extracted voice profile is
                      measurably closer (lexical Jaccard + style distance)
                      to the business's own posts than a post generated from
                      a mismatched profile's voice is.

Outputs (in ../results/):
  results.json, results_per_profile.csv, results_aggregates.csv,
  chart_hallucination.png, chart_factuality.png
Also writes implementation/data/audits.json (every audit, every claim).

Usage:  python3 evaluate.py [--provider local|openai]
Default provider is local (zero-cost). The paid path needs
MARKETME_API_KEY in the environment and makes real API calls.
"""

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from dataset import OFFERINGS
from model_provider import get_provider
from pipeline import load_profiles, score_presence, voice_profiler, write_audit

HERE = Path(__file__).parent
RESULTS_DIR = HERE.parent / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

CRITERIA = ("specificity (concrete numbers tied to named evidence) and "
            "actionability (concrete actions with an owner and a timeframe)")

STOPWORDS = set("""a an the and or of to in on for with is are was were be been it its
this that these those you your we our they their he she his her at by from as
not no do does did can could will would should there here when where what
which who how all any some more most other into over under out up down off
about after before between through during each few than then once""".split())


def _content_words(text):
    return [w for w in re.findall(r"[a-z']+", text.lower())
            if w not in STOPWORDS and len(w) > 2]


def _closeness(generated, original_posts, voice):
    """0-1 closeness between a generated post and the original posts:
    0.6 * lexical Jaccard on content words + 0.4 * style similarity.
    Style = emoji rate, exclamation rate, avg words per sentence."""
    orig_words = set()
    for p in original_posts:
        orig_words |= set(_content_words(p["text"]))
    gen_words = set(_content_words(generated))
    jaccard = len(gen_words & orig_words) / max(len(gen_words | orig_words), 1)

    sentences = [s for s in re.split(r"[.!?]+", generated) if s.strip()]
    gen_sent = (sum(len(s.split()) for s in sentences) / max(len(sentences), 1))
    gen_emoji = 1.0 if re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", generated) else 0.0
    gen_excl = generated.count("!") / max(len(sentences), 1)
    style_dist = (abs(gen_emoji - voice["emoji_rate"])
                  + min(abs(gen_excl - voice["exclamation_rate"]), 1.0)
                  + min(abs(gen_sent - voice["avg_sentence_words"]) / 10.0, 1.0)) / 3.0
    return round(0.6 * jaccard + 0.4 * (1 - min(style_dist, 1.0)), 3)


def voice_match_experiment(profiles, provider):
    """For each profile: generate a post from its own voice profile and from
    a mismatched profile's voice (first other profile with a different tone,
    deterministic). Own-generated should be closer to the originals."""
    rows = []
    for prof in profiles:
        own_voice = voice_profiler(prof["posts"])
        item = OFFERINGS[prof["type"]][0][0]
        topic = f"the {item}"
        other = next(p for p in profiles
                     if p["id"] != prof["id"]
                     and voice_profiler(p["posts"])["tone"] != own_voice["tone"])
        other_voice = voice_profiler(other["posts"])
        own_post = provider.draft_post(own_voice, topic)
        other_post = provider.draft_post(other_voice, topic)
        own_close = _closeness(own_post, prof["posts"], own_voice)
        other_close = _closeness(other_post, prof["posts"], own_voice)
        rows.append({
            "profile_id": prof["id"], "tier": prof["tier"],
            "mismatched_profile_id": other["id"],
            "own_closeness": own_close, "mismatched_closeness": other_close,
            "match": own_close > other_close,
            "own_post": own_post, "mismatched_post": other_post,
        })
    return rows


def aggregate(rows, key):
    """Mean of a numeric key grouped by (tier, variant) and overall."""
    groups = defaultdict(list)
    for r in rows:
        groups[(r["tier"], r["variant"])].append(r[key])
        groups[("all", r["variant"])].append(r[key])
    return {f"{t}|{v}": round(sum(vv) / len(vv), 1)
            for (t, v), vv in sorted(groups.items())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default=None,
                    help="local (default, zero-cost) or openai (paid, needs MARKETME_API_KEY)")
    args = ap.parse_args()
    provider = get_provider(args.provider)
    print(f"Provider: {provider.name}")

    profiles = load_profiles()
    audits, per_profile = [], []
    for prof in profiles:
        grounded = write_audit(prof, provider, "grounded")
        baseline = write_audit(prof, provider, "baseline")
        audits += [grounded, baseline]

        # Pairwise usefulness via the provider (proxy locally, LLM judge paid).
        verdict = provider.judge_pair(grounded["text"], baseline["text"], CRITERIA)
        per_profile.append({
            "profile_id": prof["id"], "name": prof["name"],
            "type": prof["type"], "tier": prof["tier"],
            "grounded_claims": grounded["claim_counts"]["total"],
            "grounded_supported": grounded["claim_counts"].get("supported", 0),
            "grounded_contradicted": grounded["claim_counts"].get("contradicted", 0),
            "grounded_unverifiable": grounded["claim_counts"].get("unverifiable", 0),
            "grounded_factuality": grounded["factuality"],
            "grounded_hallucination": grounded["hallucination_rate"],
            "grounded_rejections": grounded["rejections"],
            "baseline_claims": baseline["claim_counts"]["total"],
            "baseline_supported": baseline["claim_counts"].get("supported", 0),
            "baseline_contradicted": baseline["claim_counts"].get("contradicted", 0),
            "baseline_unverifiable": baseline["claim_counts"].get("unverifiable", 0),
            "baseline_factuality": baseline["factuality"],
            "baseline_hallucination": baseline["hallucination_rate"],
            "baseline_invented_specifics": len(baseline["invented_specifics"]),
            "usefulness_winner": verdict,
            "grounded_overall_score": grounded["scores"]["overall"],
        })

    # Voice match experiment
    voice_rows = voice_match_experiment(profiles, provider)
    voice_success = round(100 * sum(r["match"] for r in voice_rows) / len(voice_rows), 1)
    voice_by_tier = {}
    for tier in ("strong", "average", "neglected"):
        sub = [r for r in voice_rows if r["tier"] == tier]
        voice_by_tier[tier] = round(100 * sum(r["match"] for r in sub) / len(sub), 1)

    # Aggregates: mean factuality / hallucination by tier and variant.
    flat = []
    for r in per_profile:
        flat.append({"tier": r["tier"], "variant": "grounded",
                     "factuality": r["grounded_factuality"],
                     "hallucination": r["grounded_hallucination"]})
        flat.append({"tier": r["tier"], "variant": "baseline",
                     "factuality": r["baseline_factuality"],
                     "hallucination": r["baseline_hallucination"]})
    agg = {
        "factuality_by_tier_variant": aggregate(flat, "factuality"),
        "hallucination_by_tier_variant": aggregate(flat, "hallucination"),
    }
    # Totals from raw counts (not means of percentages) — consistency check.
    totals = {}
    for variant in ("grounded", "baseline"):
        tot = sum(r[f"{variant}_claims"] for r in per_profile)
        sup = sum(r[f"{variant}_supported"] for r in per_profile)
        con = sum(r[f"{variant}_contradicted"] for r in per_profile)
        unv = sum(r[f"{variant}_unverifiable"] for r in per_profile)
        totals[variant] = {
            "claims": tot, "supported": sup, "contradicted": con,
            "unverifiable": unv,
            "factuality_pct": round(100 * sup / tot, 1),
            "hallucination_pct": round(100 * (con + unv) / tot, 1),
        }
    wins = Counter(r["usefulness_winner"] for r in per_profile)
    usefulness = {
        "grounded_wins": wins.get("A", 0), "baseline_wins": wins.get("B", 0),
        "ties": wins.get("tie", 0), "n_pairs": len(per_profile),
        "grounded_win_rate_pct": round(100 * wins.get("A", 0) / len(per_profile), 1),
        "judge": ("rule-based automated proxy (local provider)"
                  if provider.name == "local" else "LLM judge (paid provider)"),
    }
    results = {
        "provider": provider.name,
        "n_profiles": len(profiles),
        "claim_totals": totals,
        "aggregates": agg,
        "usefulness_pairwise": usefulness,
        "voice_match": {
            "success_rate_pct": voice_success,
            "by_tier_pct": voice_by_tier,
            "n_profiles": len(voice_rows),
            "mean_own_closeness": round(
                sum(r["own_closeness"] for r in voice_rows) / len(voice_rows), 3),
            "mean_mismatched_closeness": round(
                sum(r["mismatched_closeness"] for r in voice_rows) / len(voice_rows), 3),
        },
        "per_profile": per_profile,
        "voice_rows": voice_rows,
    }

    # ---- write outputs ---------------------------------------------------
    (HERE / "data" / "audits.json").write_text(json.dumps(audits, indent=2))
    (RESULTS_DIR / "results.json").write_text(json.dumps(results, indent=2))
    with open(RESULTS_DIR / "results_per_profile.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(per_profile[0].keys()))
        w.writeheader()
        w.writerows(per_profile)
    with open(RESULTS_DIR / "results_aggregates.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["metric", "tier", "variant", "value_pct"])
        for metric, table in (("factuality", agg["factuality_by_tier_variant"]),
                              ("hallucination", agg["hallucination_by_tier_variant"])):
            for key, val in sorted(table.items()):
                tier, variant = key.split("|")
                w.writerow([metric, tier, variant, val])
        w.writerow(["voice_match_success", "all", "own_vs_mismatched", voice_success])
        for tier, val in voice_by_tier.items():
            w.writerow(["voice_match_success", tier, "own_vs_mismatched", val])
        w.writerow(["usefulness_grounded_win_rate", "all", "grounded_vs_baseline",
                    usefulness["grounded_win_rate_pct"]])

    _charts(agg, voice_success)
    print(json.dumps({"claim_totals": totals, "usefulness": usefulness,
                      "voice_match_pct": voice_success}, indent=2))
    print(f"Wrote results to {RESULTS_DIR}")


def _charts(agg, voice_success):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tiers = ["strong", "average", "neglected"]
    for metric, title, fname in (
            ("hallucination", "Hallucination rate by tier and variant (%)",
             "chart_hallucination.png"),
            ("factuality", "Factuality (% claims verified supported) by tier and variant",
             "chart_factuality.png")):
        table = agg[f"{metric}_by_tier_variant"]
        g = [table[f"{t}|grounded"] for t in tiers]
        b = [table[f"{t}|baseline"] for t in tiers]
        x = range(len(tiers))
        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.bar([i - 0.2 for i in x], g, 0.4, label="Grounded")
        ax.bar([i + 0.2 for i in x], b, 0.4, label="Baseline (ungrounded)")
        for i, v in enumerate(g):
            ax.text(i - 0.2, v + 1, f"{v:.1f}", ha="center", fontsize=9)
        for i, v in enumerate(b):
            ax.text(i + 0.2, v + 1, f"{v:.1f}", ha="center", fontsize=9)
        ax.set_xticks(list(x))
        ax.set_xticklabels([t.capitalize() for t in tiers])
        ax.set_ylabel("%")
        ax.set_ylim(0, 105)
        ax.set_title(title)
        ax.legend()
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / fname, dpi=150)
        plt.close(fig)
    print(f"Charts written (voice-match success overall: {voice_success}%)")


if __name__ == "__main__":
    main()
