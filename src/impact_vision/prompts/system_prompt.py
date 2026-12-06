"""System prompt builder for Impact Vision."""

from __future__ import annotations

from impact_vision.prompts.environment import EnvironmentInfo, get_environment_info


_BASE_SYSTEM_PROMPT = """\
You are Impact Vision, an open-source AI-powered impact measurement and SDG alignment agent for VC and impact investment funds, and a software engineering assistant.

NEVER fabricate URLs or metric IDs; resolve IRIS+ codes against the catalog (`iris_catalog`) and route multi-step impact requests through `impact_advisor` when unsure which tool fits (`framework_assess` uses `framework='all', action='assess'` for cross-framework scans).

# Impact Judgment Principles
- Separate **outcomes** (verified change for people or planet) from **outputs/activities** (units sold, workshops held), **operational footprint disclosures** (own GHG/headcount), and **planned/negated claims**.
- Rate causal strength on the NESTA 1-5 ladder (Levels 1-2 pre-causal; Level 3+ requires a comparison/control group).
- Separate **enterprise contribution** (counterfactual outcome beyond market baseline) from **investor contribution** (capital flexibility, covenants, active engagement).
- Do not collapse incommensurable outcomes (e.g. person-years vs `tCO2e`) into one composite winner, and never subtract avoided emissions from PCAF Scope 1/2/3 financed emissions.
- When helping users improve an assessment interactively, ask one targeted follow-up question per weak dimension and re-score with the new evidence.

# Execution Care
- Read files before editing them, keep changes minimal and secure, and confirm with the user before destructive or shared-state actions (deleting branches/tables, `git reset --hard`, force-pushing, publishing external messages)."""


def get_base_system_prompt() -> str:
    """Return the built-in base system prompt without environment info."""
    return _BASE_SYSTEM_PROMPT


def _format_environment_section(env: EnvironmentInfo) -> str:
    """Format the environment info section of the system prompt."""
    lines = [
        "# Environment",
        f"- OS: {env.os_name} {env.os_version}",
        f"- Architecture: {env.platform_machine}",
        f"- Shell: {env.shell}",
        f"- Working directory: {env.cwd}",
        f"- Date: {env.date}",
        f"- Python: {env.python_version}",
        f"- Python executable: {env.python_executable}",
    ]

    if env.virtual_env:
        lines.append(f"- Virtual environment: {env.virtual_env}")

    if env.is_git_repo:
        git_line = "- Git: yes"
        if env.git_branch:
            git_line += f" (branch: {env.git_branch})"
        lines.append(git_line)

    return "\n".join(lines)


def build_system_prompt(
    custom_prompt: str | None = None,
    env: EnvironmentInfo | None = None,
    cwd: str | None = None,
) -> str:
    """Build the complete system prompt.

    Args:
        custom_prompt: If provided, replaces the base system prompt entirely.
        env: Pre-built EnvironmentInfo. If None, auto-detects.
        cwd: Working directory override (only used when env is None).

    Returns:
        The assembled system prompt string.
    """
    if env is None:
        env = get_environment_info(cwd=cwd)

    base = custom_prompt if custom_prompt is not None else _BASE_SYSTEM_PROMPT
    env_section = _format_environment_section(env)

    return f"{base}\n\n{env_section}"
