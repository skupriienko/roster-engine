from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from roster_engine.arbitration import DialecticalArbiter
from roster_engine.guards import (
    ConductorBloatBreaker,
    PreStageReadinessGate,
    ScoutDownshiftGuard,
)
from roster_engine.models import ReadinessManifest, RiskDoor


class TestScoutDownshiftGuardMutations:
    """Boundary and branch assertions targeting ScoutDownshiftGuard."""

    @pytest.mark.parametrize(
        "agent_type",
        [
            "scout",
            "research",
            "researcher",
            "explorer",
            "recon",
            "scout-researcher",
            "  MAPPER  ",
            "custom_scout_agent",
        ],
    )
    def test_scout_role_tokens_downshift_to_flash(self, agent_type: str) -> None:
        result = ScoutDownshiftGuard.enforce_scout_model(
            agent_type=agent_type,
            requested_model="pro",
            file_count=3,
        )
        assert result == {
            "allowed": True,
            "downshifted": True,
            "effective_model": "flash",
            "reason": "Downshifted 'pro' to 'flash' for scout/recon task (file_count=3).",
        }

    @pytest.mark.parametrize(
        "intent",
        [
            "read-only",
            "read only",
            "readonly",
            "recon",
            "reconnaissance",
            "explore",
            "exploration",
            "survey",
            "search",
            "inspect",
            "  INVENTORY files ",
        ],
    )
    def test_recon_intent_tokens_downshift_to_flash(self, intent: str) -> None:
        result = ScoutDownshiftGuard.enforce_scout_model(
            agent_type="senior_builder",
            requested_model="deep_pro",
            file_count=4,
            intent=intent,
        )
        assert result == {
            "allowed": True,
            "downshifted": True,
            "effective_model": "flash",
            "reason": "Downshifted 'deep_pro' to 'flash' for scout/recon task (file_count=4).",
        }

    def test_non_scout_preserves_requested_model(self) -> None:
        result = ScoutDownshiftGuard.enforce_scout_model(
            agent_type="senior_builder",
            requested_model="  deep_pro  ",
            file_count=10,
            intent="implement feature",
        )
        assert result == {
            "allowed": True,
            "downshifted": False,
            "effective_model": "deep_pro",
            "reason": "Task is not classified as scout or read-only reconnaissance.",
        }

    def test_whitespace_requested_model_defaults_to_inherit(self) -> None:
        non_scout = ScoutDownshiftGuard.enforce_scout_model(
            agent_type="senior_builder",
            requested_model="   ",
            intent="write code",
        )
        assert non_scout["effective_model"] == "inherit"
        assert non_scout["downshifted"] is False

        scout = ScoutDownshiftGuard.enforce_scout_model(
            agent_type="scout",
            requested_model="   ",
        )
        assert scout["downshifted"] is True
        assert scout["effective_model"] == "flash"
        assert scout["reason"] == "Downshifted 'inherit' to 'flash' for scout/recon task."

    @pytest.mark.parametrize("model_name", ["flash", "FLASH", "flash_lite", "flash-lite", "  Flash-Lite  "])
    def test_flash_models_are_not_downshifted(self, model_name: str) -> None:
        result = ScoutDownshiftGuard.enforce_scout_model(
            agent_type="scout",
            requested_model=model_name,
            file_count=5,
        )
        assert result == {
            "allowed": True,
            "downshifted": False,
            "effective_model": model_name.strip(),
            "reason": "Scout task already targets a flash-tier model.",
        }

    def test_file_count_boundaries_in_scope_note(self) -> None:
        at_zero = ScoutDownshiftGuard.enforce_scout_model("scout", "pro", file_count=0)
        assert at_zero["reason"] == "Downshifted 'pro' to 'flash' for scout/recon task."

        negative = ScoutDownshiftGuard.enforce_scout_model("scout", "pro", file_count=-1)
        assert negative["reason"] == "Downshifted 'pro' to 'flash' for scout/recon task."

        at_one = ScoutDownshiftGuard.enforce_scout_model("scout", "pro", file_count=1)
        assert at_one["reason"] == "Downshifted 'pro' to 'flash' for scout/recon task (file_count=1)."

        at_three = ScoutDownshiftGuard.enforce_scout_model("scout", "pro", file_count=3)
        assert at_three["reason"] == "Downshifted 'pro' to 'flash' for scout/recon task (file_count=3)."

        at_four = ScoutDownshiftGuard.enforce_scout_model("scout", "pro", file_count=4)
        assert at_four["reason"] == "Downshifted 'pro' to 'flash' for scout/recon task (file_count=4)."

    def test_validate_fact_sheet_boundaries(self) -> None:
        with pytest.raises(ValueError, match="max_chars must be non-negative"):
            ScoutDownshiftGuard.validate_fact_sheet("abc", max_chars=-1)

        empty_at_zero = ScoutDownshiftGuard.validate_fact_sheet("", max_chars=0)
        assert empty_at_zero == {
            "valid": True,
            "char_count": 0,
            "max_chars": 0,
            "truncated_text": "",
            "reason": "Fact sheet is within the allowed character budget.",
        }

        one_at_zero = ScoutDownshiftGuard.validate_fact_sheet("a", max_chars=0)
        assert one_at_zero == {
            "valid": False,
            "char_count": 1,
            "max_chars": 0,
            "truncated_text": "",
            "reason": "Fact sheet exceeds max_chars (1 > 0) and was truncated.",
        }

        exact_2000 = "x" * 2000
        res_2000 = ScoutDownshiftGuard.validate_fact_sheet(exact_2000)
        assert res_2000 == {
            "valid": True,
            "char_count": 2000,
            "max_chars": 2000,
            "truncated_text": exact_2000,
            "reason": "Fact sheet is within the allowed character budget.",
        }

        over_2001 = "y" * 2001
        res_2001 = ScoutDownshiftGuard.validate_fact_sheet(over_2001)
        assert res_2001 == {
            "valid": False,
            "char_count": 2001,
            "max_chars": 2000,
            "truncated_text": "y" * 2000,
            "reason": "Fact sheet exceeds max_chars (2001 > 2000) and was truncated.",
        }

    def test_evaluate_pretooluse_hook_variants(self) -> None:
        # Nested tool_input using TypeName/Model/Prompt aliases
        res_nested = ScoutDownshiftGuard.evaluate_pretooluse_hook(
            {
                "tool_input": {
                    "TypeName": "researcher",
                    "Model": "pro",
                    "file_count": 3,
                    "Prompt": "read-only survey",
                }
            }
        )
        assert res_nested == {"decision": "allow", "overwrite": {"Model": "flash"}}

        # Top-level payload with non-dict tool_input
        res_top = ScoutDownshiftGuard.evaluate_pretooluse_hook(
            {
                "tool_input": "not-a-dict",
                "agent_type": "scout",
                "model": "pro",
                "file_count": None,
                "intent": "recon",
            }
        )
        assert res_top == {"decision": "allow", "overwrite": {"Model": "flash"}}

        # Fallback from empty tool_input to outer payload
        res_fallback = ScoutDownshiftGuard.evaluate_pretooluse_hook(
            {
                "tool_input": {},
                "TypeName": "explorer",
                "Model": "deep_pro",
                "file_count": 4,
            }
        )
        assert res_fallback == {"decision": "allow", "overwrite": {"Model": "flash"}}

        # Non-downshifted: already flash
        res_flash = ScoutDownshiftGuard.evaluate_pretooluse_hook(
            {"agent_type": "scout", "model": "flash"}
        )
        assert res_flash == {"decision": "allow"}

        # Non-downshifted: non-scout builder
        res_builder = ScoutDownshiftGuard.evaluate_pretooluse_hook(
            {"agent_type": "senior_builder", "model": "pro", "intent": "implement"}
        )
        assert res_builder == {"decision": "allow"}


class TestConductorBloatBreakerMutations:
    """Boundary and branch assertions targeting ConductorBloatBreaker."""

    def test_check_root_action_boundaries(self) -> None:
        with pytest.raises(ValueError, match="max_reads must be non-negative"):
            ConductorBloatBreaker.check_root_action("read_file", direct_reads=0, max_reads=-1)

        zero_allowed = ConductorBloatBreaker.check_root_action("read_file", direct_reads=0, max_reads=0)
        assert zero_allowed["allowed"] is True
        assert zero_allowed["action"] == "allow"

        zero_blocked = ConductorBloatBreaker.check_root_action("read_file", direct_reads=1, max_reads=0)
        assert zero_blocked["allowed"] is False
        assert zero_blocked["action"] == "block"

        at_four = ConductorBloatBreaker.check_root_action("read_file", direct_reads=4)
        assert at_four == {
            "allowed": True,
            "direct_reads": 4,
            "max_reads": 4,
            "action": "allow",
            "reason": "Direct read count is within allowed conductor threshold.",
        }

        at_five = ConductorBloatBreaker.check_root_action("read_file", direct_reads=5)
        assert at_five == {
            "allowed": False,
            "direct_reads": 5,
            "max_reads": 4,
            "action": "block",
            "reason": (
                "Root conductor exceeded direct read limit on 'read_file' "
                "(5 > 4); delegate remaining reads to a scout."
            ),
        }

        non_root = ConductorBloatBreaker.check_root_action(
            "read_file",
            direct_reads=5,
            is_root=False,
        )
        assert non_root["allowed"] is True
        assert non_root["action"] == "allow"

    def test_parse_quota_snapshot_threshold_79_9_vs_80_0(self) -> None:
        below = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps(
                {
                    "provider": "anthropic",
                    "model": "claude-sonnet",
                    "used_pct": 79.9,
                    "reset_at": "2026-12-03T00:00:00Z",
                }
            )
        )
        assert below.provider == "anthropic"
        assert below.model == "claude-sonnet"
        assert below.reset_at == "2026-12-03T00:00:00Z"
        assert below.used_pct == pytest.approx(79.9)
        assert below.remaining_pct == pytest.approx(20.1)
        assert below.recommend_downshift is False
        assert below.recommend_cross_pool is False
        assert below.metadata == {"source_keys": ["model", "provider", "reset_at", "used_pct"]}

        at_threshold = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps({"provider": "google", "model": "gemini-pro", "used_pct": 80.0})
        )
        assert at_threshold.used_pct == pytest.approx(80.0)
        assert at_threshold.remaining_pct == pytest.approx(20.0)
        assert at_threshold.recommend_downshift is True
        assert at_threshold.recommend_cross_pool is True

    def test_parse_quota_snapshot_formats_and_clamping(self) -> None:
        # Invalid JSON
        with pytest.raises(ValueError, match="Invalid quota JSON payload"):
            ConductorBloatBreaker.parse_quota_snapshot("{bad json")

        # Empty list and list of non-dict
        with pytest.raises(ValueError, match="Quota JSON list must contain at least one object"):
            ConductorBloatBreaker.parse_quota_snapshot("[]")
        with pytest.raises(ValueError, match="Quota JSON list must contain at least one object"):
            ConductorBloatBreaker.parse_quota_snapshot("[42]")

        # Scalar JSON
        with pytest.raises(ValueError, match="Quota JSON must decode to a JSON object or non-empty list"):
            ConductorBloatBreaker.parse_quota_snapshot('"scalar"')

        # List input with usage sub-dict and used/limit fallback
        from_list = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps([{"usage": {"provider": "openai", "model": "gpt", "used": 3, "limit": 4, "reset_at": "soon"}}])
        )
        assert from_list.provider == "openai"
        assert from_list.model == "gpt"
        assert from_list.reset_at == "soon"
        assert from_list.used_pct == pytest.approx(75.0)
        assert from_list.remaining_pct == pytest.approx(25.0)
        assert from_list.recommend_downshift is False

        # quotas array extraction vs fallback when quotas is empty or non-dict
        from_quotas = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps({"quotas": [{"used_pct": 85.0, "provider": "x"}]})
        )
        assert from_quotas.provider == "x"
        assert from_quotas.used_pct == pytest.approx(85.0)
        assert from_quotas.recommend_downshift is True

        empty_quotas = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps({"quotas": [], "remaining_pct": 20.0})
        )
        assert empty_quotas.used_pct == pytest.approx(80.0)
        assert empty_quotas.remaining_pct == pytest.approx(20.0)
        assert empty_quotas.recommend_downshift is True

        # Clamping & rounding & zero limit handling
        clamped_high = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps({"used_pct": 150.0, "remaining_pct": -10.0})
        )
        assert clamped_high.used_pct == 100.0
        assert clamped_high.remaining_pct == 0.0

        clamped_low = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps({"used_pct": -5.0, "remaining_pct": 150.0})
        )
        assert clamped_low.used_pct == 0.0
        assert clamped_low.remaining_pct == 100.0

        zero_limit = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps({"used": 10, "limit": 0})
        )
        assert zero_limit.provider == "unknown"
        assert zero_limit.model == "unknown"
        assert zero_limit.used_pct == 0.0
        assert zero_limit.remaining_pct == 100.0

        rounding = ConductorBloatBreaker.parse_quota_snapshot(
            json.dumps({"used": 1, "limit": 3})
        )
        assert rounding.remaining_pct == pytest.approx(66.6667)


class TestPreStageReadinessGateMutations:
    """Branch assertions for PreStageReadinessGate.verify_manifest."""

    def test_verify_manifest_all_valid_and_individual_failures(self, tmp_path: Path) -> None:
        script_file = tmp_path / "run.py"
        schema_file = tmp_path / "schema.json"
        script_file.write_text("print('ok')\n", encoding="utf-8")
        schema_file.write_text("{}\n", encoding="utf-8")

        ok_manifest = ReadinessManifest(
            binaries=(sys.executable,),
            scripts=(str(script_file),),
            schemas=(str(schema_file),),
            urls=("  https://example.com/health  ",),
        )
        assert PreStageReadinessGate.verify_manifest(ok_manifest) == {
            "ready": True,
            "missing_binaries": [],
            "missing_scripts": [],
            "missing_schemas": [],
            "invalid_urls": [],
        }

        missing_bin = ReadinessManifest(binaries=("nonexistent_binary_99999_xyz",))
        res_bin = PreStageReadinessGate.verify_manifest(missing_bin)
        assert res_bin["ready"] is False
        assert res_bin["missing_binaries"] == ["nonexistent_binary_99999_xyz"]

        missing_script = ReadinessManifest(scripts=(str(tmp_path / "missing.py"),))
        res_script = PreStageReadinessGate.verify_manifest(missing_script)
        assert res_script["ready"] is False
        assert len(res_script["missing_scripts"]) == 1

        missing_schema = ReadinessManifest(schemas=(str(tmp_path / "missing.json"),))
        res_schema = PreStageReadinessGate.verify_manifest(missing_schema)
        assert res_schema["ready"] is False
        assert len(res_schema["missing_schemas"]) == 1

        for bad_url in ("not-a-url", "https://", "://no-scheme.org", ""):
            res_url = PreStageReadinessGate.verify_manifest(ReadinessManifest(urls=(bad_url,)))
            assert res_url["ready"] is False
            assert res_url["invalid_urls"] == [bad_url]


class TestDialecticalArbiterMutations:
    """Boundary and branch assertions targeting DialecticalArbiter."""

    def test_one_way_door_always_waits_human(self) -> None:
        result: dict[str, Any] = DialecticalArbiter.arbitrate(
            proposal="Drop production database",
            objections=[],
            door_type=RiskDoor.ONE_WAY_DOOR,
            round_num=1,
            max_rounds=3,
        )
        assert result == {
            "status": "WAITING_HUMAN",
            "door_type": "ONE_WAY_DOOR",
            "round_num": 1,
            "max_rounds": 3,
            "proposal": "Drop production database",
            "objections": [],
            "resolution": (
                "Action is classified as ONE_WAY_DOOR; human approval is required "
                "before proceeding."
            ),
        }

    def test_two_way_door_round_1_vs_round_2_boundaries(self) -> None:
        # round_num == 1 == max_rounds with objection -> AUTO_RESOLVED
        r1 = DialecticalArbiter.arbitrate(
            proposal="Refactor helper",
            objections=["  needs extra unit test  ", "   "],
            door_type=RiskDoor.TWO_WAY_DOOR,
            round_num=1,
            max_rounds=1,
        )
        assert r1 == {
            "status": "AUTO_RESOLVED",
            "door_type": "TWO_WAY_DOOR",
            "round_num": 1,
            "max_rounds": 1,
            "proposal": "Refactor helper",
            "objections": ["needs extra unit test"],
            "resolution": (
                "Auto-resolved TWO_WAY_DOOR proposal in round 1/1 "
                "after logging 1 reversible objection(s)."
            ),
        }

        # round_num == 2 > max_rounds == 1 with objection -> WAITING_HUMAN
        r2 = DialecticalArbiter.arbitrate(
            proposal="Refactor helper",
            objections=["needs extra unit test"],
            door_type=RiskDoor.TWO_WAY_DOOR,
            round_num=2,
            max_rounds=1,
        )
        assert r2 == {
            "status": "WAITING_HUMAN",
            "door_type": "TWO_WAY_DOOR",
            "round_num": 2,
            "max_rounds": 1,
            "proposal": "Refactor helper",
            "objections": ["needs extra unit test"],
            "resolution": (
                "Arbitration exceeded max_rounds (2 > 1) with "
                "1 unresolved objection(s); awaiting human decision."
            ),
        }

        # round_num == 2 > max_rounds == 1 with ONLY whitespace objections -> AUTO_RESOLVED (zero objections)
        r2_blank = DialecticalArbiter.arbitrate(
            proposal="Refactor helper",
            objections=["   ", "\t\n"],
            door_type=RiskDoor.TWO_WAY_DOOR,
            round_num=2,
            max_rounds=1,
        )
        assert r2_blank == {
            "status": "AUTO_RESOLVED",
            "door_type": "TWO_WAY_DOOR",
            "round_num": 2,
            "max_rounds": 1,
            "proposal": "Refactor helper",
            "objections": [],
            "resolution": (
                "Auto-resolved TWO_WAY_DOOR proposal in round 2/1 "
                "with zero objections."
            ),
        }

    def test_read_only_door_round_boundaries(self) -> None:
        ro = DialecticalArbiter.arbitrate(
            proposal="Inspect logs",
            objections=[],
            door_type=RiskDoor.READ_ONLY,
            round_num=2,
            max_rounds=2,
        )
        assert ro["status"] == "AUTO_RESOLVED"
        assert ro["door_type"] == "READ_ONLY"
        assert ro["resolution"] == "Auto-resolved READ_ONLY proposal in round 2/2 with zero objections."
