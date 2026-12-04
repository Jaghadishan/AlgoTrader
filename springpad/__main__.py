"""``python -m springpad``: run the local app (D3)."""

from __future__ import annotations

import uvicorn

from app.core.settings import SettingsError, load_settings


def main() -> int:
    try:
        cfg = load_settings()
    except SettingsError as exc:
        print(f"Startup refused: {exc}")
        return 2
    uvicorn.run("app.main:create_app", factory=True, host=cfg.app_host, port=cfg.app_port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
