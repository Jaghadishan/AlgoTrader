"""Dev-gate checklist per phase: prints PASS/FAIL per item (plan 10.6). Owner gates are not here."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
Item = tuple[str, Callable[[], tuple[bool, str]]]


def _pytest(expr: str) -> tuple[bool, str]:
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-k", expr],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    lines = [ln for ln in r.stdout.splitlines() if re.search(r"\d+ (passed|failed)|no tests", ln)]
    return r.returncode == 0, lines[-1].strip() if lines else f"pytest exit {r.returncode}"


def _exists(*paths: str) -> Callable[[], tuple[bool, str]]:
    def check() -> tuple[bool, str]:
        missing = [p for p in paths if not (REPO / p).exists()]
        return not missing, ("missing: " + ", ".join(missing)) if missing else "present"

    return check


def _reconciliation_complete() -> tuple[bool, str]:
    path = REPO / "docs" / "source_reconciliation.md"
    if not path.exists():
        return False, "docs/source_reconciliation.md missing"
    text = path.read_text(encoding="utf-8")
    if re.search(r"^Status:\s*BLOCKED", text, re.MULTILINE):
        return False, "reconciliation is BLOCKED (reference_material/ not supplied)"
    return True, "complete"


def _owner_inputs_recorded() -> tuple[bool, str]:
    path = REPO / "docs" / "owner_inputs.md"
    if not path.exists():
        return False, "docs/owner_inputs.md missing"
    text = path.read_text(encoding="utf-8")
    unmarked = [
        ln
        for ln in text.splitlines()
        if ln.startswith("| ")
        and "PENDING" not in ln
        and "CONFIRMED" not in ln
        and not ln.startswith("| #")
        and not ln.startswith("| ---")
    ]
    return (
        not unmarked,
        "every item CONFIRMED or PENDING" if not unmarked else f"unmarked: {unmarked[0]}",
    )


PHASE_0: list[Item] = [
    ("health route + startup validation tests", lambda: _pytest("health or settings")),
    ("LIVE_ORDERS_ENABLED=true fails startup", lambda: _pytest("live_orders_enabled_rejected")),
    ("Host/Origin/token guard tests", lambda: _pytest("guard or foreign_host or origin or token")),
    ("order-absence tests", lambda: _pytest("order_absence or no_order")),
    ("secret scan tests", lambda: _pytest("secret_scan")),
    ("Alembic initialised", _exists("alembic.ini", "app/persistence/alembic/env.py")),
    (
        "task runner, lint/type/test config, hooks, .env.example",
        _exists(
            "tasks.py",
            "pyproject.toml",
            ".pre-commit-config.yaml",
            ".env.example",
            ".gitattributes",
            ".github/workflows/ci.yml",
        ),
    ),
    ("ADRs for D1-D15", _exists("docs/adr/0001-locked-decisions-d1-d15.md")),
    ("baseline recorded", _exists("docs/baseline.md")),
    ("source reconciliation complete", _reconciliation_complete),
    ("owner inputs captured or marked pending", _owner_inputs_recorded),
]

def _ui_built() -> tuple[bool, str]:
    ok = (REPO / "ui" / "package.json").exists() and (REPO / "app" / "static" / "assets").is_dir()
    return ok, "UI source and built assets present" if ok else "ui/ source or app/static/assets missing"


PHASE_1: list[Item] = [
    ("restart keeps candles and signals", lambda: _pytest("survive_restart")),
    ("EMA reference cross-check", lambda: _pytest("independent_reference or pure_python_reference")),
    ("prefix-invariance (no look-ahead)", lambda: _pytest("lookahead")),
    ("invalid CSVs give structured, specific errors", lambda: _pytest("structured_specific or file_level or rejection_reason")),
    ("idempotent signals", lambda: _pytest("idempotent")),
    ("calendar tests", lambda: _pytest("test_calendar")),
    ("migrations and append-only audit", lambda: _pytest("audit_events")),
    ("committed SYNTHETIC sample CSV", _exists("sample_data/SYNTHETIC_DEMO_5m.csv", "sample_data/README.md")),
    ("UI built (Data, Scanner, Chart) with data-source label and age", _ui_built),
]

PHASES: dict[str, list[Item]] = {"0": PHASE_0, "1": PHASE_1}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", required=True)
    args = parser.parse_args()
    items = PHASES.get(args.phase.lower())
    if items is None:
        print(f"No dev-gate checklist defined for phase {args.phase!r} yet.")
        return 2
    passed = 0
    for name, check in items:
        ok, detail = check()
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}  [{detail}]")
    print(f"Dev gate: {'PASS' if passed == len(items) else 'FAIL'} ({passed}/{len(items)} items)")
    print("Note: `python tasks.py check` must also be green (run separately).")
    return 0 if passed == len(items) else 1


if __name__ == "__main__":
    sys.exit(main())
