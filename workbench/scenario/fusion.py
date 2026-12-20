"""All-source fusion: from rated reports to likelihood and analytic confidence.

The method is deliberately simple and fully visible, because the point is to
teach, not to be a real analytic engine. Every number below is a notional
teaching constant, not doctrine.

1. **Weight each report** by:
   * source reliability (Admiralty A-F) and information credibility (1-6),
   * freshness (age against the scenario clock),
   * a penalty when the report is second-hand,
   * the health of the feed it came through (J6 link status).
2. **Count echoes once.** Reports that share an ``origin_id`` (one news story
   and its reposts) are one piece of evidence: only the strongest counts.
3. **Set aside suspected influence items** (reports with influence indicators).
   They are listed, never counted for or against.
4. **Net evidence** = supporting weight - contradicting weight, turned into a
   probability with a sceptical logistic curve (one decent report alone does
   not move a claim past even chance).
5. **Likelihood words** follow the public ICD 203 estimative scale.
6. **Confidence** (low / moderate / high) is about the side the evidence
   favours: how many *independent disciplines* agree, whether a strong fresh
   report exists, and whether significant evidence the other way stands.
   High needs 3+ disciplines and a strong fresh report; moderate needs 2
   disciplines or one strong fresh report; significant opposing evidence
   lowers it one step.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

RELIABILITY_WEIGHT = {"A": 1.0, "B": 0.8, "C": 0.6, "D": 0.4, "E": 0.2, "F": 0.3}
RELIABILITY_MEANING = {
    "A": "completely reliable", "B": "usually reliable", "C": "fairly reliable",
    "D": "not usually reliable", "E": "unreliable", "F": "reliability cannot be judged",
}
CREDIBILITY_WEIGHT = {"1": 1.0, "2": 0.8, "3": 0.6, "4": 0.4, "5": 0.2, "6": 0.3}
CREDIBILITY_MEANING = {
    "1": "confirmed by other sources", "2": "probably true", "3": "possibly true",
    "4": "doubtful", "5": "improbable", "6": "truth cannot be judged",
}
FEED_WEIGHT = {"NOMINAL": 1.0, "DEGRADED": 0.6, "OFFLINE": 0.0, "UNKNOWN": 0.5}
SECOND_HAND_FACTOR = 0.7

FRESH_HOURS = 6       # at or under: full weight
RECENT_HOURS = 24     # at or under: half weight; older: quarter weight

CORROBORATION_FLOOR = 0.3      # a discipline "corroborates" if one of its reports weighs this much
SIGNIFICANT_CONTRADICTION = 0.3
SCEPTICISM_OFFSET = 1.0        # net evidence needed to reach even chance
SLOPE = 1.5

# ICD 203 estimative language: (upper bound of probability, words).
LIKELIHOOD_SCALE = [
    (0.05, "almost no chance"),
    (0.20, "very unlikely"),
    (0.45, "unlikely"),
    (0.55, "roughly even chance"),
    (0.80, "likely"),
    (0.95, "very likely"),
    (1.01, "almost certain"),
]
CONFIDENCE_ORDER = ["low", "moderate", "high"]


def freshness(age_hours: float) -> float:
    if age_hours <= FRESH_HOURS:
        return 1.0
    if age_hours <= RECENT_HOURS:
        return 0.5
    return 0.25


def likelihood_words(probability: float) -> str:
    for upper, words in LIKELIHOOD_SCALE:
        if probability < upper:
            return words
    return LIKELIHOOD_SCALE[-1][1]


def age_hours(observed_at: str, now: datetime) -> float:
    return round((now - datetime.fromisoformat(observed_at)).total_seconds() / 3600, 1)


def weigh_report(report: Mapping[str, Any], feed_status: str, now: datetime) -> dict[str, Any]:
    """Return the report's weight and the factors that produced it."""
    age = age_hours(report["observed_at"], now)
    factors = {
        "reliability": RELIABILITY_WEIGHT[report["reliability"]],
        "credibility": CREDIBILITY_WEIGHT[report["credibility"]],
        "freshness": freshness(age),
        "second_hand": SECOND_HAND_FACTOR if report.get("second_hand") else 1.0,
        "feed": FEED_WEIGHT.get(feed_status, FEED_WEIGHT["UNKNOWN"]),
    }
    weight = math.prod(factors.values())
    return {
        "report_id": report["id"],
        "discipline": report["discipline"],
        "stance": report["stance"],
        "rating": f"{report['reliability']}{report['credibility']}",
        "rating_meaning": f"{RELIABILITY_MEANING[report['reliability']]}; {CREDIBILITY_MEANING[report['credibility']]}",
        "age_hours": age,
        "feed_status": feed_status,
        "factors": factors,
        "weight": round(weight, 3),
        "origin_id": report.get("origin_id", report["id"]),
    }


def fuse(
    reports: Iterable[Mapping[str, Any]],
    feed_status_by_asset: Mapping[str, str],
    now: datetime,
) -> dict[str, Any]:
    """Fuse the reports bearing on one hypothesis into an assessment."""
    weighed: list[dict[str, Any]] = []
    set_aside: list[dict[str, Any]] = []
    for report in reports:
        if report.get("influence_indicators"):
            set_aside.append({
                "report_id": report["id"],
                "discipline": report["discipline"],
                "reason": "suspected influence operation: " + "; ".join(report["influence_indicators"]),
            })
            continue
        if report["stance"] not in ("supports", "contradicts"):
            continue
        status = feed_status_by_asset.get(report.get("asset", ""), "UNKNOWN")
        weighed.append(weigh_report(report, status, now))

    # Echoes: keep only the strongest report per origin.
    counted: dict[str, dict[str, Any]] = {}
    echoes: list[dict[str, Any]] = []
    for item in sorted(weighed, key=lambda w: w["weight"], reverse=True):
        key = item["origin_id"]
        if key in counted:
            item["counted"] = False
            item["note"] = f"echo of {counted[key]['report_id']}; counted once"
            echoes.append(item)
        else:
            item["counted"] = True
            counted[key] = item
    evidence = list(counted.values())

    support = sum(e["weight"] for e in evidence if e["stance"] == "supports")
    contra = sum(e["weight"] for e in evidence if e["stance"] == "contradicts")
    net = support - contra
    probability = 1 / (1 + math.exp(-SLOPE * (net - SCEPTICISM_OFFSET)))

    # Confidence is about the side the evidence favours: for a claim the evidence
    # refutes, strong contradicting reporting is what makes us confident.
    side = "supports" if net >= 0 else "contradicts"
    opposing = contra if side == "supports" else support
    corroborating = sorted({e["discipline"] for e in evidence if e["stance"] == side and e["weight"] >= CORROBORATION_FLOOR})
    strong_fresh = [
        e["report_id"] for e in evidence
        if e["stance"] == side and e["factors"]["freshness"] == 1.0
        and e["factors"]["reliability"] >= 0.8 and e["factors"]["credibility"] >= 0.8 and e["factors"]["feed"] == 1.0
    ]
    contradiction_significant = opposing >= SIGNIFICANT_CONTRADICTION

    if len(corroborating) >= 3 and strong_fresh:
        confidence = "high"
    elif len(corroborating) >= 2 or strong_fresh:
        confidence = "moderate"
    else:
        confidence = "low"
    if contradiction_significant and confidence != "low":
        confidence = CONFIDENCE_ORDER[CONFIDENCE_ORDER.index(confidence) - 1]

    drivers: list[str] = []
    drivers.append(
        f"evidence {'supports' if side == 'supports' else 'refutes'} the hypothesis; "
        f"{len(corroborating)} independent discipline(s) agree"
        + (f": {', '.join(corroborating)}" if corroborating else "")
    )
    if strong_fresh:
        drivers.append(f"strong fresh reporting (B2 or better, under {FRESH_HOURS} h, healthy feed): {', '.join(strong_fresh)}")
    else:
        drivers.append(f"no strong fresh report (B2 or better, under {FRESH_HOURS} h, healthy feed)")
    for e in evidence:
        if e["factors"]["freshness"] < 1.0 and e["stance"] == side and e["factors"]["reliability"] >= 0.8:
            drivers.append(f"{e['report_id']} ({e['discipline']}) is {e['age_hours']} h old, so it counts for less")
        if e["factors"]["second_hand"] < 1.0:
            drivers.append(f"{e['report_id']} ({e['discipline']}) is second-hand")
        if e["factors"]["feed"] < 1.0:
            drivers.append(f"{e['report_id']} came through a {e['feed_status']} feed")
    if echoes:
        drivers.append(f"{len(echoes)} echo report(s) counted once with their original")
    if set_aside:
        drivers.append(f"{len(set_aside)} report(s) set aside as suspected influence items")
    if opposing:
        drivers.append(
            f"opposing weight {opposing:.2f}" + (" is significant and lowers confidence" if contradiction_significant else " is outweighed")
        )

    would_change: list[str] = []
    if confidence != "high":
        missing = [d for d in ("GEOINT", "SIGINT", "MASINT", "HUMINT") if d not in corroborating]
        if missing:
            would_change.append(f"fresh corroboration from {', '.join(missing)}")
        if not strong_fresh:
            would_change.append(f"a B2-or-better report under {FRESH_HOURS} h old through a healthy feed")
    would_change.append("credible reporting the other way from an independent discipline would lower confidence")

    return {
        "probability": round(probability, 2),
        "likelihood": likelihood_words(probability),
        "confidence": confidence,
        "net_evidence": round(net, 3),
        "supporting_weight": round(support, 3),
        "contradicting_weight": round(contra, 3),
        "evidence_favours": side,
        "corroborating_disciplines": corroborating,
        "drivers": drivers,
        "would_change": would_change,
        "evidence": evidence,
        "echoes": echoes,
        "set_aside": set_aside,
    }


def confidence_at_least(actual: str, minimum: str) -> bool:
    return CONFIDENCE_ORDER.index(actual) >= CONFIDENCE_ORDER.index(minimum)
