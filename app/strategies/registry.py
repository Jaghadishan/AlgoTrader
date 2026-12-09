"""Strategy registry (Phase 1: ``ema_crossover`` only)."""

from __future__ import annotations

from app.strategies.base import Strategy
from app.strategies.ema_crossover import EmaCrossover

_REGISTRY: dict[str, Strategy] = {}


def _register(strategy: Strategy) -> None:
    _REGISTRY[strategy.meta.strategy_id] = strategy


_register(EmaCrossover())


def get_strategy(strategy_id: str) -> Strategy:
    try:
        return _REGISTRY[strategy_id]
    except KeyError:
        raise KeyError(f"unknown strategy {strategy_id!r}") from None


def list_strategies() -> list[Strategy]:
    return list(_REGISTRY.values())
