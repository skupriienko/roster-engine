from __future__ import annotations

import math
from typing import Any


def _tokenize(text: str) -> list[str]:
    """Split text into lowercase alphanumeric tokens."""
    tokens: list[str] = []
    current: list[str] = []
    for ch in text:
        if ch.isalnum():
            current.append(ch.lower())
        elif current:
            tokens.append("".join(current))
            current.clear()
    if current:
        tokens.append("".join(current))
    return tokens


def score_routes_py(prompt: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score route candidates against a prompt using BM25 plus tag boost.

    Uses BM25 (k1=1.5, b=0.75) over lowercase alphanumeric tokens of ``text``
    plus a ``1.5 * idf`` boost for each query token present in ``tags``.
    Results are sorted descending by ``score`` and ascending by ``id``.
    """
    if not candidates:
        return []

    query_tokens = sorted(set(_tokenize(prompt)))
    if not query_tokens:
        empty_results = [{"id": str(cand.get("id", "")), "score": 0.0} for cand in candidates]
        empty_results.sort(key=lambda item: str(item["id"]))
        return empty_results

    k1 = 1.5
    b = 0.75
    n_docs = float(len(candidates))

    text_toks_per_doc: list[list[str]] = []
    tag_toks_per_doc: list[set[str]] = []
    total_dl = 0

    for cand in candidates:
        t_toks = _tokenize(str(cand.get("text", "")))
        total_dl += len(t_toks)
        text_toks_per_doc.append(t_toks)

        raw_tags = cand.get("tags") or []
        tags_set: set[str] = set()
        for tag in raw_tags:
            tags_set.update(_tokenize(str(tag)))
        tag_toks_per_doc.append(tags_set)

    avgdl = 1.0 if total_dl == 0 else float(total_dl) / n_docs

    df_map: dict[str, int] = {}
    for q in query_tokens:
        df = 0
        for i in range(len(candidates)):
            if q in text_toks_per_doc[i] or q in tag_toks_per_doc[i]:
                df += 1
        df_map[q] = df

    results: list[dict[str, Any]] = []
    for i, cand in enumerate(candidates):
        dl = float(len(text_toks_per_doc[i]))
        tf_map: dict[str, int] = {}
        for tok in text_toks_per_doc[i]:
            tf_map[tok] = tf_map.get(tok, 0) + 1

        score = 0.0
        for q in query_tokens:
            df_val = float(df_map.get(q, 0))
            idf = math.log((n_docs - df_val + 0.5) / (df_val + 0.5) + 1.0)

            tf = float(tf_map.get(q, 0))
            if tf > 0.0:
                denom = tf + k1 * (1.0 - b + b * dl / avgdl)
                score += idf * (tf * (k1 + 1.0)) / denom
            if q in tag_toks_per_doc[i]:
                score += 1.5 * idf

        results.append({"id": str(cand.get("id", "")), "score": score})

    results.sort(key=lambda item: (-float(item["score"]), str(item["id"])))
    return results


def plan_waves_py(
    tasks: list[dict[str, Any]],
    max_depth: int = 5,
    max_parallel_per_wave: int = 4,
) -> dict[str, Any]:
    """Plan deterministic execution waves and check Bernstein conflicts and depth limits."""
    depth_violations: list[dict[str, Any]] = []
    task_map: dict[str, dict[str, Any]] = {}

    for task in tasks:
        task_id = str(task.get("task_id", ""))
        depth = int(task.get("depth", 0))
        if depth < 0 or depth > max_depth:
            depth_violations.append(
                {
                    "task_id": task_id,
                    "depth": depth,
                    "max_depth": max_depth,
                }
            )
        task_map[task_id] = {
            "task_id": task_id,
            "reads": [str(r) for r in (task.get("reads") or [])],
            "writes": [str(w) for w in (task.get("writes") or [])],
            "depends_on": [str(d) for d in (task.get("depends_on") or [])],
            "depth": depth,
        }

    depth_violations.sort(key=lambda item: str(item["task_id"]))

    sorted_ids = sorted(task_map.keys())
    in_degree: dict[str, int] = {tid: 0 for tid in sorted_ids}
    dependents: dict[str, list[str]] = {tid: [] for tid in sorted_ids}

    for tid in sorted_ids:
        seen_deps: set[str] = set()
        for dep in task_map[tid]["depends_on"]:
            if dep != tid and dep in task_map and dep not in seen_deps:
                seen_deps.add(dep)
                in_degree[tid] += 1
                dependents[dep].append(tid)

    waves: list[list[str]] = []
    scheduled_count = 0

    while True:
        ready = [tid for tid in sorted(in_degree.keys()) if in_degree[tid] == 0]
        if not ready:
            break

        for tid in ready:
            del in_degree[tid]

        chunk_size = len(ready) if max_parallel_per_wave <= 0 else max_parallel_per_wave
        for idx in range(0, len(ready), chunk_size):
            waves.append(ready[idx : idx + chunk_size])

        for tid in ready:
            scheduled_count += 1
            for child in dependents.get(tid, []):
                if child in in_degree:
                    in_degree[child] -= 1

    has_cycle = scheduled_count < len(task_map)

    conflicts: list[dict[str, str]] = []
    for wave in waves:
        for i in range(len(wave)):
            for j in range(i + 1, len(wave)):
                ta = task_map[wave[i]]
                tb = task_map[wave[j]]

                ra = set(ta["reads"])
                wa = set(ta["writes"])
                rb = set(tb["reads"])
                wb = set(tb["writes"])

                for res in sorted(wa & wb):
                    conflicts.append(
                        {
                            "task_a": ta["task_id"],
                            "task_b": tb["task_id"],
                            "kind": "WAW",
                            "resource": res,
                        }
                    )
                for res in sorted(ra & wb):
                    conflicts.append(
                        {
                            "task_a": ta["task_id"],
                            "task_b": tb["task_id"],
                            "kind": "WAR",
                            "resource": res,
                        }
                    )
                for res in sorted(wa & rb):
                    conflicts.append(
                        {
                            "task_a": ta["task_id"],
                            "task_b": tb["task_id"],
                            "kind": "RAW",
                            "resource": res,
                        }
                    )

    conflicts.sort(key=lambda c: (c["task_a"], c["task_b"], c["kind"], c["resource"]))
    parallel_safe = not conflicts and not depth_violations and not has_cycle

    return {
        "parallel_safe": parallel_safe,
        "conflicts": conflicts,
        "waves": waves,
        "depth_violations": depth_violations,
    }


def _decode_hex_bytes(hex_str: str, expected_bytes: int) -> bytes:
    """Decode strict hex string (without whitespace) into exact byte count."""
    if len(hex_str) != expected_bytes * 2:
        raise ValueError(
            f"Hex length {len(hex_str)} does not match expected {expected_bytes * 2} ({expected_bytes} bytes)"
        )
    if any(ch.isspace() for ch in hex_str):
        raise ValueError("Hex string must not contain whitespace")
    return bytes.fromhex(hex_str)


def _compute_block_ssim(width: int, height: int, lum_a: list[float], lum_b: list[float]) -> float:
    """Compute average SSIM across 8x8 (or smaller edge-clipped) luminance blocks."""
    c1 = 6.5025
    c2 = 58.5225

    step_x = width if width < 8 else 8
    step_y = height if height < 8 else 8

    ssim_sum = 0.0
    block_count = 0

    for by in range(0, height, step_y):
        y_end = min(by + step_y, height)
        for bx in range(0, width, step_x):
            x_end = min(bx + step_x, width)
            count = 0
            sum_a = 0.0
            sum_b = 0.0

            for y in range(by, y_end):
                row = y * width
                for x in range(bx, x_end):
                    idx = row + x
                    sum_a += lum_a[idx]
                    sum_b += lum_b[idx]
                    count += 1

            n = float(count)
            mu_a = sum_a / n
            mu_b = sum_b / n

            var_a = 0.0
            var_b = 0.0
            cov = 0.0

            for y in range(by, y_end):
                row = y * width
                for x in range(bx, x_end):
                    idx = row + x
                    da = lum_a[idx] - mu_a
                    db = lum_b[idx] - mu_b
                    var_a += da * da
                    var_b += db * db
                    cov += da * db

            var_a /= n
            var_b /= n
            cov /= n

            num = (2.0 * mu_a * mu_b + c1) * (2.0 * cov + c2)
            den = (mu_a * mu_a + mu_b * mu_b + c1) * (var_a + var_b + c2)
            ssim_sum += 1.0 if den == 0.0 else num / den
            block_count += 1

    if block_count == 0:
        return 1.0
    return ssim_sum / float(block_count)


def diff_rgba_py(width: int, height: int, before_hex: str, after_hex: str) -> dict[str, Any]:
    """Compare two hex-encoded RGBA frames and return mismatch, delta, bbox, and block SSIM."""
    if width <= 0 or height <= 0:
        raise ValueError("Width and height must be > 0")

    total_pixels = width * height
    expected_bytes = total_pixels * 4

    before = _decode_hex_bytes(before_hex, expected_bytes)
    after = _decode_hex_bytes(after_hex, expected_bytes)

    changed_pixels = 0
    sum_abs_delta = 0
    min_x = width
    min_y = height
    max_x = 0
    max_y = 0

    lum_a: list[float] = [0.0] * total_pixels
    lum_b: list[float] = [0.0] * total_pixels

    for y in range(height):
        for x in range(width):
            pix_idx = y * width + x
            idx = pix_idx * 4
            r1, g1, b1, a1 = before[idx], before[idx + 1], before[idx + 2], before[idx + 3]
            r2, g2, b2, a2 = after[idx], after[idx + 1], after[idx + 2], after[idx + 3]

            if r1 != r2 or g1 != g2 or b1 != b2 or a1 != a2:
                changed_pixels += 1
                if x < min_x:
                    min_x = x
                if y < min_y:
                    min_y = y
                if x > max_x:
                    max_x = x
                if y > max_y:
                    max_y = y

            sum_abs_delta += abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2) + abs(a1 - a2)
            lum_a[pix_idx] = 0.299 * r1 + 0.587 * g1 + 0.114 * b1
            lum_b[pix_idx] = 0.299 * r2 + 0.587 * g2 + 0.114 * b2

    mismatch_ratio = float(changed_pixels) / float(total_pixels)
    mean_abs_delta = float(sum_abs_delta) / (float(expected_bytes) * 255.0)
    changed_bbox: list[int] | None = [min_x, min_y, max_x, max_y] if changed_pixels > 0 else None
    block_ssim = _compute_block_ssim(width, height, lum_a, lum_b)

    return {
        "mismatch_ratio": mismatch_ratio,
        "mean_abs_delta": mean_abs_delta,
        "changed_bbox": changed_bbox,
        "block_ssim": block_ssim,
    }
