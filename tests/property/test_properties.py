from __future__ import annotations

from collections import defaultdict
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import Bundle, RuleBasedStateMachine, invariant, precondition, rule

from roster_engine.guards import ScoutDownshiftGuard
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
from roster_engine.registry import RosterRegistry
from roster_engine.taxonomy import TaxonomyEngine
from roster_engine.visual_diff import diff_rgba_buffers

_IDENT = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="_-"),
    min_size=1,
    max_size=16,
)
_TEXT = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd", "Zs"), whitelist_characters="_-.,"),
    min_size=0,
    max_size=32,
)
_STR_TUPLE = st.lists(_IDENT, max_size=4).map(tuple)
_STAGES = st.lists(st.sampled_from(list(PipelineStage)), max_size=3).map(tuple)
_METADATA: st.SearchStrategy[dict[str, Any]] = st.dictionaries(
    keys=_IDENT,
    values=st.one_of(st.integers(-100, 100), st.booleans(), _TEXT),
    max_size=3,
)

_AGENT_STRATEGY = st.builds(
    AgentProfile,
    id=_IDENT,
    name=_IDENT,
    echelon=st.sampled_from(list(Echelon)),
    role=_IDENT,
    model_tier=st.sampled_from(list(ModelTier)),
    domains=_STR_TUPLE,
    stages=_STAGES,
    risk_door=st.sampled_from(list(RiskDoor)),
    priority=st.sampled_from(list(PriorityTier)),
    tags=_STR_TUPLE,
    description=_TEXT,
    tools=_STR_TUPLE,
    max_parallel=st.integers(min_value=1, max_value=16),
    metadata=_METADATA,
)

_SKILL_STRATEGY = st.builds(
    SkillSpec,
    id=_IDENT,
    name=_IDENT,
    domain=_IDENT,
    description=_TEXT,
    stages=_STAGES,
    tags=_STR_TUPLE,
    triggers=_STR_TUPLE,
    required_tools=_STR_TUPLE,
    metadata=_METADATA,
)

_RULE_STRATEGY = st.builds(
    RuleSpec,
    id=_IDENT,
    title=_IDENT,
    domain=_IDENT,
    risk_door=st.sampled_from(list(RiskDoor)),
    priority=st.sampled_from(list(PriorityTier)),
    description=_TEXT,
    stages=_STAGES,
    tags=_STR_TUPLE,
    enforced=st.booleans(),
    metadata=_METADATA,
)

_PACKAGE_STRATEGY = st.builds(
    PackageTarget,
    id=_IDENT,
    name=_IDENT,
    path=_IDENT,
    loc=st.integers(min_value=0, max_value=100_000),
    domain=_IDENT,
    priority=st.sampled_from(list(PriorityTier)),
    risk_door=st.sampled_from(list(RiskDoor)),
    dependencies=_STR_TUPLE,
    tags=_STR_TUPLE,
    metadata=_METADATA,
)


@given(
    agents=st.lists(_AGENT_STRATEGY, max_size=5, unique_by=lambda a: a.id),
    skills=st.lists(_SKILL_STRATEGY, max_size=5, unique_by=lambda s: s.id),
    rules=st.lists(_RULE_STRATEGY, max_size=5, unique_by=lambda r: r.id),
    packages=st.lists(_PACKAGE_STRATEGY, max_size=5, unique_by=lambda p: p.id),
)
@settings(max_examples=50)
def test_registry_to_dict_from_dict_idempotence(
    agents: list[AgentProfile],
    skills: list[SkillSpec],
    rules: list[RuleSpec],
    packages: list[PackageTarget],
) -> None:
    """Registry serialization and deserialization must be idempotent."""
    registry = RosterRegistry(agents=agents, skills=skills, rules=rules, packages=packages)
    serialized = registry.to_dict()
    rehydrated = RosterRegistry.from_dict(serialized)
    assert rehydrated.to_dict() == serialized
    assert rehydrated.list_agents() == registry.list_agents()
    assert rehydrated.list_skills() == registry.list_skills()
    assert rehydrated.list_rules() == registry.list_rules()
    assert rehydrated.list_packages() == registry.list_packages()


@st.composite
def _bernstein_tasks_strategy(draw: st.DrawFn) -> list[dict[str, Any]]:
    count = draw(st.integers(min_value=1, max_value=8))
    resources = ["res_a", "res_b", "res_c", "res_d", "res_e"]
    tasks: list[dict[str, Any]] = []
    for idx in range(count):
        tid = f"t_{idx}"
        reads = draw(st.lists(st.sampled_from(resources), max_size=3, unique=True))
        writes = draw(st.lists(st.sampled_from(resources), max_size=2, unique=True))
        possible_deps = [f"t_{j}" for j in range(idx)]
        deps = (
            draw(st.lists(st.sampled_from(possible_deps), max_size=2, unique=True))
            if possible_deps
            else []
        )
        tasks.append(
            {
                "id": tid,
                "task_id": tid,
                "reads": reads,
                "writes": writes,
                "depends_on": deps,
                "depth": 0,
            }
        )
    return tasks


@given(
    tasks=_bernstein_tasks_strategy(),
    max_parallel=st.integers(min_value=1, max_value=6),
)
@settings(max_examples=60)
def test_plan_waves_bernstein_invariant(
    tasks: list[dict[str, Any]],
    max_parallel: int,
) -> None:
    """No two tasks in the same scheduled wave may have W-W, W-R, or R-W overlap."""
    engine = TaxonomyEngine(RosterRegistry())
    nodes = engine.plan_waves(tasks, max_depth=3, max_parallel_per_wave=max_parallel)

    assert {n.id for n in nodes} == {t["id"] for t in tasks}

    by_wave: dict[int, list[tuple[set[str], set[str]]]] = defaultdict(list)
    for node in nodes:
        by_wave[node.wave_index].append((set(node.reads), set(node.writes)))

    for wave_nodes in by_wave.values():
        for i in range(len(wave_nodes)):
            r_i, w_i = wave_nodes[i]
            for j in range(i + 1, len(wave_nodes)):
                r_j, w_j = wave_nodes[j]
                assert not (w_i & w_j)
                assert not (w_i & r_j)
                assert not (r_i & w_j)


@given(
    agent_type=st.sampled_from(
        ["scout", "researcher", "explorer", "recon", "scout_researcher", "mapper"]
    ),
    requested_model=st.sampled_from(
        ["", "inherit", "opus", "sonnet", "deep_pro", "standard", "flash", "flash_lite", "FLASH"]
    ),
    file_count=st.integers(min_value=4, max_value=500),
    intent=st.sampled_from(["", "read-only", "reconnaissance", "survey", "implement"]),
)
@settings(max_examples=50)
def test_scout_downshift_guard_invariant(
    agent_type: str,
    requested_model: str,
    file_count: int,
    intent: str,
) -> None:
    """When file_count > 3 for scout tasks, effective model is never 'inherit' and is flash-tier."""
    verdict = ScoutDownshiftGuard.enforce_scout_model(
        agent_type=agent_type,
        requested_model=requested_model,
        file_count=file_count,
        intent=intent,
    )
    effective = str(verdict["effective_model"]).lower()
    assert effective != "inherit"
    assert effective in {"flash", "flash_lite", "flash-lite"}


@st.composite
def _rgba_pair_strategy(draw: st.DrawFn) -> tuple[bytes, bytes, int, int]:
    width = draw(st.integers(min_value=1, max_value=8))
    height = draw(st.integers(min_value=1, max_value=8))
    byte_len = width * height * 4
    buf_a = draw(st.binary(min_size=byte_len, max_size=byte_len))
    buf_b = draw(st.binary(min_size=byte_len, max_size=byte_len))
    return buf_a, buf_b, width, height


@given(pair=_rgba_pair_strategy())
@settings(max_examples=50)
def test_diff_rgba_buffers_symmetry_and_identity(
    pair: tuple[bytes, bytes, int, int],
) -> None:
    """diff_rgba_buffers must be symmetric and report 0.0 diff_ratio for identical buffers."""
    buf_a, buf_b, width, height = pair
    ab = diff_rgba_buffers(buf_a, buf_b, width, height)
    ba = diff_rgba_buffers(buf_b, buf_a, width, height)
    aa = diff_rgba_buffers(buf_a, buf_a, width, height)

    assert ab.diff_ratio == ba.diff_ratio
    assert aa.diff_ratio == 0.0
    assert aa.diff_pixels == 0
    assert aa.passed is True


class RosterRegistryStateMachine(RuleBasedStateMachine):
    """Stateful property test for RosterRegistry CRUD invariants."""

    agent_ids = Bundle("agent_ids")
    skill_ids = Bundle("skill_ids")

    def __init__(self) -> None:
        super().__init__()
        self.registry = RosterRegistry()
        self.expected_agents: dict[str, AgentProfile] = {}
        self.expected_skills: dict[str, SkillSpec] = {}

    @rule(target=agent_ids, agent=_AGENT_STRATEGY)
    def register_agent(self, agent: AgentProfile) -> str:
        if agent.id in self.expected_agents:
            with pytest.raises(ValueError):
                self.registry.register_agent(agent)
            return agent.id
        self.registry.register_agent(agent)
        self.expected_agents[agent.id] = agent
        return agent.id

    @precondition(lambda self: bool(self.expected_agents))
    @rule(agent_id=agent_ids, new_role=_IDENT)
    def update_agent(self, agent_id: str, new_role: str) -> None:
        if agent_id not in self.expected_agents:
            with pytest.raises(KeyError):
                self.registry.update_agent(agent_id, role=new_role)
            return
        updated = self.registry.update_agent(agent_id, role=new_role)
        assert updated.role == new_role
        self.expected_agents[agent_id] = updated

    @precondition(lambda self: bool(self.expected_agents))
    @rule(agent_id=agent_ids)
    def remove_agent(self, agent_id: str) -> None:
        if agent_id not in self.expected_agents:
            with pytest.raises(KeyError):
                self.registry.remove_agent(agent_id)
            return
        removed = self.registry.remove_agent(agent_id)
        expected = self.expected_agents.pop(agent_id)
        assert removed == expected

    @rule(target=skill_ids, skill=_SKILL_STRATEGY)
    def register_skill(self, skill: SkillSpec) -> str:
        if skill.id in self.expected_skills:
            with pytest.raises(ValueError):
                self.registry.register_skill(skill)
            return skill.id
        self.registry.register_skill(skill)
        self.expected_skills[skill.id] = skill
        return skill.id

    @precondition(lambda self: bool(self.expected_skills))
    @rule(skill_id=skill_ids, new_domain=_IDENT)
    def update_skill(self, skill_id: str, new_domain: str) -> None:
        if skill_id not in self.expected_skills:
            with pytest.raises(KeyError):
                self.registry.update_skill(skill_id, domain=new_domain)
            return
        updated = self.registry.update_skill(skill_id, domain=new_domain)
        assert updated.domain == new_domain
        self.expected_skills[skill_id] = updated

    @precondition(lambda self: bool(self.expected_skills))
    @rule(skill_id=skill_ids)
    def remove_skill(self, skill_id: str) -> None:
        if skill_id not in self.expected_skills:
            with pytest.raises(KeyError):
                self.registry.remove_skill(skill_id)
            return
        removed = self.registry.remove_skill(skill_id)
        expected = self.expected_skills.pop(skill_id)
        assert removed == expected

    @invariant()
    def check_registry_consistency(self) -> None:
        listed_agents = {a.id: a for a in self.registry.list_agents()}
        listed_skills = {s.id: s for s in self.registry.list_skills()}
        assert listed_agents == self.expected_agents
        assert listed_skills == self.expected_skills

        rehydrated = RosterRegistry.from_dict(self.registry.to_dict())
        assert rehydrated.to_dict() == self.registry.to_dict()


TestRosterRegistryStateMachine = RosterRegistryStateMachine.TestCase
