"""Deterministic technical-noise filter (ROADMAP Phase 2, step 1). No LLM, no I/O.

Conservative by design: a change is TECHNICAL_NOISE only when EVERY changed fragment of the
diff matches a noise rule. Bare number changes are never noise (they may be a regulatory
threshold). Missing, empty or truncated diffs are never noise: they go to classification.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from contracts import ClassificationStatus
from orchestrator.domain import (
    ChangeInput,
    ClassificationResult,
    Confidence,
    Evidence,
    NextAction,
)

FILTER_VERSION = "noise_filter/v1"


@dataclass(frozen=True)
class NoiseRule:
    name: str
    pattern: re.Pattern[str]


def _rule(name: str, pattern: str) -> NoiseRule:
    return NoiseRule(name, re.compile(pattern, re.IGNORECASE))


DEFAULT_RULES: tuple[NoiseRule, ...] = (
    # Banner wording, not any mention: regulatory text may legitimately talk about cookies/consent.
    _rule(
        "cookie_banner",
        r"\b(accept|reject|allow|aceptar|rechazar|accepter|refuser)\b.{0,40}\bcookies?\b"
        r"|\bcookies?\b.{0,40}\b(settings|preferences|policy|configuración|política|paramètres)\b",
    ),
    # A counter needs a number next to the word.
    _rule(
        "visitor_counter",
        r"\d[\d.,]*\s*(visitors?|visitas|visites|page ?views|hits)\b"
        r"|\b(visitors?|visitas|visites|page ?views|hits)\s*:?\s*\d",
    ),
    _rule("copyright_footer", r"(©|\(c\)|copyright)\s*\d{4}"),
    _rule("tracking", r"\b(utm_[a-z]+|gclid|fbclid|_ga|_gid)\b"),
    _rule(
        "last_updated_stamp",
        r"^(last (updated|modified)|página actualizada|última actualización|dernière mise à jour)",
    ),
)


@dataclass(frozen=True)
class NoiseVerdict:
    is_noise: bool
    reason: str
    matched: tuple[tuple[str, str], ...] = ()  # (rule name, fragment)


def changed_fragments(patch: str) -> list[str]:
    """Added/removed text of a PageCrawl `diff.patch` (hunk and element headers excluded)."""
    fragments = []
    for line in patch.splitlines():
        if line.startswith(("+++", "---", "@@")) or not line.startswith(("+", "-")):
            continue
        fragments.append(line[1:].strip())
    return fragments


def evaluate(change: ChangeInput, rules: Sequence[NoiseRule] = DEFAULT_RULES) -> NoiseVerdict:
    if change.diff is None:
        return NoiseVerdict(False, "no_diff_available")
    if change.diff_truncated:
        return NoiseVerdict(False, "diff_truncated")
    fragments = [f for f in changed_fragments(change.diff) if f]
    if not fragments:
        return NoiseVerdict(False, "no_text_changes")

    matched = []
    for fragment in fragments:
        rule = next((r for r in rules if r.pattern.search(fragment)), None)
        if rule is None:
            return NoiseVerdict(False, "substantive_change")
        matched.append((rule.name, fragment))
    return NoiseVerdict(True, "all_changes_match_noise_rules", tuple(matched))


def to_result(verdict: NoiseVerdict) -> ClassificationResult:
    """Only valid for noise verdicts; non-noise changes go to semantic classification."""
    if not verdict.is_noise:
        raise ValueError("Only noise verdicts become a TECHNICAL_NOISE result")
    rules = sorted({name for name, _ in verdict.matched})
    return ClassificationResult(
        status=ClassificationStatus.TECHNICAL_NOISE,
        explanation=f"All changed text matches noise rules: {', '.join(rules)}",
        evidence=[Evidence(quote=fragment, source="diff") for _, fragment in verdict.matched[:10]],
        confidence=Confidence.HIGH,
        recommended_next_action=NextAction.PERSIST,
        classifier=FILTER_VERSION,
    )
