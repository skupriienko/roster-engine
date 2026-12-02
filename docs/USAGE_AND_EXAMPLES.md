# Usage and Examples Guide

This guide covers the **Python SDK**, **CLI (`roster-engine`)**, and **12-Tool Stdio MCP Server** provided by `roster-engine`.

---

## 1. Python SDK Reference

All public symbols are re-exported from `roster_engine`:

```python
from roster_engine import (
    AgentProfile,
    ConductorBloatBreaker,
    DialecticalArbiter,
    Echelon,
    ModelTier,
    PackageTarget,
    PipelineStage,
    PreStageReadinessGate,
    PriorityTier,
    QuotaSnapshot,
    ReadinessManifest,
    RiskDoor,
    RosterRegistry,
    RuleSpec,
    SQUAD_PRESETS,
    ScoutDownshiftGuard,
    ScoutFactSheet,
    SkillSpec,
    TaxonomyEngine,
    UNIVERSAL_DOMAINS,
    VisualDiffReceipt,
    WaveNode,
    build_default_registry,
    compare_ppm_files,
    diff_rgba_buffers,
    export_bundle,
    format_visual_receipt,
    run_playwright_pair,
)
```

### 1.1 Registry & Cloning

```python
from roster_engine import (
    AgentProfile,
    Echelon,
    ModelTier,
    PipelineStage,
    PriorityTier,
    RiskDoor,
    build_default_registry,
)

reg = build_default_registry()
print(len(reg.list_agents()), len(reg.list_skills()), len(reg.list_rules()), len(reg.list_packages()))

custom_scout = AgentProfile(
    id="scout-rust-audit",
    name="Rust Safety Scout",
    echelon=Echelon.SCOUT_RESEARCHER,
    role="Read-only Rust unsafe-block and Cargo.lock auditor",
    model_tier=ModelTier.FLASH,
    domains=("security_supply_chain",),
    stages=(PipelineStage.STAGE_0_PREP, PipelineStage.STAGE_1_RECON),
    risk_door=RiskDoor.READ_ONLY,
    priority=PriorityTier.P0_CRITICAL,
    tags=("rust", "security", "recon"),
    tools=("read_file", "search"),
    max_parallel=4,
)

# Clone without mutating the default registry
custom_reg = reg.clone_with_overrides(
    agents=[custom_scout],
    remove_ids={"packages": ["pkg-rag-indexer"]},
)
custom_reg.save("/tmp/custom_roster.json")
reloaded = custom_reg.load("/tmp/custom_roster.json")
```

### 1.2 Six Taxonomy Schemes & Combinator Selection

```python
from roster_engine import ModelTier, PipelineStage, RiskDoor, TaxonomyEngine, build_default_registry

engine = TaxonomyEngine(build_default_registry())

# Group by any of the 6 VALID_SCHEMES:
# ("echelon", "domain", "stage", "priority_risk", "package_topology", "combinator_presets")
by_echelon = engine.group_by("echelon")
by_topology = engine.group_by("package_topology")

# Combinator filtering (set intersection / union / exclusion)
selected = engine.select(
    domains=["software_engineering", "security_supply_chain"],
    stages=[PipelineStage.STAGE_1_RECON, PipelineStage.STAGE_3_EXECUTE],
    max_cost_tier=ModelTier.STANDARD,
    door=RiskDoor.TWO_WAY_DOOR,
    tags=["typing", "security"],
    exclude_tags=["deprecated"],
    tag_mode="union",
)
```

### 1.3 Routing & Wave Planning

```python
# BM25 prompt routing
top_routes = engine.route("adversarial cross-pool security code review", top_k=3)

# Bernstein-disjoint task waves (no RAW/WAR/WAW conflicts within a wave)
wave_nodes = engine.plan_waves(
    [
        {"id": "read_schema", "reads": ["schema.sql"], "writes": ["out/schema.json"], "depends_on": []},
        {"id": "read_routes", "reads": ["routes.py"], "writes": ["out/routes.json"], "depends_on": []},
        {
            "id": "gen_client",
            "reads": ["out/schema.json", "out/routes.json"],
            "writes": ["client.py"],
            "depends_on": ["read_schema", "read_routes"],
        },
    ],
    max_depth=2,
    max_parallel_per_wave=4,
)

# LOC-weighted package wave packing
pkg_waves = engine.pack_package_waves(max_per_wave=4)
```

### 1.4 Guards & Readiness

```python
from roster_engine import (
    ConductorBloatBreaker,
    PreStageReadinessGate,
    ReadinessManifest,
    ScoutDownshiftGuard,
)

# 1. Pre-stage readiness check
readiness = PreStageReadinessGate.verify_manifest(
    ReadinessManifest(
        binaries=("python3",),
        scripts=("examples/01_quickstart.py",),
        urls=("https://example.com",),
    )
)

# 2. Scout downshift & PreToolUse hook evaluation
hook_verdict = ScoutDownshiftGuard.evaluate_pretooluse_hook(
    {
        "tool_input": {
            "TypeName": "researcher",
            "Model": "deep_pro",
            "Prompt": "Read-only survey of module dependencies",
            "file_count": 24,
        }
    }
)
# -> {"decision": "allow", "overwrite": {"Model": "flash"}}

# 3. Fact-sheet budget validation
sheet_check = ScoutDownshiftGuard.validate_fact_sheet("Summary text...", max_chars=2000)

# 4. Conductor bloat breaker & quota parsing
bloat_check = ConductorBloatBreaker.check_root_action("read_file", direct_reads=5, is_root=True, max_reads=4)
quota = ConductorBloatBreaker.parse_quota_snapshot(
    '{"provider": "anthropic", "model": "sonnet", "used": 850, "limit": 1000}'
)
```

### 1.5 Dialectical Arbitration, Visual Diff & Host Exporters

```python
from pathlib import Path
from roster_engine import (
    DialecticalArbiter,
    RiskDoor,
    build_default_registry,
    diff_rgba_buffers,
    export_bundle,
    format_visual_receipt,
)

# Dialectical arbitration
res_reversible = DialecticalArbiter.arbitrate(
    proposal="Refactor parser helper",
    objections=["Verify edge cases with unit test"],
    door_type=RiskDoor.TWO_WAY_DOOR,
    round_num=1,
    max_rounds=2,
)
# -> status == "AUTO_RESOLVED"

res_irreversible = DialecticalArbiter.arbitrate(
    proposal="Delete production database snapshot",
    objections=[],
    door_type=RiskDoor.ONE_WAY_DOOR,
)
# -> status == "WAITING_HUMAN"

# Pixel diffing (2x2 RGBA frames, 1 changed pixel -> 25% diff > 1% threshold)
before = bytes([10, 20, 30, 255] * 4)
after = bytes([10, 20, 30, 255] * 3 + [200, 20, 30, 255])
receipt = diff_rgba_buffers(before, after, width=2, height=2, threshold=0.01)
print(format_visual_receipt(receipt))

# Host config export
files = export_bundle(build_default_registry(), "cursor", output_dir=Path("/tmp/cursor-export"))
```

---

## 2. CLI Reference (`roster-engine`)

Global flags can appear before or after the subcommand:
- `--json`: Emit structured JSON to `stdout`.
- `--registry <path>`: Load (and for `mutate`, save) a custom JSON registry file instead of the built-in default registry.

### Subcommands

| Subcommand | Key Arguments | Exit Codes |
| :--- | :--- | :--- |
| `list` | `--kind {all,agents,skills,rules,packages}` | `0` |
| `group` | `<scheme>` (`echelon`, `domain`, `stage`, `priority_risk`, `package_topology`, `combinator_presets`) | `0`, `1` on error |
| `route` | `<prompt> [--top-k N]` | `0` |
| `mutate` | `--action {register,update,remove,get} --kind {agent,skill,rule,package} [--id ID] [--item-json JSON] [--changes-json JSON]` | `0`, `1` on missing/duplicate |
| `squad` | `[--preset NAME] [--domain D ...] [--stage S ...] [--echelon E ...] [--max-cost-tier T] [--door D] [--tag T ...] [--exclude-tag T ...] [--tag-mode {intersection,union}]` | `0`, `1` on error |
| `waves` | `[--mode {tasks,packages}] [--tasks-json JSON \| --tasks-file PATH] [--max-depth N] [--max-parallel N]` | `0`, `1` on invalid input |
| `readiness` | `[--binary B ...] [--script S ...] [--schema S ...] [--url U ...]` | `0` if `ready`, `1` if missing/invalid |
| `hook` | `--guard {pretooluse,scout_model,fact_sheet,bloat_breaker,quota} ...` | `0`, `1` on invalid JSON |
| `arbitrate` | `<proposal> [--objection TEXT ...] [--door {READ_ONLY,TWO_WAY_DOOR,ONE_WAY_DOOR}] [--round N] [--max-rounds N]` | `0` |
| `visual-diff` | `<before_path> <after_path> [--threshold FLOAT]` | `0` if passed, `1` if failed/error |
| `export` | `<host_format> [--output-dir DIR]` (`antigravity`, `claude_code`, `codex`, `cursor`, `json_bundle`) | `0`, `1` on error |
| `benchmark` | `[--iterations N] [--prompt TEXT]` | `0` |
| `mcp` | Runs line-delimited JSON-RPC 2.0 MCP server on `stdin`/`stdout` | `0` |

---

## 3. MCP Server Protocol & Tools

`roster-engine mcp` implements JSON-RPC 2.0 over stdio:

1. **Lifecycle**:
   - `initialize` → negotiates `protocolVersion` (`2025-11-25` default), returns `capabilities: {"tools": {"listChanged": false}}` and `serverInfo: {"name": "roster-engine", "version": "1.0.0"}`.
   - `notifications/initialized` → accepted with no response (standard JSON-RPC notification).
   - `ping` → `{}`.
2. **Discovery & Execution**:
   - `tools/list` → returns all 12 `TOOL_DEFINITIONS`.
   - `tools/call` → returns both `content` (`text` JSON) and `structuredContent` (`dict`), with `isError: true` on validation/lookup errors.

### Testing MCP Manually via Pipe

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"roster_arbitrate","arguments":{"proposal":"Enable cache","door_type":"TWO_WAY_DOOR"}}}' \
  | roster-engine mcp
```

---

## 4. Optional Pure-Rust Worker

`roster_engine.rust_core` discovers `roster-rs` via:
1. `ROSTER_RS_BIN` environment variable
2. `rust/target/release/roster-rs` or `rust/target/debug/roster-rs`
3. `roster-rs` on `PATH`

If no binary is found—or if any pipe/framing failure occurs—`rust_core` transparently falls back to `roster_engine.rust_core.fallback` (`score_routes_py`, `plan_waves_py`, `diff_rgba_py`).
