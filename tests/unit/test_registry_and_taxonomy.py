from __future__ import annotations

import hashlib
import itertools
from collections import OrderedDict
from pathlib import Path

import pytest

from roster_engine import plan_commutative_map_reduce as exported_map_reduce
from roster_engine.models import (
    AgentProfile,
    Echelon,
    ModelTier,
    PackageTarget,
    PipelineStage,
    PriorityTier,
    RiskDoor,
    RuleSpec,
    SkillSpec,
)
from roster_engine.presets import SQUAD_PRESETS, build_default_registry
from roster_engine.registry import (
    MAX_SESSIONS,
    RosterRegistry,
    SessionRegistry,
    session_registry,
)
from roster_engine.taxonomy import TaxonomyEngine, plan_commutative_map_reduce


def _make_agent(
    agent_id: str,
    *,
    echelon: Echelon = Echelon.SENIOR_BUILDER,
    model_tier: ModelTier = ModelTier.STANDARD,
    domains: tuple[str, ...] = ("software_engineering",),
    stages: tuple[PipelineStage, ...] = (PipelineStage.STAGE_3_EXECUTE,),
    risk_door: RiskDoor = RiskDoor.TWO_WAY_DOOR,
    priority: PriorityTier = PriorityTier.P1_HIGH,
    tags: tuple[str, ...] = ("python", "backend"),
    description: str = "Builds modular backend services",
) -> AgentProfile:
    return AgentProfile(
        id=agent_id,
        name=f"Agent {agent_id}",
        echelon=echelon,
        role=f"Role for {agent_id}",
        model_tier=model_tier,
        domains=domains,
        stages=stages,
        risk_door=risk_door,
        priority=priority,
        tags=tags,
        description=description,
        tools=("read_file", "edit_file"),
        max_parallel=2,
    )


def test_registry_full_crud_and_persistence(tmp_path: Path) -> None:
    reg = RosterRegistry()
    agent = _make_agent("builder_1")
    skill = SkillSpec(
        id="skill_1",
        name="Skill One",
        domain="biotech_pipeline",
        description="Analyze sequencing reads",
        stages=(PipelineStage.STAGE_1_RECON,),
        tags=("genomics", "fast"),
        triggers=("fastq",),
    )
    rule = RuleSpec(
        id="rule_1",
        title="Rule One",
        domain="biotech_pipeline",
        risk_door=RiskDoor.ONE_WAY_DOOR,
        priority=PriorityTier.P0_CRITICAL,
        description="Never mutate raw FASTQ inputs.",
        stages=(PipelineStage.STAGE_0_PREP,),
        tags=("immutable",),
    )
    pkg = PackageTarget(
        id="pkg_1",
        name="Core Package",
        path="packages/core",
        loc=1200,
        domain="biotech_pipeline",
        priority=PriorityTier.P1_HIGH,
        risk_door=RiskDoor.TWO_WAY_DOOR,
        tags=("core",),
    )

    reg.register_agent(agent)
    reg.register_skill(skill)
    reg.register_rule(rule)
    reg.register_package(pkg)

    with pytest.raises(ValueError, match="already registered"):
        reg.register_agent(agent)

    assert reg.get_agent("builder_1").name == "Agent builder_1"
    updated_agent = reg.update_agent("builder_1", name="Updated Builder", max_parallel=4)
    assert updated_agent.name == "Updated Builder"
    assert reg.get_agent("builder_1").max_parallel == 4

    updated_skill = reg.update_skill("skill_1", description="Updated skill")
    assert updated_skill.description == "Updated skill"
    updated_rule = reg.update_rule("rule_1", enforced=False)
    assert updated_rule.enforced is False
    updated_pkg = reg.update_package("pkg_1", loc=2500)
    assert updated_pkg.loc == 2500

    cloned = reg.clone_with_overrides(
        agents=[_make_agent("builder_2")],
        remove_ids={"skills": ["skill_1"]},
    )
    assert len(cloned.list_agents()) == 2
    assert len(cloned.list_skills()) == 0
    assert len(reg.list_skills()) == 1

    json_path = tmp_path / "nested" / "registry.json"
    reg.save(json_path)
    loaded = RosterRegistry.load(json_path)
    assert loaded.get_agent("builder_1").name == "Updated Builder"
    assert loaded.get_skill("skill_1").domain == "biotech_pipeline"
    assert loaded.get_rule("rule_1").enforced is False
    assert loaded.get_package("pkg_1").loc == 2500

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON root must be an object"):
        RosterRegistry.load(bad_json)

    removed = reg.remove_agent("builder_1")
    assert removed.id == "builder_1"
    with pytest.raises(KeyError, match="not found"):
        reg.get_agent("builder_1")
    with pytest.raises(KeyError, match="not found"):
        reg.update_agent("missing", name="Nope")
    with pytest.raises(KeyError, match="not found"):
        reg.remove_package("missing")


def test_taxonomy_all_six_group_by_schemes_and_custom_domain() -> None:
    reg = build_default_registry()
    custom_agent = _make_agent(
        "custom_bio_scout",
        echelon=Echelon.SCOUT_RESEARCHER,
        model_tier=ModelTier.FLASH,
        domains=("custom_biotech",),
        stages=(PipelineStage.STAGE_1_RECON,),
        tags=("genomics",),
    )
    reg.register_agent(custom_agent)
    reg.register_package(
        PackageTarget(id="p_heavy", name="Heavy", path="p/heavy", loc=2400, domain="custom_biotech")
    )
    reg.register_package(
        PackageTarget(id="p_med", name="Med", path="p/med", loc=900, domain="custom_biotech")
    )
    reg.register_package(
        PackageTarget(id="p_light", name="Light", path="p/light", loc=250, domain="custom_biotech")
    )

    engine = TaxonomyEngine(reg)

    by_echelon = engine.group_by("echelon")
    assert Echelon.SCOUT_RESEARCHER.value in by_echelon

    by_domain = engine.group_by("domain")
    assert "custom_biotech" in by_domain
    assert any(item["id"] == "custom_bio_scout" for item in by_domain["custom_biotech"])

    by_stage = engine.group_by("stage")
    assert PipelineStage.STAGE_1_RECON.value in by_stage

    by_pr = engine.group_by("priority_risk")
    assert f"{PriorityTier.P1_HIGH.value}:{RiskDoor.TWO_WAY_DOOR.value}" in by_pr

    by_topo = engine.group_by("package_topology")
    assert any(p["id"] == "p_heavy" for p in by_topo["heavy_solo"])
    assert any(p["id"] == "p_med" for p in by_topo["medium_paired"])
    assert any(p["id"] == "p_light" for p in by_topo["light_quad"])

    by_presets = engine.group_by("combinator_presets")
    assert set(by_presets.keys()) == set(SQUAD_PRESETS.keys())

    with pytest.raises(ValueError, match="Unknown taxonomy scheme"):
        engine.group_by("nonexistent_scheme")


def test_taxonomy_select_combinators() -> None:
    reg = RosterRegistry(
        agents=[
            _make_agent(
                "a_flash",
                echelon=Echelon.SCOUT_RESEARCHER,
                model_tier=ModelTier.FLASH,
                domains=("sec", "eng"),
                stages=(PipelineStage.STAGE_1_RECON,),
                door=RiskDoor.READ_ONLY,
                tags=("recon", "fast"),
            )
            if False
            else AgentProfile(
                id="a_flash",
                name="Flash Scout",
                echelon=Echelon.SCOUT_RESEARCHER,
                role="Scout",
                model_tier=ModelTier.FLASH,
                domains=("sec", "eng"),
                stages=(PipelineStage.STAGE_1_RECON,),
                risk_door=RiskDoor.READ_ONLY,
                tags=("recon", "fast"),
            ),
            _make_agent(
                "a_deep",
                echelon=Echelon.ARCHITECT,
                model_tier=ModelTier.DEEP_PRO,
                domains=("eng",),
                stages=(PipelineStage.STAGE_2_SPEC_PLAN,),
                risk_door=RiskDoor.ONE_WAY_DOOR,
                tags=("design", "heavy"),
            ),
        ],
        skills=[
            SkillSpec(
                id="s_recon",
                name="Recon Skill",
                domain="sec",
                stages=(PipelineStage.STAGE_1_RECON,),
                tags=("recon", "audit"),
            ),
        ],
        rules=[
            RuleSpec(
                id="r_gate",
                title="Gate Rule",
                domain="sec",
                risk_door=RiskDoor.READ_ONLY,
                stages=(PipelineStage.STAGE_1_RECON,),
                tags=("recon",),
            ),
        ],
    )
    engine = TaxonomyEngine(reg)

    res_inter = engine.select(
        domains=["sec"],
        stages=[PipelineStage.STAGE_1_RECON],
        max_cost_tier=ModelTier.FLASH,
        door=RiskDoor.READ_ONLY,
        tags=["recon", "fast"],
        tag_mode="intersection",
    )
    assert [a.id for a in res_inter["agents"]] == ["a_flash"]
    assert res_inter["skills"] == []

    res_union = engine.select(
        domains=["sec", "eng"],
        tags=["fast", "design"],
        exclude_tags=["heavy"],
        tag_mode="union",
    )
    assert [a.id for a in res_union["agents"]] == ["a_flash"]


def test_pack_package_waves_loc_weights() -> None:
    pkgs = [
        PackageTarget(id="h1", name="H1", path="h1", loc=3000),
        PackageTarget(id="h2", name="H2", path="h2", loc=2000),
        PackageTarget(id="m1", name="M1", path="m1", loc=1500),
        PackageTarget(id="m2", name="M2", path="m2", loc=800),
        PackageTarget(id="m3", name="M3", path="m3", loc=600),
        PackageTarget(id="l1", name="L1", path="l1", loc=500),
        PackageTarget(id="l2", name="L2", path="l2", loc=400),
        PackageTarget(id="l3", name="L3", path="l3", loc=300),
        PackageTarget(id="l4", name="L4", path="l4", loc=200),
        PackageTarget(id="l5", name="L5", path="l5", loc=100),
    ]
    engine = TaxonomyEngine(RosterRegistry(packages=pkgs))
    waves = engine.pack_package_waves()

    assert [[p.id for p in w] for w in waves] == [
        ["h1"],
        ["h2"],
        ["m1", "m2"],
        ["m3"],
        ["l1", "l2", "l3", "l4"],
        ["l5"],
    ]

    with pytest.raises(ValueError, match="max_per_wave"):
        engine.pack_package_waves(max_per_wave=0)


def test_route_rust_and_bm25_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    reg = build_default_registry()
    engine = TaxonomyEngine(reg)

    rust_or_py = engine.route("security vulnerability audit and threat modeling", top_k=3)
    assert len(rust_or_py) == 3
    assert all("id" in r and "score" in r for r in rust_or_py)

    assert engine.route("anything", top_k=0) == []

    # Force pure-Python BM25 fallback path
    monkeypatch.setattr("roster_engine.taxonomy._load_rust_core", lambda: None)
    py_results = engine.route("visual pixel diff screenshot verification", top_k=3)
    assert len(py_results) == 3
    assert py_results[0]["score"] >= py_results[1]["score"] >= py_results[2]["score"]

    empty_query = engine.route("   ", top_k=2)
    assert len(empty_query) == 2
    assert all(item["score"] == 0.0 for item in empty_query)


def test_plan_waves_bernstein_and_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = TaxonomyEngine(RosterRegistry())
    assert engine.plan_waves([]) == []

    tasks = [
        {"id": "t1", "reads": ["a.py"], "writes": ["b.py"], "depends_on": []},
        {"id": "t2", "reads": ["c.py"], "writes": ["d.py"], "depends_on": []},
        # RAW conflict with t1 (reads b.py)
        {"id": "t3", "reads": ["b.py"], "writes": ["e.py"], "depends_on": []},
        # Explicit dependency on t1
        {"id": "t4", "reads": ["f.py"], "writes": ["g.py"], "depends_on": ["t1"]},
    ]
    nodes = engine.plan_waves(tasks, max_depth=3, max_parallel_per_wave=4)
    wave_by_id = {n.id: n.wave_index for n in nodes}
    assert len(nodes) == 4
    assert wave_by_id["t1"] == wave_by_id["t2"]
    assert wave_by_id["t4"] > wave_by_id["t1"]

    # Force Python fallback to verify RAW/WAR/WAW separation & validation errors
    monkeypatch.setattr("roster_engine.taxonomy._load_rust_core", lambda: None)
    py_nodes = engine.plan_waves(tasks, max_depth=2, max_parallel_per_wave=4)
    py_wave = {n.id: n.wave_index for n in py_nodes}
    assert py_wave["t1"] == py_wave["t2"] == 0
    assert py_wave["t3"] >= 1
    assert py_wave["t4"] >= 1

    # Cycle handling in Python fallback terminates cleanly
    cycle_tasks = [
        {"id": "c1", "reads": [], "writes": ["x"], "depends_on": ["c2"]},
        {"id": "c2", "reads": [], "writes": ["y"], "depends_on": ["c1"]},
    ]
    cycle_nodes = engine.plan_waves(cycle_tasks, max_depth=2, max_parallel_per_wave=2)
    assert {n.id for n in cycle_nodes} == {"c1", "c2"}

    with pytest.raises(ValueError, match="max_depth"):
        engine.plan_waves(tasks, max_depth=0)
    with pytest.raises(ValueError, match="max_parallel_per_wave"):
        engine.plan_waves(tasks, max_parallel_per_wave=0)


def test_session_registry_lru_eviction_and_recency() -> None:
    assert MAX_SESSIONS == 256
    assert isinstance(session_registry, OrderedDict)
    assert session_registry.max_sessions == 256

    lru = SessionRegistry()
    assert lru.max_sessions == 256

    for idx in range(MAX_SESSIONS):
        lru[f"s-{idx:03d}"] = RosterRegistry()
    assert len(lru) == MAX_SESSIONS

    # Refresh s-000 via __getitem__, s-001 via get(), s-002 via __setitem__, s-003 via setdefault()
    _ = lru["s-000"]
    assert lru.get("s-001") is not None
    assert lru.get("missing-session") is None
    lru["s-002"] = RosterRegistry()
    _ = lru.setdefault("s-003")

    # Adding 4 more sessions must evict the 4 least-recently-used untouched keys (s-004..s-007)
    for idx in range(MAX_SESSIONS, MAX_SESSIONS + 4):
        lru.get_or_create(f"s-{idx:03d}", RosterRegistry)

    assert len(lru) == MAX_SESSIONS
    for retained in ("s-000", "s-001", "s-002", "s-003", "s-256", "s-259"):
        assert retained in lru
    for evicted in ("s-004", "s-005", "s-006", "s-007"):
        assert evicted not in lru

    with pytest.raises(ValueError, match="max_sessions"):
        SessionRegistry(max_sessions=0)


def test_plan_commutative_map_reduce_permutation_invariance_and_anchor_digest() -> None:
    assert exported_map_reduce is plan_commutative_map_reduce

    anchor_spec = "spec:v1:deterministic-audit"
    expected_digest = hashlib.sha256(anchor_spec.encode()).hexdigest()

    shards = ["shard-delta", "shard-alpha", "shard-charlie", "shard-bravo"]

    def _map_fn(shard: str, digest: str) -> dict[str, str]:
        return {
            "inverted": shard[::-1],
            "anchor": digest,
            "shard": shard,
        }

    def _reduce_fn(outputs: list[dict[str, str]], digest: str) -> dict[str, object]:
        return {
            "anchor_digest": digest,
            "items": [o["shard"] for o in outputs],
        }

    baseline = plan_commutative_map_reduce(
        anchor_spec,
        shards,
        map_fn=_map_fn,
        reduce_fn=_reduce_fn,
        max_parallel_per_wave=2,
    )
    assert baseline["anchor_digest"] == expected_digest
    assert baseline["shard_count"] == 4
    assert all(r["anchor_digest"] == expected_digest for r in baseline["shard_results"])
    assert all(t["metadata"]["anchor_digest"] == expected_digest for t in baseline["map_tasks"])
    assert all(w["metadata"]["anchor_digest"] == expected_digest for w in baseline["waves"])

    # Verify canonical sort by map output (not merely input shard name)
    sorted_inverted = [o["inverted"] for o in baseline["map_outputs"]]
    assert sorted_inverted == sorted(sorted_inverted)

    # Every permutation of shards must produce the exact same plan and reduced output
    for perm in itertools.permutations(shards):
        res = TaxonomyEngine.plan_commutative_map_reduce(
            anchor_spec,
            list(perm),
            map_fn=_map_fn,
            reduce_fn=_reduce_fn,
            max_parallel_per_wave=2,
        )
        assert res == baseline

    # Duplicate shards must also remain invariant under permutation
    dup_a = plan_commutative_map_reduce(anchor_spec, ["b", "a", "b", "c"])
    dup_b = plan_commutative_map_reduce(anchor_spec, ["c", "b", "a", "b"])
    assert dup_a == dup_b
    assert dup_a["shards"] == ["a", "b", "b", "c"]

    # Empty shards & validation
    empty = plan_commutative_map_reduce(anchor_spec, [])
    assert empty["anchor_digest"] == expected_digest
    assert empty["shard_count"] == 0
    assert empty["waves"] == []

    with pytest.raises(ValueError, match="max_parallel_per_wave"):
        plan_commutative_map_reduce(anchor_spec, shards, max_parallel_per_wave=0)
