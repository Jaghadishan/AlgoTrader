from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CMD = (
    "import sys; from importlinter.cli import lint_imports_command as m; "
    "sys.argv[0] = 'lint-imports'; m()"
)


def test_import_linter_contracts_hold() -> None:
    r = subprocess.run(  # noqa: S603
        [sys.executable, "-c", CMD, "pyproject.toml"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "0 broken" in r.stdout
