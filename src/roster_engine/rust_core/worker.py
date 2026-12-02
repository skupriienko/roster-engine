from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess  # noqa: S404  # nosec B404
import threading
from pathlib import Path
from typing import IO, Any

from .fallback import diff_rgba_py, plan_waves_py, score_routes_py

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def _find_binary() -> Path | None:
    """Discover the ``roster-rs`` worker binary path if available."""
    env_bin = os.environ.get("ROSTER_RS_BIN", "").strip()
    if env_bin:
        candidate = Path(env_bin)
        if _is_executable_file(candidate):
            return candidate

    for rel_path in (
        _REPO_ROOT / "rust" / "target" / "release" / "roster-rs",
        _REPO_ROOT / "rust" / "target" / "debug" / "roster-rs",
    ):
        if _is_executable_file(rel_path):
            return rel_path

    which_bin = shutil.which("roster-rs")
    if which_bin:
        candidate = Path(which_bin)
        if _is_executable_file(candidate):
            return candidate

    return None


def _read_exact(stream: IO[bytes], length: int) -> bytes:
    """Read exactly ``length`` bytes from a binary stream or raise EOFError."""
    chunks: list[bytes] = []
    remaining = length
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            raise EOFError(f"Unexpected EOF from worker stdout (expected {remaining} more bytes)")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class RustWorkerClient:
    """Persistent length-prefixed JSON subprocess client for ``roster-rs --worker``."""

    def __init__(self, bin_path: Path | str | None = None) -> None:
        self._explicit_bin_path: Path | None = Path(bin_path) if bin_path is not None else None
        self._active_bin_path: Path | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()

    @property
    def bin_path(self) -> Path | None:
        """Return the resolved binary path used by this client."""
        if self._explicit_bin_path is not None:
            return self._explicit_bin_path
        return self._active_bin_path

    def _resolve_bin(self) -> Path:
        path = self._explicit_bin_path if self._explicit_bin_path is not None else _find_binary()
        if path is None or not _is_executable_file(path):
            raise FileNotFoundError("roster-rs binary is unavailable")
        return path

    def _ensure_started_locked(self) -> subprocess.Popen[bytes]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc

        self._close_locked()
        bin_path = self._resolve_bin()
        proc = subprocess.Popen(  # noqa: S603  # nosec B603
            [str(bin_path), "--worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self._proc = proc
        self._active_bin_path = bin_path
        return proc

    def _close_locked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        try:
            if proc.stdout is not None:
                proc.stdout.close()
        except OSError:
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except (OSError, subprocess.TimeoutExpired):
                    pass

    def close(self) -> None:
        """Terminate the underlying worker subprocess and release pipes."""
        with self._lock:
            self._close_locked()

    def __enter__(self) -> RustWorkerClient:
        with self._lock:
            self._ensure_started_locked()
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()

    def call(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Send a single JSON request to the worker and return its parsed JSON response."""
        payload_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        frame = f"{len(payload_bytes)}\n".encode("ascii") + payload_bytes

        with self._lock:
            proc = self._ensure_started_locked()
            if proc.stdin is None or proc.stdout is None:
                self._close_locked()
                raise RuntimeError("Worker pipes are closed")
            try:
                proc.stdin.write(frame)
                proc.stdin.flush()

                header_line = proc.stdout.readline()
                if not header_line:
                    raise EOFError("Worker closed stdout while reading length header")
                resp_len = int(header_line.strip())
                if resp_len < 0:
                    raise ValueError(f"Invalid negative response length: {resp_len}")

                resp_bytes = _read_exact(proc.stdout, resp_len)
            except Exception:
                self._close_locked()
                raise

        decoded = json.loads(resp_bytes.decode("utf-8"))
        if not isinstance(decoded, dict):
            raise ValueError("Worker response must be a JSON object")
        if not decoded.get("ok", False):
            raise RuntimeError(str(decoded.get("error", "Unknown worker error")))
        return decoded

    def score_routes(self, prompt: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Invoke ``score_routes`` on the Rust worker."""
        resp = self.call(
            {
                "op": "score_routes",
                "prompt": prompt,
                "candidates": candidates,
            }
        )
        results = resp.get("results")
        if not isinstance(results, list):
            raise ValueError("Missing 'results' list in worker response")
        return [{"id": str(item["id"]), "score": float(item["score"])} for item in results]

    def plan_waves(
        self,
        tasks: list[dict[str, Any]],
        max_depth: int = 5,
        max_parallel_per_wave: int = 4,
    ) -> dict[str, Any]:
        """Invoke ``plan_waves`` on the Rust worker."""
        resp = self.call(
            {
                "op": "plan_waves",
                "tasks": tasks,
                "max_depth": max_depth,
                "max_parallel_per_wave": max_parallel_per_wave,
            }
        )
        return {
            "parallel_safe": bool(resp["parallel_safe"]),
            "conflicts": list(resp["conflicts"]),
            "waves": list(resp["waves"]),
            "depth_violations": list(resp["depth_violations"]),
        }

    def diff_rgba(
        self,
        width: int,
        height: int,
        before_hex: str,
        after_hex: str,
    ) -> dict[str, Any]:
        """Invoke ``diff_rgba`` on the Rust worker."""
        resp = self.call(
            {
                "op": "diff_rgba",
                "width": width,
                "height": height,
                "before_hex": before_hex,
                "after_hex": after_hex,
            }
        )
        bbox = resp.get("changed_bbox")
        return {
            "mismatch_ratio": float(resp["mismatch_ratio"]),
            "mean_abs_delta": float(resp["mean_abs_delta"]),
            "changed_bbox": [int(v) for v in bbox] if bbox is not None else None,
            "block_ssim": float(resp["block_ssim"]),
        }


_CLIENT_LOCK = threading.Lock()
_SHARED_CLIENT: RustWorkerClient | None = None


def _get_shared_client() -> RustWorkerClient | None:
    """Return a shared ``RustWorkerClient`` matching the currently discovered binary."""
    global _SHARED_CLIENT
    bin_path = _find_binary()
    if bin_path is None:
        return None

    with _CLIENT_LOCK:
        if _SHARED_CLIENT is not None and _SHARED_CLIENT.bin_path != bin_path:
            _SHARED_CLIENT.close()
            _SHARED_CLIENT = None
        if _SHARED_CLIENT is None:
            _SHARED_CLIENT = RustWorkerClient(bin_path=bin_path)
        return _SHARED_CLIENT


def close_worker() -> None:
    """Shut down the shared ``RustWorkerClient`` subprocess if running."""
    global _SHARED_CLIENT
    with _CLIENT_LOCK:
        if _SHARED_CLIENT is not None:
            _SHARED_CLIENT.close()
            _SHARED_CLIENT = None


atexit.register(close_worker)


def is_rust_available() -> bool:
    """Return True if an executable ``roster-rs`` worker binary can be discovered."""
    return _find_binary() is not None


def score_routes_rust(prompt: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score routes via ``roster-rs --worker``, falling back to Python on failure."""
    client = _get_shared_client()
    if client is None:
        return score_routes_py(prompt, candidates)
    try:
        return client.score_routes(prompt, candidates)
    except (OSError, EOFError, ValueError, KeyError, TypeError, RuntimeError, json.JSONDecodeError):
        return score_routes_py(prompt, candidates)


def plan_waves_rust(
    tasks: list[dict[str, Any]],
    max_depth: int = 5,
    max_parallel_per_wave: int = 4,
) -> dict[str, Any]:
    """Plan execution waves via ``roster-rs --worker``, falling back to Python on failure."""
    client = _get_shared_client()
    if client is None:
        return plan_waves_py(tasks, max_depth=max_depth, max_parallel_per_wave=max_parallel_per_wave)
    try:
        return client.plan_waves(tasks, max_depth=max_depth, max_parallel_per_wave=max_parallel_per_wave)
    except (OSError, EOFError, ValueError, KeyError, TypeError, RuntimeError, json.JSONDecodeError):
        return plan_waves_py(tasks, max_depth=max_depth, max_parallel_per_wave=max_parallel_per_wave)


def diff_rgba_rust(width: int, height: int, before_hex: str, after_hex: str) -> dict[str, Any]:
    """Diff two RGBA frames via ``roster-rs --worker``, falling back to Python on failure."""
    client = _get_shared_client()
    if client is None:
        return diff_rgba_py(width, height, before_hex, after_hex)
    try:
        return client.diff_rgba(width, height, before_hex, after_hex)
    except (OSError, EOFError, ValueError, KeyError, TypeError, RuntimeError, json.JSONDecodeError):
        return diff_rgba_py(width, height, before_hex, after_hex)
