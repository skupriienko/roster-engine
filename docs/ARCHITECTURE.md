# roster-engine — Architecture

`roster-engine` (`v1.1.3`) is a zero-dependency Python control plane with an optional Pure Safe Rust worker (`roster-rs`, `#![forbid(unsafe_code)]`, zero Cargo dependencies) for deterministic multi-agent roster governance, 6-scheme BM25 taxonomy routing, Bernstein-disjoint wave planning, runtime bloat/scout/readiness guards, `RiskDoor` dialectical arbitration, visual regression diffing, and multi-host configuration exporting.

## System Topology & Dataflow

```text
+-------------------------------------------------------------------------+
|                    Prompt / Registry JSON / Task List                   |
|        (AgentProfile, SkillSpec, RuleSpec, PackageTarget, Hooks)        |
+------------------------------------+------------------------------------+
                                     |
        +----------------------------+----------------------------+
        |                            |                            |
        v                            v                            v
+------------------+      +---------------------+      +------------------+
|  registry.py     |      |  taxonomy.py        |      |  guards.py       |
|  RosterRegistry  |      |  TaxonomyEngine     |      |  ScoutDownshift  |
|  CRUD & clone    |      |  6 schemes, BM25    |      |  ConductorBloat  |
|  presets.py (7)  |      |  Bernstein waves    |      |  PreStageReady   |
+--------+---------+      +----------+----------+      +--------+---------+
         |                           |                          |
         +-------------+-------------+-------------+------------+
                       |                           |
                       v                           v
            +---------------------+     +----------------------+
            |  arbitration.py     |     |  rust_core/ + rust/  |
            |  DialecticalArbiter |     |  rust/src/lib.rs     |
            |  READ_ONLY /        |     |  #![forbid(unsafe)]  |
            |  TWO_WAY / ONE_WAY  |     |  BM25, waves, SSIM   |
            +----------+----------+     +----------+-----------+
                       |                           |
                       +-------------+-------------+
                                     |
         +---------------------------+---------------------------+
         |                                                       |
         v                                                       v
+------------------+                                  +------------------+
|  visual_diff.py  |                                  |  exporters.py    |
|  RGBA / P6 PPM   |                                  |  export_bundle() |
|  8x8 block SSIM  |                                  |  5 host targets  |
+--------+---------+                                  +--------+---------+
         |                                                       |
         +---------------------------+---------------------------+
                                     |
                                     v
             +-----------------------------------------------+
             |  Surfaces: cli.py (`roster-engine`, 12 cmds)  |
             |            mcp_server.py (12 stdio MCP tools) |
             +-----------------------------------------------+
```

## Module Breakdown

### 1. `src/roster_engine/models.py`, `registry.py`, and `presets.py`
- `models.py` defines typed dataclasses and enums: `AgentProfile`, `SkillSpec`, `RuleSpec`, `PackageTarget`, `Echelon`, `PipelineStage`, `PriorityTier`, `RiskDoor`, and `QuotaSnapshot`.
- `registry.py` implements `RosterRegistry` with CRUD (`register`, `get`, `update`, `remove`), immutable cloning (`clone_with_overrides`), and deterministic JSON persistence.
- `presets.py` stores the default roster and 7 named `SQUAD_PRESETS` (`lean_coding_5`, `autonomous_overnight_goal`, `multi_repo_portfolio_wave`, `ui_frontend_visual_gate`, `deep_research_synthesis`, `security_red_blue_triad`, `venture_prototype_factory`).

### 2. `src/roster_engine/taxonomy.py` — `TaxonomyEngine`
- Implements `group_by(scheme)` across 6 orthogonal views: `echelon`, `domain`, `stage`, `priority_risk`, `package_topology` (`heavy_solo >=2000`, `medium_paired 600..1999`, `light_quad <600`), and `combinator_presets`.
- Implements deterministic lexical BM25 (`k1=1.5, b=0.75`) routing via `route(prompt, top_k)`.
- Implements `plan_waves(tasks)` enforcing Bernstein non-overlap (no RAW/WAR/WAW hazards within the same parallel wave) and LOC-weighted package packing.

### 3. `src/roster_engine/guards.py` — Compute, Bloat & Readiness Guards
- `ScoutDownshiftGuard`: Downshifts scout/recon dispatches to the `flash` model tier, bounds fact sheets (`max_chars=2000`), and evaluates `PreToolUse` hook payloads.
- `ConductorBloatBreaker`: Blocks excessive direct file reads in root orchestrators (`max_reads=4`) and parses provider quota JSON into `QuotaSnapshot` downshift signals (`used_pct >= 80.0`).
- `PreStageReadinessGate`: Verifies required binaries (`shutil.which`), local scripts/schemas, and HTTP(S) URLs before stage execution.

### 4. `src/roster_engine/arbitration.py` — `DialecticalArbiter`
- Evaluates proposals against objections under three reversibility policies: `READ_ONLY`, `TWO_WAY_DOOR`, and `ONE_WAY_DOOR`.
- Enforces bounded round escalation, returning `AUTO_RESOLVED` for reversible trade-offs and `WAITING_HUMAN` for irreversible (`ONE_WAY_DOOR`) actions.

### 5. `src/roster_engine/visual_diff.py` — Pure-Stdlib Visual Regression Diffing
- Compares raw RGBA buffers and binary P6 PPM images with bounded `VisualDiffReceipt` summaries (`<= 1500` chars).
- Supports shell-free Playwright capture (`run_playwright_pair`) without requiring Pillow or OpenCV.

### 6. `src/roster_engine/exporters.py` — Multi-Host Config Exporting
- Generates deterministic configuration bundles via `export_bundle(registry, host)` for 5 host targets: `antigravity`, `claude_code`, `codex`, `cursor`, and `json_bundle`.
- Enforces path-traversal confinement on output directories.

### 7. `rust/src/lib.rs`, `rust/src/main.rs`, and `src/roster_engine/rust_core/`
- Zero-external-crate `#![forbid(unsafe_code)]` Rust worker (`roster-rs`) accelerating BM25 route scoring, Bernstein-disjoint wave conflict checking, and `8x8` block-SSIM RGBA diffing.
- Falls back cleanly to pure Python when the compiled binary is absent.

### 8. `src/roster_engine/cli.py` and `src/roster_engine/mcp_server.py`
- `cli.py`: 12 subcommands (`list`, `group`, `route`, `mutate`, `squad`, `waves`, `readiness`, `hook`, `arbitrate`, `visual-diff`, `export`, `benchmark`, plus `mcp`), all supporting `--json`.
- `mcp_server.py`: Zero-dependency line-delimited JSON-RPC 2.0 stdio MCP server supporting protocol versions `2025-11-25`, `2025-06-18`, `2025-03-26`, and `2024-11-05` with 12 tools.

## CLI & Guard Hook Surface

| Subcommand | Purpose | Key Flag / Output |
| :--- | :--- | :--- |
| `list` / `group` | Inspect roster and 6 taxonomy schemes | `--kind agents`, `echelon`, `--json` |
| `route` | Rank top-K agents/skills via BM25 | `--top-k 3`, `--json` |
| `mutate` | CRUD on custom JSON registry | `--action register|get|update|remove` |
| `squad` | Compose from 7 presets or combinators | `--preset lean_coding_5`, `--tag-mode` |
| `waves` | Bernstein task waves or LOC package waves | `--mode tasks|packages`, `--max-parallel` |
| `readiness` | Verify binaries, scripts, schemas, URLs | `--binary`, `--url`, `--json` |
| `hook` | Evaluate scout, bloat, quota, pretooluse guards | `--guard scout_model|bloat_breaker|quota` |
| `arbitrate` | Enforce `READ_ONLY`/`TWO_WAY_DOOR`/`ONE_WAY_DOOR` | `--door ONE_WAY_DOOR`, `--objection` |
| `visual-diff` | Compare RGBA / P6 PPM frames | `--threshold 0.01`, `VisualDiffReceipt` |
| `export` | Render 5 host config bundles | `claude_code|cursor|codex|antigravity` |
| `benchmark` | Measure in-process latency | `--iterations 200`, `--json` |
| `mcp` | Serve 12 stdio JSON-RPC 2.0 MCP tools | `2025-11-25`..`2024-11-05` |

## Failure Modes & Effects Analysis (AIAG-VDA FMEA)

| ID | Failure Mode | Potential Effect | Severity (1-10) | Mitigation |
| :--- | :--- | :--- | :---: | :--- |
| **FM-01** | Two parallel subagents write same file | Lost edits / merge corruption (WAW) | 9 | `TaxonomyEngine.plan_waves` enforces Bernstein disjointness |
| **FM-02** | Scout agent burns frontier tokens | Runaway API spend | 7 | `ScoutDownshiftGuard` forces `flash` tier + 2,000-char cap |
| **FM-03** | Root orchestrator reads too many files | Context window exhaustion | 8 | `ConductorBloatBreaker` blocks past `max_reads=4` |
| **FM-04** | Irreversible action auto-executed | Production data loss | 10 | `DialecticalArbiter` escalates `ONE_WAY_DOOR` to `WAITING_HUMAN` |
| **FM-05** | Missing CLI binary discovered mid-stage | Partial failed wave | 6 | `PreStageReadinessGate` verifies binaries & schemas upfront |
| **FM-06** | Path traversal in host bundle export | Arbitrary file overwrite | 9 | `exporters.py` confines all writes inside `output_dir` |
| **FM-07** | Quota exhaustion during long run | Rate-limit stalls | 7 | `QuotaSnapshot` triggers downshift at `used_pct >= 80.0` |
| **FM-08** | Rust worker missing in container | Runtime failure | 4 | Pure-Python fallback matches Rust semantics identically |

## Related Documentation

- [README.md](../README.md) — Overview, 6 taxonomy schemes, Quickstart, and 12 MCP tools
- [spec.md](spec.md) — Normative technical specification
- [COMPETITIVE_RESEARCH.md](COMPETITIVE_RESEARCH.md) — Ecosystem research, competitor profiles, and primary citations
