"""Skill #6: Production Tool-Level Error Recovery with Typed Results, Retries, Backoff & Guaranteed Fallbacks."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Generic, List, Optional, TypeVar

T = TypeVar("T")


@dataclass
class ToolResult(Generic[T]):
    ok: bool
    value: Optional[T] = None
    provider: str = ""
    attempts: int = 1
    recovered: bool = False
    error: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)


def run_tool_with_recovery(
    tool_name: str,
    primary_fn: Callable[[], T],
    validator: Optional[Callable[[Any], bool]] = None,
    fallback_fn: Optional[Callable[[str], T]] = None,
    max_retries: int = 2,
    backoff_sec: float = 1.2,
) -> ToolResult[T]:
    """Executes an external AI/Media tool with structured retries, output validation, and guaranteed fallback."""
    last_err = ""
    attempts = 0

    for attempt in range(1, max(1, max_retries) + 1):
        attempts = attempt
        try:
            res = primary_fn()
            is_valid = validator(res) if validator else (res is not None)
            if is_valid:
                return ToolResult(ok=True, value=res, provider=tool_name, attempts=attempts, recovered=(attempt > 1))
            last_err = f"{tool_name} returned invalid/empty output ({type(res).__name__})"
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {str(exc)[:180]}"

        if attempt < max_retries:
            wait = backoff_sec * attempt
            print(f"  [ToolRecovery:{tool_name}] Attempt {attempt}/{max_retries} failed ({last_err}) -> retrying in {wait:.1f}s...", flush=True)
            time.sleep(wait)

    if fallback_fn is not None:
        try:
            fb_val = fallback_fn(last_err)
            print(f"  [ToolRecovery:{tool_name}] Primary failed ({last_err}) -> recovered via fallback.", flush=True)
            return ToolResult(ok=True, value=fb_val, provider=f"{tool_name}:fallback", attempts=attempts, recovered=True, error=last_err)
        except Exception as fb_exc:
            last_err = f"{last_err} | fallback_err={type(fb_exc).__name__}: {str(fb_exc)[:140]}"

    return ToolResult(ok=False, value=None, provider=tool_name, attempts=attempts, recovered=False, error=last_err)
