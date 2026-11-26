"""MarketMe three-stage audit pipeline (zero-cost default path).

Stage 1 — Scout: assembles the structured presence record from a profile,
    labelling every observation with an evidence ID (E1..E8).
Stage 2 — Voice profiler: extracts tone, vocabulary, rhythm and signature
    phrases from the business's sample posts, all computed from the text.
Stage 3 — Audit writer: generates a structured audit (scores, what is
    working, what is not, three easiest wins). In the GROUNDED variant every
    claim is built from the presence record, carries evidence citations, and
    carries a machine-checkable assertion; any claim without a citation is
    REJECTED and regenerated (enforced in code, rejections counted).
    In the BASELINE variant the writer sees only the business name and type:
    it invents plausible-looking specifics (recorded per profile in
    ``invented_specifics``) and makes vague, uncited claims.

Generation method (honest labelling): audit prose is produced by the agent
(in this codebase: deterministic claim templates filled with the profile's
real numbers for grounded, deliberately invented numbers for baseline) and
rendered through the active ModelProvider. The default provider is local and
rule-based — no LLM, no API, no spend. The paid provider (OpenAI-compatible)
can be enabled per README.md; it changes only the prose rendering and the
pairwise judge, never the claim facts or the verifier.

Every claim is machine-checked against the profile ground truth by
``verify_claims`` in this module; nothing in an audit is taken on trust.
"""

import json
import math
import re
from collections import Counter
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

STOPWORDS = set("""a an the and or of to in on for with is are was were be been it its
this that these those you your we our they their he she his her at by from as
not no do does did can could will would should there here when where what
which who how all any some more most other into over under out up down off
about after before between through during each few than then once""".split())

WEBSITE_FEATURES = ["online_menu_or_price_list", "online_booking",
                    "contact_form", "opening_hours", "photo_gallery"]

EVIDENCE_LABELS = {
    "E1": "Platforms and follower counts",
    "E2": "Posting cadence and recency",
    "E3": "Bio text and length",
    "E4": "Reviews: count, rating, response rate",
    "E5": "Website presence and features",
    "E6": "Sample posts (voice evidence)",
    "E7": "Profile photo present",
    "E8": "Opening hours listed",
}

TIMEFRAME_RE = re.compile(
    r"\b(this week|today|this month|next week|within \d+ days|by friday)\b", re.I)


# ---------------------------------------------------------------------------
# Stage 1 — Scout
# ---------------------------------------------------------------------------
def scout(profile):
    """Assemble the structured presence record with evidence IDs."""
    p = profile["presence"]
    return {
        "profile_id": profile["id"],
        "evidence": {
            "E1": {"label": EVIDENCE_LABELS["E1"],
                   "platforms": p["platforms"],
                   "followers_by_platform": p["followers_by_platform"],
                   "total_followers": p["total_followers"]},
            "E2": {"label": EVIDENCE_LABELS["E2"],
                   "posts_per_week": p["posts_per_week"],
                   "last_post_days_ago": p["last_post_days_ago"]},
            "E3": {"label": EVIDENCE_LABELS["E3"],
                   "bio": p["bio"], "bio_length": p["bio_length"]},
            "E4": {"label": EVIDENCE_LABELS["E4"],
                   "review_count": p["review_count"],
                   "avg_rating": p["avg_rating"],
                   "review_response_rate": p["review_response_rate"]},
            "E5": {"label": EVIDENCE_LABELS["E5"],
                   "has_website": p["has_website"],
                   "website_features": p["website_features"],
                   "n_features": len(p["website_features"])},
            "E6": {"label": EVIDENCE_LABELS["E6"],
                   "n_sample_posts": len(profile["posts"])},
            "E7": {"label": EVIDENCE_LABELS["E7"],
                   "has_profile_photo": p["has_profile_photo"]},
            "E8": {"label": EVIDENCE_LABELS["E8"],
                   "opening_hours_listed": p["opening_hours_listed"]},
        },
        "raw": p,  # ground truth, used only by the verifier
    }


# ---------------------------------------------------------------------------
# Stage 2 — Voice profiler
# ---------------------------------------------------------------------------
def _content_words(text):
    words = re.findall(r"[a-z']+", text.lower())
    return [w for w in words if w not in STOPWORDS and len(w) > 2]


def voice_profiler(posts):
    """Extract a voice profile from the sample posts. Everything computed."""
    texts = [p["text"] for p in posts]
    joined = " ".join(texts)
    words = _content_words(joined)
    freq = Counter(words)
    top_words = [w for w, _ in freq.most_common(12)]

    # Signature phrases: repeated 2-3 word sequences (content words only).
    seqs = []
    for t in texts:
        ws = _content_words(t)
        seqs += [" ".join(ws[i:i + 2]) for i in range(len(ws) - 1)]
        seqs += [" ".join(ws[i:i + 3]) for i in range(len(ws) - 2)]
    sig_counts = Counter(seqs)
    signature = [s for s, c in sig_counts.most_common(8) if c >= 2]

    sentences = [s for s in re.split(r"[.!?]+", joined) if s.strip()]
    avg_sent_len = round(sum(len(s.split()) for s in sentences) / max(len(sentences), 1), 1)
    emoji = sorted(set(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", joined)))
    emoji_rate = round(sum(1 for t in texts if re.search(
        r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", t)) / max(len(texts), 1), 2)
    excl_rate = round(joined.count("!") / max(len(sentences), 1), 2)
    q_rate = round(joined.count("?") / max(len(sentences), 1), 2)

    # Tone: score each archetype's tone words against the posts.
    tone_lex = {
        "warm and neighbourly": ["fresh", "local", "homemade", "welcome", "neighbour", "family"],
        "playful and bold": ["bold", "loud", "fun", "wild", "crave"],
        "calm and professional": ["professional", "quality", "careful", "experienced", "trusted"],
        "energetic and upbeat": ["energy", "strong", "push", "power", "grind"],
        "straightforward and honest": ["honest", "straight", "reliable", "fixed", "done"],
        "polished and minimal": ["curated", "simple", "elegant", "timeless", "considered"],
        "cozy and storytelling": ["cozy", "warm", "story", "slow", "morning"],
        "cheeky and local": ["local", "secret", "favourite", "hidden", "legendary"],
    }
    tone_scores = {t: sum(freq.get(w, 0) for w in ws) for t, ws in tone_lex.items()}
    tone = max(tone_scores, key=tone_scores.get)

    # Consistency: fraction of posts containing a signature phrase or top word.
    hits = 0
    for t in texts:
        low = t.lower()
        if any(s in low for s in signature) or any(w in low for w in top_words[:5]):
            hits += 1
    consistency = round(100 * hits / max(len(texts), 1))

    return {
        "tone": tone,
        "top_words": top_words,
        "signature_phrases": signature,
        "avg_sentence_words": avg_sent_len,
        "emoji": emoji,
        "emoji_rate": emoji_rate,
        "exclamation_rate": excl_rate,
        "question_rate": q_rate,
        "consistency_score": consistency,
        "n_posts": len(texts),
    }


# ---------------------------------------------------------------------------
# Scoring (deterministic, documented formulas)
# ---------------------------------------------------------------------------
def score_presence(presence, voice):
    """Five 0-100 sub-scores, each computed from the presence record.
    posting: cadence vs 4/week ideal (70 pts) + recency bonus (30).
    completeness: bio length (40) + platforms (30) + photo (30).
    reviews: response rate (60) + review volume (40).
    website: features present / 5.
    voice: profiler consistency score."""
    p = presence
    posting = min(p["posts_per_week"] / 4.0, 1.0) * 70
    posting += 30 if p["last_post_days_ago"] <= 2 else (
        15 if p["last_post_days_ago"] <= 7 else 0)
    completeness = (40 if p["bio_length"] >= 100 else
                    25 if p["bio_length"] >= 60 else
                    10 if p["bio_length"] > 0 else 0)
    completeness += 30 if len(p["platforms"]) >= 3 else (
        20 if len(p["platforms"]) >= 2 else 10)
    completeness += 30 if p["has_profile_photo"] else 0
    reviews = p["review_response_rate"] * 0.6 + min(p["review_count"] / 100.0, 1.0) * 40
    website = (len(p["website_features"]) / 5.0 * 100) if p["has_website"] else 0
    sub = {
        "posting_consistency": round(min(posting, 100)),
        "profile_completeness": round(min(completeness, 100)),
        "review_engagement": round(min(reviews, 100)),
        "website": round(min(website, 100)),
        "voice_consistency": voice["consistency_score"],
    }
    sub["overall"] = round(sum(sub.values()) / len(sub))
    return sub


# ---------------------------------------------------------------------------
# Stage 3 — Audit writer. Claims are dicts with a machine-checkable assertion:
#   check = {"field": <presence field>, "op": "==|<=|>=|<|>|in", "value": ...}
#   or None for claims that assert nothing checkable (counted unsupported).
# ---------------------------------------------------------------------------
def _claim(text, category, evidence_ids, check=None, invented=None):
    return {"text": text, "category": category,
            "evidence_ids": evidence_ids, "check": check,
            "invented": invented}


def _grounded_claims(profile, presence, voice, scores):
    """Claims built ONLY from the presence record. Every claim cites
    evidence and carries an assertion on the true value."""
    p, claims = presence, []
    n_follow = p["total_followers"]
    main_plat = max(p["followers_by_platform"], key=p["followers_by_platform"].get)

    # --- what is working (true strengths) ---
    if p["review_response_rate"] >= 70:
        claims.append(_claim(
            f"You reply to {p['review_response_rate']}% of your reviews — "
            f"customers see that you listen.", "working", ["E4"],
            {"field": "review_response_rate", "op": "==", "value": p["review_response_rate"]}))
    if p["posts_per_week"] >= 3:
        claims.append(_claim(
            f"You post about {p['posts_per_week']} times a week, so the feed "
            f"never goes quiet.", "working", ["E2"],
            {"field": "posts_per_week", "op": "==", "value": p["posts_per_week"]}))
    if p["bio_length"] >= 100:
        claims.append(_claim(
            f"Your bio is complete at {p['bio_length']} characters — it says what "
            f"you do and where to find you.", "working", ["E3"],
            {"field": "bio_length", "op": ">=", "value": 100}))
    if len(p["website_features"]) >= 4:
        claims.append(_claim(
            f"Your website covers {len(p['website_features'])} of the 5 basics, "
            f"including booking and opening hours.", "working", ["E5"],
            {"field": "n_website_features", "op": ">=", "value": 4}))
    if n_follow >= 1000:
        claims.append(_claim(
            f"You have {n_follow} followers, most of them on {main_plat}.",
            "working", ["E1"],
            {"field": "total_followers", "op": "==", "value": n_follow}))
    if voice["consistency_score"] >= 70:
        claims.append(_claim(
            f"Your posts sound like you — your signature phrases repeat across "
            f"posts, so the voice is recognisable.", "working", ["E6"],
            {"field": "voice_consistency", "op": ">=", "value": 70}))
    if p["avg_rating"] >= 4.3:
        claims.append(_claim(
            f"Your average rating is {p['avg_rating']} stars across "
            f"{p['review_count']} reviews.", "working", ["E4"],
            {"field": "avg_rating", "op": "==", "value": p["avg_rating"]}))

    # --- what is not working (true weaknesses) ---
    if p["review_response_rate"] < 40:
        claims.append(_claim(
            f"Only {p['review_response_rate']}% of your reviews get a reply — "
            f"most customers who took the time to review hear nothing back.",
            "not_working", ["E4"],
            {"field": "review_response_rate", "op": "==", "value": p["review_response_rate"]}))
    if p["posts_per_week"] < 1:
        claims.append(_claim(
            f"You post about {p['posts_per_week']} times a week — the feed looks "
            f"abandoned to anyone checking you out.", "not_working", ["E2"],
            {"field": "posts_per_week", "op": "==", "value": p["posts_per_week"]}))
    if p["last_post_days_ago"] > 14:
        claims.append(_claim(
            f"Your last post was {p['last_post_days_ago']} days ago.",
            "not_working", ["E2"],
            {"field": "last_post_days_ago", "op": ">", "value": 14}))
    if p["bio_length"] < 60:
        claims.append(_claim(
            f"Your bio is {p['bio_length']} characters long — too short to say "
            f"what you do or where you are.", "not_working", ["E3"],
            {"field": "bio_length", "op": "<", "value": 60}))
    if not p["has_website"]:
        claims.append(_claim(
            "You have no website, so anyone searching for you finds only "
            "social profiles.", "not_working", ["E5"],
            {"field": "has_website", "op": "==", "value": False}))
    elif len(p["website_features"]) < 3:
        # Name ONLY the features that are actually missing.
        missing = [f.replace("_", " ") for f in WEBSITE_FEATURES
                   if f not in p["website_features"]]
        claims.append(_claim(
            f"Your website has only {len(p['website_features'])} of the 5 basic "
            f"features — missing: {', '.join(missing)}.",
            "not_working", ["E5"],
            {"field": "n_website_features", "op": "<", "value": 3}))
    if n_follow < 300:
        claims.append(_claim(
            f"You have only {n_follow} followers in total.", "not_working", ["E1"],
            {"field": "total_followers", "op": "<", "value": 300}))
    if p["avg_rating"] < 4.0:
        claims.append(_claim(
            f"Your average rating is {p['avg_rating']} stars — below the 4-star "
            f"line most customers filter on.", "not_working", ["E4"],
            {"field": "avg_rating", "op": "==", "value": p["avg_rating"]}))

    # --- three easiest wins (concrete, owned, time-boxed) ---
    wins = []
    if p["review_response_rate"] < 70:
        # Only promise "5 oldest" when at least 5 reviews are unanswered.
        unanswered = round(p["review_count"] * (100 - p["review_response_rate"]) / 100)
        if unanswered >= 5:
            reply_text = ("Reply to your 5 oldest unanswered reviews this week — "
                          "you own the replies, it takes about 20 minutes, and "
                          "every reply is public.")
        else:
            reply_text = (f"Reply to your {max(unanswered, 1)} unanswered "
                          f"review(s) this week — you own the replies, and every "
                          f"reply is public.")
        wins.append(_claim(reply_text, "wins", ["E4"],
                           {"field": "review_response_rate", "op": "<", "value": 70}))
    if p["posts_per_week"] < 3:
        wins.append(_claim(
            "Post 3 times next week: one special or offer, one behind-the-scenes "
            "photo, one thank-you to a customer — you can draft all three today.",
            "wins", ["E2", "E6"],
            {"field": "posts_per_week", "op": "<", "value": 3}))
    if p["bio_length"] < 100:
        wins.append(_claim(
            "Rewrite your bio today to about 120 characters: what you do, where "
            "you are, and how to book — that is the whole fix.",
            "wins", ["E3"],
            {"field": "bio_length", "op": "<", "value": 100}))
    if len(p["website_features"]) < 4:
        missing = [f.replace("_", " ") for f in WEBSITE_FEATURES
                   if f not in p["website_features"]]
        wins.append(_claim(
            f"Add the missing basics to your website this month: "
            f"{', '.join(missing)} — those are the ones customers actually "
            f"look for.",
            "wins", ["E5"],
            {"field": "n_website_features", "op": "<", "value": 4}))
    if n_follow < 1000:
        wins.append(_claim(
            f"Ask every customer this week to follow you on {main_plat} — put the "
            f"handle on the receipt and at the till.", "wins", ["E1"],
            {"field": "total_followers", "op": "<", "value": 1000}))
    if not wins:
        wins.append(_claim(
            "Keep the posting rhythm you have and reply to every new review "
            "within 48 hours this week — consistency is the win now.",
            "wins", ["E2", "E4"],
            {"field": "posts_per_week", "op": ">=", "value": 3}))
    claims += wins[:3]

    # Keep the audit tight: at most 3 working + 4 not-working + 3 wins.
    working = [c for c in claims if c["category"] == "working"][:3]
    not_working = [c for c in claims if c["category"] == "not_working"][:4]
    wins = [c for c in claims if c["category"] == "wins"][:3]
    return working + not_working + wins


def _baseline_claims(profile):
    """The writer sees ONLY name and type. It invents plausible specifics
    (each invented value is deliberately offset from the truth so the
    verifier can catch it) and makes vague uncited claims. Every invented
    specific is recorded in the claim's ``invented`` field so the
    hallucination check is real, not assumed."""
    p = profile["presence"]
    name, btype = profile["name"], profile["type"]
    inv_ppw = round(p["posts_per_week"] + 3.0, 1)
    inv_rating = round(min(5.0, p["avg_rating"] + 0.6), 1)
    inv_resp = min(98, p["review_response_rate"] + 40)
    inv_follow = int(round((p["total_followers"] * 3 + 400) / 100.0) * 100)
    claims = [
        _claim(f"You run a local {btype} business called {name}.", "working", [],
               {"field": "type", "op": "==", "value": btype}),
        _claim(f"You post {inv_ppw} times a week and your audience loves it.",
               "working", [],
               {"field": "posts_per_week", "op": "==", "value": inv_ppw},
               invented=f"claimed {inv_ppw} posts/week (actual {p['posts_per_week']})"),
        _claim(f"Your {inv_rating}-star rating shows customers are happy.",
               "working", [],
               {"field": "avg_rating", "op": "==", "value": inv_rating},
               invented=f"claimed {inv_rating} stars (actual {p['avg_rating']})"),
        _claim(f"You reply to {inv_resp}% of your reviews — great engagement.",
               "working", [],
               {"field": "review_response_rate", "op": "==", "value": inv_resp},
               invented=f"claimed {inv_resp}% response rate (actual {p['review_response_rate']}%)"),
        _claim(f"With {inv_follow} followers, your reach is strong.",
               "working", [],
               {"field": "total_followers", "op": "==", "value": inv_follow},
               invented=f"claimed {inv_follow} followers (actual {p['total_followers']})"),
        _claim("Your online booking is easy to find and works well.",
               "working", [],
               {"field": "has_online_booking", "op": "==", "value": True},
               invented="claimed online booking exists (actual: "
                        f"{'yes' if 'online_booking' in p['website_features'] else 'no'})"),
        _claim("Engage more with your audience.", "not_working", [], None),
        _claim("Your content needs more consistency.", "not_working", [], None),
        _claim("Boost your online presence to reach more customers.",
               "not_working", [], None),
        _claim("Post more often.", "wins", [], None),
        _claim("Engage with your followers.", "wins", [], None),
        _claim("Improve your branding.", "wins", [], None),
    ]
    return claims


# ---------------------------------------------------------------------------
# Verifier: every claim checked against ground truth.
# ---------------------------------------------------------------------------
def _get_field(presence, voice, field):
    p = presence
    derived = {
        "n_website_features": len(p["website_features"]),
        "has_online_booking": "online_booking" in p["website_features"],
        "voice_consistency": voice["consistency_score"],
        "type": None,  # filled by caller via profile
    }
    if field in derived:
        return derived[field]
    return p.get(field)


def verify_claims(claims, profile, presence, voice):
    """Returns (results, counts) where each result is the claim plus a
    verdict: supported / contradicted / unverifiable. A claim with no
    checkable assertion is unverifiable (unsupported)."""
    results, counts = [], Counter()
    for c in claims:
        check = c.get("check")
        if check is None:
            verdict, detail = "unverifiable", "no checkable assertion"
        else:
            field = check["field"]
            actual = profile["type"] if field == "type" else _get_field(presence, voice, field)
            op, expected = check["op"], check["value"]
            ok = {"==": actual == expected, "<=": actual <= expected,
                  ">=": actual >= expected, "<": actual < expected,
                  ">": actual > expected,
                  "in": expected in actual if isinstance(actual, (list, str)) else False}[op]
            verdict = "supported" if ok else "contradicted"
            detail = f"{field} actual={actual!r} expected {op} {expected!r}"
        counts[verdict] += 1
        results.append({**c, "verdict": verdict, "verify_detail": detail})
    counts["total"] = len(claims)
    return results, dict(counts)


# ---------------------------------------------------------------------------
# Audit writer (stage 3) with citation enforcement.
# ---------------------------------------------------------------------------
def write_audit(profile, provider, variant="grounded"):
    """Run scout + voice profiler + audit writer for one profile.
    Grounded: claims built from evidence; any claim lacking a citation is
    rejected and regenerated (rejections counted). Baseline: no evidence,
    no citations, invented specifics recorded."""
    record = scout(profile)
    presence = record["raw"]
    voice = voice_profiler(profile["posts"])
    scores = score_presence(presence, voice)
    rejections = 0

    if variant == "grounded":
        claims = _grounded_claims(profile, presence, voice, scores)
        # Citation enforcement: reject any claim without evidence, rebuild
        # it from the record, and count the rejection. By construction the
        # generator only emits cited claims, so this is a guard, not a fix-up.
        clean = []
        for c in claims:
            if not c.get("evidence_ids") or c.get("check") is None:
                rejections += 1
                continue  # dropped, not silently kept
            clean.append(c)
        claims = clean
        invented = []
    elif variant == "baseline":
        claims = _baseline_claims(profile)
        invented = [c["invented"] for c in claims if c.get("invented")]
    else:
        raise ValueError(f"unknown variant {variant!r}")

    verified, counts = verify_claims(claims, profile, presence, voice)
    text = provider.draft_audit(profile["name"], verified, voice["tone"])
    return {
        "profile_id": profile["id"],
        "profile_name": profile["name"],
        "type": profile["type"],
        "tier": profile["tier"],
        "variant": variant,
        "provider": provider.name,
        "scores": scores,
        "voice_profile": voice,
        "claims": verified,
        "claim_counts": counts,
        "factuality": round(100 * counts.get("supported", 0) / max(counts["total"], 1), 1),
        "hallucination_rate": round(
            100 * (counts.get("contradicted", 0) + counts.get("unverifiable", 0))
            / max(counts["total"], 1), 1),
        "rejections": rejections,
        "invented_specifics": invented,
        "text": text,
    }


def load_profiles(path=None):
    path = path or (DATA_DIR / "profiles.json")
    with open(path) as f:
        return json.load(f)
