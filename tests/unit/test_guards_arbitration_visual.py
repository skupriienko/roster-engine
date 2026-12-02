from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from roster_engine.arbitration import DialecticalArbiter
from roster_engine.exporters import SUPPORTED_HOST_FORMATS, _validate_rel_path, export_bundle
from roster_engine.guards import (
    ConductorBloatBreaker,
    PreStageReadinessGate,
    ScoutDownshiftGuard,
)
from roster_engine.models import ReadinessManifest, RiskDoor, VisualDiffReceipt
from roster_engine.presets import build_default_registry
from roster_engine.rust_core.fallback import diff_rgba_py
from roster_engine.visual_diff import (
    compare_ppm_files,
    diff_rgba_buffers,
    format_visual_receipt,
)


def _write_ppm(path: Path, width: int, height: int, rgb_pixels: bytes, comment: str | None = None) -> None:
    header = f"P6\n# {comment}\n{width} {height}\n255\n" if comment else f"P6\n{width} {height}\n255\n"
    path.write_bytes(header.encode("ascii") + rgb_pixels)


def test_scout_downshift_guard_and_hooks() -> None:
    scout_deep = ScoutDownshiftGuard.enforce_scout_model(
        agent_type="scout_researcher",
        requested_model="deep_pro",
        file_count=12,
    )
    assert scout_deep["allowed"] is True
    assert scout_deep["downshifted"] is True
    assert scout_deep["effective_model"] == "flash"
    assert "file_count=12" in scout_deep["reason"]

    scout_flash = ScoutDownshiftGuard.enforce_scout_model(
        agent_type="explorer",
        requested_model="flash_lite",
    )
    assert scout_flash["downshifted"] is False
    assert scout_flash["effective_model"] == "flash_lite"

    recon_intent = ScoutDownshiftGuard.enforce_scout_model(
        agent_type="custom_worker",
        requested_model="standard",
        intent="Perform read-only reconnaissance of modules",
    )
    assert recon_intent["downshifted"] is True
    assert recon_intent["effective_model"] == "flash"

    builder = ScoutDownshiftGuard.enforce_scout_model(
        agent_type="senior_builder",
        requested_model="deep_pro",
        intent="Implement feature X",
    )
    assert builder["downshifted"] is False
    assert builder["effective_model"] == "deep_pro"

    ok_sheet = ScoutDownshiftGuard.validate_fact_sheet("Short summary", max_chars=2000)
    assert ok_sheet["valid"] is True
    assert ok_sheet["truncated_text"] == "Short summary"

    long_sheet = ScoutDownshiftGuard.validate_fact_sheet("x" * 2500, max_chars=2000)
    assert long_sheet["valid"] is False
    assert long_sheet["char_count"] == 2500
    assert len(long_sheet["truncated_text"]) == 2000

    with pytest.raises(ValueError, match="non-negative"):
        ScoutDownshiftGuard.validate_fact_sheet("abc", max_chars=-1)

    hook_downshift = ScoutDownshiftGuard.evaluate_pretooluse_hook(
        {
            "tool_input": {
                "TypeName": "research",
                "Model": "pro",
                "Prompt": "Survey codebase",
            }
        }
    )
    assert hook_downshift == {"decision": "allow", "overwrite": {"Model": "flash"}}

    hook_pass = ScoutDownshiftGuard.evaluate_pretooluse_hook(
        {"agent_type": "senior_builder", "model": "pro", "intent": "Edit module"}
    )
    assert hook_pass == {"decision": "allow"}


def test_conductor_bloat_breaker_and_quota_parsing() -> None:
    allowed = ConductorBloatBreaker.check_root_action("read_file", direct_reads=4, is_root=True, max_reads=4)
    assert allowed["allowed"] is True
    assert allowed["action"] == "allow"

    blocked = ConductorBloatBreaker.check_root_action("read_file", direct_reads=5, is_root=True, max_reads=4)
    assert blocked["allowed"] is False
    assert blocked["action"] == "block"

    subagent_ok = ConductorBloatBreaker.check_root_action("read_file", direct_reads=20, is_root=False, max_reads=4)
    assert subagent_ok["allowed"] is True

    with pytest.raises(ValueError, match="non-negative"):
        ConductorBloatBreaker.check_root_action("read_file", direct_reads=0, max_reads=-1)

    # agy usage --json style payload with quotas list
    agy_payload = json.dumps(
        {
            "quotas": [
                {
                    "provider": "google",
                    "model": "gemini-pro",
                    "used": 85,
                    "limit": 100,
                    "reset_at": "2026-12-03T00:00:00Z",
                }
            ]
        }
    )
    snap_agy = ConductorBloatBreaker.parse_quota_snapshot(agy_payload)
    assert snap_agy.provider == "google"
    assert snap_agy.model == "gemini-pro"
    assert snap_agy.used_pct == 85.0
    assert snap_agy.remaining_pct == 15.0
    assert snap_agy.recommend_downshift is True
    assert snap_agy.recommend_cross_pool is True

    # Generic JSON list with nested usage block
    generic_payload = json.dumps(
        [
            {
                "provider": "anthropic",
                "model": "claude-sonnet",
                "usage": {"remaining_pct": 60.0},
            }
        ]
    )
    snap_gen = ConductorBloatBreaker.parse_quota_snapshot(generic_payload)
    assert snap_gen.used_pct == 40.0
    assert snap_gen.remaining_pct == 60.0
    assert snap_gen.recommend_downshift is False

    for bad in ("{bad json", "[]", '"string"'):
        with pytest.raises(ValueError):
            ConductorBloatBreaker.parse_quota_snapshot(bad)


def test_pre_stage_readiness_gate(tmp_path: Path) -> None:
    script_file = tmp_path / "run.py"
    schema_file = tmp_path / "schema.json"
    script_file.write_text("print('ok')\n", encoding="utf-8")
    schema_file.write_text("{}\n", encoding="utf-8")

    py_bin = Path(sys.executable).name
    ok_manifest = ReadinessManifest(
        binaries=(py_bin,),
        scripts=(str(script_file),),
        schemas=(str(schema_file),),
        urls=("https://example.org/api",),
    )
    ok_res = PreStageReadinessGate.verify_manifest(ok_manifest)
    assert ok_res["ready"] is True
    assert ok_res["missing_binaries"] == []

    bad_manifest = ReadinessManifest(
        binaries=("definitely_nonexistent_binary_xyz_123",),
        scripts=(str(tmp_path / "missing.py"),),
        schemas=(str(tmp_path / "missing.json"),),
        urls=("not-a-valid-url",),
    )
    bad_res = PreStageReadinessGate.verify_manifest(bad_manifest)
    assert bad_res["ready"] is False
    assert bad_res["missing_binaries"] == ["definitely_nonexistent_binary_xyz_123"]
    assert len(bad_res["missing_scripts"]) == 1
    assert len(bad_res["missing_schemas"]) == 1
    assert bad_res["invalid_urls"] == ["not-a-valid-url"]


def test_dialectical_arbiter_doors_and_rounds() -> None:
    clean_two_way = DialecticalArbiter.arbitrate(
        proposal="Refactor module A",
        objections=[],
        door_type=RiskDoor.TWO_WAY_DOOR,
        round_num=1,
        max_rounds=1,
    )
    assert clean_two_way["status"] == "AUTO_RESOLVED"

    resolved_with_obj = DialecticalArbiter.arbitrate(
        proposal="Refactor module A",
        objections=["Minor naming concern"],
        door_type=RiskDoor.TWO_WAY_DOOR,
        round_num=1,
        max_rounds=2,
    )
    assert resolved_with_obj["status"] == "AUTO_RESOLVED"
    assert resolved_with_obj["objections"] == ["Minor naming concern"]

    escalated_rounds = DialecticalArbiter.arbitrate(
        proposal="Refactor module A",
        objections=["Unresolved race condition"],
        door_type=RiskDoor.TWO_WAY_DOOR,
        round_num=2,
        max_rounds=1,
    )
    assert escalated_rounds["status"] == "WAITING_HUMAN"

    one_way = DialecticalArbiter.arbitrate(
        proposal="Drop production table",
        objections=[],
        door_type=RiskDoor.ONE_WAY_DOOR,
        round_num=1,
        max_rounds=3,
    )
    assert one_way["status"] == "WAITING_HUMAN"


def test_visual_diff_rust_python_parity_and_ppm(tmp_path: Path) -> None:
    width, height = 4, 4
    pixel_a = bytes([10, 20, 30, 255]) * (width * height)
    pixel_b = bytearray(pixel_a)
    # Change 2 pixels
    pixel_b[0:4] = bytes([200, 20, 30, 255])
    pixel_b[4:8] = bytes([10, 200, 30, 255])

    receipt = diff_rgba_buffers(pixel_a, bytes(pixel_b), width, height, threshold=0.2)
    py_parity = diff_rgba_py(width, height, pixel_a.hex(), bytes(pixel_b).hex())

    assert receipt.width == width
    assert receipt.height == height
    assert receipt.total_pixels == 16
    assert receipt.diff_pixels == 2
    assert receipt.diff_ratio == pytest.approx(py_parity["mismatch_ratio"], abs=1e-6)
    assert receipt.passed is True

    fail_receipt = diff_rgba_buffers(pixel_a, bytes(pixel_b), width, height, threshold=0.05)
    assert fail_receipt.passed is False

    summary = format_visual_receipt(fail_receipt)
    assert summary.startswith("[VisualDiff:FAIL]")
    assert len(summary) <= 1500

    oversized = VisualDiffReceipt(
        width=100,
        height=100,
        total_pixels=10000,
        diff_pixels=0,
        diff_ratio=0.0,
        threshold=0.01,
        passed=True,
        backend="x" * 2000,
    )
    assert len(format_visual_receipt(oversized)) <= 1500

    with pytest.raises(ValueError, match="positive"):
        diff_rgba_buffers(pixel_a, pixel_a, 0, 4)
    with pytest.raises(ValueError, match="non-negative"):
        diff_rgba_buffers(pixel_a, pixel_a, 4, 4, threshold=-0.1)
    with pytest.raises(ValueError, match="does not match"):
        diff_rgba_buffers(b"\x00\x01", pixel_a, 4, 4)

    ppm1 = tmp_path / "before.ppm"
    ppm2 = tmp_path / "after.ppm"
    ppm3 = tmp_path / "wrong_dim.ppm"
    _write_ppm(ppm1, 2, 2, bytes([1, 2, 3] * 4), comment="generated")
    _write_ppm(ppm2, 2, 2, bytes([1, 2, 3, 250, 2, 3, 1, 2, 3, 1, 2, 3]))
    _write_ppm(ppm3, 1, 4, bytes([1, 2, 3] * 4))

    ppm_receipt = compare_ppm_files(ppm1, ppm2, threshold=0.3)
    assert ppm_receipt.diff_pixels == 1
    assert ppm_receipt.passed is True
    assert ppm_receipt.metadata["before_path"] == str(ppm1)

    with pytest.raises(ValueError, match="dimensions do not match"):
        compare_ppm_files(ppm1, ppm3)


def test_export_bundle_all_formats_and_path_traversal(tmp_path: Path) -> None:
    reg = build_default_registry()

    expected_markers = {
        "antigravity": ".agent/roster.json",
        "claude_code": "CLAUDE.md",
        "codex": "AGENTS.md",
        "cursor": ".cursorrules",
        "json_bundle": "roster.json",
    }

    for fmt in SUPPORTED_HOST_FORMATS:
        out_dir = tmp_path / fmt
        files = export_bundle(reg, fmt, output_dir=out_dir)
        marker = expected_markers[fmt]
        assert marker in files
        assert (out_dir / marker).exists()

    with pytest.raises(ValueError, match="Unsupported host_format"):
        export_bundle(reg, "unknown_host")

    for bad_path in ("../escape.txt", "/etc/passwd", "sub\\win.txt", ""):
        with pytest.raises(ValueError, match="Unsafe relative export path"):
            _validate_rel_path(bad_path)
