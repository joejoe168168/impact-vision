# Impact Vision

Python 3.11+ package under `src/impact_vision/` (`src/openharness/` is a legacy compatibility shim only; write all code and imports against `impact_vision`). Bundled reference data lives in `data/`.

## Verification
- Tests: `pytest tests/ -q`
- Lint: `ruff check src/`
- Invariants: `python scripts/check_repo_invariants.py`
- Generated tool reference: `python scripts/build_tool_reference.py --check`
- Knowledge freshness: `python scripts/check_knowledge.py`
