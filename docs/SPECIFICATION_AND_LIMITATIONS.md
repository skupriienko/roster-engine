# Specification and Limitations

**Scope:** Normative specification for `roster-engine v1.0.0` covering the typed data model, six taxonomy schemes, Okapi BM25 routing, LOC-weighted packing, Bernstein-disjoint wave scheduling, runtime/readiness/arbitration guards, Pure Safe Rust worker framing, 12-tool Stdio MCP contract, and fundamental limitations.

---

## 1. Formal Data Model & 6 Taxonomy Grouping Schemes

All domain entities in `roster_engine.models` are immutable `@dataclass(frozen=True, slots=True)` records backed by `str` enums (`Echelon`, `PipelineStage`, `RiskDoor`, `PriorityTier`, `ModelTier`) with symmetric `to_dict()` / `from_dict()` serialization:

- **`AgentProfile`**: `id`, `name`, `echelon`, `role`, `model_tier`, `domains`, `stages`, `risk_door`, `priority`, `tags`, `description`, `tools`, `max_parallel`, `metadata`.
- **`SkillSpec`**: `id`, `name`, `domain`, `description`, `stages`, `tags`, `triggers`, `required_tools`, `metadata`.
- **`RuleSpec`**: `id`, `title`, `domain`, `risk_door`, `priority`, `description`, `stages`, `tags`, `enforced`, `metadata`.
- **`PackageTarget`**: `id`, `name`, `path`, `loc`, `domain`, `priority`, `risk_door`, `dependencies`, `tags`, `metadata`.
- **Supporting records**: `ReadinessManifest`, `QuotaSnapshot`, `ScoutFactSheet`, `WaveNode`, `VisualDiffReceipt`.

`RosterRegistry` isolates mutations from the default catalog via `clone_with_overrides(...)` (powered by `dataclasses.replace`) and persists deterministic JSON (`indent=2, sort_keys=True`).

`TaxonomyEngine.group_by(scheme)` partitions the active registry under six orthogonal schemes (`TaxonomyEngine.VALID_SCHEMES`):

| Scheme | Grouped Entities | Bucket / Key Structure |
| :--- | :--- | :--- |
| `echelon` | `AgentProfile` | `Echelon` values (`conductor` .. `quartermaster`) |
| `domain` | `AgentProfile`, `SkillSpec`, `RuleSpec` | Domain identifiers (`UNIVERSAL_DOMAINS` + custom domains; fallback `"general"`) |
| `stage` | `AgentProfile`, `SkillSpec`, `RuleSpec` | `PipelineStage` (`stage_0_prep` .. `stage_5_arbitrate_attest`) |
| `priority_risk` | `AgentProfile`, `RuleSpec`, `PackageTarget` | Composite `<PriorityTier>:<RiskDoor>` keys |
| `package_topology` | `PackageTarget` | `heavy_solo` (`loc >= 2000`), `medium_paired` (`600 <= loc < 2000`), `light_quad` (`loc < 600`) |
| `combinator_presets` | `SQUAD_PRESETS` | 7 named pre-tuned squad definitions |

`TaxonomyEngine.select(...)` composes squads using set intersection/union over `tags`, set difference over `exclude_tags`, and upper-bound cost filtering (`max_cost_tier`).

---

## 2. Lexical BM25 Routing, LOC-Weighted Packing & Bernstein Wave Invariants

### Lexical BM25 Routing (`TaxonomyEngine.route`)
- Tokenizes ASCII alphanumeric/underscore spans (`[a-z0-9_]+`, lowercased) across agent/skill metadata fields.
- Scores candidates with Okapi BM25 (`k1 = 1.5`, `b = 0.75`, smoothed IDF `ln((N - n_q + 0.5) / (n_q + 0.5) + 1.0)`), breaking ties deterministically by lexicographical `id`.
- Returns empty list for `top_k < 1` and deterministic `score = 0.0` for queries with zero alphanumeric tokens.

### LOC-Weighted Package Packing (`TaxonomyEngine.pack_package_waves`)
- Requires `max_per_wave >= 1`; sorts each bucket by `(-loc, id)`.
- Emits solo waves for `loc >= 2000`, paired waves (`min(2, max_per_wave)`) for `600 <= loc < 2000`, and quad waves (`min(4, max_per_wave)`) for `loc < 600`.

### Bernstein-Disjoint Wave Scheduling (`TaxonomyEngine.plan_waves`)
For any two distinct tasks $T_i$ and $T_j$ assigned to the same `wave_index` with read sets $R_i, R_j$ and write sets $W_i, W_j$:

- **RAW invariant**: $R_i \cap W_j = \emptyset$
- **WAR invariant**: $W_i \cap R_j = \emptyset$
- **WAW invariant**: $W_i \cap W_j = \emptyset$
- **Topological invariant**: Every dependency $d \in \text{depends\_on}(T_i)$ is scheduled in a strictly earlier wave (`wave(d) < wave(T_i)`).
- **Bounded concurrency**: Each wave contains at most `max_parallel_per_wave` tasks (validated `>= 1`, `max_depth >= 1`).

---

## 3. Runtime Guards & RiskDoor Arbitration State Machine

### `ScoutDownshiftGuard`
- `enforce_scout_model`: Classifies tasks matching scout role tokens (`scout`, `research`, `researcher`, `explorer`, `recon`, `scout_researcher`, `mapper`) or read-only recon intent tokens and rewrites non-flash models to `"flash"`.
- `validate_fact_sheet`: Enforces `len(text) <= max_chars` (default `2000`), truncating excess output to `text[:max_chars]`.
- `evaluate_pretooluse_hook`: Inspects `tool_input` (or root payload) and emits `{"decision": "allow", "overwrite": {"Model": "flash"}}` when downshifted.

### `ConductorBloatBreaker`
- `check_root_action`: Blocks (`allowed: False`, `action: "block"`) when `is_root=True` and `direct_reads > max_reads` (default `4`).
- `parse_quota_snapshot`: Parses provider JSON (root object, `{"usage": ...}`, `{"quotas": [...]}`, or list), clamps `used_pct` and `remaining_pct` to `[0.0, 100.0]`, and sets `recommend_downshift = True` and `recommend_cross_pool = True` whenever `used_pct >= 80.0`.

### `PreStageReadinessGate`
- `verify_manifest`: Validates `binaries` via `shutil.which`, `scripts` and `schemas` via `Path.exists()`, and `urls` via `urllib.parse.urlparse` (`scheme` and `netloc` required).

### `DialecticalArbiter`
State transitions for `arbitrate(proposal, objections, door_type, round_num=1, max_rounds=1)`:

| `door_type` | `cleaned_objections` | `round_num <= max_rounds` | Terminal Status |
| :--- | :--- | :--- | :--- |
| `ONE_WAY_DOOR` | Any | Any | `WAITING_HUMAN` |
| `TWO_WAY_DOOR` / `READ_ONLY` | Empty (`[]`) | Any | `AUTO_RESOLVED` |
| `TWO_WAY_DOOR` / `READ_ONLY` | Non-empty | `True` | `AUTO_RESOLVED` |
| `TWO_WAY_DOOR` / `READ_ONLY` | Non-empty | `False` | `WAITING_HUMAN` |

---

## 4. Pure Safe Rust Worker Wire Protocol & 12-Tool Stdio MCP Contract

### Pure Safe Rust Worker (`roster-rs --worker`)
- Implemented in `rust/src/main.rs` and `rust/src/lib.rs` with `#![forbid(unsafe_code)]` and zero external Cargo crates.
- **Wire framing**: `RustWorkerClient` (`src/roster_engine/rust_core/worker.py`) communicates over OS `stdin`/`stdout` pipes (`shell=False`) using ASCII decimal byte-length framing: `<byte_len>\n<utf8_json_payload>`.
- **Operations**: `score_routes`, `plan_waves`, and `diff_rgba` (computing mismatch ratio, mean absolute delta, changed bounding box, and `8x8` luminance block SSIM).
- **Fallback**: If the `roster-rs` binary is absent or fails framing/parity, `roster_engine.rust_core.fallback` executes pure-Python equivalents (`score_routes_py`, `plan_waves_py`, `diff_rgba_py`).

### 12-Tool Stdio MCP Server (`roster_engine.mcp_server`)
- **Transport**: Line-delimited JSON-RPC 2.0 over `stdin`/`stdout`.
- **Protocol versions**: `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`.
- **Methods**: `initialize`, `ping`, `tools/list`, `tools/call`, and silent handling for `notifications/*`.
- **Tools (12)**: `roster_list`, `roster_group`, `roster_route`, `roster_mutate`, `roster_compose_squad`, `roster_plan_waves`, `roster_check_readiness`, `roster_guard_hook`, `roster_arbitrate`, `roster_visual_diff`, `roster_export_host`, `roster_benchmark`.
- **Host export confinement**: `export_bundle` validates every relative file path against `output_dir.resolve()` to prevent CWE-22 path traversal across all 5 formats (`antigravity`, `claude_code`, `codex`, `cursor`, `json_bundle`).

---

## 5. Fundamental Limitations (When NOT to Use)

1. **Single-Process Control Plane**: `roster-engine` provides deterministic scheduling and governance metadata, not distributed locks, heartbeats, or container orchestration.
2. **Lexical BM25 vs. Semantic Embeddings**: `TaxonomyEngine.route` matches explicit lexical tokens; it does not capture unindexed semantic paraphrases without an external embedding layer.
3. **Uncompressed Visual Formats Only**: `visual_diff` supports raw RGBA byte buffers and binary P6 PPM (`maxval` in `1..255`). Encoded formats (`PNG`, `JPEG`, `WebP`) require external conversion (e.g., Playwright or ImageMagick) first.
4. **Local JSON Persistence**: `RosterRegistry` stores state in local JSON files (`save`/`load`) without multi-writer ACID transactions.
5. **Cycle Resolution Trade-off**: In `_python_plan_waves`, circular `depends_on` references are deterministically broken by forcing `remaining[0]` into the current wave, whereas `plan_waves_rust` / `plan_waves_py` reports `parallel_safe: false` and explicit `conflicts`.
6. **ASCII Decimal Worker Framing**: `roster-rs --worker` expects well-formed UTF-8 JSON payloads preceded by a decimal byte-length line without a fixed binary frame cap.
