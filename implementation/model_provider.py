"""Pluggable model provider for the MarketMe audit engine.

Two providers share one interface so the experiment can run two ways:

1. ``LocalProvider`` (DEFAULT, zero-cost): deterministic, rule/template-based
   generation implemented in this codebase. It is NOT a language model and
   must never be described as one. It assembles audit prose from structured
   claims and scores pairwise comparisons with fixed, documented rules.
   No network, no key, no spend.

2. ``OpenAICompatibleProvider`` (PAID, opt-in only): calls an OpenAI-compatible
   chat-completions endpoint (OpenAI by default) for real LLM generation and
   LLM-as-judge pairwise comparison (Zheng et al., 2023). It is NEVER used
   unless the user explicitly enables it:
       MARKETME_PROVIDER=openai  MARKETME_API_KEY=<key>  (env vars only)
   The key is read ONLY from the environment, never hardcoded, never written
   to any file, and never logged. Every call is logged (model, tokens in/out,
   estimated cost) and a hard spend cap (default $20, ``MARKETME_SPEND_CAP_USD``)
   stops calls when reached.

The zero-cost local run is the primary deliverable. The paid provider is
implemented and tested for its guardrails (cap enforcement, key handling)
but NO paid API call is made by the default run.
"""

import json
import os
import re
import time
import urllib.request
from pathlib import Path

LOG_PATH = Path(__file__).parent / "data" / "paid_calls_log.jsonl"

# USD per 1M tokens (public list prices, checked Nov 2026; update if stale).
PRICE_TABLE = {
    "gpt-4o-mini": {"in": 0.15, "out": 0.60},
    "gpt-4o": {"in": 2.50, "out": 10.00},
    "gpt-4.1-mini": {"in": 0.40, "out": 1.60},
}
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_CAP_USD = 20.0


class SpendCapReached(RuntimeError):
    """Raised when a paid call would exceed the hard spend cap. No call made."""


class ModelProvider:
    """Interface every provider implements.

    ``draft_audit`` renders audit prose from a list of claim dicts.
    ``draft_post`` writes one social post conditioned on a voice profile.
    ``judge_pair`` returns "A" or "B" (or "tie") for a pairwise comparison.
    """

    name = "base"

    def draft_audit(self, business_name, claims, voice_tone):
        raise NotImplementedError

    def draft_post(self, voice_profile, topic):
        raise NotImplementedError

    def judge_pair(self, audit_a_text, audit_b_text, criteria):
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Local provider: deterministic, zero-cost, no network, no model.
# ---------------------------------------------------------------------------
class LocalProvider(ModelProvider):
    """Rule/template-based stand-in. Honest label: deterministic local
    generation, not an LLM. All numbers it renders come from the claim dicts
    it is handed; it invents nothing."""

    name = "local"

    def draft_audit(self, business_name, claims, voice_tone):
        lines = [f"Marketing audit — {business_name}"]
        for section in ("working", "not_working", "wins"):
            section_claims = [c for c in claims if c["category"] == section]
            if not section_claims:
                continue
            title = {"working": "What is working",
                     "not_working": "What is not working",
                     "wins": "Three easiest wins"}[section]
            lines.append("")
            lines.append(title + ":")
            for c in section_claims:
                cites = " [" + ", ".join(c["evidence_ids"]) + "]" if c.get("evidence_ids") else ""
                lines.append(f"  - {c['text']}{cites}")
        return "\n".join(lines)

    def draft_post(self, voice_profile, topic):
        sig = voice_profile["signature_phrases"][0] if voice_profile["signature_phrases"] else ""
        emoji = voice_profile["emoji"][0] if voice_profile["emoji"] else ""
        tone_word = voice_profile["top_words"][0] if voice_profile["top_words"] else ""
        return f"{topic} — {tone_word}. {sig} {emoji}".strip()

    def judge_pair(self, audit_a_text, audit_b_text, criteria):
        """Rule-based automated proxy (NOT a human or LLM judge).
        Specificity = concrete numbers that carry an evidence citation
        (uncited numbers score nothing, so invented specifics cannot win
        points) + citation count. Actionability = concrete actions carrying
        an owner/timeframe. Higher total wins."""
        def score(text):
            cites = len(re.findall(r"\[E\d+\]", text))
            cited_numbers = sum(
                len(re.findall(r"\d+(?:\.\d+)?%?", line))
                for line in text.splitlines() if re.search(r"\[E\d+\]", line))
            timeframes = len(re.findall(
                r"\b(this week|today|this month|next week|within \d+ days|by friday)\b",
                text, flags=re.I))
            return cited_numbers + cites, timeframes
        spec_a, act_a = score(audit_a_text)
        spec_b, act_b = score(audit_b_text)
        total_a, total_b = spec_a + act_a, spec_b + act_b
        if total_a > total_b:
            return "A"
        if total_b > total_a:
            return "B"
        return "tie"


# ---------------------------------------------------------------------------
# Paid provider: OpenAI-compatible chat completions, env-var key only.
# ---------------------------------------------------------------------------
class OpenAICompatibleProvider(ModelProvider):
    """Paid LLM provider. Key from env only; every call logged; hard cap."""

    name = "openai-compatible"

    def __init__(self, model=None, cap_usd=None, log_path=None):
        self.model = model or os.environ.get("MARKETME_MODEL", DEFAULT_MODEL)
        self.base_url = os.environ.get(
            "MARKETME_API_BASE", "https://api.openai.com/v1").rstrip("/")
        # Key read ONLY from the environment. Never default, never log it.
        self.api_key = os.environ.get("MARKETME_API_KEY") or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "Paid provider needs an API key in the environment: "
                "set MARKETME_API_KEY (or OPENAI_API_KEY). The key is never "
                "stored in code or in any file.")
        try:
            self.cap_usd = float(os.environ.get(
                "MARKETME_SPEND_CAP_USD",
                cap_usd if cap_usd is not None else DEFAULT_CAP_USD))
        except ValueError:
            self.cap_usd = DEFAULT_CAP_USD
        self.log_path = Path(log_path) if log_path else LOG_PATH
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    # -- spend accounting -------------------------------------------------
    def spent_so_far(self):
        total = 0.0
        if self.log_path.exists():
            for line in self.log_path.read_text().splitlines():
                try:
                    total += float(json.loads(line).get("cost_usd", 0.0))
                except (ValueError, TypeError):
                    continue
        return round(total, 6)

    def _estimate_cost(self, tokens_in, tokens_out):
        prices = PRICE_TABLE.get(self.model, PRICE_TABLE[DEFAULT_MODEL])
        return round((tokens_in * prices["in"] + tokens_out * prices["out"]) / 1_000_000, 6)

    def _check_cap(self, est_cost):
        spent = self.spent_so_far()
        if spent + est_cost > self.cap_usd:
            raise SpendCapReached(
                f"Hard spend cap ${self.cap_usd:.2f} would be exceeded "
                f"(spent ${spent:.4f} + est ${est_cost:.4f}). No call made.")

    def _log_call(self, purpose, model, tokens_in, tokens_out, cost_usd):
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "purpose": purpose, "model": model,
                 "tokens_in": tokens_in, "tokens_out": tokens_out,
                 "cost_usd": cost_usd,
                 "spent_total_usd": round(self.spent_so_far() + cost_usd, 6)}
        with open(self.log_path, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def _complete(self, purpose, messages, max_tokens=800):
        # Pre-flight cap check on a worst-case estimate (full output).
        worst = self._estimate_cost(sum(len(m["content"].split()) * 2 for m in messages),
                                    max_tokens)
        self._check_cap(worst)
        body = json.dumps({"model": self.model, "messages": messages,
                           "max_tokens": max_tokens, "temperature": 0.2}).encode()
        req = urllib.request.Request(
            self.base_url + "/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.api_key}"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.load(resp)
        usage = data.get("usage", {})
        tok_in = int(usage.get("prompt_tokens", 0))
        tok_out = int(usage.get("completion_tokens", 0))
        cost = self._estimate_cost(tok_in, tok_out)
        self._log_call(purpose, self.model, tok_in, tok_out, cost)
        return data["choices"][0]["message"]["content"].strip()

    # -- ModelProvider interface ------------------------------------------
    def draft_audit(self, business_name, claims, voice_tone):
        evidence = "\n".join(
            f"- {c['text']} (evidence: {', '.join(c.get('evidence_ids') or ['none'])})"
            for c in claims)
        prompt = (
            f"Write a short marketing audit for {business_name} in a {voice_tone} tone. "
            f"Use ONLY the findings below. Every finding must keep its evidence citation. "
            f"Do not add any new fact, number, or claim.\n{evidence}")
        return self._complete("draft_audit", [{"role": "user", "content": prompt}])

    def draft_post(self, voice_profile, topic):
        prompt = (
            "Write one short social-media post about: " + topic + "\n"
            f"Tone: {voice_profile['tone']}. Signature phrases: "
            f"{', '.join(voice_profile['signature_phrases'])}. "
            f"Typical words: {', '.join(voice_profile['top_words'][:8])}. "
            f"Emoji style: {', '.join(voice_profile['emoji']) or 'none'}. "
            "Keep it to one or two sentences.")
        return self._complete("draft_post", [{"role": "user", "content": prompt}],
                              max_tokens=150)

    def judge_pair(self, audit_a_text, audit_b_text, criteria):
        prompt = (
            "Compare two marketing audits for the same business and pick the better one.\n"
            f"Criteria: {criteria}\n\nAUDIT A:\n{audit_a_text}\n\nAUDIT B:\n{audit_b_text}\n\n"
            "Reply with exactly one word: A, B, or tie.")
        out = self._complete("judge_pair", [{"role": "user", "content": prompt}],
                             max_tokens=10)
        return out.strip().upper()[:4] if out.strip().upper()[:4] in ("A", "B", "TIE") else "tie"


def get_provider(name=None):
    """Factory. Default (and the deliverable run): local, zero-cost.
    Set MARKETME_PROVIDER=openai plus MARKETME_API_KEY to use the paid path."""
    name = (name or os.environ.get("MARKETME_PROVIDER", "local")).lower()
    if name in ("local", "zero-cost", "none"):
        return LocalProvider()
    if name in ("openai", "openai-compatible", "paid"):
        return OpenAICompatibleProvider()
    raise ValueError(f"Unknown provider {name!r} (use 'local' or 'openai')")
