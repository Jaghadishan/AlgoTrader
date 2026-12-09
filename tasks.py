"""Cross-platform task runner Standard library only; no make, no bash.

Usage: python tasks.py <setup|run|build-ui|check|verify-phase|backup|restore> [options]
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
MIN_PYTHON = (3, 11)
UI_DIR = ROOT / "ui"
LINT_IMPORTS = (
    "import sys; from importlinter.cli import lint_imports_command as m; "
    "sys.argv[0] = 'lint-imports'; m()"
)


def venv_python() -> Path:
    sub = "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
    return VENV / sub


def py() -> str:
    """Interpreter for project tools: the venv if present, else the current interpreter."""
    return str(venv_python()) if venv_python().exists() else sys.executable


def run(cmd: list[str], *, cwd: Path = ROOT) -> int:
    print(f"$ {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, cwd=cwd, check=False).returncode


def cmd_setup(args: argparse.Namespace) -> int:
    if sys.version_info < MIN_PYTHON:
        need = ".".join(map(str, MIN_PYTHON))
        have = ".".join(map(str, sys.version_info[:3]))
        print(f"Python {need}+ is required (found {have}). Install it from python.org and retry.")
        return 2
    if not venv_python().exists():
        print(f"Creating virtual environment in {VENV} ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    lock = ROOT / ("requirements-dev.lock" if args.dev else "requirements.lock")
    if not lock.exists():
        print(f"Missing {lock.name}; cannot install pinned dependencies.")
        return 2
    code = run(
        [str(venv_python()), "-m", "pip", "install", "--require-virtualenv", "-r", str(lock)]
    )
    if code != 0:
        print("Dependency installation failed. See the pip output above.")
        return code
    print("Setup complete. Start the app with: python tasks.py run")
    return 0


def cmd_run(_args: argparse.Namespace) -> int:
    return run([py(), "-m", "springpad"])


def cmd_build_ui(_args: argparse.Namespace) -> int:
    if not (UI_DIR / "package.json").exists():
        print("No ui/ source yet (the React UI is not built yet); nothing to build.")
        return 0
    npm = shutil.which("npm")
    if npm is None:
        print("Node 20+ and npm are required to build the UI (development only).")
        return 2
    return run([npm, "ci"], cwd=UI_DIR) or run([npm, "run", "build"], cwd=UI_DIR)


def check_steps(*, offline: bool) -> list[tuple[str, list[str], Path]]:
    p = py()
    steps = [
        ("ruff format", [p, "-m", "ruff", "format", "--check", "."], ROOT),
        ("ruff lint", [p, "-m", "ruff", "check", "."], ROOT),
        ("mypy --strict app", [p, "-m", "mypy", "--strict", "app"], ROOT),
        ("pytest", [p, "-m", "pytest", "-q"], ROOT),
        ("import-linter", [p, "-c", LINT_IMPORTS, "pyproject.toml"], ROOT),
        ("secret scan", [p, "scripts/secret_scan.py"], ROOT),
    ]
    if not offline:
        steps.append(("pip-audit", [p, "-m", "pip_audit", "-r", "requirements.lock"], ROOT))
    npm = shutil.which("npm")
    if (UI_DIR / "package.json").exists() and npm:
        for name in ("lint", "typecheck", "test"):
            steps.append((f"ui {name}", [npm, "run", name], UI_DIR))
        if not offline:
            steps.append(("npm audit", [npm, "audit", "--audit-level=high"], UI_DIR))
    return steps


def cmd_check(args: argparse.Namespace) -> int:
    results: list[tuple[str, bool]] = []
    for name, cmd, cwd in check_steps(offline=args.offline):
        print(f"\n=== {name} ===", flush=True)
        results.append((name, run(cmd, cwd=cwd) == 0))
    print("\n=== check summary ===")
    for name, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if args.offline:
        print("SKIP  pip-audit (--offline)")
    return 0 if all(ok for _, ok in results) else 1


def cmd_verify_phase(args: argparse.Namespace) -> int:
    script = ROOT / "scripts" / "verify_phase.py"
    if not script.exists():
        print("scripts/verify_phase.py is not present in this checkout (it is local-only).")
        return 2
    return run([py(), str(script), "--phase", args.phase])


def cmd_not_implemented(name: str) -> int:
    print(f"`{name}` is not implemented yet.")
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tasks.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("setup", help="create .venv and install pinned dependencies")
    s.add_argument("--dev", action="store_true", help="also install development tools")
    s.set_defaults(func=cmd_setup)
    sub.add_parser("run", help="launch the app (python -m springpad)").set_defaults(func=cmd_run)
    sub.add_parser("build-ui", help="build the React UI into app/static").set_defaults(
        func=cmd_build_ui
    )
    c = sub.add_parser("check", help="lint, types, tests, import contracts, secret scan, audit")
    c.add_argument("--offline", action="store_true", help="skip pip-audit (needs network)")
    c.set_defaults(func=cmd_check)
    v = sub.add_parser(
        "verify-phase",
        help="run the local gate checklist (scripts/verify_phase.py, kept out of git)",
    )
    v.add_argument("--phase", required=True)
    v.set_defaults(func=cmd_verify_phase)
    sub.add_parser("backup", help="(not implemented yet)").set_defaults(
        func=lambda _a: cmd_not_implemented("backup")
    )
    sub.add_parser("restore", help="(not implemented yet)").set_defaults(
        func=lambda _a: cmd_not_implemented("restore")
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
