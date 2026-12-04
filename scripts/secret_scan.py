"""Dependency-free secret scan over every tracked or not-ignored file (plan section 9, 10.6).

Exit code 0 = zero findings. Findings print file:line and the rule, never the matched value.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

RULES: dict[str, re.Pattern[str]] = {
    "private-key-block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "jwt-like-token": re.compile(
        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    ),
    "aws-access-key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github-token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "slack-token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "fyers-app-id": re.compile(r"\b[A-Z0-9]{10}-100\b"),
    "assigned-secret": re.compile(
        r"""(?ix)\b(app[_-]?secret|api[_-]?secret|client[_-]?secret|access[_-]?token|
        refresh[_-]?token|totp[_-]?secret|password|passwd|pin)\b["']?\s*[:=]\s*["'][A-Za-z0-9_\-./+=]{8,}["']"""
    ),
}
# A line may opt out with this marker (used only for scanner self-tests).
ALLOW_MARKER = "secret-scan: allow"
SKIP_SUFFIXES = {".png", ".ico", ".jpg", ".jpeg", ".gif", ".woff", ".woff2", ".lock", ".sqlite3"}
SKIP_NAMES = {"package-lock.json"}


def tracked_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    return [REPO / p for p in out.split("\0") if p]


def scan_text(text: str) -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARKER in line:
            continue
        for rule, pattern in RULES.items():
            if pattern.search(line):
                findings.append((line_no, rule))
    return findings


def scan_files(files: list[Path]) -> list[str]:
    results: list[str] = []
    for path in files:
        if path.suffix in SKIP_SUFFIXES or path.name in SKIP_NAMES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for line_no, rule in scan_text(text):
            results.append(f"{path.relative_to(REPO).as_posix()}:{line_no}: {rule}")
    return results


def main() -> int:
    findings = scan_files(tracked_files())
    for f in findings:
        print(f"SECRET-SCAN FINDING {f}")
    print(f"secret scan: {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
