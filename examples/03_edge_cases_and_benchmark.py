"""Edge cases, MCP JSON-RPC 2.0 dispatch, and in-process latency benchmarks."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from roster_engine import (
    AgentProfile,
    DialecticalArbiter,
    Echelon,
    RiskDoor,
    ScoutDownshiftGuard,
    TaxonomyEngine,
    build_default_registry,
    diff_rgba_buffers,
    export_bundle,
    format_visual_receipt,
)
from roster_engine.mcp_server import handle_jsonrpc_message, run_benchmark


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _call_mcp(method: str, params: dict[str, Any], req_id: int = 1) -> dict[str, Any]:
    response = handle_jsonrpc_message(
        {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
    )
    _require(response is not None and "result" in response, f"Unexpected MCP response for {method}")
    assert_result = response["result"] if response is not None else {}
    return dict(assert_result)


def main() -> None:
    """Exercise edge cases, path-traversal protection, MCP tool calls, and latency benchmarks."""
    registry = build_default_registry()
    engine = TaxonomyEngine(registry)

    # 1. Edge case: Empty/punctuation-only prompt returns 0.0 scores without division by zero
    empty_matches = engine.route("!!! ??? ---", top_k=2)
    print("Empty-token BM25 matches:", json.dumps(empty_matches, sort_keys=True))
    _require(
        len(empty_matches) == 2 and all(item["score"] == 0.0 for item in empty_matches),
        "Expected deterministic zero-score fallback for empty prompt tokens",
    )

    # 2. Edge case: Dependency cycle in plan_waves breaks cleanly without hanging
    cyclic_tasks = [
        {"id": "node_a", "reads": ["a.py"], "writes": ["a_out.py"], "depends_on": ["node_b"]},
        {"id": "node_b", "reads": ["b.py"], "writes": ["b_out.py"], "depends_on": ["node_a"]},
    ]
    cyclic_waves = engine.plan_waves(cyclic_tasks, max_depth=2, max_parallel_per_wave=2)
    print("Cycle-broken waves:", [(n.wave_index, n.id) for n in cyclic_waves])
    _require(len(cyclic_waves) == 2, "Expected cycle breaker to schedule all nodes")

    # 3. Edge case: Exceeding max_rounds with unresolved objections triggers WAITING_HUMAN
    escalated = DialecticalArbiter.arbitrate(
        proposal="Enable experimental cache layer",
        objections=["Memory ceiling unverified"],
        door_type=RiskDoor.TWO_WAY_DOOR,
        round_num=3,
        max_rounds=2,
    )
    print("Escalated arbitration:", escalated["status"])
    _require(escalated["status"] == "WAITING_HUMAN", "Expected round-limit escalation")

    # 4. Edge case: Over-budget scout fact sheet gets truncated deterministically
    oversized_sheet = ScoutDownshiftGuard.validate_fact_sheet("x" * 120, max_chars=50)
    _require(
        not oversized_sheet["valid"] and len(str(oversized_sheet["truncated_text"])) == 50,
        "Expected fact sheet truncation to max_chars",
    )

    # 5. Edge case: RGBA visual diff failure when mismatch exceeds threshold
    before = bytes([10, 20, 30, 255] * 4)
    after = bytes([10, 20, 30, 255] * 2 + [255, 0, 0, 255] * 2)
    diff_receipt = diff_rgba_buffers(before, after, width=2, height=2, threshold=0.10)
    print("Visual diff failure:", format_visual_receipt(diff_receipt))
    _require(not diff_receipt.passed and diff_receipt.diff_pixels == 2, "Expected 50% diff failure")

    # 6. Edge case: Exporter rejects path-traversal agent IDs
    malicious_reg = registry.clone_with_overrides(
        agents=[
            AgentProfile(
                id="../../escape",
                name="Traversal Test",
                echelon=Echelon.SCOUT_RESEARCHER,
                role="Should fail path confinement",
            )
        ]
    )
    with tempfile.TemporaryDirectory() as tmp_dir_str:
        rejected = False
        try:
            export_bundle(malicious_reg, "antigravity", output_dir=Path(tmp_dir_str))
        except ValueError:
            rejected = True
        _require(rejected, "Expected ValueError when exporting traversal ID")
        print("Path traversal guard verified.")

    # 7. In-process 12-tool MCP JSON-RPC 2.0 handshake and tool execution
    init_res = _call_mcp("initialize", {"protocolVersion": "2025-11-25"}, req_id=1)
    tools_res = _call_mcp("tools/list", {}, req_id=2)
    squad_res = _call_mcp(
        "tools/call",
        {"name": "roster_compose_squad", "arguments": {"preset": "lean_coding_5"}},
        req_id=3,
    )
    print(
        "MCP negotiated:",
        init_res["protocolVersion"],
        "tools:",
        len(tools_res["tools"]),
        "squad agents:",
        len(squad_res["structuredContent"]["agents"]),
    )
    _require(len(tools_res["tools"]) == 12, "Expected 12 MCP tools")

    # 8. In-process latency benchmark
    bench = run_benchmark(registry, iterations=50, prompt="security audit python")
    print("Benchmark (50 iterations):", json.dumps(bench, sort_keys=True))
    _require(float(bench["ops_per_sec"]) > 0.0, "Expected positive ops_per_sec")


if __name__ == "__main__":
    main()
