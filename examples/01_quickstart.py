"""Quickstart example for roster-engine: registry, 6 taxonomy schemes, routing, and wave planning."""

from __future__ import annotations

import json

from roster_engine import (
    ModelTier,
    PipelineStage,
    RiskDoor,
    TaxonomyEngine,
    build_default_registry,
)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    """Run basic roster inspection, grouping, routing, and wave planning."""
    registry = build_default_registry()
    engine = TaxonomyEngine(registry)

    print(
        f"Loaded default roster: {len(registry.list_agents())} agents, "
        f"{len(registry.list_skills())} skills, "
        f"{len(registry.list_rules())} rules, "
        f"{len(registry.list_packages())} packages"
    )

    # 1. Inspect all 6 taxonomy grouping schemes
    scheme_counts: dict[str, int] = {}
    for scheme in TaxonomyEngine.VALID_SCHEMES:
        groups = engine.group_by(scheme)
        scheme_counts[scheme] = len(groups)
    print("Taxonomy scheme bucket counts:", json.dumps(scheme_counts, sort_keys=True))
    _require(len(scheme_counts) == 6, "Expected all 6 taxonomy schemes")

    # 2. Compose a filtered squad using set combinators
    squad = engine.select(
        domains=["software_engineering", "security_supply_chain"],
        stages=[PipelineStage.STAGE_1_RECON, PipelineStage.STAGE_3_EXECUTE],
        max_cost_tier=ModelTier.STANDARD,
        door=RiskDoor.TWO_WAY_DOOR,
        tags=["typing", "refactoring"],
        tag_mode="union",
    )
    agent_ids = [agent.id for agent in squad["agents"]]
    print("Selected TWO_WAY_DOOR builders:", agent_ids)
    _require("builder-senior-core" in agent_ids, "Expected builder-senior-core in squad")

    # 3. Route a natural-language prompt using BM25
    routes = engine.route("adversarial security code review and supply chain audit", top_k=3)
    print("Top-3 routes:", json.dumps(routes, sort_keys=True))
    _require(len(routes) == 3, "Expected top 3 route matches")

    # 4. Schedule Bernstein-disjoint execution waves
    tasks = [
        {"id": "scan_auth", "reads": ["auth.py"], "writes": ["reports/auth.json"], "depends_on": []},
        {"id": "scan_api", "reads": ["api.py"], "writes": ["reports/api.json"], "depends_on": []},
        {
            "id": "patch_auth",
            "reads": ["reports/auth.json"],
            "writes": ["auth.py"],
            "depends_on": ["scan_auth"],
        },
        {
            "id": "summarize",
            "reads": ["reports/auth.json", "reports/api.json"],
            "writes": ["SUMMARY.md"],
            "depends_on": ["scan_auth", "scan_api"],
        },
    ]
    waves = engine.plan_waves(tasks, max_depth=2, max_parallel_per_wave=4)
    wave_summary = [(node.wave_index, node.id) for node in waves]
    print("Planned Bernstein waves:", wave_summary)
    _require(len(waves) == len(tasks), "Expected every task scheduled")


if __name__ == "__main__":
    main()
