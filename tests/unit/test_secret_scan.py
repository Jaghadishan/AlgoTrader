from __future__ import annotations

from scripts import secret_scan


def test_scanner_detects_seeded_secrets() -> None:
    fake_jwt = "eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 12
    text = "\n".join(
        [
            'app_secret = "abcd1234efgh5678"',  # secret-scan: allow
            f"token: {fake_jwt}",  # secret-scan: allow
            "-----BEGIN " + "RSA PRIVATE KEY-----",
            "ok = 1",
        ]
    )
    rules = {rule for _, rule in secret_scan.scan_text(text)}
    assert {"assigned-secret", "jwt-like-token", "private-key-block"} <= rules


def test_scanner_reports_no_values() -> None:
    findings = secret_scan.scan_text('password = "supersecret99"')  # secret-scan: allow
    assert findings == [(1, "assigned-secret")]


def test_repository_has_zero_findings() -> None:
    assert secret_scan.scan_files(secret_scan.tracked_files()) == []
