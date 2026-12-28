# Architecture: roster-engine

`roster-engine` (`v1.1.1`) pairs a zero-dependency Python control plane (`src/roster_engine/`) with an optional `#![forbid(unsafe_code)]` Pure Safe Rust worker (`rust/`).

## Pipeline

```text
  RosterRegistry (JSON persistence)
        |
        +---> TaxonomyEngine (6 schemes, BM25 routing, Bernstein waves)
        +---> Runtime Guards (ScoutDownshift, ConductorBloat, PreStageReadiness)
        +---> DialecticalArbiter (READ_ONLY | TWO_WAY_DOOR | ONE_WAY_DOOR)
        +---> visual_diff (RGBA / P6 PPM) + export_bundle (5 hosts)
        +---> 12-Tool Stdio MCP Server
```

## Parity & Safety

- Pure Safe Rust worker accelerates BM25 route scoring, wave conflict checks, and `8x8` block-SSIM RGBA diffing with exact Python fallback.
- Detailed specification: [docs/spec.md](spec.md) and [docs/ARCHITECTURE_AND_RATIONALE.md](ARCHITECTURE_AND_RATIONALE.md).

# Architecture: roster-engine

This document defines the dual-plane architecture, data flow, parity contract, operational invariants, and AIAG-VDA Failure Mode and Effects Analysis (FMEA) for `roster-engine`.

## 1. System Overview

`roster-engine` separates deterministic control-plane orchestration (zero-runtime-dependency Python `>=3.10`) from optional hot-path data-plane execution (Pure Safe Rust `#![forbid(unsafe_code)]` with exact pure-Python fallback).

## 2. End-to-End Pipeline

```text
  Caller (CLI / Python API / Stdio MCP)
                 |
                 v
  [Stage 1] Input Validation & Canonical Normalization
                 |     - Strict type/schema validation
                 |     - Control-byte & path-traversal guards
                 v
  [Stage 2] Deterministic Core Engine
                 |---> Optional Pure Safe Rust Worker (#![forbid(unsafe_code)])
                 |---> Pure-Python Reference Fallback (1:1 parity)
                 v
  [Stage 3] Structured Output & Verification Receipt
                 |     - Deterministic JSON ordering
                 |     - Reproducible exit codes (0 pass / non-zero fail)
                 v
  Downstream CI/CD Gate, Agent Harness, or Operator
```

## 3. Dual-Plane Parity Contract

1. **Zero mandatory runtime dependencies:** `pyproject.toml` keeps `dependencies = []` on the Python control plane.
2. **Bit-for-bit fallback parity:** Whenever a Rust worker binary is absent or disabled, the pure-Python fallback returns semantically identical results for shared golden fixtures.
3. **Fail-closed safety:** Invalid inputs, malformed payloads, or out-of-range parameters raise explicit typed errors or return non-zero exit codes rather than silently degrading.

## 4. Verification Pyramid

| Tier | Scope | Guarantee |
| :--- | :--- | :--- |
| Unit | Core functions, parsers, validators | Deterministic edge-case correctness |
| Integration | CLI, API, MCP, and fallback paths | End-to-end contract parity |
| Property | Randomized valid/invalid inputs | Idempotence & invariant preservation |
| Security / Fuzz | Malformed / hostile inputs | Zero unhandled crashes or injections |
| Documentation | `README.md` + `docs/*.md` | Reader-first accuracy & zero drift |

## 5. AIAG-VDA Failure Mode & Effects Analysis (FMEA)

| Failure Mode | Potential Effect | Root Cause | Severity | Mitigation | Verification |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Malformed input payload | Incorrect verdict or crash | Missing boundary check | High | Strict schema & type validation | Unit + fuzz tests |
| Rust/Python plane drift | Divergent outputs | Unsynced edit in one plane | High | Shared golden-fixture parity tests | CI parity gate |
| Worker binary missing | Slightly higher latency | Release crate not built | Low | Automatic pure-Python fallback | Fallback test |
| Unbounded input size | Memory/CPU exhaustion | No ceiling on input | High | Explicit size limits & timeouts | Stress/edge test |
| Non-deterministic ordering | Flaky CI receipts | Unsorted dicts/sets | Medium | Canonical sorted-key serialization | Property test |
| Doc/API drift | Operator misuse | Undocumented flag change | Medium | Automated doc quality audit | `audit_doc_quality.py` |

## 6. Operational Constraints

- Local-first, offline-safe execution with no mandatory external SaaS calls.
- Explicit exit codes and JSON output modes for CI/CD integration.
- No `unsafe` Rust blocks and no hidden global mutable state.

## 7. Related Documentation

- [README](../README.md)
- [Competitive Research](COMPETITIVE_RESEARCH.md)
