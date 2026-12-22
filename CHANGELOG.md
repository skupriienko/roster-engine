# Changelog

All notable changes to `roster-engine` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.3] - 2026-12-22

- Package Python 3.10 OrderedDict eviction fixes, CI Rust build fix, and pre-commit v4 updates; synchronize pyproject.toml, rust/Cargo.toml, and package __version__ for v1.1.3.

## [1.1.2] - 2026-12-12

### Changed
- Standardized CI matrix, packaging floors, 5-tier smoke tests, and release hygiene.

## [1.1.1] - 2026-12-08

### Added & Fixed
- **Concise Technical Specification (`docs/spec.md`):** Added `docs/spec.md` covering `RosterRegistry`, 6-scheme `TaxonomyEngine`, guards, `DialecticalArbiter`, `visual_diff`, and the 12-tool MCP server.
- **Models, Presets & MCP Updates (`models.py`, `presets.py`, `registry.py`, `taxonomy.py`, `mcp_server.py`):** Synced version parity (`1.1.1`) across `pyproject.toml`, `__init__.py`, and `rust/Cargo.toml`, with updated unit and integration tests.
- **Documentation & Metadata:** Updated `README.md` with `v1.1.1` badge, `## Technical Architecture & Specialist Reference`, `## Maintainer`, and pain-first `pyproject.toml` description.

## [1.0.0] - 2026-12-02

### Added
- `RosterRegistry`: Typed CRUD (`register_*`, `get_*`, `update_*`, `remove_*`, `list_*`) for `AgentProfile`, `SkillSpec`, `RuleSpec`, and `PackageTarget` with immutable cloning (`clone_with_overrides`) and deterministic JSON persistence (`save`/`load`).
- 6-scheme `TaxonomyEngine`: Orthogonal grouping (`echelon`, `domain`, `stage`, `priority_risk`, `package_topology`, `combinator_presets`), Okapi BM25 prompt routing (`k1=1.5`, `b=0.75`), set combinators (`select` with `intersection`/`union` tags and `exclude_tags`), LOC-weighted package packing (`>=2000` solo, `600..1999` paired, `<600` 4-packed), and Bernstein-disjoint task wave scheduling (`plan_waves`).
- `ScoutDownshiftGuard`: Automatic `flash` tier downshift for scout/recon roles and intents (`enforce_scout_model`), bounded fact-sheet validation (`validate_fact_sheet`, default `max_chars=2000`), and `PreToolUse` hook evaluation (`evaluate_pretooluse_hook`).
- `ConductorBloatBreaker`: Root orchestrator direct-read limit enforcement (`check_root_action`, default `max_reads=4`) and provider quota parsing (`parse_quota_snapshot`) triggering downshift and cross-pool recommendations at `used_pct >= 80.0`.
- `PreStageReadinessGate`: Pre-flight verification (`verify_manifest`) of required binaries (`shutil.which`), local scripts/schemas (`Path.exists`), and HTTP(S) URLs.
- `DialecticalArbiter`: Risk-door reversibility arbitration (`READ_ONLY`, `TWO_WAY_DOOR`, `ONE_WAY_DOOR`) with bounded round escalation (`AUTO_RESOLVED` vs. `WAITING_HUMAN`).
- `visual_diff`: Pure-Python and Rust-accelerated RGBA buffer and binary P6 PPM comparison (`diff_rgba_buffers`, `compare_ppm_files`), bounded `VisualDiffReceipt` summaries (`format_visual_receipt`, `<= 1500` chars), and shell-free Playwright capture (`run_playwright_pair`).
- 5 host exporters (`export_bundle`): Deterministic configuration generation for `antigravity`, `claude_code`, `codex`, `cursor`, and `json_bundle` with strict path-traversal confinement.
- 13-subcommand CLI (`roster-engine`): `list`, `group`, `route`, `mutate`, `squad`, `waves`, `readiness`, `hook`, `arbitrate`, `visual-diff`, `export`, `benchmark`, and `mcp` with `--json` and `--registry` support.
- 12-tool Stdio MCP server (`roster-engine mcp`): Line-delimited JSON-RPC 2.0 server supporting protocol versions `2025-11-25`, `2025-06-18`, `2025-03-26`, and `2024-11-05` with zero runtime dependencies.
- Pure Safe Rust worker (`roster-rs`): `#![forbid(unsafe_code)]` with zero Cargo dependencies accelerating `score_routes`, `plan_waves`, and `diff_rgba` (with `8x8` block SSIM and changed bounding box), backed by transparent pure-Python fallbacks (`roster_engine.rust_core.fallback`).
