#!/usr/bin/env python3
"""
Input validation helpers for OpenClaw financial tool scripts.
Install path: ~/.openclaw/tools/validators.py

All functions raise ValueError with the field name and received value on failure,
so the calling agent sees exactly what went wrong instead of a generic exception.
"""


def require_positive(val, name: str) -> float:
    """
    Validate that val is convertible to float and strictly > 0.

    Args:
        val:  The value to validate (may be int, float, or numeric string).
        name: Field name shown in the error message.

    Returns:
        val as float.

    Raises:
        ValueError: If val cannot be converted or is ≤ 0.
    """
    try:
        v = float(val)
    except (TypeError, ValueError):
        raise ValueError(
            f"[{name}] cannot be converted to float: {val!r} (type={type(val).__name__})"
        )
    if v <= 0:
        raise ValueError(f"[{name}] must be > 0, got {v}")
    return v


def require_non_negative(val, name: str) -> float:
    """Like require_positive but allows 0."""
    try:
        v = float(val)
    except (TypeError, ValueError):
        raise ValueError(
            f"[{name}] cannot be converted to float: {val!r} (type={type(val).__name__})"
        )
    if v < 0:
        raise ValueError(f"[{name}] must be >= 0, got {v}")
    return v


def require_range(val, name: str, lo: float, hi: float) -> float:
    """
    Validate that val is a float within [lo, hi] inclusive.

    Args:
        val:  Value to validate.
        name: Field name for error messages.
        lo:   Minimum allowed value (inclusive).
        hi:   Maximum allowed value (inclusive).

    Returns:
        val as float.

    Raises:
        ValueError: If val is out of range or not convertible.
    """
    try:
        v = float(val)
    except (TypeError, ValueError):
        raise ValueError(
            f"[{name}] cannot be converted to float: {val!r} (type={type(val).__name__})"
        )
    if not (lo <= v <= hi):
        raise ValueError(f"[{name}] must be in [{lo}, {hi}], got {v}")
    return v


def require_one_of(val, name: str, choices: set) -> str:
    """
    Validate that val (as string) is a member of choices.

    Args:
        val:     Value to validate.
        name:    Field name for error messages.
        choices: Set of valid string values.

    Returns:
        val as str (lowercased).

    Raises:
        ValueError: If val not in choices.
    """
    s = str(val).lower().strip()
    if s not in choices:
        raise ValueError(f"[{name}] must be one of {sorted(choices)}, got {s!r}")
    return s
