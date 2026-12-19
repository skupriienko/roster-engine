from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any

import pytest

from roster_engine.cli import main as cli_main
from roster_engine.exporters import SUPPORTED_HOST_FORMATS
from roster_engine.mcp_server import (
    MAX_SESSIONS,
    MAX_STDIN_LINE_BYTES,
    SERVER_INFO,
    SUPPORTED_PROTOCOL_VERSIONS,
    TOOL_DEFINITIONS,
    handle_jsonrpc_message,
    run_stdio_server,
    session_registry,
)
from roster_engine.presets import SQUAD_PRESETS, build_default_registry
from roster_engine.taxonomy import TaxonomyEngine

EXPECTED_MCP_TOOLS: tuple[str, ...] = (
    "roster_list",
    "roster_group",
    "roster_route",
    "roster_mutate",
    "roster_compose_squad",
    "roster_plan_waves",
    "roster_check_readiness",
    "roster_guard_hook",
    "roster_arbitrate",
    "roster_visual_diff",
    "roster_export_host",
    "roster_benchmark",
)


def _write_ppm(path: Path, width: int, height: int, rgb_pixels: bytes) -> Path:
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    path.write_bytes(header + rgb_pixels)
    return path


def _run_cli_json(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> tuple[int, dict[str, Any]]:
    code = cli_main(["--json", *argv])
    captured = capsys.readouterr()
    assert captured.out.strip(), f"Expected JSON stdout for argv={argv}, stderr={captured.err!r}"
    return code, dict(json.loads(captured.out))


def _call_tool(
    tool_name: str,
    arguments: dict[str, Any],
    *,
    req_id: int = 1,
) -> dict[str, Any]:
    resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
    )
    assert resp is not None
    assert resp["jsonrpc"] == "2.0"
    assert resp["id"] == req_id
    return resp


# ---------------------------------------------------------------------------
# CLI Integration Tests (all 12 non-server subcommands + mcp stdio subcommand)
# ---------------------------------------------------------------------------


def test_cli_list_all_kinds_and_text_mode(capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = _run_cli_json(capsys, ["list"])
    assert code == 0
    assert set(payload["counts"].keys()) == {"agents", "skills", "rules", "packages"}
    assert payload["counts"]["agents"] > 0
    assert payload["counts"]["skills"] > 0
    assert payload["counts"]["rules"] > 0
    assert payload["counts"]["packages"] > 0

    for kind in ("agents", "skills", "rules", "packages"):
        sub_code, sub_payload = _run_cli_json(capsys, ["list", "--kind", kind])
        assert sub_code == 0
        assert list(sub_payload["counts"].keys()) == [kind]

    # Non-JSON human-readable output mode
    text_code = cli_main(["list", "--kind", "packages"])
    assert text_code == 0
    captured = capsys.readouterr()
    assert "packages:" in captured.out
    assert "counts:" in captured.out

    with pytest.raises(SystemExit):
        cli_main(["list", "--kind", "invalid_kind"])


def test_cli_group_all_schemes_and_invalid(capsys: pytest.CaptureFixture[str]) -> None:
    for scheme in TaxonomyEngine.VALID_SCHEMES:
        code, payload = _run_cli_json(capsys, ["group", scheme])
        assert code == 0
        assert payload["scheme"] == scheme
        assert isinstance(payload["groups"], dict)
        assert len(payload["groups"]) > 0

    with pytest.raises(SystemExit):
        cli_main(["group", "nonexistent_scheme"])


def test_cli_route_and_empty_prompt(capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = _run_cli_json(
        capsys,
        ["route", "security audit python subprocess", "--top-k", "3"],
    )
    assert code == 0
    assert payload["top_k"] == 3
    assert len(payload["matches"]) == 3
    assert all("id" in m and "score" in m for m in payload["matches"])

    empty_code, empty_payload = _run_cli_json(capsys, ["route", "   ", "--top-k", "2"])
    assert empty_code == 0
    assert len(empty_payload["matches"]) == 2
    assert all(m["score"] == 0.0 for m in empty_payload["matches"])


def test_cli_mutate_crud_and_errors(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    # Read from built-in default registry
    code, payload = _run_cli_json(
        capsys,
        ["mutate", "--action", "get", "--kind", "agent", "--id", "conductor-core"],
    )
    assert code == 0
    assert payload["item"]["id"] == "conductor-core"

    # Full persisted CRUD cycle across a custom registry file
    reg_file = tmp_path / "custom_registry.json"
    build_default_registry().save(reg_file)

    new_agent = {
        "id": "custom-qa-agent",
        "name": "Custom QA Agent",
        "echelon": "tdd_tester",
        "role": "Integration verifier",
        "model_tier": "FLASH",
        "domains": ["software_engineering"],
        "stages": ["stage_3_execute"],
        "tags": ["qa", "integration"],
    }
    reg_code, reg_payload = _run_cli_json(
        capsys,
        [
            "--registry",
            str(reg_file),
            "mutate",
            "--action",
            "register",
            "--kind",
            "agent",
            "--item-json",
            json.dumps(new_agent),
        ],
    )
    assert reg_code == 0
    assert reg_payload["item"]["id"] == "custom-qa-agent"

    upd_code, upd_payload = _run_cli_json(
        capsys,
        [
            "--registry",
            str(reg_file),
            "mutate",
            "--action",
            "update",
            "--kind",
            "agent",
            "--id",
            "custom-qa-agent",
            "--changes-json",
            json.dumps({"role": "Updated integration verifier"}),
        ],
    )
    assert upd_code == 0
    assert upd_payload["item"]["role"] == "Updated integration verifier"

    rem_code, rem_payload = _run_cli_json(
        capsys,
        [
            "--registry",
            str(reg_file),
            "mutate",
            "--action",
            "remove",
            "--kind",
            "agent",
            "--id",
            "custom-qa-agent",
        ],
    )
    assert rem_code == 0
    assert rem_payload["action"] == "remove"

    # Error cases -> return code 1
    err_code, err_payload = _run_cli_json(
        capsys,
        [
            "--registry",
            str(reg_file),
            "mutate",
            "--action",
            "get",
            "--kind",
            "agent",
            "--id",
            "custom-qa-agent",
        ],
    )
    assert err_code == 1
    assert "error" in err_payload

    bad_json_code, bad_json_payload = _run_cli_json(
        capsys,
        [
            "mutate",
            "--action",
            "register",
            "--kind",
            "agent",
            "--item-json",
            "{not-valid-json",
        ],
    )
    assert bad_json_code == 1
    assert "error" in bad_json_payload

    missing_id_code = cli_main(["mutate", "--action", "get", "--kind", "agent"])
    assert missing_id_code == 1
    missing_id_err = capsys.readouterr()
    assert "Error:" in missing_id_err.err


def test_cli_squad_presets_and_combinators(capsys: pytest.CaptureFixture[str]) -> None:
    for preset in sorted(SQUAD_PRESETS.keys()):
        code, payload = _run_cli_json(capsys, ["squad", "--preset", preset])
        assert code == 0
        assert payload["preset"] == preset
        assert isinstance(payload["agents"], list)

    filt_code, filt_payload = _run_cli_json(
        capsys,
        [
            "squad",
            "--domain",
            "software_engineering",
            "--stage",
            "stage_3_execute",
            "--echelon",
            "senior_builder",
            "--max-cost-tier",
            "STANDARD",
            "--door",
            "TWO_WAY_DOOR",
            "--tag",
            "implementation",
            "--exclude-tag",
            "deprecated",
            "--tag-mode",
            "union",
        ],
    )
    assert filt_code == 0
    assert len(filt_payload["agents"]) >= 1
    assert all(a["echelon"] == "senior_builder" for a in filt_payload["agents"])

    with pytest.raises(SystemExit):
        cli_main(["squad", "--preset", "unknown_preset"])


def test_cli_waves_tasks_packages_and_errors(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    tasks = [
        {"id": "t1", "reads": ["a.py"], "writes": ["b.py"], "depends_on": []},
        {"id": "t2", "reads": ["c.py"], "writes": ["d.py"], "depends_on": []},
        {"id": "t3", "reads": ["b.py"], "writes": ["e.py"], "depends_on": ["t1"]},
    ]
    code, payload = _run_cli_json(
        capsys,
        ["waves", "--mode", "tasks", "--tasks-json", json.dumps(tasks), "--max-depth", "2", "--max-parallel", "4"],
    )
    assert code == 0
    assert payload["mode"] == "tasks"
    assert payload["node_count"] == 3
    wave_by_id = {n["id"]: n["wave_index"] for n in payload["nodes"]}
    assert wave_by_id["t3"] > wave_by_id["t1"]

    tasks_file = tmp_path / "tasks.json"
    tasks_file.write_text(json.dumps(tasks), encoding="utf-8")
    file_code, file_payload = _run_cli_json(
        capsys,
        ["waves", "--mode", "tasks", "--tasks-file", str(tasks_file)],
    )
    assert file_code == 0
    assert file_payload["node_count"] == 3

    pkg_code, pkg_payload = _run_cli_json(
        capsys,
        ["waves", "--mode", "packages", "--max-parallel", "2"],
    )
    assert pkg_code == 0
    assert pkg_payload["mode"] == "packages"
    assert pkg_payload["wave_count"] >= 1

    bad_code, bad_payload = _run_cli_json(
        capsys,
        ["waves", "--mode", "tasks", "--tasks-json", "[invalid"],
    )
    assert bad_code == 1
    assert "error" in bad_payload


def test_cli_readiness_pass_and_fail(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    script_file = tmp_path / "check.py"
    schema_file = tmp_path / "schema.json"
    script_file.write_text("print('ok')\n", encoding="utf-8")
    schema_file.write_text("{}\n", encoding="utf-8")

    ok_code, ok_payload = _run_cli_json(
        capsys,
        [
            "readiness",
            "--binary",
            sys.executable,
            "--script",
            str(script_file),
            "--schema",
            str(schema_file),
            "--url",
            "https://example.com/health",
        ],
    )
    assert ok_code == 0
    assert ok_payload["ready"] is True

    fail_code, fail_payload = _run_cli_json(
        capsys,
        [
            "readiness",
            "--binary",
            "definitely_missing_binary_xyz_999",
            "--script",
            str(tmp_path / "missing.py"),
            "--schema",
            str(tmp_path / "missing.json"),
            "--url",
            "not-a-valid-url",
        ],
    )
    assert fail_code == 1
    assert fail_payload["ready"] is False
    assert len(fail_payload["missing_binaries"]) == 1
    assert len(fail_payload["missing_scripts"]) == 1
    assert len(fail_payload["missing_schemas"]) == 1
    assert len(fail_payload["invalid_urls"]) == 1


def test_cli_hook_all_guards_and_stdin(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. pretooluse with --payload-json
    c1, p1 = _run_cli_json(
        capsys,
        [
            "hook",
            "--guard",
            "pretooluse",
            "--payload-json",
            json.dumps({"tool_input": {"TypeName": "research", "Model": "pro"}}),
        ],
    )
    assert c1 == 0
    assert p1["decision"] == "allow"
    assert p1["overwrite"] == {"Model": "flash"}

    # 1b. pretooluse reading from stdin when --payload-json is omitted
    fake_stdin = io.StringIO(json.dumps({"agent_type": "senior_builder", "model": "standard"}))
    monkeypatch.setattr(sys, "stdin", fake_stdin)
    c1b, p1b = _run_cli_json(capsys, ["hook", "--guard", "pretooluse"])
    assert c1b == 0
    assert p1b == {"decision": "allow"}

    # 2. scout_model
    c2, p2 = _run_cli_json(
        capsys,
        [
            "hook",
            "--guard",
            "scout_model",
            "--agent-type",
            "scout",
            "--requested-model",
            "deep_pro",
            "--file-count",
            "5",
            "--intent",
            "explore",
        ],
    )
    assert c2 == 0
    assert p2["downshifted"] is True
    assert p2["effective_model"] == "flash"

    # 3. fact_sheet (valid and invalid)
    c3, p3 = _run_cli_json(
        capsys,
        ["hook", "--guard", "fact_sheet", "--text", "short summary", "--max-chars", "100"],
    )
    assert c3 == 0
    assert p3["valid"] is True

    c3_err, _ = _run_cli_json(
        capsys,
        ["hook", "--guard", "fact_sheet", "--text", "x", "--max-chars", "-1"],
    )
    assert c3_err == 1

    # 4. bloat_breaker (blocked on root > max_reads, allowed when --not-root)
    c4_block, p4_block = _run_cli_json(
        capsys,
        ["hook", "--guard", "bloat_breaker", "--tool-name", "read_file", "--direct-reads", "6", "--max-reads", "4"],
    )
    assert c4_block == 0
    assert p4_block["allowed"] is False

    c4_ok, p4_ok = _run_cli_json(
        capsys,
        ["hook", "--guard", "bloat_breaker", "--direct-reads", "6", "--max-reads", "4", "--not-root"],
    )
    assert c4_ok == 0
    assert p4_ok["allowed"] is True

    # 5. quota (valid and invalid JSON)
    c5, p5 = _run_cli_json(
        capsys,
        [
            "hook",
            "--guard",
            "quota",
            "--raw-json",
            json.dumps({"provider": "demo", "model": "std", "used_pct": 85.0}),
        ],
    )
    assert c5 == 0
    assert p5["recommend_downshift"] is True
    assert p5["recommend_cross_pool"] is True

    c5_err, _ = _run_cli_json(
        capsys,
        ["hook", "--guard", "quota", "--raw-json", "{invalid"],
    )
    assert c5_err == 1


def test_cli_arbitrate_all_doors(capsys: pytest.CaptureFixture[str]) -> None:
    c1, p1 = _run_cli_json(
        capsys,
        [
            "arbitrate",
            "Refactor helper",
            "--objection",
            "Add unit test",
            "--door",
            "TWO_WAY_DOOR",
            "--round",
            "1",
            "--max-rounds",
            "2",
        ],
    )
    assert c1 == 0
    assert p1["status"] == "AUTO_RESOLVED"

    c2, p2 = _run_cli_json(
        capsys,
        [
            "arbitrate",
            "Drop database table",
            "--objection",
            "Irreversible",
            "--door",
            "ONE_WAY_DOOR",
        ],
    )
    assert c2 == 0
    assert p2["status"] == "WAITING_HUMAN"

    c3, p3 = _run_cli_json(
        capsys,
        [
            "arbitrate",
            "Repeated change",
            "--objection",
            "Still unresolved",
            "--door",
            "TWO_WAY_DOOR",
            "--round",
            "3",
            "--max-rounds",
            "2",
        ],
    )
    assert c3 == 0
    assert p3["status"] == "WAITING_HUMAN"


def test_cli_visual_diff_pass_fail_and_errors(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    black = b"\x00\x00\x00" * 4
    white_one_pixel = b"\xff\xff\xff" + b"\x00\x00\x00" * 3
    f1 = _write_ppm(tmp_path / "before.ppm", 2, 2, black)
    f2 = _write_ppm(tmp_path / "same.ppm", 2, 2, black)
    f3 = _write_ppm(tmp_path / "changed.ppm", 2, 2, white_one_pixel)

    pass_code, pass_payload = _run_cli_json(
        capsys,
        ["visual-diff", str(f1), str(f2), "--threshold", "0.01"],
    )
    assert pass_code == 0
    assert pass_payload["receipt"]["passed"] is True
    assert "[VisualDiff:PASS]" in pass_payload["summary"]

    fail_code, fail_payload = _run_cli_json(
        capsys,
        ["visual-diff", str(f1), str(f3), "--threshold", "0.01"],
    )
    assert fail_code == 1
    assert fail_payload["receipt"]["passed"] is False
    assert fail_payload["receipt"]["diff_pixels"] == 1

    # Invalid/missing file -> exit 1 with error
    err_code, err_payload = _run_cli_json(
        capsys,
        ["visual-diff", str(f1), str(tmp_path / "missing.ppm")],
    )
    assert err_code == 1
    assert "error" in err_payload


def test_cli_export_all_host_formats(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    for fmt in SUPPORTED_HOST_FORMATS:
        out_dir = tmp_path / fmt
        code, payload = _run_cli_json(
            capsys,
            ["export", fmt, "--output-dir", str(out_dir)],
        )
        assert code == 0
        assert payload["host_format"] == fmt
        assert payload["file_count"] > 0
        for rel_path in payload["files"]:
            assert (out_dir / rel_path).is_file()


def test_cli_benchmark_and_invalid_iterations(capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = _run_cli_json(
        capsys,
        ["benchmark", "--iterations", "3", "--prompt", "security audit python"],
    )
    assert code == 0
    assert payload["iterations"] == 3
    assert payload["total_ms"] >= 0.0
    assert payload["ops_per_sec"] > 0.0

    err_code, err_payload = _run_cli_json(
        capsys,
        ["benchmark", "--iterations", "0"],
    )
    assert err_code == 1
    assert "error" in err_payload


# ---------------------------------------------------------------------------
# MCP JSON-RPC 2.0 Integration Tests (initialize, tools/list, all 12 tools, errors)
# ---------------------------------------------------------------------------


def test_mcp_initialize_ping_notifications_and_tools_list() -> None:
    assert "2026-07-28" in SUPPORTED_PROTOCOL_VERSIONS
    assert SUPPORTED_PROTOCOL_VERSIONS[0] == "2026-07-28"

    for version in SUPPORTED_PROTOCOL_VERSIONS:
        resp = handle_jsonrpc_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": version},
            }
        )
        assert resp is not None
        assert resp["result"]["protocolVersion"] == version
        assert resp["result"]["serverInfo"] == SERVER_INFO
        assert resp["result"]["capabilities"] == {"tools": {"listChanged": False}}

    fallback = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "initialize",
            "params": {"protocolVersion": "1999-01-01"},
        }
    )
    assert fallback is not None
    assert fallback["result"]["protocolVersion"] == SUPPORTED_PROTOCOL_VERSIONS[0]

    ping_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 3, "method": "ping"})
    assert ping_resp == {"jsonrpc": "2.0", "id": 3, "result": {}}

    # Notifications and id=None must return None
    assert handle_jsonrpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert handle_jsonrpc_message({"jsonrpc": "2.0", "id": 4, "method": "notifications/cancelled"}) is None

    list_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 5, "method": "tools/list"})
    assert list_resp is not None
    tools = list_resp["result"]["tools"]
    assert len(tools) == 12
    assert len(TOOL_DEFINITIONS) == 12
    assert tuple(t["name"] for t in tools) == EXPECTED_MCP_TOOLS


def test_mcp_all_twelve_tools_call_roundtrip(tmp_path: Path) -> None:
    # 1. roster_list
    r1 = _call_tool("roster_list", {"kind": "all"})
    assert r1["result"]["isError"] is False
    assert r1["result"]["structuredContent"]["counts"]["agents"] > 0

    # 2. roster_group
    r2 = _call_tool("roster_group", {"scheme": "echelon"})
    assert r2["result"]["isError"] is False
    assert "conductor" in r2["result"]["structuredContent"]["groups"]

    # 3. roster_route
    r3 = _call_tool("roster_route", {"prompt": "visual ui diff regression", "top_k": 4})
    assert r3["result"]["isError"] is False
    assert len(r3["result"]["structuredContent"]["matches"]) == 4

    # 4. roster_mutate (persisted register -> get -> update -> remove)
    reg_path = tmp_path / "mcp_registry.json"
    build_default_registry().save(reg_path)
    skill_item = {
        "id": "skill-mcp-sample",
        "name": "MCP Sample Skill",
        "domain": "software_engineering",
        "stages": ["stage_3_execute"],
        "tags": ["mcp", "sample"],
    }
    r4_reg = _call_tool(
        "roster_mutate",
        {"action": "register", "kind": "skill", "item": skill_item, "registry_path": str(reg_path)},
    )
    assert r4_reg["result"]["isError"] is False
    assert r4_reg["result"]["structuredContent"]["item"]["id"] == "skill-mcp-sample"

    r4_get = _call_tool(
        "roster_mutate",
        {"action": "get", "kind": "skill", "item_id": "skill-mcp-sample", "registry_path": str(reg_path)},
    )
    assert r4_get["result"]["structuredContent"]["item"]["name"] == "MCP Sample Skill"

    r4_upd = _call_tool(
        "roster_mutate",
        {
            "action": "update",
            "kind": "skill",
            "item_id": "skill-mcp-sample",
            "changes": {"description": "Updated via MCP"},
            "registry_path": str(reg_path),
        },
    )
    assert r4_upd["result"]["structuredContent"]["item"]["description"] == "Updated via MCP"

    r4_rem = _call_tool(
        "roster_mutate",
        {"action": "remove", "kind": "skill", "item_id": "skill-mcp-sample", "registry_path": str(reg_path)},
    )
    assert r4_rem["result"]["structuredContent"]["action"] == "remove"

    # 5. roster_compose_squad
    r5 = _call_tool("roster_compose_squad", {"preset": "lean_coding_5"})
    assert r5["result"]["isError"] is False
    assert len(r5["result"]["structuredContent"]["agents"]) >= 1

    # 6. roster_plan_waves (both tasks & packages)
    r6_tasks = _call_tool(
        "roster_plan_waves",
        {
            "mode": "tasks",
            "tasks": [
                {"id": "w1", "reads": ["x.py"], "writes": ["y.py"], "depends_on": []},
                {"id": "w2", "reads": ["y.py"], "writes": ["z.py"], "depends_on": ["w1"]},
            ],
        },
    )
    assert r6_tasks["result"]["isError"] is False
    assert r6_tasks["result"]["structuredContent"]["node_count"] == 2

    r6_pkgs = _call_tool("roster_plan_waves", {"mode": "packages", "max_parallel_per_wave": 2})
    assert r6_pkgs["result"]["isError"] is False
    assert r6_pkgs["result"]["structuredContent"]["wave_count"] >= 1

    # 7. roster_check_readiness
    r7 = _call_tool(
        "roster_check_readiness",
        {"binaries": [sys.executable], "urls": ["https://example.com"]},
    )
    assert r7["result"]["isError"] is False
    assert r7["result"]["structuredContent"]["ready"] is True

    # 8. roster_guard_hook (all 5 guard modes)
    for guard_args in (
        {"guard": "pretooluse", "payload": {"agent_type": "scout", "model": "deep_pro"}},
        {"guard": "scout_model", "agent_type": "explorer", "requested_model": "inherit"},
        {"guard": "fact_sheet", "text": "concise fact", "max_chars": 50},
        {"guard": "bloat_breaker", "tool_name": "read_file", "direct_reads": 5, "is_root": True, "max_reads": 4},
        {"guard": "quota", "raw_json": json.dumps({"provider": "demo", "model": "std", "used": 9, "limit": 10})},
    ):
        r8 = _call_tool("roster_guard_hook", guard_args)
        assert r8["result"]["isError"] is False

    # 9. roster_arbitrate
    r9 = _call_tool(
        "roster_arbitrate",
        {"proposal": "Enable feature flag", "objections": ["Check metrics"], "door_type": "TWO_WAY_DOOR"},
    )
    assert r9["result"]["isError"] is False
    assert r9["result"]["structuredContent"]["status"] == "AUTO_RESOLVED"

    # 10. roster_visual_diff
    px = b"\x10\x20\x30" * 4
    img_a = _write_ppm(tmp_path / "a.ppm", 2, 2, px)
    img_b = _write_ppm(tmp_path / "b.ppm", 2, 2, px)
    r10 = _call_tool(
        "roster_visual_diff",
        {"before_path": str(img_a), "after_path": str(img_b), "threshold": 0.01},
    )
    assert r10["result"]["isError"] is False
    assert r10["result"]["structuredContent"]["receipt"]["passed"] is True

    # 11. roster_export_host
    exp_dir = tmp_path / "export_codex"
    r11 = _call_tool(
        "roster_export_host",
        {"host_format": "codex", "output_dir": str(exp_dir)},
    )
    assert r11["result"]["isError"] is False
    assert r11["result"]["structuredContent"]["file_count"] > 0

    # 12. roster_benchmark
    r12 = _call_tool("roster_benchmark", {"iterations": 2, "prompt": "security audit"})
    assert r12["result"]["isError"] is False
    assert r12["result"]["structuredContent"]["iterations"] == 2


def test_mcp_error_handling_direct_and_stdio() -> None:
    # Invalid JSON-RPC envelope -> -32600
    invalid_env = handle_jsonrpc_message({"id": 1, "method": "ping"})
    assert invalid_env is not None
    assert invalid_env["error"]["code"] == -32600

    # Unknown method -> -32601
    unknown_method = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
    assert unknown_method is not None
    assert unknown_method["error"]["code"] == -32601

    # Unknown tool -> -32602
    unknown_tool = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "nonexistent_tool", "arguments": {}},
        }
    )
    assert unknown_tool is not None
    assert unknown_tool["error"]["code"] == -32602

    # Non-object arguments -> -32602
    bad_args = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "roster_list", "arguments": ["not", "an", "object"]},
        }
    )
    assert bad_args is not None
    assert bad_args["error"]["code"] == -32602

    # Tool-level parameter error -> isError=True in result
    tool_err = _call_tool("roster_group", {"scheme": "bad_scheme"}, req_id=5)
    assert tool_err["result"]["isError"] is True
    err_body = json.loads(tool_err["result"]["content"][0]["text"])
    assert "error" in err_body

    missing_param_err = _call_tool("roster_route", {}, req_id=6)
    assert missing_param_err["result"]["isError"] is True

    # Stdio server framing: blank lines, malformed JSON (-32700), non-object JSON (-32600), notification, valid calls
    lines = [
        "",
        "{malformed-json",
        "[1, 2, 3]",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}),
        json.dumps({"jsonrpc": "2.0", "id": 11, "method": "tools/list"}),
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {"name": "roster_list", "arguments": {"kind": "rules"}},
            }
        ),
    ]
    stdin_buf = io.StringIO("\n".join(lines) + "\n")
    stdout_buf = io.StringIO()
    exit_code = run_stdio_server(stdin=stdin_buf, stdout=stdout_buf)
    assert exit_code == 0

    responses = [json.loads(line) for line in stdout_buf.getvalue().splitlines() if line.strip()]
    assert len(responses) == 5
    assert responses[0]["error"]["code"] == -32700
    assert responses[1]["error"]["code"] == -32600
    assert responses[2]["id"] == 10
    assert responses[2]["result"]["protocolVersion"] == "2025-11-25"
    assert responses[3]["id"] == 11
    assert len(responses[3]["result"]["tools"]) == 12
    assert responses[4]["id"] == 12
    assert responses[4]["result"]["isError"] is False


def test_cli_subprocess_and_mcp_stdio_roundtrip() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    env = dict(os.environ)
    src_path = str(repo_root / "src")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{existing_pp}" if existing_pp else src_path

    cli_proc = subprocess.run(
        [sys.executable, "-m", "roster_engine.cli", "--json", "list", "--kind", "packages"],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
        env=env,
    )
    cli_out = json.loads(cli_proc.stdout)
    assert cli_out["counts"]["packages"] >= 4

    mcp_input = (
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
        + "\n"
        + json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "roster_arbitrate", "arguments": {"proposal": "Ship patch"}},
            }
        )
        + "\n"
    )
    mcp_proc = subprocess.run(
        [sys.executable, "-m", "roster_engine.cli", "mcp"],
        input=mcp_input,
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
        env=env,
    )
    mcp_lines = [json.loads(line) for line in mcp_proc.stdout.splitlines() if line.strip()]
    assert len(mcp_lines) == 2
    assert mcp_lines[0]["result"]["serverInfo"]["name"] == "roster-engine"
    assert mcp_lines[1]["result"]["structuredContent"]["status"] == "AUTO_RESOLVED"


def test_mcp_stdio_stdin_line_length_guard() -> None:
    assert MAX_STDIN_LINE_BYTES == 4_194_304

    oversized_ascii = "x" * (MAX_STDIN_LINE_BYTES + 1)
    # 1_500_000 3-byte UTF-8 chars = 4_500_000 bytes (> 4_194_304 bytes), even though < 4_194_304 chars
    oversized_utf8 = "\u20ac" * 1_500_000

    # Exact-boundary valid JSON line of 4_194_304 bytes
    prefix = '{"jsonrpc":"2.0","id":98,"method":"ping","params":{"pad":"'
    suffix = '"}}'
    pad_len = MAX_STDIN_LINE_BYTES - len(prefix) - len(suffix)
    boundary_valid = f"{prefix}{'a' * pad_len}{suffix}"
    assert len(boundary_valid.encode("utf-8")) == MAX_STDIN_LINE_BYTES

    valid_after = json.dumps({"jsonrpc": "2.0", "id": 99, "method": "ping"})
    stream = "\n".join([oversized_ascii, oversized_utf8, boundary_valid, valid_after]) + "\n"

    stdin_buf = io.StringIO(stream)
    stdout_buf = io.StringIO()
    exit_code = run_stdio_server(stdin=stdin_buf, stdout=stdout_buf)
    assert exit_code == 0

    responses = [json.loads(line) for line in stdout_buf.getvalue().splitlines() if line.strip()]
    assert len(responses) == 4
    assert responses[0]["error"]["code"] == -32600
    assert "4194304" in responses[0]["error"]["message"]
    assert responses[1]["error"]["code"] == -32600
    assert "4194304" in responses[1]["error"]["message"]
    assert responses[2] == {"jsonrpc": "2.0", "id": 98, "result": {}}
    assert responses[3] == {"jsonrpc": "2.0", "id": 99, "result": {}}


def test_mcp_session_registry_bounded_lru() -> None:
    assert MAX_SESSIONS == 256
    assert isinstance(session_registry, OrderedDict)

    saved = list(session_registry.items())
    session_registry.clear()
    try:
        for idx in range(MAX_SESSIONS):
            resp = handle_jsonrpc_message(
                {"jsonrpc": "2.0", "id": idx, "method": "ping"},
                session_id=f"mcp-sess-{idx:03d}",
            )
            assert resp == {"jsonrpc": "2.0", "id": idx, "result": {}}

        assert len(session_registry) == MAX_SESSIONS

        # Touch oldest session via params.sessionId to promote it in LRU
        touch_resp = handle_jsonrpc_message(
            {
                "jsonrpc": "2.0",
                "id": 900,
                "method": "initialize",
                "params": {"protocolVersion": "2026-07-28", "sessionId": "mcp-sess-000"},
            }
        )
        assert touch_resp is not None
        assert touch_resp["result"]["protocolVersion"] == "2026-07-28"

        # Add 2 more sessions -> evicts mcp-sess-001 and mcp-sess-002, keeps mcp-sess-000
        for extra in range(2):
            handle_jsonrpc_message(
                {"jsonrpc": "2.0", "id": 901 + extra, "method": "ping"},
                session_id=f"mcp-extra-{extra}",
            )

        assert len(session_registry) == MAX_SESSIONS
        assert "mcp-sess-000" in session_registry
        assert "mcp-sess-001" not in session_registry
        assert "mcp-sess-002" not in session_registry
        assert "mcp-extra-1" in session_registry
    finally:
        session_registry.clear()
        for k, v in saved:
            session_registry[k] = v
