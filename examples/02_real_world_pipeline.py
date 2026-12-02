"""End-to-end multi-stage governance pipeline using guards, arbitration, visual diff, and exporters."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from roster_engine import (
    AgentProfile,
    ConductorBloatBreaker,
    DialecticalArbiter,
    Echelon,
    ModelTier,
    PipelineStage,
    PreStageReadinessGate,
    PriorityTier,
    ReadinessManifest,
    RiskDoor,
    ScoutDownshiftGuard,
    TaxonomyEngine,
    build_default_registry,
    compare_ppm_files,
    export_bundle,
    format_visual_receipt,
)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _write_solid_ppm(path: Path, width: int, height: int, rgb: tuple[int, int, int]) -> None:
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    pixels = bytes(rgb) * (width * height)
    path.write_bytes(header + pixels)


def main() -> None:
    """Execute a complete Stage 0..5 pipeline with readiness, guards, waves, arbitration, visual diff, and export."""
    with tempfile.TemporaryDirectory() as tmp_dir_str:
        work_dir = Path(tmp_dir_str)

        # Stage 0: Pre-stage readiness verification
        schema_file = work_dir / "roster_schema.json"
        schema_file.write_text('{"type": "object"}\n', encoding="utf-8")
        manifest = ReadinessManifest(
            binaries=(Path(sys.executable).name,),
            scripts=(str(Path(__file__).resolve()),),
            schemas=(str(schema_file),),
            urls=("https://example.com/status",),
        )
        readiness = PreStageReadinessGate.verify_manifest(manifest)
        print("Stage 0 readiness:", json.dumps(readiness, sort_keys=True))
        _require(bool(readiness["ready"]), "Expected Stage 0 readiness gate to pass")

        # Clone default registry with a custom specialist agent
        base_registry = build_default_registry()
        custom_agent = AgentProfile(
            id="scout-license-audit",
            name="License Compliance Scout",
            echelon=Echelon.SCOUT_RESEARCHER,
            role="Read-only SPDX and dependency license verifier",
            model_tier=ModelTier.FLASH,
            domains=("security_supply_chain",),
            stages=(PipelineStage.STAGE_0_PREP, PipelineStage.STAGE_1_RECON),
            risk_door=RiskDoor.READ_ONLY,
            priority=PriorityTier.P1_HIGH,
            tags=("license", "security", "recon"),
            tools=("read_file", "search"),
            max_parallel=4,
        )
        registry = base_registry.clone_with_overrides(agents=[custom_agent])

        # Stage 1: Scout downshift, fact-sheet budget, and conductor bloat breaker
        hook_decision = ScoutDownshiftGuard.evaluate_pretooluse_hook(
            {
                "tool_input": {
                    "TypeName": "researcher",
                    "Model": "deep_pro",
                    "Prompt": "Read-only reconnaissance of package manifests",
                    "file_count": 18,
                }
            }
        )
        print("PreToolUse hook verdict:", json.dumps(hook_decision, sort_keys=True))
        _require(
            hook_decision.get("overwrite", {}).get("Model") == "flash",
            "Expected scout task to be downshifted to flash",
        )

        fact_check = ScoutDownshiftGuard.validate_fact_sheet("Concise recon summary", max_chars=2000)
        _require(bool(fact_check["valid"]), "Expected compact fact sheet to pass")

        bloat_verdict = ConductorBloatBreaker.check_root_action(
            tool_name="read_file",
            direct_reads=6,
            is_root=True,
            max_reads=4,
        )
        print("Conductor bloat check:", json.dumps(bloat_verdict, sort_keys=True))
        _require(not bloat_verdict["allowed"], "Expected root conductor >4 direct reads to block")

        quota = ConductorBloatBreaker.parse_quota_snapshot(
            '{"provider": "anthropic", "model": "sonnet", "used": 840, "limit": 1000}'
        )
        print("Quota snapshot:", json.dumps(quota.to_dict(), sort_keys=True))
        _require(quota.recommend_downshift and quota.recommend_cross_pool, "Expected >=80% quota flags")

        # Stage 2/3: LOC-weighted package wave packing
        engine = TaxonomyEngine(registry)
        pkg_waves = engine.pack_package_waves(max_per_wave=4)
        print(
            "LOC-weighted package waves:",
            [[f"{pkg.id}({pkg.loc})" for pkg in wave] for wave in pkg_waves],
        )
        _require(len(pkg_waves) >= 1, "Expected at least one package wave")

        # Stage 4: Binary P6 PPM visual regression gate
        before_ppm = work_dir / "before.ppm"
        after_ppm = work_dir / "after.ppm"
        _write_solid_ppm(before_ppm, width=8, height=8, rgb=(24, 48, 96))
        _write_solid_ppm(after_ppm, width=8, height=8, rgb=(24, 48, 96))
        receipt = compare_ppm_files(before_ppm, after_ppm, threshold=0.01)
        print("Visual diff summary:", format_visual_receipt(receipt))
        _require(receipt.passed and receipt.diff_pixels == 0, "Expected identical PPM frames to pass")

        # Stage 5: Dialectical arbitration (TWO_WAY_DOOR vs ONE_WAY_DOOR)
        reversible = DialecticalArbiter.arbitrate(
            proposal="Refactor serializer helper",
            objections=["Add property-based test coverage"],
            door_type=RiskDoor.TWO_WAY_DOOR,
            round_num=1,
            max_rounds=2,
        )
        irreversible = DialecticalArbiter.arbitrate(
            proposal="Rotate production signing keys",
            objections=[],
            door_type=RiskDoor.ONE_WAY_DOOR,
        )
        print("Arbitration (TWO_WAY_DOOR):", reversible["status"])
        print("Arbitration (ONE_WAY_DOOR):", irreversible["status"])
        _require(reversible["status"] == "AUTO_RESOLVED", "Expected TWO_WAY_DOOR auto-resolution")
        _require(irreversible["status"] == "WAITING_HUMAN", "Expected ONE_WAY_DOOR human gate")

        # Export synchronized bundles for multiple agent host formats
        for host_format in ("antigravity", "claude_code", "codex", "cursor", "json_bundle"):
            out_dir = work_dir / "exports" / host_format
            bundle = export_bundle(registry, host_format, output_dir=out_dir)
            _require(len(bundle) >= 1, f"Expected exported files for {host_format}")
            print(f"Exported {host_format}: {len(bundle)} file(s)")


if __name__ == "__main__":
    main()
