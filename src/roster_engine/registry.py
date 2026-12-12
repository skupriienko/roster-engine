from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, TypeVar

from roster_engine.models import AgentProfile, PackageTarget, RuleSpec, SkillSpec

T = TypeVar("T", AgentProfile, SkillSpec, RuleSpec, PackageTarget)

MAX_SESSIONS: int = 256


class RosterRegistry:
    """In-memory CRUD registry for agents, skills, rules, and package targets."""

    def __init__(
        self,
        agents: list[AgentProfile] | None = None,
        skills: list[SkillSpec] | None = None,
        rules: list[RuleSpec] | None = None,
        packages: list[PackageTarget] | None = None,
    ) -> None:
        self._agents: dict[str, AgentProfile] = {a.id: a for a in (agents or [])}
        self._skills: dict[str, SkillSpec] = {s.id: s for s in (skills or [])}
        self._rules: dict[str, RuleSpec] = {r.id: r for r in (rules or [])}
        self._packages: dict[str, PackageTarget] = {p.id: p for p in (packages or [])}

    @staticmethod
    def _register(store: dict[str, T], item: T, kind: str) -> None:
        if item.id in store:
            raise ValueError(f"{kind} '{item.id}' is already registered")
        store[item.id] = item

    @staticmethod
    def _update(store: dict[str, T], item_id: str, kind: str, **changes: Any) -> T:
        if item_id not in store:
            raise KeyError(f"{kind} '{item_id}' not found")
        updated = replace(store[item_id], **changes)
        store[item_id] = updated
        return updated

    @staticmethod
    def _remove(store: dict[str, T], item_id: str, kind: str) -> T:
        if item_id not in store:
            raise KeyError(f"{kind} '{item_id}' not found")
        return store.pop(item_id)

    @staticmethod
    def _get(store: dict[str, T], item_id: str, kind: str) -> T:
        if item_id not in store:
            raise KeyError(f"{kind} '{item_id}' not found")
        return store[item_id]

    # --- Agents ---
    def register_agent(self, agent: AgentProfile) -> None:
        """Register a new agent profile."""
        self._register(self._agents, agent, "Agent")

    def update_agent(self, agent_id: str, **changes: Any) -> AgentProfile:
        """Update an existing agent profile by ID."""
        return self._update(self._agents, agent_id, "Agent", **changes)

    def remove_agent(self, agent_id: str) -> AgentProfile:
        """Remove an agent profile by ID."""
        return self._remove(self._agents, agent_id, "Agent")

    def get_agent(self, agent_id: str) -> AgentProfile:
        """Retrieve an agent profile by ID."""
        return self._get(self._agents, agent_id, "Agent")

    def list_agents(self) -> list[AgentProfile]:
        """List all registered agent profiles."""
        return list(self._agents.values())

    # --- Skills ---
    def register_skill(self, skill: SkillSpec) -> None:
        """Register a new skill specification."""
        self._register(self._skills, skill, "Skill")

    def update_skill(self, skill_id: str, **changes: Any) -> SkillSpec:
        """Update an existing skill specification by ID."""
        return self._update(self._skills, skill_id, "Skill", **changes)

    def remove_skill(self, skill_id: str) -> SkillSpec:
        """Remove a skill specification by ID."""
        return self._remove(self._skills, skill_id, "Skill")

    def get_skill(self, skill_id: str) -> SkillSpec:
        """Retrieve a skill specification by ID."""
        return self._get(self._skills, skill_id, "Skill")

    def list_skills(self) -> list[SkillSpec]:
        """List all registered skill specifications."""
        return list(self._skills.values())

    # --- Rules ---
    def register_rule(self, rule: RuleSpec) -> None:
        """Register a new governance rule."""
        self._register(self._rules, rule, "Rule")

    def update_rule(self, rule_id: str, **changes: Any) -> RuleSpec:
        """Update an existing governance rule by ID."""
        return self._update(self._rules, rule_id, "Rule", **changes)

    def remove_rule(self, rule_id: str) -> RuleSpec:
        """Remove a governance rule by ID."""
        return self._remove(self._rules, rule_id, "Rule")

    def get_rule(self, rule_id: str) -> RuleSpec:
        """Retrieve a governance rule by ID."""
        return self._get(self._rules, rule_id, "Rule")

    def list_rules(self) -> list[RuleSpec]:
        """List all registered governance rules."""
        return list(self._rules.values())

    # --- Packages ---
    def register_package(self, package: PackageTarget) -> None:
        """Register a new package target."""
        self._register(self._packages, package, "Package")

    def update_package(self, package_id: str, **changes: Any) -> PackageTarget:
        """Update an existing package target by ID."""
        return self._update(self._packages, package_id, "Package", **changes)

    def remove_package(self, package_id: str) -> PackageTarget:
        """Remove a package target by ID."""
        return self._remove(self._packages, package_id, "Package")

    def get_package(self, package_id: str) -> PackageTarget:
        """Retrieve a package target by ID."""
        return self._get(self._packages, package_id, "Package")

    def list_packages(self) -> list[PackageTarget]:
        """List all registered package targets."""
        return list(self._packages.values())

    def clone_with_overrides(
        self,
        *,
        agents: list[AgentProfile] | None = None,
        skills: list[SkillSpec] | None = None,
        rules: list[RuleSpec] | None = None,
        packages: list[PackageTarget] | None = None,
        remove_ids: dict[str, list[str]] | None = None,
    ) -> RosterRegistry:
        """Create a cloned registry with added/overridden items and optional removals."""
        cloned = RosterRegistry(
            agents=self.list_agents(),
            skills=self.list_skills(),
            rules=self.list_rules(),
            packages=self.list_packages(),
        )
        removals = remove_ids or {}
        for aid in removals.get("agents", []):
            cloned._agents.pop(aid, None)
        for sid in removals.get("skills", []):
            cloned._skills.pop(sid, None)
        for rid in removals.get("rules", []):
            cloned._rules.pop(rid, None)
        for pid in removals.get("packages", []):
            cloned._packages.pop(pid, None)

        for a in agents or []:
            cloned._agents[a.id] = a
        for s in skills or []:
            cloned._skills[s.id] = s
        for r in rules or []:
            cloned._rules[r.id] = r
        for p in packages or []:
            cloned._packages[p.id] = p
        return cloned

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full registry to a JSON-compatible dictionary."""
        return {
            "agents": [a.to_dict() for a in self._agents.values()],
            "skills": [s.to_dict() for s in self._skills.values()],
            "rules": [r.to_dict() for r in self._rules.values()],
            "packages": [p.to_dict() for p in self._packages.values()],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RosterRegistry:
        """Deserialize a registry from a dictionary."""
        return cls(
            agents=[AgentProfile.from_dict(a) for a in data.get("agents", [])],
            skills=[SkillSpec.from_dict(s) for s in data.get("skills", [])],
            rules=[RuleSpec.from_dict(r) for r in data.get("rules", [])],
            packages=[PackageTarget.from_dict(p) for p in data.get("packages", [])],
        )

    def save(self, path: str | Path) -> None:
        """Persist the registry as formatted JSON."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> RosterRegistry:
        """Load a registry from a JSON file."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Registry JSON root must be an object")
        return cls.from_dict(raw)


class SessionRegistry(OrderedDict[str, RosterRegistry]):
    """Bounded OrderedDict LRU cache for session-scoped RosterRegistry instances."""

    def __init__(self, max_sessions: int = MAX_SESSIONS) -> None:
        if max_sessions < 1:
            raise ValueError("max_sessions must be >= 1")
        super().__init__()
        self.max_sessions = max_sessions

    def __getitem__(self, key: str) -> RosterRegistry:
        value = super().__getitem__(key)
        if key in self:
            self.move_to_end(key)
        return value

    def get(self, key: str, default: Any = None) -> Any:
        """Retrieve a session registry and refresh its LRU recency when present."""
        if key in self:
            self.move_to_end(key)
            return super().__getitem__(key)
        return default

    def __setitem__(self, key: str, value: RosterRegistry) -> None:
        if key in self:
            self.move_to_end(key)
        super().__setitem__(key, value)
        while len(self) > self.max_sessions:
            oldest_key = next(iter(self))
            del self[oldest_key]

    def setdefault(
        self,
        key: str,
        default: RosterRegistry | None = None,
    ) -> RosterRegistry:
        """Return existing session registry (refreshing LRU) or insert default."""
        if key in self:
            self.move_to_end(key)
            return super().__getitem__(key)
        val = default if default is not None else RosterRegistry()
        self[key] = val
        return val

    def get_or_create(
        self,
        session_id: str,
        factory: Callable[[], RosterRegistry] | None = None,
    ) -> RosterRegistry:
        """Fetch an existing session registry or initialize one via factory."""
        if session_id in self:
            self.move_to_end(session_id)
            return super().__getitem__(session_id)
        reg = factory() if factory is not None else RosterRegistry()
        self[session_id] = reg
        return reg


session_registry: SessionRegistry = SessionRegistry(max_sessions=MAX_SESSIONS)
