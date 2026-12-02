from __future__ import annotations

import json
import random
from typing import Any

import pytest

from roster_engine.arbitration import DialecticalArbiter
from roster_engine.guards import ConductorBloatBreaker, ScoutDownshiftGuard
from roster_engine.models import RiskDoor, VisualDiffReceipt
from roster_engine.visual_diff import diff_rgba_buffers

try:
    import atheris
except ImportError:  # pragma: no cover - optional fuzzing runtime
    atheris = None  # type: ignore[assignment]


class _FallbackFuzzedDataProvider:
    """Deterministic byte-consuming fallback when atheris is unavailable."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._offset = 0

    def remaining_bytes(self) -> int:
        return max(0, len(self._data) - self._offset)

    def ConsumeBytes(self, count: int) -> bytes:  # noqa: N802
        if count <= 0:
            return b""
        chunk = self._data[self._offset : self._offset + count]
        self._offset += len(chunk)
        return chunk

    def ConsumeIntInRange(self, min_val: int, max_val: int) -> int:  # noqa: N802
        if min_val >= max_val:
            return min_val
        span = max_val - min_val + 1
        raw = int.from_bytes(self.ConsumeBytes(4), "little", signed=False)
        return min_val + (raw % span)

    def ConsumeUnicodeNoSurrogates(self, count: int) -> str:  # noqa: N802
        raw = self.ConsumeBytes(max(0, count))
        return raw.decode("utf-8", errors="ignore")

    def ConsumeBool(self) -> bool:  # noqa: N802
        raw = self.ConsumeBytes(1)
        return bool(raw and (raw[0] & 1))

    def ConsumeFloat(self) -> float:  # noqa: N802
        raw = self.ConsumeBytes(4)
        val = int.from_bytes(raw, "little", signed=False)
        return (val % 10_000) / 100.0

    def PickValueInList(self, values: list[Any]) -> Any:  # noqa: N802
        idx = self.ConsumeIntInRange(0, len(values) - 1)
        return values[idx]


def _make_fdp(data: bytes) -> Any:
    if atheris is not None:
        return atheris.FuzzedDataProvider(data)
    return _FallbackFuzzedDataProvider(data)


def TestOneInput(data: bytes) -> None:  # noqa: N802
    """Atheris-compatible fuzz target for guards, arbitration, and visual diff."""
    fdp = _make_fdp(data)

    # 1. Fuzz ConductorBloatBreaker.parse_quota_snapshot
    raw_json = fdp.ConsumeUnicodeNoSurrogates(128)
    if not raw_json and data:
        raw_json = data.decode("utf-8", errors="replace")
    try:
        snapshot = ConductorBloatBreaker.parse_quota_snapshot(raw_json)
        assert 0.0 <= snapshot.used_pct <= 100.0 or snapshot.used_pct != snapshot.used_pct
    except (ValueError, TypeError, OverflowError, RecursionError):
        pass

    # 2. Fuzz ScoutDownshiftGuard.evaluate_pretooluse_hook with structured and JSON payloads
    structured_payload: dict[str, Any] = {
        "tool_input": {
            "agent_type": fdp.ConsumeUnicodeNoSurrogates(32),
            "model": fdp.ConsumeUnicodeNoSurrogates(24),
            "file_count": fdp.ConsumeIntInRange(-5, 25),
            "intent": fdp.ConsumeUnicodeNoSurrogates(48),
        }
    }
    hook_res = ScoutDownshiftGuard.evaluate_pretooluse_hook(structured_payload)
    assert hook_res["decision"] == "allow"

    try:
        decoded = json.loads(raw_json)
    except (ValueError, RecursionError):
        decoded = None
    if isinstance(decoded, dict):
        try:
            res = ScoutDownshiftGuard.evaluate_pretooluse_hook(decoded)
            assert res["decision"] == "allow"
        except (ValueError, TypeError, OverflowError):
            pass

    # 3. Fuzz DialecticalArbiter.arbitrate
    proposal = fdp.ConsumeUnicodeNoSurrogates(48)
    obj_count = fdp.ConsumeIntInRange(0, 6)
    objections = [fdp.ConsumeUnicodeNoSurrogates(24) for _ in range(obj_count)]
    door_type = fdp.PickValueInList([RiskDoor.READ_ONLY, RiskDoor.TWO_WAY_DOOR, RiskDoor.ONE_WAY_DOOR])
    round_num = fdp.ConsumeIntInRange(-3, 5)
    max_rounds = fdp.ConsumeIntInRange(-3, 5)
    verdict = DialecticalArbiter.arbitrate(
        proposal=proposal,
        objections=objections,
        door_type=door_type,
        round_num=round_num,
        max_rounds=max_rounds,
    )
    assert verdict["status"] in {"WAITING_HUMAN", "AUTO_RESOLVED"}

    # 4. Fuzz diff_rgba_buffers (both arbitrary buffer lengths and valid bounded dimensions)
    width = fdp.ConsumeIntInRange(-2, 8)
    height = fdp.ConsumeIntInRange(-2, 8)
    raw_threshold = fdp.ConsumeFloat()
    threshold = raw_threshold if raw_threshold == raw_threshold else 0.01
    before_arb = fdp.ConsumeBytes(32)
    after_arb = fdp.ConsumeBytes(32)
    try:
        receipt = diff_rgba_buffers(before_arb, after_arb, width, height, threshold=threshold)
        assert isinstance(receipt, VisualDiffReceipt)
    except ValueError:
        pass

    valid_w = fdp.ConsumeIntInRange(1, 6)
    valid_h = fdp.ConsumeIntInRange(1, 6)
    expected_len = valid_w * valid_h * 4
    seed_bytes = fdp.ConsumeBytes(expected_len * 2)
    padded = (seed_bytes + b"\x00" * (expected_len * 2))[: expected_len * 2]
    before_valid = padded[:expected_len]
    after_valid = padded[expected_len : expected_len * 2]
    receipt_valid = diff_rgba_buffers(
        before_valid,
        after_valid,
        valid_w,
        valid_h,
        threshold=abs(threshold) if abs(threshold) < 1e9 else 0.5,
    )
    assert receipt_valid.total_pixels == valid_w * valid_h


_CORPUS: list[bytes] = [
    b"",
    b"\x00" * 64,
    b"\xff" * 128,
    b'{"provider": "anthropic", "model": "claude", "used_pct": 80.0}',
    b'{"quotas": [{"used": 4, "limit": 5, "provider": "google"}]}',
    b'[{"usage": {"remaining_pct": 20.0}}]',
    b'{"used_pct": -10, "remaining_pct": 200}',
    b'{"used_pct": "not_a_number"}',
    b'{"tool_input": {"TypeName": "scout", "Model": "pro", "file_count": 4}}',
    b'{"agent_type": "researcher", "file_count": "bad"}',
    b"[]",
    b"null",
    b"12345",
    b'{"used": 1, "limit": 0}',
    b"\x80\x81\xfe\xff" * 24,
    bytes(range(256)),
]


@pytest.mark.parametrize("payload", _CORPUS)
def test_fuzz_corpus_smoke(payload: bytes) -> None:
    """Fast deterministic corpus smoke test covering edge-case inputs."""
    TestOneInput(payload)


@pytest.mark.fuzz_long
def test_fuzz_long_loop() -> None:
    """Extended deterministic fuzz loop (skipped by mutmut via -m 'not fuzz_long')."""
    rng = random.Random(20261202)  # noqa: S311
    for _ in range(2500):
        size = rng.randint(0, 256)
        payload = rng.randbytes(size)
        TestOneInput(payload)
