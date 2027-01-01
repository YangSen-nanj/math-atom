"""Request-local totals. Only accept provider counters, never infer usage from text."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable
from time import monotonic_ns


def _number(data: dict, *keys: str) -> int | None:
    for key in keys:
        value = data.get(key)
        if type(value) is int and 0 <= value < 2**43:
            return value
    return None


@dataclass
class Meter:
    calls: int = 0
    reported: int = 0
    total: int = 0
    inputs: int = 0
    outputs: int = 0
    breakdown: int = 0
    on_change: Callable[[dict], None] | None = None

    timed: bool = False
    elapsed_ns: int = 0

    def snapshot(self) -> dict:
        full = self.reported and self.breakdown == self.reported
        return {
            **({"elapsedMs": round(self.elapsed_ns / 1_000_000, 2)} if self.timed else {}),
            "calls": self.calls, "reported": self.reported,
            "total": self.total if self.reported else None,
            "input": self.inputs if full else None,
            "output": self.outputs if full else None,
        }

    def emit(self) -> None:
        if self.on_change:
            self.on_change({"usage": self.snapshot()})

    def begin(self) -> None:
        self.calls += 1
        self.emit()

    def record(self, data: object) -> None:
        if not isinstance(data, dict):
            return
        # Cache reads and reasoning are subsets, not additional token categories.
        prompt = _number(data, "prompt_tokens", "input_tokens")
        completion = _number(data, "completion_tokens", "output_tokens")
        total = _number(data, "total_tokens")
        split = prompt is not None and completion is not None
        if total is None:
            if not split:
                return
            total = prompt + completion
        if split and prompt + completion == total:
            self.inputs += prompt
            self.outputs += completion
            self.breakdown += 1
        self.reported += 1
        self.total += total
        self.emit()


_current: ContextVar[Meter | None] = ContextVar("request_meter", default=None)


@contextmanager
def track(meter: Meter | None):
    token = _current.set(meter)
    try:
        yield
    finally:
        _current.reset(token)


@contextmanager
def attempt():
    """Measure each real provider call, including compatibility and truncation retries."""
    meter = _current.get()
    if meter is None:
        yield
        return
    meter.begin()
    start = monotonic_ns()
    try:
        yield
    finally:
        if meter.timed:
            meter.elapsed_ns += monotonic_ns() - start
            meter.emit()


def record(envelope: object) -> None:
    if isinstance(envelope, dict) and (meter := _current.get()):
        meter.record(envelope.get("usage"))

