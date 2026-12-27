"""Pure-Python numerical integration routines."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from numbers import Real


class IntegrationError(ArithmeticError):
    """Raised when an integrand returns a non-finite or non-real value."""


@dataclass(frozen=True)
class IntegrationResult:
    """Result returned by :func:`adaptive_simpson`."""

    value: float
    error: float
    evaluations: int
    converged: bool


def _validate_bounds(a: float, b: float) -> None:
    if isinstance(a, bool) or not isinstance(a, Real) or not math.isfinite(a):
        raise ValueError("a must be finite")
    if isinstance(b, bool) or not isinstance(b, Real) or not math.isfinite(b):
        raise ValueError("b must be finite")


def _validate_n(n: int) -> None:
    if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
        raise ValueError("n must be a positive integer")


def _validate_tol(tol: float) -> None:
    if isinstance(tol, bool) or not isinstance(tol, Real) or not math.isfinite(tol) or tol <= 0:
        raise ValueError("tol must be a finite positive number")


def _validate_max_depth(max_depth: int) -> None:
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth <= 0:
        raise ValueError("max_depth must be a positive integer")


def _sample(f: Callable[[float], float], x: float) -> float:
    value = f(x)
    if isinstance(value, bool) or not isinstance(value, Real):
        raise IntegrationError(f"integrand returned a non-real value at x={x}")
    value = float(value)
    if not math.isfinite(value):
        raise IntegrationError(f"integrand returned a non-finite value at x={x}")
    return value


def trapezoid(f: Callable[[float], float], a: float, b: float, n: int = 1000) -> float:
    """Integrate ``f`` over ``[a, b]`` with the composite trapezoid rule."""
    _validate_bounds(a, b)
    _validate_n(n)
    if a == b:
        return 0.0
    sign = 1.0
    if a > b:
        a, b = b, a
        sign = -1.0
    width = (b - a) / n
    total = (_sample(f, a) + _sample(f, b)) / 2.0
    for index in range(1, n):
        total += _sample(f, a + index * width)
    return sign * width * total


def simpson(f: Callable[[float], float], a: float, b: float, n: int = 1000) -> float:
    """Integrate ``f`` over ``[a, b]`` with composite Simpson's rule."""
    _validate_bounds(a, b)
    _validate_n(n)
    if n % 2:
        raise ValueError("n must be even for Simpson's rule")
    if a == b:
        return 0.0
    sign = 1.0
    if a > b:
        a, b = b, a
        sign = -1.0
    width = (b - a) / n
    total = _sample(f, a) + _sample(f, b)
    for index in range(1, n):
        total += (4.0 if index % 2 else 2.0) * _sample(f, a + index * width)
    return sign * width * total / 3.0


def adaptive_simpson(
    f: Callable[[float], float],
    a: float,
    b: float,
    tol: float = 1e-8,
    max_depth: int = 50,
) -> IntegrationResult:
    """Integrate ``f`` using recursively refined Simpson estimates."""
    _validate_bounds(a, b)
    _validate_tol(tol)
    _validate_max_depth(max_depth)
    if a == b:
        return IntegrationResult(0.0, 0.0, 0, True)
    sign = 1.0
    if a > b:
        a, b = b, a
        sign = -1.0

    evaluations = 0

    def sample(x: float) -> float:
        nonlocal evaluations
        evaluations += 1
        return _sample(f, x)

    def recurse(
        left: float,
        right: float,
        left_value: float,
        middle_value: float,
        right_value: float,
        whole: float,
        allowance: float,
        depth: int,
    ) -> tuple[float, float, bool]:
        middle = (left + right) / 2.0
        left_middle = (left + middle) / 2.0
        right_middle = (middle + right) / 2.0
        left_middle_value = sample(left_middle)
        right_middle_value = sample(right_middle)
        left_estimate = (
            (middle - left) * (left_value + 4.0 * left_middle_value + middle_value) / 6.0
        )
        right_estimate = (
            (right - middle) * (middle_value + 4.0 * right_middle_value + right_value) / 6.0
        )
        refined = left_estimate + right_estimate
        error = abs(refined - whole) / 15.0
        if depth >= max_depth:
            return refined, error, False
        if error <= allowance:
            return refined + (refined - whole) / 15.0, error, True
        left_result = recurse(
            left,
            middle,
            left_value,
            left_middle_value,
            middle_value,
            left_estimate,
            allowance / 2.0,
            depth + 1,
        )
        right_result = recurse(
            middle,
            right,
            middle_value,
            right_middle_value,
            right_value,
            right_estimate,
            allowance / 2.0,
            depth + 1,
        )
        return (
            left_result[0] + right_result[0],
            left_result[1] + right_result[1],
            left_result[2] and right_result[2],
        )

    middle = (a + b) / 2.0
    left_value = sample(a)
    middle_value = sample(middle)
    right_value = sample(b)
    whole = (b - a) * (left_value + 4.0 * middle_value + right_value) / 6.0
    value, error, converged = recurse(
        a, b, left_value, middle_value, right_value, whole, float(tol), 0
    )
    return IntegrationResult(sign * value, max(0.0, float(error)), evaluations, converged)
