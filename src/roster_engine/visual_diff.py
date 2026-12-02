from __future__ import annotations

import importlib
import shutil
import subprocess  # nosec B404
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from roster_engine.models import VisualDiffReceipt


def diff_rgba_buffers(
    before: bytes,
    after: bytes,
    width: int,
    height: int,
    threshold: float = 0.01,
) -> VisualDiffReceipt:
    """Compare two RGBA byte buffers and return a VisualDiffReceipt."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Image dimensions must be positive, got {width}x{height}.")
    if threshold < 0.0:
        raise ValueError(f"Threshold must be non-negative, got {threshold}.")

    total_pixels = width * height
    expected_len = total_pixels * 4
    if len(before) != expected_len:
        raise ValueError(
            f"'before' buffer length {len(before)} does not match expected {expected_len} bytes."
        )
    if len(after) != expected_len:
        raise ValueError(
            f"'after' buffer length {len(after)} does not match expected {expected_len} bytes."
        )

    native_receipt = _try_native_diff(before, after, width, height, threshold)
    if native_receipt is not None:
        return native_receipt

    diff_pixels = 0
    for offset in range(0, expected_len, 4):
        if before[offset : offset + 4] != after[offset : offset + 4]:
            diff_pixels += 1

    diff_ratio = diff_pixels / total_pixels
    return VisualDiffReceipt(
        width=width,
        height=height,
        total_pixels=total_pixels,
        diff_pixels=diff_pixels,
        diff_ratio=diff_ratio,
        threshold=threshold,
        passed=diff_ratio <= threshold,
        backend="python",
    )


def _try_native_diff(
    before: bytes,
    after: bytes,
    width: int,
    height: int,
    threshold: float,
) -> VisualDiffReceipt | None:
    try:
        native_mod: Any = importlib.import_module("roster_engine.rust_core")
    except ImportError:
        return None

    diff_fn = getattr(native_mod, "diff_rgba_rust", None)
    if not callable(diff_fn):
        return None

    result = diff_fn(width, height, before.hex(), after.hex())
    if isinstance(result, VisualDiffReceipt):
        return result
    if isinstance(result, dict):
        mismatch = float(result.get("mismatch_ratio", 0.0))
        total_pixels = width * height
        diff_pixels = round(mismatch * total_pixels)
        raw_bbox = result.get("changed_bbox")
        bbox: list[int] | None = None
        if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) == 4:
            bbox = [int(raw_bbox[0]), int(raw_bbox[1]), int(raw_bbox[2]), int(raw_bbox[3])]
        return VisualDiffReceipt(
            width=width,
            height=height,
            total_pixels=total_pixels,
            diff_pixels=diff_pixels,
            diff_ratio=round(mismatch, 6),
            threshold=threshold,
            passed=mismatch <= threshold,
            backend="rust",
            metadata={
                "mean_abs_delta": round(float(result.get("mean_abs_delta", 0.0)), 6),
                "block_ssim": round(float(result.get("block_ssim", 1.0)), 6),
                "changed_bbox": bbox,
            },
        )
    return None


def _read_ppm_as_rgba(path: Path) -> tuple[bytes, int, int]:
    raw = path.read_bytes()
    idx = 0
    length = len(raw)
    tokens: list[str] = []

    while len(tokens) < 4 and idx < length:
        byte = raw[idx : idx + 1]
        if byte in (b" ", b"\t", b"\r", b"\n"):
            idx += 1
            continue
        if byte == b"#":
            newline = raw.find(b"\n", idx)
            idx = length if newline == -1 else newline + 1
            continue
        start = idx
        while idx < length and raw[idx : idx + 1] not in (b" ", b"\t", b"\r", b"\n", b"#"):
            idx += 1
        tokens.append(raw[start:idx].decode("ascii"))

    if len(tokens) != 4 or tokens[0] != "P6":
        raise ValueError(f"Unsupported or invalid P6 PPM header in {path}.")

    width = int(tokens[1])
    height = int(tokens[2])
    maxval = int(tokens[3])
    if width <= 0 or height <= 0:
        raise ValueError(f"PPM dimensions must be positive in {path}, got {width}x{height}.")
    if not (1 <= maxval <= 255):
        raise ValueError(f"Only 8-bit PPM maxval (1..255) is supported, got {maxval}.")

    if idx >= length or raw[idx : idx + 1] not in (b" ", b"\t", b"\r", b"\n"):
        raise ValueError(f"Missing single whitespace delimiter after PPM header in {path}.")
    idx += 1

    expected_rgb = width * height * 3
    rgb_data = raw[idx:]
    if len(rgb_data) != expected_rgb:
        raise ValueError(
            f"PPM pixel payload size {len(rgb_data)} does not match expected {expected_rgb} bytes."
        )

    rgba = bytearray(width * height * 4)
    src = 0
    dst = 0
    while src < expected_rgb:
        rgba[dst] = rgb_data[src]
        rgba[dst + 1] = rgb_data[src + 1]
        rgba[dst + 2] = rgb_data[src + 2]
        rgba[dst + 3] = 255
        src += 3
        dst += 4
    return bytes(rgba), width, height


def compare_ppm_files(
    before_path: str | Path,
    after_path: str | Path,
    threshold: float = 0.01,
) -> VisualDiffReceipt:
    """Load two P6 binary PPM files and compare their pixel buffers."""
    before_file = Path(before_path)
    after_file = Path(after_path)

    before_rgba, w1, h1 = _read_ppm_as_rgba(before_file)
    after_rgba, w2, h2 = _read_ppm_as_rgba(after_file)
    if (w1, h1) != (w2, h2):
        raise ValueError(
            f"PPM dimensions do not match: {w1}x{h1} vs {w2}x{h2}."
        )

    receipt = diff_rgba_buffers(before_rgba, after_rgba, w1, h1, threshold=threshold)
    return VisualDiffReceipt(
        width=receipt.width,
        height=receipt.height,
        total_pixels=receipt.total_pixels,
        diff_pixels=receipt.diff_pixels,
        diff_ratio=receipt.diff_ratio,
        threshold=receipt.threshold,
        passed=receipt.passed,
        backend=receipt.backend,
        metadata={
            **receipt.metadata,
            "before_path": str(before_file),
            "after_path": str(after_file),
        },
    )


def run_playwright_pair(url: str, out_dir: str | Path) -> tuple[Path, Path]:
    """Capture before/after screenshots for a URL using Playwright CLI without shell invocation."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Invalid HTTP(S) URL for screenshot capture: {url!r}")

    npx_bin = shutil.which("npx")
    if npx_bin is None:
        raise FileNotFoundError("Executable 'npx' was not found in PATH.")

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    before_path = target_dir / "before.png"
    after_path = target_dir / "after.png"

    for destination in (before_path, after_path):
        cmd = [
            npx_bin,
            "--no-install",
            "playwright",
            "screenshot",
            parsed.geturl(),
            str(destination),
        ]
        subprocess.run(  # noqa: S603  # nosec B603
            cmd,
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )

    return before_path, after_path


def format_visual_receipt(receipt: VisualDiffReceipt) -> str:
    """Format a VisualDiffReceipt into a bounded summary strictly <= 1500 characters."""
    status = "PASS" if receipt.passed else "FAIL"
    summary = (
        f"[VisualDiff:{status}] {receipt.width}x{receipt.height} "
        f"diff={receipt.diff_pixels}/{receipt.total_pixels} "
        f"({receipt.diff_ratio:.4%}, threshold={receipt.threshold:.4%}, "
        f"backend={receipt.backend})"
    )
    if len(summary) > 1500:
        return summary[:1500]
    return summary
