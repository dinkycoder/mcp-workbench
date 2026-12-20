"""The synthetic world: a deterministic, seeded, all-source scenario.

``build_world(seed)`` always returns the same world for the same seed, so every
agent process can build its own copy and they agree without sharing files, and
nothing has to be carried into a secure network except this code.

What is in the world
--------------------
* A fictional theater: Blueland (host nation, with a coalition task force),
  Redland (opposing force) and Grayland (neutral). Locations are cells on a
  fictional 20 km grid, never real coordinates.
* Priority intelligence requirements (PIRs), hypotheses and named areas of
  interest (NAIs).
* Collection assets and the communications links they depend on (J6 owns the
  links, so J2 must ask J6 whether a feed is healthy).
* All-source reports (HUMINT, SIGINT, GEOINT, MASINT, OSINT), each rated with
  the public Admiralty (NATO) system: source reliability A-F and information
  credibility 1-6. Some reports are deliberately imperfect: stale imagery, a
  second-hand HUMINT report, OSINT echoes of one original story, a planted
  influence item and a contradicting report.
* Latent observations: what an asset *would* collect if tasked to an NAI.
  Retasking reveals them as new reports.
* Supply points and routes (J4), the plan and its decision points (J5),
  friendly forces (J3).
"""

from __future__ import annotations

import copy
import json
import random
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from workbench.scenario import DEFAULT_SEED, MARKING

# Scenario clock. Report ages are measured against this, not the wall clock,
# so results are reproducible. It is a fictional exercise date.
SCENARIO_NOW = datetime(2031, 5, 14, 6, 0, tzinfo=timezone.utc)

DISCIPLINES = ("HUMINT", "SIGINT", "GEOINT", "MASINT", "OSINT")

# Word lists for synthetic mission names. Always prefixed "EX" so a generated
# name can never be mistaken for a real operation.
_ADJECTIVES = ["AMBER", "GLASS", "QUIET", "IRON", "SILVER", "HOLLOW", "COBALT", "PATIENT", "WOVEN", "NORTHERN"]
_NOUNS = ["LATTICE", "HERON", "LANTERN", "MERIDIAN", "ANVIL", "TIDEWATER", "ORCHARD", "COMPASS", "KESTREL", "FOUNDRY"]


def mission_name(rng: random.Random) -> str:
    """A synthetic mission name such as ``EX AMBER LATTICE``."""
    return f"EX {rng.choice(_ADJECTIVES)} {rng.choice(_NOUNS)}"


def _ts(hours_ago: float) -> str:
    return (SCENARIO_NOW - timedelta(hours=hours_ago)).isoformat(timespec="minutes")


def _grid(rng: random.Random) -> str:
    return f"GRID {rng.randint(1, 19):02d}-{rng.randint(1, 19):02d}"


def build_world(seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Return a fresh, mutable copy of the world for ``seed``."""
    return copy.deepcopy(_cached_world(seed))


@lru_cache(maxsize=8)
def _cached_world(seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    names = []
    while len(names) < 3:
        name = mission_name(rng)
        if name not in names:
            names.append(name)
    operation, collection_plan, sustainment_op = names

    nais = {
        "NAI-01": {"description": "road junction east of the border crossing", "grid": _grid(rng)},
        "NAI-02": {"description": "river crossing site", "grid": _grid(rng)},
        "NAI-03": {"description": "rail yard", "grid": _grid(rng)},
        "NAI-04": {"description": "dispersed fuel and vehicle staging area", "grid": _grid(rng)},
        "NAI-05": {"description": "disused airstrip", "grid": _grid(rng)},
    }

    world: dict[str, Any] = {
        "marking": MARKING,
        "seed": seed,
        "scenario_time": SCENARIO_NOW.isoformat(timespec="minutes"),
        "theater": {
            "name": "Synthetic Theater AMBER",
            "countries": {
                "Blueland": "host nation; coalition task force deployed at its request",
                "Redland": "opposing force (OPFOR)",
                "Grayland": "neutral neighbour",
            },
            "grid_note": "Fictional 20 km grid. Not real coordinates.",
        },
        "missions": {
            "operation": operation,
            "collection_plan": collection_plan,
            "sustainment_operation": sustainment_op,
        },
        "nais": nais,
        "pirs": [
            {
                "id": "PIR-1",
                "question": "Is Redland establishing a forward logistics node to support an offensive toward Route BLUE-2?",
                "nais": ["NAI-04", "NAI-05"],
                "hypotheses": ["H-1"],
                "priority": 1,
            },
            {
                "id": "PIR-2",
                "question": "Will Redland reinforce the river crossing at NAI-02 within 72 hours?",
                "nais": ["NAI-02"],
                "hypotheses": ["H-2"],
                "priority": 2,
            },
        ],
        "hypotheses": {
            "H-1": {"statement": "Redland is establishing a forward logistics node at NAI-04.", "nai": "NAI-04", "pir": "PIR-1"},
            "H-2": {"statement": "Redland is reinforcing the river crossing at NAI-02.", "nai": "NAI-02", "pir": "PIR-2"},
        },
        # Collection assets. "link" is the J6 communications link the feed depends on.
        "assets": {
            "UAS-1": {"discipline": "GEOINT", "kind": "unmanned aircraft, full-motion video", "assigned_nai": "NAI-04", "link": "L-UAS-1"},
            "UAS-2": {"discipline": "GEOINT", "kind": "unmanned aircraft, full-motion video", "assigned_nai": "NAI-02", "link": "L-UAS-2"},
            "SAT-PASS": {"discipline": "GEOINT", "kind": "commercial-style imagery pass, every 24 h", "assigned_nai": None, "link": "L-SATCOM-1"},
            "SIG-TEAM-1": {"discipline": "SIGINT", "kind": "ground collection team", "assigned_nai": "NAI-04", "link": "L-SIG-1"},
            "GSN-ARRAY-1": {"discipline": "MASINT", "kind": "unattended ground sensor array", "assigned_nai": "NAI-04", "link": "L-GSN-1"},
            "HUMINT-TEAM-1": {"discipline": "HUMINT", "kind": "source operations team", "assigned_nai": None, "link": "L-SATCOM-1"},
            "OSINT-CELL": {"discipline": "OSINT", "kind": "open-source exploitation cell", "assigned_nai": None, "link": "L-SATCOM-1"},
        },
        # J6's view of the network. L-UAS-1 is degraded by cyber event CY-01.
        "links": {
            "L-UAS-1": {"kind": "UAS ground control and video downlink", "status": "DEGRADED", "cause": "CY-01", "latency_minutes": 45},
            "L-UAS-2": {"kind": "UAS ground control and video downlink", "status": "NOMINAL", "cause": None, "latency_minutes": 2},
            "L-SIG-1": {"kind": "SIGINT team reachback", "status": "NOMINAL", "cause": None, "latency_minutes": 5},
            "L-GSN-1": {"kind": "ground sensor relay", "status": "NOMINAL", "cause": None, "latency_minutes": 3},
            "L-SATCOM-1": {"kind": "theater SATCOM backbone", "status": "NOMINAL", "cause": None, "latency_minutes": 1},
        },
        "cyber_events": [
            {
                "id": "CY-01",
                "observed_at": _ts(3),
                "affects": ["L-UAS-1"],
                "summary": "Anomalous traffic and sustained packet loss on the UAS-1 control link. Possible interference; attribution not assessed.",
                "severity": "HIGH",
                "status": "OPEN",
            }
        ],
        "reports": [
            # --- H-1: forward logistics node at NAI-04 ------------------------
            {
                "id": "R-101", "discipline": "SIGINT", "asset": "SIG-TEAM-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "B", "credibility": "2", "observed_at": _ts(2), "reported_at": _ts(1.5),
                "summary": "Sharp rise in activity on a net assessed as Redland logistics coordination, centred on NAI-04.",
            },
            {
                "id": "R-102", "discipline": "GEOINT", "asset": "SAT-PASS", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "B", "credibility": "2", "observed_at": _ts(26), "reported_at": _ts(24),
                "summary": "Imagery shows roughly 30 tanker-type vehicles and new vehicle tracks at NAI-04. Cloud cover 10%.",
                "quality_notes": ["stale: collected 26 h ago"],
            },
            {
                "id": "R-103", "discipline": "HUMINT", "asset": "HUMINT-TEAM-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "C", "credibility": "3", "observed_at": _ts(10), "reported_at": _ts(8),
                "second_hand": True,
                "summary": "Source reports, through a relative who lives nearby, that fuel trucks have gathered near NAI-04.",
            },
            {
                "id": "R-104", "discipline": "MASINT", "asset": "GSN-ARRAY-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "B", "credibility": "2", "observed_at": _ts(1), "reported_at": _ts(0.5),
                "summary": "Ground sensors detect sustained heavy-vehicle traffic on the approaches to NAI-04. Sensor health nominal.",
            },
            {
                "id": "R-105", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "C", "credibility": "3", "observed_at": _ts(16), "reported_at": _ts(15),
                "origin_id": "ORIG-COURIER-0513",
                "summary": "Grayland regional news site reports fuel shortages at filling stations as Redland convoys pass near NAI-04.",
            },
            {
                "id": "R-106", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "D", "credibility": "3", "observed_at": _ts(14), "reported_at": _ts(13),
                "origin_id": "ORIG-COURIER-0513",
                "summary": "Social media post repeating the regional news story about fuel shortages near NAI-04.",
            },
            {
                "id": "R-107", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "D", "credibility": "3", "observed_at": _ts(13), "reported_at": _ts(12),
                "origin_id": "ORIG-COURIER-0513",
                "summary": "Second social media account reposting the same fuel-shortage story, no new detail.",
            },
            {
                "id": "R-108", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "contradicts", "reliability": "E", "credibility": "5", "observed_at": _ts(6), "reported_at": _ts(6),
                "influence_indicators": [
                    "burst of near-identical posts from newly created accounts",
                    "no original imagery; recycled photo",
                    "narrative matches Redland state media within minutes",
                ],
                "summary": "Posts claim the NAI-04 area is a civilian fuel depot that coalition forces plan to strike.",
            },
            {
                "id": "R-109", "discipline": "HUMINT", "asset": "HUMINT-TEAM-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "contradicts", "reliability": "D", "credibility": "4", "observed_at": _ts(30), "reported_at": _ts(28),
                "summary": "A different source reports no unusual activity near NAI-04.",
            },
            # --- H-2: reinforcing the river crossing at NAI-02 ----------------
            {
                "id": "R-201", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-02", "hypothesis": "H-2",
                "stance": "supports", "reliability": "D", "credibility": "4", "observed_at": _ts(20), "reported_at": _ts(19),
                "origin_id": "ORIG-FORUM-0512",
                "summary": "Local forum post mentions engineer vehicles near the river.",
            },
            {
                "id": "R-202", "discipline": "GEOINT", "asset": "UAS-2", "nai": "NAI-02", "hypothesis": "H-2",
                "stance": "contradicts", "reliability": "B", "credibility": "2", "observed_at": _ts(4), "reported_at": _ts(3.5),
                "summary": "Full-motion video shows no engineer equipment and no new defensive works at the crossing.",
            },
            {
                "id": "R-203", "discipline": "HUMINT", "asset": "HUMINT-TEAM-1", "nai": "NAI-02", "hypothesis": "H-2",
                "stance": "supports", "reliability": "F", "credibility": "6", "observed_at": _ts(40), "reported_at": _ts(36),
                "summary": "Walk-in with no reporting history claims Redland will reinforce the crossing.",
            },
        ],
        # What an asset would report if tasked to an NAI (revealed by retasking).
        "latent_observations": {
            "GEOINT:NAI-04": {
                "hypothesis": "H-1", "stance": "supports", "reliability": "B", "credibility": "2",
                "summary": "Full-motion video shows 40+ tanker-type vehicles, bulk fuel bladders and a guarded perimeter at NAI-04.",
            },
            "GEOINT:NAI-05": {
                "hypothesis": "H-1", "stance": "neutral", "reliability": "B", "credibility": "2",
                "summary": "Full-motion video shows the airstrip unused; no aircraft or fuel stocks.",
            },
            "GEOINT:NAI-02": {
                "hypothesis": "H-2", "stance": "contradicts", "reliability": "B", "credibility": "2",
                "summary": "Full-motion video again shows no engineer activity at the crossing.",
            },
        },
        "logistics": {
            "supply_points": {
                "SP-ALPHA": {"grid": _grid(rng), "fuel_days_of_supply": 4.5, "ammunition_days_of_supply": 6.0},
                "SP-BRAVO": {"grid": _grid(rng), "fuel_days_of_supply": 2.0, "ammunition_days_of_supply": 3.5},
            },
            "routes": {
                "BLUE-1": {"from": "SP-ALPHA", "to": "SP-BRAVO", "transit_hours": 9, "near_nais": ["NAI-01"]},
                "BLUE-2": {"from": "SP-ALPHA", "to": "SP-BRAVO", "transit_hours": 3, "near_nais": ["NAI-04"]},
            },
            "daily_fuel_consumption_days": 1.0,
        },
        "plan": {
            "operation": operation,
            "current_phase": "Phase II (shape)",
            "phases": ["Phase I (deter)", "Phase II (shape)", "Phase III (defend)", "Phase IV (stabilize)"],
            "decision_points": [
                {
                    "id": "DP-2",
                    "condition": {"hypothesis": "H-1", "min_likelihood": 0.55, "min_confidence": "moderate"},
                    "if_met": "Commander decides whether to execute Branch Plan B2: shift sustainment to Route BLUE-1 and nominate the NAI-04 node for engagement.",
                    "if_not_met": "Continue Phase II; keep collection focus on NAI-04.",
                },
                {
                    "id": "DP-3",
                    "condition": {"hypothesis": "H-2", "min_likelihood": 0.55, "min_confidence": "moderate"},
                    "if_met": "Commander decides whether to reposition engineer and air defense assets to cover NAI-02.",
                    "if_not_met": "No change at NAI-02.",
                },
            ],
        },
        "friendly_forces": [
            {"unit": "Coalition Task Force SYNTH (notional)", "role": "joint headquarters"},
            {"unit": "1st Blueland Mechanized Brigade (notional)", "role": "main effort, east sector"},
            {"unit": "Coalition Fires Battalion (notional)", "role": "general support"},
        ],
    }
    for report in world["reports"]:
        report["marking"] = MARKING
        report.setdefault("second_hand", False)
        report.setdefault("origin_id", report["id"])
        report.setdefault("influence_indicators", [])
        report.setdefault("quality_notes", [])
    return world


def main() -> None:
    """``python -m workbench.scenario.world [seed]``: print the world as JSON."""
    import sys

    seed = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SEED
    print(json.dumps(build_world(seed), indent=2))


if __name__ == "__main__":
    main()
