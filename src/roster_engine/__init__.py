from __future__ import annotations

from roster_engine.arbitration import DialecticalArbiter
from roster_engine.exporters import export_bundle
from roster_engine.guards import (
    ConductorBloatBreaker,
    PreStageReadinessGate,
    ScoutDownshiftGuard,
)
from roster_engine.models import (
    AgentProfile,
    Echelon,
    ModelTier,
    PackageTarget,
    PipelineStage,
    PriorityTier,
    QuotaSnapshot,
    ReadinessManifest,
    RiskDoor,
    RuleSpec,
    ScoutFactSheet,
    SkillSpec,
    VisualDiffReceipt,
    WaveNode,
)
from roster_engine.presets import (
    SQUAD_PRESETS,
    UNIVERSAL_DOMAINS,
    build_default_registry,
)
from roster_engine.registry import (
    MAX_SESSIONS,
    RosterRegistry,
    SessionRegistry,
    session_registry,
)
from roster_engine.taxonomy import TaxonomyEngine, plan_commutative_map_reduce
from roster_engine.visual_diff import (
    compare_ppm_files,
    diff_rgba_buffers,
    format_visual_receipt,
    run_playwright_pair,
)

__version__ = "1.1.1"

__all__ = [
    "__version__",
    "AgentProfile",
    "ConductorBloatBreaker",
    "DialecticalArbiter",
    "Echelon",
    "MAX_SESSIONS",
    "ModelTier",
    "PackageTarget",
    "PipelineStage",
    "PreStageReadinessGate",
    "PriorityTier",
    "QuotaSnapshot",
    "ReadinessManifest",
    "RiskDoor",
    "RosterRegistry",
    "RuleSpec",
    "SQUAD_PRESETS",
    "ScoutDownshiftGuard",
    "ScoutFactSheet",
    "SessionRegistry",
    "SkillSpec",
    "TaxonomyEngine",
    "UNIVERSAL_DOMAINS",
    "VisualDiffReceipt",
    "WaveNode",
    "build_default_registry",
    "compare_ppm_files",
    "diff_rgba_buffers",
    "export_bundle",
    "format_visual_receipt",
    "plan_commutative_map_reduce",
    "run_playwright_pair",
    "session_registry",
]
