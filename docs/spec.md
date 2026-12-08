# Technical Specification (`roster-engine v1.1.1`)

**Scope:** Normative specification for `RosterRegistry`, 6-scheme `TaxonomyEngine` (Okapi BM25 routing, set combinators, Bernstein-disjoint wave planning), compute/bloat/readiness guards, `DialecticalArbiter`, `visual_diff`, 5 host exporters, 13-subcommand CLI, 12-tool JSON-RPC 2.0 MCP server, and pure-safe-Rust worker (`roster-rs`).

---

## 1. Registry & Taxonomy (`registry.py`, `taxonomy.py`, `presets.py`)

`RosterRegistry` provides typed CRUD (`register_*`, `get_*`, `update_*`, `remove_*`, `list_*`) for `AgentProfile`, `SkillSpec`, `RuleSpec`, and `PackageTarget` with immutable cloning and deterministic JSON persistence.

`TaxonomyEngine` organizes entities across 6 orthogonal schemes (`echelon`, `domain`, `stage`, `priority_risk`, `package_topology`, `combinator_presets`), ranks routes via Okapi BM25 (`k1=1.5`, `b=0.75`), packs packages by LOC (`>=2000` solo, `600..1999` paired, `<600` 4-packed), and schedules Bernstein-disjoint waves (`plan_waves`).

---

## 2. Guards & Arbitration (`guards.py`, `arbitration.py`)

- `ScoutDownshiftGuard`: Downshifts scout/recon dispatches to `flash` tier and bounds fact sheets (`max_chars=2000`).
- `ConductorBloatBreaker`: Limits root orchestrator direct reads (`max_reads=4`) and parses provider quota JSON (`used_pct >= 80.0`).
- `PreStageReadinessGate`: Verifies required binaries, local scripts/schemas, and HTTP(S) URLs before stage execution.
- `DialecticalArbiter`: Enforces `READ_ONLY`, `TWO_WAY_DOOR`, and `ONE_WAY_DOOR` reversibility gates (`AUTO_RESOLVED` vs `WAITING_HUMAN`).

---

## 3. Pure-Safe-Rust Worker & Visual Diff (`rust/src/lib.rs`, `visual_diff.py`)

`roster-rs` (`#![forbid(unsafe_code)]`, zero Cargo dependencies) accelerates `score_routes`, `plan_waves`, and `diff_rgba` (`8x8` block SSIM + bounding box), backed by pure-Python fallbacks (`roster_engine.rust_core.fallback`). `visual_diff` supports RGBA buffers, binary P6 PPM files, and shell-free Playwright capture (`run_playwright_pair`).

---

## 4. Exporters, CLI & 12-Tool MCP Server (`exporters.py`, `cli.py`, `mcp_server.py`)

`export_bundle()` renders host configs for `antigravity`, `claude_code`, `codex`, `cursor`, and `json_bundle` with path-traversal confinement. `roster-engine mcp` exposes 12 tools over stdio JSON-RPC 2.0 (`roster_list`, `roster_group`, `roster_route`, `roster_mutate`, `roster_compose_squad`, `roster_plan_waves`, `roster_check_readiness`, `roster_guard_hook`, `roster_arbitrate`, `roster_visual_diff`, `roster_export_host`, `roster_benchmark`).

---

## 5. Fundamental Limitations

- Single-process deterministic governance engine; not a distributed job scheduler.
- Lexical BM25 routing over registered metadata; pair with embeddings for deep semantic paraphrase matching.
- Pure-stdlib `visual_diff` supports raw RGBA and P6 PPM; raster PNG/JPEG decoding requires external conversion.
