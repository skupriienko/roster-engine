from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Echelon(str, Enum):
    """Organizational echelon of an agent in the roster."""

    CONDUCTOR = "conductor"
    ARCHITECT = "architect"
    SENIOR_BUILDER = "senior_builder"
    JUNIOR_PATCHER = "junior_patcher"
    SCOUT_RESEARCHER = "scout_researcher"
    TDD_TESTER = "tdd_tester"
    SKEPTIC_REVIEWER = "skeptic_reviewer"
    DIALECTICAL_ARBITER = "dialectical_arbiter"
    VISUAL_UI_REVIEWER = "visual_ui_reviewer"
    QUARTERMASTER = "quartermaster"


class PipelineStage(str, Enum):
    """Execution pipeline stage."""

    STAGE_0_PREP = "stage_0_prep"
    STAGE_1_RECON = "stage_1_recon"
    STAGE_2_SPEC_PLAN = "stage_2_spec_plan"
    STAGE_3_EXECUTE = "stage_3_execute"
    STAGE_4_VERIFY_UI = "stage_4_verify_ui"
    STAGE_5_ARBITRATE_ATTEST = "stage_5_arbitrate_attest"


class RiskDoor(str, Enum):
    """Reversibility and risk classification for actions and rules."""

    READ_ONLY = "READ_ONLY"
    TWO_WAY_DOOR = "TWO_WAY_DOOR"
    ONE_WAY_DOOR = "ONE_WAY_DOOR"


class PriorityTier(str, Enum):
    """Priority tier for routing, scheduling, and rules."""

    P0_CRITICAL = "P0_CRITICAL"
    P1_HIGH = "P1_HIGH"
    P2_MEDIUM = "P2_MEDIUM"
    P3_BACKGROUND = "P3_BACKGROUND"


class ModelTier(str, Enum):
    """Compute/reasoning tier for model allocation."""

    FLASH_LITE = "FLASH_LITE"
    FLASH = "FLASH"
    STANDARD = "STANDARD"
    DEEP_PRO = "DEEP_PRO"
    CROSS_POOL_VERIFIER = "CROSS_POOL_VERIFIER"


def _to_str_tuple(val: Any) -> tuple[str, ...]:
    if val is None:
        return ()
    return tuple(str(x) for x in val)


def _to_stage_tuple(val: Any) -> tuple[PipelineStage, ...]:
    if val is None:
        return ()
    return tuple(x if isinstance(x, PipelineStage) else PipelineStage(str(x)) for x in val)


@dataclass(frozen=True, slots=True)
class AgentProfile:
    """Definition of an autonomous agent role in the roster."""

    id: str
    name: str
    echelon: Echelon
    role: str
    model_tier: ModelTier = ModelTier.STANDARD
    domains: tuple[str, ...] = ()
    stages: tuple[PipelineStage, ...] = ()
    risk_door: RiskDoor = RiskDoor.TWO_WAY_DOOR
    priority: PriorityTier = PriorityTier.P2_MEDIUM
    tags: tuple[str, ...] = ()
    description: str = ""
    tools: tuple[str, ...] = ()
    max_parallel: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    cognitive_phase: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "echelon": self.echelon.value,
            "role": self.role,
            "model_tier": self.model_tier.value,
            "domains": list(self.domains),
            "stages": [s.value for s in self.stages],
            "risk_door": self.risk_door.value,
            "priority": self.priority.value,
            "tags": list(self.tags),
            "description": self.description,
            "tools": list(self.tools),
            "max_parallel": self.max_parallel,
            "metadata": dict(self.metadata),
            "cognitive_phase": self.cognitive_phase,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AgentProfile:
        """Deserialize from a dictionary."""
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            echelon=Echelon(str(data["echelon"])),
            role=str(data["role"]),
            model_tier=ModelTier(str(data.get("model_tier", ModelTier.STANDARD.value))),
            domains=_to_str_tuple(data.get("domains")),
            stages=_to_stage_tuple(data.get("stages")),
            risk_door=RiskDoor(str(data.get("risk_door", RiskDoor.TWO_WAY_DOOR.value))),
            priority=PriorityTier(str(data.get("priority", PriorityTier.P2_MEDIUM.value))),
            tags=_to_str_tuple(data.get("tags")),
            description=str(data.get("description", "")),
            tools=_to_str_tuple(data.get("tools")),
            max_parallel=int(data.get("max_parallel", 1)),
            metadata=dict(data.get("metadata", {})),
            cognitive_phase=str(data.get("cognitive_phase", "")),
        )


@dataclass(frozen=True, slots=True)
class SkillSpec:
    """Definition of a reusable capability or skill."""

    id: str
    name: str
    domain: str
    description: str = ""
    stages: tuple[PipelineStage, ...] = ()
    tags: tuple[str, ...] = ()
    triggers: tuple[str, ...] = ()
    required_tools: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "domain": self.domain,
            "description": self.description,
            "stages": [s.value for s in self.stages],
            "tags": list(self.tags),
            "triggers": list(self.triggers),
            "required_tools": list(self.required_tools),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SkillSpec:
        """Deserialize from a dictionary."""
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            domain=str(data["domain"]),
            description=str(data.get("description", "")),
            stages=_to_stage_tuple(data.get("stages")),
            tags=_to_str_tuple(data.get("tags")),
            triggers=_to_str_tuple(data.get("triggers")),
            required_tools=_to_str_tuple(data.get("required_tools")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class RuleSpec:
    """Governance rule or invariant enforced across stages."""

    id: str
    title: str
    domain: str
    risk_door: RiskDoor = RiskDoor.TWO_WAY_DOOR
    priority: PriorityTier = PriorityTier.P1_HIGH
    description: str = ""
    stages: tuple[PipelineStage, ...] = ()
    tags: tuple[str, ...] = ()
    enforced: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "domain": self.domain,
            "risk_door": self.risk_door.value,
            "priority": self.priority.value,
            "description": self.description,
            "stages": [s.value for s in self.stages],
            "tags": list(self.tags),
            "enforced": self.enforced,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RuleSpec:
        """Deserialize from a dictionary."""
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            domain=str(data["domain"]),
            risk_door=RiskDoor(str(data.get("risk_door", RiskDoor.TWO_WAY_DOOR.value))),
            priority=PriorityTier(str(data.get("priority", PriorityTier.P1_HIGH.value))),
            description=str(data.get("description", "")),
            stages=_to_stage_tuple(data.get("stages")),
            tags=_to_str_tuple(data.get("tags")),
            enforced=bool(data.get("enforced", True)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class PackageTarget:
    """Repository or package target for LOC-weighted wave packing."""

    id: str
    name: str
    path: str
    loc: int = 0
    domain: str = "software_engineering"
    priority: PriorityTier = PriorityTier.P2_MEDIUM
    risk_door: RiskDoor = RiskDoor.TWO_WAY_DOOR
    dependencies: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "loc": self.loc,
            "domain": self.domain,
            "priority": self.priority.value,
            "risk_door": self.risk_door.value,
            "dependencies": list(self.dependencies),
            "tags": list(self.tags),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PackageTarget:
        """Deserialize from a dictionary."""
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            path=str(data["path"]),
            loc=int(data.get("loc", 0)),
            domain=str(data.get("domain", "software_engineering")),
            priority=PriorityTier(str(data.get("priority", PriorityTier.P2_MEDIUM.value))),
            risk_door=RiskDoor(str(data.get("risk_door", RiskDoor.TWO_WAY_DOOR.value))),
            dependencies=_to_str_tuple(data.get("dependencies")),
            tags=_to_str_tuple(data.get("tags")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class ReadinessManifest:
    """Pre-stage readiness checklist for required runtime dependencies."""

    binaries: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()
    schemas: tuple[str, ...] = ()
    urls: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "binaries": list(self.binaries),
            "scripts": list(self.scripts),
            "schemas": list(self.schemas),
            "urls": list(self.urls),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReadinessManifest:
        """Deserialize from a dictionary."""
        return cls(
            binaries=_to_str_tuple(data.get("binaries")),
            scripts=_to_str_tuple(data.get("scripts")),
            schemas=_to_str_tuple(data.get("schemas")),
            urls=_to_str_tuple(data.get("urls")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class QuotaSnapshot:
    """Parsed model quota utilization snapshot."""

    provider: str
    model: str
    used_pct: float
    remaining_pct: float
    reset_at: str = ""
    recommend_downshift: bool = False
    recommend_cross_pool: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "provider": self.provider,
            "model": self.model,
            "used_pct": self.used_pct,
            "remaining_pct": self.remaining_pct,
            "reset_at": self.reset_at,
            "recommend_downshift": self.recommend_downshift,
            "recommend_cross_pool": self.recommend_cross_pool,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> QuotaSnapshot:
        """Deserialize from a dictionary."""
        return cls(
            provider=str(data.get("provider", "unknown")),
            model=str(data.get("model", "unknown")),
            used_pct=float(data.get("used_pct", 0.0)),
            remaining_pct=float(data.get("remaining_pct", 100.0)),
            reset_at=str(data.get("reset_at", "")),
            recommend_downshift=bool(data.get("recommend_downshift", False)),
            recommend_cross_pool=bool(data.get("recommend_cross_pool", False)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class ScoutFactSheet:
    """Compact bounded fact sheet emitted by scout researchers."""

    topic: str
    summary: str
    file_paths: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    char_count: int = 0
    truncated: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "topic": self.topic,
            "summary": self.summary,
            "file_paths": list(self.file_paths),
            "symbols": list(self.symbols),
            "char_count": self.char_count,
            "truncated": self.truncated,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScoutFactSheet:
        """Deserialize from a dictionary."""
        summary = str(data.get("summary", ""))
        return cls(
            topic=str(data.get("topic", "")),
            summary=summary,
            file_paths=_to_str_tuple(data.get("file_paths")),
            symbols=_to_str_tuple(data.get("symbols")),
            char_count=int(data.get("char_count", len(summary))),
            truncated=bool(data.get("truncated", False)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class WaveNode:
    """Scheduled task node within a Bernstein-disjoint execution wave."""

    id: str
    wave_index: int
    reads: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "wave_index": self.wave_index,
            "reads": list(self.reads),
            "writes": list(self.writes),
            "depends_on": list(self.depends_on),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WaveNode:
        """Deserialize from a dictionary."""
        return cls(
            id=str(data["id"]),
            wave_index=int(data.get("wave_index", 0)),
            reads=_to_str_tuple(data.get("reads")),
            writes=_to_str_tuple(data.get("writes")),
            depends_on=_to_str_tuple(data.get("depends_on")),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class VisualDiffReceipt:
    """Result of comparing two RGBA or PPM visual frames."""

    width: int
    height: int
    total_pixels: int
    diff_pixels: int
    diff_ratio: float
    threshold: float
    passed: bool
    backend: str = "python"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dictionary."""
        return {
            "width": self.width,
            "height": self.height,
            "total_pixels": self.total_pixels,
            "diff_pixels": self.diff_pixels,
            "diff_ratio": self.diff_ratio,
            "threshold": self.threshold,
            "passed": self.passed,
            "backend": self.backend,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VisualDiffReceipt:
        """Deserialize from a dictionary."""
        return cls(
            width=int(data["width"]),
            height=int(data["height"]),
            total_pixels=int(data["total_pixels"]),
            diff_pixels=int(data["diff_pixels"]),
            diff_ratio=float(data["diff_ratio"]),
            threshold=float(data["threshold"]),
            passed=bool(data["passed"]),
            backend=str(data.get("backend", "python")),
            metadata=dict(data.get("metadata", {})),
        )
