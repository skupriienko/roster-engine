from __future__ import annotations

import json
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO

from roster_engine.arbitration import DialecticalArbiter
from roster_engine.exporters import SUPPORTED_HOST_FORMATS, export_bundle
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
    ReadinessManifest,
    RiskDoor,
    RuleSpec,
    SkillSpec,
)
from roster_engine.presets import SQUAD_PRESETS, build_default_registry
from roster_engine.registry import (
    MAX_SESSIONS as MAX_SESSIONS,
)
from roster_engine.registry import (
    RosterRegistry,
    session_registry,
)
from roster_engine.registry import (
    SessionRegistry as SessionRegistry,
)
from roster_engine.taxonomy import TaxonomyEngine
from roster_engine.visual_diff import compare_ppm_files, format_visual_receipt

MAX_STDIN_LINE_BYTES: int = 4_194_304

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = (
    "2026-07-28",
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)

SERVER_INFO: dict[str, str] = {
    "name": "roster-engine",
    "version": "1.0.1",
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "roster_list",
        "description": "List registered agents, skills, rules, and package targets.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["all", "agents", "skills", "rules", "packages"],
                    "default": "all",
                },
                "registry_path": {"type": "string"},
            },
        },
    },
    {
        "name": "roster_group",
        "description": "Group roster items using one of the 6 taxonomy schemes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scheme": {
                    "type": "string",
                    "enum": list(TaxonomyEngine.VALID_SCHEMES),
                },
                "registry_path": {"type": "string"},
            },
            "required": ["scheme"],
        },
    },
    {
        "name": "roster_route",
        "description": "Route a natural-language task prompt to top-K matching agents and skills.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string"},
                "top_k": {"type": "integer", "minimum": 1, "default": 5},
                "registry_path": {"type": "string"},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "roster_mutate",
        "description": "Register, update, remove, or get an agent, skill, rule, or package.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["register", "update", "remove", "get"],
                },
                "kind": {
                    "type": "string",
                    "enum": ["agent", "skill", "rule", "package"],
                },
                "item": {"type": "object"},
                "item_id": {"type": "string"},
                "changes": {"type": "object"},
                "registry_path": {"type": "string"},
            },
            "required": ["action", "kind"],
        },
    },
    {
        "name": "roster_compose_squad",
        "description": "Compose a squad from a preset or combinator filters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {"type": "string", "enum": sorted(SQUAD_PRESETS.keys())},
                "domains": {"type": "array", "items": {"type": "string"}},
                "stages": {"type": "array", "items": {"type": "string"}},
                "echelons": {"type": "array", "items": {"type": "string"}},
                "max_cost_tier": {"type": "string"},
                "door": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "exclude_tags": {"type": "array", "items": {"type": "string"}},
                "tag_mode": {
                    "type": "string",
                    "enum": ["intersection", "union"],
                    "default": "intersection",
                },
                "registry_path": {"type": "string"},
            },
        },
    },
    {
        "name": "roster_plan_waves",
        "description": "Schedule Bernstein-disjoint task waves or LOC-weighted package waves.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["tasks", "packages"],
                    "default": "tasks",
                },
                "tasks": {"type": "array", "items": {"type": "object"}},
                "max_depth": {"type": "integer", "minimum": 1, "default": 2},
                "max_parallel_per_wave": {"type": "integer", "minimum": 1, "default": 4},
                "registry_path": {"type": "string"},
            },
        },
    },
    {
        "name": "roster_check_readiness",
        "description": "Verify required binaries, scripts, schemas, and URLs before a stage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "binaries": {"type": "array", "items": {"type": "string"}},
                "scripts": {"type": "array", "items": {"type": "string"}},
                "schemas": {"type": "array", "items": {"type": "string"}},
                "urls": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "roster_guard_hook",
        "description": "Evaluate scout downshift, fact-sheet budget, pretooluse hook, bloat breaker, or quota.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "guard": {
                    "type": "string",
                    "enum": ["pretooluse", "scout_model", "fact_sheet", "bloat_breaker", "quota"],
                    "default": "pretooluse",
                },
                "payload": {"type": "object"},
                "agent_type": {"type": "string"},
                "requested_model": {"type": "string"},
                "file_count": {"type": "integer"},
                "intent": {"type": "string"},
                "text": {"type": "string"},
                "max_chars": {"type": "integer"},
                "tool_name": {"type": "string"},
                "direct_reads": {"type": "integer"},
                "is_root": {"type": "boolean"},
                "max_reads": {"type": "integer"},
                "raw_json": {"type": "string"},
            },
        },
    },
    {
        "name": "roster_arbitrate",
        "description": "Arbitrate a proposal against objections using RiskDoor reversibility rules.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "proposal": {"type": "string"},
                "objections": {"type": "array", "items": {"type": "string"}},
                "door_type": {
                    "type": "string",
                    "enum": [d.value for d in RiskDoor],
                    "default": RiskDoor.TWO_WAY_DOOR.value,
                },
                "round_num": {"type": "integer", "minimum": 1, "default": 1},
                "max_rounds": {"type": "integer", "minimum": 1, "default": 1},
            },
            "required": ["proposal"],
        },
    },
    {
        "name": "roster_visual_diff",
        "description": "Compare two P6 PPM visual frames against a pixel-diff ratio threshold.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before_path": {"type": "string"},
                "after_path": {"type": "string"},
                "threshold": {"type": "number", "minimum": 0.0, "default": 0.01},
            },
            "required": ["before_path", "after_path"],
        },
    },
    {
        "name": "roster_export_host",
        "description": "Export a roster registry bundle for a target coding-agent host format.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host_format": {
                    "type": "string",
                    "enum": list(SUPPORTED_HOST_FORMATS),
                },
                "output_dir": {"type": "string"},
                "registry_path": {"type": "string"},
            },
            "required": ["host_format"],
        },
    },
    {
        "name": "roster_benchmark",
        "description": "Run an in-process latency benchmark across routing, wave planning, and arbitration.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "iterations": {"type": "integer", "minimum": 1, "default": 100},
                "prompt": {"type": "string", "default": "security audit python"},
                "registry_path": {"type": "string"},
            },
        },
    },
]


def _resolve_registry(args: dict[str, Any], default_registry: RosterRegistry) -> RosterRegistry:
    reg_path = args.get("registry_path")
    if isinstance(reg_path, str) and reg_path.strip():
        return RosterRegistry.load(reg_path)
    return default_registry


def _tool_list(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg = _resolve_registry(args, registry)
    kind = str(args.get("kind", "all")).strip().lower()
    data: dict[str, Any] = {}
    if kind in {"all", "agents"}:
        data["agents"] = [a.to_dict() for a in reg.list_agents()]
    if kind in {"all", "skills"}:
        data["skills"] = [s.to_dict() for s in reg.list_skills()]
    if kind in {"all", "rules"}:
        data["rules"] = [r.to_dict() for r in reg.list_rules()]
    if kind in {"all", "packages"}:
        data["packages"] = [p.to_dict() for p in reg.list_packages()]
    if not data:
        raise ValueError(f"Unsupported list kind {kind!r}.")
    data["counts"] = {k: len(v) for k, v in data.items() if isinstance(v, list)}
    return data


def _tool_group(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg = _resolve_registry(args, registry)
    scheme = str(args["scheme"])
    grouped = TaxonomyEngine(reg).group_by(scheme)
    return {"scheme": scheme, "groups": grouped}


def _tool_route(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg = _resolve_registry(args, registry)
    prompt = str(args["prompt"])
    top_k = int(args.get("top_k", 5))
    matches = TaxonomyEngine(reg).route(prompt, top_k=top_k)
    return {"prompt": prompt, "top_k": top_k, "matches": matches}


def _tool_mutate(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg_path_raw = args.get("registry_path")
    reg_path = str(reg_path_raw).strip() if isinstance(reg_path_raw, str) and reg_path_raw.strip() else None
    reg = RosterRegistry.load(reg_path) if reg_path else registry

    action = str(args["action"]).strip().lower()
    kind = str(args["kind"]).strip().lower()

    builders: dict[str, Any] = {
        "agent": AgentProfile.from_dict,
        "skill": SkillSpec.from_dict,
        "rule": RuleSpec.from_dict,
        "package": PackageTarget.from_dict,
    }
    if kind not in builders:
        raise ValueError(f"Unsupported entity kind {kind!r}.")

    if action == "register":
        raw_item = args.get("item")
        if not isinstance(raw_item, dict):
            raise ValueError("'item' object is required for action='register'.")
        entity = builders[kind](raw_item)
        if kind == "agent":
            reg.register_agent(entity)
        elif kind == "skill":
            reg.register_skill(entity)
        elif kind == "rule":
            reg.register_rule(entity)
        else:
            reg.register_package(entity)
        if reg_path:
            reg.save(reg_path)
        return {"action": action, "kind": kind, "item": entity.to_dict()}

    item_id = str(args.get("item_id", "")).strip()
    if not item_id:
        raise ValueError(f"'item_id' is required for action={action!r}.")

    if action == "get":
        if kind == "agent":
            fetched: AgentProfile | SkillSpec | RuleSpec | PackageTarget = reg.get_agent(item_id)
        elif kind == "skill":
            fetched = reg.get_skill(item_id)
        elif kind == "rule":
            fetched = reg.get_rule(item_id)
        else:
            fetched = reg.get_package(item_id)
        return {"action": action, "kind": kind, "item": fetched.to_dict()}

    if action == "remove":
        if kind == "agent":
            removed: AgentProfile | SkillSpec | RuleSpec | PackageTarget = reg.remove_agent(item_id)
        elif kind == "skill":
            removed = reg.remove_skill(item_id)
        elif kind == "rule":
            removed = reg.remove_rule(item_id)
        else:
            removed = reg.remove_package(item_id)
        if reg_path:
            reg.save(reg_path)
        return {"action": action, "kind": kind, "item": removed.to_dict()}

    if action == "update":
        changes = args.get("changes")
        if not isinstance(changes, dict):
            raise ValueError("'changes' object is required for action='update'.")
        if kind == "agent":
            updated: AgentProfile | SkillSpec | RuleSpec | PackageTarget = reg.update_agent(item_id, **changes)
        elif kind == "skill":
            updated = reg.update_skill(item_id, **changes)
        elif kind == "rule":
            updated = reg.update_rule(item_id, **changes)
        else:
            updated = reg.update_package(item_id, **changes)
        if reg_path:
            reg.save(reg_path)
        return {"action": action, "kind": kind, "item": updated.to_dict()}

    raise ValueError(f"Unsupported mutate action {action!r}.")


def _tool_compose_squad(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg = _resolve_registry(args, registry)
    preset_name = args.get("preset")
    preset_cfg: dict[str, Any] = {}
    if isinstance(preset_name, str) and preset_name.strip():
        if preset_name not in SQUAD_PRESETS:
            raise ValueError(f"Unknown squad preset {preset_name!r}.")
        preset_cfg = SQUAD_PRESETS[preset_name]

    domains = args.get("domains") if args.get("domains") is not None else preset_cfg.get("domains")
    raw_stages = args.get("stages")
    stages = (
        [PipelineStage(str(s)) for s in raw_stages]
        if raw_stages is not None
        else preset_cfg.get("stages")
    )
    raw_echelons = args.get("echelons")
    echelons = (
        [Echelon(str(e)) for e in raw_echelons]
        if raw_echelons is not None
        else preset_cfg.get("echelons")
    )
    raw_cost = args.get("max_cost_tier")
    max_cost_tier = (
        ModelTier(str(raw_cost))
        if raw_cost is not None
        else preset_cfg.get("model_tier")
    )
    raw_door = args.get("door")
    door = RiskDoor(str(raw_door)) if raw_door is not None else None

    selected = TaxonomyEngine(reg).select(
        domains=domains,
        stages=stages,
        echelons=echelons,
        max_cost_tier=max_cost_tier,
        door=door,
        tags=args.get("tags"),
        exclude_tags=args.get("exclude_tags"),
        tag_mode=str(args.get("tag_mode", "intersection")),
    )
    return {
        "preset": preset_name,
        "agents": [a.to_dict() for a in selected["agents"]],
        "skills": [s.to_dict() for s in selected["skills"]],
        "rules": [r.to_dict() for r in selected["rules"]],
        "packages": [p.to_dict() for p in selected["packages"]],
    }


def _tool_plan_waves(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg = _resolve_registry(args, registry)
    mode = str(args.get("mode", "tasks")).strip().lower()
    max_parallel = int(args.get("max_parallel_per_wave", 4))
    engine = TaxonomyEngine(reg)

    if mode == "packages":
        waves = engine.pack_package_waves(max_per_wave=max_parallel)
        return {
            "mode": "packages",
            "wave_count": len(waves),
            "waves": [[pkg.to_dict() for pkg in wave] for wave in waves],
        }

    tasks = list(args.get("tasks") or [])
    max_depth = int(args.get("max_depth", 2))
    nodes = engine.plan_waves(tasks, max_depth=max_depth, max_parallel_per_wave=max_parallel)
    return {
        "mode": "tasks",
        "node_count": len(nodes),
        "nodes": [n.to_dict() for n in nodes],
    }


def _tool_check_readiness(args: dict[str, Any], _registry: RosterRegistry) -> dict[str, Any]:
    manifest = ReadinessManifest(
        binaries=tuple(str(x) for x in args.get("binaries", ())),
        scripts=tuple(str(x) for x in args.get("scripts", ())),
        schemas=tuple(str(x) for x in args.get("schemas", ())),
        urls=tuple(str(x) for x in args.get("urls", ())),
    )
    return PreStageReadinessGate.verify_manifest(manifest)


def _tool_guard_hook(args: dict[str, Any], _registry: RosterRegistry) -> dict[str, Any]:
    guard = str(args.get("guard", "pretooluse")).strip().lower()
    if guard == "pretooluse":
        payload = args.get("payload")
        effective_payload = payload if isinstance(payload, dict) else dict(args)
        return ScoutDownshiftGuard.evaluate_pretooluse_hook(effective_payload)
    if guard == "scout_model":
        return ScoutDownshiftGuard.enforce_scout_model(
            agent_type=str(args.get("agent_type", "")),
            requested_model=str(args.get("requested_model", "inherit")),
            file_count=int(args.get("file_count", 0)),
            intent=str(args.get("intent", "")),
        )
    if guard == "fact_sheet":
        return ScoutDownshiftGuard.validate_fact_sheet(
            text=str(args.get("text", "")),
            max_chars=int(args.get("max_chars", 2000)),
        )
    if guard == "bloat_breaker":
        return ConductorBloatBreaker.check_root_action(
            tool_name=str(args.get("tool_name", "read_file")),
            direct_reads=int(args.get("direct_reads", 0)),
            is_root=bool(args.get("is_root", True)),
            max_reads=int(args.get("max_reads", 4)),
        )
    if guard == "quota":
        snapshot = ConductorBloatBreaker.parse_quota_snapshot(str(args.get("raw_json", "{}")))
        return snapshot.to_dict()
    raise ValueError(f"Unknown guard mode {guard!r}.")


def _tool_arbitrate(args: dict[str, Any], _registry: RosterRegistry) -> dict[str, Any]:
    return DialecticalArbiter.arbitrate(
        proposal=str(args["proposal"]),
        objections=[str(o) for o in args.get("objections", [])],
        door_type=RiskDoor(str(args.get("door_type", RiskDoor.TWO_WAY_DOOR.value))),
        round_num=int(args.get("round_num", 1)),
        max_rounds=int(args.get("max_rounds", 1)),
    )


def _tool_visual_diff(args: dict[str, Any], _registry: RosterRegistry) -> dict[str, Any]:
    receipt = compare_ppm_files(
        before_path=str(args["before_path"]),
        after_path=str(args["after_path"]),
        threshold=float(args.get("threshold", 0.01)),
    )
    return {
        "receipt": receipt.to_dict(),
        "summary": format_visual_receipt(receipt),
    }


def _tool_export_host(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg = _resolve_registry(args, registry)
    host_format = str(args["host_format"])
    out_dir_raw = args.get("output_dir")
    out_dir = Path(str(out_dir_raw)) if isinstance(out_dir_raw, str) and out_dir_raw.strip() else None
    files = export_bundle(reg, host_format, output_dir=out_dir)
    return {
        "host_format": host_format,
        "output_dir": str(out_dir) if out_dir is not None else None,
        "file_count": len(files),
        "files": files,
    }


def run_benchmark(
    registry: RosterRegistry,
    iterations: int = 100,
    prompt: str = "security audit python",
) -> dict[str, Any]:
    """Benchmark routing, wave planning, and arbitration latency."""
    if iterations < 1:
        raise ValueError("iterations must be >= 1")

    engine = TaxonomyEngine(registry)
    sample_tasks = [
        {"id": "t1", "reads": ["a.py"], "writes": ["b.py"], "depends_on": []},
        {"id": "t2", "reads": ["c.py"], "writes": ["d.py"], "depends_on": []},
        {"id": "t3", "reads": ["b.py"], "writes": ["e.py"], "depends_on": ["t1"]},
    ]

    t0 = time.perf_counter()
    for _ in range(iterations):
        engine.route(prompt, top_k=5)
    t1 = time.perf_counter()
    for _ in range(iterations):
        engine.plan_waves(sample_tasks, max_depth=2, max_parallel_per_wave=4)
    t2 = time.perf_counter()
    for _ in range(iterations):
        DialecticalArbiter.arbitrate("Apply patch", ["Needs test"], RiskDoor.TWO_WAY_DOOR)
    t3 = time.perf_counter()

    route_ms = (t1 - t0) * 1000.0
    waves_ms = (t2 - t1) * 1000.0
    arb_ms = (t3 - t2) * 1000.0
    total_ms = (t3 - t0) * 1000.0
    total_ops = iterations * 3
    ops_per_sec = total_ops / max(1e-9, (t3 - t0))

    return {
        "iterations": iterations,
        "route_ms": round(route_ms, 3),
        "plan_waves_ms": round(waves_ms, 3),
        "arbitrate_ms": round(arb_ms, 3),
        "total_ms": round(total_ms, 3),
        "ops_per_sec": round(ops_per_sec, 1),
    }


def _tool_benchmark(args: dict[str, Any], registry: RosterRegistry) -> dict[str, Any]:
    reg = _resolve_registry(args, registry)
    iterations = int(args.get("iterations", 100))
    prompt = str(args.get("prompt", "security audit python"))
    return run_benchmark(reg, iterations=iterations, prompt=prompt)


_TOOL_HANDLERS: dict[str, Any] = {
    "roster_list": _tool_list,
    "roster_group": _tool_group,
    "roster_route": _tool_route,
    "roster_mutate": _tool_mutate,
    "roster_compose_squad": _tool_compose_squad,
    "roster_plan_waves": _tool_plan_waves,
    "roster_check_readiness": _tool_check_readiness,
    "roster_guard_hook": _tool_guard_hook,
    "roster_arbitrate": _tool_arbitrate,
    "roster_visual_diff": _tool_visual_diff,
    "roster_export_host": _tool_export_host,
    "roster_benchmark": _tool_benchmark,
}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": code, "message": message},
    }


def _extract_session_id(message: dict[str, Any], params: dict[str, Any]) -> str | None:
    for candidate in (
        params.get("sessionId"),
        params.get("session_id"),
        message.get("sessionId"),
        message.get("session_id"),
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return None


def _resolve_session_registry(
    *,
    registry: RosterRegistry | None,
    session_id: str | None,
) -> RosterRegistry:
    if registry is not None:
        if session_id:
            session_registry[session_id] = registry
        return registry
    if session_id:
        return session_registry.get_or_create(session_id, build_default_registry)
    return build_default_registry()


def handle_jsonrpc_message(
    message: dict[str, Any],
    *,
    registry: RosterRegistry | None = None,
    session_id: str | None = None,
) -> dict[str, Any] | None:
    """Handle a single JSON-RPC 2.0 MCP message and return a response dict or None."""
    if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _jsonrpc_error(message.get("id"), -32600, "Invalid Request")

    method: str = message["method"]
    req_id = message.get("id")
    params_raw = message.get("params")
    params: dict[str, Any] = params_raw if isinstance(params_raw, dict) else {}

    # JSON-RPC notifications have no id and expect no response.
    if req_id is None or method.startswith("notifications/"):
        return None

    effective_session_id = _extract_session_id(message, params) or session_id
    active_registry = _resolve_session_registry(
        registry=registry,
        session_id=effective_session_id,
    )

    if method == "initialize":
        requested = str(params.get("protocolVersion", ""))
        negotiated = (
            requested
            if requested in SUPPORTED_PROTOCOL_VERSIONS
            else SUPPORTED_PROTOCOL_VERSIONS[0]
        )
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": dict(SERVER_INFO),
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": TOOL_DEFINITIONS},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or tool_name not in _TOOL_HANDLERS:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name!r}")

        args_raw = params.get("arguments")
        if args_raw is not None and not isinstance(args_raw, dict):
            return _jsonrpc_error(req_id, -32602, "Tool 'arguments' must be an object.")
        tool_args: dict[str, Any] = args_raw if isinstance(args_raw, dict) else {}

        try:
            payload = _TOOL_HANDLERS[tool_name](tool_args, active_registry)
        except (KeyError, ValueError, TypeError, FileNotFoundError) as exc:
            error_payload = {"error": str(exc)}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(error_payload)}],
                    "isError": True,
                },
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(payload, indent=2, sort_keys=True),
                    }
                ],
                "structuredContent": payload,
                "isError": False,
            },
        }

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method!r}")


def _iter_bounded_lines(
    in_stream: TextIO,
    max_bytes: int = MAX_STDIN_LINE_BYTES,
) -> Iterator[tuple[str, bool]]:
    """Yield (line_without_eol, exceeded_limit) from in_stream with bounded buffering."""
    readline_fn = getattr(in_stream, "readline", None)
    if callable(readline_fn):
        while True:
            raw = readline_fn(max_bytes + 3)
            if not raw:
                break
            if not raw.endswith("\n") and len(raw) >= max_bytes + 3:
                while True:
                    chunk = readline_fn(65536)
                    if not chunk or chunk.endswith("\n"):
                        break
                yield "", True
                continue
            stripped_nl = raw.rstrip("\r\n")
            if len(stripped_nl.encode("utf-8")) > max_bytes:
                yield "", True
                continue
            yield stripped_nl, False
        return

    for raw in in_stream:
        stripped_nl = str(raw).rstrip("\r\n")
        if len(stripped_nl.encode("utf-8")) > max_bytes:
            yield "", True
            continue
        yield stripped_nl, False


def run_stdio_server(
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    *,
    registry: RosterRegistry | None = None,
    session_id: str | None = None,
) -> int:
    """Run the line-delimited JSON-RPC 2.0 MCP server over stdio."""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout
    default_session_id = session_id or f"stdio-{uuid.uuid4().hex}"
    if registry is None:
        session_registry.get_or_create(default_session_id, build_default_registry)
    elif session_id:
        session_registry[session_id] = registry

    for raw_line, exceeded_limit in _iter_bounded_lines(in_stream, MAX_STDIN_LINE_BYTES):
        if exceeded_limit:
            err = _jsonrpc_error(
                None,
                -32600,
                f"Invalid Request: stdin line exceeds {MAX_STDIN_LINE_BYTES} bytes",
            )
            out_stream.write(json.dumps(err) + "\n")
            out_stream.flush()
            continue

        line = raw_line.strip()
        if not line:
            continue
        try:
            decoded = json.loads(line)
        except json.JSONDecodeError as exc:
            err = _jsonrpc_error(None, -32700, f"Parse error: {exc}")
            out_stream.write(json.dumps(err) + "\n")
            out_stream.flush()
            continue

        if not isinstance(decoded, dict):
            err = _jsonrpc_error(None, -32600, "Invalid Request: JSON root must be an object")
            out_stream.write(json.dumps(err) + "\n")
            out_stream.flush()
            continue

        response = handle_jsonrpc_message(
            decoded,
            registry=registry,
            session_id=default_session_id,
        )
        if response is not None:
            out_stream.write(json.dumps(response) + "\n")
            out_stream.flush()

    return 0
