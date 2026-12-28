# Competitive Research: roster-engine

## 1. Executive Summary

`roster-engine` fills a focused engineering niche: deterministic, local-first, zero-runtime-dependency execution with strict validation contracts, optional Pure Safe Rust (`#![forbid(unsafe_code)]`) acceleration, and reader-first documentation. Established ecosystems remain stronger for distributed cluster orchestration, hosted SaaS platforms, or heavy neural retrieval.

## 2. Key Research Findings

1. **Zero-dependency tooling reduces supply-chain drift and CI cold-start latency:** Modern developer tools such as `uv` and `ruff` demonstrate the adoption advantage of self-contained binaries and minimal Python dependency graphs.
   - Sources: https://github.com/astral-sh/ruff, https://github.com/astral-sh/uv
2. **Graph and multi-agent orchestrators carry heavy runtime footprints:** Frameworks like LangGraph, CrewAI, and AutoGen (in maintenance mode) prioritize runtime LLM loops and integrations rather than lightweight static verification or deterministic pre-flight gates.
   - Sources: https://github.com/langchain-ai/langgraph, https://github.com/crewAIInc/crewAI, https://github.com/microsoft/autogen
3. **Standardized Stdio MCP enables composable agent tooling:** Exposing deterministic tools over the Model Context Protocol (`python-sdk`) decouples verification engines from vendor-specific agent harnesses.
   - Sources: https://github.com/modelcontextprotocol/python-sdk
4. **Plugin microkernels and isolated cores outperform monoliths:** `pluggy` proves that small, typed extension points with strict contracts scale better than monolithic frameworks.
   - Sources: https://github.com/pytest-dev/pluggy
5. **Distributed execution belongs in dedicated schedulers:** Systems like Ray excel at multi-node worker scaling, fault tolerance, and cluster state, which single-process local gates intentionally avoid.
   - Sources: https://github.com/ray-project/ray

## 3. Competitor Profiles

### 3.1 Heavy Multi-Agent Frameworks (LangGraph, CrewAI, AutoGen)

- **Strengths:** Rich LLM provider connectors, checkpointing, and runtime orchestration loops.
- **Limitations:** Heavy transitive dependency trees and non-deterministic runtime behavior; less suited for zero-dependency offline CI gates.
- **Sources:** https://github.com/langchain-ai/langgraph, https://github.com/crewAIInc/crewAI, https://github.com/microsoft/autogen

### 3.2 Distributed Execution Engines (Ray)

- **Strengths:** Horizontal scaling across multi-node clusters and GPU scheduling.
- **Limitations:** Excessive operational overhead for local single-process deterministic validation.
- **Sources:** https://github.com/ray-project/ray

### 3.3 Minimalist Rust/Python Tooling (Ruff, uv)

- **Strengths:** Fast cold start, predictable exit codes, and clean local developer experience.
- **Alignment:** `roster-engine` follows the same reader-first, deterministic, local-first design philosophy.
- **Sources:** https://github.com/astral-sh/ruff, https://github.com/astral-sh/uv

## 4. Multi-Dimensional Comparison Matrix

| Dimension | `roster-engine` | LangGraph / CrewAI | Ray | Manual Scripts |
| :--- | :--- | :--- | :--- | :--- |
| Runtime dependencies | `0` (pure stdlib) | Heavy | Heavy cluster | Ad-hoc |
| Determinism | Deterministic | Varies (LLM-backed) | Distributed | Fragile |
| Local offline CI gate | Native | Heavyweight | Overkill | Error-prone |
| Memory safety / Rust | Optional `#![forbid(unsafe_code)]` | Python-only core | C++/Python | None |
| Fallback parity | 1:1 Python fallback | N/A | N/A | N/A |
| Stdio MCP readiness | Built-in / scriptable | Separate adapter | Separate | None |
| Supply-chain footprint | Minimal | Large | Very large | Unaudited |
| Learning curve | Low (single CLI/API) | Moderate–High | High | High |

## 5. When to Choose Competitors Instead

- Choose **LangGraph** or **CrewAI** when you need stateful runtime LLM loops, hosted tracing, or cloud model routing.
- Choose **Ray** when workloads require multi-node distributed scheduling, object stores, or GPU clusters.
- Choose **Ruff** / **uv** when you need general Python linting, formatting, or package environment management.
- Choose custom shell scripts only for trivial one-off commands with no long-term contract or CI reuse.

## 6. Verified Primary Sources

- https://github.com/astral-sh/ruff
- https://github.com/astral-sh/uv
- https://github.com/langchain-ai/langgraph
- https://github.com/crewAIInc/crewAI
- https://github.com/microsoft/autogen
- https://github.com/modelcontextprotocol/python-sdk
- https://github.com/pytest-dev/pluggy
- https://github.com/ray-project/ray

## 7. Evaluation Methodology & Scope Boundaries

All comparisons in this document follow an honest engineering posture:

1. **Primary-source grounding:** Only documented, verifiable architectural traits and official repository links are cited.
2. **No fabricated benchmarks:** Latency and throughput numbers are reported only when reproduced on tagged local hardware.
3. **Scope discipline:** Local, zero-dependency, deterministic tools are evaluated for pre-flight verification and CI/CD gating rather than distributed runtime hosting.
4. **Re-evaluation trigger:** Revisit this matrix when major upstream releases alter runtime dependency footprints, MCP support, or safety guarantees.

## 8. Migration & Adoption Notes

- Start by running the package CLI in read-only or  mode alongside existing CI checks.
- Adopt the optional  Rust worker only when profiling confirms hot-path acceleration is needed.
- Keep the pure-Python fallback exercised in CI to guarantee zero-build portability.
- Pair with established runtime orchestrators (LangGraph, CrewAI, Ray) when stateful LLM execution or multi-node scaling is required.

## 7. Evaluation Methodology & Scope Boundaries

All comparisons in this document follow an honest engineering posture:

1. **Primary-source grounding:** Only documented, verifiable architectural traits and official repository links are cited.
2. **No fabricated benchmarks:** Latency and throughput numbers are reported only when reproduced on tagged local hardware.
3. **Scope discipline:** Local, zero-dependency, deterministic tools are evaluated for pre-flight verification and CI/CD gating rather than distributed runtime hosting.
4. **Re-evaluation trigger:** Revisit this matrix when major upstream releases alter runtime dependency footprints, MCP support, or safety guarantees.

## 8. Migration & Adoption Notes

- Start by running the package CLI in read-only or `--json` mode alongside existing CI checks.
- Adopt the optional `#![forbid(unsafe_code)]` Rust worker only when profiling confirms hot-path acceleration is needed.
- Keep the pure-Python fallback exercised in CI to guarantee zero-build portability.
- Pair with established runtime orchestrators (LangGraph, CrewAI, Ray) when stateful LLM execution or multi-node scaling is required.
