#!/usr/bin/env python3
"""Enforce architectural, documentation, workflow, and agent-text invariants.

Replaces prose rules formerly scattered across CLAUDE.md, AGENTS.md, TECH_SPEC.md,
docs/esg-toolbox-implementation-plan.md, docs/roadmap-v4.md, and
docs/roadmap-v6-implementation.md with fast deterministic checks.

    python scripts/check_repo_invariants.py              # run all checks (CI gate)
    python scripts/check_repo_invariants.py --code-only  # skip agent-prose checks
"""

from __future__ import annotations

import argparse
import pkgutil
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

MAX_README_LINES = 850
MAX_INSTRUCTION_CHARS = 12_000  # matches prompts/claudemd.py max_chars_per_file


def check_readme_hygiene(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    readme_path = root / "README.md"
    if not readme_path.exists():
        return ["README.md is missing"]
    text = readme_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if len(lines) > MAX_README_LINES:
        errors.append(f"README.md is {len(lines)} lines (cap {MAX_README_LINES})")

    banned_patterns = (
        (r"^>\s*\*\*v\d+\.\d+", "top-of-file version banner belongs in CHANGELOG.md"),
        (r"^#{1,3}\s+What's [Nn]ew\b", "'What's new' section belongs in CHANGELOG.md"),
        (r"^>\s*\*\*(?:Maintenance|Hardening|Roadmap)\s+note", "maintenance/roadmap banner belongs in CHANGELOG.md"),
        (r"^#{1,3}\s+Verification [Ss]tatus\b", "QA/verification matrix belongs in CI, not README.md"),
        (r"^#{1,3}\s+System Review\b", "retrospective belongs in CHANGELOG.md"),
    )
    for pattern, reason in banned_patterns:
        if re.search(pattern, text, re.M):
            errors.append(f"README.md violates hygiene rule ({reason})")

    if "## Frameworks & Standards" in text and "### Agent Tools" in text:
        fw_block = text.split("## Frameworks & Standards", 1)[1].split("### Agent Tools", 1)[0]
        if re.search(r"^###\s+", fw_block, re.M):
            errors.append("README.md 'Frameworks & Standards' must stay a single consolidated table without H3 splits")

    for m in re.finditer(r"\]\((?!https?://|#|mailto:)([^)#\s]+)", text):
        rel = m.group(1)
        if not (root / rel).exists():
            errors.append(f"README.md has broken relative link: {rel}")
    return errors


def check_architecture_and_registry(root: Path = ROOT) -> list[str]:
    errors: list[str] = []

    # 1. Canonical package import rule: live code under src/impact_vision never imports `openharness`
    for py in sorted((root / "src" / "impact_vision").rglob("*.py")):
        txt = py.read_text(encoding="utf-8")
        if re.search(r"^\s*(?:from|import)\s+openharness\b", txt, re.M):
            errors.append(f"{py.relative_to(root).as_posix()} imports legacy shim 'openharness'")

    # 2. Pure domain layers (`frameworks/` and `engagements/`) never import web/cli/dashboard/api_gateway/fastapi
    for sub in ("frameworks", "engagements"):
        for py in sorted((root / "src" / "impact_vision" / "impact" / sub).rglob("*.py")):
            txt = py.read_text(encoding="utf-8")
            if re.search(
                r"^\s*(?:from|import)\s+(?:impact_vision\.(?:web|cli|dashboard|api_gateway)|fastapi)\b",
                txt,
                re.M,
            ):
                errors.append(f"{py.relative_to(root).as_posix()} breaches pure impact/{sub} layer boundary")

    # 3. Three-place tool registration: registry <-> tools.impact.__all__ <-> tool_advisor
    import impact_vision.tools.impact as impact_tools_pkg
    from impact_vision.impact import tool_advisor
    from impact_vision.tools import create_default_tool_registry

    active_tools = [
        t
        for t in create_default_tool_registry().list_tools()
        if type(t).__module__.startswith("impact_vision.tools.impact.")
        and not getattr(t, "deprecated_for", None)
    ]
    exported_classes = set(getattr(impact_tools_pkg, "__all__", []))
    advisor_text = Path(tool_advisor.__file__).read_text(encoding="utf-8")
    for tool in active_tools:
        cls_name = type(tool).__name__
        if cls_name not in exported_classes:
            errors.append(f"Tool class {cls_name} ({tool.name}) missing from tools/impact/__init__.py __all__")
        if tool.name != "impact_advisor" and tool.name not in advisor_text:
            errors.append(f"Tool '{tool.name}' missing from impact/tool_advisor.py routing catalog")

    # 4. Every non-helper/shim framework module is wired into at least one impact tool
    import impact_vision.impact.frameworks as fw_pkg

    all_tools_text = "\n".join(
        p.read_text(encoding="utf-8")
        for p in sorted((root / "src" / "impact_vision" / "tools" / "impact").glob("*.py"))
    )
    for mod in pkgutil.iter_modules(fw_pkg.__path__):
        if mod.name in {"cross_reference", "pack_updates", "sfdr_v2"}:
            continue
        if f"frameworks.{mod.name}" not in all_tools_text:
            errors.append(f"Framework module frameworks/{mod.name}.py is not wired into tools/impact/")

    # 5. Methodology HASHED_FILES covers every data/methodology/*.yaml file
    from impact_vision.impact.methodology import DEFAULT_METHODOLOGY, HASHED_FILES, load_methodology
    from impact_vision.impact.expected_impact import params as v2_params

    covered = {DEFAULT_METHODOLOGY, *HASHED_FILES}
    for yml in sorted((root / "data" / "methodology").glob("*.yaml")):
        rel = yml.relative_to(root / "data").as_posix()
        if rel not in covered:
            errors.append(f"data/{rel} is missing from impact.methodology.HASHED_FILES")
    for label, ver in (("v1", str(load_methodology().get("version", ""))), ("v2", str(v2_params().get("version", "")))):
        if not re.match(r"^\d+\.\d+\.\d+$", ver):
            errors.append(f"Methodology {label} version is not valid semver: {ver!r}")

    # 6. ESG Toolbox 33-tool contract
    from impact_vision.impact.toolbox import assess_tool_readiness, build_tool_checklist, list_toolbox_tools

    specs = list_toolbox_tools()
    if len(specs) != 33:
        errors.append(f"ESG toolbox expected 33 tools, got {len(specs)}")
    for spec in specs:
        if not re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", spec.tool_id):
            errors.append(f"ESG toolbox ID not kebab-case: {spec.tool_id}")
        if len(spec.sources) < 1:
            errors.append(f"ESG toolbox '{spec.tool_id}' lacks public sources")
        if len(spec.requirements) < 3:
            errors.append(f"ESG toolbox '{spec.tool_id}' has <3 requirements")
        if not build_tool_checklist(spec):
            errors.append(f"ESG toolbox '{spec.tool_id}' produced empty checklist")
        res = assess_tool_readiness(spec, company_description="Scope 1 and 2 GHG audit")
        if not (0.0 <= res.score_pct <= 100.0):
            errors.append(f"ESG toolbox '{spec.tool_id}' readiness score out of bounds")

    return errors


def check_ci_workflows(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    wf_dir = root / ".github" / "workflows"
    if not wf_dir.is_dir():
        return errors
    for wf in sorted(wf_dir.glob("*.yml")):
        txt = wf.read_text(encoding="utf-8")
        for m in re.finditer(r"uses:\s*actions/(checkout|setup-python|setup-node)@v(\d+)", txt):
            act, ver = m.group(1), int(m.group(2))
            min_v = 6 if act == "setup-python" else 5
            if ver < min_v:
                errors.append(f"{wf.name}: actions/{act}@v{ver} must be >= v{min_v} (Node 24 runtime)")
        for m in re.finditer(r'node-version:\s*["\']?(\d+)', txt):
            if m.group(1) != "24":
                errors.append(f"{wf.name}: node-version must be 24 (found {m.group(1)})")
    return errors


def check_agent_text_invariants(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    from impact_vision.impact.database import get_metric_store

    store = get_metric_store()

    # 1. Root instruction files fit within claudemd.py's 12,000-char window & never lie about src/openharness
    root_docs = [p for name in ("CLAUDE.md", "AGENTS.md") if (p := root / name).exists()]
    if (root / ".claude" / "rules").is_dir():
        root_docs.extend(sorted((root / ".claude" / "rules").glob("*.md")))

    for doc in root_docs:
        txt = doc.read_text(encoding="utf-8")
        if len(txt) > MAX_INSTRUCTION_CHARS:
            errors.append(
                f"{doc.name} is {len(txt)} chars (> {MAX_INSTRUCTION_CHARS} max_chars_per_file in prompts/claudemd.py; silently truncated!)"
            )
        if re.search(r"Physically move the code under `src/impact_vision/`|package remains\s+`openharness`", txt):
            errors.append(f"{doc.name} contains stale pre-0.19 package path instructions")
        for m in re.finditer(r"\]\((?!https?://|#|mailto:)([^)#\s]+)", txt):
            rel = m.group(1)
            if not (root / rel).exists():
                errors.append(f"{doc.name} has broken relative link: {rel}")

    # 2. Validate every IRIS+ code & framework_assess action cited in prompts, root instructions, and bundled skills
    scan_paths = [*root_docs]
    sys_prompt = root / "src" / "impact_vision" / "prompts" / "system_prompt.py"
    if sys_prompt.exists():
        scan_paths.append(sys_prompt)
    skills_dir = root / "src" / "impact_vision" / "skills" / "bundled" / "content"
    if skills_dir.is_dir():
        scan_paths.extend(sorted(skills_dir.glob("*.md")))

    stop_words = {"number", "total", "value", "amount", "percent", "percentage", "organisation", "organization", "company"}
    for path in scan_paths:
        txt = path.read_text(encoding="utf-8")
        rel = path.relative_to(root).as_posix()
        for m in re.finditer(r"\b((?:PI|OI|OD|FP|PD)\d{4})\b(?:\*\*|\`)?\s*(?::\s*([^\n(\"']+))?", txt):
            code, label = m.group(1), (m.group(2) or "").strip()
            metric = store.get(code)
            if metric is None:
                errors.append(f"{rel}: cites non-existent IRIS+ metric ID {code}")
                continue
            if label and not label.startswith(("'", '"', "0", "1", "2", "3", "4", "5", "6", "7", "8", "9")):
                real_words = {
                    w for w in re.findall(r"[a-z]{4,}", metric.name.lower()) if w not in stop_words
                }
                claimed_words = {
                    w for w in re.findall(r"[a-z]{4,}", label.lower()) if w not in stop_words
                }
                if real_words and claimed_words and not (real_words & claimed_words):
                    errors.append(
                        f"{rel}: {code} described as {label!r}, contradicting catalog name {metric.name!r}"
                    )
        if re.search(r"framework_assess[^\n]*action=['\"]all['\"]|Use action=['\"]all['\"]", txt):
            errors.append(f"{rel}: instructs invalid action='all' on framework_assess (use framework='all', action='assess')")

    # 3. Post-ablation context hygiene: no duplicate AGENTS.md or dead roadmap/spec/debug markdown bloat
    if (root / "AGENTS.md").exists() and root == ROOT:
        errors.append("AGENTS.md duplicates CLAUDE.md and failed the blinded ablation prune threshold")
    dead_doc_globs = (
        "TECH_SPEC.md",
        "IMPROVEMENTS.md",
        "ROADMAP.md",
        "memory_bank.md",
        "docs/code-review-report.md",
        "docs/esg-toolbox-implementation-plan.md",
    )
    if root == ROOT:
        for rel_dead in dead_doc_globs:
            if (root / rel_dead).exists():
                errors.append(f"{rel_dead} is pruned dead spec prose; move enforceable rules into tests/lints")
        for rm_doc in sorted((root / "docs").glob("roadmap-*.md")):
            errors.append(f"{rm_doc.relative_to(root).as_posix()} is pruned roadmap prose; track history in CHANGELOG.md")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code-only", action="store_true", help="Skip agent-text prose checks")
    args = parser.parse_args()

    errors = [
        *check_readme_hygiene(ROOT),
        *check_architecture_and_registry(ROOT),
        *check_ci_workflows(ROOT),
    ]
    if not args.code_only:
        errors.extend(check_agent_text_invariants(ROOT))

    if errors:
        print(f"FAILED ({len(errors)} invariant violation(s)):")
        for err in errors:
            print(f"  - {err}")
        return 1
    print("OK: all repository invariants passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
