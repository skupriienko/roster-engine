# `roster-engine` Examples

Standalone runnable Python scripts demonstrating the `roster-engine` SDK, guards, arbitration, visual diffing, host exporters, and MCP JSON-RPC dispatch.

## Running Examples

From the repository root:

```bash
PYTHONPATH=src python3 examples/01_quickstart.py
PYTHONPATH=src python3 examples/02_real_world_pipeline.py
PYTHONPATH=src python3 examples/03_edge_cases_and_benchmark.py
```

## Example Index

| Script | What It Demonstrates |
| :--- | :--- |
| `01_quickstart.py` | Default registry inspection, all 6 taxonomy grouping schemes, squad composition (`select`), BM25 prompt routing, and Bernstein-disjoint wave planning. |
| `02_real_world_pipeline.py` | End-to-end multi-stage delivery workflow: Stage 0 `PreStageReadinessGate`, `ScoutDownshiftGuard` (`pretooluse` & fact-sheet capping), `ConductorBloatBreaker` + quota parsing, LOC-weighted package wave packing, `DialecticalArbiter` (`TWO_WAY_DOOR` vs `ONE_WAY_DOOR`), binary P6 PPM `compare_ppm_files`, and multi-host bundle export (`antigravity`, `claude_code`, `codex`, `cursor`, `json_bundle`). |
| `03_edge_cases_and_benchmark.py` | Boundary conditions (empty BM25 queries, dependency cycles, arbitration round-limit escalation, `VisualDiffReceipt` failure threshold, exporter path-traversal rejection), in-process MCP JSON-RPC 2.0 `handle_jsonrpc_message` calls, and `run_benchmark` latency reporting. |
