# Architecture and Engineering Rationale

> **Profile:** `software-engineering` | **Proposal Type:** `architecture` | **Door:** `Two-Way Door (Reversible)`

This document explains the design of **`roster-engine`** from first principles, moving from computer science, operating system, and wire-protocol fundamentals down to stdlib implementation details and concrete SDK edge cases.

---

## Decision 1: Dependency-Free Python Core, Pure-Rust Worker & Deterministic Roster Governance

### 1. CS / OS / Protocol Fundamentals

Multi-agent orchestration is a **deterministic scheduling, information retrieval, and access-control problem** operating across process and context boundaries:

- **Bernstein Concurrency Conditions (1966)**: Two tasks $T_i$ and $T_j$ with read sets $R_i, R_j$ and write sets $W_i, W_j$ can execute concurrently without data races if and only if they are pairwise disjoint across three hazard classes:
  - **RAW (Read-After-Write)**: $R_i \cap W_j = \emptyset$ and $W_i \cap R_j = \emptyset$
  - **WAR (Write-After-Read)**: $W_i \cap R_j = \emptyset$ and $R_i \cap W_j = \emptyset$
  - **WAW (Write-After-Write)**: $W_i \cap W_j = \emptyset$
  Together with DAG topological dependencies (`depends_on`), Bernstein disjointness partitions arbitrary task graphs into deterministic parallel waves (`WaveNode` with monotonic `wave_index`).
- **Lexical Scoring via Okapi BM25**: Prompt-to-agent/skill routing computes term-frequency saturation ($k_1 = 1.5$), document-length normalization ($b = 0.75$), and smoothed inverse document frequency ($\ln((N - n_q + 0.5)/(n_q + 0.5) + 1)$) over alphanumeric tokens, giving deterministic, reproducible rankings in $O(|Q| \cdot |D|)$ without model inference variance.
- **Process Isolation & Wire Framing**:
  - **MCP Stdio Transport (JSON-RPC 2.0)**: Line-delimited JSON objects over `stdin`/`stdout`, supporting `initialize`, `ping`, `tools/list`, `tools/call`, and `notifications/*` across negotiated protocol versions (`2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`).
  - **Persistent Subprocess Worker (`roster-rs --worker`)**: Uses explicit length-prefixed framing (`<byte_length>\n<utf8_json_payload>`) over OS pipes (`PIPE`), avoiding newline-escaping ambiguity and per-invocation `fork`/`exec` overhead while keeping Rust memory (`#![forbid(unsafe_code)]`) isolated from the Python runtime.
- **Perceptual & Pixel Verification**: Pixel comparison operates on uncompressed RGBA byte arrays (`4 * width * height`) and binary P6 PPM frames (`width * height * 3`, expanded to opaque alpha `255`), computing exact mismatch ratios and $8 \times 8$ luminance block SSIM.

---

### 2. Threat Model / Failure Mode

Unconstrained multi-agent tooling fails along five predictable axes:

1. **Silent Data Corruption from Overlapping Writers**: Spawning multiple coding agents against shared files causes lost updates (WAW) and stale reads (RAW/WAR).
2. **Context Bloat & Compute Exhaustion**: Root orchestrators that directly read large numbers of files exhaust their context window (`ConductorBloatBreaker`), while dispatching expensive reasoning models (`DEEP_PRO`, `opus`) on read-only file surveys drains token quotas (`ScoutDownshiftGuard`).
3. **Unchecked Irreversible Mutations (`ONE_WAY_DOOR`)**: Production deployments, schema drops, or credential rotations executed without human sign-off create unrecoverable blast radii (`DialecticalArbiter`).
4. **Command Injection & Path Traversal (CWE-78 / CWE-22)**:
   - Constructing shell strings for subprocesses (e.g., Playwright capture or worker binaries) enables argument/shell injection.
   - Exporting host configs (`.claude/`, `.agent/`, `.cursor/rules/`) from untrusted IDs risks writing outside the target directory.
5. **Pre-Stage Failures & Unbounded Outputs**: Running multi-minute stages without checking required binaries, scripts, schemas, or URLs wastes compute (`PreStageReadinessGate`), while uncapped scout fact sheets or diff receipts blow up agent context limits.

---

### 3. Engineering Trade-off & Design Choice

Every architectural boundary in `roster-engine` optimizes for zero-dependency portability, bit-for-bit determinism, and `1.x` SemVer backward compatibility (`Two-Way Door`). *Via Negativa*: we reject heavyweight vector stores, native shared-library FFI bindings, and mutable global registries in favor of stdlib-first primitives paired with an optional out-of-process Rust worker.

#### Zero-Dependency Python Core + Optional Pure-Rust Worker
- **Choice**: Keep the Python package 100% stdlib-only (`dependencies = []` in `pyproject.toml`), and isolate Rust acceleration behind an optional length-prefixed subprocess (`roster_engine.rust_core`) compiled from pure safe Rust (`#![forbid(unsafe_code)]`, zero Cargo dependencies) with a transparent pure-Python fallback (`fallback.py`).
- **Trade-off**: Avoids native wheel ABI coupling across Python 3.10+ and platforms, guaranteeing installability anywhere Python runs, at the minor cost of JSON serialization across pipe boundaries when invoking the Rust worker.

### Lexical BM25 Routing vs. Vector Embeddings
- **Choice**: Deterministic BM25 over registered IDs, names, roles, descriptions, domains, tags, and triggers.
- **Trade-off**: Zero latency spikes, zero external API keys or GPU/embedding weights, and bit-for-bit reproducibility across runs; trades away dense synonym matching in favor of explicit domain/tag vocabulary.

### Immutable Value Objects + Explicit Registry Cloning
- **Choice**: All domain models (`AgentProfile`, `SkillSpec`, `RuleSpec`, `PackageTarget`, `ReadinessManifest`, `QuotaSnapshot`, `ScoutFactSheet`, `WaveNode`, `VisualDiffReceipt`) use `@dataclass(frozen=True, slots=True)`. `RosterRegistry` stores copies in private dictionaries and provides `clone_with_overrides(...)` via `dataclasses.replace`.
- **Trade-off**: Prevents accidental in-place mutation across concurrent read paths or failed transactions, with negligible memory overhead due to `slots=True`.

### Stdlib Binary P6 PPM & RGBA Buffers vs. Pillow/OpenCV
- **Choice**: Support raw RGBA buffers and P6 binary PPM (`visual_diff.py`) natively in stdlib, delegating browser capture to `npx --no-install playwright screenshot` without a shell.
- **Trade-off**: Keeps the runtime dependency graph empty; requires callers using PNG/JPEG to decode or convert to P6 PPM/RGBA externally.

### LOC-Weighted Wave Packing Thresholds
- **Choice**: `TaxonomyEngine.pack_package_waves` classifies `PackageTarget` items into `heavy_solo` (`loc >= 2000`, 1 per wave), `medium_paired` (`600 <= loc < 2000`, up to 2 per wave), and `light_quad` (`loc < 600`, up to 4 per wave), sorted deterministically by `(-loc, id)`.
- **Trade-off**: Prevents giant monolith packages from competing for reviewer/builder context inside the same wave while amortizing overhead across small modules.

---

### 4. Language Runtime & Stdlib Implementation

`roster-engine` relies exclusively on Python standard library primitives:

- **Typed Immutable Schemas (`models.py`)**: `str`-backed `Enum` subclasses (`Echelon`, `PipelineStage`, `RiskDoor`, `PriorityTier`, `ModelTier`) provide direct JSON serialization (`enum.value`) and strict `mypy` checking. All dataclasses use `frozen=True, slots=True` and implement symmetric `to_dict()` / `from_dict()` converters.
- **Registry & Atomic-Style Serialization (`registry.py`)**: Uses `dataclasses.replace` for updates, `json.dumps(..., indent=2, sort_keys=True)` for deterministic git-friendly diffs, and `Path.mkdir(parents=True, exist_ok=True)` before writing.
- **Path-Traversal Confinement (`exporters.py`)**: `_write_bundle` resolves `output_dir.resolve()` and every candidate `(resolved_root / rel_path).resolve()`, rejecting any path where `resolved_root not in candidate.parents and candidate != resolved_root` (`ValueError`) before touching disk.
- **Subprocess Safety (CWE-78) (`rust_core/worker.py`, `visual_diff.py`)**:
  - `subprocess.Popen([str(bin_path), "--worker"], stdin=PIPE, stdout=PIPE, stderr=DEVNULL)` and `subprocess.run([npx_bin, "--no-install", "playwright", "screenshot", parsed.geturl(), str(destination)], check=True, capture_output=True, text=True, timeout=60)` pass explicit argument vectors (`shell=False` default), never invoking `/bin/sh`.
  - `RustWorkerClient` guards pipe I/O with a `threading.Lock`, reads exact byte counts via `_read_exact`, terminates/kills on EOF or protocol errors, and registers `atexit.register(close_worker)` for clean teardown.
- **URL & Readiness Validation (`guards.py`, `visual_diff.py`)**: `shutil.which` checks executable availability in `PATH`, `Path.exists()` validates local scripts/schemas, and `urllib.parse.urlparse` verifies `scheme` and `netloc` (strictly `http`/`https` for Playwright capture).
- **Bounded Diagnostic Outputs**:
  - `ScoutDownshiftGuard.validate_fact_sheet` enforces `max_chars` (default `2000`) and slices `text[:max_chars]` when exceeded.
  - `format_visual_receipt` guarantees `len(summary) <= 1500`.

---

### 5. SDK / Package Use Cases & Edge Cases

In production topologies, `roster-engine` serves as the deterministic control plane across local CLI sessions, parallel multi-repo waves, CI visual gates, and 12-tool Stdio MCP servers. All boundary inputs—empty prompts, cyclic DAGs, malformed PPM headers, clamped quota payloads, and traversal export IDs—are covered by property-based tests and bounded fallback paths. Kill criterion / rollback trigger: if the Rust worker fails framing or parity, `rust_core` falls back to pure Python immediately.

### Canonical Use Cases
1. **Dynamic Squad Composition**: Combine `SQUAD_PRESETS` (e.g., `"lean_coding_5"`, `"security_red_blue_triad"`) with `TaxonomyEngine.select(...)` to filter by `domains`, `stages`, `echelons`, `max_cost_tier`, `door`, and `tags` (`"intersection"` vs `"union"`), plus `exclude_tags`.
2. **PreToolUse Cost & Bloat Governance**: Wire `roster-engine hook --guard pretooluse` into an agent harness to inspect incoming `tool_input` payloads (`agent_type`/`TypeName`, `model`/`Model`, `intent`/`Prompt`, `file_count`) and emit `{"decision": "allow", "overwrite": {"Model": "flash"}}` whenever a scout/recon task requests an expensive model.
3. **Quota-Aware Cross-Pool Escalation**: Pass provider quota JSON (top-level dict, `{"usage": ...}`, `{"quotas": [...]}`, or list of objects) to `ConductorBloatBreaker.parse_quota_snapshot`. When `used_pct >= 80.0`, both `recommend_downshift` and `recommend_cross_pool` flip to `True`.
4. **Multi-Host Governance Sync**: Maintain one canonical `RosterRegistry` JSON file and export synchronized config files for `antigravity` (`.agent/`), `claude_code` (`CLAUDE.md` + `.claude/`), `codex` (`AGENTS.md` + `.codex/`), `cursor` (`.cursorrules` + `.cursor/rules/*.mdc`), and `json_bundle` (`roster.json`).

### Handled Edge Cases
- **Empty or Unmatched BM25 Prompts**: When `prompt` yields zero alphanumeric tokens (e.g., `"!!!"`), `TaxonomyEngine._bm25_route` returns the first `top_k` candidates with deterministic `score: 0.0` rather than dividing by zero; `top_k < 1` returns `[]`.
- **Dependency Cycles in `plan_waves`**: If tasks form a circular `depends_on` graph or reference an unscheduled ID, `_python_plan_waves` detects `not wave_items` and breaks the deadlock deterministically by forcing `remaining[0]` into the current wave instead of looping infinitely. (The Rust worker's `plan_waves_py`/`plan_waves_rust` explicitly surfaces `parallel_safe: false` and `conflicts`.)
- **Arbitration Round Boundary**: In `DialecticalArbiter.arbitrate`:
  - `RiskDoor.ONE_WAY_DOOR` **always** returns `WAITING_HUMAN`, even when `objections` is empty.
  - `TWO_WAY_DOOR` / `READ_ONLY` with `round_num > max_rounds` returns `AUTO_RESOLVED` if `objections` contains only whitespace/empty strings (`cleaned_objections == []`), and `WAITING_HUMAN` if any non-empty objection remains unresolved.
- **Invalid PPM Headers & Dimension Mismatches**: `_read_ppm_as_rgba` skips `#` comments in P6 headers, rejects non-`P6` magic bytes, non-positive dimensions, `maxval` outside `1..255`, missing single header-delimiter whitespace, or truncated payloads; `compare_ppm_files` rejects mismatched dimensions before diffing.
- **Quota JSON Clamping & Fallback Extraction**: `_extract_used_pct` inspects both root and nested `usage` dicts across `used_pct`, `used`/`limit`, and `100.0 - remaining_pct`, clamping `used_pct` and `remaining_pct` strictly within `[0.0, 100.0]`.
- **Path Traversal Prevention in Exporters**: Custom agent/skill/rule IDs containing `../` that escape `output_dir` raise `ValueError` in `_write_bundle`.
- **Kill Criteria & Rollback Trigger**: If the Rust worker fails framing or parity, `rust_core` falls back to pure Python immediately; if any host export fails path confinement, abort before writing to disk.
