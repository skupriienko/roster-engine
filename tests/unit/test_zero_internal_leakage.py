from __future__ import annotations

from pathlib import Path

import pytest

_RAW_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = _RAW_ROOT.parent if _RAW_ROOT.name == "mutants" else _RAW_ROOT
THIS_FILE = Path(__file__).resolve()

SCAN_EXTENSIONS: frozenset[str] = frozenset({".py", ".rs", ".toml", ".md", ".txt", ".json", ".yaml"})

SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "mutants",
    }
)

FORBIDDEN_LEAKAGE_TOKENS: tuple[str, ...] = (
    "tok" + "qor",
    "vue" + "_bot",
    "vue.gov." + "ua",
    "е-" + "ВУЕ",
    "/home/" + "serhii",
    "kupriienko." + "serhii" + "@" + "gmail.com",
)

FORBIDDEN_FFI_TOKENS: tuple[str, ...] = (
    "extern " + '"C"',
    "cdy" + "lib",
    "cty" + "pes",
    "py" + "o3",
    "un" + "safe ",
)


def _should_skip(path: Path) -> bool:
    if (
        path.resolve() == THIS_FILE
        or path.name in {"test_zero_internal_leakage.py", "mutmut-stats.json"}
        or path.name.endswith(".meta")
    ):
        return True
    rel = path.relative_to(REPO_ROOT)
    parts = rel.parts
    if any(part in SKIP_DIR_NAMES for part in parts):
        return True
    return len(parts) >= 2 and parts[0] == "rust" and parts[1] == "target"


def _iter_scannable_files() -> list[Path]:
    files: list[Path] = []
    for path in sorted(REPO_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in SCAN_EXTENSIONS:
            continue
        if _should_skip(path):
            continue
        files.append(path)
    return files


def test_repository_has_scannable_files() -> None:
    files = _iter_scannable_files()
    assert len(files) >= 10
    assert any(p.name == "pyproject.toml" for p in files)
    assert any(p.suffix == ".rs" for p in files)


@pytest.mark.parametrize("token", FORBIDDEN_LEAKAGE_TOKENS)
def test_zero_internal_leakage(token: str) -> None:
    offenders: list[str] = []
    token_lower = token.lower()
    for path in _iter_scannable_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if token_lower in text.lower():
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == [], f"Forbidden internal leakage token found in: {offenders}"


@pytest.mark.parametrize("token", FORBIDDEN_FFI_TOKENS)
def test_zero_forbidden_ffi_tokens(token: str) -> None:
    offenders: list[str] = []
    for path in _iter_scannable_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if token in text:
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == [], f"Forbidden FFI/raw-memory token found in: {offenders}"
