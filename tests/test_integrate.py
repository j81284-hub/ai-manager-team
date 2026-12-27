import math

import pytest

from teamlab.integrate import IntegrationError, adaptive_simpson, simpson, trapezoid


def test_trapezoid_linear_is_exact_and_sine_converges_quadratically():
    assert trapezoid(lambda x: 3 * x - 2, -1, 2, 8) == pytest.approx(-1.5, rel=1e-12)
    coarse = abs(trapezoid(math.sin, 0, math.pi, 10) - 2)
    fine = abs(trapezoid(math.sin, 0, math.pi, 20) - 2)
    assert fine == pytest.approx(coarse / 4, rel=0.03, abs=1e-12)


def test_simpson_cubic_is_exact_and_odd_n_is_rejected():
    result = simpson(lambda x: x**3 - 2 * x**2 + x + 4, -2, 3, 10)
    assert result == pytest.approx(15.416666666666666, rel=1e-12, abs=1e-12)
    with pytest.raises(ValueError, match="n"):
        simpson(math.sin, 0, 1, 3)


@pytest.mark.parametrize(
    ("function", "expected"),
    [
        (math.sin, 2.0),
        (math.exp, math.e - 1),
        (lambda x: 1 / (1 + x * x), math.pi / 4),
        (math.sqrt, 2 / 3),
    ],
)
def test_adaptive_simpson_default_integrals(function, expected):
    result = adaptive_simpson(function, 0, 1 if function is not math.sin else math.pi)
    assert result.value == pytest.approx(expected, abs=1e-7)
    assert result.converged
    assert math.isfinite(result.error) and result.error >= 0
    assert abs(result.value - expected) <= 10e-8


def test_adaptive_simpson_reuses_points_and_counts_evaluations():
    points = []

    def function(x):
        points.append(x)
        return x * x

    result = adaptive_simpson(function, 0, 1, tol=1e-10)
    assert result.value == pytest.approx(1 / 3, abs=1e-10)
    assert result.evaluations == len(points)
    assert len(points) == len(set(points))


def test_adaptive_simpson_reports_nonconvergence_at_depth_limit():
    result = adaptive_simpson(math.sqrt, 0, 1, tol=1e-12, max_depth=3)
    assert not result.converged


@pytest.mark.parametrize("function", [trapezoid, simpson, adaptive_simpson])
def test_equal_bounds_return_zero_without_calling_function(function):
    calls = []

    def integrand(x):
        calls.append(x)
        return x

    result = function(integrand, 2, 2)
    if function is adaptive_simpson:
        assert result.value == 0.0
        assert result.error == 0.0
        assert result.evaluations == 0
    else:
        assert result == 0.0
    assert calls == []


@pytest.mark.parametrize("function", [trapezoid, simpson, adaptive_simpson])
def test_reversed_bounds_negate_result(function):
    forward = function(lambda x: x * x, 1, 3)
    reverse = function(lambda x: x * x, 3, 1)
    if function is adaptive_simpson:
        assert reverse.value == pytest.approx(-forward.value, abs=1e-10)
    else:
        assert reverse == pytest.approx(-forward, abs=1e-10)


@pytest.mark.parametrize("bounds", [(math.inf, 1), (0, math.nan)])
def test_nonfinite_bounds_are_rejected_before_sampling(bounds):
    calls = []

    def integrand(x):
        calls.append(x)
        return x

    for function in (trapezoid, simpson, adaptive_simpson):
        with pytest.raises(ValueError, match="[ab]"):
            function(integrand, *bounds)
    assert calls == []


@pytest.mark.parametrize("n", [0, -1, 1.5, True])
def test_invalid_n_is_rejected_before_sampling(n):
    calls = []

    def integrand(x):
        calls.append(x)
        return x

    for function in (trapezoid, simpson):
        with pytest.raises(ValueError, match="n"):
            function(integrand, 0, 1, n)
    assert calls == []


@pytest.mark.parametrize("tol", [0, -1, math.inf, math.nan, True])
def test_invalid_tolerance_is_rejected_before_sampling(tol):
    calls = []

    def integrand(x):
        calls.append(x)
        return x

    with pytest.raises(ValueError, match="tol"):
        adaptive_simpson(integrand, 0, 1, tol=tol)
    assert calls == []


@pytest.mark.parametrize("max_depth", [0, -1, 1.5, True])
def test_invalid_max_depth_is_rejected_before_sampling(max_depth):
    calls = []

    def integrand(x):
        calls.append(x)
        return x

    with pytest.raises(ValueError, match="max_depth"):
        adaptive_simpson(integrand, 0, 1, max_depth=max_depth)
    assert calls == []


@pytest.mark.parametrize("bad_value", [math.nan, math.inf, "not a number"])
def test_bad_integrand_values_raise_integration_error_with_x(bad_value):
    with pytest.raises(IntegrationError, match="0.5"):
        trapezoid(lambda x: bad_value if x == 0.5 else x, 0, 1, 2)


def test_integrand_exception_is_not_caught():
    def integrand(x):
        raise ZeroDivisionError("boom")

    with pytest.raises(ZeroDivisionError, match="boom"):
        trapezoid(integrand, 0, 1, 2)


def test_integration_result_is_frozen():
    result = adaptive_simpson(lambda x: x, 0, 1)
    with pytest.raises(AttributeError):
        result.value = 2
