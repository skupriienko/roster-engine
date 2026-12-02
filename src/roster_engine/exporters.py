from __future__ import annotations

import json
from pathlib import Path

from roster_engine.models import AgentProfile, RuleSpec, SkillSpec
from roster_engine.registry import RosterRegistry

SUPPORTED_HOST_FORMATS: tuple[str, ...] = (
    "antigravity",
    "claude_code",
    "codex",
    "cursor",
    "json_bundle",
)


def _format_agent_markdown(agent: AgentProfile) -> str:
    domains = ", ".join(agent.domains) if agent.domains else "general"
    stages = ", ".join(s.value for s in agent.stages) if agent.stages else "all"
    tools = ", ".join(agent.tools) if agent.tools else "none"
    tags = ", ".join(agent.tags) if agent.tags else "none"
    return (
        "---\n"
        f"id: {agent.id}\n"
        f"name: {agent.name}\n"
        f"echelon: {agent.echelon.value}\n"
        f"model_tier: {agent.model_tier.value}\n"
        f"risk_door: {agent.risk_door.value}\n"
        f"priority: {agent.priority.value}\n"
        f"max_parallel: {agent.max_parallel}\n"
        "---\n\n"
        f"# {agent.name} (`{agent.id}`)\n\n"
        f"**Role:** {agent.role}\n\n"
        f"- **Domains:** {domains}\n"
        f"- **Stages:** {stages}\n"
        f"- **Tools:** {tools}\n"
        f"- **Tags:** {tags}\n\n"
        f"{agent.description}\n"
    )


def _format_skill_markdown(skill: SkillSpec) -> str:
    stages = ", ".join(s.value for s in skill.stages) if skill.stages else "any"
    triggers = ", ".join(skill.triggers) if skill.triggers else "manual"
    required_tools = ", ".join(skill.required_tools) if skill.required_tools else "none"
    return (
        "---\n"
        f"id: {skill.id}\n"
        f"name: {skill.name}\n"
        f"domain: {skill.domain}\n"
        "---\n\n"
        f"# {skill.name}\n\n"
        f"{skill.description}\n\n"
        f"- **Stages:** {stages}\n"
        f"- **Triggers:** {triggers}\n"
        f"- **Required Tools:** {required_tools}\n"
    )


def _format_rule_markdown(rule: RuleSpec) -> str:
    stages = ", ".join(s.value for s in rule.stages) if rule.stages else "all"
    return (
        "---\n"
        f"id: {rule.id}\n"
        f"title: {rule.title}\n"
        f"domain: {rule.domain}\n"
        f"risk_door: {rule.risk_door.value}\n"
        f"priority: {rule.priority.value}\n"
        f"enforced: {str(rule.enforced).lower()}\n"
        "---\n\n"
        f"# {rule.title}\n\n"
        f"- **Stages:** {stages}\n\n"
        f"{rule.description}\n"
    )


def _format_cursor_mdc(rule: RuleSpec) -> str:
    always_apply = str(rule.enforced).lower()
    return (
        "---\n"
        f"description: {rule.title}\n"
        f"alwaysApply: {always_apply}\n"
        "---\n\n"
        f"# {rule.title} (`{rule.id}`)\n\n"
        f"- Domain: `{rule.domain}`\n"
        f"- Risk Door: `{rule.risk_door.value}`\n"
        f"- Priority: `{rule.priority.value}`\n\n"
        f"{rule.description}\n"
    )


def _render_antigravity(registry: RosterRegistry) -> dict[str, str]:
    files: dict[str, str] = {
        ".agent/roster.json": json.dumps(registry.to_dict(), indent=2, sort_keys=True) + "\n",
    }
    for agent in registry.list_agents():
        files[f".agent/agents/{agent.id}.md"] = _format_agent_markdown(agent)
    for skill in registry.list_skills():
        files[f".agent/skills/{skill.id}/SKILL.md"] = _format_skill_markdown(skill)
    for rule in registry.list_rules():
        files[f".agent/rules/{rule.id}.md"] = _format_rule_markdown(rule)
    return files


def _render_claude_code(registry: RosterRegistry) -> dict[str, str]:
    agents = registry.list_agents()
    rules = registry.list_rules()
    skills = registry.list_skills()

    lines: list[str] = [
        "# CLAUDE.md — Roster Governance",
        "",
        "## Agents",
        "",
    ]
    for agent in agents:
        lines.append(
            f"- **{agent.name}** (`{agent.id}`, `{agent.echelon.value}`, `{agent.model_tier.value}`): "
            f"{agent.role}"
        )
    lines.extend(["", "## Rules", ""])
    for rule in rules:
        lines.append(
            f"- **{rule.title}** (`{rule.priority.value}`, `{rule.risk_door.value}`): "
            f"{rule.description}"
        )

    files: dict[str, str] = {"CLAUDE.md": "\n".join(lines) + "\n"}
    for agent in agents:
        files[f".claude/agents/{agent.id}.md"] = _format_agent_markdown(agent)
    for skill in skills:
        files[f".claude/skills/{skill.id}/SKILL.md"] = _format_skill_markdown(skill)
    return files


def _render_codex(registry: RosterRegistry) -> dict[str, str]:
    agents = registry.list_agents()
    rules = registry.list_rules()
    packages = registry.list_packages()

    lines: list[str] = [
        "# AGENTS.md — Roster Engine Manifest",
        "",
        "## Roster Echelons",
        "",
    ]
    for agent in agents:
        lines.append(
            f"- `{agent.id}` ({agent.echelon.value}, {agent.model_tier.value}): {agent.role}"
        )
    lines.extend(["", "## Governance Rules", ""])
    for rule in rules:
        lines.append(f"- `{rule.id}` [{rule.risk_door.value}]: {rule.description}")
    lines.extend(["", "## Package Targets", ""])
    for pkg in packages:
        lines.append(f"- `{pkg.id}` (`{pkg.path}`, LOC={pkg.loc}, {pkg.priority.value})")

    return {
        "AGENTS.md": "\n".join(lines) + "\n",
        ".codex/roster.json": json.dumps(registry.to_dict(), indent=2, sort_keys=True) + "\n",
    }


def _render_cursor(registry: RosterRegistry) -> dict[str, str]:
    rules = registry.list_rules()
    agents = registry.list_agents()

    lines: list[str] = [
        "# Cursor Workspace Governance",
        "",
        "## Active Rules",
        "",
    ]
    for rule in rules:
        lines.append(f"- [{rule.priority.value}] {rule.title}: {rule.description}")
    lines.extend(["", "## Roster Roles", ""])
    for agent in agents:
        lines.append(f"- {agent.id} ({agent.echelon.value}): {agent.role}")

    files: dict[str, str] = {".cursorrules": "\n".join(lines) + "\n"}
    for rule in rules:
        files[f".cursor/rules/{rule.id}.mdc"] = _format_cursor_mdc(rule)
    return files


def _render_json_bundle(registry: RosterRegistry) -> dict[str, str]:
    return {
        "roster.json": json.dumps(registry.to_dict(), indent=2, sort_keys=True) + "\n",
    }


def _validate_rel_path(rel_path: str) -> None:
    parts = Path(rel_path).parts
    if not rel_path or rel_path.startswith(("/", "\\")) or ".." in parts or "\\" in rel_path:
        raise ValueError(f"Unsafe relative export path: {rel_path}")


def _write_bundle(output_dir: Path, files: dict[str, str]) -> None:
    resolved_root = output_dir.resolve()
    resolved_root.mkdir(parents=True, exist_ok=True)
    for rel_path, content in files.items():
        _validate_rel_path(rel_path)
        candidate = (resolved_root / rel_path).resolve()
        if resolved_root not in candidate.parents and candidate != resolved_root:
            raise ValueError(f"Refusing to write outside output_dir: {rel_path}")
        candidate.parent.mkdir(parents=True, exist_ok=True)
        candidate.write_text(content, encoding="utf-8")


def export_bundle(
    registry: RosterRegistry,
    host_format: str,
    output_dir: Path | None = None,
) -> dict[str, str]:
    """Export a RosterRegistry bundle for a target coding-agent host format."""
    normalized = host_format.strip().lower()
    renderers = {
        "antigravity": _render_antigravity,
        "claude_code": _render_claude_code,
        "codex": _render_codex,
        "cursor": _render_cursor,
        "json_bundle": _render_json_bundle,
    }
    renderer = renderers.get(normalized)
    if renderer is None:
        supported = ", ".join(SUPPORTED_HOST_FORMATS)
        raise ValueError(
            f"Unsupported host_format {host_format!r}. Supported formats: {supported}."
        )

    files = renderer(registry)
    for rel_path in files:
        _validate_rel_path(rel_path)
    if output_dir is not None:
        _write_bundle(output_dir, files)
    return files
