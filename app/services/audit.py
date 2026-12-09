"""Append-only audit trail helper."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.persistence.models import AuditEvent


def record(
    session: Session,
    *,
    ts: int,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    correlation_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            ts=ts,
            actor="local",
            action=action,
            entity_type=entity_type,
            entity_id=None if entity_id is None else str(entity_id),
            correlation_id=correlation_id,
            details=details or {},
        )
    )
