import pytest
from planted import planted
from seatsmith import solve, verify


@pytest.mark.parametrize("n,tables", [(30, 5), (40, 6), (60, 8), (100, 10), (200, 20), (400, 40)])
def test_exact_fit_with_realistic_rules_is_solved(n, tables):
    """A valid plan exists and every seat is needed; rules at a feuding-wedding density (n/5)."""
    for seed in range(15):
        d = planted(n, tables, seed, apart=max(5, n // 5))
        r = solve(d, time_limit=1.0)
        assert r["ok"], f"n={n} seed={seed}: {r['conflicts'][0]['message']}"
        assert verify(d, r["assignment"]) == []


@pytest.mark.parametrize("n,tables", [(40, 6), (60, 8), (100, 10)])
def test_dense_rules_on_small_events_are_solved(n, tables):
    """~150 must-not-sit rules on a small event is a graph-colouring puzzle: needs the tabu fallback."""
    for seed in range(10):
        d = planted(n, tables, seed, apart=150)
        r = solve(d, time_limit=1.0)
        assert r["ok"], f"n={n} seed={seed}: {r['conflicts'][0]['message']}"
        assert verify(d, r["assignment"]) == []
