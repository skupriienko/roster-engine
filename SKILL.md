---
name: roster-engine
version: "1.0.0"
description: Deterministic multi-agent roster governance, taxonomy routing, compute/bloat guards, Bernstein wave scheduling, dialectical arbitration, visual diffing, and host-config exporting via CLI, Python SDK, or 12-tool Stdio MCP server.
tags: [multi-agent, orchestration, taxonomy, mcp, governance, rust]
---

# `roster-engine` Agent Skill

Use this skill whenever an agent or orchestrator must compose a multi-agent squad, route prompts to specialist roles/skills, schedule conflict-free parallel waves, enforce compute/context/readiness guards, arbitrate reversible vs. irreversible decisions, verify UI pixel diffs, or export portable host configurations.

---

## Activation Triggers

Invoke `roster-engine` (via MCP tools, `roster-engine --json ...` CLI, or Python SDK) when any of the following apply:

1. **Squad Composition & Routing**: Selecting agents/skills by domain, stage, echelon, model cost tier, or risk door (`roster_compose_squad`, `roster_route`, `roster_group`).
2. **Parallel Wave Planning**: Scheduling concurrent tasks with read/write conflict prevention (Bernstein RAW/WAR/WAW checks) or LOC-weighted package waves (`roster_plan_waves`).
3. **Pre-Stage & Runtime Guarding**:
   - Checking required binaries, scripts, schemas, and URLs before a pipeline stage (`roster_check_readiness`).
   - Downshifting scout/recon tasks to `flash` tier or bounding scout fact sheets (`roster_guard_hook` with `pretooluse`, `scout_model`, `fact_sheet`).
   - Blocking excessive direct reads in the root orchestrator or evaluating provider quota ceilings (`bloat_breaker`, `quota`).
4. **Decision Arbitration**: Evaluating proposals with objections under `READ_ONLY`, `TWO_WAY_DOOR`, or `ONE_WAY_DOOR` policies (`roster_arbitrate`).
5. **UI Visual Gate**: Comparing before/after binary P6 PPM frames against a mismatch threshold (`roster_visual_diff`).
6. **Host Configuration Export**: Generating workspace configs for `antigravity`, `claude_code`, `codex`, `cursor`, or `json_bundle` (`roster_export_host`).

---

## Operational Workflow & Safety Gates

Follow these sequential gates during orchestration:

### Gate 1 — Stage 0 Pre-Flight Readiness
Before dispatching any build or verification wave, validate runtime prerequisites:
- CLI: `roster-engine --json readiness --binary python3 --script scripts/check.py --url https://api.example.com`
- MCP: `roster_check_readiness`
- Halt immediately if `"ready": false` and report missing binaries, missing paths, or malformed URLs.

### Gate 2 — Compute & Context Bloat Protection
Protect orchestrator context windows and model budgets:
- **Scout Downshift**: Route read-only reconnaissance (`scout`, `researcher`, `explorer`, `recon`, `mapper`) to `flash` tier and cap emitted fact sheets at `max_chars=2000`.
- **Root Conductor Bloat Breaker**: Keep root orchestrator direct file reads at `<= 4` (`max_reads=4`). When `allowed=false`, delegate remaining exploration to a read-only scout agent.
- **Quota Ceiling**: Parse provider quota JSON via `ConductorBloatBreaker.parse_quota_snapshot`. When `used_pct >= 80.0`, `recommend_downshift` and `recommend_cross_pool` become `true` — downshift non-critical workers or route independent verification to a cross-pool reviewer (`ModelTier.CROSS_POOL_VERIFIER`).

### Gate 3 — Bernstein-Disjoint Wave Planning
Never launch parallel writers on overlapping resources:
- Specify `reads`, `writes`, and `depends_on` for every task before spawning parallel workers.
- Run `TaxonomyEngine.plan_waves` (or `roster_plan_waves` / `roster-engine waves`).
- Within a single `wave_index`, tasks are guaranteed free of **RAW** (Read-After-Write), **WAR** (Write-After-Read), and **WAW** (Write-After-Write) hazards.
- For repository/package upgrades, use `mode="packages"` to pack targets by LOC weight:
  - `loc >= 2000`: solo wave (`heavy_solo`)
  - `600 <= loc < 2000`: paired wave (`medium_paired`, up to 2 per wave)
  - `loc < 600`: 4-packed wave (`light_quad`, up to 4 per wave)

### Gate 4 — One-Way Door vs. Two-Way Door Arbitration
Classify every proposed mutation with `RiskDoor` and arbitrate via `DialecticalArbiter.arbitrate` (or `roster_arbitrate`):

| Door Classification | Meaning | Arbitration Outcome | Required Action |
| :--- | :--- | :--- | :--- |
| `READ_ONLY` | Inspection, search, static audit; no state mutation | `AUTO_RESOLVED` (unless `round_num > max_rounds` with objections) | Proceed automatically |
| `TWO_WAY_DOOR` | Reversible edit, branch, local refactor, feature flag | `AUTO_RESOLVED` while `round_num <= max_rounds`; `WAITING_HUMAN` if exceeded with unresolved objections | Proceed when auto-resolved; escalate if rounds exhausted |
| `ONE_WAY_DOOR` | Irreversible action: prod deploy, schema drop, credential rotation, public release | Always `WAITING_HUMAN` regardless of objections or round count | **STOP** and request explicit human approval |

### Gate 5 — Visual Gate & Host Export
- For UI changes, capture before/after screenshots without shell interpolation (`visual_diff.run_playwright_pair` or P6 PPM rendering) and verify with `compare_ppm_files` / `roster_visual_diff` (`threshold=0.01`).
- When syncing governance rules across agent hosts, use `export_bundle(registry, host_format, output_dir)` so all generated files stay confined within `output_dir`.

---

## Quick Reference: CLI & MCP Mapping

| Goal | CLI Subcommand (`--json`) | MCP Tool |
| :--- | :--- | :--- |
| Inspect entities | `roster-engine --json list --kind all` | `roster_list` |
| Group by taxonomy | `roster-engine --json group <scheme>` | `roster_group` |
| Route prompt | `roster-engine --json route "<prompt>" --top-k 5` | `roster_route` |
| Mutate registry | `roster-engine --json mutate --action ... --kind ...` | `roster_mutate` |
| Compose squad | `roster-engine --json squad --preset lean_coding_5` | `roster_compose_squad` |
| Plan waves | `roster-engine --json waves --mode tasks ...` | `roster_plan_waves` |
| Readiness check | `roster-engine --json readiness --binary ...` | `roster_check_readiness` |
| Runtime guard | `roster-engine --json hook --guard <mode> ...` | `roster_guard_hook` |
| Arbitrate proposal | `roster-engine --json arbitrate "<proposal>" --door ...` | `roster_arbitrate` |
| Visual diff | `roster-engine --json visual-diff before.ppm after.ppm` | `roster_visual_diff` |
| Export host config | `roster-engine --json export <host_format> --output-dir ...` | `roster_export_host` |
| Benchmark latency | `roster-engine --json benchmark --iterations 100` | `roster_benchmark` |
