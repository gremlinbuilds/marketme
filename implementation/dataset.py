"""MarketMe synthetic dataset generator.

Builds 30 synthetic business profiles:
  6 types (restaurant, salon, plumbing, boutique, gym, cafe) x 5 each,
  3 presence-quality tiers (strong, average, neglected) balanced at 10 per tier.

Each profile has structured presence data (the scout's ground truth) and
5-8 sample social posts written in one consistent invented voice per business.

Deterministic: fixed seed (380) so re-running reproduces the same dataset.
No real businesses, no real data, no external calls.
"""

import json
import random
from pathlib import Path

SEED = 380
OUT = Path(__file__).parent / "data" / "profiles.json"

TYPES = ["restaurant", "salon", "plumbing", "boutique", "gym", "cafe"]
TIERS = ["strong", "average", "neglected"]

# ---------------------------------------------------------------------------
# Business names and signature offerings per type
# ---------------------------------------------------------------------------
NAMES = {
    "restaurant": [
        "Maple & Main Kitchen", "The Copper Skillet", "Noodle House on 8th",
        "Bella's Trattoria", "Smoky Joe's BBQ",
    ],
    "salon": [
        "Luxe Locks Studio", "The Curl Bar", "Studio Nine Hair",
        "Golden Comb Salon", "Blush & Blade",
    ],
    "plumbing": [
        "ClearFlow Plumbing", "Summit Pipe & Drain", "True North Plumbing",
        "Apex Flow Plumbing", "IronPipe Plumbing Co.",
    ],
    "boutique": [
        "Willow & Wren Boutique", "The Velvet Rack", "Fern & Thread",
        "Golden Hour Boutique", "Little Sparrow Shop",
    ],
    "gym": [
        "Ironworks Fitness", "Peak Form Gym", "Northside Strength Co.",
        "Forge Fitness Studio", "Summit Strength Club",
    ],
    "cafe": [
        "The Daily Grind Cafe", "Maple Leaf Coffee House", "Bean & Bloom Cafe",
        "Cornerstone Coffee", "Wildflower Cafe",
    ],
}

# (item, typical price $) per type
OFFERINGS = {
    "restaurant": [
        ("truffle mushroom pasta", 24), ("smoked brisket plate", 26),
        ("butternut squash soup", 12), ("cedar-plank salmon", 29),
        ("farmhouse burger", 18), ("roast chicken dinner", 22),
    ],
    "salon": [
        ("balayage", 145), ("precision cut", 65), ("bridal updo", 120),
        ("deep conditioning treatment", 55), ("gel manicure", 48),
        ("signature blowout", 42),
    ],
    "plumbing": [
        ("drain cleaning", 149), ("water heater install", 950),
        ("leak repair", 180), ("bathroom rough-in", 620),
        ("frozen pipe thaw", 220), ("fixture replacement", 260),
    ],
    "boutique": [
        ("linen midi dress", 89), ("hand-poured candle", 28),
        ("wool throw", 74), ("ceramic vase", 46),
        ("leather tote", 128), ("knit cardigan", 96),
    ],
    "gym": [
        ("6am strength class", 20), ("beginner bootcamp", 18),
        ("personal training session", 75), ("open mat night", 15),
        ("mobility workshop", 35), ("spin class", 22),
    ],
    "cafe": [
        ("oat milk latte", 6), ("cinnamon bun", 5), ("cold brew", 6),
        ("sourdough toast", 8), ("pumpkin spice latte", 7),
        ("espresso flight", 9),
    ],
}

CITIES = ["Dawson Creek", "Fort St. John", "Prince George", "Terrace",
          "Quesnel", "Williams Lake"]

# ---------------------------------------------------------------------------
# Voice archetypes: tone, signature phrases, emoji style, sentence feel.
# Each business gets ONE archetype and its posts reuse its signature
# phrases and emoji so the voice is consistent and measurable.
# ---------------------------------------------------------------------------
VOICES = [
    {"tone": "warm and neighbourly",
     "signature": ["see you soon", "from our family to yours"],
     "emoji": ["\u2764\ufe0f", "\U0001f970"], "emoji_rate": 0.7,
     "tone_words": ["fresh", "local", "homemade", "welcome", "neighbour"]},
    {"tone": "playful and bold",
     "signature": ["you heard it here first", "no boring days here"],
     "emoji": ["\U0001f525", "\U0001f602"], "emoji_rate": 0.9,
     "tone_words": ["bold", "loud", "fun", "wild", "crave"]},
    {"tone": "calm and professional",
     "signature": ["we look forward to seeing you", "book your appointment"],
     "emoji": [], "emoji_rate": 0.0,
     "tone_words": ["professional", "quality", "careful", "experienced", "trusted"]},
    {"tone": "energetic and upbeat",
     "signature": ["let's go", "don't miss this"],
     "emoji": ["\U0001f4aa", "\U0001f525"], "emoji_rate": 0.8,
     "tone_words": ["energy", "strong", "push", "power", "grind"]},
    {"tone": "straightforward and honest",
     "signature": ["no fuss, just good work", "we show up"],
     "emoji": [], "emoji_rate": 0.1,
     "tone_words": ["honest", "straight", "reliable", "fixed", "done right"]},
    {"tone": "polished and minimal",
     "signature": ["less, but better", "new in"],
     "emoji": ["\u2728", "\U0001f90d"], "emoji_rate": 0.5,
     "tone_words": ["curated", "simple", "elegant", "timeless", "considered"]},
    {"tone": "cozy and storytelling",
     "signature": ["pull up a chair", "made with love"],
     "emoji": ["\u2615", "\U0001f342"], "emoji_rate": 0.7,
     "tone_words": ["cozy", "warm", "story", "slow", "morning"]},
    {"tone": "cheeky and local",
     "signature": ["Dawson Creek's best-kept secret", "tell your friends"],
     "emoji": ["\U0001f604", "\U0001f44b"], "emoji_rate": 0.8,
     "tone_words": ["local", "secret", "favourite", "hidden", "legendary"]},
]

# ---------------------------------------------------------------------------
# Post templates. {item} / {price} / {day} are filled from the business;
# {sig} is the business's signature phrase; {emoji} its emoji style.
# ---------------------------------------------------------------------------
POST_TEMPLATES = {
    "restaurant": [
        "Tonight's special is the {item} — ${price}. {sig} {emoji}",
        "Fresh out of the kitchen: {item}. Come hungry. {sig} {emoji}",
        "Our {item} is back on the menu this {day}. {sig} {emoji}",
        "Slow-cooked, seasoned right, served hot. That's the {item}. {sig} {emoji}",
        "Table for two? The {item} is waiting. {sig} {emoji}",
        "A little taste of tonight: {item}, ${price}. {sig} {emoji}",
    ],
    "salon": [
        "Fresh {item} heading out the door today. {sig} {emoji}",
        "This {day}'s transformation: {item}. {sig} {emoji}",
        "Your hair called — it wants the {item}. ${price}. {sig} {emoji}",
        "Before and after, no filter needed. {item}. {sig} {emoji}",
        "A few spots left this {day} for a {item}. {sig} {emoji}",
        "Good hair days start here. {item}, ${price}. {sig} {emoji}",
    ],
    "plumbing": [
        "Another {item} done right, on time. {sig} {emoji}",
        "Don't wait for a small leak to become a big bill. {item} from ${price}. {sig} {emoji}",
        "This {day} on the job: {item}. {sig} {emoji}",
        "Fixed, tested, cleaned up. That's a {item}. {sig} {emoji}",
        "Cold snap coming — if your pipes are acting up, we do {item}. {sig} {emoji}",
        "Same-day {item} when you need it. ${price}. {sig} {emoji}",
    ],
    "boutique": [
        "New in: {item}, ${price}. {sig} {emoji}",
        "The {item} is back in stock — it never lasts long. {sig} {emoji}",
        "Styled for the weekend: {item}. {sig} {emoji}",
        "Small detail, big difference. Meet the {item}. {sig} {emoji}",
        "This {day}'s favourite: the {item}. ${price}. {sig} {emoji}",
        "For the ones who notice the little things — {item}. {sig} {emoji}",
    ],
    "gym": [
        "Tomorrow's {item} is on. ${price} a spot. {sig} {emoji}",
        "Showed up, put in the work. That's the {item}. {sig} {emoji}",
        "New week, same promise: the {item} will meet you where you are. {sig} {emoji}",
        "Stronger than last {day}. Come see what the {item} is about. {sig} {emoji}",
        "No shortcuts, just the work. {item}, {day}. {sig} {emoji}",
        "Bring a friend to the {item} this {day} — first one's on us. {sig} {emoji}",
    ],
    "cafe": [
        "First pour of the day: {item}. {sig} {emoji}",
        "The {item} is back, and yes, it's as good as you remember. ${price}. {sig} {emoji}",
        "Slow {day} mornings call for a {item}. {sig} {emoji}",
        "Baked fresh this morning — the {item} won't last past noon. {sig} {emoji}",
        "Your usual is ready. {item}, ${price}. {sig} {emoji}",
        "Rainy day, warm cup. That's the {item}. {sig} {emoji}",
    ],
}

GENERIC_TEMPLATES = [
    "A little behind the scenes from {day}. {sig} {emoji}",
    "Thank you to everyone who stopped by this week. {sig} {emoji}",
    "We're open {day} — come say hi. {sig} {emoji}",
    "Quick reminder: the {item} is back. {sig} {emoji}",
    "What a week. Thank you for keeping us busy. {sig} {emoji}",
    "Closed {day} for a family day — back to normal on {day2}. {sig} {emoji}",
]

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

BIO_STRONG = (
    "{name} | {type_word} in {city}. {hook} Open {days}. "
    "Book below or call us \u2014 walk-ins welcome."
)
BIO_AVERAGE = "{name} \u2014 {type_word} in {city}. Open weekdays."
BIO_NEGLECTED = ["", "hi", "{name}", "{type_word}"]

TYPE_WORD = {
    "restaurant": "Family restaurant", "salon": "Hair salon",
    "plumbing": "Plumbing & heating", "boutique": "Local boutique",
    "gym": "Fitness & strength gym", "cafe": "Neighbourhood cafe",
}

HOOKS = {
    "restaurant": "Farm-to-table cooking, made fresh daily.",
    "salon": "Cuts, colour and care from stylists who listen.",
    "plumbing": "Licensed, insured, and on time — every time.",
    "boutique": "Small-batch finds, chosen by hand.",
    "gym": "Real coaching for real people.",
    "cafe": "Good coffee, fresh baking, no rush.",
}

# Tier parameter ranges: (min, max) per field
TIER_PARAMS = {
    "strong": dict(ppw=(4.0, 6.0), followers=(1200, 4500), bio_len=(120, 160),
                   reviews=(80, 220), rating=(4.3, 4.9), response=(85, 100),
                   website=True, features=(4, 5), last_post=(0, 2),
                   platforms=(3, 4), photo=True, posts=(7, 8)),
    "average": dict(ppw=(1.0, 2.0), followers=(300, 900), bio_len=(60, 110),
                    reviews=(20, 65), rating=(3.8, 4.5), response=(30, 60),
                    website=True, features=(2, 3), last_post=(3, 7),
                    platforms=(2, 3), photo=True, posts=(6, 6)),
    "neglected": dict(ppw=(0.0, 0.4), followers=(40, 220), bio_len=(0, 45),
                      reviews=(2, 18), rating=(3.2, 4.2), response=(0, 15),
                      website=False, features=(0, 1), last_post=(25, 120),
                      platforms=(1, 2), photo=False, posts=(5, 5)),
}

WEBSITE_FEATURES = ["online_menu_or_price_list", "online_booking",
                    "contact_form", "opening_hours", "photo_gallery"]
PLATFORMS = ["instagram", "facebook", "tiktok", "google_business"]


def _bio(rng, name, btype, city, tier, bio_len):
    if tier == "strong":
        text = BIO_STRONG.format(
            name=name, type_word=TYPE_WORD[btype], city=city,
            hook=HOOKS[btype], days="Tue–Sun")
    elif tier == "average":
        text = BIO_AVERAGE.format(name=name, type_word=TYPE_WORD[btype], city=city)
    else:
        text = rng.choice(BIO_NEGLECTED).format(name=name, type_word=TYPE_WORD[btype])
    # Trim/pad honestly to the tier's length band where possible.
    return text[: max(bio_len, 1)] if text else text


def _make_posts(rng, btype, voice, n_posts):
    """Generate n_posts in one consistent voice: same signature phrases,
    same emoji set, same tone words throughout."""
    sig = voice["signature"][0]
    sig2 = voice["signature"][1] if len(voice["signature"]) > 1 else sig
    templates = POST_TEMPLATES[btype] + GENERIC_TEMPLATES
    rng.shuffle(templates)
    posts = []
    used = set()
    for i in range(n_posts):
        tmpl = templates[i % len(templates)]
        item, price = rng.choice(OFFERINGS[btype])
        day = rng.choice(DAYS)
        day2 = rng.choice([d for d in DAYS if d != day])
        sig_pick = sig if i % 2 == 0 else sig2
        emoji = ""
        if voice["emoji"] and rng.random() < voice["emoji_rate"]:
            emoji = rng.choice(voice["emoji"])
        text = tmpl.format(item=item, price=price, day=day, day2=day2,
                           sig=sig_pick, emoji=emoji).strip()
        text = " ".join(text.split())
        if text in used:  # keep posts distinct
            text = text + " " + rng.choice(voice["tone_words"]) + "."
        used.add(text)
        posts.append({"id": f"P{i + 1}", "text": text})
    return posts


def generate_profiles(seed=SEED):
    rng = random.Random(seed)
    profiles = []
    for ti, btype in enumerate(TYPES):
        for j, name in enumerate(NAMES[btype]):
            # Tier assignment (ti + j) % 3 gives each type 2/2/1 across
            # tiers and 10 profiles per tier overall.
            tier = TIERS[(ti + j) % 3]
            p = TIER_PARAMS[tier]
            voice = VOICES[(ti * 5 + j) % len(VOICES)]
            city = CITIES[(ti + j) % len(CITIES)]

            ppw = round(rng.uniform(*p["ppw"]), 1)
            followers_total = rng.randint(*p["followers"])
            n_plat = rng.randint(*p["platforms"])
            plats = PLATFORMS[:n_plat]
            # Split followers across platforms (weights sum to 1).
            weights = [rng.random() + 0.3 for _ in plats]
            wsum = sum(weights)
            followers_by_platform = {
                pl: max(5, int(followers_total * w / wsum))
                for pl, w in zip(plats, weights)
            }
            bio_len = rng.randint(*p["bio_len"])
            bio = _bio(rng, name, btype, city, tier, bio_len)
            n_features = rng.randint(*p["features"])
            features = WEBSITE_FEATURES[:n_features] if p["website"] else []
            has_website = p["website"] or n_features > 0
            n_posts = rng.randint(*p["posts"])

            profile = {
                "id": f"{btype[:3].upper()}-{ti * 5 + j + 1:02d}",
                "name": name,
                "type": btype,
                "tier": tier,
                "city": city,
                "voice_archetype": voice["tone"],
                "presence": {
                    "platforms": plats,
                    "followers_by_platform": followers_by_platform,
                    "total_followers": sum(followers_by_platform.values()),
                    "posts_per_week": ppw,
                    "last_post_days_ago": rng.randint(*p["last_post"]),
                    "bio": bio,
                    "bio_length": len(bio),
                    "review_count": rng.randint(*p["reviews"]),
                    "avg_rating": round(rng.uniform(*p["rating"]), 1),
                    "review_response_rate": rng.randint(*p["response"]),
                    "has_website": has_website,
                    "website_features": features,
                    "has_profile_photo": p["photo"],
                    "opening_hours_listed": tier != "neglected",
                },
                "posts": _make_posts(rng, btype, voice, n_posts),
            }
            profiles.append(profile)
    return profiles


def main():
    profiles = generate_profiles()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(profiles, f, indent=2, ensure_ascii=False)
    # Sanity counts
    from collections import Counter
    print(f"Wrote {len(profiles)} profiles to {OUT}")
    print("types:", dict(Counter(p["type"] for p in profiles)))
    print("tiers:", dict(Counter(p["tier"] for p in profiles)))
    print("posts per profile:", sorted({len(p["posts"]) for p in profiles}))


if __name__ == "__main__":
    main()
