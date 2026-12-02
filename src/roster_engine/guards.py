from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from roster_engine.models import QuotaSnapshot, ReadinessManifest

_SCOUT_ROLE_TOKENS: frozenset[str] = frozenset(
    {
        "scout",
        "research",
        "researcher",
        "explorer",
        "recon",
        "scout_researcher",
        "mapper",
    }
)

_RECON_INTENT_TOKENS: frozenset[str] = frozenset(
    {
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
        "inventory",
    }
)

_FLASH_MODELS: frozenset[str] = frozenset({"flash", "flash_lite", "flash-lite"})


def _is_scout_task(agent_type: str, intent: str) -> bool:
    normalized_type = agent_type.strip().lower().replace("-", "_")
    if any(token in normalized_type for token in _SCOUT_ROLE_TOKENS):
        return True
    normalized_intent = intent.strip().lower()
    return any(token in normalized_intent for token in _RECON_INTENT_TOKENS)


class ScoutDownshiftGuard:
    """Guards compute budget by routing scout/recon tasks to flash-tier models and bounding output."""

    @staticmethod
    def enforce_scout_model(
        agent_type: str,
        requested_model: str,
        file_count: int = 0,
        intent: str = "",
    ) -> dict[str, Any]:
        """Downshift scout, researcher, explorer, or read-only/recon tasks to 'flash'."""
        cleaned_model = requested_model.strip() or "inherit"
        is_scout = _is_scout_task(agent_type, intent)

        if not is_scout:
            return {
                "allowed": True,
                "downshifted": False,
                "effective_model": cleaned_model,
                "reason": "Task is not classified as scout or read-only reconnaissance.",
            }

        if cleaned_model.lower() in _FLASH_MODELS:
            return {
                "allowed": True,
                "downshifted": False,
                "effective_model": cleaned_model,
                "reason": "Scout task already targets a flash-tier model.",
            }

        scope_note = f" (file_count={file_count})" if file_count > 0 else ""
        return {
            "allowed": True,
            "downshifted": True,
            "effective_model": "flash",
            "reason": (
                f"Downshifted '{cleaned_model}' to 'flash' for scout/recon task{scope_note}."
            ),
        }

    @staticmethod
    def validate_fact_sheet(text: str, max_chars: int = 2000) -> dict[str, Any]:
        """Validate that a scout fact sheet fits within the character ceiling."""
        if max_chars < 0:
            raise ValueError("max_chars must be non-negative")

        char_count = len(text)
        if char_count <= max_chars:
            return {
                "valid": True,
                "char_count": char_count,
                "max_chars": max_chars,
                "truncated_text": text,
                "reason": "Fact sheet is within the allowed character budget.",
            }

        return {
            "valid": False,
            "char_count": char_count,
            "max_chars": max_chars,
            "truncated_text": text[:max_chars],
            "reason": f"Fact sheet exceeds max_chars ({char_count} > {max_chars}) and was truncated.",
        }

    @staticmethod
    def evaluate_pretooluse_hook(payload: dict[str, Any]) -> dict[str, Any]:
        """Evaluate a pre-tool-use hook payload and emit model overwrite directives when downshifted."""
        tool_input = payload.get("tool_input")
        source: dict[str, Any] = (
            tool_input if isinstance(tool_input, dict) else payload
        )

        agent_type = str(
            source.get("agent_type")
            or source.get("TypeName")
            or payload.get("agent_type")
            or payload.get("TypeName")
            or ""
        )
        requested_model = str(
            source.get("model")
            or source.get("Model")
            or payload.get("model")
            or payload.get("Model")
            or "inherit"
        )
        raw_file_count = source.get("file_count", payload.get("file_count", 0))
        file_count = int(raw_file_count) if raw_file_count is not None else 0
        intent = str(
            source.get("intent")
            or source.get("Prompt")
            or payload.get("intent")
            or payload.get("Prompt")
            or ""
        )

        verdict = ScoutDownshiftGuard.enforce_scout_model(
            agent_type=agent_type,
            requested_model=requested_model,
            file_count=file_count,
            intent=intent,
        )
        if verdict["downshifted"]:
            return {
                "decision": "allow",
                "overwrite": {"Model": str(verdict["effective_model"])},
            }
        return {"decision": "allow"}


class ConductorBloatBreaker:
    """Prevents root orchestrators from accumulating context bloat and monitors quota ceilings."""

    @staticmethod
    def check_root_action(
        tool_name: str,
        direct_reads: int,
        is_root: bool = True,
        max_reads: int = 4,
    ) -> dict[str, Any]:
        """Block excessive direct reads in the root conductor context."""
        if max_reads < 0:
            raise ValueError("max_reads must be non-negative")

        if is_root and direct_reads > max_reads:
            return {
                "allowed": False,
                "direct_reads": direct_reads,
                "max_reads": max_reads,
                "action": "block",
                "reason": (
                    f"Root conductor exceeded direct read limit on '{tool_name}' "
                    f"({direct_reads} > {max_reads}); delegate remaining reads to a scout."
                ),
            }

        return {
            "allowed": True,
            "direct_reads": direct_reads,
            "max_reads": max_reads,
            "action": "allow",
            "reason": "Direct read count is within allowed conductor threshold.",
        }

    @staticmethod
    def parse_quota_snapshot(raw_json: str) -> QuotaSnapshot:
        """Parse provider quota JSON into a QuotaSnapshot with downshift recommendations."""
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid quota JSON payload: {exc}") from exc

        if isinstance(parsed, list):
            if not parsed or not isinstance(parsed[0], dict):
                raise ValueError("Quota JSON list must contain at least one object.")
            data: dict[str, Any] = parsed[0]
        elif isinstance(parsed, dict):
            quotas = parsed.get("quotas")
            data = (
                quotas[0]
                if isinstance(quotas, list) and quotas and isinstance(quotas[0], dict)
                else parsed
            )
        else:
            raise ValueError("Quota JSON must decode to a JSON object or non-empty list.")

        usage_block = data.get("usage")
        usage_dict: dict[str, Any] = usage_block if isinstance(usage_block, dict) else {}

        provider = str(data.get("provider") or usage_dict.get("provider") or "unknown")
        model = str(data.get("model") or usage_dict.get("model") or "unknown")
        reset_at = str(data.get("reset_at") or usage_dict.get("reset_at") or "")

        used_pct = _extract_used_pct(data, usage_dict)
        used_pct = max(0.0, min(100.0, used_pct))

        raw_remaining = data.get("remaining_pct", usage_dict.get("remaining_pct"))
        if raw_remaining is not None:
            remaining_pct = max(0.0, min(100.0, float(raw_remaining)))
        else:
            remaining_pct = round(max(0.0, 100.0 - used_pct), 4)

        high_utilization = used_pct >= 80.0
        return QuotaSnapshot(
            provider=provider,
            model=model,
            used_pct=used_pct,
            remaining_pct=remaining_pct,
            reset_at=reset_at,
            recommend_downshift=high_utilization,
            recommend_cross_pool=high_utilization,
            metadata={"source_keys": sorted(data.keys())},
        )


def _extract_used_pct(data: dict[str, Any], usage_dict: dict[str, Any]) -> float:
    for container in (data, usage_dict):
        if "used_pct" in container and container["used_pct"] is not None:
            return float(container["used_pct"])
    for container in (data, usage_dict):
        used = container.get("used")
        limit = container.get("limit")
        if used is not None and limit is not None:
            limit_val = float(limit)
            if limit_val > 0.0:
                return (float(used) / limit_val) * 100.0
    for container in (data, usage_dict):
        rem = container.get("remaining_pct")
        if rem is not None:
            return 100.0 - float(rem)
    return 0.0


class PreStageReadinessGate:
    """Verifies binary, script, schema, and URL dependencies before executing a pipeline stage."""

    @staticmethod
    def verify_manifest(manifest: ReadinessManifest) -> dict[str, Any]:
        """Verify all entries in a ReadinessManifest exist and are well-formed."""
        missing_binaries = [b for b in manifest.binaries if shutil.which(b) is None]
        missing_scripts = [s for s in manifest.scripts if not Path(s).exists()]
        missing_schemas = [s for s in manifest.schemas if not Path(s).exists()]
        invalid_urls = [u for u in manifest.urls if not _is_valid_url(u)]

        ready = not (
            missing_binaries or missing_scripts or missing_schemas or invalid_urls
        )
        return {
            "ready": ready,
            "missing_binaries": missing_binaries,
            "missing_scripts": missing_scripts,
            "missing_schemas": missing_schemas,
            "invalid_urls": invalid_urls,
        }


def _is_valid_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    return bool(parsed.scheme and parsed.netloc)
