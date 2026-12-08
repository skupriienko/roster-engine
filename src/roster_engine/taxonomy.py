from __future__ import annotations

import hashlib
import importlib
import inspect
import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from typing import Any

from roster_engine.models import (
    Echelon,
    ModelTier,
    PackageTarget,
    PipelineStage,
    RiskDoor,
    WaveNode,
)
from roster_engine.registry import RosterRegistry

_MODEL_COST_ORDER: dict[ModelTier, int] = {
    ModelTier.FLASH_LITE: 0,
    ModelTier.FLASH: 1,
    ModelTier.STANDARD: 2,
    ModelTier.DEEP_PRO: 3,
    ModelTier.CROSS_POOL_VERIFIER: 4,
}

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _load_rust_core() -> Any | None:
    try:
        return importlib.import_module("roster_engine.rust_core")
    except ImportError:
        # Rust extension is optional; Python fallback is used when unavailable.
        return None


class TaxonomyEngine:
    """Grouping, combinator selection, LOC wave packing, BM25 routing, and Bernstein wave planning."""

    VALID_SCHEMES: tuple[str, ...] = (
        "echelon",
        "domain",
        "stage",
        "priority_risk",
        "package_topology",
        "combinator_presets",
    )

    def __init__(self, registry: RosterRegistry) -> None:
        self._registry = registry

    def group_by(self, scheme: str) -> dict[str, list[dict[str, Any]]]:
        """Group registry items according to one of the 6 taxonomy schemes."""
        if scheme not in self.VALID_SCHEMES:
            raise ValueError(f"Unknown taxonomy scheme '{scheme}'. Expected one of {self.VALID_SCHEMES}")

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)

        if scheme == "echelon":
            for agent in self._registry.list_agents():
                grouped[agent.echelon.value].append(agent.to_dict())
        elif scheme == "domain":
            for agent in self._registry.list_agents():
                for dom in agent.domains or ("general",):
                    grouped[dom].append({"kind": "agent", **agent.to_dict()})
            for skill in self._registry.list_skills():
                grouped[skill.domain].append({"kind": "skill", **skill.to_dict()})
            for rule in self._registry.list_rules():
                grouped[rule.domain].append({"kind": "rule", **rule.to_dict()})
        elif scheme == "stage":
            for agent in self._registry.list_agents():
                for st in agent.stages or (PipelineStage.STAGE_3_EXECUTE,):
                    grouped[st.value].append({"kind": "agent", **agent.to_dict()})
            for skill in self._registry.list_skills():
                for st in skill.stages or (PipelineStage.STAGE_3_EXECUTE,):
                    grouped[st.value].append({"kind": "skill", **skill.to_dict()})
            for rule in self._registry.list_rules():
                for st in rule.stages or (PipelineStage.STAGE_0_PREP,):
                    grouped[st.value].append({"kind": "rule", **rule.to_dict()})
        elif scheme == "priority_risk":
            for agent in self._registry.list_agents():
                key = f"{agent.priority.value}:{agent.risk_door.value}"
                grouped[key].append({"kind": "agent", **agent.to_dict()})
            for rule in self._registry.list_rules():
                key = f"{rule.priority.value}:{rule.risk_door.value}"
                grouped[key].append({"kind": "rule", **rule.to_dict()})
            for pkg in self._registry.list_packages():
                key = f"{pkg.priority.value}:{pkg.risk_door.value}"
                grouped[key].append({"kind": "package", **pkg.to_dict()})
        elif scheme == "package_topology":
            for pkg in self._registry.list_packages():
                if pkg.loc >= 2000:
                    bucket = "heavy_solo"
                elif pkg.loc >= 600:
                    bucket = "medium_paired"
                else:
                    bucket = "light_quad"
                grouped[bucket].append(pkg.to_dict())
        elif scheme == "combinator_presets":
            from roster_engine.presets import SQUAD_PRESETS

            for preset_name, preset_cfg in SQUAD_PRESETS.items():
                grouped[preset_name].append(dict(preset_cfg))

        return dict(grouped)

    def select(
        self,
        *,
        domains: Iterable[str] | None = None,
        stages: Iterable[PipelineStage] | None = None,
        echelons: Iterable[Echelon] | None = None,
        max_cost_tier: ModelTier | None = None,
        door: RiskDoor | None = None,
        tags: Iterable[str] | None = None,
        exclude_tags: Iterable[str] | None = None,
        tag_mode: str = "intersection",
    ) -> dict[str, list[Any]]:
        """Filter registry items using set intersection/union/difference combinators."""
        domain_set = set(domains) if domains is not None else None
        stage_set = set(stages) if stages is not None else None
        echelon_set = set(echelons) if echelons is not None else None
        tag_set = set(tags) if tags is not None else None
        exclude_set = set(exclude_tags) if exclude_tags is not None else set()
        max_cost_rank = _MODEL_COST_ORDER[max_cost_tier] if max_cost_tier is not None else None

        def _tags_match(item_tags: tuple[str, ...]) -> bool:
            item_set = set(item_tags)
            if exclude_set and (item_set & exclude_set):
                return False
            if tag_set is None:
                return True
            if tag_mode == "union":
                return bool(item_set & tag_set)
            return tag_set.issubset(item_set)

        matched_agents = [
            a
            for a in self._registry.list_agents()
            if (domain_set is None or bool(set(a.domains) & domain_set))
            and (stage_set is None or bool(set(a.stages) & stage_set))
            and (echelon_set is None or a.echelon in echelon_set)
            and (max_cost_rank is None or _MODEL_COST_ORDER[a.model_tier] <= max_cost_rank)
            and (door is None or a.risk_door == door)
            and _tags_match(a.tags)
        ]

        matched_skills = [
            s
            for s in self._registry.list_skills()
            if (domain_set is None or s.domain in domain_set)
            and (stage_set is None or bool(set(s.stages) & stage_set))
            and _tags_match(s.tags)
        ]

        matched_rules = [
            r
            for r in self._registry.list_rules()
            if (domain_set is None or r.domain in domain_set)
            and (stage_set is None or bool(set(r.stages) & stage_set))
            and (door is None or r.risk_door == door)
            and _tags_match(r.tags)
        ]

        matched_packages = [
            p
            for p in self._registry.list_packages()
            if (domain_set is None or p.domain in domain_set)
            and (door is None or p.risk_door == door)
            and _tags_match(p.tags)
        ]

        return {
            "agents": matched_agents,
            "skills": matched_skills,
            "rules": matched_rules,
            "packages": matched_packages,
        }

    def pack_package_waves(
        self,
        packages: list[PackageTarget] | None = None,
        max_per_wave: int = 4,
    ) -> list[list[PackageTarget]]:
        """Pack packages into waves by LOC weight: >=2000 solo, 600..1999 paired, <600 4-packed."""
        if max_per_wave < 1:
            raise ValueError("max_per_wave must be >= 1")
        targets = list(packages) if packages is not None else self._registry.list_packages()
        heavy = sorted((p for p in targets if p.loc >= 2000), key=lambda p: (-p.loc, p.id))
        medium = sorted((p for p in targets if 600 <= p.loc < 2000), key=lambda p: (-p.loc, p.id))
        light = sorted((p for p in targets if p.loc < 600), key=lambda p: (-p.loc, p.id))

        waves: list[list[PackageTarget]] = []
        for pkg in heavy:
            waves.append([pkg])

        pair_cap = min(2, max_per_wave)
        for idx in range(0, len(medium), pair_cap):
            waves.append(medium[idx : idx + pair_cap])

        quad_cap = min(4, max_per_wave)
        for idx in range(0, len(light), quad_cap):
            waves.append(light[idx : idx + quad_cap])

        return waves

    def route(self, prompt: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Rank matching agents and skills for a prompt using Rust core or Python BM25 fallback."""
        if top_k < 1:
            return []

        docs: list[dict[str, Any]] = []
        for a in self._registry.list_agents():
            text = " ".join([a.id, a.name, a.role, a.description, *a.domains, *a.tags])
            docs.append({"id": a.id, "kind": "agent", "name": a.name, "text": text})
        for s in self._registry.list_skills():
            text = " ".join([s.id, s.name, s.domain, s.description, *s.tags, *s.triggers])
            docs.append({"id": s.id, "kind": "skill", "name": s.name, "text": text})

        if not docs:
            return []

        rust_mod = _load_rust_core()
        if rust_mod is not None and hasattr(rust_mod, "score_routes_rust"):
            docs_by_id = {str(d["id"]): d for d in docs}
            rust_results = rust_mod.score_routes_rust(prompt, docs)
            if isinstance(rust_results, list):
                merged: list[dict[str, Any]] = []
                for item in rust_results[:top_k]:
                    iid = str(item.get("id", ""))
                    meta = docs_by_id.get(iid, {})
                    merged.append(
                        {
                            "id": iid,
                            "kind": str(meta.get("kind", "")),
                            "name": str(meta.get("name", iid)),
                            "score": round(float(item.get("score", 0.0)), 6),
                        }
                    )
                return merged

        return self._bm25_route(prompt, docs, top_k)

    @staticmethod
    def _bm25_route(prompt: str, docs: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
        query_tokens = _tokenize(prompt)
        if not query_tokens:
            return [
                {"id": d["id"], "kind": d["kind"], "name": d["name"], "score": 0.0}
                for d in docs[:top_k]
            ]

        tokenized_docs = [_tokenize(str(d["text"])) for d in docs]
        n_docs = len(tokenized_docs)
        avg_dl = sum(len(t) for t in tokenized_docs) / max(1, n_docs)

        df: Counter[str] = Counter()
        for tokens in tokenized_docs:
            for term in set(tokens):
                df[term] += 1

        k1 = 1.5
        b = 0.75
        scored: list[tuple[float, dict[str, Any]]] = []
        for doc, tokens in zip(docs, tokenized_docs, strict=True):
            tf = Counter(tokens)
            dl = len(tokens)
            score = 0.0
            for qt in query_tokens:
                if qt not in tf:
                    continue
                n_q = df[qt]
                idf = math.log((n_docs - n_q + 0.5) / (n_q + 0.5) + 1.0)
                freq = tf[qt]
                denom = freq + k1 * (1.0 - b + b * (dl / max(1.0, avg_dl)))
                score += idf * ((freq * (k1 + 1.0)) / max(1e-9, denom))
            scored.append((score, doc))

        scored.sort(key=lambda item: (-item[0], str(item[1]["id"])))
        return [
            {
                "id": str(doc["id"]),
                "kind": str(doc["kind"]),
                "name": str(doc["name"]),
                "score": round(score, 6),
            }
            for score, doc in scored[:top_k]
        ]

    def plan_waves(
        self,
        tasks: list[dict[str, Any]],
        max_depth: int = 2,
        max_parallel_per_wave: int = 4,
    ) -> list[WaveNode]:
        """Schedule tasks into Bernstein-disjoint waves (no RAW/WAR/WAW conflicts within a wave)."""
        if not tasks:
            return []

        rust_mod = _load_rust_core()
        if rust_mod is not None and hasattr(rust_mod, "plan_waves_rust"):
            norm_tasks: list[dict[str, Any]] = [
                {
                    "task_id": str(t.get("task_id") or t.get("id") or ""),
                    "reads": [str(x) for x in (t.get("reads") or [])],
                    "writes": [str(x) for x in (t.get("writes") or [])],
                    "depends_on": [str(x) for x in (t.get("depends_on") or [])],
                    "depth": int(t.get("depth", 0)),
                }
                for t in tasks
            ]
            rust_res = rust_mod.plan_waves_rust(norm_tasks, max_depth, max_parallel_per_wave)
            if (
                isinstance(rust_res, dict)
                and rust_res.get("parallel_safe", False)
                and not rust_res.get("conflicts")
                and not rust_res.get("depth_violations")
            ):
                task_map: dict[str, dict[str, Any]] = {str(t["task_id"]): t for t in norm_tasks}
                nodes: list[WaveNode] = []
                for wave_idx, wave_ids in enumerate(rust_res.get("waves", [])):
                    for tid in wave_ids:
                        t = task_map.get(str(tid), {})
                        reads_raw = t.get("reads")
                        writes_raw = t.get("writes")
                        deps_raw = t.get("depends_on")
                        depth_val = t.get("depth", 0)
                        nodes.append(
                            WaveNode(
                                id=str(tid),
                                wave_index=wave_idx,
                                reads=tuple(str(x) for x in reads_raw) if isinstance(reads_raw, list) else (),
                                writes=tuple(str(x) for x in writes_raw) if isinstance(writes_raw, list) else (),
                                depends_on=tuple(str(x) for x in deps_raw) if isinstance(deps_raw, list) else (),
                                metadata={"depth": int(depth_val) if isinstance(depth_val, int) else 0},
                            )
                        )
                if len(nodes) == len(norm_tasks):
                    return nodes

        return self._python_plan_waves(tasks, max_depth, max_parallel_per_wave)

    @staticmethod
    def _python_plan_waves(
        tasks: list[dict[str, Any]],
        max_depth: int,
        max_parallel_per_wave: int,
    ) -> list[WaveNode]:
        if max_depth < 1:
            raise ValueError("max_depth must be >= 1")
        if max_parallel_per_wave < 1:
            raise ValueError("max_parallel_per_wave must be >= 1")

        by_id: dict[str, dict[str, Any]] = {}
        for t in tasks:
            tid = str(t["id"])
            by_id[tid] = {
                "id": tid,
                "reads": tuple(str(x) for x in t.get("reads", ())),
                "writes": tuple(str(x) for x in t.get("writes", ())),
                "depends_on": tuple(str(x) for x in t.get("depends_on", ())),
                "metadata": dict(t.get("metadata", {})),
            }

        scheduled: dict[str, int] = {}
        nodes: list[WaveNode] = []
        remaining = list(by_id.keys())
        wave_idx = 0

        while remaining:
            wave_reads: set[str] = set()
            wave_writes: set[str] = set()
            wave_items: list[str] = []

            for tid in remaining:
                if len(wave_items) >= max_parallel_per_wave:
                    break
                spec = by_id[tid]
                deps: tuple[str, ...] = spec["depends_on"]
                if any(d not in scheduled for d in deps):
                    continue

                reads_set = set(spec["reads"])
                writes_set = set(spec["writes"])

                # Bernstein disjointness: no RAW, WAR, or WAW within the same wave.
                has_raw = bool(reads_set & wave_writes)
                has_war = bool(writes_set & wave_reads)
                has_waw = bool(writes_set & wave_writes)
                if has_raw or has_war or has_waw:
                    continue

                wave_items.append(tid)
                wave_reads |= reads_set
                wave_writes |= writes_set

            if not wave_items:
                # Cycle or unsatisfied dependency; break cleanly by scheduling first ready/remaining node.
                forced = remaining[0]
                wave_items.append(forced)

            for tid in wave_items:
                spec = by_id[tid]
                scheduled[tid] = wave_idx
                nodes.append(
                    WaveNode(
                        id=tid,
                        wave_index=wave_idx,
                        reads=spec["reads"],
                        writes=spec["writes"],
                        depends_on=spec["depends_on"],
                        metadata=spec["metadata"],
                    )
                )
            remaining = [tid for tid in remaining if tid not in scheduled]
            wave_idx += 1

        return nodes

    @staticmethod
    def plan_commutative_map_reduce(
        anchor_spec: str,
        shards: Iterable[str],
        *,
        map_fn: Callable[..., Any] | None = None,
        reduce_fn: Callable[..., Any] | None = None,
        max_parallel_per_wave: int = 4,
    ) -> dict[str, Any]:
        """Plan and execute a commutative map-reduce wave graph pinned to anchor_spec."""
        return plan_commutative_map_reduce(
            anchor_spec,
            shards,
            map_fn=map_fn,
            reduce_fn=reduce_fn,
            max_parallel_per_wave=max_parallel_per_wave,
        )


def _canonical_sort_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, default=str)


def _invoke_arity(fn: Callable[..., Any], primary: Any, anchor_digest: str) -> Any:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(primary, anchor_digest)

    positional = [
        p
        for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
    if len(positional) == 1 and not has_varargs:
        return fn(primary)
    return fn(primary, anchor_digest)


def plan_commutative_map_reduce(
    anchor_spec: str,
    shards: Iterable[str],
    *,
    map_fn: Callable[..., Any] | None = None,
    reduce_fn: Callable[..., Any] | None = None,
    max_parallel_per_wave: int = 4,
) -> dict[str, Any]:
    """Schedule commutative parallel map-reduce waves pinned to a SHA-256 anchor digest.

    Every parallel shard is pinned to ``anchor_digest = sha256(anchor_spec)``,
    and shard outputs are canonical-sorted during reduce so the plan and reduced
    result are strictly invariant under any permutation of ``shards``.
    """
    if max_parallel_per_wave < 1:
        raise ValueError("max_parallel_per_wave must be >= 1")

    anchor_digest = hashlib.sha256(anchor_spec.encode()).hexdigest()
    sorted_shards = sorted(str(s) for s in shards)

    occ_counts: Counter[str] = Counter()
    canonical_shards: list[tuple[str, int, str]] = []
    for shard_text in sorted_shards:
        occ = occ_counts[shard_text]
        occ_counts[shard_text] = occ + 1
        shard_digest = hashlib.sha256(
            f"{anchor_digest}\0{shard_text}\0{occ}".encode()
        ).hexdigest()
        canonical_shards.append((shard_text, occ, shard_digest))

    if not canonical_shards:
        empty_outputs: list[Any] = []
        reduced_empty = (
            _invoke_arity(reduce_fn, empty_outputs, anchor_digest)
            if reduce_fn is not None
            else []
        )
        reduce_digest = hashlib.sha256(
            json.dumps(
                {"anchor_digest": anchor_digest, "outputs": empty_outputs},
                sort_keys=True,
                ensure_ascii=True,
                default=str,
            ).encode()
        ).hexdigest()
        return {
            "anchor_spec": anchor_spec,
            "anchor_digest": anchor_digest,
            "shard_count": 0,
            "shards": [],
            "map_tasks": [],
            "map_outputs": [],
            "shard_results": [],
            "reduced": reduced_empty,
            "reduce_digest": reduce_digest,
            "waves": [],
        }

    map_tasks: list[dict[str, Any]] = []
    raw_results: list[dict[str, Any]] = []
    for shard_text, occ, shard_digest in canonical_shards:
        task_id = f"map:{shard_digest[:12]}"
        output = (
            _invoke_arity(map_fn, shard_text, anchor_digest)
            if map_fn is not None
            else {
                "shard": shard_text,
                "anchor_digest": anchor_digest,
                "shard_digest": shard_digest,
            }
        )
        map_tasks.append(
            {
                "id": task_id,
                "reads": [f"anchor:{anchor_digest}", f"shard:{shard_digest}"],
                "writes": [f"map_out:{shard_digest}"],
                "depends_on": [],
                "metadata": {
                    "phase": "map",
                    "shard": shard_text,
                    "occurrence": occ,
                    "shard_digest": shard_digest,
                    "anchor_digest": anchor_digest,
                },
            }
        )
        raw_results.append(
            {
                "task_id": task_id,
                "shard": shard_text,
                "occurrence": occ,
                "shard_digest": shard_digest,
                "anchor_digest": anchor_digest,
                "output": output,
            }
        )

    map_nodes = TaxonomyEngine._python_plan_waves(
        map_tasks,
        max_depth=2,
        max_parallel_per_wave=max_parallel_per_wave,
    )

    sorted_results = sorted(
        raw_results,
        key=lambda item: (
            _canonical_sort_key(item["output"]),
            str(item["shard"]),
            int(item["occurrence"]),
            str(item["shard_digest"]),
        ),
    )
    canonical_outputs = [item["output"] for item in sorted_results]
    reduced_value = (
        _invoke_arity(reduce_fn, canonical_outputs, anchor_digest)
        if reduce_fn is not None
        else list(canonical_outputs)
    )
    reduce_digest = hashlib.sha256(
        json.dumps(
            {"anchor_digest": anchor_digest, "outputs": canonical_outputs},
            sort_keys=True,
            ensure_ascii=True,
            default=str,
        ).encode()
    ).hexdigest()

    max_map_wave = max((n.wave_index for n in map_nodes), default=-1)
    reduce_node = WaveNode(
        id=f"reduce:{anchor_digest[:12]}",
        wave_index=max_map_wave + 1,
        reads=tuple(f"map_out:{item['shard_digest']}" for item in sorted_results),
        writes=(f"reduce_out:{anchor_digest}",),
        depends_on=tuple(n.id for n in map_nodes),
        metadata={
            "phase": "reduce",
            "anchor_digest": anchor_digest,
            "shard_count": len(sorted_results),
            "reduce_digest": reduce_digest,
        },
    )
    all_nodes = [*map_nodes, reduce_node]

    return {
        "anchor_spec": anchor_spec,
        "anchor_digest": anchor_digest,
        "shard_count": len(sorted_results),
        "shards": [item["shard"] for item in sorted_results],
        "map_tasks": map_tasks,
        "map_outputs": canonical_outputs,
        "shard_results": sorted_results,
        "reduced": reduced_value,
        "reduce_digest": reduce_digest,
        "waves": [n.to_dict() for n in all_nodes],
    }
