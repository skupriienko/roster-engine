from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from roster_engine.arbitration import DialecticalArbiter
from roster_engine.exporters import SUPPORTED_HOST_FORMATS, export_bundle
from roster_engine.guards import (
    ConductorBloatBreaker,
    PreStageReadinessGate,
    ScoutDownshiftGuard,
)
from roster_engine.mcp_server import (
    handle_jsonrpc_message,
    run_benchmark,
    run_stdio_server,
)
from roster_engine.models import (
    Echelon,
    ModelTier,
    PipelineStage,
    ReadinessManifest,
    RiskDoor,
)
from roster_engine.presets import SQUAD_PRESETS, build_default_registry
from roster_engine.registry import RosterRegistry
from roster_engine.taxonomy import TaxonomyEngine
from roster_engine.visual_diff import compare_ppm_files, format_visual_receipt


def _emit(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        return

    for key, value in payload.items():
        if isinstance(value, (dict, list)):
            sys.stdout.write(f"{key}: {json.dumps(value, sort_keys=True)}\n")
        else:
            sys.stdout.write(f"{key}: {value}\n")


def _load_registry(registry_path: str | None) -> RosterRegistry:
    if registry_path:
        return RosterRegistry.load(registry_path)
    return build_default_registry()


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Emit machine-readable JSON output.",
    )
    common.add_argument(
        "--registry",
        dest="registry_path",
        default=argparse.SUPPRESS,
        help="Path to a custom JSON roster registry file.",
    )

    parser = argparse.ArgumentParser(
        prog="roster-engine",
        description="Universal composable agent roster, taxonomy, guards, arbitration, and exporter CLI.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--registry",
        dest="registry_path",
        default=None,
        help="Path to a custom JSON roster registry file.",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", parents=[common], help="List registered roster items.")
    p_list.add_argument(
        "--kind",
        choices=["all", "agents", "skills", "rules", "packages"],
        default="all",
    )

    p_group = sub.add_parser("group", parents=[common], help="Group roster by taxonomy scheme.")
    p_group.add_argument("scheme", choices=list(TaxonomyEngine.VALID_SCHEMES))

    p_route = sub.add_parser("route", parents=[common], help="Route a prompt to agents/skills.")
    p_route.add_argument("prompt")
    p_route.add_argument("--top-k", type=int, default=5)

    p_mutate = sub.add_parser("mutate", parents=[common], help="Mutate or inspect a registry item.")
    p_mutate.add_argument(
        "--action",
        required=True,
        choices=["register", "update", "remove", "get"],
    )
    p_mutate.add_argument(
        "--kind",
        required=True,
        choices=["agent", "skill", "rule", "package"],
    )
    p_mutate.add_argument("--id", dest="item_id", default=None)
    p_mutate.add_argument("--item-json", default=None)
    p_mutate.add_argument("--changes-json", default=None)

    p_squad = sub.add_parser("squad", parents=[common], help="Compose a squad from presets/filters.")
    p_squad.add_argument("--preset", choices=sorted(SQUAD_PRESETS.keys()), default=None)
    p_squad.add_argument("--domain", action="append", dest="domains", default=None)
    p_squad.add_argument(
        "--stage",
        action="append",
        dest="stages",
        choices=[s.value for s in PipelineStage],
        default=None,
    )
    p_squad.add_argument(
        "--echelon",
        action="append",
        dest="echelons",
        choices=[e.value for e in Echelon],
        default=None,
    )
    p_squad.add_argument(
        "--max-cost-tier",
        choices=[m.value for m in ModelTier],
        default=None,
    )
    p_squad.add_argument(
        "--door",
        choices=[d.value for d in RiskDoor],
        default=None,
    )
    p_squad.add_argument("--tag", action="append", dest="tags", default=None)
    p_squad.add_argument("--exclude-tag", action="append", dest="exclude_tags", default=None)
    p_squad.add_argument(
        "--tag-mode",
        choices=["intersection", "union"],
        default="intersection",
    )

    p_waves = sub.add_parser("waves", parents=[common], help="Plan Bernstein or LOC-weighted waves.")
    p_waves.add_argument("--mode", choices=["tasks", "packages"], default="tasks")
    p_waves.add_argument("--tasks-json", default=None)
    p_waves.add_argument("--tasks-file", default=None)
    p_waves.add_argument("--max-depth", type=int, default=2)
    p_waves.add_argument("--max-parallel", type=int, default=4)

    p_ready = sub.add_parser("readiness", parents=[common], help="Verify pre-stage readiness.")
    p_ready.add_argument("--binary", action="append", dest="binaries", default=[])
    p_ready.add_argument("--script", action="append", dest="scripts", default=[])
    p_ready.add_argument("--schema", action="append", dest="schemas", default=[])
    p_ready.add_argument("--url", action="append", dest="urls", default=[])

    p_hook = sub.add_parser("hook", parents=[common], help="Evaluate compute/bloat/quota guards.")
    p_hook.add_argument(
        "--guard",
        choices=["pretooluse", "scout_model", "fact_sheet", "bloat_breaker", "quota"],
        default="pretooluse",
    )
    p_hook.add_argument("--payload-json", default=None)
    p_hook.add_argument("--agent-type", default="")
    p_hook.add_argument("--requested-model", default="inherit")
    p_hook.add_argument("--file-count", type=int, default=0)
    p_hook.add_argument("--intent", default="")
    p_hook.add_argument("--text", default="")
    p_hook.add_argument("--max-chars", type=int, default=2000)
    p_hook.add_argument("--tool-name", default="read_file")
    p_hook.add_argument("--direct-reads", type=int, default=0)
    p_hook.add_argument("--not-root", action="store_true", default=False)
    p_hook.add_argument("--max-reads", type=int, default=4)
    p_hook.add_argument("--raw-json", default="{}")

    p_arb = sub.add_parser("arbitrate", parents=[common], help="Arbitrate a proposal.")
    p_arb.add_argument("proposal")
    p_arb.add_argument("--objection", action="append", dest="objections", default=[])
    p_arb.add_argument(
        "--door",
        choices=[d.value for d in RiskDoor],
        default=RiskDoor.TWO_WAY_DOOR.value,
    )
    p_arb.add_argument("--round", dest="round_num", type=int, default=1)
    p_arb.add_argument("--max-rounds", type=int, default=1)

    p_vdiff = sub.add_parser("visual-diff", parents=[common], help="Compare two P6 PPM files.")
    p_vdiff.add_argument("before_path")
    p_vdiff.add_argument("after_path")
    p_vdiff.add_argument("--threshold", type=float, default=0.01)

    p_exp = sub.add_parser("export", parents=[common], help="Export host configuration bundle.")
    p_exp.add_argument("host_format", choices=list(SUPPORTED_HOST_FORMATS))
    p_exp.add_argument("--output-dir", default=None)

    p_bench = sub.add_parser("benchmark", parents=[common], help="Run latency benchmark.")
    p_bench.add_argument("--iterations", type=int, default=100)
    p_bench.add_argument("--prompt", default="security audit python")

    sub.add_parser("mcp", parents=[common], help="Run 12-tool JSON-RPC 2.0 stdio MCP server.")
    return parser


def _call_mcp_tool(
    tool_name: str,
    arguments: dict[str, Any],
    registry: RosterRegistry,
) -> dict[str, Any]:
    resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
        registry=registry,
    )
    if resp is None or "result" not in resp:
        raise RuntimeError(f"Unexpected MCP dispatch response for {tool_name}")
    result = resp["result"]
    if result.get("isError"):
        text = result["content"][0]["text"]
        err_obj = json.loads(text)
        raise ValueError(str(err_obj.get("error", "Unknown error")))
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    return dict(json.loads(result["content"][0]["text"]))


def main(argv: list[str] | None = None) -> int:
    """Entry point for the roster-engine CLI."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    as_json: bool = bool(args.json_output)
    registry_path: str | None = args.registry_path
    registry = _load_registry(registry_path)

    cmd: str = args.command

    if cmd == "mcp":
        return run_stdio_server(registry=registry)

    try:
        if cmd == "list":
            payload = _call_mcp_tool(
                "roster_list",
                {"kind": args.kind},
                registry,
            )
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "group":
            payload = _call_mcp_tool(
                "roster_group",
                {"scheme": args.scheme},
                registry,
            )
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "route":
            payload = _call_mcp_tool(
                "roster_route",
                {"prompt": args.prompt, "top_k": args.top_k},
                registry,
            )
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "mutate":
            mutate_args: dict[str, Any] = {
                "action": args.action,
                "kind": args.kind,
                "item_id": args.item_id,
            }
            if registry_path:
                mutate_args["registry_path"] = registry_path
            if args.item_json is not None:
                mutate_args["item"] = json.loads(args.item_json)
            if args.changes_json is not None:
                mutate_args["changes"] = json.loads(args.changes_json)
            payload = _call_mcp_tool("roster_mutate", mutate_args, registry)
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "squad":
            squad_args: dict[str, Any] = {
                "preset": args.preset,
                "domains": args.domains,
                "stages": args.stages,
                "echelons": args.echelons,
                "max_cost_tier": args.max_cost_tier,
                "door": args.door,
                "tags": args.tags,
                "exclude_tags": args.exclude_tags,
                "tag_mode": args.tag_mode,
            }
            payload = _call_mcp_tool("roster_compose_squad", squad_args, registry)
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "waves":
            tasks: list[dict[str, Any]] = []
            if args.tasks_file:
                tasks = json.loads(Path(args.tasks_file).read_text(encoding="utf-8"))
            elif args.tasks_json:
                tasks = json.loads(args.tasks_json)
            payload = _call_mcp_tool(
                "roster_plan_waves",
                {
                    "mode": args.mode,
                    "tasks": tasks,
                    "max_depth": args.max_depth,
                    "max_parallel_per_wave": args.max_parallel,
                },
                registry,
            )
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "readiness":
            manifest = ReadinessManifest(
                binaries=tuple(args.binaries),
                scripts=tuple(args.scripts),
                schemas=tuple(args.schemas),
                urls=tuple(args.urls),
            )
            payload = PreStageReadinessGate.verify_manifest(manifest)
            _emit(payload, as_json=as_json)
            return 0 if payload["ready"] else 1

        if cmd == "hook":
            if args.guard == "pretooluse":
                raw_payload = args.payload_json
                if raw_payload is None and not sys.stdin.isatty():
                    stdin_text = sys.stdin.read().strip()
                    raw_payload = stdin_text or "{}"
                parsed_payload = json.loads(raw_payload or "{}")
                payload = ScoutDownshiftGuard.evaluate_pretooluse_hook(parsed_payload)
            elif args.guard == "scout_model":
                payload = ScoutDownshiftGuard.enforce_scout_model(
                    agent_type=args.agent_type,
                    requested_model=args.requested_model,
                    file_count=args.file_count,
                    intent=args.intent,
                )
            elif args.guard == "fact_sheet":
                payload = ScoutDownshiftGuard.validate_fact_sheet(
                    text=args.text,
                    max_chars=args.max_chars,
                )
            elif args.guard == "bloat_breaker":
                payload = ConductorBloatBreaker.check_root_action(
                    tool_name=args.tool_name,
                    direct_reads=args.direct_reads,
                    is_root=not args.not_root,
                    max_reads=args.max_reads,
                )
            else:
                snapshot = ConductorBloatBreaker.parse_quota_snapshot(args.raw_json)
                payload = snapshot.to_dict()
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "arbitrate":
            payload = DialecticalArbiter.arbitrate(
                proposal=args.proposal,
                objections=args.objections,
                door_type=RiskDoor(args.door),
                round_num=args.round_num,
                max_rounds=args.max_rounds,
            )
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "visual-diff":
            receipt = compare_ppm_files(
                before_path=args.before_path,
                after_path=args.after_path,
                threshold=args.threshold,
            )
            payload = {
                "receipt": receipt.to_dict(),
                "summary": format_visual_receipt(receipt),
            }
            _emit(payload, as_json=as_json)
            return 0 if receipt.passed else 1

        if cmd == "export":
            out_dir = Path(args.output_dir) if args.output_dir else None
            files = export_bundle(registry, args.host_format, output_dir=out_dir)
            payload = {
                "host_format": args.host_format,
                "output_dir": str(out_dir) if out_dir is not None else None,
                "file_count": len(files),
                "files": files,
            }
            _emit(payload, as_json=as_json)
            return 0

        if cmd == "benchmark":
            payload = run_benchmark(
                registry,
                iterations=args.iterations,
                prompt=args.prompt,
            )
            _emit(payload, as_json=as_json)
            return 0

    except (KeyError, ValueError, TypeError, FileNotFoundError, json.JSONDecodeError) as exc:
        err_payload = {"error": str(exc)}
        if as_json:
            sys.stdout.write(json.dumps(err_payload) + "\n")
        else:
            sys.stderr.write(f"Error: {exc}\n")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
